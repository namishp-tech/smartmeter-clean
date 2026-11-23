"""Small helpers around Google Cloud: Cloud Storage, Firestore and Cloud Run Jobs.

Used by the API (api/main.py) and the worker (worker/run_job.py), so both talk to Google
Cloud in the same way.

Where things live:
    gs://UPLOAD_BUCKET/<job_id>/readings.csv        the raw upload (deleted after the run)
    gs://UPLOAD_BUCKET/<job_id>/consumers.csv       optional
    gs://RESULTS_BUCKET/jobs/<job_id>/<table>.parquet and run_info.json
    Firestore: collection "jobs", one document per job (status, log, errors, summary)

Call graph:
    new_job_id()
    signed_upload_url(object_name)        -> get_signing_identity()
    object_size_mb(bucket_name, object_name)
    download_object(bucket_name, object_name, local_path)
    upload_folder(local_folder, bucket_name, prefix)
    delete_prefix(bucket_name, prefix)
    delete_job_files(job_id)              -> delete_prefix()
    save_job(job_id, values) / update_job(job_id, values) / load_job(job_id) /
    add_log_line(job_id, message) / delete_job_record(job_id)   -> job_document()
    start_worker(job_id)
"""
import datetime
import uuid

import google.auth
import google.auth.transport.requests
from google.cloud import firestore
from google.cloud import run_v2
from google.cloud import storage

import settings

storage_client = storage.Client()
firestore_client = firestore.Client()


def new_job_id():
    """Makes a new, hard-to-guess job id.
    In: nothing. Out: 32 random letters and digits. Knowing the id is what lets someone see
    a job, so it must not be guessable."""
    return uuid.uuid4().hex


# ---------------------------------------------------------------------------
# Cloud Storage
# ---------------------------------------------------------------------------
def get_signing_identity():
    """Gets the service account email and a fresh access token.
    In: nothing. Out: (email, token).
    Why: on Cloud Run there is no key file, so signed URLs are signed through the IAM
    "signBlob" service, which needs these two values."""
    credentials, project_id = google.auth.default()
    auth_request = google.auth.transport.requests.Request()
    credentials.refresh(auth_request)
    return credentials.service_account_email, credentials.token


def signed_upload_url(object_name):
    """Makes a short-lived link that lets a browser upload ONE CSV file into the upload bucket.
    In: the object name, e.g. "<job_id>/readings.csv".
    Out: the link (valid for UPLOAD_LINK_MINUTES). The browser must send the file with
         the header Content-Type: text/csv and the HTTP method PUT."""
    bucket = storage_client.bucket(settings.UPLOAD_BUCKET)
    blob = bucket.blob(object_name)
    email, token = get_signing_identity()
    lifetime = datetime.timedelta(minutes=settings.UPLOAD_LINK_MINUTES)
    return blob.generate_signed_url(
        version="v4",
        expiration=lifetime,
        method="PUT",
        content_type="text/csv",
        service_account_email=email,
        access_token=token,
    )


def object_size_mb(bucket_name, object_name):
    """Gives the size of a stored file.
    In: the bucket and object names. Out: the size in MB, or None if it does not exist."""
    bucket = storage_client.bucket(bucket_name)
    blob = bucket.get_blob(object_name)
    if blob is None:
        return None
    return blob.size / (1024 * 1024)


def download_object(bucket_name, object_name, local_path):
    """Copies one stored file to the local disk.
    In: bucket, object name and the local path. Out: True if it existed, else False."""
    bucket = storage_client.bucket(bucket_name)
    blob = bucket.get_blob(object_name)
    if blob is None:
        return False
    blob.download_to_filename(str(local_path))
    return True


def upload_folder(local_folder, bucket_name, prefix):
    """Copies every file in a local folder to the bucket, under one prefix.
    In: the local folder, the bucket name and the prefix (e.g. "jobs/<job_id>").
    Out: the number of files copied."""
    bucket = storage_client.bucket(bucket_name)
    file_count = 0
    for local_file in sorted(local_folder.iterdir()):
        if not local_file.is_file():
            continue
        blob = bucket.blob(f"{prefix}/{local_file.name}")
        blob.upload_from_filename(str(local_file))
        file_count = file_count + 1
    return file_count


def delete_prefix(bucket_name, prefix):
    """Deletes every stored file whose name starts with a prefix.
    In: the bucket name and the prefix. Out: the number of files deleted."""
    bucket = storage_client.bucket(bucket_name)
    deleted = 0
    for blob in storage_client.list_blobs(bucket, prefix=prefix):
        blob.delete()
        deleted = deleted + 1
    return deleted


def delete_job_files(job_id):
    """Deletes a job's uploaded files and its results.
    In: the job id. Out: nothing."""
    delete_prefix(settings.UPLOAD_BUCKET, f"{job_id}/")
    delete_prefix(settings.RESULTS_BUCKET, f"jobs/{job_id}/")


# ---------------------------------------------------------------------------
# Firestore (job status)
# ---------------------------------------------------------------------------
def job_document(job_id):
    """Points at one job's Firestore document. In: the job id. Out: the document reference."""
    collection = firestore_client.collection(settings.FIRESTORE_COLLECTION)
    return collection.document(job_id)


def save_job(job_id, values):
    """Creates (or replaces) a job record.
    In: the job id and a dictionary of values. Out: nothing.
    A creation time is added so old jobs can be found and removed."""
    record = dict(values)
    record["created_at"] = firestore.SERVER_TIMESTAMP
    document = job_document(job_id)
    document.set(record)


def update_job(job_id, values):
    """Changes some fields of a job record. In: the job id and the fields. Out: nothing."""
    document = job_document(job_id)
    document.update(values)


def load_job(job_id):
    """Reads a job record. In: the job id. Out: a dictionary, or None if there is no such job."""
    document = job_document(job_id)
    snapshot = document.get()
    if not snapshot.exists:
        return None
    return snapshot.to_dict()


def add_log_line(job_id, message):
    """Adds one progress message to a job (shown live on the upload page).
    In: the job id and the message. Out: nothing."""
    document = job_document(job_id)
    document.update({"log": firestore.ArrayUnion([message])})


def delete_job_record(job_id):
    """Removes a job record. In: the job id. Out: nothing."""
    document = job_document(job_id)
    document.delete()


# ---------------------------------------------------------------------------
# Cloud Run Jobs (the worker)
# ---------------------------------------------------------------------------
def start_worker(job_id):
    """Starts one run of the worker (a Cloud Run Job) for this job.
    In: the job id. Out: nothing (the API does not wait; the worker reports to Firestore).
    The job id is passed to the worker as the environment variable JOB_ID."""
    jobs_client = run_v2.JobsClient()
    worker_name = (f"projects/{settings.PROJECT_ID}/locations/{settings.REGION}/jobs/"
                   f"{settings.WORKER_JOB_NAME}")
    job_id_variable = run_v2.EnvVar(name="JOB_ID", value=job_id)
    container_change = run_v2.RunJobRequest.Overrides.ContainerOverride(env=[job_id_variable])
    overrides = run_v2.RunJobRequest.Overrides(container_overrides=[container_change])
    run_request = run_v2.RunJobRequest(name=worker_name, overrides=overrides)
    jobs_client.run_job(request=run_request)
