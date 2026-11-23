"""Loading and filtering the saved results for the dashboard.

This is the ONLY file in dashboard/ that reads the saved Parquet files: the demo
results in outputs/results/, or this session's upload results (the "Dataset" choice).
It never recomputes the analytics: detection, segmentation and the feeder/ward
summaries all come from the saved files. It only picks out the rows for the area the
user selected and adds up a few totals for display.

Missing readings: in daily_kwh a day with too few readings is EMPTY, not zero. Every
function here keeps it empty (medians and sums skip empty days), so a gap in the data
never looks like zero usage.

Call graph:
    get_results_folder() / get_results_version() / is_upload()   which dataset is shown
    get_run_info()              -> read_run_info(folder, version)   run_info.json
    get_settings()              -> get_run_info()                    thresholds of that run
    normal_period_days(), recent_period_days(), zero_days_limit(), peer_deviation_limit(),
    zero_day_share(), smallest_rise_percent(), smallest_fall_percent(),
    high_energy_percentile(), evening_first_hour(), evening_last_hour(),
    evening_hour_columns()      -> get_settings()

    load_result(name)           -> read_table(name, folder, version) -> storage.load_table()
    load_customers() / load_flags() / load_advice() / load_daily_kwh() /
    load_group_fingerprints()   -> load_result()
    load_optional_table(name)   -> read_optional_table(...) -> storage.table_exists(), load_table()
    load_area_rollup(level)     -> load_optional_table("rollup_feeder" or "rollup_ward")
    available_levels()          -> load_area_rollup()
    days_in_data()              -> load_daily_kwh()

    get_area_names(level)                  -> load_customers()
    filter_customers(level, area)          -> load_customers()
    filter_flags(level, area)              -> load_flags()
    filter_advice(customers_in_area)       -> load_advice()
    get_account_advice(consumer_id)        -> load_advice()
    get_period_dates()                     -> load_daily_kwh()
    summarise_area(level, area, customers_in_area)
                                -> load_area_rollup(), estimate_peak_hour(),
                                   network_totals() (when there is no feeder summary)
    get_area_table(level)                  -> load_area_rollup()
    summarise_segments(customers_in_area, flags_in_area)
    get_segment_fingerprints(level, area, customers_in_area)
                                           -> load_group_fingerprints()
    count_missing_customer_days()          -> load_daily_kwh()
    get_earliest_flagged_change()          -> load_flags(), get_flag_evidence()
    get_usage_position(account_row)        -> load_customers()
    get_peer_group_size(segment_label)     -> load_customers(), load_flags()
    get_flag_evidence(flags_in_area)       -> get_account_daily(), get_account_levels(),
                                              day_number_to_date(), zero_start_date()
    get_account_daily(consumer_id)         -> load_daily_kwh()
    get_account_levels(daily_values)
    count_missing_days(daily_values)
    get_first_date() / get_last_date()     -> load_daily_kwh()
    day_number_to_date(day_number)         -> get_first_date()
    zero_start_date(zero_days)             -> get_last_date()
"""
import json
import math
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# Streamlit puts the dashboard/ folder on Python's search path, but not the project
# folder above it. We add the project folder so that "from src import ..." works no
# matter which folder the app is started from.
THIS_FILE = Path(__file__)
THIS_FILE_FULL_PATH = THIS_FILE.resolve()
DASHBOARD_FOLDER = THIS_FILE_FULL_PATH.parent
PROJECT_FOLDER = DASHBOARD_FOLDER.parent
if str(PROJECT_FOLDER) not in sys.path:
    sys.path.insert(0, str(PROJECT_FOLDER))

from src import config   # noqa: E402  (must come after the path fix above)
from src import storage  # noqa: E402

# The word shown in the area selector that means "every customer".
ALL_AREAS = "All"

# The two choices of the Feeder / Ward toggle, and the column each one uses.
LEVEL_TO_COLUMN = {
    "Feeder level": "feeder",
    "Ward level": "ward",
}

# The 24 fingerprint column names: h00, h01, ... h23.
HOUR_COLUMNS = []
for hour_number in range(24):
    HOUR_COLUMNS.append(f"h{hour_number:02d}")

