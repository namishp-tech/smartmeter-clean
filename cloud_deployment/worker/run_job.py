"""The worker: runs the analysis for ONE uploaded job (started by the API as a Cloud Run Job).

It reuses the project's own code unchanged:
    src/upload_check.py   the same checks as the dashboard's upload page
    src/pipeline.py       the same run_all() as python run_pipeline.py

Steps:
    1. read the job record (Firestore) - JOB_ID comes from an environment variable
    2. download the uploaded CSV(s) from the upload bucket to a temporary folder
    3. check them (long format? columns? interval? days? customers?) - stop with clear messages
    4. run pipeline.run_all(), sending each progress message to Firestore
    5. copy the result tables to gs://RESULTS_BUCKET/jobs/<job_id>/
    6. ALWAYS delete the raw upload (bucket and local copy), even if something failed
    7. mark the job "done" (with a summary) or "failed" (with the reason)

Call graph:
    main()
      |- gcp_helpers.load_job()
      |- download_inputs(job, work_folder)          -> gcp_helpers.download_object()
      |- check_inputs(job, work_folder)             -> upload_check.guess_readings_columns(),
      |                                                upload_check.looks_wide(),
      |                                                upload_check.check_readings(),
      |                                                upload_check.check_consumers()
      |- pipeline.run_all(..., progress=report)     -> gcp_helpers.add_log_line()
      |- gcp_helpers.upload_folder()
      |- gcp_helpers.delete_prefix()                (the raw upload)
      '- gcp_helpers.update_job()
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pandas as pd

# The Docker image copies the project's src/ folder next to this file.
THIS_FILE = Path(__file__)
APP_FOLDER = THIS_FILE.resolve().parent
sys.path.insert(0, str(APP_FOLDER))

from src import config, pipeline, upload_check  # noqa: E402  (after the path fix above)

import gcp_helpers  # noqa: E402
import settings  # noqa: E402


class UploadProblem(Exception):
    """A problem with the user's file (shown to the user as it is)."""


def download_inputs(job, work_folder):
    """Copies the uploaded files from the bucket to the temporary folder.
    In: the job record and the temporary folder.
    Out: (readings path, consumers path or None)."""
    readings_path = work_folder / "raw_readings.csv"
    found = gcp_helpers.download_object(settings.UPLOAD_BUCKET, job["readings_object"],
                                        readings_path)
    if not found:
        raise UploadProblem("The readings file was not found. Please upload it again.")
    consumers_path = None
    if job.get("consumers_object") is not None:
        consumers_path = work_folder / "raw_consumers.csv"
        found = gcp_helpers.download_object(settings.UPLOAD_BUCKET, job["consumers_object"],
                                            consumers_path)
        if not found:
            raise UploadProblem("The consumers file was not found. Please upload it again.")
    return readings_path, consumers_path


def check_inputs(job, readings_path, consumers_path, work_folder):
    """Checks the uploaded files exactly like the dashboard's upload page does, and writes
    clean copies with the standard column names.
    In: the job record, the downloaded files and the temporary folder.
    Out: (clean readings path, clean consumers path or None, list of warnings)."""
    raw_readings = pd.read_csv(readings_path, dtype=str)
    guesses = upload_check.guess_readings_columns(list(raw_readings.columns))
    chosen_mapping = job.get("column_mapping", {})
    for standard_name in chosen_mapping:
        if chosen_mapping[standard_name]:
            guesses[standard_name] = chosen_mapping[standard_name]

    first_rows = raw_readings.head(200)
    if upload_check.looks_wide(first_rows, guesses):
        raise UploadProblem(
            "This file looks like WIDE format: one column per customer. Please upload LONG "
            "format: one row per customer per time, with customer ID, date-time and kWh columns.")

    limits = upload_check.make_limits(config.default_settings())
    readings_result = upload_check.check_readings(raw_readings, guesses, limits)
    if len(readings_result["errors"]) > 0:
        raise UploadProblem(" ".join(readings_result["errors"]))
    warnings = list(readings_result["warnings"]) + list(readings_result["notes"])

    clean_readings_path = work_folder / "readings.csv"
    readings_table = readings_result["table"]
    readings_table.to_csv(clean_readings_path, index=False)

    clean_consumers_path = None
    if consumers_path is not None:
        raw_consumers = pd.read_csv(consumers_path, dtype=str)
        consumer_guesses = upload_check.guess_consumers_columns(list(raw_consumers.columns))
        meter_ids = list(readings_table["consumer_id"].unique())
        consumers_result = upload_check.check_consumers(raw_consumers, consumer_guesses, meter_ids)
        if len(consumers_result["errors"]) > 0:
            raise UploadProblem(" ".join(consumers_result["errors"]))
        warnings = warnings + list(consumers_result["warnings"])
        clean_consumers_path = work_folder / "consumers.csv"
        consumers_table = consumers_result["table"]
        consumers_table.to_csv(clean_consumers_path, index=False)
    return clean_readings_path, clean_consumers_path, warnings


