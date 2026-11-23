"""Checks an uploaded readings file (and optional consumers file) before the analysis runs.

Every problem becomes a clear, friendly message instead of a crash. The checks:
    - the file must be in LONG format (one row per customer per time), not one column per customer
    - the customer, time and kWh columns must exist and be readable
    - kWh must be numbers; negative kWh is set to missing and counted
    - readings must be 15, 30 or 60 minutes apart (from the most common gap)
    - at least 42 days (28 normal + 14 recent), with a warning below 60
    - at least 20 customers, with a warning below 50
    - at most 5 million rows

Call graph:
    normalise_name(text)
    guess_column(columns, candidates)                  -> normalise_name()
    guess_readings_columns(columns)                    -> guess_column()
    guess_consumers_columns(columns)                   -> guess_column()
    looks_wide(raw_table, mapping)                     is it one column per customer?
    count_rows_in_bytes(file_bytes)                    quick row count before reading
    make_limits(settings)
    check_readings(raw_table, mapping, limits)         -> ingest.infer_minutes_per_reading()
    check_consumers(raw_table, mapping, meter_ids)
    make_sample_readings() / make_sample_consumers() / FORMAT_GUIDE
"""
import numpy as np
import pandas as pd

from . import config, ingest

# Words that usually name each column, most likely first.
READINGS_CANDIDATES = {
    "consumer_id": ["consumer_id", "consumerid", "customer_id", "customerid", "customer", "meter_id",
                    "meterid", "meter", "lclid", "account_id", "account", "mpan", "id"],
    "timestamp": ["timestamp", "tstp", "datetime", "date_time", "reading_time", "interval_start",
                  "time", "date"],
    "kwh": ["kwh", "kwh/hh", "kwh_hh", "kwh/hh(perhalfhour)", "energy", "energy_kwh", "consumption",
            "usage", "value", "reading"],
}
CONSUMERS_CANDIDATES = {
    "consumer_id": READINGS_CANDIDATES["consumer_id"],
    "category": ["category", "customer_category", "customer_type", "type", "class", "segment"],
    "feeder": ["feeder", "feeder_id", "feeder_name", "feeder_code"],
    "ward": ["ward", "ward_id", "ward_name", "zone"],
    "tariff_slab": ["tariff_slab", "tariff", "tariff_class", "stdortou"],
    "discom": ["discom", "utility", "company", "distribution_company"],
}
REQUIRED_READINGS_COLUMNS = ["consumer_id", "timestamp", "kwh"]
PLAIN_COLUMN_NAMES = {
    "consumer_id": "customer (meter) ID",
    "timestamp": "date and time",
    "kwh": "kWh",
}

# A share of bad values above this stops the run; below it, the bad rows are only reported.
MAX_BAD_SHARE = 0.05


def normalise_name(text):
    """Makes a column name easy to compare.
    In: a column name such as "KWH/hh (per half hour) ". Out: "kwh/hh(perhalfhour)"."""
    plain_text = str(text)
    lower_text = plain_text.lower()
    without_spaces = lower_text.replace(" ", "")
    return without_spaces.strip()


def guess_column(columns, candidates):
    """Guesses which column holds one kind of value.
    In: the file's column names and the candidate names, most likely first.
    Out: the matching column name, or None. An exact match wins over a partial one."""
    for candidate in candidates:
        for column in columns:
            if normalise_name(column) == candidate:
                return column
    for candidate in candidates:
        if len(candidate) < 3:
            continue                      # "id" alone is too short to match inside other names
        for column in columns:
            if candidate in normalise_name(column):
                return column
    return None


def guess_readings_columns(columns):
    """Guesses the customer, time and kWh columns of a readings file.
    In: the column names. Out: {"consumer_id": ..., "timestamp": ..., "kwh": ...} (None = no guess)."""
    mapping = {}
    used_columns = []
    for standard_name in REQUIRED_READINGS_COLUMNS:
        free_columns = []
        for column in columns:
            if column not in used_columns:
                free_columns.append(column)
        guess = guess_column(free_columns, READINGS_CANDIDATES[standard_name])
        mapping[standard_name] = guess
        if guess is not None:
            used_columns.append(guess)
    return mapping