DEMO_DATASET = "Demo data"
UPLOAD_DATASET = "My upload"


# ---------------------------------------------------------------------------
# Which dataset is shown (the demo results, or this session's upload)
# ---------------------------------------------------------------------------
def get_results_folder():
    """Gives the folder of the dataset the user is looking at.
    In: nothing (reads the dataset choice from st.session_state).
    Out: the demo results folder, or this session's upload results folder."""
    choice = st.session_state.get("dataset", DEMO_DATASET)
    upload_folder = st.session_state.get("upload_results_folder")
    if choice == UPLOAD_DATASET and upload_folder is not None:
        return Path(upload_folder)
    return config.RESULTS_FOLDER


def get_results_version():
    """Gives a number that changes every time an upload is (re)run.
    In: nothing. Out: a whole number. It is part of every cache key, so a re-run with new
        settings in the same folder is never hidden by an old cached table."""
    return st.session_state.get("results_version", 0)


def is_upload():
    """Says whether the user is looking at their own upload.
    In: nothing. Out: True or False."""
    upload_folder = get_results_folder()
    return upload_folder != config.RESULTS_FOLDER


@st.cache_data
def read_run_info(folder_text, version):
    """Reads the run_info.json file a pipeline run saves next to its tables.
    In: the folder (as text) and the results version (only used as part of the cache key).
    Out: a dictionary (empty if the file is not there, e.g. for results from an old run)."""
    info_path = Path(folder_text) / "run_info.json"
    if not info_path.exists():
        return {}
    with open(info_path, encoding="utf-8") as info_file:
        return json.load(info_file)


def get_run_info():
    """Gives the description of the run being shown.
    In: nothing. Out: a dictionary (settings, minutes_per_reading, has_feeder, ...)."""
    folder = get_results_folder()
    return read_run_info(str(folder), get_results_version())


def get_settings():
    """Gives the thresholds that were used for the run being shown.
    In: nothing. Out: the settings dictionary (the defaults if the run did not save them)."""
    settings = config.default_settings()
    run_info = get_run_info()
    saved_settings = run_info.get("settings", {})
    for setting_name in saved_settings:
        settings[setting_name] = saved_settings[setting_name]
    return settings


# Small helpers so the rest of the dashboard reads each threshold by name. They always
# describe the dataset on screen, so an upload run with other settings is described correctly.
def normal_period_days():
    """In: nothing. Out: the length of the normal period, in days (28 by default)."""
    return int(get_settings()["normal_period_days"])


def recent_period_days():
    """In: nothing. Out: the length of the recent period, in days (14 by default)."""
    return int(get_settings()["recent_period_days"])


def zero_days_limit():
    """In: nothing. Out: zero days in a row needed for a zero-usage flag (3 by default)."""
    return int(get_settings()["zero_days_in_a_row"])


def peer_deviation_limit():
    """In: nothing. Out: how far outside similar customers a change must be (3.5 by default)."""
    return float(get_settings()["peer_z_limit"])


def zero_day_share():
    """In: nothing. Out: a day below this share of a normal day is a zero day (0.02)."""
    return float(get_settings()["zero_day_limit"])


def smallest_rise_percent():
    """In: nothing. Out: the smallest rise that counts, in percent (about 35 by default).
    The setting is a log-scale number; e to that power gives the rise (e^0.30 = 1.35)."""
    return (math.exp(get_settings()["min_change_size"]) - 1) * 100


def smallest_fall_percent():
    """In: nothing. Out: the smallest fall that counts, in percent (about 26 by default)."""
    return (1 - math.exp(-get_settings()["min_change_size"])) * 100


def high_energy_percentile():
    """In: nothing. Out: the high-energy cut-off percentile (90 by default)."""
    return int(get_settings()["high_energy_percentile"])


def evening_first_hour():
    """In: nothing. Out: the first hour of the evening window (18 = 6pm)."""
    return int(get_settings()["evening_first_hour"])


def evening_last_hour():
    """In: nothing. Out: the last hour of the evening window (21 = the 9pm hour)."""
    return int(get_settings()["evening_last_hour"])


