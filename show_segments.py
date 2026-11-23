"""python show_segments.py   (run run_pipeline.py first)

Prints how each customer group looks and saves a chart: outputs/segment_shapes.png
Each line on the chart is one group's average 24-hour fingerprint.
"""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")          # draw to a file instead of opening a window
import matplotlib.pyplot as plt

from src import config
from src.features import FINGERPRINT_COLUMNS

customers = pd.read_csv(config.OUTPUT_FOLDER / "consumer_features_segments.csv", index_col=0)
group_fingerprints = customers.groupby("segment_label")[FINGERPRINT_COLUMNS].mean()
group_sizes = customers["segment_label"].value_counts()

# ---- Print one line per group ----
print(f"{'group':34s}{'customers':>10s}{'peak hour':>11s}{'peak share':>12s}{'6-8am max':>11s}")
for group_name, fingerprint in group_fingerprints.iterrows():
    numbers = fingerprint.values
    peak_hour = int(np.argmax(numbers))
    peak_share = numbers.max()
    morning_level = numbers[6:9].max()
    print(f"{group_name:34s}{group_sizes[group_name]:>10d}{peak_hour:>8d}:00{peak_share:>12.3f}{morning_level:>11.3f}")

# ---- Draw the chart ----
figure, axes = plt.subplots(figsize=(10, 5))
for group_name, fingerprint in group_fingerprints.iterrows():
    percent_of_day = fingerprint.values * 100
    axes.plot(range(24), percent_of_day, marker="o", label=f"{group_name} ({group_sizes[group_name]})")

axes.set_xlabel("hour of day")
axes.set_ylabel("% of daily energy used in that hour")
axes.set_xticks(range(0, 24, 2))
axes.set_title("Average daily fingerprint of each group")
axes.legend(fontsize=8)
axes.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(config.OUTPUT_FOLDER / "segment_shapes.png", dpi=120)
print("\nSaved outputs/segment_shapes.png")
