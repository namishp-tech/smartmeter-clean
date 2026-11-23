"""Makes FAKE smart-meter data, with problems planted on purpose, plus an answer key.

Why fake data? There is no public Indian smart-meter dataset. With fake data we know the right
answers, so we can measure how good our code is.

Three files are written to data/raw/:
    readings.csv      one row per customer per 30 minutes (messy on purpose)
    consumers.csv     who each customer is (category, feeder, ward ...)
    ground_truth.csv  the secret answer key (customer type and which problem was planted)

Call graph:
    write_files()
      '- make_everything()
            |- make_daily_shapes()      -> make_hill()
            |- make_one_customer()
            '- make_data_messy()
"""
import numpy as np
import pandas as pd
from . import config

NETWORK_COMPANIES = ["APSPDCL", "APEPDCL", "APCPDCL"]     # placeholder names

# For each customer type: (category, (smallest, biggest) kWh per day, weekend multiplier)
CUSTOMER_TYPES = {
    "domestic_evening": ("domestic",     (4, 10),    1.10),
    "domestic_twin":    ("domestic",     (5, 12),    1.15),
    "domestic_daytime": ("domestic",     (5, 12),    1.20),
    "commercial":       ("commercial",   (15, 60),   0.30),
    "agricultural":     ("agricultural", (20, 50),   1.00),
    "industrial":       ("industrial",   (100, 300), 0.90),
}

# How common each type is (same order as CUSTOMER_TYPES above)
SHARE_OF_EACH_TYPE = [0.28, 0.20, 0.13, 0.17, 0.16, 0.06]


def make_hill(hours, centre_hour, width, height):
    """One smooth 'hill' of usage around centre_hour. The clock wraps around midnight."""
    distance = np.abs(hours - centre_hour)
    wrapped_distance = np.minimum(distance, 24 - distance)
    hill = height * np.exp(-0.5 * (wrapped_distance / width) ** 2)
    return hill


def make_daily_shapes():
    """Returns {customer type: 24 numbers} - how a typical weekday looks. Each adds up to 1."""
    hours = np.arange(24)

    raw_shapes = {}
    raw_shapes["domestic_evening"] = 0.25 + make_hill(hours, 20, 2.0, 2.0)
    raw_shapes["domestic_twin"] = (0.25
                                   + make_hill(hours, 7, 1.5, 1.2)
                                   + make_hill(hours, 20, 2.0, 1.8))
    raw_shapes["domestic_daytime"] = 0.30 + make_hill(hours, 13, 4.0, 1.0)
    raw_shapes["commercial"] = 0.15 + make_hill(hours, 14, 4.0, 1.5)
    raw_shapes["agricultural"] = 0.10 + make_hill(hours, 2, 3.0, 2.0)
    raw_shapes["industrial"] = 1.00 + make_hill(hours, 12, 6.0, 0.15)

    shapes = {}
    for customer_type, raw_shape in raw_shapes.items():
        shapes[customer_type] = raw_shape / raw_shape.sum()     # make them add up to 1
    return shapes


def make_one_customer(customer_number, rng, daily_shapes, calendar):
    """Builds ONE customer. Returns (readings table, info row, answer-key row).

    The order of the random draws below matters: changing it changes the fake data."""
    customer_id = f"C{customer_number:05d}"
    type_names = list(CUSTOMER_TYPES)
    type_probabilities = np.array(SHARE_OF_EACH_TYPE) / sum(SHARE_OF_EACH_TYPE)

    # --- pick who this customer is ---
    customer_type = rng.choice(type_names, p=type_probabilities)
    category, (smallest_day, biggest_day), weekend_multiplier = CUSTOMER_TYPES[customer_type]
    kwh_per_day = rng.uniform(smallest_day, biggest_day)

    # --- this customer's own version of the typical 24-hour shape ---
    shape_wobble = rng.normal(1, 0.05, 24).clip(0.8)
    my_shape = daily_shapes[customer_type] * shape_wobble

    # --- build the usage for every 30-minute slot ---
    readings_per_hour = config.READINGS_PER_DAY // 24
    usage = kwh_per_day * (my_shape[calendar["hour_of_slot"]] / readings_per_hour)
    weekend_factor = np.where(calendar["is_weekend"], weekend_multiplier, 1.0)
    usage = usage * weekend_factor
    usage = usage * calendar["season"]
    random_noise = rng.lognormal(0, 0.15, len(calendar["timeline"]))
    usage = usage * random_noise

    # --- for about 16% of customers, plant ONE problem ---
    problem = "none"
    problem_start_day = -1
    if rng.random() < 0.16:
        problem_start_day = int(rng.integers(40, calendar["days"] - 15))
        problem = str(rng.choice(["spike", "drop", "zero"]))
        after_problem_starts = calendar["day_of_slot"] >= problem_start_day
        if problem == "spike":
            usage[after_problem_starts] = usage[after_problem_starts] * 2.5
        elif problem == "drop":
            usage[after_problem_starts] = usage[after_problem_starts] * 0.35
        else:
            usage[after_problem_starts] = 0.0

    # --- mark big households (only if no other problem was planted) ---
    is_big_household = kwh_per_day > biggest_day * 0.92
    if problem == "none" and category == "domestic" and is_big_household:
        problem = "high_consumer"

    # --- where this customer lives in the network ---
    feeder_number = rng.integers(1, 13)
    feeder = f"F{feeder_number:02d}"
    if category == "domestic":
        tariff_choices = ["LT-I-A", "LT-I-B"]
    else:
        tariff_choices = ["LT-II", "HT-I"]
    tariff_slab = str(rng.choice(tariff_choices))
    network_company = NETWORK_COMPANIES[int(feeder[1:]) % 3]
    ward_number = rng.integers(1, 40)
    ward = f"W{ward_number:02d}"

    readings = pd.DataFrame({
        "consumer_id": customer_id,
        "timestamp": calendar["timeline"],
        "kwh": usage.round(4),
    })
    info_row = {
        "consumer_id": customer_id, "category": category, "tariff_slab": tariff_slab,
        "discom": network_company, "feeder": feeder, "ward": ward,
    }
    answer_key_row = {
        "consumer_id": customer_id, "archetype": customer_type,
        "anomaly": problem, "onset_day": problem_start_day,
    }
    return readings, info_row, answer_key_row


