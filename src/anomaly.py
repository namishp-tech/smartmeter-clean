"""Finds problem meters: (a) zero consumption, (b) a sudden, lasting jump or drop in usage.

Nothing here is "trained". These are rules and statistics applied to each meter's own history,
so there is no training/testing split. We check the results afterwards in evaluate.py.

Call graph:
    find_problems(table, segments, settings, readings_per_day)
      |- make_daily_table(table, readings_per_day)   readings -> kWh per day
      |- find_zero_meters(daily_table, settings)     last few days all (nearly) zero
      |     '- count_zero_days_at_end(...)
      |- measure_level_changes(...)                  'now' vs 'normal' for every other meter
      |     '- remove_weekly_rhythm(...)             STL: separates slow trend from the weekly pattern
      |- compare_with_peers(...)                     is the change unusual vs similar customers?
      |- find_change_day(...)                        estimate the day a flagged change began
      '- describe_level_change(...)                  plain-language reason for a jump or drop
"""
import numpy as np
import pandas as pd
from statsmodels.tsa.seasonal import STL

# The columns of the flags table, so an empty result still has the right shape.
FLAG_COLUMNS = ["flag", "strength", "reason", "times_normal", "est_change_day"]


def make_daily_table(table, readings_per_day):
    """kWh per customer per day.
    In: the clean table and the number of readings in a full day (96, 48 or 24).
    Out: a table with one row per day and one column per customer.

    We use the average of the readings that exist x readings per day, so a few missing
    readings do not make a day look low. A day with less than half its readings becomes
    empty (NaN)."""
    day_groups = table.resample("1D")
    average_reading = day_groups.mean()
    is_present = table.notna()
    present_groups = is_present.resample("1D")
    share_present = present_groups.mean()
    daily_kwh = average_reading * readings_per_day
    daily_kwh = daily_kwh.where(share_present >= 0.5)
    return daily_kwh


def count_zero_days_at_end(daily_values, normal_day, zero_day_limit):
    """Counts how many of the most recent days in a row had (almost) zero usage.
    In: one meter's daily kWh, its normal day, and the "zero day" share (e.g. 0.02).
    Out: a whole number of days.
    A day with NO data is not counted as zero - silence is not the same as zero usage."""
    zero_limit = zero_day_limit * normal_day
    is_zero_series = daily_values < zero_limit
    is_zero_day = is_zero_series.values

    days_in_a_row = 0
    for position in range(len(is_zero_day) - 1, -1, -1):     # walk backwards from the last day
        if is_zero_day[position]:
            days_in_a_row += 1
        else:
            break
    return days_in_a_row


def find_zero_meters(daily_table, settings):
    """Finds meters whose most recent days are all (almost) zero.
    In: the daily table and the settings.
    Out: a Series customer -> number of zero days in a row, only for flagged meters."""
    zero_days = {}
    for customer_id in daily_table.columns:
        daily_values = daily_table[customer_id]
        first_days = daily_values.iloc[:settings["normal_period_days"]]
        normal_day = first_days.median()
        zero_days[customer_id] = count_zero_days_at_end(daily_values, normal_day,
                                                        settings["zero_day_limit"])

    zero_days = pd.Series(zero_days, name="zero_days_in_a_row", dtype=float)
    is_flagged = zero_days >= settings["zero_days_in_a_row"]
    flagged = zero_days[is_flagged]
    flagged = flagged.astype(int)
    return flagged


def remove_weekly_rhythm(daily_values):
    """Returns the slow trend of one customer's daily usage, with the weekly pattern removed.
    This stops a shop that is quiet every Sunday from looking like it 'dropped'.
    In: one meter's daily kWh. Out: the trend, one value per day."""
    without_gaps = daily_values.interpolate(limit_direction="both")
    stl_model = STL(without_gaps, period=7, robust=True)
    stl_result = stl_model.fit()
    return stl_result.trend


def measure_level_changes(daily_table, meters_to_skip, settings):
    """For each meter: log(usage now / usage normally).
    0 = no change, +0.69 = doubled, -0.69 = halved, -1.1 = down to a third.
    In: the daily table, meters to leave out (zero-usage meters) and the settings.
    Out: a Series customer -> log ratio."""
    changes = {}
    for customer_id in daily_table.columns:
        if customer_id in meters_to_skip:
            continue
        daily_values = daily_table[customer_id]
        is_present = daily_values.notna()
        # STL needs at least two full weeks of real days to find a weekly rhythm.
        if is_present.sum() < 14:
            continue
        trend = remove_weekly_rhythm(daily_values)
        normal_days = trend.iloc[:settings["normal_period_days"]]
        recent_days = trend.iloc[-settings["recent_period_days"]:]
        normal_level = normal_days.median()
        recent_level = recent_days.median()
        changes[customer_id] = np.log((recent_level + 0.1) / (normal_level + 0.1))
    return pd.Series(changes, name="log_ratio", dtype=float)


