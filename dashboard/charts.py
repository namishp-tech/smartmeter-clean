"""Plotly charts for the dashboard: one function per chart, plus the HTML pieces that
go with them (legends and the flag-type cards).

Every function takes tables that data.py has already loaded and filtered, and gives
back a finished Plotly figure (or HTML text). Nothing here reads files or changes
the numbers.

Colour rules (so the charts are readable for everyone):
  - Each segment keeps the same colour in every chart (see make_segment_colours).
    The colour orders were checked with a colour-blindness simulator.
  - Colour is never the only clue: bars carry text labels, the two bar kinds differ
    by fill pattern, lines differ by marker shape, and flag types have their own
    symbols (○ zero usage, ▼ drop, ▲ jump).
  - All text is dark grey on white (contrast far above 4.5:1), never coloured.
  - A rise in load is not coloured "bad" and a fall is not coloured "good": both
    use the same neutral slate colour.

Call graph:
    style_figure(figure, height)
    add_hour_axis(figure, show_titles)
    make_segment_colours(segment_labels)
    wrap_label(text)
    build_legend_html(entries)
    make_segment_bars(segment_table, segment_colours)        -> wrap_label(), style_figure()
    segment_bars_legend_html()                               -> build_legend_html()
    make_flag_cards_html(evidence)                           -> flag_total_text(), flag_rule_html()
                                                                (-> describe_range(), tooltip_html()),
                                                                insights.count_words()
    make_fingerprint_lines(segment_fingerprints, segment_colours, highlighted)
                                                             -> add_hour_axis(), style_figure()
    fingerprint_legend_html(segment_fingerprints, segment_colours, highlighted)
                                                             -> build_legend_html()
    make_area_ranking(area_table, selected_area)             -> style_figure()
    make_account_daily_chart(daily_values, normal_level, recent_level, change_date,
                             flag_type, period_dates)        -> add_period_band(), style_figure()
    add_period_band(figure, start, end, label)
    make_account_fingerprint_chart(consumer_id, account_row, segment_row, colour)
                                                             -> add_hour_axis(), style_figure()
    account_fingerprint_legend_html(consumer_id, segment_label, colour)
                                                             -> build_legend_html()
    make_flag_donut(evidence) / make_group_donut(segment_table, segment_colours)
                                                             -> make_donut() -> pick_text_colour()
                                                                -> contrast_ratio() -> relative_brightness()
    flag_donut_legend_html(evidence) / group_donut_legend_html(...)  -> build_legend_html()
    make_flow_strip_html(flow_table)
    make_cleaning_example_chart(example_rows)                -> style_figure()
    cleaning_legend_html(has_filled_points)                  -> build_legend_html()
    make_silhouette_chart(silhouette_table)                  -> style_figure()
    make_accuracy_chart(by_problem)                          -> style_figure()
    accuracy_legend_html()                                   -> build_legend_html()
"""
import html

import pandas as pd
import plotly.graph_objects as go

import data
import insights

# Dark text colour: about 16:1 contrast on white, far above the 4.5:1 minimum.
TEXT_COLOUR = "#1f2328"
# Lighter text for axis labels and notes: about 7.9:1 contrast on white.
MUTED_TEXT_COLOUR = "#52514e"
WHITE = "#ffffff"
GRID_COLOUR = "#e6e7ea"
# Fonts that are already installed on the computer. Plotly measures label widths
# before web fonts finish loading, so a web font can make labels get cut off.
FONT_FAMILY = "Segoe UI, Roboto, Helvetica Neue, Arial, sans-serif"

# Fixed order of segment colours: blue, orange, green, vermillion, wine. These are
# from the Okabe-Ito colour-blind-safe set (plus wine), five clearly different hues.
# Checked with a colour-blindness simulator: every pair stays distinguishable, not
# only neighbours, because in a donut or line chart any two groups can sit together.
SEGMENT_PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#882255"]
# Extra colour if a sixth segment ever appears.
SPARE_COLOUR = "#6b7280"
# Colour for lines that are not highlighted.
FADED_LINE_COLOUR = "#cfd4dc"

# One colour and one symbol per flag type. The colours differ from the segment
# colours and were checked for colour blindness; the symbols work without colour.
FLAG_COLOURS = {
    "zero_consumption": "#6250d6",
    "sudden_decrease": "#c8383a",
    "sudden_increase": "#00799a",
}
FLAG_SYMBOLS = {
    "zero_consumption": "○",
    "sudden_decrease": "▼",
    "sudden_increase": "▲",
}

# Marker shapes give each segment line a second clue besides colour. The second
# list holds the same shapes as text symbols, for the HTML legend.
MARKER_SHAPES = ["circle", "square", "diamond", "triangle-up", "x", "star"]
MARKER_SYMBOLS = ["●", "■", "◆", "▲", "✕", "★"]

# Slate, so the area bars do not look like one of the segments, and so a rise and
# a fall look equally neutral.
BAR_COLOUR = "#3d5a80"
FADED_BAR_COLOUR = "#c3cad5"
DAILY_LINE_COLOUR = "#0072B2"
EVENING_BAND_COLOUR = "rgba(237, 161, 0, 0.10)"
PERIOD_BAND_COLOUR = "rgba(61, 90, 128, 0.07)"

# Standard chart height, so cards in the same row line up.
CHART_HEIGHT = 330


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def style_figure(figure, height):
    """Applies the shared look (white card, dark text, small margins) to a figure.
    In: a Plotly figure and the height in pixels. Out: the same figure, styled."""
    figure.update_layout(
        height=height,
        paper_bgcolor=WHITE,
        plot_bgcolor=WHITE,
        font={"family": FONT_FAMILY, "size": 14, "color": TEXT_COLOUR},
        margin={"l": 8, "r": 12, "t": 8, "b": 8},
        hoverlabel={"bgcolor": WHITE, "font": {"color": TEXT_COLOUR, "family": FONT_FAMILY}},
        showlegend=False,
    )
    return figure