def evening_hour_columns():
    """In: nothing. Out: the fingerprint columns of the evening window, e.g. h18..h21."""
    columns = []
    for hour_number in range(evening_first_hour(), evening_last_hour() + 1):
        columns.append(f"h{hour_number:02d}")
    return columns


# ---------------------------------------------------------------------------
# Loading (each file is read once, then kept in memory by st.cache_data)
# ---------------------------------------------------------------------------
@st.cache_data
def read_table(name, folder_text, version):
    """Reads one saved table, once per dataset and run (st.cache_data keeps it in memory).
    In: the table name, the folder (as text) and the results version (cache key only).
    Out: the table."""
    return storage.load_table(name, Path(folder_text))


@st.cache_data
def read_optional_table(name, folder_text, version):
    """Like read_table, but for tables that only some runs have.
    In: the table name, the folder (as text) and the results version.
    Out: the table, or None if this run did not save it."""
    folder = Path(folder_text)
    if not storage.table_exists(name, folder):
        return None
    return storage.load_table(name, folder)


def load_result(name):
    """Reads one table of the dataset on screen.
    In: the table name. Out: the table."""
    folder = get_results_folder()
    return read_table(name, str(folder), get_results_version())


def load_customers():
    """Reads the customers table.
    In: nothing. Out: a table with one row per customer (index = consumer_id)."""
    return load_result("customers")


def load_flags():
    """Reads the flags table (accounts to review).
    In: nothing. Out: a table with one row per flagged customer (index = consumer_id)."""
    return load_result("flags")


def load_advice():
    """Reads the advice table.
    In: nothing. Out: a table with one row per advice message."""
    return load_result("advice")


def load_area_rollup(level):
    """Reads the feeder summary or the ward summary.
    In: level, either "Feeder level" or "Ward level".
    Out: a table with one row per feeder (or ward), or None if this run has no such summary."""
    area_column = LEVEL_TO_COLUMN[level]
    file_name = "rollup_" + area_column
    return load_optional_table(file_name)


def load_daily_kwh():
    """Reads the daily kWh table.
    In: nothing. Out: a table with one row per date and one column per customer."""
    return load_result("daily_kwh")


def load_group_fingerprints():
    """Reads the average 24-hour fingerprint of each customer group (segment).
    In: nothing. Out: a table with one row per segment_label, columns h00..h23 and customers."""
    return load_result("group_fingerprints")


def load_optional_table(name):
    """Reads one of the tables that only some runs have ("How it was built", area summaries).
    In: the table name, e.g. "pipeline_flow". Out: the table, or None if it is not there
        (for example the accuracy tables, which only exist for synthetic data)."""
    folder = get_results_folder()
    return read_optional_table(name, str(folder), get_results_version())


def available_levels():
    """Lists the area levels this dataset has.
    In: nothing. Out: a list such as ["Feeder level", "Ward level"] (empty without areas)."""
    levels = []
    for level in LEVEL_TO_COLUMN:
        if load_area_rollup(level) is not None:
            levels.append(level)
    return levels


def days_in_data():
    """Counts the days in the dataset on screen.
    In: nothing. Out: a whole number (90 for the demo data)."""
    daily_kwh = load_daily_kwh()
    return len(daily_kwh)


# ---------------------------------------------------------------------------
# Picking out the selected area
# ---------------------------------------------------------------------------
def get_area_names(level):
    """Lists the choices for the area selector.
    In: level ("Feeder level" or "Ward level").
    Out: a list that starts with "All", followed by every feeder (or ward) name in order."""
    customers = load_customers()
    area_column = LEVEL_TO_COLUMN[level]
    unique_names = customers[area_column].unique()
    sorted_names = sorted(unique_names)
    area_names = [ALL_AREAS]
    for name in sorted_names:
        area_names.append(str(name))
    return area_names


def filter_customers(level, area):
    """Keeps only the customers in the selected area.
    In: level ("Feeder level" or "Ward level") and area (a name, or "All").
    Out: the customers table, cut down to that area."""
    customers = load_customers()
    if area == ALL_AREAS:
        return customers
    area_column = LEVEL_TO_COLUMN[level]
    is_in_area = customers[area_column] == area
    return customers[is_in_area]


