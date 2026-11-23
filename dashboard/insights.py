"""Plain-language "Insight" notes for the dashboard.

Each insight answers three questions in short, everyday words:
    what   - what happened in the data,
    why    - why it matters,
    check  - what an analyst could look at next.
Every number is taken from the data for the area the user is looking at, so the
words change when the filter changes. Only the sentence patterns are typed by hand.
Wording stays cautious ("may", "possible"): a flag is a reason to check an account,
not proof of wrongdoing.

Call graph:
    format_hour(hour) / format_hour_range(hour) / format_change(percent)
    format_kwh(value) / format_signed_kwh(value) / format_date(timestamp) / count_words(...)
    format_ordinal(number) / sentence_case(text)
    describe_place(level, area)
    few_customers_note(customer_count)
    count_flags_by_type(flags_in_area)
    find_peak(fingerprint_row) / evening_share(fingerprint_row)
    find_evening_segments(segment_fingerprints)       -> find_peak(), evening_share()
    segment_insight(segment_table, place)              -> few_customers_note()
    pattern_insight(segment_fingerprints, customers_in_area, advice_in_area, summary)
                                                       -> find_evening_segments(), format_hour()
    area_insight(area_table, level, area)              -> format_change(), few_customers_note()
    accounts_insight(evidence, total_customers, place) -> count_flags_by_type(), format_kwh()
    account_summary(consumer_id, evidence_row, segment_label)
                                                       -> describe_times_normal(), format_date(),
                                                          data.get_peer_group_size()
    account_pattern_note(account_row, segment_row)     -> find_peak(), format_hour()
    evening_window_text()                              -> format_hour()
    underlying_demand_text(area_name, area_row)        (used by area_insight)
    flag_donut_insight(evidence)                       -> count_flags_by_type()
    group_mix_insight(segment_table)                   -> sentence_case()
    flow_insight(flow_table, cleaning_table)
    cleaning_insight(cleaning_table)                   -> cleaning_value()
    silhouette_insight(silhouette_table)
    settings_insight(settings_table)
    accuracy_insight(by_problem, summary)
"""
import data

# Names for the three flag types, in the order we always show them.
FLAG_NAMES = {
    "zero_consumption": "Zero usage",
    "sudden_decrease": "Sudden drop",
    "sudden_increase": "Sudden jump",
}

# Short words for counting each flag type: (one, many).
FLAG_COUNT_WORDS = {
    "zero_consumption": ("zero usage", "zero usage"),
    "sudden_decrease": ("drop", "drops"),
    "sudden_increase": ("jump", "jumps"),
}

# What each flag type may mean. Cautious words only.
FLAG_MEANINGS = {
    "zero_consumption": "May mean a vacant property, a faulty meter or a possible bypass.",
    "sudden_decrease": "May mean a vacancy, a meter fault or a possible bypass.",
    "sudden_increase": "May mean new heavy appliances, added load or a meter fault.",
}

# What a field team could check first for each flag type.
FLAG_CHECKS = {
    "zero_consumption": ("Check whether the property is empty or the meter is faulty; "
                         "a possible bypass should be confirmed on site."),
    "sudden_decrease": "Check for a vacancy, a meter fault or a possible bypass.",
    "sudden_increase": "Check for new heavy appliances, extra connected load or a meter fault.",
}

# Fewer customers than this in an area makes its percentages shaky.
FEW_CUSTOMERS_LIMIT = 10

# A segment needs at least this many customers before we call its flag rate "highest";
# with 1 or 2 customers a single flag would give a misleading 50% or 100%.
MIN_SEGMENT_SIZE_FOR_RATE = 5


# ---------------------------------------------------------------------------
# Formatting helpers (also used by charts.py and app.py)
# ---------------------------------------------------------------------------
def format_hour(hour):
    """Turns an hour number into clock words.
    In: a number from 0 to 23. Out: text such as "12am", "9am", "12pm" or "8pm"."""
    hour = int(hour)
    if hour == 0:
        return "12am"
    if hour < 12:
        return f"{hour}am"
    if hour == 12:
        return "12pm"
    return f"{hour - 12}pm"