def add_hour_axis(figure, show_titles):
    """Labels the x axis with clock hours and the y axis with percentages.
    In: a figure whose x values are hour numbers 0-23, and True to add axis titles.
    Out: the same figure."""
    tick_positions = []
    tick_words = []
    for hour in range(0, 24, 3):
        tick_positions.append(hour)
        tick_words.append(insights.format_hour(hour))
    x_title = ""
    y_title = ""
    if show_titles:
        x_title = "Hour of the day"
        y_title = "Share of the day's electricity"
    figure.update_xaxes(
        tickvals=tick_positions,
        ticktext=tick_words,
        tickangle=0,
        range=[-0.5, 23.5],
        showgrid=False,
        automargin=True,
        tickfont={"color": MUTED_TEXT_COLOUR},
        title={"text": x_title, "font": {"color": MUTED_TEXT_COLOUR, "size": 13}},
    )
    figure.update_yaxes(
        gridcolor=GRID_COLOUR,
        automargin=True,
        zeroline=False,
        ticksuffix="%",
        rangemode="tozero",
        tickfont={"color": MUTED_TEXT_COLOUR},
        title={"text": y_title, "font": {"color": MUTED_TEXT_COLOUR, "size": 13}},
    )
    return figure


def make_segment_colours(segment_labels):
    """Gives every segment its own fixed colour.
    In: a list of all segment names. Out: a dictionary {segment name: colour}.
    The names are sorted first, so a segment keeps its colour even when a filter
    hides some of the other segments."""
    sorted_labels = sorted(segment_labels)
    segment_colours = {}
    for position, label in enumerate(sorted_labels):
        if position < len(SEGMENT_PALETTE):
            segment_colours[label] = SEGMENT_PALETTE[position]
        else:
            segment_colours[label] = SPARE_COLOUR
    return segment_colours


def wrap_label(text):
    """Breaks a long segment name before its bracket, so it fits on two short lines.
    In: text such as "daytime-peak (business hours)".
    Out: text such as "daytime-peak<br>(business hours)" (Plotly's line break)."""
    bracket_position = text.find(" (")
    if bracket_position == -1:
        return text
    first_line = text[:bracket_position]
    second_line = text[bracket_position + 1:]
    return first_line + "<br>" + second_line


