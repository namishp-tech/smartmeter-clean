"""Builds the small "How it was built" tables that the dashboard shows.

These tables describe the run itself (what cleaning did, how the number of groups was
chosen, which hand-picked rules were used, and - on synthetic data only - how accurate the
results were). Nothing here changes any result; it only describes them.

Tables made here (all saved next to the other results):
    pipeline_cleaning          metric, value
    pipeline_cleaning_example  consumer_id, example_type, timestamp, kwh_before, kwh_after, was_filled
                               (made in ingest.pick_cleaning_examples, only passed through)
    pipeline_silhouette        groups, silhouette, chosen
    pipeline_flow              step, what, count
    pipeline_settings          stage, setting, value, meaning
    evaluation_by_problem      problem, planted, caught, false_alarms, recall, precision
    evaluation_summary         metric, value, meaning

Call graph:
    make_cleaning_table(cleaning_report)
    make_silhouette_table(silhouette_by_k, chosen_k)
    make_flow_table(cleaning_report, customer_count, group_count, flag_count,
                    advice_count, area_count)
    make_settings_table(settings, minutes_per_reading)
      '- describe_change_size(min_change_size)
    make_evaluation_tables(problem_rows, wrongly_flagged, clean_count, rand_score,
                           change_day_errors, high_energy_found)
"""
import math

import pandas as pd


def make_cleaning_table(cleaning_report):
    """Turns the cleaning report into a two-column table with plain names.
    In: the report dictionary from ingest.clean_pipeline.
    Out: a table with columns metric (words) and value (a whole number)."""
    plain_names = [
        ("rows_in", "Rows read"),
        ("duplicates_merged", "Duplicate rows merged"),
        ("negative_values_removed", "Negative readings set to missing"),
        ("cells_imputed", "Short gaps filled (readings)"),
        ("cells_still_missing", "Readings left empty (gap too long)"),
        ("consumers_kept", "Meters kept"),
        ("consumers_dropped", "Meters dropped (too little data)"),
        ("minutes_per_reading", "Minutes between readings"),
    ]
    rows = []
    for report_key, plain_name in plain_names:
        if report_key not in cleaning_report:
            continue
        rows.append({"metric": plain_name, "value": int(cleaning_report[report_key])})
    return pd.DataFrame(rows, columns=["metric", "value"])


def make_silhouette_table(silhouette_by_k, chosen_k):
    """Lists the silhouette score for every group count that was tried.
    In: a dictionary {group count: score} and the chosen group count.
    Out: a table with groups, silhouette and chosen (True for the chosen row)."""
    rows = []
    for group_count in sorted(silhouette_by_k):
        rows.append({
            "groups": int(group_count),
            "silhouette": float(silhouette_by_k[group_count]),
            "chosen": int(group_count) == int(chosen_k),
        })
    return pd.DataFrame(rows, columns=["groups", "silhouette", "chosen"])


def make_flow_table(cleaning_report, customer_count, group_count, flag_count,
                    advice_count, area_count):
    """Describes the six steps of the pipeline, each with one headline count.
    In: the cleaning report and the counts made by the later steps (area_count may be 0
        when there is no consumers file).
    Out: a table with step, what (plain words) and count."""
    if area_count > 0:
        summary_text = f"advice messages written; {area_count} feeders and wards summarised"
    else:
        summary_text = "advice messages written (no feeder/ward summary: no consumers file)"
    rows = [
        {"step": "1. Read", "what": "meter readings read", "count": int(cleaning_report["rows_in"])},
        {"step": "2. Clean", "what": "meters kept after cleaning",
         "count": int(cleaning_report["consumers_kept"])},
        {"step": "3. Describe", "what": "customers given a 24-hour fingerprint",
         "count": int(customer_count)},
        {"step": "4. Group", "what": "behaviour groups found", "count": int(group_count)},
        {"step": "5. Flag", "what": "accounts flagged for review", "count": int(flag_count)},
        {"step": "6. Advise", "what": summary_text, "count": int(advice_count)},
    ]
    return pd.DataFrame(rows, columns=["step", "what", "count"])


def describe_change_size(min_change_size):
    """Turns the log-scale "smallest change" setting into plain percentages.
    In: the setting, e.g. 0.30. Out: text such as "about 35% up or 26% down"."""
    smallest_rise = (math.exp(min_change_size) - 1) * 100
    smallest_fall = (1 - math.exp(-min_change_size)) * 100
    return f"about {smallest_rise:.0f}% up or {smallest_fall:.0f}% down"