def filter_flags(level, area):
    """Keeps only the flagged accounts in the selected area.
    In: level and area, as in filter_customers.
    Out: the flags table for that area."""
    flags = load_flags()
    if area == ALL_AREAS:
        return flags
    # The flags table already carries feeder and ward, so we can filter it directly.
    area_column = LEVEL_TO_COLUMN[level]
    is_in_area = flags[area_column] == area
    return flags[is_in_area]


def filter_advice(customers_in_area):
    """Keeps only the advice messages for customers in the selected area.
    In: the customers table already cut down to one area.
    Out: the advice table for those customers."""
    advice = load_advice()
    # The advice table has no feeder/ward column, so we match it on consumer_id.
    area_ids = customers_in_area.index
    belongs_to_area = advice["consumer_id"].isin(area_ids)
    return advice[belongs_to_area]


def get_account_advice(consumer_id):
    """Gives the advice messages saved for one customer.
    In: a consumer_id. Out: a list of (advice_type, message) pairs (may be empty)."""
    advice = load_advice()
    is_this_account = advice["consumer_id"] == consumer_id
    account_advice = advice[is_this_account]
    messages = []
    for row_number in range(len(account_advice)):
        row = account_advice.iloc[row_number]
        messages.append((row["advice_type"], row["message"]))
    return messages


# ---------------------------------------------------------------------------
# The two comparison periods
# ---------------------------------------------------------------------------
def get_first_date():
    """Gives the first date in the data.
    In: nothing. Out: a pandas Timestamp (2026-04-01 for the saved results)."""
    daily_kwh = load_daily_kwh()
    return daily_kwh.index[0]


def get_last_date():
    """Gives the last date in the data.
    In: nothing. Out: a pandas Timestamp."""
    daily_kwh = load_daily_kwh()
    return daily_kwh.index[-1]


def get_period_dates():
    """Gives the calendar dates of the "normal" and "recent" periods.
    In: nothing. Out: a dictionary with normal_start, normal_end, recent_start, recent_end.
    These are the same periods the analysis used: the first 28 days and the last 14 days."""
    daily_kwh = load_daily_kwh()
    dates = daily_kwh.index
    period_dates = {
        "normal_start": dates[0],
        "normal_end": dates[normal_period_days() - 1],
        "recent_start": dates[-recent_period_days()],
        "recent_end": dates[-1],
    }
    return period_dates


def day_number_to_date(day_number):
    """Turns a day number (0 = the first day of the data) into a calendar date.
    In: a day number, or an empty value. Out: a pandas Timestamp, or None if empty."""
    if pd.isna(day_number):
        return None
    first_date = get_first_date()
    whole_days = int(day_number)
    return first_date + pd.Timedelta(days=whole_days)


def zero_start_date(zero_days):
    """Gives the first day of a zero-usage run that lasts until the end of the data.
    In: the number of zero days in a row (the stored strength of a zero-usage flag).
    Out: a pandas Timestamp."""
    last_date = get_last_date()
    return last_date - pd.Timedelta(days=int(zero_days) - 1)


# ---------------------------------------------------------------------------
# Numbers for the tiles and the area comparison
# ---------------------------------------------------------------------------
def estimate_peak_hour(customers_in_area):
    """Estimates the hour when a group of customers uses the most energy in total.
    In: a customers table. Out: an hour number from 0 to 23.

    Why: the saved summaries give a peak hour per feeder and per ward, but not for
    "All". Each customer's fingerprint says what share of their day falls in each
    hour; multiplying by their average kWh per day turns that share into kWh, and
    adding those up over all customers gives the total load at each hour."""
    fingerprints = customers_in_area[HOUR_COLUMNS]
    daily_kwh = customers_in_area["avg_daily_kwh"]
    kwh_per_hour = fingerprints.multiply(daily_kwh, axis=0)
    total_kwh_per_hour = kwh_per_hour.sum()
    busiest_column = total_kwh_per_hour.idxmax()
    # The column name is like "h14"; the hour number is the part after the "h".
    hour_number = int(busiest_column[1:])
    return hour_number