def build_legend_html(entries):
    """Builds an HTML legend that wraps onto new lines on narrow screens.
    In: a list of entries; each is a dictionary with "colour", "symbol", "text" and
        optionally "faded" (True draws the entry in grey).
    Out: HTML text to place under a chart."""
    parts = ['<div class="chart-legend">']
    for entry in entries:
        safe_text = html.escape(entry["text"])
        item_class = "legend-item"
        if entry.get("faded", False):
            item_class = "legend-item legend-faded"
        parts.append(
            f'<span class="{item_class}">'
            f'<span class="legend-mark" style="color:{entry["colour"]}">{entry["symbol"]}</span>'
            f"{safe_text}</span>"
        )
    parts.append("</div>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Customer segments
# ---------------------------------------------------------------------------
def make_segment_bars(segment_table, segment_colours):
    """Horizontal bars: each segment's share of customers next to its share of electricity.
    In: the table from data.summarise_segments and the segment colours.
    Out: a Plotly figure. Solid bar = share of customers, striped bar = share of
         electricity, so a group that uses far more (or less) than its size stands out."""
    names = []
    customer_shares = []
    energy_shares = []
    customer_texts = []
    energy_texts = []
    colours = []
    hover_details = []
    for segment_label in segment_table.index:
        row = segment_table.loc[segment_label]
        names.append(wrap_label(segment_label))
        customer_shares.append(float(row["customer_share"]))
        energy_shares.append(float(row["energy_share"]))
        customer_texts.append(f"{row['customer_share']:.0f}% ({int(row['customers'])})")
        energy_texts.append(f"{row['energy_share']:.0f}%")
        colours.append(segment_colours.get(segment_label, SPARE_COLOUR))
        average_kwh = row["energy_kwh_per_day"] / row["customers"]
        hover_details.append(
            f"<b>{segment_label}</b><br>"
            f"{int(row['customers'])} customers ({row['customer_share']:.1f}%)<br>"
            f"{insights.format_kwh(row['energy_kwh_per_day'])} kWh a day "
            f"({row['energy_share']:.1f}% of electricity)<br>"
            f"{insights.format_kwh(average_kwh)} kWh a day per customer<br>"
            f"{int(row['flagged'])} flagged ({row['flagged_percent']:.0f}%)"
        )

    customer_bars = go.Bar(
        name="Share of customers",
        x=customer_shares,
        y=names,
        orientation="h",
        marker={"color": colours, "line": {"color": colours, "width": 1}},
        text=customer_texts,
        textposition="outside",
        textfont={"color": TEXT_COLOUR, "size": 13},
        cliponaxis=False,
        customdata=hover_details,
        hovertemplate="%{customdata}<extra></extra>",
    )
    energy_bars = go.Bar(
        name="Share of electricity",
        x=energy_shares,
        y=names,
        orientation="h",
        # Same colour as the segment, but striped on white, so it reads as "the same
        # group, a different measure" without relying on a second colour.
        marker={
            "color": WHITE,
            "line": {"color": colours, "width": 1.5},
            "pattern": {"shape": "/", "fgcolor": colours, "size": 6, "solidity": 0.5},
        },
        text=energy_texts,
        textposition="outside",
        textfont={"color": TEXT_COLOUR, "size": 13},
        cliponaxis=False,
        customdata=hover_details,
        hovertemplate="%{customdata}<extra></extra>",
    )
    figure = go.Figure([customer_bars, energy_bars])

    largest = max(max(customer_shares), max(energy_shares))
    figure.update_xaxes(
        range=[0, largest * 1.35 + 2],
        ticksuffix="%",
        gridcolor=GRID_COLOUR,
        automargin=True,
        tickfont={"color": MUTED_TEXT_COLOUR},
    )
    # Plotly under-measures two-line labels, so we reserve the left margin ourselves:
    # about 7.6 pixels per letter of 13-pixel text of the longest line.
    longest_line = 0
    for name in names:
        for line in name.split("<br>"):
            if len(line) > longest_line:
                longest_line = len(line)
    figure.update_yaxes(
        autorange="reversed",
        automargin=False,
        tickfont={"size": 13, "family": FONT_FAMILY, "color": TEXT_COLOUR},
        # Invisible tick marks push the labels a few pixels away from the bars.
        ticks="outside",
        ticklen=8,
        tickcolor=WHITE,
    )
    styled = style_figure(figure, CHART_HEIGHT)
    styled.update_layout(
        barmode="group",
        bargap=0.28,
        bargroupgap=0.08,
        margin={"l": round(longest_line * 7.6) + 16},
    )
    return styled


def segment_bars_legend_html():
    """Legend for the segment bars: what the solid and striped bars mean.
    In: nothing. Out: HTML text."""
    entries = [
        {"colour": MUTED_TEXT_COLOUR, "symbol": "■", "text": "Share of customers (count)"},
        {"colour": MUTED_TEXT_COLOUR, "symbol": "▨", "text": "Share of electricity used"},
    ]
    return build_legend_html(entries)


# ---------------------------------------------------------------------------
# Flag types (cards, not a chart: three numbers read better as text)
# ---------------------------------------------------------------------------
# What each flag type means, in one plain sentence.
FLAG_DEFINITIONS = {
    "zero_consumption": "The meter recorded almost no use, day after day, up to the latest reading.",
    "sudden_decrease": "Use fell to a lasting lower level, while similar customers did not.",
    "sudden_increase": "Use rose to a lasting higher level, while similar customers did not.",
}


def describe_range(smallest, largest, unit):
    """Describes where the flagged accounts sit, as one value or a range.
    In: the smallest and largest whole numbers and their unit (e.g. "days").
    Out: text such as "These have 18 to 47 days." or "This is 34 times."."""
    if smallest == largest:
        return f"Here: {smallest} {unit}."
    return f"Here: {smallest} to {largest} {unit}."


def tooltip_html(visible_text, tooltip_text):
    """Wraps text so that hovering over it shows extra detail.
    In: the text to show and the detail to show on hover. Out: HTML text."""
    return (f'<span class="has-tip" title="{html.escape(tooltip_text)}">'
            f"{html.escape(visible_text)} &#9432;</span>")


def flag_rule_html(flag_type, type_rows):
    """Explains the detection rule for one flag type in plain words, and where the
    flagged accounts sit against it. The technical score appears only in a tooltip.
    In: the flag type and the evidence rows of that type (at least one row).
    Out: HTML text. Ranges are whole numbers, because one decimal place would suggest
         more precision than these scores have."""
    smallest = float(type_rows["strength"].min())
    largest = float(type_rows["strength"].max())
    if flag_type == "zero_consumption":
        zero_share = data.zero_day_share() * 100
        return html.escape(f"Flagged from {data.zero_days_limit()} zero days in a row (a zero day = "
                           f"under {zero_share:.0f}% of its normal day). "
                           + describe_range(int(smallest), int(largest), "days"))
    if flag_type == "sudden_decrease":
        size_text = f"fell by at least {data.smallest_fall_percent():.0f}%"
    else:
        size_text = f"rose by at least {data.smallest_rise_percent():.0f}%"
    if round(smallest) == round(largest):
        score_words = f"{round(smallest)}"
    else:
        score_words = f"{round(smallest)} to {round(largest)}"
    tip = (f"Score here: {score_words} (flagged from "
           f"{data.peer_deviation_limit()}). The score says how many times bigger the change is "
           "than the usual spread of changes among customers in the same group.")
    return (html.escape(f"Flagged when use {size_text} and the change is ")
            + tooltip_html("far outside what similar customers did", tip) + ".")


def flag_total_text(flag_type, type_rows):
    """Describes the combined change in daily use of one flag type.
    In: the flag type and its evidence rows. Out: one short sentence."""
    total_change = float(type_rows["change_kwh_per_day"].sum())
    if total_change < 0:
        direction = "less"
    else:
        direction = "more"
    return (f"Together: about {abs(total_change):,.0f} kWh a day {direction} than their "
            "normal level.")


def make_flag_cards_html(evidence):
    """Builds three small cards, one per flag type, with what each type means.
    In: the evidence table (data.get_flag_evidence) for the area.
    Out: HTML text. Each card shows the count and its share of flagged accounts, what
         the flag means, its rule (with units), the combined change in kWh a day,
         and what it may mean."""
    total_flags = len(evidence)
    parts = ['<div class="flag-cards">']
    for flag_type in insights.FLAG_NAMES:
        is_this_type = evidence["flag"] == flag_type
        type_rows = evidence[is_this_type]
        count = len(type_rows)
        share = 0
        if total_flags > 0:
            share = count / total_flags * 100
        colour = FLAG_COLOURS[flag_type]
        symbol = FLAG_SYMBOLS[flag_type]
        name = insights.FLAG_NAMES[flag_type]
        count_text = insights.count_words(count, "account", "accounts")

        lines = [f'<div class="flag-card-definition">{html.escape(FLAG_DEFINITIONS[flag_type])}</div>']
        if count > 0:
            lines.append(f'<div class="flag-card-total">'
                         f'{html.escape(flag_total_text(flag_type, type_rows))}</div>')
            lines.append(f'<div class="flag-card-rule">{flag_rule_html(flag_type, type_rows)}</div>')
        lines.append(f'<div class="flag-card-meaning">'
                     f'{html.escape(insights.FLAG_MEANINGS[flag_type])}</div>')

        parts.append(
            f'<div class="flag-card" style="border-top-color:{colour}">'
            f'<div class="flag-card-name"><span style="color:{colour}">{symbol}</span> {name}</div>'
            f'<div class="flag-card-count">{count_text}<span class="flag-card-share">'
            f" · {share:.0f}% of flagged</span></div>"
            + "".join(lines)
            + "</div>"
        )
    parts.append("</div>")
    # One shared footnote explains how the kWh totals are built.
    parts.append(
        '<p class="flag-footnote">How the totals are built: for each account, its typical '
        "(median) day in the recent period minus its typical day in the normal period, "
        "added up over the accounts. Only recorded readings are used; days without a "
        "reading are left out, not counted as zero.</p>"
    )
    return "".join(parts)


# ---------------------------------------------------------------------------
# 24-hour fingerprint lines
# ---------------------------------------------------------------------------
def make_fingerprint_lines(segment_fingerprints, segment_colours, highlighted):
    """Line chart of the average 24-hour fingerprint of each segment.
    In: one row per segment (columns h00..h23), the segment colours, and the list of
        segment names to highlight (the others are drawn thin and grey).
    Out: a Plotly figure with hour on the x axis and % of the day on the y axis.
    The evening window (6pm-10pm) used by the advice messages is shaded."""
    figure = go.Figure()
    hours = list(range(24))
    hour_words = []
    for hour in hours:
        hour_words.append(insights.format_hour_range(hour))

    # Shade the evening window first so it sits behind the lines.
    figure.add_vrect(
        x0=data.evening_first_hour() - 0.5,
        x1=data.evening_last_hour() + 0.5,
        fillcolor=EVENING_BAND_COLOUR,
        line_width=0,
        layer="below",
        annotation_text=insights.evening_window_text(),
        annotation_position="top left",
        annotation_font={"color": MUTED_TEXT_COLOUR, "size": 12},
    )

    sorted_labels = sorted(segment_fingerprints.index)
    # Draw faded lines first, so highlighted lines are always on top.
    drawing_order = []
    for segment_label in sorted_labels:
        if segment_label not in highlighted:
            drawing_order.append(segment_label)
    for segment_label in sorted_labels:
        if segment_label in highlighted:
            drawing_order.append(segment_label)

    for segment_label in drawing_order:
        position = sorted_labels.index(segment_label)
        segment_row = segment_fingerprints.loc[segment_label]
        percent_values = []
        for column in data.HOUR_COLUMNS:
            percent_values.append(float(segment_row[column]) * 100)
        marker_shape = MARKER_SHAPES[position % len(MARKER_SHAPES)]

        if segment_label in highlighted:
            line_style = {"color": segment_colours[segment_label], "width": 3}
            marker_style = {"symbol": marker_shape, "size": 7}
            line_mode = "lines+markers"
        else:
            line_style = {"color": FADED_LINE_COLOUR, "width": 1.5}
            marker_style = {"size": 4}
            line_mode = "lines"

        line = go.Scatter(
            x=hours,
            y=percent_values,
            mode=line_mode,
            name=segment_label,
            line=line_style,
            marker=marker_style,
            customdata=hour_words,
            hovertemplate=("<b>" + segment_label + "</b><br>%{customdata}: "
                           "%{y:.1f}% of the day's electricity<extra></extra>"),
        )
        figure.add_trace(line)

    add_hour_axis(figure, True)
    return style_figure(figure, CHART_HEIGHT)


def fingerprint_legend_html(segment_fingerprints, segment_colours, highlighted):
    """Legend for the fingerprint lines: marker shape, segment name and customer count.
    In: the segment fingerprints, the segment colours and the highlighted names.
    Out: HTML text (segments that are not highlighted are shown in grey)."""
    sorted_labels = sorted(segment_fingerprints.index)
    entries = []
    for position, segment_label in enumerate(sorted_labels):
        customer_count = int(segment_fingerprints.loc[segment_label, "customers"])
        symbol = MARKER_SYMBOLS[position % len(MARKER_SYMBOLS)]
        is_faded = segment_label not in highlighted
        entries.append({
            "colour": segment_colours[segment_label],
            "symbol": symbol,
            "text": f"{segment_label} ({customer_count})",
            "faded": is_faded,
        })
    return build_legend_html(entries)


# ---------------------------------------------------------------------------
# Load by feeder / ward
# ---------------------------------------------------------------------------
def make_area_ranking(area_table, selected_area):
    """Horizontal bars ranking feeders (or wards) by load change.
    In: the table from data.get_area_table and the selected area ("All" or one name).
    Out: a Plotly figure, largest rise at the top. Hovering a bar shows the normal
         and recent load, the change in kWh a day, customers and flagged accounts.
         The selected area stays dark while the others are faded."""
    bar_labels = []
    bar_values = []
    bar_texts = []
    bar_colours = []
    hover_details = []
    for area_name in area_table.index:
        area_row = area_table.loc[area_name]
        customers = int(area_row["customers"])
        flagged = int(area_row["flagged_accounts"])
        change = float(area_row["load_change_percent"])
        # Two short lines instead of one long one, so the label fits a narrow card.
        bar_labels.append(f"{area_name} · {customers} cust<br>{flagged} flagged")
        bar_values.append(change)
        bar_texts.append(insights.format_change(change))
        if selected_area == data.ALL_AREAS or selected_area == area_name:
            bar_colours.append(BAR_COLOUR)
        else:
            bar_colours.append(FADED_BAR_COLOUR)
        hover_details.append(
            f"<b>{area_name}</b><br>"
            f"Normal: {insights.format_kwh(area_row['normal_kwh_per_day'])} kWh a day<br>"
            f"Recent: {insights.format_kwh(area_row['recent_kwh_per_day'])} kWh a day<br>"
            f"Change: {insights.format_signed_kwh(area_row['change_kwh_per_day'])} kWh a day "
            f"({insights.format_change(change)})<br>"
            f"Without flagged accounts: "
            f"{insights.format_change(float(area_row['load_change_percent_excl_flagged']))}<br>"
            f"{customers} customers, {flagged} flagged<br>"
            f"Peak hour: {insights.format_hour(area_row['peak_hour'])}"
        )

    bars = go.Bar(
        x=bar_values,
        y=bar_labels,
        orientation="h",
        marker={"color": bar_colours},
        text=bar_texts,
        textposition="outside",
        textfont={"color": TEXT_COLOUR, "size": 13},
        cliponaxis=False,
        customdata=hover_details,
        hovertemplate="%{customdata}<extra></extra>",
    )
    figure = go.Figure(bars)

    # Leave room on both sides so the "+16.0%" labels are not cut off.
    smallest = min(bar_values)
    largest = max(bar_values)
    padding = (largest - smallest) * 0.4 + 4
    figure.update_xaxes(
        range=[min(smallest, 0) - padding, max(largest, 0) + padding],
        ticksuffix="%",
        gridcolor=GRID_COLOUR,
        zeroline=True,
        zerolinecolor=MUTED_TEXT_COLOUR,
        automargin=True,
        tickfont={"color": MUTED_TEXT_COLOUR},
        title={"text": "Change in average daily load, recent vs normal",
               "font": {"color": MUTED_TEXT_COLOUR, "size": 13}},
    )
    # "reversed" puts the first row (largest rise) at the top instead of the bottom.
    # Plotly under-measures two-line labels, so we reserve the left margin ourselves.
    longest_line = 0
    for label in bar_labels:
        for line in label.split("<br>"):
            if len(line) > longest_line:
                longest_line = len(line)
    figure.update_yaxes(
        autorange="reversed",
        automargin=False,
        tickfont={"size": 13, "family": FONT_FAMILY, "color": TEXT_COLOUR},
        # Invisible tick marks push the labels a few pixels away from the bars.
        ticks="outside",
        ticklen=8,
        tickcolor=WHITE,
    )

    # 30 pixels per bar: 12 feeders give 440 pixels, the same height as the table beside it.
    height = 30 * len(bar_labels) + 80
    if height < CHART_HEIGHT:
        height = CHART_HEIGHT
    styled = style_figure(figure, height)
    styled.update_layout(bargap=0.3, margin={"l": round(longest_line * 7.6) + 16})
    return styled


# ---------------------------------------------------------------------------
# One account (evidence panel)
# ---------------------------------------------------------------------------
def add_period_band(figure, start, end, label):
    """Shades one comparison period on a date chart and names it.
    In: the figure, the first and last date of the period, and its name.
    Out: nothing (the figure is changed in place)."""
    # Half a day either side, so the band covers the whole first and last day.
    band_start = start - pd.Timedelta(hours=12)
    band_end = end + pd.Timedelta(hours=12)
    figure.add_shape(
        type="rect",
        x0=band_start,
        x1=band_end,
        y0=0,
        y1=1,
        xref="x",
        yref="paper",
        fillcolor=PERIOD_BAND_COLOUR,
        line={"width": 0},
        layer="below",
    )
    figure.add_annotation(
        x=band_start,
        y=0,
        xref="x",
        yref="paper",
        text=label,
        showarrow=False,
        xanchor="left",
        yanchor="bottom",
        font={"color": MUTED_TEXT_COLOUR, "size": 12},
    )


def make_account_daily_chart(daily_values, normal_level, recent_level, change_date,
                             flag_type, period_dates):
    """Daily kWh of one account, with its normal and recent levels.
    In: the account's daily kWh series, its normal and recent levels, the date the
        change (or zero usage) began, its flag type, and the comparison period dates.
    Out: a Plotly figure. The two comparison periods are shaded, a dashed line shows
         each level, and a dotted line marks when the change began. Missing days are
         left as gaps, never drawn as zero."""
    figure = go.Figure()
    add_period_band(figure, period_dates["normal_start"], period_dates["normal_end"],
                    "Normal period")
    add_period_band(figure, period_dates["recent_start"], period_dates["recent_end"],
                    "Recent")

    daily_line = go.Scatter(
        x=daily_values.index,
        y=daily_values.values,
        mode="lines+markers",
        name="Daily kWh",
        line={"color": DAILY_LINE_COLOUR, "width": 2},
        marker={"size": 4},
        # Leave gaps where data is missing instead of drawing a line across them.
        connectgaps=False,
        hovertemplate="%{x|%a %d %b %Y}: %{y:.1f} kWh<extra></extra>",
    )
    figure.add_trace(daily_line)

    figure.add_hline(
        y=normal_level,
        line={"color": MUTED_TEXT_COLOUR, "dash": "dash", "width": 2},
        annotation_text=f"Normal {normal_level:.1f} kWh",
        annotation_position="top left",
        annotation_font={"color": TEXT_COLOUR, "size": 13},
        annotation_bgcolor="rgba(255,255,255,0.85)",
    )
    figure.add_hline(
        y=recent_level,
        line={"color": FLAG_COLOURS[flag_type], "dash": "dash", "width": 2},
        annotation_text=f"Recent {recent_level:.1f} kWh",
        annotation_position="top right",
        annotation_font={"color": TEXT_COLOUR, "size": 13},
        annotation_bgcolor="rgba(255,255,255,0.85)",
    )

    if change_date is not None:
        # A shape plus a separate note is used instead of add_vline, because add_vline
        # with a note can fail on date axes in some Plotly versions.
        figure.add_shape(
            type="line",
            x0=change_date,
            x1=change_date,
            y0=0,
            y1=1,
            xref="x",
            yref="paper",
            line={"color": TEXT_COLOUR, "dash": "dot", "width": 2},
        )
        # Put the note on the side of the line that has more room.
        middle_date = daily_values.index[len(daily_values) // 2]
        if change_date > middle_date:
            note_side = "right"
        else:
            note_side = "left"
        if flag_type == "zero_consumption":
            note_text = f"Zero usage from {insights.format_date(change_date)}"
        else:
            note_text = f"Change began ~{insights.format_date(change_date)}"
        figure.add_annotation(
            x=change_date,
            y=1,
            xref="x",
            yref="paper",
            text=note_text,
            showarrow=False,
            xanchor=note_side,
            yanchor="bottom",
            font={"color": TEXT_COLOUR, "size": 13},
        )

    figure.update_xaxes(
        showgrid=False,
        automargin=True,
        tickformat="%d %b",
        tickfont={"color": MUTED_TEXT_COLOUR},
    )
    figure.update_yaxes(
        gridcolor=GRID_COLOUR,
        rangemode="tozero",
        automargin=True,
        ticksuffix=" kWh",
        tickfont={"color": MUTED_TEXT_COLOUR},
    )
    styled = style_figure(figure, 300)
    # Extra room on top for the change-date note, and on the left for "250 kWh".
    styled.update_layout(margin={"t": 28, "l": 16})
    return styled


def make_account_fingerprint_chart(consumer_id, account_row, segment_row, colour):
    """One account's 24-hour fingerprint against its segment's average.
    In: the account id, its customers row, its segment's average row, and the
        segment colour.
    Out: a Plotly figure: a solid line for the account, a dashed grey line for the segment."""
    hours = list(range(24))
    hour_words = []
    account_values = []
    segment_values = []
    for hour in hours:
        hour_words.append(insights.format_hour_range(hour))
    for column in data.HOUR_COLUMNS:
        account_values.append(float(account_row[column]) * 100)
        segment_values.append(float(segment_row[column]) * 100)

    figure = go.Figure()
    account_line = go.Scatter(
        x=hours,
        y=account_values,
        mode="lines+markers",
        name=consumer_id,
        line={"color": colour, "width": 3},
        marker={"size": 6},
        customdata=hour_words,
        hovertemplate=consumer_id + " %{customdata}: %{y:.1f}%<extra></extra>",
    )
    segment_line = go.Scatter(
        x=hours,
        y=segment_values,
        mode="lines",
        name="Segment average",
        line={"color": MUTED_TEXT_COLOUR, "width": 2, "dash": "dash"},
        customdata=hour_words,
        hovertemplate="Group average %{customdata}: %{y:.1f}%<extra></extra>",
    )
    figure.add_trace(account_line)
    figure.add_trace(segment_line)
    add_hour_axis(figure, False)
    return style_figure(figure, 300)


def account_fingerprint_legend_html(consumer_id, segment_label, colour):
    """Legend for the account's 24-hour chart.
    In: the account id, its segment name and the segment colour. Out: HTML text."""
    entries = [
        {"colour": colour, "symbol": "●", "text": f"{consumer_id} (solid line)"},
        {"colour": MUTED_TEXT_COLOUR, "symbol": "┄",
         "text": f"{segment_label} average (dashed line)"},
    ]
    return build_legend_html(entries)


# ---------------------------------------------------------------------------
# Donuts (flagged accounts by type, customers by group)
# ---------------------------------------------------------------------------
def relative_brightness(hex_colour):
    """Measures how bright a colour looks, using the formula from the WCAG guidelines.
    In: a colour such as "#0072B2". Out: a number from 0 (black) to 1 (white)."""
    channel_values = []
    for start in (1, 3, 5):
        channel_text = hex_colour[start:start + 2]
        channel = int(channel_text, 16) / 255
        # Screens do not show brightness in a straight line; this undoes that curve.
        if channel <= 0.03928:
            channel = channel / 12.92
        else:
            channel = ((channel + 0.055) / 1.055) ** 2.4
        channel_values.append(channel)
    red, green, blue = channel_values
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first_colour, second_colour):
    """Measures the contrast between two colours (1 = none, 21 = black on white).
    In: two colours. Out: the contrast ratio. 4.5 or more is easy to read."""
    first_brightness = relative_brightness(first_colour)
    second_brightness = relative_brightness(second_colour)
    lighter = max(first_brightness, second_brightness)
    darker = min(first_brightness, second_brightness)
    return (lighter + 0.05) / (darker + 0.05)


def pick_text_colour(background_colour):
    """Chooses white or dark text for a coloured slice.
    In: the slice colour. Out: (text colour, its contrast ratio)."""
    white_contrast = contrast_ratio(WHITE, background_colour)
    dark_contrast = contrast_ratio(TEXT_COLOUR, background_colour)
    if white_contrast >= dark_contrast:
        return WHITE, white_contrast
    return TEXT_COLOUR, dark_contrast


def make_donut(names, counts, colours, centre_number, centre_word):
    """Draws a donut with the total in the middle (shared by both donut charts).
    In: lists of slice names, counts and colours, the number for the centre and the
        word under it. Out: a Plotly figure.
    Each slice shows its count inside when the text can be read there (contrast of at
    least 4.5:1); otherwise the count is left to the legend under the chart."""
    slice_texts = []
    text_colours = []
    for position, colour in enumerate(colours):
        text_colour, contrast = pick_text_colour(colour)
        text_colours.append(text_colour)
        if contrast >= 4.5:
            slice_texts.append(str(counts[position]))
        else:
            slice_texts.append("")

    donut = go.Pie(
        labels=names,
        values=counts,
        hole=0.6,
        sort=False,
        direction="clockwise",
        marker={"colors": colours, "line": {"color": WHITE, "width": 2}},
        text=slice_texts,
        textinfo="text",
        textposition="inside",
        insidetextorientation="horizontal",
        textfont={"color": text_colours, "size": 14},
        hovertemplate="%{label}<br>%{value} (%{percent:.1%})<extra></extra>",
    )
    figure = go.Figure(donut)
    figure.add_annotation(
        text=f"<b>{centre_number}</b><br>{centre_word}",
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 18, "color": TEXT_COLOUR},
    )
    styled = style_figure(figure, 260)
    # A label that does not fit a thin slice is hidden rather than shrunk to an
    # unreadable size; the legend under the chart still shows every count.
    styled.update_layout(uniformtext={"minsize": 12, "mode": "hide"})
    return styled


