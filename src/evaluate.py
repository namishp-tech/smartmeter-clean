"""TESTING: checks our results against the secret answer key (ground_truth.csv).

This only works on fake data, where we planted the problems ourselves. On real data there is
no answer key, so this step is skipped.

Each check prints its result AND returns the numbers, so they can also be saved as tables
for the dashboard's accuracy section.

Call graph:
    check_segments(...)        did the groups match the true customer types?    -> score
    check_problems(...)        did we catch the planted spikes, drops and zero meters?
      '- score_one_problem_type(...)                                            -> one row
    check_change_days(...)     did we guess the right start day?                -> errors
    check_high_energy(...)     did we find the planted big households?          -> found, planted
"""
import pandas as pd
from sklearn.metrics import adjusted_rand_score


def check_segments(segments, answer_key, consumers):
    """Shows which true customer types ended up in which group, plus one overall score.
    In: the groups we found, the answer key and the consumers table.
    Out: the adjusted Rand score (1.0 = perfect match, 0 = random)."""
    joined = segments.join(answer_key).join(consumers)

    print("Segment sizes:")
    segment_sizes = joined["segment_label"].value_counts()
    print(segment_sizes.to_string())

    print("\nSegment x true archetype (each row = a group we found, each column = the true type):")
    cross_table = pd.crosstab(joined["segment_label"], joined["archetype"])
    print(cross_table.to_string())

    score = adjusted_rand_score(joined["archetype"], joined["segment_id"])
    print(f"\nAdjusted Rand vs true archetype: {score:.3f}   (1.0 = perfect match, 0 = random)")
    return float(score)


def score_one_problem_type(joined, planted_name, flag_name):
    """Compares what we planted with what we flagged, for ONE problem type.
    In: the answer key joined with our flags, the planted name and our flag name.
    Out: a dictionary with planted, caught, false_alarms, recall and precision."""
    was_planted = joined["anomaly"] == planted_name
    was_flagged = joined["flag"] == flag_name

    planted_count = int(was_planted.sum())
    planted_and_flagged = was_planted & was_flagged
    flagged_not_planted = ~was_planted & was_flagged
    caught = int(planted_and_flagged.sum())                       # planted AND flagged
    false_alarms = int(flagged_not_planted.sum())                 # flagged but NOT planted

    recall = caught / max(planted_count, 1)                       # of real problems, how many found
    precision = caught / max(caught + false_alarms, 1)            # of flags raised, how many real

    print(f"  {planted_name:5s}: planted={planted_count:2d}  caught={caught:2d}  "
          f"false alarms={false_alarms}  recall={recall:.0%}  precision={precision:.0%}")
    return {
        "problem": flag_name,
        "planted": planted_count,
        "caught": caught,
        "false_alarms": false_alarms,
        "recall": recall,
        "precision": precision,
    }


def check_problems(flags, answer_key):
    """Prints recall and precision for each problem type, plus wrongly flagged clean meters.
    In: our flags and the answer key.
    Out: (list of one row per problem type, clean meters wrongly flagged, clean meter count)."""
    joined = answer_key.join(flags[["flag"]])
    joined["flag"] = joined["flag"].fillna("none")

    print("Per problem type (truth -> found):")
    rows = []
    rows.append(score_one_problem_type(joined, "spike", "sudden_increase"))
    rows.append(score_one_problem_type(joined, "drop", "sudden_decrease"))
    rows.append(score_one_problem_type(joined, "zero", "zero_consumption"))

    is_clean = joined["anomaly"].isin(["none", "high_consumer"])
    is_flagged = joined["flag"] != "none"
    clean_but_flagged = is_clean & is_flagged
    wrongly_flagged = int(clean_but_flagged.sum())
    clean_count = int(is_clean.sum())
    print(f"  clean meters wrongly flagged: {wrongly_flagged} of {clean_count}")
    return rows, wrongly_flagged, clean_count


def check_change_days(flags, answer_key):
    """For spike/drop meters we caught: how many days off was our guess of the start day?
    In: our flags and the answer key.
    Out: (median error in days, worst error in days, number of meters checked)."""
    change_flags = flags[flags["flag"].isin(["sudden_increase", "sudden_decrease"])]
    joined = change_flags.join(answer_key)
    joined = joined[joined["onset_day"] >= 0]

    differences = joined["est_change_day"] - joined["onset_day"]
    errors_in_days = differences.abs()
    print(f"\nChange-day estimate: median error = {errors_in_days.median():.1f} days, "
          f"worst error = {errors_in_days.max():.0f} days (over {len(joined)} caught meters)")
    return float(errors_in_days.median()), float(errors_in_days.max()), len(joined)


def check_high_energy(ranking, answer_key, top_percent):
    """How many of the planted big households are among the meters we marked high-energy?
    In: our ranking, the answer key, and the "top X%" used for high energy.
    Out: (planted big households found, planted big households in total)."""
    joined = answer_key.join(ranking)
    planted = joined["anomaly"] == "high_consumer"
    found = planted & joined["high_energy"]

    print(f"\nHigh-energy: flagged {int(ranking['high_energy'].sum())} meters "
          f"(top {top_percent}% within peer group); {int(found.sum())} of {int(planted.sum())} "
          f"planted big households among them")
    return int(found.sum()), int(planted.sum())