def make_data_messy(readings, customer_ids, timeline, rng, seed):
    """Real meter data is never perfect, so we damage ours on purpose:
       1) delete a few readings at random, 2) give some meters a 2-day blackout,
       3) repeat a few rows (duplicates)."""
    # 1) random missing readings (about 0.2%)
    keep_this_row = rng.random(len(readings)) >= 0.002
    readings = readings[keep_this_row]

    # 2) two-day blackouts for 5% of meters
    number_of_blackouts = int(0.05 * len(customer_ids))
    blackout_customers = rng.choice(customer_ids, size=number_of_blackouts, replace=False)
    for customer_id in blackout_customers:
        last_possible_start = len(timeline) - 200
        blackout_start = timeline[int(rng.integers(0, last_possible_start))]
        blackout_end = blackout_start + pd.Timedelta(days=2)
        is_this_customer = readings.consumer_id == customer_id
        is_inside_blackout = (readings.timestamp >= blackout_start) & (readings.timestamp < blackout_end)
        readings = readings[~(is_this_customer & is_inside_blackout)]

    # 3) duplicate rows (0.1% of rows appear twice), then shuffle everything
    duplicate_rows = readings.sample(frac=0.001, random_state=seed)
    readings = pd.concat([readings, duplicate_rows], ignore_index=True)
    readings = readings.sample(frac=1, random_state=seed)
    return readings


def make_everything(n_consumers=250, days=90, start="2026-04-01", seed=config.RANDOM_SEED):
    """Makes all customers, then damages the data. Returns 3 tables."""
    rng = np.random.default_rng(seed)
    daily_shapes = make_daily_shapes()

    # Calendar facts about every 30-minute slot, shared by all customers
    timeline = pd.date_range(start, periods=days * config.READINGS_PER_DAY,
                             freq=f"{config.MINUTES_PER_READING}min")
    readings_per_hour = config.READINGS_PER_DAY // 24
    hour_of_one_day = np.repeat(np.arange(24), readings_per_hour)
    calendar = {
        "days": days,
        "timeline": timeline,
        "hour_of_slot": np.tile(hour_of_one_day, days),
        "day_of_slot": np.repeat(np.arange(days), config.READINGS_PER_DAY),
        "is_weekend": timeline.dayofweek.values >= 5,
        "season": 1 + 0.15 * np.sin(np.linspace(0, np.pi, len(timeline))),   # warming up
    }

    all_readings = []
    info_rows = []
    answer_key_rows = []
    for customer_number in range(n_consumers):
        readings, info_row, answer_key_row = make_one_customer(
            customer_number, rng, daily_shapes, calendar)
        all_readings.append(readings)
        info_rows.append(info_row)
        answer_key_rows.append(answer_key_row)

    readings = pd.concat(all_readings, ignore_index=True)
    customer_ids = [row["consumer_id"] for row in info_rows]
    readings = make_data_messy(readings, customer_ids, timeline, rng, seed)

    return readings, pd.DataFrame(info_rows), pd.DataFrame(answer_key_rows)


def write_files(**settings):
    """Makes the fake data and saves the 3 CSV files into data/raw/."""
    readings, consumers, answer_key = make_everything(**settings)
    config.RAW_DATA_FOLDER.mkdir(parents=True, exist_ok=True)
    readings.to_csv(config.RAW_DATA_FOLDER / "readings.csv", index=False)
    consumers.to_csv(config.RAW_DATA_FOLDER / "consumers.csv", index=False)
    answer_key.to_csv(config.RAW_DATA_FOLDER / "ground_truth.csv", index=False)
    return readings, consumers, answer_key