def guess_consumers_columns(columns):
    """Guesses the columns of a consumers file.
    In: the column names. Out: a dictionary from standard name to column (None = not there)."""
    mapping = {}
    used_columns = []
    for standard_name in CONSUMERS_CANDIDATES:
        free_columns = []
        for column in columns:
            if column not in used_columns:
                free_columns.append(column)
        guess = guess_column(free_columns, CONSUMERS_CANDIDATES[standard_name])
        mapping[standard_name] = guess
        if guess is not None:
            used_columns.append(guess)
    return mapping


def looks_wide(raw_table, mapping):
    """Says whether a file looks like WIDE format (one column per customer).
    In: the first rows of the file and the guessed column mapping.
    Out: True if there is no customer column but many number columns."""
    number_columns = 0
    for column in raw_table.columns:
        as_numbers = pd.to_numeric(raw_table[column], errors="coerce")
        is_number = as_numbers.notna()
        if is_number.mean() > 0.8:
            number_columns = number_columns + 1
    has_customer_column = mapping.get("consumer_id") is not None
    return number_columns >= 5 and not has_customer_column


def count_rows_in_bytes(file_bytes):
    """Counts the data rows of a CSV without reading it into a table.
    In: the file contents as bytes. Out: the number of lines minus the header."""
    line_count = file_bytes.count(b"\n")
    if not file_bytes.endswith(b"\n"):
        line_count = line_count + 1
    return max(line_count - 1, 0)


def make_limits(settings):
    """The size limits for an upload.
    In: the settings dictionary. Out: a dictionary of limits.
    The smallest number of days is the normal period plus the recent period."""
    min_days = settings["normal_period_days"] + settings["recent_period_days"]
    limits = {
        "max_rows": 5_000_000,
        "min_days": min_days,
        "warn_days": 60,
        "min_customers": 20,
        "warn_customers": 50,
    }
    return limits


def new_result():
    """An empty check result. In: nothing.
    Out: a dictionary with errors, warnings, notes, the clean table and some statistics."""
    return {"errors": [], "warnings": [], "notes": [], "table": None, "stats": {}}


