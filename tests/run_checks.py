"""Runs every test upload and prints PASS or FAIL:   python tests/run_checks.py

Run python tests/make_test_files.py first. Each test file goes through exactly what the
dashboard's upload page does:
    1. guess the columns and reject wide files      (upload_check)
    2. check the readings (and consumers)           (upload_check)
    3. run the analysis into its own folder         (pipeline.run_all)
    4. open the dashboard on the results            (Streamlit's test runner, no browser)

A valid file PASSES if the run finishes and the dashboard opens without an error.
An invalid file PASSES if it is stopped with a clear message (and nothing crashes).

Call graph:
    main()
      '- run_one_case(case)
            |- check_upload(readings_path, consumers_path)
            |- pipeline.run_all(...)
            '- open_dashboard(results_folder)
"""
import shutil
import sys
from pathlib import Path

import pandas as pd

THIS_FILE = Path(__file__)
TESTS_FOLDER = THIS_FILE.resolve().parent
PROJECT_FOLDER = TESTS_FOLDER.parent
sys.path.insert(0, str(PROJECT_FOLDER))

from src import config, pipeline, upload_check  # noqa: E402  (after the path fix above)

FILES_FOLDER = PROJECT_FOLDER / "tests" / "files"
OUTPUT_FOLDER = PROJECT_FOLDER / "tests" / "output"
APP_PATH = PROJECT_FOLDER / "dashboard" / "app.py"

# Each case: file, consumers file (or None), what should happen, and what to look for.
CASES = [
    {"name": "hourly readings", "file": "hourly.csv", "consumers": "consumers.csv",
     "expect": "run", "minutes": 60},
    {"name": "15-minute readings", "file": "quarter_hourly.csv", "consumers": "consumers.csv",
     "expect": "run", "minutes": 15},
    {"name": "other column names (LCLid, tstp, energy)", "file": "renamed_columns.csv",
     "consumers": "consumers.csv", "expect": "run", "minutes": 30},
    {"name": "no consumers file", "file": "no_consumers.csv", "consumers": None,
     "expect": "run", "minutes": 30, "areas_unavailable": True},
    {"name": "only 20 days", "file": "only_20_days.csv", "consumers": None,
     "expect": "reject", "message": "days"},
    {"name": "only 10 customers", "file": "only_10_customers.csv", "consumers": None,
     "expect": "reject", "message": "customers"},
    {"name": "missing kWh column", "file": "missing_kwh.csv", "consumers": None,
     "expect": "reject", "message": "kWh"},
    {"name": "text in the kWh column", "file": "text_in_kwh.csv", "consumers": None,
     "expect": "reject", "message": "text"},
    {"name": "wide format", "file": "wide_format.csv", "consumers": None,
     "expect": "reject", "message": "WIDE"},
]


def check_upload(readings_path, consumers_path):
    """Does the same checks as the upload page.
    In: the readings file and the consumers file (or None).
    Out: (list of error messages, checked readings table or None, checked consumers or None)."""
    raw_readings = pd.read_csv(readings_path, dtype=str)
    guesses = upload_check.guess_readings_columns(list(raw_readings.columns))
    first_rows = raw_readings.head(200)
    if upload_check.looks_wide(first_rows, guesses):
        return ["This file looks like WIDE format: one column per customer."], None, None

    limits = upload_check.make_limits(config.default_settings())
    readings_result = upload_check.check_readings(raw_readings, guesses, limits)
    if len(readings_result["errors"]) > 0:
        return readings_result["errors"], None, None

    consumers_table = None
    if consumers_path is not None:
        raw_consumers = pd.read_csv(consumers_path, dtype=str)
        consumer_guesses = upload_check.guess_consumers_columns(list(raw_consumers.columns))
        meter_ids = list(readings_result["table"]["consumer_id"].unique())
        consumers_result = upload_check.check_consumers(raw_consumers, consumer_guesses, meter_ids)
        if len(consumers_result["errors"]) > 0:
            return consumers_result["errors"], None, None
        consumers_table = consumers_result["table"]
    return [], readings_result["table"], consumers_table


