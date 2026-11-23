"""Lets the dashboard show ONE uploaded job's results when it runs on Google Cloud.

The dashboard already knows how to read a results folder (dashboard/data.py). In the cloud,
each job's results live in Cloud Storage at gs://RESULTS_BUCKET/jobs/<job_id>/. This file:
    1. reads the job id from the page address:  https://<dashboard>/?job=<job_id>
    2. copies that job's result files to a temporary folder inside the container (once)
    3. gives that folder to data.py, so the whole dashboard shows the job.

Copy this file to dashboard/cloud_results.py and follow INTEGRATION.md (a few lines in
data.py and app.py). Without a ?job=... address the dashboard keeps showing the demo data.

Call graph:
    job_id_from_address()
    is_valid_job_id(job_id)
    job_results_folder(job_id)       -> download_job_results(job_id, version)
    download_job_results(...)        -> google.cloud.storage (list + download)
"""
import os
import tempfile
from pathlib import Path

import streamlit as st
from google.cloud import storage

RESULTS_BUCKET = os.environ.get("RESULTS_BUCKET", "")
LOCAL_CACHE_FOLDER = Path(tempfile.gettempdir()) / "meter_job_results"


def is_valid_job_id(job_id):
    """Checks that a job id looks like one the API makes (32 letters/digits).
    In: the text from the address. Out: True or False.
    Why: the id becomes part of a folder and bucket path, so odd text must be refused."""
    if len(job_id) != 32:
        return False
    allowed = "0123456789abcdef"
    for character in job_id:
        if character not in allowed:
            return False
    return True


def job_id_from_address():
    """Reads ?job=<id> from the page address.
    In: nothing. Out: the job id, or None when there is none (or it is not valid)."""
    job_id = st.query_params.get("job")
    if job_id is None:
        return None
    job_id = job_id.strip()
    if not is_valid_job_id(job_id):
        return None
    return job_id


@st.cache_resource(ttl=3600, max_entries=50)
def download_job_results(job_id, version):
    """Copies one job's result files from Cloud Storage to a local folder (once per hour).
    In: the job id and a version number (only part of the cache key).
    Out: the local folder, or None if the job has no results (wrong id, or deleted)."""
    local_folder = LOCAL_CACHE_FOLDER / job_id
    local_folder.mkdir(parents=True, exist_ok=True)
    client = storage.Client()
    bucket = client.bucket(RESULTS_BUCKET)
    file_count = 0
    for blob in client.list_blobs(bucket, prefix=f"jobs/{job_id}/"):
        file_name = Path(blob.name).name
        blob.download_to_filename(str(local_folder / file_name))
        file_count = file_count + 1
    if file_count == 0:
        return None
    return local_folder


def job_results_folder(job_id):
    """Gives the local folder holding a job's results.
    In: the job id. Out: a pathlib.Path, or None if there are no results for it."""
    return download_job_results(job_id, 1)