def network_totals():
    """Adds up the whole network's daily load when there is no feeder summary.
    In: nothing. Out: (normal kWh a day, recent kWh a day, the same two without flagged
        accounts). Same method as src/rollup.py: empty days are filled from the
        neighbouring days, then the average day of each period is taken."""
    daily_kwh = load_daily_kwh()
    filled = daily_kwh.interpolate(limit_direction="both")
    flags = load_flags()
    not_flagged = filled.columns.difference(flags.index)
    all_totals = filled.sum(axis=1)
    unflagged_totals = filled[not_flagged].sum(axis=1)
    normal_days = normal_period_days()
    recent_days = recent_period_days()
    normal_all = all_totals.iloc[:normal_days]
    recent_all = all_totals.iloc[-recent_days:]
    normal_unflagged = unflagged_totals.iloc[:normal_days]
    recent_unflagged = unflagged_totals.iloc[-recent_days:]
    return (float(normal_all.mean()), float(recent_all.mean()),
            float(normal_unflagged.mean()), float(recent_unflagged.mean()))


def summarise_area(level, area, customers_in_area):
    """Gives the load numbers for the tiles.
    In: level, area, and the customers in that area.
    Out: a dictionary with normal_kwh_per_day, recent_kwh_per_day, change_kwh_per_day,
         load_change_percent, load_change_percent_excl_flagged (the change when flagged
         accounts are left out), peak_hour and peak_hour_is_estimate."""
    if area != ALL_AREAS:
        # One feeder or ward: the saved summary already has every number we need.
        rollup = load_area_rollup(level)
        area_row = rollup.loc[area]
        normal_kwh = float(area_row["normal_kwh_per_day"])
        recent_kwh = float(area_row["recent_kwh_per_day"])
        summary = {
            "normal_kwh_per_day": normal_kwh,
            "recent_kwh_per_day": recent_kwh,
            "change_kwh_per_day": round(recent_kwh - normal_kwh, 1),
            "load_change_percent": float(area_row["load_change_percent"]),
            "load_change_percent_excl_flagged": float(area_row["load_change_percent_excl_flagged"]),
            "peak_hour": int(area_row["peak_hour"]),
            "peak_hour_is_estimate": False,
        }
        return summary

    # "All": every customer belongs to exactly one feeder, so adding up the feeder
    # totals gives the network total. We ALWAYS add up the feeder file, even at Ward
    # level, because the two files are rounded separately and would otherwise show
    # slightly different totals for the same customers.
    rollup = load_area_rollup("Feeder level")
    if rollup is None:
        # No feeder file (e.g. an upload without a consumers file): add up the daily table
        # in exactly the way the pipeline's rollup does.
        total_normal, total_recent, normal_unflagged, recent_unflagged = network_totals()
    else:
        total_normal = float(rollup["normal_kwh_per_day"].sum())
        total_recent = float(rollup["recent_kwh_per_day"].sum())
        # The same, leaving out the flagged accounts (the "underlying demand").
        normal_unflagged = float(rollup["normal_kwh_per_day_excl_flagged"].sum())
        recent_unflagged = float(rollup["recent_kwh_per_day_excl_flagged"].sum())
    change_percent = (total_recent / total_normal - 1) * 100
    change_unflagged = (recent_unflagged / normal_unflagged - 1) * 100
    summary = {
        "normal_kwh_per_day": round(total_normal, 1),
        "recent_kwh_per_day": round(total_recent, 1),
        "change_kwh_per_day": round(total_recent - total_normal, 1),
        "load_change_percent": round(change_percent, 1),
        "load_change_percent_excl_flagged": round(change_unflagged, 1),
        "peak_hour": estimate_peak_hour(customers_in_area),
        "peak_hour_is_estimate": True,
    }
    return summary


def get_area_table(level):
    """Gives the feeder (or ward) comparison table.
    In: level. Out: the saved rollup with two extra display columns:
        change_kwh_per_day (recent minus normal) and flagged_percent (flagged / customers)."""
    rollup = load_area_rollup(level)
    area_table = rollup.copy()
    area_table["change_kwh_per_day"] = area_table["recent_kwh_per_day"] - area_table["normal_kwh_per_day"]
    area_table["flagged_percent"] = area_table["flagged_accounts"] / area_table["customers"] * 100
    area_table = area_table.sort_values("load_change_percent", ascending=False)
    return area_table


