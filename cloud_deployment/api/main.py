"""The upload API: lets users send their own meter readings and follow the analysis.

It does NOT run the analysis itself (that can take minutes and lots of memory). It:
    1. creates a job and gives the browser short-lived links (signed URLs) to put the CSV
       files straight into a Cloud Storage bucket (this avoids Cloud Run's 32 MB request limit),
    2. starts the worker (a Cloud Run Job) for that job,
    3. reports the job's status and progress messages (kept in Firestore),
    4. lets a user delete their job and results.

Endpoints:
    GET    /                          the upload page (static/upload.html)
    GET    /api/health                "ok" (for checks)
    POST   /api/jobs                  create a job -> job id + upload links
    POST   /api/jobs/{job_id}/start   check the files arrived, then start the worker
    GET    /api/jobs/{job_id}         status, progress messages, errors, dashboard link
    DELETE /api/jobs/{job_id}         delete the job, its uploads and its results

Call graph:
    create_job(request)          -> gcp_helpers.new_job_id(), gcp_helpers.signed_upload_url(),
                                    gcp_helpers.save_job()
    start_job(job_id, request)   -> gcp_helpers.load_job(), gcp_helpers.object_size_mb(),
                                    check_settings(), gcp_helpers.update_job(),
                                    gcp_helpers.start_worker()
    job_status(job_id)           -> gcp_helpers.load_job()
    delete_job(job_id)           -> gcp_helpers.delete_job_files(), gcp_helpers.delete_job_record()
"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import gcp_helpers
import settings

app = FastAPI(title="Smart Meter Analytics - upload API")
THIS_FILE = Path(__file__)
API_FOLDER = THIS_FILE.resolve().parent
STATIC_FOLDER = API_FOLDER / "static"

# The thresholds a user may change (the same five as the dashboard's "Advanced settings"),
# with the smallest and largest value allowed for each.
ALLOWED_SETTINGS = {
    "min_change_size": (0.10, 0.60),
    "peer_z_limit": (2.0, 6.0),
    "zero_days_in_a_row": (2, 14),
    "high_energy_percentile": (75, 99),
    "evening_excess_ratio": (1.10, 2.00),
}


class CreateJobRequest(BaseModel):
    """What the browser sends to create a job."""
    has_consumers_file: bool = False


class StartJobRequest(BaseModel):
    """What the browser sends to start a job.
    column_mapping is optional: {"consumer_id": "LCLid", "timestamp": "tstp", "kwh": "energy"}.
    Without it, the worker guesses the columns (like the dashboard's upload page)."""
    column_mapping: dict = {}
    settings: dict = {}


def check_settings(chosen_settings):
    """Keeps only allowed settings, inside their allowed range.
    In: the settings the user sent. Out: a clean dictionary (may be empty).
    Raises an HTTP 400 error with a clear message for anything not allowed."""
    clean_settings = {}
    for setting_name in chosen_settings:
        if setting_name not in ALLOWED_SETTINGS:
            raise HTTPException(status_code=400, detail=f"Unknown setting: {setting_name}")
        smallest, largest = ALLOWED_SETTINGS[setting_name]
        value = float(chosen_settings[setting_name])
        if value < smallest or value > largest:
            raise HTTPException(status_code=400,
                                detail=f"{setting_name} must be between {smallest} and {largest}")
        if setting_name in ("zero_days_in_a_row", "high_energy_percentile"):
            value = int(value)
        clean_settings[setting_name] = value
    return clean_settings


@app.get("/")
def upload_page():
    """The upload page. In: nothing. Out: the HTML file."""
    return FileResponse(STATIC_FOLDER / "upload.html")


@app.get("/api/health")
def health():
    """A simple check that the API is running. In: nothing. Out: {"status": "ok"}."""
    return {"status": "ok"}


@app.post("/api/jobs")
def create_job(request: CreateJobRequest):
    """Creates a job and the links to upload its files.
    In: whether a consumers file will also be sent.
    Out: the job id, the upload link(s) (valid for a few minutes) and the size limit."""
    job_id = gcp_helpers.new_job_id()
    readings_object = f"{job_id}/readings.csv"
    upload_links = {"readings": gcp_helpers.signed_upload_url(readings_object)}
    consumers_object = None
    if request.has_consumers_file:
        consumers_object = f"{job_id}/consumers.csv"
        upload_links["consumers"] = gcp_helpers.signed_upload_url(consumers_object)

    gcp_helpers.save_job(job_id, {
        "status": "waiting_for_files",
        "readings_object": readings_object,
        "consumers_object": consumers_object,
        "log": [],
        "errors": [],
        "warnings": [],
    })
    return {"job_id": job_id, "upload_links": upload_links,
            "max_upload_mb": settings.MAX_UPLOAD_MB}


@app.post("/api/jobs/{job_id}/start")
def start_job(job_id: str, request: StartJobRequest):
    """Starts the analysis once the files are in the bucket.
    In: the job id, an optional column mapping and optional settings.
    Out: {"job_id": ..., "status": "queued"}."""
    job = gcp_helpers.load_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job.")
    if job["status"] != "waiting_for_files":
        raise HTTPException(status_code=409, detail=f"This job is already {job['status']}.")

    readings_size = gcp_helpers.object_size_mb(settings.UPLOAD_BUCKET, job["readings_object"])
    if readings_size is None:
        raise HTTPException(status_code=400, detail="The readings file has not arrived yet.")
    if readings_size > settings.MAX_UPLOAD_MB:
        raise HTTPException(status_code=400,
                            detail=f"The file is {readings_size:.0f} MB; the limit is "
                                   f"{settings.MAX_UPLOAD_MB} MB.")
    if job["consumers_object"] is not None:
        consumers_size = gcp_helpers.object_size_mb(settings.UPLOAD_BUCKET, job["consumers_object"])
        if consumers_size is None:
            raise HTTPException(status_code=400, detail="The consumers file has not arrived yet.")

    clean_settings = check_settings(request.settings)
    gcp_helpers.update_job(job_id, {
        "status": "queued",
        "column_mapping": request.column_mapping,
        "settings": clean_settings,
    })
    gcp_helpers.start_worker(job_id)
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    """Reports how a job is doing.
    In: the job id.
    Out: status (waiting_for_files, queued, running, done, failed), progress messages,
         errors, warnings, a short summary and, when done, the dashboard link."""
    job = gcp_helpers.load_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job.")
    answer = {
        "job_id": job_id,
        "status": job.get("status"),
        "log": job.get("log", []),
        "errors": job.get("errors", []),
        "warnings": job.get("warnings", []),
        "summary": job.get("summary", {}),
    }
    if job.get("status") == "done":
        answer["dashboard_url"] = f"{settings.DASHBOARD_URL}/?job={job_id}"
    return answer


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    """Deletes a job: its uploaded files, its results and its record.
    In: the job id. Out: {"deleted": job_id}."""
    job = gcp_helpers.load_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job.")
    gcp_helpers.delete_job_files(job_id)
    gcp_helpers.delete_job_record(job_id)
    return {"deleted": job_id}
