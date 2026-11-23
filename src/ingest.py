"""Cleaning: turns a raw readings file into one tidy table.

The tidy table has one ROW for every reading slot (every 15, 30 or 60 minutes) and one
COLUMN for every customer. The time between readings is worked out from the data itself.

Call graph:
    clean_pipeline(path, settings)
      |- load_readings(path)                    read the CSV file, set negative kWh to missing
      |- infer_minutes_per_reading(readings)    15, 30 or 60, from the most common gap
      |- build_table(readings, minutes)         remove duplicates, put every meter on one clock
      |- fill_short_gaps(table, max_gap)        fill short holes (leave longer holes empty)
      |     '- find_long_gaps(is_missing, max_gap)
      |- drop_low_coverage(table, min_share)    remove meters that have too little data
      '- pick_cleaning_examples(...)            keep 3 days of two example meters, before/after
            |- longest_true_run()
            '- cut_example_window()
"""
import numpy as np
import pandas as pd
from . import config

# The only reading intervals the analysis supports, in minutes.
ALLOWED_MINUTES = [15, 30, 60]


def load_readings(path=None):
    """Reads a readings CSV with the columns consumer_id, timestamp and kwh.
    In: the file path (None = the demo file).
    Out: (readings table with those 3 columns, number of negative kWh values set to missing).
    Negative usage is impossible for a consumption meter, so it is treated as missing."""
    if path is None:
        path = config.RAW_DATA_FOLDER / "readings.csv"
    # IDs are read as text, so "1001" in the readings matches "1001" in a consumers file.
    readings = pd.read_csv(path, parse_dates=["timestamp"], dtype={"consumer_id": str})
    readings = readings[["consumer_id", "timestamp", "kwh"]]
    numeric_kwh = pd.to_numeric(readings["kwh"], errors="coerce")
    readings["kwh"] = numeric_kwh.astype(float)

    is_negative = readings["kwh"] < 0
    negative_count = int(is_negative.sum())
    readings.loc[is_negative, "kwh"] = np.nan
    return readings, negative_count


def infer_minutes_per_reading(readings):
    """Works out how many minutes lie between readings.
    In: the readings table. Out: 15, 30 or 60.
    It looks at the gaps between all the different timestamps and takes the middle
    (median) gap, so a few missing readings do not change the answer."""
    unique_times = readings["timestamp"].unique()
    sorted_times = np.sort(unique_times)
    if len(sorted_times) < 2:
        raise ValueError("The readings need at least two different timestamps.")
    gaps = np.diff(sorted_times)
    gap_minutes = pd.to_timedelta(gaps) / pd.Timedelta(minutes=1)
    median_gap = float(np.median(gap_minutes))
    minutes = int(round(median_gap))
    if minutes not in ALLOWED_MINUTES:
        raise ValueError(f"Readings are {minutes} minutes apart; only 15, 30 or 60 minutes "
                         "are supported.")
    return minutes


def build_table(readings, minutes_per_reading):
    """Puts all meters on one clock.

    Step 1: if the same (customer, time) appears twice, average the two values.
    Step 2: rearrange so rows = time slots and columns = customers.
    Step 3: add a row for every slot that no meter reported (so nothing is skipped).
    In: the readings and the minutes between readings.
    Out: (the table, the number of duplicate rows that were merged).
    """
    unique_rows = readings.drop_duplicates(["consumer_id", "timestamp"])
    duplicates_found = len(readings) - len(unique_rows)

    grouped = readings.groupby(["timestamp", "consumer_id"])
    kwh_groups = grouped["kwh"]
    averaged = kwh_groups.mean()
    table = averaged.unstack("consumer_id")

    first_time = table.index.min()
    last_time = table.index.max()
    full_clock = pd.date_range(first_time, last_time, freq=f"{minutes_per_reading}min")
    table = table.reindex(full_clock)

    return table, duplicates_found


def find_long_gaps(is_missing, max_gap_readings):
    """Takes a list of True/False (True = reading missing) for ONE customer.
    In: that list and the longest gap that may be filled (in readings).
    Out: a list of True/False that is True only inside gaps longer than that.

    Example with max_gap_readings = 4:
        is_missing = F T T F T T T T T F   (a gap of 2, then a gap of 5)
        result     = F F F F T T T T T F   (only the gap of 5 is 'too long')
    """
    too_long = np.zeros(len(is_missing), dtype=bool)
    gap_start = None

    for position in range(len(is_missing)):
        if is_missing[position]:
            if gap_start is None:
                gap_start = position                      # a new gap begins here
        else:
            if gap_start is not None:
                gap_length = position - gap_start
                if gap_length > max_gap_readings:
                    too_long[gap_start:position] = True
                gap_start = None                          # the gap has ended

    if gap_start is not None:                             # the table ended while inside a gap
        gap_length = len(is_missing) - gap_start
        if gap_length > max_gap_readings:
            too_long[gap_start:] = True

    return too_long


def fill_short_gaps(table, max_gap_readings):
    """Fills short holes with a straight line between the readings on either side.
    Long holes are put back to empty, because guessing them would be making up data.
    In: the table and the longest gap that may be filled (in readings).
    Out: (filled table, True/False table showing which cells we filled)."""
    was_missing = table.isna()

    # First fill every hole with a straight line...
    filled = table.interpolate(method="linear", limit_area="inside")

    # ...then undo it for the holes that were too long.
    for customer_id in table.columns:
        missing_for_customer = was_missing[customer_id].values
        too_long = find_long_gaps(missing_for_customer, max_gap_readings)
        filled.loc[too_long, customer_id] = np.nan

    is_filled_now = filled.notna()
    cells_we_filled = was_missing & is_filled_now
    return filled, cells_we_filled