def check_readings(raw_table, mapping, limits):
    """Checks a readings file and turns it into the standard three columns.
    In: the whole file as a table, the column mapping and the limits.
    Out: a result dictionary. If "errors" is empty, "table" holds consumer_id, timestamp
         and kwh, ready for the analysis."""
    result = new_result()
    stats = result["stats"]
    stats["rows"] = len(raw_table)

    if len(raw_table) > limits["max_rows"]:
        result["errors"].append(
            f"The file has {len(raw_table):,} rows; the limit is {limits['max_rows']:,}. Large files "
            "make this laptop-based tool slow, so please split the file (for example by area) "
            "or shorten the period.")
        return result

    for standard_name in REQUIRED_READINGS_COLUMNS:
        column = mapping.get(standard_name)
        if column is None or column not in raw_table.columns:
            result["errors"].append(
                f"No {PLAIN_COLUMN_NAMES[standard_name]} column was found. Pick it in the column "
                f"mapping, or add a column named '{standard_name}'.")
    if len(result["errors"]) > 0:
        return result

    customer_text = raw_table[mapping["consumer_id"]].astype(str)
    customer_ids = customer_text.str.strip()
    timestamps = pd.to_datetime(raw_table[mapping["timestamp"]], errors="coerce")
    kwh_values = pd.to_numeric(raw_table[mapping["kwh"]], errors="coerce")

    # Dates that could not be read
    bad_time = timestamps.isna()
    bad_time_count = int(bad_time.sum())
    if bad_time_count == len(raw_table):
        result["errors"].append(
            f"None of the values in '{mapping['timestamp']}' could be read as a date and time. "
            "Use a format such as 2026-04-01 13:30.")
        return result
    if bad_time_count / len(raw_table) > MAX_BAD_SHARE:
        result["errors"].append(
            f"{bad_time_count:,} values in '{mapping['timestamp']}' are not dates. More than "
            f"{MAX_BAD_SHARE:.0%} of rows are unreadable, so the file is probably mapped wrongly.")
        return result
    if bad_time_count > 0:
        result["warnings"].append(f"{bad_time_count:,} rows have an unreadable date and were left out.")

    # kWh values that are text
    original_kwh = raw_table[mapping["kwh"]]
    had_a_value = original_kwh.notna()
    not_a_number = kwh_values.isna()
    text_in_kwh = had_a_value & not_a_number
    text_count = int(text_in_kwh.sum())
    if text_count / len(raw_table) > MAX_BAD_SHARE:
        result["errors"].append(
            f"{text_count:,} values in the kWh column '{mapping['kwh']}' are text, not numbers. "
            "The kWh column must contain only numbers (use a dot for decimals).")
        return result
    if text_count > 0:
        result["warnings"].append(f"{text_count:,} kWh values were text and are treated as missing.")

    # Negative kWh is impossible for a consumption meter: set to missing and count it.
    is_negative = kwh_values < 0
    negative_count = int(is_negative.sum())
    kwh_values = kwh_values.where(~is_negative)
    stats["negative_values"] = negative_count
    if negative_count > 0:
        result["notes"].append(f"{negative_count:,} negative kWh values were set to missing.")

    table = pd.DataFrame({
        "consumer_id": customer_ids,
        "timestamp": timestamps,
        "kwh": kwh_values,
    })
    has_time = table["timestamp"].notna()
    table = table[has_time]

    # Reading interval
    try:
        minutes = ingest.infer_minutes_per_reading(table)
    except ValueError as problem:
        result["errors"].append(f"{problem} Resample the data to 15, 30 or 60-minute readings.")
        return result
    stats["minutes_per_reading"] = minutes

    # Length of the data
    first_time = table["timestamp"].min()
    last_time = table["timestamp"].max()
    time_span = last_time - first_time
    day_count = time_span.days + 1
    stats["days"] = day_count
    stats["first_date"] = str(first_time.date())
    stats["last_date"] = str(last_time.date())
    if day_count < limits["min_days"]:
        result["errors"].append(
            f"The data covers {day_count} days; at least {limits['min_days']} are needed (a "
            "28-day normal period plus a 14-day recent period).")
    elif day_count < limits["warn_days"]:
        result["warnings"].append(
            f"The data covers only {day_count} days. The analysis works, but with fewer than "
            f"{limits['warn_days']} days the normal and recent periods sit close together.")

    # Number of customers
    customer_count = int(table["consumer_id"].nunique())
    stats["customers"] = customer_count
    if customer_count < limits["min_customers"]:
        result["errors"].append(
            f"The file has {customer_count} customers; at least {limits['min_customers']} are needed, "
            "because each meter is compared with similar customers.")
    elif customer_count < limits["warn_customers"]:
        result["warnings"].append(
            f"Only {customer_count} customers. Groups will be small, so comparisons with "
            "similar customers are less reliable.")

    if len(result["errors"]) == 0:
        result["table"] = table
    return result


def check_consumers(raw_table, mapping, meter_ids):
    """Checks an optional consumers file and turns it into the standard columns.
    In: the file as a table, its column mapping, and the meter ids in the readings.
    Out: a result dictionary; "table" holds consumer_id plus any of category, feeder,
         ward, tariff_slab and discom that were found."""
    result = new_result()
    id_column = mapping.get("consumer_id")
    if id_column is None or id_column not in raw_table.columns:
        result["errors"].append("The consumers file needs a customer (meter) ID column.")
        return result

    id_text = raw_table[id_column].astype(str)
    standard = pd.DataFrame({"consumer_id": id_text.str.strip()})
    found_columns = []
    for standard_name in CONSUMERS_CANDIDATES:
        if standard_name == "consumer_id":
            continue
        column = mapping.get(standard_name)
        if column is None or column not in raw_table.columns:
            continue
        column_text = raw_table[column].astype(str)
        standard[standard_name] = column_text.str.strip()
        found_columns.append(standard_name)

    known_ids = set(meter_ids)
    matches = standard["consumer_id"].isin(known_ids)
    match_count = int(matches.sum())
    result["stats"]["matching_customers"] = match_count
    if match_count == 0:
        result["errors"].append("None of the IDs in the consumers file match the readings file.")
        return result
    if match_count < len(known_ids):
        result["warnings"].append(
            f"{len(known_ids) - match_count} customers in the readings have no row in the "
            "consumers file; their category, feeder and ward will be 'unknown'.")
    if "feeder" not in found_columns or "ward" not in found_columns:
        result["warnings"].append("No feeder and/or ward column was found, so those area views "
                                  "will be unavailable.")
    result["table"] = standard
    return result