def format_hour_range(hour):
    """Describes the hour that STARTS at the given hour.
    In: a number from 0 to 23. Out: text such as "8pm-9pm"."""
    next_hour = (int(hour) + 1) % 24
    return f"{format_hour(hour)}-{format_hour(next_hour)}"


def evening_window_text():
    """Names the evening window used by the advice rules.
    In: nothing (reads the run's settings). Out: text such as "6pm-10pm"."""
    first_hour = data.evening_first_hour()
    end_hour = (data.evening_last_hour() + 1) % 24
    return f"{format_hour(first_hour)}-{format_hour(end_hour)}"


def format_change(percent):
    """Turns a percentage change into text with a sign.
    In: a number such as 16.0 or -5.6. Out: text such as "+16.0%", "-5.6%" or "0.0%"."""
    # Rounding can leave "-0.0"; showing a minus sign for no change would confuse people.
    if abs(percent) < 0.05:
        return "0.0%"
    if percent > 0:
        return f"+{percent:.1f}%"
    return f"{percent:.1f}%"


def format_kwh(value):
    """Writes an amount of energy with a thousands separator.
    In: a number of kWh. Out: text such as "7,350.2" or "22.1"."""
    return f"{value:,.1f}"


def format_signed_kwh(value):
    """Writes a change in energy with its sign.
    In: a number of kWh. Out: text such as "+64.1" or "-432.4"."""
    if abs(value) < 0.05:
        return "0.0"
    if value > 0:
        return f"+{value:,.1f}"
    return f"{value:,.1f}"


def format_date(timestamp):
    """Turns a date into short words.
    In: a pandas Timestamp. Out: text such as "7 Jun 2026"."""
    return f"{timestamp.day} {timestamp:%b %Y}"


def count_words(count, singular, plural):
    """Writes a count with the right word form.
    In: a number and both word forms. Out: text such as "1 drop" or "14 drops"."""
    if count == 1:
        return f"{count} {singular}"
    return f"{count} {plural}"


def format_ordinal(number):
    """Writes a whole number as a position.
    In: a number such as 2 or 44. Out: text such as "2nd" or "44th"."""
    number = int(number)
    last_two_digits = number % 100
    last_digit = number % 10
    if 11 <= last_two_digits <= 13:
        return f"{number}th"
    if last_digit == 1:
        return f"{number}st"
    if last_digit == 2:
        return f"{number}nd"
    if last_digit == 3:
        return f"{number}rd"
    return f"{number}th"


def sentence_case(text):
    """Makes the first letter of a sentence a capital.
    In: text such as "twin-peak customers ...". Out: "Twin-peak customers ..."."""
    if text == "":
        return text
    first_letter = text[0]
    return first_letter.upper() + text[1:]


def describe_place(level, area):
    """Names the selected area in words.
    In: level and area. Out: text such as "all areas", "feeder F08" or "ward W12"."""
    if area == data.ALL_AREAS:
        return "all areas"
    if level == "Ward level":
        return f"ward {area}"
    return f"feeder {area}"


def few_customers_note(customer_count):
    """Gives a warning when an area has too few customers for steady percentages.
    In: a number of customers. Out: a short warning, or "" when there are enough."""
    if customer_count < FEW_CUSTOMERS_LIMIT:
        return (f"Only {count_words(customer_count, 'customer', 'customers')} here, so one "
                "account can move these percentages a lot.")
    return ""


def count_flags_by_type(flags_in_area):
    """Counts the flagged accounts of each type.
    In: a flags table. Out: a dictionary such as {"zero_consumption": 16, ...}
        that always has all three types, even when a count is 0."""
    counts = {}
    for flag_type in FLAG_NAMES:
        is_this_type = flags_in_area["flag"] == flag_type
        counts[flag_type] = int(is_this_type.sum())
    return counts


