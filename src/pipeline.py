"""The whole analysis as ONE reusable function: run_all().

run_pipeline.py calls it on the demo data; the dashboard's upload page calls it on a user's
file. Every result is saved in the output folder that is passed in, so an upload never
overwrites the demo results.

    STEP 1  Clean the data (the reading interval is worked out from the data)
    STEP 2  Describe each customer's habits (24-number fingerprint)
    STEP 3  FIT:  K-means learns the customer groups
    STEP 4  Find problem meters (zero usage, sudden jumps and drops)
    STEP 5  Rank high-energy customers
    STEP 6  Write advice messages
    STEP 7  Summarise by feeder and by ward (only if a consumers file says where meters are)
    STEP 8  Save all results
    STEP 9  TEST: check against the answer key (only if one is given, i.e. synthetic data)

Note: there is no train/test split here, because nothing is predicted from labelled examples.
K-means (step 3) learns groups from the data by itself, and steps 4-7 are rules and statistics.

Call graph:
    run_all(readings_path, consumers_path, output_folder, settings, answer_key_path,
            csv_folder, progress)
      |- make_settings(overrides)                      defaults + any changes
      |- ingest.clean_pipeline(...)                    STEP 1
      |- load_consumers(consumers_path, meter_ids)     who each meter is (or "unknown")
      |- features.build_features(...)                  STEP 2
      |- segment.make_segments(...)                    STEP 3
      |- anomaly.find_problems(...)                    STEP 4
      |- choose_peer_groups(consumers, segments)       category, or behaviour group
      |- ranking.rank_high_energy(...)                 STEP 5
      |- advisory.make_all_advice(...)                 STEP 6
      |- area_is_known(consumers, column)              STEP 7 (per feeder / ward)
      |     '- rollup.make_area_rollup(...)
      |- save_results(...)                             STEP 8 -> storage, reporting
      |     '- save_csv_copies(...)
      '- run_evaluation(...)                           STEP 9 -> evaluate, reporting
"""
import json

import pandas as pd

from . import config, ingest, features, segment, anomaly, ranking, advisory, rollup
from . import storage, evaluate, reporting

UNKNOWN = "unknown"
# Text columns every consumers table should have; missing ones become "unknown".
CONSUMER_COLUMNS = ["category", "tariff_slab", "discom", "feeder", "ward"]
AREA_COLUMNS = ["feeder", "ward"]
# Tables only some runs have; old copies are removed so a re-run never shows stale ones.
OPTIONAL_TABLES = ["rollup_feeder", "rollup_ward", "evaluation_by_problem", "evaluation_summary"]


def make_settings(overrides):
    """Builds the settings for one run.
    In: a dictionary of settings to change (or None).
    Out: the default settings with those changes applied."""
    settings = config.default_settings()
    if overrides is None:
        return settings
    for setting_name in overrides:
        if setting_name not in settings:
            raise ValueError(f"Unknown setting: {setting_name}")
        settings[setting_name] = overrides[setting_name]
    return settings


def load_consumers(consumers_path, meter_ids):
    """Reads who each meter is (category, feeder, ward ...), or makes an "unknown" table.
    In: the consumers CSV path (or None) and the meter ids that survived cleaning.
    Out: a table with one row per meter and the columns category, tariff_slab, discom,
         feeder and ward. Anything missing is "unknown"."""
    if consumers_path is None:
        consumers = pd.DataFrame(index=pd.Index(meter_ids, name="consumer_id"))
    else:
        file_table = pd.read_csv(consumers_path, dtype=str)
        file_table = file_table.drop_duplicates("consumer_id")
        file_table = file_table.set_index("consumer_id")
        consumers = file_table.reindex(meter_ids)
        consumers.index.name = "consumer_id"

    for column in CONSUMER_COLUMNS:
        if column not in consumers.columns:
            consumers[column] = UNKNOWN
        consumers[column] = consumers[column].fillna(UNKNOWN)
    return consumers


def area_is_known(consumers, area_column):
    """Says whether a feeder (or ward) summary can be made.
    In: the consumers table and "feeder" or "ward".
    Out: True if at least one meter has a real (not "unknown") value."""
    is_known = consumers[area_column] != UNKNOWN
    return bool(is_known.any())


def choose_peer_groups(consumers, segments):
    """Picks who each customer is compared with for high-energy ranking and evening advice.
    In: the consumers table and the behaviour groups.
    Out: (one peer group per customer, a short description of what was used).
    With real categories the category is used; without them, the behaviour group."""
    is_known = consumers["category"] != UNKNOWN
    if bool(is_known.all()):
        return consumers["category"], "customer category"
    return segments["segment_label"], "behaviour group (no categories were given)"


