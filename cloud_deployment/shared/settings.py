"""Cloud settings, read from environment variables (set when the service is deployed).

Nothing secret lives here: Cloud Run gives each service its own Google identity (a
"service account"), so no passwords or key files are needed.
The values are listed in ../config/env.example.

Call graph:
    read_setting(name, default)
"""
import os


def read_setting(name, default):
    """Reads one environment variable.
    In: its name and the value to use when it is not set. Out: the value (text)."""
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value


PROJECT_ID = read_setting("PROJECT_ID", "")
REGION = read_setting("REGION", "asia-south1")
UPLOAD_BUCKET = read_setting("UPLOAD_BUCKET", "")          # raw uploads (deleted after the run)
RESULTS_BUCKET = read_setting("RESULTS_BUCKET", "")        # result tables per job
WORKER_JOB_NAME = read_setting("WORKER_JOB_NAME", "meter-worker")
DASHBOARD_URL = read_setting("DASHBOARD_URL", "")          # e.g. https://meter-dashboard-xxxx.a.run.app
FIRESTORE_COLLECTION = read_setting("FIRESTORE_COLLECTION", "jobs")
MAX_UPLOAD_MB = int(read_setting("MAX_UPLOAD_MB", "300"))  # about 5 million rows
UPLOAD_LINK_MINUTES = int(read_setting("UPLOAD_LINK_MINUTES", "15"))