def find_peak(fingerprint_row):
    """Finds the busiest hour in one 24-hour fingerprint.
    In: one row with columns h00..h23 (shares of the day).
    Out: (hour number, share of the day at that hour, as a 0-1 number)."""
    hour_values = fingerprint_row[data.HOUR_COLUMNS]
    hour_values = hour_values.astype(float)
    busiest_column = hour_values.idxmax()
    peak_share = float(hour_values[busiest_column])
    peak_hour = int(busiest_column[1:])
    return peak_hour, peak_share


def evening_share(fingerprint_row):
    """Adds up the share of the day used between 6pm and 10pm.
    In: one fingerprint row. Out: a percentage (0-100)."""
    evening_values = fingerprint_row[data.evening_hour_columns()]
    return float(evening_values.sum()) * 100


def find_evening_segments(segment_fingerprints):
    """Finds the segments whose busiest hour falls between 6pm and 10pm.
    In: the segment fingerprints. Out: a list of (segment name, evening share %) pairs,
        highest evening share first. Decided from the data, not from the names."""
    evening_segments = []
    for segment_label in segment_fingerprints.index:
        segment_row = segment_fingerprints.loc[segment_label]
        peak_hour, peak_share = find_peak(segment_row)
        if data.evening_first_hour() <= peak_hour <= data.evening_last_hour():
            evening_segments.append((segment_label, evening_share(segment_row)))

    # Sort by evening share, largest first (a simple swap sort, easy to follow).
    for first in range(len(evening_segments)):
        for second in range(first + 1, len(evening_segments)):
            if evening_segments[second][1] > evening_segments[first][1]:
                swap = evening_segments[first]
                evening_segments[first] = evening_segments[second]
                evening_segments[second] = swap
    return evening_segments


# ---------------------------------------------------------------------------
# Insights under each chart and table (each returns {"what", "why", "check"})
# ---------------------------------------------------------------------------
def segment_insight(segment_table, place):
    """Explains the segment chart: which group carries the load, and which has most flags.
    In: the table from data.summarise_segments and the area name in words.
    Out: a dictionary with "what", "why" and "check" sentences."""
    total_customers = int(segment_table["customers"].sum())
    if total_customers == 0:
        return {"what": "There are no customers in this area.", "why": "", "check": ""}

    # The segment with the largest share of the energy.
    energy_order = segment_table.sort_values("energy_share", ascending=False)
    big_segment = energy_order.index[0]
    big_row = energy_order.iloc[0]
    what = (f"{sentence_case(big_segment)} customers are {big_row['customer_share']:.0f}% of customers "
            f"({int(big_row['customers'])} of {total_customers}) but use "
            f"{big_row['energy_share']:.0f}% of the electricity in {place}.")

    average_all = segment_table["energy_kwh_per_day"].sum() / total_customers
    average_big = big_row["energy_kwh_per_day"] / big_row["customers"]
    why = (f"Each uses about {format_kwh(average_big)} kWh a day, against "
           f"{format_kwh(average_all)} for an average customer here, so a change in this "
           "group moves the area's load the most.")

    total_flagged = int(segment_table["flagged"].sum())
    if total_flagged == 0:
        check = "No accounts in this area are flagged."
    else:
        large_enough = segment_table[segment_table["customers"] >= MIN_SEGMENT_SIZE_FOR_RATE]
        if len(large_enough) == 0:
            # With only 1-4 customers per group, one flag gives 25%-100%, which says
            # nothing about the group, so we do not compare rates here.
            check = (f"{count_words(total_flagged, 'account is', 'accounts are')} flagged here; "
                     "each group is too small to compare flag rates fairly.")
        else:
            flag_order = large_enough.sort_values("flagged_percent", ascending=False)
            flag_segment = flag_order.index[0]
            flag_row = flag_order.iloc[0]
            overall_rate = total_flagged / total_customers * 100
            check = (f"{sentence_case(flag_segment)} has the highest share of flagged accounts: "
                     f"{int(flag_row['flagged'])} of {int(flag_row['customers'])} "
                     f"({flag_row['flagged_percent']:.0f}%, against {overall_rate:.0f}% overall). "
                     "Compare its daily pattern in the next chart.")

    note = few_customers_note(total_customers)
    if note != "":
        check = check + " " + note
    return {"what": what, "why": why, "check": check}


