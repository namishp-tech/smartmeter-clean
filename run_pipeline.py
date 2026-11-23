"""THE WHOLE PROJECT IN ONE COMMAND:   python run_pipeline.py

Runs the analysis on the DEMO (synthetic) data and saves the results for the dashboard.
All the steps live in src/pipeline.py (run_all), so the dashboard's upload page can run
exactly the same analysis on a user's own file.

At the end it prints the regression numbers: the headline results for the demo data. They
must stay the same after any change to the code; if one moves, something changed the
analysis.

Call graph:
    main()
      |- synth.write_files()          make the fake data (only if it does not exist yet)
      |- pipeline.run_all(...)        every analysis step, saved to outputs/results/
      '- print_regression_numbers(summary)
"""
from src import config, synth, pipeline


def print_regression_numbers(summary):
    """Prints the headline numbers of the demo run in one fixed format.
    In: the summary dictionary returned by pipeline.run_all. Out: nothing."""
    flag_counts = summary["flag_counts"]
    zero_count = flag_counts.get("zero_consumption", 0)
    drop_count = flag_counts.get("sudden_decrease", 0)
    jump_count = flag_counts.get("sudden_increase", 0)
    print("\nREGRESSION NUMBERS (demo data; these must not change)")
    print(f"  {summary['rows_in']:,} rows in; {summary['duplicates_merged']:,} duplicates merged; "
          f"{summary['gaps_filled']:,} gaps filled; {summary['left_empty']:,} left empty")
    print(f"  k={summary['groups']} chosen (silhouette {summary['silhouette']:.3f})")
    print(f"  {summary['flagged']} flagged accounts ({zero_count} zero usage, {drop_count} drops, "
          f"{jump_count} jumps)")
    print(f"  {summary['advice']} advice messages")
    if "top_feeder" in summary:
        print(f"  feeder {summary['top_feeder']} {summary['top_feeder_change']:+.1f}%")


def main():
    """Makes the demo data if needed, runs the pipeline on it and prints the regression
    numbers. In: nothing. Out: nothing."""
    print("STEP 0: Make fake data if it does not exist yet")
    readings_path = config.RAW_DATA_FOLDER / "readings.csv"
    if not readings_path.exists():
        print("  Generating synthetic data...")
        synth.write_files()
    else:
        print("  Data already exists, reusing it.")

    summary = pipeline.run_all(
        readings_path=readings_path,
        consumers_path=config.RAW_DATA_FOLDER / "consumers.csv",
        output_folder=config.RESULTS_FOLDER,
        settings=None,
        answer_key_path=config.RAW_DATA_FOLDER / "ground_truth.csv",
        csv_folder=config.OUTPUT_FOLDER,
    )
    print_regression_numbers(summary)


if __name__ == "__main__":
    main()