def summarise_segments(customers_in_area, flags_in_area):
    """Counts customers, energy and flags in each segment of the selected area.
    In: the customers and flags of the area.
    Out: a table with one row per segment and columns customers, customer_share,
         energy_kwh_per_day, energy_share, flagged, flagged_percent (largest group first).
    Energy is each customer's saved avg_daily_kwh (over all 90 days), added up."""
    grouped = customers_in_area.groupby("segment_label")
    customer_counts = grouped.size()
    energy = grouped["avg_daily_kwh"].sum()

    segment_table = pd.DataFrame({
        "customers": customer_counts,
        "energy_kwh_per_day": energy,
    })
    total_customers = segment_table["customers"].sum()
    total_energy = segment_table["energy_kwh_per_day"].sum()
    segment_table["customer_share"] = segment_table["customers"] / total_customers * 100
    segment_table["energy_share"] = segment_table["energy_kwh_per_day"] / total_energy * 100

    # Flags carry no segment, so look up each flagged account's segment.
    flagged_counts = {}
    for segment_label in segment_table.index:
        flagged_counts[segment_label] = 0
    for consumer_id in flags_in_area.index:
        segment_label = customers_in_area.loc[consumer_id, "segment_label"]
        flagged_counts[segment_label] = flagged_counts[segment_label] + 1
    segment_table["flagged"] = pd.Series(flagged_counts)
    segment_table["flagged_percent"] = segment_table["flagged"] / segment_table["customers"] * 100

    segment_table = segment_table.sort_values("customers", ascending=False)
    return segment_table


# ---------------------------------------------------------------------------
# Fingerprints for the line chart
# ---------------------------------------------------------------------------
def get_segment_fingerprints(level, area, customers_in_area):
    """Gives the average 24-hour fingerprint of each segment for the selected area.
    In: level, area, and the customers in that area.
    Out: a table with one row per segment_label, columns h00..h23 and customers.

    For "All" we use the saved group_fingerprints table as it is. For one area we
    average the fingerprints of just the customers in that area (the saved table is
    built the same way: a plain average over each segment's members)."""
    if area == ALL_AREAS:
        return load_group_fingerprints()

    grouped = customers_in_area.groupby("segment_label")
    average_fingerprints = grouped[HOUR_COLUMNS].mean()
    customer_counts = grouped.size()
    average_fingerprints["customers"] = customer_counts
    return average_fingerprints


# ---------------------------------------------------------------------------
# Facts that explain the comparison (shown in "How the comparison works")
# ---------------------------------------------------------------------------
def count_missing_customer_days():
    """Counts the customer-days that have no usable reading.
    In: nothing. Out: (missing customer-days, all customer-days)."""
    daily_kwh = load_daily_kwh()
    is_missing = daily_kwh.isna()
    missing_per_customer = is_missing.sum()
    missing_total = int(missing_per_customer.sum())
    all_total = int(daily_kwh.size)
    return missing_total, all_total


def get_earliest_flagged_change():
    """Finds the earliest date on which any flagged change (or zero-usage run) began.
    In: nothing. Out: a pandas Timestamp.
    Why: if every change began after the normal period ended, the normal period is a
    fair "before" picture for every flagged account."""
    all_flags = load_flags()
    evidence = get_flag_evidence(all_flags)
    change_dates = evidence["change_date"]
    return change_dates.min()


# ---------------------------------------------------------------------------
# Comparison groups for one account
# ---------------------------------------------------------------------------
def get_usage_position(account_row):
    """Says where an account ranks in its category by average daily use.
    In: the account's customers row.
    Out: (position, group size), where position 1 = the highest user.
    The saved percentile_in_peers is "share of the category using the same or less";
    multiplying by the group size turns it back into a rank (checked against the
    project's ranking code, which uses rank(pct=True) within each category)."""
    customers = load_customers()
    # Rank within the peer group the pipeline used (the category, or the behaviour group
    # when no categories were given). Older results have no peer_group column.
    if "peer_group" in customers.columns:
        is_same_group = customers["peer_group"] == account_row["peer_group"]
    else:
        is_same_group = customers["category"] == account_row["category"]
    group_size = int(is_same_group.sum())
    rank_from_bottom = round(float(account_row["percentile_in_peers"]) / 100 * group_size)
    position = group_size - rank_from_bottom + 1
    return position, group_size


