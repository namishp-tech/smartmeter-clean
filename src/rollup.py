"""Area view: summarises customers by feeder (or ward) so planners can see where load is growing.

For each area: how many customers, how much load changed (recent vs normal), at what hour the
load peaks, how many flagged accounts there are, and how much load changed when the flagged
accounts are left out (the "underlying demand").

Call graph:
    make_area_rollup(table, daily_table, flags, consumers, area_column, settings)
      '- compare_periods(daily_totals, settings)
"""
import pandas as pd


def compare_periods(daily_totals, settings):
    """Compares the normal period with the recent period for one set of daily totals.
    In: one value per day (an area's total load) and the settings.
    Out: (normal average, recent average, change in percent; empty if normal is 0)."""
    normal_days = daily_totals.iloc[:settings["normal_period_days"]]
    recent_days = daily_totals.iloc[-settings["recent_period_days"]:]
    normal_load = normal_days.mean()
    recent_load = recent_days.mean()
    if normal_load > 0:
        change_percent = (recent_load / normal_load - 1) * 100
    else:
        change_percent = float("nan")
    return normal_load, recent_load, change_percent


def make_area_rollup(table, daily_table, flags, consumers, area_column, settings):
    """Summarises one kind of area.
    In: the clean table, the daily table, the flags, the consumers table, the area column
        ('feeder' or 'ward') and the settings.
    Out: one row per area, largest rise in load first."""
    daily_filled = daily_table.interpolate(limit_direction="both")     # fill empty days so totals are fair
    hourly_groups = table.resample("1h")
    hourly_table = hourly_groups.sum(min_count=1)
    hour_of_day = hourly_table.index.hour

    area_names = consumers[area_column].unique()
    rows = []
    for area_name in sorted(area_names):
        in_this_area = consumers[area_column] == area_name
        area_members = consumers.index[in_this_area]
        members = area_members.intersection(table.columns)

        # Total load of the whole area, per day
        area_daily = daily_filled[members].sum(axis=1)
        normal_load, recent_load, change_percent = compare_periods(area_daily, settings)

        # Hour of the day when the area's load is highest
        area_hourly = hourly_table[members].sum(axis=1)
        hours_of_area = area_hourly.groupby(hour_of_day)
        average_by_hour = hours_of_area.mean()
        peak_hour = int(average_by_hour.idxmax())

        flagged_here = flags.index.intersection(members)

        # The same comparison WITHOUT the flagged accounts: what the ordinary customers
        # are doing. A planner can then tell "real demand growth" apart from a few
        # unusual meters (a vacancy, a new heavy load, a fault).
        not_flagged = members.difference(flags.index)
        unflagged_daily = daily_filled[not_flagged].sum(axis=1)
        normal_unflagged, recent_unflagged, change_unflagged = compare_periods(unflagged_daily,
                                                                                settings)

        rows.append({
            area_column: area_name,
            "customers": len(members),
            "normal_kwh_per_day": round(normal_load, 1),
            "recent_kwh_per_day": round(recent_load, 1),
            "load_change_percent": round(change_percent, 1),
            "peak_hour": peak_hour,
            "flagged_accounts": len(flagged_here),
            "normal_kwh_per_day_excl_flagged": round(float(normal_unflagged), 1),
            "recent_kwh_per_day_excl_flagged": round(float(recent_unflagged), 1),
            "load_change_percent_excl_flagged": round(float(change_unflagged), 1),
        })

    rollup = pd.DataFrame(rows)
    rollup = rollup.set_index(area_column)
    rollup = rollup.sort_values("load_change_percent", ascending=False)
    return rollup
