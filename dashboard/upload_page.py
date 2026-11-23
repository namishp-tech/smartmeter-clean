"""The "Upload your data" tab: run the same analysis on your own meter readings.

Steps on the page:
    1. Read the privacy note; download a template or the format guide if needed.
    2. Upload a readings CSV (long format) and, optionally, a consumers CSV.
    3. Check the first 20 rows and the column mapping (guessed automatically).
    4. Optionally change the thresholds under "Advanced settings".
    5. Run: every pipeline step reports its progress. Results go to a folder for this
       session only (outputs/uploads/<random id>/); the uploaded data written for the run is
       deleted as soon as the run finishes, and old upload folders are removed when a new
       session starts.
    6. The data-quality report ("How it was built") is shown for the upload, and the
       "Dataset" selector at the top switches the whole dashboard to it.

Call graph:
    remove_old_uploads_once()
    show_upload_tab(show_report)
      |- show_privacy_note()
      |- show_templates()                     -> upload_check.make_sample_readings/consumers()
      |- read_uploaded_csv(uploaded, state_key)
      |- show_readings_step(uploaded)         -> upload_check.guess_readings_columns(),
      |                                          upload_check.looks_wide(), count_rows_in_bytes()
      |- show_consumers_step(uploaded)        -> upload_check.guess_consumers_columns()
      |- show_mapping_choice(...)
      |- show_advanced_settings()             -> describe_change_size()
      |- check_and_run(...)                   -> upload_check.check_readings(),
      |     |                                    upload_check.check_consumers()
      |     '- run_analysis(...)              -> make_session_folder(), pipeline.run_all()
      '- show_last_run(show_report)
"""
import io
import shutil
import time
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st

import data
from src import config, pipeline, reporting, upload_check

UPLOADS_FOLDER = config.OUTPUT_FOLDER / "uploads"
# Upload folders older than this are left over from an earlier session and are removed.
# (A few minutes of grace protects a run that another open browser tab is doing right now.)
OLD_UPLOAD_MINUTES = 10
NO_COLUMN = "(none)"

# The advanced settings: (setting name, label, default) - defaults match the demo run.
CHANGE_SIZE_OPTIONS = [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50, 0.60]


# ---------------------------------------------------------------------------
# Folders: one per session, nothing kept between sessions
# ---------------------------------------------------------------------------
def remove_old_uploads_once():
    """Removes upload folders left by earlier sessions, once per browser session.
    In: nothing. Out: nothing."""
    if st.session_state.get("old_uploads_checked", False):
        return
    st.session_state["old_uploads_checked"] = True
    if not UPLOADS_FOLDER.exists():
        return
    now = time.time()
    for folder in UPLOADS_FOLDER.iterdir():
        if not folder.is_dir():
            continue
        age_minutes = (now - folder.stat().st_mtime) / 60
        if age_minutes > OLD_UPLOAD_MINUTES:
            shutil.rmtree(folder, ignore_errors=True)


def make_session_folder():
    """Gives this session's own upload folder, making it on first use.
    In: nothing. Out: the folder path (outputs/uploads/<random id>)."""
    if "upload_folder" not in st.session_state:
        random_id = uuid.uuid4().hex[:12]
        st.session_state["upload_folder"] = str(UPLOADS_FOLDER / random_id)
    folder = Path(st.session_state["upload_folder"])
    folder.mkdir(parents=True, exist_ok=True)
    return folder


# ---------------------------------------------------------------------------
# Small page pieces
# ---------------------------------------------------------------------------
def show_privacy_note():
    """Shows how uploaded data is handled. In: nothing. Out: nothing."""
    st.info("**Privacy:** files are processed on this computer only. The uploaded data is "
            "deleted as soon as the analysis finishes, and nothing is kept after this browser "
            "session ends. Please use anonymised IDs: no names, addresses or phone numbers.")