def open_dashboard(results_folder):
    """Opens the dashboard on one results folder, without a browser.
    In: the results folder. Out: (list of error texts, all text shown on the page)."""
    from streamlit.testing.v1 import AppTest
    app_test = AppTest.from_file(str(APP_PATH), default_timeout=180)
    app_test.session_state["upload_results_folder"] = str(results_folder)
    app_test.session_state["dataset"] = "My upload"
    app_test.session_state["upload_name"] = results_folder.parent.name
    app_test.run()
    errors = []
    for exception in app_test.exception:
        errors.append(str(exception.value))
    page_text = []
    for block in app_test.markdown:
        page_text.append(block.value)
    for block in app_test.info:
        page_text.append(block.value)
    for block in app_test.caption:
        page_text.append(block.value)
    return errors, " ".join(page_text)


def run_one_case(case):
    """Runs one test case. In: the case dictionary. Out: (True for PASS, a short detail)."""
    readings_path = FILES_FOLDER / case["file"]
    consumers_path = None
    if case["consumers"] is not None:
        consumers_path = FILES_FOLDER / case["consumers"]

    try:
        errors, readings_table, consumers_table = check_upload(readings_path, consumers_path)
    except Exception as problem:  # a crash is always a FAIL
        return False, f"crashed during the checks: {problem}"

    if case["expect"] == "reject":
        if len(errors) == 0:
            return False, "was accepted but should have been rejected"
        message = " ".join(errors)
        if case["message"].lower() not in message.lower():
            return False, f"rejected, but with an unexpected message: {message}"
        return True, f"rejected with: {errors[0]}"

    if len(errors) > 0:
        return False, f"was rejected but should run: {errors[0]}"

    case_folder = OUTPUT_FOLDER / case["file"].replace(".csv", "")
    shutil.rmtree(case_folder, ignore_errors=True)
    case_folder.mkdir(parents=True)
    work_readings = case_folder / "readings.csv"
    readings_table.to_csv(work_readings, index=False)
    work_consumers = None
    if consumers_table is not None:
        work_consumers = case_folder / "consumers.csv"
        consumers_table.to_csv(work_consumers, index=False)

    try:
        summary = pipeline.run_all(work_readings, work_consumers, case_folder / "results",
                                   progress=stay_quiet)
    except Exception as problem:  # a crash is always a FAIL
        return False, f"the analysis crashed: {problem}"
    finally:
        work_readings.unlink()
        if work_consumers is not None:
            work_consumers.unlink()

    if summary["minutes_per_reading"] != case["minutes"]:
        return False, f"interval read as {summary['minutes_per_reading']} minutes"

    dashboard_errors, page_text = open_dashboard(case_folder / "results")
    if len(dashboard_errors) > 0:
        return False, f"the dashboard showed an error: {dashboard_errors[0]}"
    if case.get("areas_unavailable", False):
        if "Area views are unavailable" not in page_text:
            return False, "the dashboard did not say that area views are unavailable"
    detail = (f"ran: {summary['customers']} customers, every {summary['minutes_per_reading']} "
              f"minutes, {summary['flagged']} flagged, dashboard opened")
    if case.get("areas_unavailable", False):
        detail = detail + ", says area views are unavailable"
    return True, detail


def stay_quiet(message):
    """Swallows progress messages during tests. In: a message. Out: nothing."""
    return None


def main():
    """Runs every case and prints PASS/FAIL. In: nothing. Out: nothing (exit code 1 on a FAIL)."""
    if not FILES_FOLDER.exists():
        print("No test files found. Run:  python tests/make_test_files.py")
        sys.exit(1)
    failures = 0
    for case in CASES:
        passed, detail = run_one_case(case)
        if passed:
            verdict = "PASS"
        else:
            verdict = "FAIL"
            failures = failures + 1
        print(f"{verdict}  {case['name']:<42} expected {case['expect']:<6}  {detail}")
    print(f"\n{len(CASES) - failures} of {len(CASES)} checks passed.")
    if failures > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