def make_flag_donut(evidence):
    """Donut of flagged accounts by flag type.
    In: the evidence table for the area. Out: a Plotly figure (an empty note if none)."""
    if len(evidence) == 0:
        figure = go.Figure()
        figure.add_annotation(text="No flagged accounts<br>in this area", x=0.5, y=0.5,
                              xref="paper", yref="paper", showarrow=False,
                              font={"size": 15, "color": MUTED_TEXT_COLOUR})
        figure.update_xaxes(visible=False)
        figure.update_yaxes(visible=False)
        return style_figure(figure, 260)

    names = []
    counts = []
    colours = []
    for flag_type in insights.FLAG_NAMES:
        is_this_type = evidence["flag"] == flag_type
        count = int(is_this_type.sum())
        if count == 0:
            continue
        names.append(insights.FLAG_NAMES[flag_type])
        counts.append(count)
        colours.append(FLAG_COLOURS[flag_type])
    return make_donut(names, counts, colours, len(evidence), "flagged")


def flag_donut_legend_html(evidence):
    """Legend for the flag donut: symbol, name, count and share of every flag type.
    In: the evidence table for the area. Out: HTML text (empty when nothing is flagged)."""
    total = len(evidence)
    if total == 0:
        return ""
    entries = []
    for flag_type in insights.FLAG_NAMES:
        is_this_type = evidence["flag"] == flag_type
        count = int(is_this_type.sum())
        if count == 0:
            continue
        share = count / total * 100
        entries.append({
            "colour": FLAG_COLOURS[flag_type],
            "symbol": FLAG_SYMBOLS[flag_type],
            "text": f"{insights.FLAG_NAMES[flag_type]}: {count} ({share:.0f}%)",
        })
    return build_legend_html(entries)


