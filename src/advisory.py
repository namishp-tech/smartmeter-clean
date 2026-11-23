"""Advice messages: short, plain-language suggestions a utility could send to a customer.

Rules (all simple and explainable):
    1. Evening-peak advice   - customer uses much more of their day in the evening than the
                               average of their peer group
    2. High-energy advice    - customer is in the top group of their peer group
    3. Rising-usage advice   - customer was flagged for a sudden, lasting increase

The peer group is the customer category when a consumers file is given, otherwise the
behaviour group. Customers flagged for zero consumption get no advice (they have a
different problem).

Call graph:
    make_all_advice(features, peer_groups, ranking, flags, first_date, settings)
      |- make_evening_advice(...)
      |     '- clock_words(hour)
      |- make_high_energy_advice(...)
      '- make_rising_usage_advice(...)
"""
import pandas as pd


def clock_words(hour):
    """Writes an hour of the day as clock words.
    In: a number from 0 to 24. Out: text such as "6pm", "12am" or "9am"."""
    hour = hour % 24
    if hour == 0:
        return "12am"
    if hour < 12:
        return f"{hour}am"
    if hour == 12:
        return "12pm"
    return f"{hour - 12}pm"


def make_evening_advice(features, peer_groups, meters_to_skip, settings):
    """Compares each customer's evening share with the average of their peer group.
    A customer far above their peer group is a good candidate for time-of-day advice.
    In: the features, each customer's peer group, meters to skip and the settings.
    Out: a list of advice rows (dictionaries)."""
    evening_columns = []
    for hour in range(settings["evening_first_hour"], settings["evening_last_hour"] + 1):
        evening_columns.append(f"h{hour:02d}")

    evening_hours = features[evening_columns]
    evening_share = evening_hours.sum(axis=1)                    # share of the day used in the evening
    peer_group = peer_groups.reindex(features.index)

    share_by_group = evening_share.groupby(peer_group)
    average_by_group = share_by_group.mean()
    group_average = peer_group.map(average_by_group)
    ratio = evening_share / group_average

    first_hour_text = clock_words(settings["evening_first_hour"])
    last_hour_text = clock_words(settings["evening_last_hour"] + 1)

    rows = []
    for customer_id in features.index:
        if customer_id in meters_to_skip:
            continue
        if ratio[customer_id] < settings["evening_excess_ratio"]:
            continue

        percent_of_day = evening_share[customer_id] * 100
        group_percent = group_average[customer_id] * 100
        message = (f"{percent_of_day:.0f}% of your electricity is used between {first_hour_text} "
                   f"and {last_hour_text}, compared "
                   f"with {group_percent:.0f}% for the average {peer_group[customer_id]} customer. "
                   f"Moving some flexible use (water heating, washing, pumps) outside these hours "
                   f"would help ease the evening peak.")
        rows.append({"consumer_id": customer_id, "advice_type": "evening_peak", "message": message})
    return rows


def make_high_energy_advice(ranking, meters_to_skip, settings):
    """Suggests an efficiency check for customers in the top group of their peer group.
    In: the ranking table, meters to skip and the settings. Out: a list of advice rows."""
    top_percent = 100 - settings["high_energy_percentile"]
    rows = []
    for customer_id in ranking.index:
        if customer_id in meters_to_skip:
            continue
        if not ranking.loc[customer_id, "high_energy"]:
            continue

        kwh_per_day = ranking.loc[customer_id, "avg_daily_kwh"]
        peer_group = ranking.loc[customer_id, "peer_group"]
        message = (f"You use {kwh_per_day:.1f} kWh a day, which is in the top {top_percent}% of "
                   f"{peer_group} customers. An energy-efficiency check could find savings.")
        rows.append({"consumer_id": customer_id, "advice_type": "high_energy", "message": message})
    return rows


def make_rising_usage_advice(flags, first_date):
    """Tells customers with a sudden, lasting increase to check for a new appliance or a fault.
    In: the flags table and the first date of the data. Out: a list of advice rows."""
    rows = []
    is_rising = flags["flag"] == "sudden_increase"
    rising = flags[is_rising]
    for customer_id in rising.index:
        times_normal = rising.loc[customer_id, "times_normal"]
        change_day = int(rising.loc[customer_id, "est_change_day"])
        change_date = first_date + pd.Timedelta(days=change_day)
        message = (f"Your usage has risen to about {times_normal:.1f}x its normal level since around "
                   f"{change_date:%d %b}. This can be a new appliance or a fault, so it is worth checking.")
        rows.append({"consumer_id": customer_id, "advice_type": "rising_usage", "message": message})
    return rows


def make_all_advice(features, peer_groups, ranking, flags, first_date, settings):
    """Writes every advice message.
    In: features, peer groups, the high-energy ranking, the flags, the first date and the
        settings. Out: one table with a row per (customer, advice message)."""
    is_zero_flag = flags["flag"] == "zero_consumption"
    zero_meters = set(flags.index[is_zero_flag])

    all_rows = []
    all_rows = all_rows + make_evening_advice(features, peer_groups, zero_meters, settings)
    all_rows = all_rows + make_high_energy_advice(ranking, zero_meters, settings)
    all_rows = all_rows + make_rising_usage_advice(flags, first_date)

    advice = pd.DataFrame(all_rows, columns=["consumer_id", "advice_type", "message"])
    return advice
