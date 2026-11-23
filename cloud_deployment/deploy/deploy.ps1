# Sets up everything on Google Cloud and deploys the three parts.
# Run in Windows PowerShell from the PROJECT ROOT (the folder with run_pipeline.py):
#
#   .\cloud_deployment\deploy\deploy.ps1 -ProjectId "your-project-id"
#
# Before the first run: install the Google Cloud CLI, run "gcloud auth login", do the
# small dashboard changes in cloud_deployment\INTEGRATION.md, and run
# "python run_pipeline.py" once (so the demo results exist).
# It is safe to run again: steps that already exist print an error and the script goes on.

param(
    [Parameter(Mandatory = $true)][string]$ProjectId,
    [string]$Region = "asia-south1",           # Mumbai: keeps Indian meter data in India
    [string]$Repo = "meter-images"
)

$UploadBucket = "$ProjectId-meter-uploads"
$ResultsBucket = "$ProjectId-meter-results"
$WorkerJob = "meter-worker"
$ImageBase = "$Region-docker.pkg.dev/$ProjectId/$Repo"
$ApiSa = "meter-api-sa@$ProjectId.iam.gserviceaccount.com"
$WorkerSa = "meter-worker-sa@$ProjectId.iam.gserviceaccount.com"
$DashboardSa = "meter-dashboard-sa@$ProjectId.iam.gserviceaccount.com"

Write-Host "== 1. Choose the project and switch on the services we use"
gcloud config set project $ProjectId
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com `
    firestore.googleapis.com storage.googleapis.com iam.googleapis.com iamcredentials.googleapis.com

Write-Host "== 2. Storage buckets (uploads deleted after 1 day at the latest, results after 7)"
gcloud storage buckets create "gs://$UploadBucket" --location=$Region --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets create "gs://$ResultsBucket" --location=$Region --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update "gs://$UploadBucket" --lifecycle-file=cloud_deployment/config/bucket_lifecycle_uploads.json
gcloud storage buckets update "gs://$ResultsBucket" --lifecycle-file=cloud_deployment/config/bucket_lifecycle_results.json

Write-Host "== 3. Firestore database (job status)"
gcloud firestore databases create --location=$Region --type=firestore-native

Write-Host "== 4. A place to keep the container images"
gcloud artifacts repositories create $Repo --repository-format=docker --location=$Region

Write-Host "== 5. One service account (Google identity) per part, with only the rights it needs"
gcloud iam service-accounts create meter-api-sa --display-name="Meter upload API"
gcloud iam service-accounts create meter-worker-sa --display-name="Meter analysis worker"
gcloud iam service-accounts create meter-dashboard-sa --display-name="Meter dashboard"

# API: write upload links, delete jobs, keep job status, start the worker.
gcloud storage buckets add-iam-policy-binding "gs://$UploadBucket" --member="serviceAccount:$ApiSa" --role="roles/storage.objectAdmin"
gcloud storage buckets add-iam-policy-binding "gs://$ResultsBucket" --member="serviceAccount:$ApiSa" --role="roles/storage.objectAdmin"
gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$ApiSa" --role="roles/datastore.user"
gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$ApiSa" --role="roles/run.developer"
# Signing upload links without a key file: the API may sign as itself.
gcloud iam service-accounts add-iam-policy-binding $ApiSa --member="serviceAccount:$ApiSa" --role="roles/iam.serviceAccountTokenCreator"
# Starting the worker means acting as the worker's identity.
gcloud iam service-accounts add-iam-policy-binding $WorkerSa --member="serviceAccount:$ApiSa" --role="roles/iam.serviceAccountUser"

# Worker: read and delete uploads, write results, update job status.
gcloud storage buckets add-iam-policy-binding "gs://$UploadBucket" --member="serviceAccount:$WorkerSa" --role="roles/storage.objectAdmin"
gcloud storage buckets add-iam-policy-binding "gs://$ResultsBucket" --member="serviceAccount:$WorkerSa" --role="roles/storage.objectAdmin"
gcloud projects add-iam-policy-binding $ProjectId --member="serviceAccount:$WorkerSa" --role="roles/datastore.user"

# Dashboard: only read results.
gcloud storage buckets add-iam-policy-binding "gs://$ResultsBucket" --member="serviceAccount:$DashboardSa" --role="roles/storage.objectViewer"

Write-Host "== 6. Build the three images with Cloud Build (about 5-10 minutes)"
Copy-Item cloud_deployment/.gcloudignore .gcloudignore -Force
gcloud builds submit --config cloud_deployment/deploy/cloudbuild.yaml --substitutions="_REGION=$Region,_REPO=$Repo" .

Write-Host "== 7. Deploy the worker (a Cloud Run Job: runs once per upload, then stops)"
gcloud run jobs deploy $WorkerJob --image="$ImageBase/meter-worker:latest" --region=$Region `
    --service-account=$WorkerSa --memory=8Gi --cpu=4 --task-timeout=3600 --max-retries=0 `
    --set-env-vars="PROJECT_ID=$ProjectId,REGION=$Region,UPLOAD_BUCKET=$UploadBucket,RESULTS_BUCKET=$ResultsBucket"

Write-Host "== 8. Deploy the dashboard"
gcloud run deploy meter-dashboard --image="$ImageBase/meter-dashboard:latest" --region=$Region `
    --service-account=$DashboardSa --memory=2Gi --cpu=1 --session-affinity --allow-unauthenticated `
    --set-env-vars="RESULTS_BUCKET=$ResultsBucket"
$DashboardUrl = gcloud run services describe meter-dashboard --region=$Region --format="value(status.url)"
Write-Host "   Dashboard: $DashboardUrl"

Write-Host "== 9. Deploy the upload API"
gcloud run deploy meter-api --image="$ImageBase/meter-api:latest" --region=$Region `
    --service-account=$ApiSa --memory=512Mi --cpu=1 --allow-unauthenticated `
    --set-env-vars="PROJECT_ID=$ProjectId,REGION=$Region,UPLOAD_BUCKET=$UploadBucket,RESULTS_BUCKET=$ResultsBucket,WORKER_JOB_NAME=$WorkerJob,DASHBOARD_URL=$DashboardUrl"
$ApiUrl = gcloud run services describe meter-api --region=$Region --format="value(status.url)"
Write-Host "   Upload page: $ApiUrl"

Write-Host "== 10. Let browsers on the upload page send files to the upload bucket (CORS)"
$Cors = Get-Content cloud_deployment/config/bucket_cors_uploads.json -Raw
$Cors = $Cors.Replace("https://REPLACE-WITH-YOUR-API-URL.a.run.app", $ApiUrl)
$CorsFile = Join-Path $env:TEMP "meter_cors.json"
Set-Content -Path $CorsFile -Value $Cors -Encoding utf8
gcloud storage buckets update "gs://$UploadBucket" --cors-file=$CorsFile

Write-Host ""
Write-Host "Done. Open the upload page: $ApiUrl"
Write-Host "Demo dashboard:            $DashboardUrl"