def show_templates():
    """Shows download buttons for the two templates and the format guide.
    In: nothing. Out: nothing."""
    readings_template = upload_check.make_sample_readings()
    consumers_template = upload_check.make_sample_consumers()
    readings_csv = readings_template.to_csv(index=False)
    consumers_csv = consumers_template.to_csv(index=False)
    first_column, second_column, third_column = st.columns(3)
    with first_column:
        st.download_button("Sample readings CSV", data=readings_csv,
                           file_name="sample_readings.csv", mime="text/csv", width="stretch")
    with second_column:
        st.download_button("Sample consumers CSV", data=consumers_csv,
                           file_name="sample_consumers.csv", mime="text/csv", width="stretch")
    with third_column:
        st.download_button("Format guide (1 page)", data=upload_check.FORMAT_GUIDE,
                           file_name="upload_format_guide.md", mime="text/markdown",
                           width="stretch")


def read_uploaded_csv(uploaded, state_key):
    """Reads an uploaded CSV once and keeps it in this session's memory.
    In: the uploaded file and a name to keep it under. Out: the table.
    Reading a large file takes time, so it is only read again when a new file arrives."""
    file_marker = f"{uploaded.name}-{uploaded.size}"
    if st.session_state.get(state_key + "_marker") != file_marker:
        file_bytes = uploaded.getvalue()
        table = pd.read_csv(io.BytesIO(file_bytes), dtype=str, keep_default_na=True)
        st.session_state[state_key] = table
        st.session_state[state_key + "_marker"] = file_marker
    return st.session_state[state_key]


def show_mapping_choice(label, columns, guess, key, required):
    """Shows one "which column is this?" selector.
    In: the label, the file's columns, the guessed column, a widget key, and whether the
        column is required. Out: the chosen column name, or None."""
    options = []
    if not required:
        options.append(NO_COLUMN)
    for column in columns:
        options.append(column)
    if key not in st.session_state or st.session_state[key] not in options:
        if guess is not None:
            st.session_state[key] = guess
        else:
            st.session_state[key] = options[0]
    choice = st.selectbox(label, options=options, key=key)
    if choice == NO_COLUMN:
        return None
    return choice


def describe_change_size(change_size):
    """Text for one option of the "smallest change" slider.
    In: the log-scale setting, e.g. 0.30. Out: text such as "0.30: 35% up / 26% down"."""
    return f"{change_size:.2f}: " + reporting.describe_change_size(change_size)


def set_default_settings():
    """Puts the advanced-settings sliders back to the demo values.
    In: nothing. Out: nothing."""
    defaults = config.default_settings()
    st.session_state["setting_min_change_size"] = defaults["min_change_size"]
    st.session_state["setting_peer_z_limit"] = defaults["peer_z_limit"]
    st.session_state["setting_zero_days_in_a_row"] = defaults["zero_days_in_a_row"]
    st.session_state["setting_high_energy_percentile"] = defaults["high_energy_percentile"]
    st.session_state["setting_evening_excess_ratio"] = defaults["evening_excess_ratio"]


def show_advanced_settings():
    """Shows the "Advanced settings" sliders.
    In: nothing. Out: a dictionary of the chosen settings (the pipeline's setting names)."""
    if "setting_min_change_size" not in st.session_state:
        set_default_settings()
    with st.expander("Advanced settings (defaults match the demo)"):
        st.caption("These are the hand-picked thresholds. Changing them and pressing "
                   "'Re-run with these settings' runs the analysis again on your upload.")
        first_column, second_column = st.columns(2)
        with first_column:
            st.select_slider("Smallest change that counts (jumps and drops)",
                             options=CHANGE_SIZE_OPTIONS, format_func=describe_change_size,
                             key="setting_min_change_size")
            st.slider("Far outside similar customers: score needed", min_value=2.0,
                      max_value=6.0, step=0.5, key="setting_peer_z_limit",
                      help="How many times the usual spread of changes in a group a change "
                           "must be before it is flagged.")
            st.slider("Zero days in a row before a zero-usage flag", min_value=2, max_value=14,
                      step=1, key="setting_zero_days_in_a_row")
        with second_column:
            st.slider("High-energy cut-off (percentile within peers)", min_value=75,
                      max_value=99, step=1, key="setting_high_energy_percentile")
            st.slider("Evening advice: evening share vs peers (times)", min_value=1.10,
                      max_value=2.00, step=0.05, key="setting_evening_excess_ratio")
            st.button("Back to demo defaults", on_click=set_default_settings)
    chosen = {
        "min_change_size": float(st.session_state["setting_min_change_size"]),
        "peer_z_limit": float(st.session_state["setting_peer_z_limit"]),
        "zero_days_in_a_row": int(st.session_state["setting_zero_days_in_a_row"]),
        "high_energy_percentile": int(st.session_state["setting_high_energy_percentile"]),
        "evening_excess_ratio": round(float(st.session_state["setting_evening_excess_ratio"]), 2),
    }
    return chosen