def get_peer_group_size(segment_label):
    """Counts the customers a drop/jump was compared with.
    In: a segment name.
    Out: the number of customers in that segment, minus zero-usage meters (the
         detection skips those before comparing changes)."""
    customers = load_customers()
    flags = load_flags()
    is_in_segment = customers["segment_label"] == segment_label
    segment_ids = customers.index[is_in_segment]
    is_zero_flag = flags["flag"] == "zero_consumption"
    zero_ids = flags.index[is_zero_flag]
    zero_in_segment = segment_ids.isin(zero_ids)
    return int(len(segment_ids) - zero_in_segment.sum())


# ---------------------------------------------------------------------------
# One account, and the evidence for every flagged account
# ---------------------------------------------------------------------------
def get_account_daily(consumer_id):
    """Gives one customer's kWh for every day.
    In: a consumer_id such as "C00048".
    Out: a series with the date as index and kWh as values (empty where data is missing)."""
    daily_kwh = load_daily_kwh()
    return daily_kwh[consumer_id]


def get_account_levels(daily_values):
    """Works out an account's normal and recent daily level.
    In: one customer's daily kWh series.
    Out: (normal_level, recent_level) - the median of the first 28 days and the
         median of the last 14 days. A median ignores one-off odd days, and empty
         (missing) days are skipped, not counted as zero."""
    first_days = daily_values.iloc[:normal_period_days()]
    last_days = daily_values.iloc[-recent_period_days():]
    normal_level = float(first_days.median())
    recent_level = float(last_days.median())
    return normal_level, recent_level


def count_missing_days(daily_values):
    """Counts the days with no usable reading.
    In: one customer's daily kWh series. Out: a whole number."""
    is_missing = daily_values.isna()
    return int(is_missing.sum())


def get_flag_evidence(flags_in_area):
    """Collects the evidence for each flagged account in one table.
    In: the flags table for the area.
    Out: the same rows with extra columns: normal_kwh_per_day, recent_kwh_per_day,
         change_kwh_per_day, change_percent, missing_days and change_date (when the change began, or
         when zero usage began). Rows are ordered by the size of the change in kWh
         per day, largest first, so the biggest effect on the network comes first."""
    evidence = flags_in_area.copy()
    normal_levels = []
    recent_levels = []
    changes = []
    missing_counts = []
    change_dates = []

    for consumer_id in evidence.index:
        flag_row = evidence.loc[consumer_id]
        daily_values = get_account_daily(consumer_id)
        normal_level, recent_level = get_account_levels(daily_values)
        normal_levels.append(normal_level)
        recent_levels.append(recent_level)
        changes.append(recent_level - normal_level)
        missing_counts.append(count_missing_days(daily_values))
        if flag_row["flag"] == "zero_consumption":
            # For zero-usage flags the stored strength is the number of zero days in a row.
            change_dates.append(zero_start_date(flag_row["strength"]))
        else:
            change_dates.append(day_number_to_date(flag_row["est_change_day"]))

    evidence["normal_kwh_per_day"] = normal_levels
    evidence["recent_kwh_per_day"] = recent_levels
    evidence["change_kwh_per_day"] = changes
    evidence["missing_days"] = missing_counts
    evidence["change_date"] = change_dates

    change_size = evidence["change_kwh_per_day"].abs()
    evidence["change_size"] = change_size
    # Percent change against the account's own normal day (empty if its normal day was 0).
    normal_without_zero = evidence["normal_kwh_per_day"].where(evidence["normal_kwh_per_day"] > 0)
    evidence["change_percent"] = evidence["change_kwh_per_day"] / normal_without_zero * 100
    evidence = evidence.sort_values("change_size", ascending=False)
    return evidence
