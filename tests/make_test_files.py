"""Builds test upload files from the demo readings:   python tests/make_test_files.py

Valid files (the analysis should finish and produce a dashboard):
    hourly.csv            60 customers, one reading every 60 minutes
    quarter_hourly.csv    60 customers, one reading every 15 minutes
    renamed_columns.csv   60 customers, columns named LCLid, tstp, energy (like the London data)
    no_consumers.csv      60 customers, run WITHOUT a consumers file
    consumers.csv         the consumers file used with hourly, quarter-hourly and renamed files

Invalid files (the upload checks should stop them with a clear message):
    only_20_days.csv      too short (needs at least 42 days)
    only_10_customers.csv too few customers (needs at least 20)
    missing_kwh.csv       no kWh column at all
    text_in_kwh.csv       the kWh column contains words
    wide_format.csv       one column per customer instead of one row per reading

The files are written to tests/files/. They are built from the synthetic demo data, so no
real customer data is involved.

Call graph:
    main()
      |- load_demo()                 demo readings + consumers, cut to 60 customers
      |- make_hourly(readings)
      |- make_quarter_hourly(readings)
      '- write(table, name)
"""
from pathlib import Path

import numpy as np
import pandas as pd

THIS_FILE = Path(__file__)
TESTS_FOLDER = THIS_FILE.resolve().parent
PROJECT_FOLDER = TESTS_FOLDER.parent
DEMO_FOLDER = PROJECT_FOLDER / "data" / "raw"
TEST_FILES_FOLDER = PROJECT_FOLDER / "tests" / "files"
CUSTOMERS_TO_KEEP = 60


def load_demo():
    """Reads the demo readings and consumers and keeps the first 60 customers.
    In: nothing. Out: (readings table, consumers table)."""
    readings = pd.read_csv(DEMO_FOLDER / "readings.csv", parse_dates=["timestamp"])
    consumers = pd.read_csv(DEMO_FOLDER / "consumers.csv")
    all_ids = sorted(consumers["consumer_id"])
    kept_ids = all_ids[:CUSTOMERS_TO_KEEP]
    is_kept_reading = readings["consumer_id"].isin(kept_ids)
    is_kept_consumer = consumers["consumer_id"].isin(kept_ids)
    return readings[is_kept_reading], consumers[is_kept_consumer]


def make_hourly(readings):
    """Adds up the two half-hour readings of each hour.
    In: half-hourly readings. Out: hourly readings (same three columns)."""
    hourly = readings.copy()
    hourly["timestamp"] = hourly["timestamp"].dt.floor("60min")
    grouped = hourly.groupby(["consumer_id", "timestamp"], as_index=False)
    hourly = grouped["kwh"].sum()
    return hourly


def make_quarter_hourly(readings):
    """Splits every half-hour reading into two equal 15-minute readings.
    In: half-hourly readings. Out: 15-minute readings (same three columns)."""
    first_half = readings.copy()
    first_half["kwh"] = first_half["kwh"] / 2
    second_half = first_half.copy()
    second_half["timestamp"] = second_half["timestamp"] + pd.Timedelta(minutes=15)
    quarter_hourly = pd.concat([first_half, second_half], ignore_index=True)
    quarter_hourly = quarter_hourly.sort_values(["consumer_id", "timestamp"])
    return quarter_hourly


def write(table, name):
    """Saves one test file. In: the table and the file name. Out: nothing."""
    path = TEST_FILES_FOLDER / name
    table.to_csv(path, index=False)
    print(f"  wrote {name}: {len(table):,} rows")


def main():
    """Builds every test file. In: nothing. Out: nothing (files in tests/files/)."""
    TEST_FILES_FOLDER.mkdir(parents=True, exist_ok=True)
    readings, consumers = load_demo()
    print(f"Demo cut to {CUSTOMERS_TO_KEEP} customers: {len(readings):,} half-hour readings")

    # ---- valid files ----
    write(make_hourly(readings), "hourly.csv")
    write(make_quarter_hourly(readings), "quarter_hourly.csv")
    renamed = readings.rename(columns={"consumer_id": "LCLid", "timestamp": "tstp",
                                       "kwh": "energy"})
    write(renamed, "renamed_columns.csv")
    write(readings, "no_consumers.csv")
    write(consumers, "consumers.csv")

    # ---- invalid files ----
    first_time = readings["timestamp"].min()
    cut_off = first_time + pd.Timedelta(days=20)
    is_early = readings["timestamp"] < cut_off
    write(readings[is_early], "only_20_days.csv")

    ten_ids = sorted(consumers["consumer_id"])[:10]
    is_ten = readings["consumer_id"].isin(ten_ids)
    write(readings[is_ten], "only_10_customers.csv")

    write(readings[["consumer_id", "timestamp"]], "missing_kwh.csv")

    with_text = readings.copy()
    with_text["kwh"] = with_text["kwh"].astype(str)
    random_numbers = np.random.default_rng(1)
    pick_rows = random_numbers.random(len(with_text)) < 0.10
    with_text.loc[pick_rows, "kwh"] = "not recorded"
    write(with_text, "text_in_kwh.csv")

    wide = readings.pivot_table(index="timestamp", columns="consumer_id", values="kwh")
    wide = wide.reset_index()
    write(wide, "wide_format.csv")


if __name__ == "__main__":
    main()