def pattern_insight(segment_fingerprints, customers_in_area, advice_in_area, summary):
    """Explains the 24-hour pattern chart, focusing on the evening (6pm-10pm).
    In: the segment fingerprints, the customers and advice of the area, and the
        load summary (for the area's peak hour).
    Out: a dictionary with "what", "why" and "check" sentences."""
    if len(segment_fingerprints) == 0:
        return {"what": "There are no customers in this area.", "why": "", "check": ""}

    # If use were spread evenly, the 4 evening hours would hold 4/24 of the day.
    evening_hours = data.evening_last_hour() - data.evening_first_hour() + 1
    even_share = evening_hours / 24 * 100
    evening_segments = find_evening_segments(segment_fingerprints)

    if len(evening_segments) == 0:
        parts = []
        for segment_label in segment_fingerprints.index:
            peak_hour, peak_share = find_peak(segment_fingerprints.loc[segment_label])
            parts.append(f"{segment_label} at {format_hour(peak_hour)}")
        what = "No group here peaks in the evening. Busiest hours: " + "; ".join(parts) + "."
        why = "Evening demand in this area is not driven by one customer group."
        check = "Use the load-by-area chart to see whether this area's load is changing."
        return {"what": what, "why": why, "check": check}

    parts = []
    evening_names = []
    for segment_label, share in evening_segments:
        parts.append(f"{segment_label} {share:.0f}%")
        evening_names.append(segment_label)
    what = (f"Share of the day's electricity used in the evening ({evening_window_text()}): "
            + "; ".join(parts)
            + f". If use were spread evenly it would be {even_share:.0f}%.")

    peak_text = format_hour(summary["peak_hour"])
    if summary["peak_hour_is_estimate"]:
        peak_text = "about " + peak_text
    if data.evening_first_hour() <= summary["peak_hour"] <= data.evening_last_hour():
        why = (f"These customers add to the evening peak: total load here is highest at "
               f"{peak_text}.")
    else:
        why = (f"Total load here is highest at {peak_text}, outside the evening, so evening "
               "use matters less for this area's peak.")

    # How many customers in these groups already have an evening-use tip waiting?
    in_evening_groups = customers_in_area["segment_label"].isin(evening_names)
    evening_customer_ids = customers_in_area.index[in_evening_groups]
    is_evening_tip = advice_in_area["advice_type"] == "evening_peak"
    evening_tips = advice_in_area[is_evening_tip]
    has_tip = evening_tips["consumer_id"].isin(evening_customer_ids)
    tip_count = int(has_tip.sum())
    check = (f"{tip_count} of the {len(evening_customer_ids)} customers in these groups have an "
             "evening-use tip ready to send.")
    return {"what": what, "why": why, "check": check}


def underlying_demand_text(area_name, area_row):
    """Compares an area's load change with and without its flagged accounts.
    In: the area name and its row from the area table.
    Out: one sentence such as "Without its 5 flagged accounts, F08 changed by -2.5%,
         so the rise comes from those accounts."."""
    with_flags = float(area_row["load_change_percent"])
    without_flags = float(area_row["load_change_percent_excl_flagged"])
    flagged = int(area_row["flagged_accounts"])
    if flagged == 0:
        return "No account here is flagged, so this is the underlying demand."
    flagged_text = count_words(flagged, "flagged account", "flagged accounts")
    sentence = (f"Without its {flagged_text}, {area_name} changed by "
                f"{format_change(without_flags)}")
    # Say where the change comes from only when the two numbers clearly differ.
    if abs(with_flags - without_flags) >= 2:
        sentence = sentence + ", so much of the change comes from the flagged accounts."
    else:
        sentence = sentence + ", so the change is in ordinary demand too."
    return sentence


