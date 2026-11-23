"""High-energy consumers: ranked against similar customers, NOT by raw kWh.
(A factory is not 'high' next to other factories; a big house is high next to other houses.)

"Similar customers" = the peer group: the customer category (domestic, commercial ...) when a
consumers file is given, otherwise the behaviour group found by K-means.

Call graph:
    rank_high_energy(features, peer_groups, settings)
"""
import pandas as pd


def rank_high_energy(features, peer_groups, settings):
    """For each customer: what percent of customers in the same peer group use LESS than them?
    Anyone at or above the high-energy percentile is marked as high energy.
    In: the features table, each customer's peer group, and the settings.
    Out: a table with avg_daily_kwh, peer_group, percentile_in_peers and high_energy."""
    peer_group_of_each_customer = peer_groups.reindex(features.index)

    ranking = pd.DataFrame({
        "avg_daily_kwh": features["avg_daily_kwh"],
        "peer_group": peer_group_of_each_customer,
    })

    peer_groups_of_ranking = ranking.groupby("peer_group")
    daily_kwh_by_group = peer_groups_of_ranking["avg_daily_kwh"]
    rank_within_group = daily_kwh_by_group.rank(pct=True)
    ranking["percentile_in_peers"] = rank_within_group * 100
    ranking["high_energy"] = ranking["percentile_in_peers"] >= settings["high_energy_percentile"]

    ranking = ranking.sort_values("percentile_in_peers", ascending=False)
    return ranking