def make_settings_table(settings, minutes_per_reading):
    """Lists the hand-picked rules that were used, with what each one means.
    In: the settings dictionary used for the run, and the minutes between readings.
    Out: a table with stage, setting, value (as text) and meaning."""
    gap_readings = settings["max_gap_minutes"] // minutes_per_reading
    evening_text = (f"{settings['evening_first_hour']}:00 to "
                    f"{settings['evening_last_hour'] + 1}:00")
    top_percent = 100 - settings["high_energy_percentile"]
    count_words = []
    for group_count in settings["group_counts_to_try"]:
        count_words.append(str(group_count))
    counts_text = ", ".join(count_words)
    rows = [
        ("Cleaning", "Longest gap to fill", f"{settings['max_gap_minutes']} minutes",
         f"Holes up to {gap_readings} readings are filled with a straight line; longer holes stay empty."),
        ("Cleaning", "Data needed to keep a meter", f"{settings['min_valid_share']:.0%}",
         "Meters with less valid data than this are left out."),
        ("Grouping", "Group counts tried", counts_text,
         "K-means is run with each count; the best silhouette score wins."),
        ("Grouping", "Flat group limit", f"{settings['flat_group_max_peak_share']:.1%}",
         "A group whose busiest hour holds less than this share of the day is called 'flat'."),
        ("Grouping", "Morning bump limit", f"{settings['morning_bump_min_share']:.1%}",
         "An evening group with a 6-9am hour above this share is called 'twin-peak'."),
        ("Finding problems", "Normal period", f"first {settings['normal_period_days']} days",
         "Each meter's 'before' level."),
        ("Finding problems", "Recent period", f"last {settings['recent_period_days']} days",
         "Each meter's 'now' level."),
        ("Finding problems", "Zero day", f"under {settings['zero_day_limit']:.0%} of a normal day",
         "A day this low counts as a zero day."),
        ("Finding problems", "Zero days in a row", f"{settings['zero_days_in_a_row']} days",
         "This many zero days up to the latest reading raise a zero-usage flag."),
        ("Finding problems", "Smallest change that counts", f"{settings['min_change_size']:.2f} (log scale)",
         f"A jump or drop must be {describe_change_size(settings['min_change_size'])}."),
        ("Finding problems", "Far outside similar customers", f"{settings['peer_z_limit']}",
         "The change must also be at least this many times the usual spread of changes in its group."),
        ("Ranking", "High-energy cut-off", f"top {top_percent}%",
         "Customers above this point of their peer group are called high-energy."),
        ("Advice", "Evening window", evening_text, "The hours used for evening-peak advice."),
        ("Advice", "Evening excess", f"{settings['evening_excess_ratio']:.2f} times",
         "Evening advice is written when a customer's evening share is this many times the peer average."),
    ]
    table = pd.DataFrame(rows, columns=["stage", "setting", "value", "meaning"])
    return table


def make_evaluation_tables(problem_rows, wrongly_flagged, clean_count, rand_score,
                           change_day_errors, high_energy_found):
    """Builds the two accuracy tables (only possible with a synthetic answer key).
    In: the outputs of the evaluate.check_... functions.
    Out: (evaluation_by_problem table, evaluation_summary table)."""
    by_problem = pd.DataFrame(problem_rows,
                              columns=["problem", "planted", "caught", "false_alarms",
                                       "recall", "precision"])
    median_error, worst_error, meters_checked = change_day_errors
    found, planted = high_energy_found
    summary_rows = [
        {"metric": "Group match score (adjusted Rand)", "value": round(rand_score, 3),
         "meaning": "1.0 = the groups match the planted customer types exactly; 0 = random."},
        {"metric": "Clean meters wrongly flagged", "value": float(wrongly_flagged),
         "meaning": f"Out of {clean_count} meters with nothing planted."},
        {"metric": "Change day, median error (days)", "value": median_error,
         "meaning": f"Over {meters_checked} caught jumps and drops."},
        {"metric": "Change day, worst error (days)", "value": worst_error,
         "meaning": f"Over {meters_checked} caught jumps and drops."},
        {"metric": "Planted big users found", "value": float(found),
         "meaning": f"Out of {planted} planted big households (high-energy ranking)."},
    ]
    summary = pd.DataFrame(summary_rows, columns=["metric", "value", "meaning"])
    return by_problem, summary