def area_insight(area_table, level, area):
    """Explains the load-by-area ranking.
    In: the table from data.get_area_table, the level and the selected area.
    Out: a dictionary with "what", "why" and "check" sentences."""
    area_word = "feeder"
    if level == "Ward level":
        area_word = "ward"
    why = ("A lasting rise can strain the network; a fall can come from vacancies, faults or "
           "meter problems. Neither direction is good or bad on its own.")

    if area == data.ALL_AREAS:
        top_name = area_table.index[0]
        top_row = area_table.iloc[0]
        bottom_name = area_table.index[-1]
        bottom_row = area_table.iloc[-1]
        what = (f"Biggest rise: {area_word} {top_name}, "
                f"{format_change(top_row['load_change_percent'])} "
                f"({format_kwh(top_row['normal_kwh_per_day'])} to "
                f"{format_kwh(top_row['recent_kwh_per_day'])} kWh a day). Biggest fall: "
                f"{bottom_name}, {format_change(bottom_row['load_change_percent'])}.")
        flagged_text = count_words(int(top_row["flagged_accounts"]), "flagged account",
                                   "flagged accounts")
        what = what + " " + underlying_demand_text(top_name, top_row)
        check = (f"Click {top_name} in the table to filter the whole page to it and see its "
                 f"{flagged_text}.")
        note = few_customers_note(int(top_row["customers"]))
        if note != "":
            check = check + f" {top_name}: " + note
        return {"what": what, "why": why, "check": check}

    area_list = list(area_table.index)
    rank = area_list.index(area) + 1
    area_row = area_table.loc[area]
    what = (f"{area_word.capitalize()} {area} ranks {rank} of {len(area_list)}: "
            f"{format_change(area_row['load_change_percent'])}, "
            f"{format_signed_kwh(area_row['change_kwh_per_day'])} kWh a day "
            f"({format_kwh(area_row['normal_kwh_per_day'])} to "
            f"{format_kwh(area_row['recent_kwh_per_day'])}). "
            + underlying_demand_text(area, area_row))
    flagged = int(area_row["flagged_accounts"])
    customers = int(area_row["customers"])
    if flagged == 0:
        check = "No account here is flagged, so the change is not tied to any single flagged account."
    else:
        check = (f"{flagged} of its {customers} customers are flagged; their evidence is in "
                 "Accounts to review below.")
    note = few_customers_note(customers)
    if note != "":
        check = check + " " + note
    return {"what": what, "why": why, "check": check}


def accounts_insight(evidence, total_customers, place):
    """Explains the accounts-to-review list.
    In: the evidence table of the accounts shown, the number of customers in the area,
        and the area name in words.
    Out: a dictionary with "what", "why" and "check" sentences."""
    shown = len(evidence)
    if shown == 0:
        return {"what": f"No flagged accounts match the current filters in {place}.",
                "why": "", "check": "Clear the type filter or search box to see all accounts."}

    share = shown / total_customers * 100
    is_jump = evidence["flag"] == "sudden_increase"
    jump_change = float(evidence.loc[is_jump, "change_kwh_per_day"].sum())
    is_not_jump = evidence["flag"] != "sudden_increase"
    loss_change = float(evidence.loc[is_not_jump, "change_kwh_per_day"].sum())

    what = (f"{count_words(shown, 'account', 'accounts')} shown ({share:.0f}% of the "
            f"{total_customers} customers in {place}).")
    if loss_change < 0:
        what = (what + " Together, zero-usage and drop accounts now record about "
                f"{-loss_change:,.0f} kWh a day less than their normal level")
        if jump_change > 0:
            what = what + f"; jump accounts about {jump_change:,.0f} kWh a day more."
        else:
            what = what + "."
    elif jump_change > 0:
        what = what + (f" Together, jump accounts now use about {jump_change:,.0f} kWh a day "
                       "more than their normal level.")

    why = ("Recorded energy that disappears may mean vacancies, faulty meters or possible "
           "bypasses; sudden extra load may mean new appliances or added connections.")

    top_id = evidence.index[0]
    top_row = evidence.iloc[0]
    top_type = FLAG_NAMES[top_row["flag"]].lower()
    check = (f"Start at the top: {top_id} ({top_type}, "
             f"{format_signed_kwh(top_row['change_kwh_per_day'])} kWh a day) has the largest "
             "change in this list.")
    return {"what": what, "why": why, "check": check}