def show_messages(result):
    """Shows the errors, warnings and notes of a check, in friendly boxes.
    In: a check result dictionary. Out: nothing."""
    for message in result["errors"]:
        st.error(message)
    for message in result["warnings"]:
        st.warning(message)
    for message in result["notes"]:
        st.caption(message)


# ---------------------------------------------------------------------------
# Upload steps
# ---------------------------------------------------------------------------
def show_readings_step(uploaded):
    """Shows the readings preview and column mapping.
    In: the uploaded readings file.
    Out: (the whole file as a table, the column mapping), or (None, None) if the file
         cannot be used (too big, unreadable, or wide format)."""
    file_bytes = uploaded.getvalue()
    row_count = upload_check.count_rows_in_bytes(file_bytes)
    limits = upload_check.make_limits(config.default_settings())
    if row_count > limits["max_rows"]:
        st.error(f"The file has about {row_count:,} rows; the limit is {limits['max_rows']:,}. "
                 "Large files make this laptop-based tool slow, so please split the file "
                 "(for example by area) or shorten the period.")
        return None, None
    try:
        raw_table = read_uploaded_csv(uploaded, "raw_readings")
    except Exception as problem:  # any reading problem becomes a message, not a crash
        st.error(f"The file could not be read as a CSV: {problem}")
        return None, None

    st.markdown("**First 20 rows of your readings file**")
    first_rows = raw_table.head(20)
    st.dataframe(first_rows, hide_index=True)

    guesses = upload_check.guess_readings_columns(list(raw_table.columns))
    first_sample = raw_table.head(200)
    if upload_check.looks_wide(first_sample, guesses):
        st.error("This file looks like WIDE format: one column per customer. The analysis needs "
                 "LONG format: one row per customer per time, with three columns "
                 "(customer ID, date and time, kWh). Reshape the file (for example with "
                 "'unpivot' in Excel Power Query, or pandas melt) and upload it again. The "
                 "sample readings CSV shows the expected layout.")
        return None, None

    st.markdown("**Which column is which?** (guessed automatically; change if wrong)")
    columns = list(raw_table.columns)
    id_column, time_column, kwh_column = st.columns(3)
    with id_column:
        id_choice = show_mapping_choice("Customer (meter) ID", columns, guesses["consumer_id"],
                                        "map_consumer_id", True)
    with time_column:
        time_choice = show_mapping_choice("Date and time", columns, guesses["timestamp"],
                                          "map_timestamp", True)
    with kwh_column:
        kwh_choice = show_mapping_choice("kWh", columns, guesses["kwh"], "map_kwh", True)
    if guesses["kwh"] is None:
        st.warning("No kWh column could be guessed. If the file has no kWh column, it cannot "
                   "be analysed.")
    mapping = {"consumer_id": id_choice, "timestamp": time_choice, "kwh": kwh_choice}
    return raw_table, mapping


def show_consumers_step(uploaded):
    """Shows the consumers preview and column mapping.
    In: the uploaded consumers file (or None).
    Out: (the file as a table, the column mapping), or (None, None) without a file."""
    if uploaded is None:
        st.caption("No consumers file: customers will be compared within their behaviour group, "
                   "and the feeder and ward views will be unavailable.")
        return None, None
    try:
        raw_table = read_uploaded_csv(uploaded, "raw_consumers")
    except Exception as problem:  # any reading problem becomes a message, not a crash
        st.error(f"The consumers file could not be read as a CSV: {problem}")
        return None, None
    st.markdown("**First 20 rows of your consumers file**")
    first_rows = raw_table.head(20)
    st.dataframe(first_rows, hide_index=True)

    guesses = upload_check.guess_consumers_columns(list(raw_table.columns))
    columns = list(raw_table.columns)
    mapping = {}
    labels = {"consumer_id": "Customer (meter) ID", "category": "Category", "feeder": "Feeder",
              "ward": "Ward", "tariff_slab": "Tariff (optional)", "discom": "DISCOM (optional)"}
    mapping_columns = st.columns(len(labels))
    for position, standard_name in enumerate(labels):
        with mapping_columns[position]:
            mapping[standard_name] = show_mapping_choice(
                labels[standard_name], columns, guesses[standard_name],
                "map_consumers_" + standard_name, standard_name == "consumer_id")
    return raw_table, mapping