def save_csv_copies(csv_folder, results):
    """Writes plain CSV copies that are easy to open in Excel.
    In: the folder and the dictionary of result tables. Out: nothing."""
    csv_folder.mkdir(parents=True, exist_ok=True)
    results["flags"].to_csv(csv_folder / "accounts_to_review.csv")
    results["advice"].to_csv(csv_folder / "advice_messages.csv", index=False)
    if "rollup_feeder" in results:
        results["rollup_feeder"].to_csv(csv_folder / "rollup_by_feeder.csv")
    if "rollup_ward" in results:
        results["rollup_ward"].to_csv(csv_folder / "rollup_by_ward.csv")
    high_energy_ranking = results["high_energy_ranking"]
    is_high = high_energy_ranking["high_energy"]
    high_energy_only = high_energy_ranking[is_high]
    consumers = results["consumers"]
    high_energy_with_place = high_energy_only.join(consumers[["feeder", "ward"]])
    high_energy_with_place.to_csv(csv_folder / "high_energy_consumers.csv")
    results["customers"].to_csv(csv_folder / "consumer_features_segments.csv")


def save_results(output_folder, results, run_info, csv_folder):
    """Saves every result table, plus a small JSON file describing the run.
    In: the output folder, the dictionary of result tables, the run description and an
        optional folder for CSV copies (None = no copies). Out: nothing."""
    for table_name in OPTIONAL_TABLES:
        storage.delete_table(table_name, output_folder)

    table_names = ["customers", "flags", "advice", "daily_kwh", "group_fingerprints",
                   "pipeline_cleaning", "pipeline_cleaning_example", "pipeline_silhouette",
                   "pipeline_flow", "pipeline_settings", "rollup_feeder", "rollup_ward"]
    for table_name in table_names:
        if table_name in results:
            storage.save_table(results[table_name], table_name, output_folder)

    info_path = output_folder / "run_info.json"
    with open(info_path, "w", encoding="utf-8") as info_file:
        json.dump(run_info, info_file, indent=2)

    if csv_folder is not None:
        save_csv_copies(csv_folder, results)


def run_evaluation(answer_key_path, results, settings, output_folder, progress):
    """Checks the results against the answer key and saves the accuracy tables.
    In: the answer key path, the result tables, the settings, the output folder and the
        progress function. Out: nothing (prints and saves)."""
    answer_key = pd.read_csv(answer_key_path)
    answer_key = answer_key.set_index("consumer_id")
    rand_score = evaluate.check_segments(results["segments"], answer_key, results["consumers"])
    progress("")
    problem_rows, wrongly_flagged, clean_count = evaluate.check_problems(results["raw_flags"],
                                                                         answer_key)
    change_day_errors = evaluate.check_change_days(results["raw_flags"], answer_key)
    top_percent = 100 - settings["high_energy_percentile"]
    high_energy_found = evaluate.check_high_energy(results["high_energy_ranking"], answer_key,
                                                   top_percent)
    by_problem, summary = reporting.make_evaluation_tables(
        problem_rows, wrongly_flagged, clean_count, rand_score, change_day_errors,
        high_energy_found)
    storage.save_table(by_problem, "evaluation_by_problem", output_folder)
    storage.save_table(summary, "evaluation_summary", output_folder)