def describe_times_normal(times_normal):
    """Describes a "times normal" ratio in plain words, without false precision.
    In: a ratio such as 0.33 or 2.44.
    Out: text such as "about 33% of its normal level" or "about 2.4 times its normal level"."""
    ratio = float(times_normal)
    if ratio < 1:
        return f"about {ratio * 100:.0f}% of its normal level"
    return f"about {ratio:.1f} times its normal level"


def account_summary(consumer_id, evidence_row, segment_label):
    """Explains why one account was flagged.
    In: the account id, its row from data.get_flag_evidence and its segment name.
    Out: a dictionary with "what", "why" and "check" sentences."""
    flag_type = evidence_row["flag"]
    normal_kwh = format_kwh(evidence_row["normal_kwh_per_day"])
    recent_kwh = format_kwh(evidence_row["recent_kwh_per_day"])
    change_date = evidence_row["change_date"]

    if flag_type == "zero_consumption":
        zero_days = int(evidence_row["strength"])
        what = (f"No usage for the last {zero_days} days (since {format_date(change_date)}). "
                f"Before that it normally used about {normal_kwh} kWh a day.")
        zero_share = data.zero_day_share() * 100
        why = (f"A day counts as zero when use is under {zero_share:.0f}% of its own normal day. "
               f"The flag starts at {data.zero_days_limit()} such days in a row; this account has "
               f"{zero_days}. Days with no reading are left out, not counted as zero.")
        return {"what": what, "why": why, "check": FLAG_CHECKS[flag_type]}

    what = (f"Its typical day is now {describe_times_normal(evidence_row['times_normal'])}: "
            f"{normal_kwh} kWh a day before, {recent_kwh} kWh a day now")
    if change_date is not None:
        what = what + f", since about {format_date(change_date)}"
    what = what + "."
    peer_count = data.get_peer_group_size(segment_label)
    # Plain words only; the score itself is in the tooltip of the "Vs similar
    # customers" box, for anyone who wants the number.
    why = (f"Similar customers did not change like this: its change is far outside what the "
           f"other customers in its group of {peer_count} ({segment_label}) did.")
    return {"what": what, "why": why, "check": FLAG_CHECKS[flag_type]}


def account_pattern_note(account_row, segment_row):
    """Compares an account's busiest hour with its group's busiest hour.
    In: the account's customers row and its segment's average fingerprint row.
    Out: one short sentence."""
    account_hour, account_share = find_peak(account_row)
    segment_hour, segment_share = find_peak(segment_row)
    sentence = (f"Busiest hour: {format_hour_range(account_hour)} ({account_share * 100:.1f}% of "
                f"its day); its group: {format_hour_range(segment_hour)} "
                f"({segment_share * 100:.1f}%).")
    if account_hour == segment_hour:
        return sentence + " Its daily rhythm matches its group."
    return sentence + " Its busiest hour differs from its group."


