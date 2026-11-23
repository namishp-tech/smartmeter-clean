# Hosting on Google Cloud: users upload their own data and get their own dashboard

This folder holds everything needed to host the smart-meter analytics on **Google Cloud**,
so that users can upload their own meter readings, have them checked and cleaned, and open
a dashboard of their own data.

**Nothing in the main project has been changed.** These files are ready for later. When you
deploy, follow this README, then the small dashboard edits in [INTEGRATION.md](INTEGRATION.md).
How the parts fit together is in [ARCHITECTURE.md](ARCHITECTURE.md).

> The analysis was built and tested on synthetic data only. Hosting it does not make the
> results validated; keep the caveats in ../LIMITATIONS.md visible to users.

---

## What is in this folder

```text
cloud_deployment/
  README.md                  this file: what it is and how to deploy it
  ARCHITECTURE.md            diagram + why it is built this way + privacy choices
  INTEGRATION.md             the few lines to add to dashboard/ when you deploy
  .gcloudignore              copy to the project root: keeps local data out of the build
  api/
    main.py                  the upload API (FastAPI): jobs, upload links, status, delete
    static/upload.html       the upload page users see (no framework, plain HTML + JS)
    requirements.txt, Dockerfile
  worker/
    run_job.py               runs ONE job: check -> clean -> pipeline.run_all() -> save results
    requirements.txt, Dockerfile
  dashboard_cloud/
    cloud_results.py         lets the dashboard open https://<dashboard>/?job=<id>
    requirements.txt, Dockerfile
  shared/
    settings.py              cloud settings from environment variables
    gcp_helpers.py           Cloud Storage, Firestore and Cloud Run Jobs helpers
  config/
    env.example              every environment variable, explained
    bucket_lifecycle_uploads.json   delete raw uploads after 1 day at the latest
    bucket_lifecycle_results.json   delete results after 7 days
    bucket_cors_uploads.json        lets the upload page send files to the bucket
  deploy/
    deploy.ps1               every gcloud command, in order (PowerShell)
    cloudbuild.yaml          builds the three container images
```

## How a user's upload flows (short version)

1. The user opens the **upload page** (served by the API), picks a CSV and presses
   *Upload and analyse*.
2. The browser gets a short-lived **signed link** and sends the file **directly to a private
   Cloud Storage bucket** (big files never pass through the API).
3. The API starts the **worker** (a Cloud Run Job). The worker runs the same checks as the
   local upload page (long format, columns, 15/30/60-minute interval, 42+ days, 20+
   customers, 5 million rows max), cleans the data and runs the same `pipeline.run_all()`.
4. Progress messages appear live on the page. The raw upload is **deleted** as soon as the
   worker has read it; result tables are saved for 7 days.
5. The page shows **"Open your dashboard"**: the existing dashboard at `?job=<id>`, showing
   only that user's data.

## API reference

| Method + path | Body | Answer |
|---------------|------|--------|
| `GET /` | | the upload page |
| `GET /api/health` | | `{"status": "ok"}` |
| `POST /api/jobs` | `{"has_consumers_file": true}` | `job_id`, `upload_links.readings` (+ `.consumers`), `max_upload_mb` |
| *(PUT the file to each upload link with header `Content-Type: text/csv`)* | | |
| `POST /api/jobs/{job_id}/start` | `{"column_mapping": {"consumer_id": "LCLid", "timestamp": "tstp", "kwh": "energy"}, "settings": {"peer_z_limit": 4.0}}` (both optional) | `{"status": "queued"}` |
| `GET /api/jobs/{job_id}` | | `status` (`waiting_for_files`, `queued`, `running`, `done`, `failed`), `log`, `errors`, `warnings`, `summary`, `dashboard_url` when done |
| `DELETE /api/jobs/{job_id}` | | deletes uploads, results and the job record |