# ---------------------------------------------------------------------------
# Running the analysis
# ---------------------------------------------------------------------------
def run_analysis(readings_table, consumers_table, settings, file_name):
    """Runs the pipeline on validated tables and keeps the results for this session.
    In: the checked readings (consumer_id, timestamp, kwh), the checked consumers table
        (or None), the chosen settings and the uploaded file's name.
    Out: True if the run finished, False if it stopped with a problem."""
    session_folder = make_session_folder()
    results_folder = session_folder / "results"
    readings_path = session_folder / "readings_upload.csv"
    consumers_path = None
    log_lines = []

    with st.status("Running the analysis on your data...", expanded=True) as status_box:
        def report_progress(message):
            """Shows one progress message on the page and keeps it for the run log.
            In: the message. Out: nothing."""
            if message.strip() == "":
                return
            log_lines.append(message)
            status_box.write(message)

        try:
            readings_table.to_csv(readings_path, index=False)
            if consumers_table is not None:
                consumers_path = session_folder / "consumers_upload.csv"
                consumers_table.to_csv(consumers_path, index=False)
            summary = pipeline.run_all(readings_path, consumers_path, results_folder,
                                       settings=settings, answer_key_path=None,
                                       csv_folder=None, progress=report_progress)
        except Exception as problem:  # show the problem, never crash the dashboard
            status_box.update(label="The analysis stopped", state="error")
            st.error(f"The analysis stopped with this problem: {problem}")
            return False
        finally:
            # The uploaded data written for the run is deleted as soon as the run ends.
            if readings_path.exists():
                readings_path.unlink()
            if consumers_path is not None and consumers_path.exists():
                consumers_path.unlink()
        status_box.update(label="The analysis finished", state="complete", expanded=False)

    st.session_state["upload_results_folder"] = str(results_folder)
    st.session_state["upload_name"] = file_name
    st.session_state["results_version"] = st.session_state.get("results_version", 0) + 1
    st.session_state["last_run"] = {"summary": summary, "log": log_lines}
    # Switch the whole dashboard to the upload on the next run of the page (the
    # "Dataset" selector has already been drawn in this run, so it cannot change now).
    st.session_state["switch_to_upload"] = True
    return True


def check_and_run(raw_readings, readings_mapping, raw_consumers, consumers_mapping, settings,
                  file_name):
    """Checks the files and, if they pass, runs the analysis.
    In: the readings table and mapping, the consumers table and mapping (or None), the
        settings and the file name. Out: True if a run finished."""
    limits = upload_check.make_limits(config.default_settings())
    readings_result = upload_check.check_readings(raw_readings, readings_mapping, limits)
    show_messages(readings_result)
    if len(readings_result["errors"]) > 0:
        return False
    stats = readings_result["stats"]
    st.success(f"Readings look fine: {stats['customers']} customers, {stats['days']} days "
               f"({stats['first_date']} to {stats['last_date']}), a reading every "
               f"{stats['minutes_per_reading']} minutes.")

    consumers_table = None
    if raw_consumers is not None:
        meter_ids = list(readings_result["table"]["consumer_id"].unique())
        consumers_result = upload_check.check_consumers(raw_consumers, consumers_mapping, meter_ids)
        show_messages(consumers_result)
        if len(consumers_result["errors"]) > 0:
            return False
        consumers_table = consumers_result["table"]

    # Keep the warnings so they can still be read after the page refreshes.
    kept_warnings = list(readings_result["warnings"]) + list(readings_result["notes"])
    if raw_consumers is not None:
        kept_warnings = kept_warnings + list(consumers_result["warnings"])
    st.session_state["last_warnings"] = kept_warnings

    # Keep the checked tables in this session's memory only, so a re-run with other
    # settings does not need the file again. They disappear when the session ends.
    st.session_state["checked_readings"] = readings_result["table"]
    st.session_state["checked_consumers"] = consumers_table
    return run_analysis(readings_result["table"], consumers_table, settings, file_name)