# ---------------------------------------------------------------------------
# Donut insights
# ---------------------------------------------------------------------------
def flag_donut_insight(evidence):
    """Explains the donut of flagged accounts by type.
    In: the evidence table for the area. Out: a dictionary with "what", "why", "check"."""
    total = len(evidence)
    if total == 0:
        return {"what": "No accounts are flagged in this area.", "why": "", "check": ""}

    counts = count_flags_by_type(evidence)
    largest_type = None
    largest_count = -1
    for flag_type in counts:
        if counts[flag_type] > largest_count:
            largest_type = flag_type
            largest_count = counts[flag_type]
    share = largest_count / total * 100
    falling = counts["zero_consumption"] + counts["sudden_decrease"]
    what = (f"The biggest slice is {FLAG_NAMES[largest_type].lower()}: {largest_count} of "
            f"{total} flagged accounts ({share:.0f}%). {falling} of the {total} use less than "
            f"before (zero usage or a drop); {counts['sudden_increase']} use more.")
    why = ("Less recorded use can mean lost revenue (a vacancy, a faulty meter or a possible "
           "bypass); more use can mean extra load on the network.")
    check = (f"Use the type filter in the table below to list the "
             f"{FLAG_NAMES[largest_type].lower()} accounts first.")
    return {"what": what, "why": why, "check": check}


def group_mix_insight(segment_table):
    """Explains the donut of customers by behaviour group.
    In: the table from data.summarise_segments. Out: "what", "why" and "check"."""
    total = int(segment_table["customers"].sum())
    if total == 0:
        return {"what": "There are no customers in this area.", "why": "", "check": ""}
    largest_name = segment_table.index[0]
    largest_count = int(segment_table.iloc[0]["customers"])
    smallest_name = segment_table.index[-1]
    smallest_count = int(segment_table.iloc[-1]["customers"])
    what = (f"{len(segment_table)} groups. Largest: {largest_name} with "
            f"{count_words(largest_count, 'customer', 'customers')} "
            f"({largest_count / total * 100:.0f}%); smallest: {smallest_name} with "
            f"{count_words(smallest_count, 'customer', 'customers')}.")
    why = ("Each account's jump or drop is judged against its own group, so a change that the "
           "whole group shares (such as the weather) is not flagged.")
    small_groups = []
    for segment_label in segment_table.index:
        if int(segment_table.loc[segment_label, "customers"]) < FEW_CUSTOMERS_LIMIT:
            small_groups.append(segment_label)
    if len(small_groups) == 0:
        check = (f"Every group has at least {FEW_CUSTOMERS_LIMIT} customers here, so comparisons "
                 "within a group rest on enough customers.")
    else:
        check = ("These groups have fewer than " + str(FEW_CUSTOMERS_LIMIT) + " customers here, so "
                 "treat comparisons inside them with care: " + "; ".join(small_groups) + ".")
    return {"what": sentence_case(what), "why": why, "check": check}


# ---------------------------------------------------------------------------
# "How it was built" insights
# ---------------------------------------------------------------------------
def flow_insight(flow_table, cleaning_table):
    """Explains the six-step flow strip.
    In: the pipeline_flow and pipeline_cleaning tables. Out: "what", "why", "check"."""
    counts = {}
    for row_number in range(len(flow_table)):
        row = flow_table.iloc[row_number]
        counts[row["step"]] = int(row["count"])
    rows_read = counts.get("1. Read", 0)
    meters = counts.get("2. Clean", 0)
    flagged = counts.get("5. Flag", 0)
    flagged_share = 0
    if meters > 0:
        flagged_share = flagged / meters * 100
    what = (f"{rows_read:,} readings became {meters} cleaned meters; {flagged} of them "
            f"({flagged_share:.0f}%) were flagged for review.")
    why = ("Every number on the dashboard comes from this one run, so each step can be traced "
           "back to the readings.")
    check = "If a count looks wrong, start with the cleaning numbers below."
    return {"what": what, "why": why, "check": check}