def make_summary_safe(summary):
    """Turns the pipeline summary into plain numbers and text that Firestore can store.
    In: the summary dictionary from pipeline.run_all. Out: a cleaned copy."""
    safe_summary = {}
    for key in summary:
        value = summary[key]
        if isinstance(value, dict):
            inner = {}
            for inner_key in value:
                inner[str(inner_key)] = int(value[inner_key])
            safe_summary[key] = inner
        elif isinstance(value, (bool, str)) or value is None:
            safe_summary[key] = value
        elif isinstance(value, int):
            safe_summary[key] = int(value)
        else:
            safe_summary[key] = float(value)
    return safe_summary


def main():
    """Runs one job from start to end. In: nothing (reads JOB_ID). Out: nothing."""
    job_id = os.environ.get("JOB_ID", "")
    job = gcp_helpers.load_job(job_id)
    if job is None:
        print(f"No job record for JOB_ID={job_id!r}; nothing to do.")
        return

    def report(message):
        """Sends one progress message to the job record (and to the Cloud Run log).
        In: the message. Out: nothing."""
        if message.strip() == "":
            return
        print(message)
        gcp_helpers.add_log_line(job_id, message)

    work_folder = Path(tempfile.mkdtemp(prefix=f"job_{job_id}_"))
    gcp_helpers.update_job(job_id, {"status": "running"})
    try:
        report("Downloading your files")
        readings_path, consumers_path = download_inputs(job, work_folder)
        report("Checking your files")
        clean_readings, clean_consumers, warnings = check_inputs(job, readings_path,
                                                                 consumers_path, work_folder)
        gcp_helpers.update_job(job_id, {"warnings": warnings})
        # The raw files are no longer needed: remove the local copies straight away.
        readings_path.unlink()
        if consumers_path is not None:
            consumers_path.unlink()

        results_folder = work_folder / "results"
        summary = pipeline.run_all(clean_readings, clean_consumers, results_folder,
                                   settings=job.get("settings", {}), answer_key_path=None,
                                   csv_folder=None, progress=report)
        report("Saving the results")
        gcp_helpers.upload_folder(results_folder, settings.RESULTS_BUCKET, f"jobs/{job_id}")
        gcp_helpers.update_job(job_id, {"status": "done", "summary": make_summary_safe(summary)})
        report("Finished")
    except UploadProblem as problem:
        gcp_helpers.update_job(job_id, {"status": "failed", "errors": [str(problem)]})
    except Exception as problem:  # anything unexpected: tell the user, keep details in the log
        print(f"Unexpected error in job {job_id}: {problem!r}")
        gcp_helpers.update_job(job_id, {
            "status": "failed",
            "errors": ["The analysis stopped unexpectedly. Please check the file format and try "
                       "again; if it keeps happening, contact the administrator with job id "
                       f"{job_id}."],
        })
    finally:
        # Privacy: the raw upload is ALWAYS removed, whatever happened above.
        gcp_helpers.delete_prefix(settings.UPLOAD_BUCKET, f"{job_id}/")
        shutil.rmtree(work_folder, ignore_errors=True)


if __name__ == "__main__":
    main()
