"""Describes each customer's habits with numbers.

The main result is the "24-number fingerprint": for each customer, what share of their daily
electricity is used in each hour of the day (h00 = midnight-1am ... h23 = 11pm-midnight).
The 24 shares add up to 1. This works for 15, 30 or 60-minute readings, because the
readings are first added up into whole hours.

Call graph:
    build_features(table)
      |- make_hourly_table(table)        readings -> hourly totals
      |- make_summary_numbers(...)       6 summary numbers per customer
      |     '- calculate_trend_slope(daily_table)
      '- make_fingerprints(...)          the 24-number fingerprint per customer
"""
import numpy as np
import pandas as pd

FINGERPRINT_COLUMNS = []
for hour in range(24):
    FINGERPRINT_COLUMNS.append(f"h{hour:02d}")


def make_hourly_table(table):
    """Adds up the readings in each hour -> one value per hour.
    In: the clean table (rows = reading slots). Out: a table with one row per hour.
    An hour with no readings at all stays empty instead of becoming 0."""
    hourly_groups = table.resample("1h")
    return hourly_groups.sum(min_count=1)


def make_fingerprints(hourly_table):
    """For each customer: average usage in each hour of the day, then divide by the total.
    In: the hourly table. Out: one row per customer with columns h00..h23.

    Example: a customer who on average uses 1.4 kWh at 8pm and 10 kWh in a whole day
    gets 1.4 / 10 = 0.14 in column h20.
    """
    hour_of_day = hourly_table.index.hour
    hour_groups = hourly_table.groupby(hour_of_day)
    average_per_hour = hour_groups.mean()                           # 24 rows x customers
    total_per_day = average_per_hour.sum()                          # one total per customer
    shares = average_per_hour / total_per_day                       # each hour's share of the day

    shares.index = FINGERPRINT_COLUMNS
    one_row_per_customer = shares.T
    return one_row_per_customer


def calculate_trend_slope(daily_table):
    """For each customer: how fast usage rises or falls per day, relative to their average.
    (A straight line is fitted through the daily totals; its steepness is the slope.)
    In: a table of daily totals. Out: one slope per customer."""
    day_numbers = np.arange(len(daily_table))
    average_daily = daily_table.mean()
    slopes = {}

    for customer_id in daily_table.columns:
        daily_values = daily_table[customer_id]
        is_present = daily_values.notna()
        has_data = is_present.values
        if has_data.sum() > 3:
            line_numbers = np.polyfit(day_numbers[has_data], daily_values.values[has_data], 1)
            steepness = line_numbers[0]
        else:
            steepness = np.nan
        slopes[customer_id] = steepness

    slopes = pd.Series(slopes)
    average_without_zero = average_daily.replace(0, np.nan)
    relative_slope = slopes / average_without_zero
    return relative_slope


def make_summary_numbers(table, hourly_table):
    """Six simple numbers per customer.
    In: the clean table and the hourly table. Out: one row per customer."""
    daily_groups = table.resample("1D")
    daily_table = daily_groups.sum(min_count=1)
    hour_of_day = hourly_table.index.hour
    hour_groups = hourly_table.groupby(hour_of_day)
    average_per_hour = hour_groups.mean()

    # weekend vs weekday usage
    is_weekend = hourly_table.index.dayofweek >= 5
    weekend_average = hourly_table[is_weekend].mean()
    weekday_average = hourly_table[~is_weekend].mean()
    weekday_without_zero = weekday_average.replace(0, np.nan)

    # share of readings that are (almost) zero; missing readings are not counted as zero
    filled_for_check = table.fillna(1)
    is_zero = filled_for_check <= 1e-6

    summary = pd.DataFrame({
        "avg_daily_kwh": daily_table.mean(),
        "peak_hour": average_per_hour.idxmax(),
        "peak_to_avg": average_per_hour.max() / average_per_hour.mean(),
        "weekend_ratio": weekend_average / weekday_without_zero,
        "trend_slope": calculate_trend_slope(daily_table),
        "zero_frac": is_zero.mean(),
    })
    return summary


def build_features(table):
    """Returns one row per customer: 6 summary numbers + 24 fingerprint numbers.
    In: the clean table. Out: the features table."""
    hourly_table = make_hourly_table(table)
    summary = make_summary_numbers(table, hourly_table)
    fingerprints = make_fingerprints(hourly_table)

    features = summary.join(fingerprints)
    features = features.fillna(0.0)
    return features