def cleaning_value(cleaning_table, metric_name):
    """Looks up one number in the cleaning table.
    In: the pipeline_cleaning table and a metric name. Out: the number, or 0 if absent."""
    is_metric = cleaning_table["metric"] == metric_name
    matching = cleaning_table[is_metric]
    if len(matching) == 0:
        return 0
    return int(matching.iloc[0]["value"])


def cleaning_insight(cleaning_table):
    """Explains the cleaning tiles and the before/after examples.
    In: the pipeline_cleaning table. Out: "what", "why" and "check"."""
    rows_read = cleaning_value(cleaning_table, "Rows read")
    filled = cleaning_value(cleaning_table, "Short gaps filled (readings)")
    left_empty = cleaning_value(cleaning_table, "Readings left empty (gap too long)")
    duplicates = cleaning_value(cleaning_table, "Duplicate rows merged")
    filled_share = 0
    if rows_read > 0:
        filled_share = filled / rows_read * 100
    what = (f"{duplicates:,} duplicate rows were merged, {filled:,} missing readings were filled "
            f"({filled_share:.2f}% of all rows) and {left_empty:,} were left empty.")
    why = ("Only short gaps are filled, with a straight line between the readings either side; "
           "long gaps are left empty so the analysis never invents usage, and an empty reading "
           "is never counted as zero.")
    check = ("Look at the examples: the filled points should sit on a smooth line, and the long "
             "gap should stay empty.")
    return {"what": what, "why": why, "check": check}


def silhouette_insight(silhouette_table):
    """Explains the silhouette chart.
    In: the pipeline_silhouette table. Out: "what", "why" and "check"."""
    is_chosen = silhouette_table["chosen"] == True  # noqa: E712 (a plain True/False column)
    chosen_rows = silhouette_table[is_chosen]
    chosen_row = chosen_rows.iloc[0]
    chosen_groups = int(chosen_row["groups"])
    chosen_score = float(chosen_row["silhouette"])
    others = silhouette_table[~is_chosen]
    runner_up_score = float(others["silhouette"].max())
    what = (f"{chosen_groups} groups gave the best silhouette score, {chosen_score:.3f} "
            f"(next best {runner_up_score:.3f}).")
    why = ("The silhouette score says how clearly customers fall into separate groups: near 1 "
           "means tight, well-separated groups. The group names are then given by simple rules.")
    if chosen_score - runner_up_score < 0.02:
        check = ("The top scores are close, so a slightly different number of groups would be "
                 "almost as good; check that the group names still make sense.")
    else:
        check = "The chosen number is clearly best here; check that the group names make sense."
    return {"what": what, "why": why, "check": check}


def accuracy_insight(by_problem, summary):
    """Explains the accuracy check (synthetic data only).
    In: the evaluation_by_problem and evaluation_summary tables. Out: "what", "why", "check"."""
    planted = int(by_problem["planted"].sum())
    caught = int(by_problem["caught"].sum())
    false_alarms = int(by_problem["false_alarms"].sum())
    what = (f"{caught} of {planted} planted problems were caught, with {false_alarms} false "
            "alarms.")
    why = ("The planted problems were large (for example usage cut to about a third), so they "
           "are easy to find. Real problems are often smaller and messier.")
    check = ("Treat these numbers as a check that the code works, not as the accuracy to "
             "expect on real meters.")
    return {"what": what, "why": why, "check": check}


def settings_insight(settings_table):
    """Explains the table of hand-picked rules.
    In: the pipeline_settings table. Out: "what", "why" and "check"."""
    rule_count = len(settings_table)
    stage_count = settings_table["stage"].nunique()
    what = f"{rule_count} hand-picked rules across {stage_count} stages shaped these results."
    why = ("They were chosen by looking at the synthetic data, not learned from real meters, so "
           "they are reasonable starting points rather than proven values.")
    check = ("Before relying on real data, re-check the detection rules (zero days, smallest "
             "change, far outside similar customers) against cases a field team has confirmed.")
    return {"what": what, "why": why, "check": check}
