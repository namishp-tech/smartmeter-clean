"""Groups customers with similar daily habits (K-means), then gives each group a plain name.

K-means NEVER sees names like "evening" or "flat". It only sees the 24-number fingerprints and
puts similar ones together, calling the groups 0, 1, 2 ... Names are added afterwards by
label_clusters(), using simple rules.

Call graph:
    make_segments(features, settings)
      |- choose_number_of_groups(X, settings)   try each group count, keep the best (silhouette)
      |- KMeans(...).fit(X)                     FIT: K-means learns the groups
      '- label_clusters(centres, settings)      give each group a name
            '- name_one_group(centre, settings)
"""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from .features import FINGERPRINT_COLUMNS


def choose_number_of_groups(X, settings):
    """Tries each group count and scores it. A higher silhouette score (max 1) means the
    groups are tighter and better separated.
    In: the fingerprints (one row per customer) and the settings.
    Out: (best count, all scores as {count: score})."""
    scores = {}
    for group_count in settings["group_counts_to_try"]:
        # K-means needs more customers than groups; skip counts that are too large.
        if group_count >= len(X):
            continue
        kmeans = KMeans(n_clusters=group_count, n_init=10, random_state=settings["random_seed"])
        kmeans.fit(X)
        scores[group_count] = silhouette_score(X, kmeans.labels_)

    best_count = None
    best_score = None
    for group_count in scores:
        if best_score is None or scores[group_count] > best_score:
            best_count = group_count
            best_score = scores[group_count]
    return best_count, scores


def name_one_group(centre, settings):
    """Looks at ONE group's average fingerprint (24 numbers) and picks a name.
    The first rule that matches wins, so the order matters.
    In: the 24 numbers and the settings. Out: a name."""
    peak_hour = int(np.argmax(centre))      # WHEN is usage highest?
    peak_share = centre.max()               # HOW BIG is that busiest hour? (e.g. 0.14 = 14% of the day)
    morning_hours = centre[6:9]
    morning_level = morning_hours.max()     # biggest share between 6am and 9am

    if peak_share < settings["flat_group_max_peak_share"]:
        return "flat round-the-clock load"

    peak_is_in_evening = 17 <= peak_hour <= 23
    if peak_is_in_evening and morning_level > settings["morning_bump_min_share"]:
        return "twin-peak (morning + evening)"
    if peak_is_in_evening:
        return "evening-peak (6-11pm)"

    if peak_hour <= 5:
        return "night-peak (pumping/off-peak)"
    if 10 <= peak_hour <= 16:
        return "daytime-peak (business hours)"
    return "morning-peak"


def label_clusters(centres, settings):
    """Names every group.
    In: one row of 24 numbers per group, and the settings. Out: {group number: name}."""
    names = {}
    for group_number in range(len(centres)):
        names[group_number] = name_one_group(centres[group_number], settings)

    # If two groups got the same name, add the peak hour so they can be told apart.
    original_names = list(names.values())
    for group_number in names:
        same_name_count = original_names.count(names[group_number])
        if same_name_count > 1:
            peak_hour = int(np.argmax(centres[group_number]))
            names[group_number] = f"{names[group_number]} [peak {peak_hour:02d}:00, cluster {group_number}]"
    return names


def make_segments(features, settings):
    """Groups the customers.
    In: the features table and the settings.
    Out: (table with a group number + name per customer, info about how it was chosen)."""
    X = features[FINGERPRINT_COLUMNS].values

    # --- choose how many groups ---
    best_count, scores = choose_number_of_groups(X, settings)

    # --- FIT: K-means learns the final groups ---
    kmeans = KMeans(n_clusters=best_count, n_init=10, random_state=settings["random_seed"])
    kmeans.fit(X)

    # --- name the groups ---
    names = label_clusters(kmeans.cluster_centers_, settings)

    segments = pd.DataFrame({"segment_id": kmeans.labels_}, index=features.index)
    segments["segment_label"] = segments["segment_id"].map(names)

    rounded_scores = {}
    for group_count, score in scores.items():
        rounded_scores[int(group_count)] = round(float(score), 3)
    info = {
        "k": best_count,
        "silhouette_by_k": rounded_scores,
        "centroids": pd.DataFrame(kmeans.cluster_centers_, columns=FINGERPRINT_COLUMNS),
    }
    return segments, info