def make_group_donut(segment_table, segment_colours):
    """Donut of customers by behaviour group.
    In: the table from data.summarise_segments and the segment colours.
    Out: a Plotly figure with the number of customers in the centre."""
    names = []
    counts = []
    colours = []
    for segment_label in segment_table.index:
        names.append(segment_label)
        counts.append(int(segment_table.loc[segment_label, "customers"]))
        colours.append(segment_colours.get(segment_label, SPARE_COLOUR))
    total = int(segment_table["customers"].sum())
    return make_donut(names, counts, colours, total, "customers")


def group_donut_legend_html(segment_table, segment_colours):
    """Legend for the group donut: colour, group name, count and share.
    In: the segment table and the segment colours. Out: HTML text."""
    total = int(segment_table["customers"].sum())
    entries = []
    for segment_label in segment_table.index:
        count = int(segment_table.loc[segment_label, "customers"])
        share = count / total * 100
        entries.append({
            "colour": segment_colours.get(segment_label, SPARE_COLOUR),
            "symbol": "■",
            "text": f"{segment_label}: {count} ({share:.0f}%)",
        })
    return build_legend_html(entries)


# ---------------------------------------------------------------------------
# "How it was built" tab
# ---------------------------------------------------------------------------
def make_flow_strip_html(flow_table):
    """Builds the six-box strip that shows the pipeline steps and their counts.
    In: the pipeline_flow table (step, what, count). Out: HTML text."""
    parts = ['<div class="flow-strip">']
    for row_number in range(len(flow_table)):
        row = flow_table.iloc[row_number]
        if row_number > 0:
            parts.append('<div class="flow-arrow">&#8594;</div>')
        parts.append(
            '<div class="flow-box">'
            f'<div class="flow-step">{html.escape(str(row["step"]))}</div>'
            f'<div class="flow-count">{int(row["count"]):,}</div>'
            f'<div class="flow-what">{html.escape(str(row["what"]))}</div>'
            "</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def make_cleaning_example_chart(example_rows):
    """Before/after line chart of one example meter over a 3-day window.
    In: the pipeline_cleaning_example rows of ONE meter and ONE example type.
    Out: a Plotly figure. Grey line = the readings as they arrived (gaps visible);
         blue line = after cleaning; orange diamonds = readings we filled in."""
    timestamps = example_rows["timestamp"]
    figure = go.Figure()
    after_line = go.Scatter(
        x=timestamps,
        y=example_rows["kwh_after"],
        mode="lines",
        name="After cleaning",
        line={"color": DAILY_LINE_COLOUR, "width": 2},
        connectgaps=False,
        hovertemplate="%{x|%d %b %H:%M}: %{y:.3f} kWh after cleaning<extra></extra>",
    )
    before_line = go.Scatter(
        x=timestamps,
        y=example_rows["kwh_before"],
        mode="lines+markers",
        name="As received",
        line={"color": MUTED_TEXT_COLOUR, "width": 1.5, "dash": "dot"},
        marker={"size": 3},
        connectgaps=False,
        hovertemplate="%{x|%d %b %H:%M}: %{y:.3f} kWh as received<extra></extra>",
    )
    figure.add_trace(after_line)
    figure.add_trace(before_line)

    was_filled = example_rows["was_filled"]
    filled_rows = example_rows[was_filled]
    if len(filled_rows) > 0:
        filled_points = go.Scatter(
            x=filled_rows["timestamp"],
            y=filled_rows["kwh_after"],
            mode="markers",
            name="Filled in",
            marker={"color": SEGMENT_PALETTE[1], "size": 9, "symbol": "diamond"},
            hovertemplate="%{x|%d %b %H:%M}: %{y:.3f} kWh filled in<extra></extra>",
        )
        figure.add_trace(filled_points)

    figure.update_xaxes(showgrid=False, automargin=True, tickformat="%d %b %H:%M",
                        tickfont={"color": MUTED_TEXT_COLOUR})
    figure.update_yaxes(gridcolor=GRID_COLOUR, automargin=True, rangemode="tozero",
                        ticksuffix=" kWh", tickfont={"color": MUTED_TEXT_COLOUR})
    return style_figure(figure, 280)


def cleaning_legend_html(has_filled_points):
    """Legend for the before/after chart.
    In: True if the chart has filled-in points. Out: HTML text."""
    entries = [
        {"colour": MUTED_TEXT_COLOUR, "symbol": "┄", "text": "As received (gaps show missing readings)"},
        {"colour": DAILY_LINE_COLOUR, "symbol": "━", "text": "After cleaning"},
    ]
    if has_filled_points:
        entries.append({"colour": SEGMENT_PALETTE[1], "symbol": "◆", "text": "Filled in"})
    return build_legend_html(entries)


def make_silhouette_chart(silhouette_table):
    """Bar chart of the silhouette score for each number of groups tried.
    In: the pipeline_silhouette table. Out: a Plotly figure; the chosen bar is dark."""
    labels = []
    scores = []
    colours = []
    texts = []
    for row_number in range(len(silhouette_table)):
        row = silhouette_table.iloc[row_number]
        labels.append(f"{int(row['groups'])} groups")
        scores.append(float(row["silhouette"]))
        texts.append(f"{float(row['silhouette']):.3f}")
        if bool(row["chosen"]):
            colours.append(BAR_COLOUR)
        else:
            colours.append(FADED_BAR_COLOUR)
    bars = go.Bar(
        x=labels,
        y=scores,
        marker={"color": colours},
        text=texts,
        textposition="outside",
        textfont={"color": TEXT_COLOUR, "size": 13},
        cliponaxis=False,
        hovertemplate="%{x}: silhouette %{y:.3f}<extra></extra>",
    )
    figure = go.Figure(bars)
    figure.update_yaxes(range=[0, 1], gridcolor=GRID_COLOUR, automargin=True,
                        tickfont={"color": MUTED_TEXT_COLOUR},
                        title={"text": "Silhouette (1 = perfectly separated)",
                               "font": {"color": MUTED_TEXT_COLOUR, "size": 13}})
    figure.update_xaxes(automargin=True, tickfont={"color": TEXT_COLOUR})
    return style_figure(figure, 280)


def make_accuracy_chart(by_problem):
    """Bars of how many planted problems were caught, per problem type.
    In: the evaluation_by_problem table. Out: a Plotly figure (planted vs caught)."""
    names = []
    planted = []
    caught = []
    for row_number in range(len(by_problem)):
        row = by_problem.iloc[row_number]
        names.append(insights.FLAG_NAMES.get(row["problem"], row["problem"]))
        planted.append(int(row["planted"]))
        caught.append(int(row["caught"]))
    planted_bars = go.Bar(name="Planted", x=names, y=planted, marker={"color": FADED_BAR_COLOUR},
                          text=planted, textposition="outside", cliponaxis=False,
                          textfont={"color": TEXT_COLOUR, "size": 13},
                          hovertemplate="%{x}: %{y} planted<extra></extra>")
    caught_bars = go.Bar(name="Caught", x=names, y=caught, marker={"color": BAR_COLOUR},
                         text=caught, textposition="outside", cliponaxis=False,
                         textfont={"color": TEXT_COLOUR, "size": 13},
                         hovertemplate="%{x}: %{y} caught<extra></extra>")
    figure = go.Figure([planted_bars, caught_bars])
    largest = max(planted + caught + [1])
    figure.update_yaxes(range=[0, largest * 1.25], gridcolor=GRID_COLOUR, automargin=True,
                        tickfont={"color": MUTED_TEXT_COLOUR})
    figure.update_xaxes(automargin=True, tickfont={"color": TEXT_COLOUR})
    styled = style_figure(figure, 280)
    styled.update_layout(barmode="group")
    return styled


def accuracy_legend_html():
    """Legend for the accuracy chart. In: nothing. Out: HTML text."""
    entries = [
        {"colour": FADED_BAR_COLOUR, "symbol": "■", "text": "Planted (the answer key)"},
        {"colour": BAR_COLOUR, "symbol": "■", "text": "Caught by the pipeline"},
    ]
    return build_legend_html(entries)