# ---------------------------------------------------------------------------
# Templates for the "download a template" buttons
# ---------------------------------------------------------------------------
def make_sample_readings():
    """Builds a small example readings file (3 customers, 2 days, every 30 minutes).
    In: nothing. Out: a table with consumer_id, timestamp and kwh."""
    timestamps = pd.date_range("2026-04-01 00:00", periods=96, freq="30min")
    hours = timestamps.hour + timestamps.minute / 60
    rows = []
    customer_shapes = {"M0001": 20.0, "M0002": 13.0, "M0003": 2.0}
    for customer_id in customer_shapes:
        busiest_hour = customer_shapes[customer_id]
        distance = np.abs(hours - busiest_hour)
        shape = 0.2 + 0.8 * np.exp(-0.5 * (distance / 2.5) ** 2)
        for position in range(len(timestamps)):
            rows.append({
                "consumer_id": customer_id,
                "timestamp": timestamps[position].strftime("%Y-%m-%d %H:%M"),
                "kwh": round(float(shape[position]) * 0.5, 3),
            })
    return pd.DataFrame(rows, columns=["consumer_id", "timestamp", "kwh"])


def make_sample_consumers():
    """Builds a small example consumers file.
    In: nothing. Out: a table with consumer_id, category, feeder, ward, tariff_slab, discom."""
    rows = [
        {"consumer_id": "M0001", "category": "domestic", "feeder": "F01", "ward": "W01",
         "tariff_slab": "LT-I-A", "discom": "DISCOM-A"},
        {"consumer_id": "M0002", "category": "commercial", "feeder": "F01", "ward": "W02",
         "tariff_slab": "LT-II", "discom": "DISCOM-A"},
        {"consumer_id": "M0003", "category": "agricultural", "feeder": "F02", "ward": "W02",
         "tariff_slab": "LT-V", "discom": "DISCOM-A"},
    ]
    return pd.DataFrame(rows)


FORMAT_GUIDE = """# Smart meter upload - format guide (one page)

## 1. Readings file (required) - CSV, LONG format
One row per customer per reading time. Three columns (the names can differ; you can pick
them on the upload page):

| column      | what it holds                        | example            |
|-------------|--------------------------------------|--------------------|
| consumer_id | the meter or customer ID (anonymised) | M0001              |
| timestamp   | date and time of the reading         | 2026-04-01 13:30   |
| kwh         | energy used in that interval, in kWh | 0.412              |

Rules:
- Readings every 15, 30 or 60 minutes (worked out from the data).
- At least 42 days (a 28-day normal period plus a 14-day recent period); 60+ days is better.
- At least 20 customers; 50+ is better, because each meter is compared with similar ones.
- At most 5 million rows.
- kWh must be numbers with a dot for decimals. Negative values are set to missing.
- Missing readings are fine: short gaps are filled, long gaps stay empty (never zero).

NOT accepted: WIDE format (one column per customer, one row per time). Reshape it first so
each row is one customer at one time.

## 2. Consumers file (optional) - CSV
| column      | what it holds                 | example    |
|-------------|-------------------------------|------------|
| consumer_id | the same IDs as the readings  | M0001      |
| category    | domestic, commercial, ...     | domestic   |
| feeder      | the feeder the meter is on    | F01        |
| ward        | the ward the meter is in      | W01        |
| tariff_slab | optional                      | LT-I-A     |
| discom      | optional                      | DISCOM-A   |

Without this file the analysis still runs: customers are compared within their behaviour
group, and the feeder and ward views are unavailable.

## 3. Privacy
Files are processed on this computer only and deleted after the run. Use anonymised IDs:
no names, addresses or phone numbers.

## 4. What the results mean
This tool was built and tested on synthetic data only. Flags are reasons to check an account,
not proof of a problem. Thresholds are hand-picked starting points.
"""