def drop_low_coverage(table, min_valid_share):
    """Removes meters where less than min_valid_share of the readings are valid.
    In: the table and the smallest share of valid readings a meter needs (e.g. 0.80).
    Out: (the table without those meters, the valid share of every meter)."""
    is_valid = table.notna()
    valid_share = is_valid.mean()
    is_good = valid_share >= min_valid_share
    good_meters = valid_share[is_good].index
    table = table[good_meters]
    return table, valid_share


def longest_true_run(true_false_values):
    """Finds the longest unbroken run of True values.
    In: a numpy array of True/False.
    Out: (start position, length) of the longest run; (None, 0) if there is no True."""
    best_start = None
    best_length = 0
    run_start = None
    for position in range(len(true_false_values) + 1):
        is_true = position < len(true_false_values) and true_false_values[position]
        if is_true and run_start is None:
            run_start = position                         # a run begins
        if not is_true and run_start is not None:
            run_length = position - run_start            # the run has ended
            if run_length > best_length:
                best_start = run_start
                best_length = run_length
            run_start = None
    return best_start, best_length


def cut_example_window(customer_id, example_type, centre, table_before, table_after,
                       cells_we_filled, readings_per_day):
    """Cuts out 3 days of one meter around one cleaning event, before and after cleaning.
    In: the meter, the kind of example, the position of the event, the table before and
        after cleaning, the "we filled this" table, and the readings per day.
    Out: a table with consumer_id, example_type, timestamp, kwh_before, kwh_after, was_filled."""
    half_window = int(readings_per_day * 1.5)        # 1.5 days each side = a 3-day window
    start = max(centre - half_window, 0)
    end = min(centre + half_window, len(table_before))
    timestamps = table_before.index[start:end]
    window = pd.DataFrame({
        "consumer_id": customer_id,
        "example_type": example_type,
        "timestamp": timestamps,
        "kwh_before": table_before[customer_id].values[start:end],
        "kwh_after": table_after[customer_id].values[start:end],
        "was_filled": cells_we_filled[customer_id].values[start:end],
    })
    return window


def pick_cleaning_examples(table_before, table_after, cells_we_filled, readings_per_day):
    """Picks two example meters that show what cleaning did:
        "short gap filled"     - the meter with the longest hole that we filled
        "long gap left empty"  - the first meter with a hole too long to fill
    Each window is centred on the middle of its hole, so the whole hole is visible.
    In: the table before filling, the clean table, the "we filled this" table and the
        readings per day. Out: one table with 3 days of each example (may be empty)."""
    examples = []
    kept_meters = list(table_after.columns)

    best_meter = None
    best_start = None
    best_length = 0
    for customer_id in kept_meters:
        run_start, run_length = longest_true_run(cells_we_filled[customer_id].values)
        if run_length > best_length:
            best_meter = customer_id
            best_start = run_start
            best_length = run_length
    if best_meter is not None:
        centre = best_start + best_length // 2
        examples.append(cut_example_window(best_meter, "short gap filled", centre,
                                           table_before, table_after, cells_we_filled,
                                           readings_per_day))

    for customer_id in kept_meters:
        is_empty = table_after[customer_id].isna()
        run_start, run_length = longest_true_run(is_empty.values)
        if run_start is not None:
            centre = run_start + run_length // 2
            examples.append(cut_example_window(customer_id, "long gap left empty", centre,
                                               table_before, table_after, cells_we_filled,
                                               readings_per_day))
            break

    if len(examples) == 0:
        return pd.DataFrame(columns=["consumer_id", "example_type", "timestamp",
                                     "kwh_before", "kwh_after", "was_filled"])
    return pd.concat(examples, ignore_index=True)


def clean_pipeline(path, settings):
    """Runs all the cleaning steps.
    In: the readings file path (None = demo file) and the settings dictionary.
    Out: (clean table, a small report of what happened, example meters before/after).
    The report includes minutes_per_reading, which every later step needs."""
    readings, negative_count = load_readings(path)
    minutes_per_reading = infer_minutes_per_reading(readings)
    readings_per_day = 24 * 60 // minutes_per_reading
    max_gap_readings = settings["max_gap_minutes"] // minutes_per_reading

    table, duplicates_found = build_table(readings, minutes_per_reading)
    table_before_fill = table
    table, cells_we_filled = fill_short_gaps(table, max_gap_readings)
    table, valid_share = drop_low_coverage(table, settings["min_valid_share"])
    examples = pick_cleaning_examples(table_before_fill, table, cells_we_filled, readings_per_day)

    is_dropped = valid_share < settings["min_valid_share"]
    filled_per_meter = cells_we_filled.sum()
    missing_cells = table.isna()
    missing_per_meter = missing_cells.sum()
    report = {
        "rows_in": len(readings),
        "duplicates_merged": duplicates_found,
        "negative_values_removed": negative_count,
        "consumers_kept": table.shape[1],
        "consumers_dropped": int(is_dropped.sum()),
        "cells_imputed": int(filled_per_meter.sum()),
        "cells_still_missing": int(missing_per_meter.sum()),
        "minutes_per_reading": minutes_per_reading,
    }
    return table, report, examples