def run_all(readings_path, consumers_path=None, output_folder=None, settings=None,
            answer_key_path=None, csv_folder=None, progress=print):
    """Runs the whole analysis on one readings file and saves the results.
    In:
        readings_path    CSV with consumer_id, timestamp, kwh (one row per customer per time)
        consumers_path   optional CSV with consumer_id and category, feeder, ward ...
        output_folder    where to save the result tables (None = the demo results folder)
        settings         optional dictionary of thresholds to change (None = defaults)
        answer_key_path  optional answer key (synthetic data only) -> accuracy check
        csv_folder       optional folder for Excel-friendly CSV copies
        progress         a function that receives one message per step (default: print)
    Out: a small summary dictionary with the headline numbers of the run."""
    if output_folder is None:
        output_folder = config.RESULTS_FOLDER
    settings = make_settings(settings)

    progress("STEP 1: Clean the data")
    clean_table, cleaning_report, cleaning_examples = ingest.clean_pipeline(readings_path, settings)
    minutes_per_reading = cleaning_report["minutes_per_reading"]
    readings_per_day = 24 * 60 // minutes_per_reading
    progress(f"  {cleaning_report['rows_in']:,} rows read, readings every {minutes_per_reading} "
             f"minutes; {cleaning_report['consumers_kept']} meters kept")

    consumers = load_consumers(consumers_path, list(clean_table.columns))

    progress("STEP 2: Describe each customer's habits")
    customer_features = features.build_features(clean_table)
    progress(f"  {customer_features.shape[0]} customers x {customer_features.shape[1]} numbers each")

    progress("STEP 3: FIT - K-means learns the customer groups")
    segments, segment_info = segment.make_segments(customer_features, settings)
    progress(f"  Silhouette by number of groups: {segment_info['silhouette_by_k']} -> "
             f"chose {segment_info['k']}")

    progress("STEP 4: Find problem meters")
    flags, daily_table = anomaly.find_problems(clean_table, segments, settings, readings_per_day)
    flag_counts = flags["flag"].value_counts()
    progress(f"  {len(flags)} accounts flagged: {flag_counts.to_dict()}")

    progress("STEP 5: Rank high-energy customers")
    peer_groups, peer_description = choose_peer_groups(consumers, segments)
    high_energy_ranking = ranking.rank_high_energy(customer_features, peer_groups, settings)
    high_energy_count = int(high_energy_ranking["high_energy"].sum())
    progress(f"  {high_energy_count} high-energy customers (compared within {peer_description})")

    progress("STEP 6: Write advice messages")
    first_date = clean_table.index[0]
    advice = advisory.make_all_advice(customer_features, peer_groups, high_energy_ranking, flags,
                                      first_date, settings)
    advice_counts = advice["advice_type"].value_counts()
    progress(f"  {len(advice)} advice messages: {advice_counts.to_dict()}")

    progress("STEP 7: Summarise by feeder and by ward")
    results = {}
    area_count = 0
    for area_column in AREA_COLUMNS:
        if not area_is_known(consumers, area_column):
            progress(f"  No {area_column} information was given, so the {area_column} summary "
                     "is skipped (area views will be unavailable).")
            continue
        area_rollup = rollup.make_area_rollup(clean_table, daily_table, flags, consumers,
                                              area_column, settings)
        results["rollup_" + area_column] = area_rollup
        area_count = area_count + len(area_rollup)
        top_area = area_rollup.index[0]
        top_change = float(area_rollup.iloc[0]["load_change_percent"])
        progress(f"  {len(area_rollup)} {area_column}s; biggest rise: {top_area} {top_change:+.1f}%")

    progress("STEP 8: Save all results")
    # One wide table with everything known about each customer (the dashboard's main table)
    customers_table = consumers.join(segments)
    customers_table = customers_table.join(customer_features)
    customers_table = customers_table.join(
        high_energy_ranking[["peer_group", "percentile_in_peers", "high_energy"]])

    # The "accounts to review" list: flags plus where each account is
    accounts_to_review = flags.join(consumers[["category", "feeder", "ward"]])
    accounts_to_review = accounts_to_review.sort_values("strength", ascending=False)

    # Average fingerprint of each group (used for the group chart)
    segment_groups = customers_table.groupby("segment_label")
    group_fingerprints = segment_groups[features.FINGERPRINT_COLUMNS].mean()
    group_fingerprints["customers"] = customers_table["segment_label"].value_counts()

    results["customers"] = customers_table
    results["consumers"] = consumers
    results["segments"] = segments
    results["raw_flags"] = flags
    results["flags"] = accounts_to_review
    results["advice"] = advice
    results["daily_kwh"] = daily_table
    results["group_fingerprints"] = group_fingerprints
    results["high_energy_ranking"] = high_energy_ranking
    results["pipeline_cleaning"] = reporting.make_cleaning_table(cleaning_report)
    results["pipeline_cleaning_example"] = cleaning_examples
    results["pipeline_silhouette"] = reporting.make_silhouette_table(segment_info["silhouette_by_k"],
                                                                     segment_info["k"])
    results["pipeline_flow"] = reporting.make_flow_table(cleaning_report, len(customer_features),
                                                         segment_info["k"], len(flags),
                                                         len(advice), area_count)
    results["pipeline_settings"] = reporting.make_settings_table(settings, minutes_per_reading)

    run_info = {
        "settings": settings,
        "minutes_per_reading": minutes_per_reading,
        "has_feeder": "rollup_feeder" in results,
        "has_ward": "rollup_ward" in results,
        "has_answer_key": answer_key_path is not None,
        "peer_group_description": peer_description,
    }
    save_results(output_folder, results, run_info, csv_folder)
    progress(f"  Saved result tables in {output_folder}")

    if answer_key_path is not None:
        progress("STEP 9: TEST - check results against the answer key")
        run_evaluation(answer_key_path, results, settings, output_folder, progress)
    else:
        progress("STEP 9: skipped - there is no answer key (only synthetic data has one)")

    summary = {
        "rows_in": cleaning_report["rows_in"],
        "duplicates_merged": cleaning_report["duplicates_merged"],
        "gaps_filled": cleaning_report["cells_imputed"],
        "left_empty": cleaning_report["cells_still_missing"],
        "negative_values_removed": cleaning_report["negative_values_removed"],
        "minutes_per_reading": minutes_per_reading,
        "customers": len(customer_features),
        "groups": segment_info["k"],
        "silhouette": segment_info["silhouette_by_k"][segment_info["k"]],
        "flagged": len(flags),
        "flag_counts": flag_counts.to_dict(),
        "advice": len(advice),
        "has_feeder": run_info["has_feeder"],
        "has_ward": run_info["has_ward"],
        "output_folder": str(output_folder),
    }
    if "rollup_feeder" in results:
        feeder_rollup = results["rollup_feeder"]
        summary["top_feeder"] = feeder_rollup.index[0]
        summary["top_feeder_change"] = float(feeder_rollup.iloc[0]["load_change_percent"])
    return summary