Allowed `settings` (same as the dashboard's Advanced settings): `min_change_size` 0.10-0.60,
`peer_z_limit` 2-6, `zero_days_in_a_row` 2-14, `high_energy_percentile` 75-99,
`evening_excess_ratio` 1.10-2.00. FastAPI also serves interactive docs at `/docs`.

---

## Deploying, step by step (Windows PowerShell)

### 0. One-time preparation

1. A Google Cloud account with **billing enabled**, and a project (create one at
   <https://console.cloud.google.com/projectcreate>). Note its **project ID**.
2. Install the **Google Cloud CLI**: <https://cloud.google.com/sdk/docs/install>. Then:

   ```powershell
   gcloud auth login
   gcloud config set project your-project-id
   ```

3. In the project folder, create the demo results (the dashboard shows them by default):

   ```powershell
   .\.venv\Scripts\Activate.ps1
   python run_pipeline.py
   ```

4. Make the dashboard edits in [INTEGRATION.md](INTEGRATION.md) and check locally that
   `streamlit run dashboard/app.py` still works exactly as before.

### 1. Deploy everything

From the **project root** (the folder with `run_pipeline.py`):

```powershell
.\cloud_deployment\deploy\deploy.ps1 -ProjectId "your-project-id"
```

If PowerShell refuses to run scripts: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`.

The script (read it first; each step is commented):

1. turns on Cloud Run, Cloud Build, Artifact Registry, Firestore, Storage and IAM,
2. creates the two private buckets in `asia-south1` with their delete-after rules,
3. creates the Firestore database,
4. creates the image repository,
5. creates three service accounts with only the rights each part needs,
6. builds the three images with Cloud Build (5-10 minutes),
7. deploys the worker job (8 GB, 4 CPUs, 1 hour maximum per file),
8. deploys the dashboard and 9. the API,
10. sets CORS on the upload bucket so the upload page can send files.

It prints the **upload page** address at the end.

### 2. Finish the connection

Give the dashboard the upload page address (INTEGRATION.md, step 3c):

```powershell
gcloud run services update meter-dashboard --region=asia-south1 `
    --update-env-vars="UPLOAD_PAGE_URL=https://meter-api-xxxxxxxx-el.a.run.app"
```

### 3. Test it

1. Make test files locally: `python tests/make_test_files.py`.
2. Open the upload page, upload `tests\files\hourly.csv` (with `tests\files\consumers.csv`),
   and wait for *Open your dashboard*.
3. Also try `tests\files\only_20_days.csv`: the page must show the "at least 42 days" message.
4. Logs, if something fails:

   ```powershell
   gcloud run jobs executions list --job=meter-worker --region=asia-south1
   gcloud logging read "resource.type=cloud_run_job" --limit=50
   gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=meter-api" --limit=50
   ```

### 4. Updating after a code change

```powershell
gcloud builds submit --config cloud_deployment/deploy/cloudbuild.yaml .
gcloud run jobs update meter-worker --region=asia-south1 --image=asia-south1-docker.pkg.dev/your-project-id/meter-images/meter-worker:latest
gcloud run deploy meter-api --region=asia-south1 --image=asia-south1-docker.pkg.dev/your-project-id/meter-images/meter-api:latest
gcloud run deploy meter-dashboard --region=asia-south1 --image=asia-south1-docker.pkg.dev/your-project-id/meter-images/meter-dashboard:latest
```

Run `python run_pipeline.py` and `python tests/run_checks.py` locally first: the regression
numbers and the 9 upload checks must still pass.

---

## Costs (rough guide)

Everything scales to zero when nobody uses it. You pay mainly for:
- the **worker**: only while a file is analysed (a 250-customer, 90-day file takes well under
  a minute; 5 million rows a few minutes at 4 CPUs / 8 GB),
- the **dashboard** and **API**: per request; idle costs nothing unless you set minimum
  instances,
- **storage**: tiny, because uploads are deleted and results expire after 7 days,
- **Cloud Build**: each image build.

Set a **budget alert** in the console (Billing -> Budgets & alerts) before inviting users.

## Before real users (important)

The files here give a working, private-by-link setup. For real utility data also:

1. **Sign-in.** Put the API and dashboard behind sign-in: Identity-Aware Proxy (IAP) on a load
   balancer, or Firebase Authentication with each job saved under the user's id. Then remove
   `--allow-unauthenticated` from `deploy.ps1`.
2. **Abuse limits.** Limit jobs per user per day (a counter in Firestore checked in
   `create_job`), and consider Cloud Armor rate limiting.
3. **Data agreement.** Get approval for processing customer data in the cloud, keep the
   region in India, and publish how long data is kept (here: uploads until processed,
   results 7 days).
4. **Monitoring.** An alert on failed worker executions and on API 5xx errors.
5. **Old job records.** Firestore records are small but are not deleted automatically; add a
   Firestore TTL policy on the `created_at` field (Console -> Firestore -> TTL) to match the
   7-day results rule.

## Known limits of this setup

- The dashboard downloads a job's tables into its container the first time a link is opened
  (a few seconds), then keeps them for an hour.
- Cloud Run Jobs start in roughly 10-30 seconds, so even small files take about a minute end
  to end.
- These files were written carefully but not deployed from here: run the steps above on a test
  project first.
