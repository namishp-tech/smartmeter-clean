"""All settings live here. To change how the project behaves, change a number in this file."""
from pathlib import Path

# ---------------------------------------------------------------------------
# Folders
# ---------------------------------------------------------------------------
SRC_FOLDER = Path(__file__).resolve().parent
PROJECT_FOLDER = SRC_FOLDER.parent
RAW_DATA_FOLDER = PROJECT_FOLDER / "data" / "raw"
PROCESSED_FOLDER = PROJECT_FOLDER / "data" / "processed"
OUTPUT_FOLDER = PROJECT_FOLDER / "outputs"
RESULTS_FOLDER = OUTPUT_FOLDER / "results"     # saved result tables that the dashboard will read

# ---------------------------------------------------------------------------
# The meter data
# ---------------------------------------------------------------------------
MINUTES_PER_READING = 30                                  # one reading every 30 minutes
READINGS_PER_DAY = 24 * 60 // MINUTES_PER_READING         # = 48

# ---------------------------------------------------------------------------
# Cleaning
# ---------------------------------------------------------------------------
MAX_GAP_TO_FILL = 4          # fill a hole only if it is 4 readings (2 hours) or shorter
MIN_VALID_SHARE = 0.80       # drop a meter if less than 80% of its readings are valid

# ---------------------------------------------------------------------------
# Grouping customers (K-means)
# ---------------------------------------------------------------------------
GROUP_COUNTS_TO_TRY = range(3, 7)    # try 3, 4, 5 and 6 groups
RANDOM_SEED = 42                     # makes results repeatable

# Naming the groups (used in segment.label_clusters). Chosen by hand by looking at the
# synthetic data - re-check them on real data.
FLAT_GROUP_MAX_PEAK_SHARE = 0.065    # busiest hour holds < 6.5% of the day -> "flat"
MORNING_BUMP_MIN_SHARE = 0.055       # 6-8am hour holds > 5.5% of the day -> "has a morning bump"

# ---------------------------------------------------------------------------
# Finding problems (anomaly detection)
# ---------------------------------------------------------------------------
NORMAL_PERIOD_DAYS = 28      # a meter's "normal" = its first 28 days
RECENT_PERIOD_DAYS = 14      # "now" = its last 14 days
ZERO_DAY_LIMIT = 0.02        # a day is "zero" if usage is under 2% of the meter's normal day
ZERO_DAYS_IN_A_ROW = 3       # flag a meter if its most recent 3+ days are all zero
MIN_CHANGE_SIZE = 0.30       # log-scale size of the smallest change that counts: about 35% UP
                             # (e^0.30 = 1.35) or 26% DOWN (e^-0.30 = 0.74). The dashboard
                             # computes these two percentages from this number.
PEER_Z_LIMIT = 3.5           # change must also be this unusual compared with similar customers

# ---------------------------------------------------------------------------
# High-energy ranking and advice messages
# ---------------------------------------------------------------------------
HIGH_ENERGY_PERCENTILE = 90          # top 10% of their category = "high energy"
EVENING_FIRST_HOUR = 18              # evening window = 6pm ...
EVENING_LAST_HOUR = 21               # ... to the end of the 9pm hour (10pm)
EVENING_EXCESS_RATIO = 1.30          # advise if evening share is 30% above similar customers


# ---------------------------------------------------------------------------
# All thresholds as ONE dictionary.
# The pipeline is given this dictionary (or a changed copy of it, for example from the
# dashboard's "Advanced settings"), so no step needs to read the numbers above directly.
# ---------------------------------------------------------------------------
def default_settings():
    """Gives the standard thresholds, the same numbers as above.
    In: nothing. Out: a new dictionary that the caller may change safely."""
    settings = {
        # cleaning
        "max_gap_minutes": 120,                  # fill holes up to 2 hours (= 4 half-hour readings)
        "min_valid_share": MIN_VALID_SHARE,
        # grouping
        "group_counts_to_try": list(GROUP_COUNTS_TO_TRY),
        "random_seed": RANDOM_SEED,
        "flat_group_max_peak_share": FLAT_GROUP_MAX_PEAK_SHARE,
        "morning_bump_min_share": MORNING_BUMP_MIN_SHARE,
        # finding problems
        "normal_period_days": NORMAL_PERIOD_DAYS,
        "recent_period_days": RECENT_PERIOD_DAYS,
        "zero_day_limit": ZERO_DAY_LIMIT,
        "zero_days_in_a_row": ZERO_DAYS_IN_A_ROW,
        "min_change_size": MIN_CHANGE_SIZE,
        "peer_z_limit": PEER_Z_LIMIT,
        # ranking and advice
        "high_energy_percentile": HIGH_ENERGY_PERCENTILE,
        "evening_first_hour": EVENING_FIRST_HOUR,
        "evening_last_hour": EVENING_LAST_HOUR,
        "evening_excess_ratio": EVENING_EXCESS_RATIO,
    }
    return settings