def show_last_run(show_report):
    """Shows the result of the latest run and its data-quality report.
    In: the function that draws the "How it was built" report. Out: nothing."""
    last_run = st.session_state.get("last_run")
    if last_run is None:
        return
    summary = last_run["summary"]
    flag_counts = summary["flag_counts"]
    st.success(
        f"Analysis finished for **{st.session_state.get('upload_name', 'your file')}**: "
        f"{summary['customers']} customers, {summary['groups']} behaviour groups, "
        f"{summary['flagged']} accounts flagged "
        f"({flag_counts.get('zero_consumption', 0)} zero usage, "
        f"{flag_counts.get('sudden_decrease', 0)} drops, "
        f"{flag_counts.get('sudden_increase', 0)} jumps), {summary['advice']} advice messages.")
    if data.is_upload():
        st.caption("The Dashboard tab now shows this upload (it opens automatically after a "
                   "run). Switch 'Dataset' at the top to go back to the demo data.")
    else:
        st.caption("Choose 'My upload' under 'Dataset' at the top to see the dashboard for it.")
    for message in st.session_state.get("last_warnings", []):
        st.warning(message)
    if not summary["has_feeder"] and not summary["has_ward"]:
        st.info("Area views are unavailable for this upload: no feeder or ward information "
                "was given.")
    with st.expander("Run log (every pipeline step)"):
        for line in last_run["log"]:
            st.text(line)
    if data.is_upload():
        st.markdown("### Data-quality report for your upload")
        show_report("upload")
    else:
        st.caption("Switch 'Dataset' to 'My upload' to see the data-quality report here.")


def show_upload_tab(show_report):
    """Draws the whole "Upload your data" tab.
    In: the function that draws the "How it was built" report (from app.py).
    Out: nothing."""
    st.markdown("### Analyse your own smart-meter data")
    show_privacy_note()
    st.markdown("**Templates:** download a sample file to see the expected layout.")
    show_templates()

    upload_version = st.session_state.get("uploader_version", 0)
    first_column, second_column = st.columns(2)
    with first_column:
        readings_file = st.file_uploader("Readings file (CSV, long format, required)",
                                         type=["csv"], key=f"readings_upload_{upload_version}")
    with second_column:
        consumers_file = st.file_uploader("Consumers file (CSV, optional)", type=["csv"],
                                          key=f"consumers_upload_{upload_version}")

    settings = show_advanced_settings()
    checked_readings = st.session_state.get("checked_readings")
    if checked_readings is not None:
        if st.button("Re-run with these settings", type="secondary"):
            finished = run_analysis(checked_readings, st.session_state.get("checked_consumers"),
                                    settings, st.session_state.get("upload_name", "your file"))
            if finished:
                st.rerun()

    if readings_file is not None:
        raw_readings, readings_mapping = show_readings_step(readings_file)
        if raw_readings is not None:
            raw_consumers, consumers_mapping = show_consumers_step(consumers_file)
            if st.button("Check the files and run the analysis", type="primary"):
                finished = check_and_run(raw_readings, readings_mapping, raw_consumers,
                                         consumers_mapping, settings, readings_file.name)
                if finished:
                    # Forget the uploaded file itself: the next run of the page shows an
                    # empty uploader, and the raw table is dropped from memory.
                    st.session_state["uploader_version"] = upload_version + 1
                    st.session_state.pop("raw_readings", None)
                    st.session_state.pop("raw_consumers", None)
                    st.session_state.pop("raw_readings_marker", None)
                    st.session_state.pop("raw_consumers_marker", None)
                    st.rerun()

    show_last_run(show_report)