def compare_with_peers(changes, segment_names):
    """Robust z-score: how unusual is each meter's change compared with meters in the SAME group?
    If a whole group rises together (for example in summer), nobody stands out, so no one
    is flagged.
    In: every meter's log change and its group name. Out: one score per meter."""
    names = segment_names.reindex(changes.index)
    z_scores = pd.Series(np.nan, index=changes.index)

    for segment_name in names.unique():
        is_member = names == segment_name
        members = changes[is_member]
        typical_change = np.median(members)
        distance_from_middle = np.abs(members - typical_change)
        mad = np.median(distance_from_middle)       # "median absolute deviation": the typical distance
        mad = max(mad, 0.02)                        # never let it be ~0, or tiny differences look huge
        spread = 1.4826 * mad                       # 1.4826 makes MAD comparable to a standard deviation
        z_scores[members.index] = (members - typical_change) / spread
    return z_scores


def find_change_day(daily_values):
    """Guesses the day a lasting change began: the split day where the average level
    before and after differs the most (a simple 'CUSUM' search).
    In: one meter's daily kWh. Out: a day number (0 = first day of the data)."""
    without_gaps = daily_values.interpolate(limit_direction="both")
    log_values = np.log(without_gaps.values + 0.1)
    total_days = len(log_values)

    best_score = -1
    best_day = None
    for split_day in range(7, total_days - 7):
        average_before = log_values[:split_day].mean()
        average_after = log_values[split_day:].mean()
        size_weight = np.sqrt(split_day * (total_days - split_day) / total_days)
        score = abs(average_after - average_before) * size_weight
        if score > best_score:
            best_score = score
            best_day = split_day
    return best_day


def describe_level_change(times_normal, change_date):
    """Writes the plain-language reason for a sudden jump or drop.
    In: how many times its normal level the meter now uses (e.g. 0.33 or 2.4), and the
        date the change began. Out: one or two short sentences.
    The peer score itself is NOT written here: it is saved in the "strength" column
    and the dashboard shows it in a tooltip, so the main text stays plain."""
    if times_normal < 1:
        level_text = f"about {times_normal * 100:.0f}% of its own normal level"
    else:
        level_text = f"about {times_normal:.1f} times its own normal level"
    return (f"Usage is now {level_text}, far outside what similar customers did. "
            f"The change began around {change_date:%d %b %Y}.")


def find_problems(table, segments, settings, readings_per_day):
    """Finds zero-usage meters and sudden lasting jumps or drops.
    In: the clean table, the groups, the settings and the readings per day.
    Out: (flags table, daily table). The flags table has one row per flagged meter:
         flag type, strength, and a plain-language reason."""
    daily_table = make_daily_table(table, readings_per_day)
    flag_rows = []

    # --- Check 1: zero consumption ---
    zero_meters = find_zero_meters(daily_table, settings)
    for customer_id, days in zero_meters.items():
        first_days = daily_table[customer_id].iloc[:settings["normal_period_days"]]
        normal_day = first_days.median()
        flag_rows.append({
            "consumer_id": customer_id,
            "flag": "zero_consumption",
            "strength": float(days),
            "reason": f"No usage for the last {days} days in a row (own normal day was {normal_day:.1f} kWh)",
        })

    # --- Check 2: sudden lasting jump or drop (zero meters are skipped) ---
    changes = measure_level_changes(daily_table, set(zero_meters.index), settings)
    z_scores = compare_with_peers(changes, segments["segment_label"])

    for customer_id in changes.index:
        change = changes[customer_id]
        z = z_scores[customer_id]

        # A meter is flagged only if BOTH are true: the change is big enough to matter,
        # AND it is unusual compared with similar customers.
        change_is_big = abs(change) >= settings["min_change_size"]
        change_is_unusual = abs(z) >= settings["peer_z_limit"]
        if not (change_is_big and change_is_unusual):
            continue

        change_day = find_change_day(daily_table[customer_id])
        times_normal = float(np.exp(change))
        reason = describe_level_change(times_normal, daily_table.index[change_day])

        if change > 0:
            flag_type = "sudden_increase"
        else:
            flag_type = "sudden_decrease"
            reason = reason + " Possible bypass, fault or vacancy."

        flag_rows.append({
            "consumer_id": customer_id,
            "flag": flag_type,
            "strength": round(abs(float(z)), 1),
            "times_normal": round(times_normal, 2),
            "est_change_day": change_day,
            "reason": reason,
        })

    flags = pd.DataFrame(flag_rows, columns=["consumer_id"] + FLAG_COLUMNS)
    flags = flags.set_index("consumer_id")
    return flags, daily_table
