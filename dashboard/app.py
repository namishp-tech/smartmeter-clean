"""Smart Meter Consumption Analytics - the dashboard page.

This file only lays out the page. It asks data.py for the tables, charts.py for the
pictures, insights.py for the sentences and upload_page.py for the upload tab, then places
them on the page:
    Header: title, the Dataset choice (demo or my upload), the two comparison periods,
            the area filters (only when the dataset has areas) and a reset button.
    Tab "Dashboard":
        1. Four KPI cards for the selected area.
        2. Load by feeder (or ward): ranking chart + comparison table (with and without
           flagged accounts).
        3. Accounts to review: flag donut + flag-type cards, a sortable full-width table,
           and the account details, open under it.
        4. Customer groups: mix donut, size vs electricity bars, typical day lines.
    Tab "How it was built": pipeline steps, cleaning, group count, rules, accuracy.
    Tab "Upload your data": see upload_page.py.

Run it from the project folder with:  streamlit run dashboard/app.py

Call graph:
    main()
        add_page_style()
        set_starting_state()
        upload_page.remove_old_uploads_once()
        show_header()                 -> show_dataset_choice(), show_area_choice(),
                                         data.get_period_dates(), reset_area(), reset_filters(),
                                         comparison_explainer_html()
        [Dashboard tab]
        data.filter_customers() / filter_flags() / filter_advice()
        data.summarise_area() / get_segment_fingerprints() / get_flag_evidence()
        show_filter_strip()
        show_kpis()                   -> kpi_card_html(), flag_mix_bar_html()
        show_area_section()           -> charts.make_area_ranking(), data.get_area_table(),
                                         show_area_table() -> pick_area_from_table(),
                                         insights.area_insight()
        show_accounts_section()       -> charts.make_flag_donut(), charts.make_flag_cards_html(),
                                         insights.flag_donut_insight(), filter_evidence()
                                         -> sort_evidence(), show_review_table()
                                         -> build_review_table(), style_review_table(),
                                         pick_account_from_table(), insights.accounts_insight(),
                                         show_account_panel()
            show_account_panel()      -> describe_account_choice(), account_header_html(),
                                         stat_grid_html() -> stat_html(), peer_group_name(),
                                         charts.make_account_daily_chart(),
                                         charts.make_account_fingerprint_chart(),
                                         insights.account_summary(), insights.account_pattern_note()
        show_segment_section()        -> data.summarise_segments(), charts.make_group_donut(),
                                         charts.make_segment_bars(), short_segment_name(),
                                         charts.make_fingerprint_lines(), insights.*_insight()
        [How it was built tab]
        show_build_tab(prefix)        -> data.load_optional_table(), charts.make_flow_strip_html(),
                                         show_cleaning_examples(), charts.make_silhouette_chart(),
                                         charts.make_accuracy_chart(), insights.*_insight()
        [Upload your data tab]
        upload_page.show_upload_tab(show_build_tab)
"""
import html

import pandas as pd
import streamlit as st

import charts
import data
import insights
import upload_page

PAGE_TITLE = "Smart Meter Consumption Analytics"
DASHBOARD_TAB = "Dashboard"

# Light tints for the flag "chips" in the table. The chip text stays dark, so it is
# easy to read on every tint (contrast above 12:1).
FLAG_CHIP_TINTS = {
    "zero_consumption": "#ebe8fb",
    "sudden_decrease": "#fbe5e5",
    "sudden_increase": "#e0f1f6",
}
PICKED_ROW_TINT = "#fff4d6"

# Names of the advice types, for the KPI card and the account panel.
ADVICE_NAMES = {
    "evening_peak": "evening peak",
    "high_energy": "high energy",
    "rising_usage": "rising usage",
}

# The look of the page. Each card is a Streamlit container with a key that starts
# with "card_"; Streamlit turns that key into a CSS class "st-key-card_...", which we
# style here. Containers whose key starts with "wrap_" hold side-by-side columns that
# should stack on top of each other on screens narrower than 1100 pixels (tablets).
PAGE_STYLE = """
<style>
.stApp { background-color: #f3f4f6; }

/* Page width. The content uses almost the whole window, up to 2000 pixels, with side
   margins that grow on big screens and shrink on small ones (the "breakpoints").
   3.5rem on top leaves room for Streamlit's own top bar. */
[data-testid="stMainBlockContainer"], .block-container {
    max-width: 2000px !important;
    padding: 3.5rem 2rem 2rem 2rem !important;
}
@media (min-width: 1600px) {
    [data-testid="stMainBlockContainer"], .block-container {
        padding-left: 3rem !important; padding-right: 3rem !important;
    }
}
@media (max-width: 1100px) {
    [data-testid="stMainBlockContainer"], .block-container {
        padding-left: 1.25rem !important; padding-right: 1.25rem !important;
    }
}
@media (max-width: 640px) {
    [data-testid="stMainBlockContainer"], .block-container {
        padding-left: 0.75rem !important; padding-right: 0.75rem !important;
    }
}

div[class*="st-key-card_"] {
    background-color: #ffffff;
    border: 1px solid #e1e4e8;
    border-radius: 12px;
    padding: 18px 22px;
    box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
}

/* Type scale: one size for titles, one for body text, one for notes.
   Notes never go below 0.8rem (about 13 pixels), so they stay readable. */
.app-title { font-size: 1.65rem; font-weight: 700; color: #1f2328; margin: 0; line-height: 1.2; }
.app-subtitle { font-size: 0.95rem; color: #3b3a37; margin: 6px 0 0 0; }
.filter-strip { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
.chip {
    display: inline-block;
    background-color: #eef0f3;
    border: 1px solid #d5d9df;
    border-radius: 999px;
    padding: 3px 12px;
    color: #1f2328;
    font-size: 0.88rem;
}
.chip-strong { background-color: #e7eef8; border-color: #b9cbe4; font-weight: 600; }
.chip-note { background-color: #fff4d6; border-color: #ecd59a; }
.section-title { font-size: 1.2rem; font-weight: 700; color: #1f2328; margin: 0; }
.section-subtitle { font-size: 0.93rem; color: #3b3a37; margin: 2px 0 12px 0; max-width: 1100px; }
.card-title { font-size: 1.02rem; font-weight: 700; color: #1f2328; margin: 0 0 2px 0; }
.card-subtitle { font-size: 0.9rem; color: #52514e; margin: 0 0 6px 0; }
.explain-list { font-size: 0.93rem; color: #1f2328; line-height: 1.55; margin: 0; padding-left: 1.2rem; }
.explain-list li { margin-bottom: 4px; }

.kpi-card {
    background-color: #ffffff;
    border: 1px solid #e1e4e8;
    border-radius: 12px;
    padding: 16px 18px;
    min-height: 176px;
    box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
}
.kpi-label { font-size: 0.9rem; font-weight: 600; color: #3b3a37; }
.kpi-value { font-size: 2.1rem; font-weight: 700; color: #1f2328; line-height: 1.2; }
.kpi-suffix { font-size: 0.9rem; font-weight: 600; color: #3b3a37; min-height: 1.2em; }
.kpi-line { font-size: 0.86rem; color: #3b3a37; margin-top: 4px; line-height: 1.4; }
.kpi-muted { color: #5c5b57; }
.kpi-bar { display: flex; height: 8px; border-radius: 4px; overflow: hidden;
           margin: 8px 0 2px 0; background-color: #eef0f3; }
.kpi-bar span { display: block; height: 100%; }

.insight {
    background-color: #f4f7fc;
    border-left: 4px solid #3d5a80;
    border-radius: 6px;
    padding: 10px 14px;
    margin-top: 10px;
    color: #1f2328;
    font-size: 0.92rem;
    line-height: 1.5;
}
.insight-row { display: grid; grid-template-columns: 120px 1fr; gap: 10px; margin: 2px 0; }
.insight-key { font-weight: 700; color: #2b4466; }
@media (max-width: 600px) { .insight-row { grid-template-columns: 1fr; gap: 0; } }

.chart-legend { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 0 0 6px 0;
                font-size: 0.9rem; color: #1f2328; line-height: 1.4; }
.legend-item { display: inline-flex; align-items: baseline; gap: 5px; }
.legend-mark { font-size: 1rem; }
.legend-faded { color: #6b6a66; }

.flag-cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px;
              margin-bottom: 6px; }
@media (max-width: 860px) { .flag-cards { grid-template-columns: 1fr; } }
.flag-card { background-color: #ffffff; border: 1px solid #e1e4e8; border-top: 4px solid;
             border-radius: 8px; padding: 12px 14px; }
.flag-card-name { font-weight: 700; color: #1f2328; font-size: 1rem; }
.flag-card-count { font-size: 1.35rem; font-weight: 700; color: #1f2328; line-height: 1.3; }
.flag-card-share { font-size: 0.88rem; font-weight: 600; color: #52514e; }
.flag-card-definition { font-size: 0.9rem; color: #1f2328; margin: 4px 0 6px 0; }
.flag-card-total { font-size: 0.9rem; font-weight: 600; color: #1f2328; }
.flag-card-rule { font-size: 0.85rem; color: #3b3a37; margin-top: 2px; }
.flag-card-meaning { font-size: 0.85rem; color: #52514e; margin-top: 6px; font-style: italic; }
.flag-footnote { font-size: 0.85rem; color: #52514e; margin: 4px 0 14px 0; }

.account-id { font-size: 1.4rem; font-weight: 700; color: #1f2328; margin-right: 8px; }
.type-chip { display: inline-block; border: 1px solid; border-radius: 999px; padding: 2px 10px;
             font-size: 0.9rem; font-weight: 600; color: #1f2328; background-color: #ffffff; }
.account-facts { font-size: 0.9rem; color: #3b3a37; margin: 6px 0 12px 0; }
.stat-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
@media (max-width: 560px) { .stat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.stat { background-color: #f8f9fb; border: 1px solid #e6e7ea; border-radius: 8px; padding: 10px 12px; }
.stat-label { font-size: 0.82rem; font-weight: 600; color: #3b3a37; }
.stat-value { font-size: 1.15rem; font-weight: 700; color: #1f2328; margin: 2px 0; }
.stat-note { font-size: 0.8rem; color: #52514e; line-height: 1.35; }
.reason-box { background-color: #f8f9fb; border: 1px solid #e6e7ea; border-radius: 8px;
              padding: 10px 12px; margin-top: 12px; font-size: 0.9rem; color: #1f2328; }
.reason-label { font-weight: 700; }
.advice-item { background-color: #f8f9fb; border: 1px solid #e6e7ea; border-radius: 8px;
               padding: 10px 12px; margin-bottom: 6px; font-size: 0.9rem; color: #1f2328; }

/* Tablets and narrow windows: stack side-by-side sections. */
@media (max-width: 1100px) {
    div[class*="st-key-wrap_"] [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    div[class*="st-key-wrap_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 1 1 100% !important; width: 100% !important; min-width: 100% !important;
    }
    .st-key-header_row [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-header_row [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {
        flex: 1 1 100% !important; width: 100% !important; min-width: 100% !important;
    }
}
/* Two KPI cards per row on tablets. */
@media (max-width: 900px) {
    .st-key-kpi_row [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-kpi_row [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 1 1 calc(50% - 1rem) !important; min-width: calc(50% - 1rem) !important;
    }
}
/* One KPI card per row on phones. */
@media (max-width: 640px) {
    .st-key-kpi_row [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 1 1 100% !important; min-width: 100% !important;
    }
}
/* Hover-for-detail text (the number behind a plain-words phrase). */
.has-tip { border-bottom: 1px dotted #52514e; cursor: help; }

/* "How it was built" tab */
.flow-strip { display: flex; flex-wrap: wrap; align-items: stretch; gap: 6px; margin: 4px 0 6px 0; }
.flow-box { flex: 1 1 140px; background-color: #f8f9fb; border: 1px solid #e1e4e8;
            border-radius: 10px; padding: 10px 12px; }
.flow-step { font-size: 0.85rem; font-weight: 700; color: #3b3a37; }
.flow-count { font-size: 1.5rem; font-weight: 700; color: #1f2328; line-height: 1.25; }
.flow-what { font-size: 0.85rem; color: #52514e; }
.flow-arrow { align-self: center; font-size: 1.3rem; color: #6b6a66; }
@media (max-width: 900px) { .flow-arrow { display: none; } }
.tile-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
             gap: 10px; margin-bottom: 10px; }
.synthetic-label { background-color: #fff4d6; border: 1px solid #ecd59a; border-radius: 8px;
                   padding: 8px 12px; font-size: 0.92rem; color: #1f2328; margin-bottom: 10px; }
</style>
"""


# ---------------------------------------------------------------------------
# Small building blocks
# ---------------------------------------------------------------------------
def add_page_style():
    """Adds the page's colours and card style.
    In: nothing. Out: nothing (the style is written onto the page)."""
    st.markdown(PAGE_STYLE, unsafe_allow_html=True)


def show_html(html_text):
    """Places a piece of HTML on the page.
    In: HTML text. Out: nothing."""
    st.markdown(html_text, unsafe_allow_html=True)


def show_section_title(title, subtitle):
    """Writes a bold section title with a short grey explanation under it.
    In: the title text and the subtitle text. Out: nothing."""
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    show_html(f'<p class="section-title">{safe_title}</p>'
              f'<p class="section-subtitle">{safe_subtitle}</p>')


def show_card_title(title, subtitle):
    """Writes a smaller title for a chart inside a section.
    In: the title text and the subtitle text. Out: nothing."""
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    show_html(f'<p class="card-title">{safe_title}</p><p class="card-subtitle">{safe_subtitle}</p>')


def show_insight(insight):
    """Writes an Insight box with up to three short lines: What, Why it matters, Check.
    In: a dictionary with "what", "why" and "check" (empty strings are skipped).
    Out: nothing."""
    row_names = [("what", "What"), ("why", "Why it matters"), ("check", "What to check")]
    parts = ['<div class="insight">']
    for key, label in row_names:
        text = insight.get(key, "")
        if text == "":
            continue
        # html.escape stops any odd characters in the data from being read as page code.
        parts.append(f'<div class="insight-row"><span class="insight-key">{label}</span>'
                     f"<span>{html.escape(text)}</span></div>")
    parts.append("</div>")
    show_html("".join(parts))


def show_chart(figure, chart_key):
    """Places a Plotly figure on the page at full width.
    In: the figure and a unique key. Out: nothing."""
    # theme=None keeps our own colours instead of Streamlit's chart theme.
    # The toolbar is hidden because officials do not need zoom/pan buttons here.
    st.plotly_chart(
        figure,
        theme=None,
        width="stretch",
        key=chart_key,
        config={"displayModeBar": False, "responsive": True},
    )


def format_period(start, end):
    """Writes a date range in short words.
    In: two pandas Timestamps. Out: text such as "1-28 Apr 2026" or "16 Jun-29 Jun 2026"."""
    if start.month == end.month:
        return f"{start.day}-{end.day} {end:%b %Y}"
    return f"{start.day} {start:%b}-{end.day} {end:%b %Y}"


# ---------------------------------------------------------------------------
# Filters and their starting values
# ---------------------------------------------------------------------------
def set_starting_state():
    """Gives every filter its starting value the first time the page opens.
    In: nothing. Out: nothing.
    Why: widgets read their value from st.session_state; setting it here (and not as a
    widget default) lets the Reset button change it later without warnings."""
    if "dataset" not in st.session_state:
        st.session_state["dataset"] = data.DEMO_DATASET
    # After an upload run, show the upload. This happens here, before the "Dataset"
    # selector is drawn, because a drawn widget's value cannot be changed any more.
    switch_to_upload = st.session_state.pop("switch_to_upload", False)
    if switch_to_upload:
        st.session_state["dataset"] = data.UPLOAD_DATASET
        # Open the Dashboard tab, so the dashboard for the upload is the first thing shown.
        st.session_state["main_tab"] = DASHBOARD_TAB
        st.session_state["just_uploaded"] = True
        st.session_state["area"] = data.ALL_AREAS
        st.session_state["picked_account"] = None
        st.session_state.pop("highlight_segments", None)
    if "level" not in st.session_state:
        st.session_state["level"] = "Feeder level"
    if "area" not in st.session_state:
        st.session_state["area"] = data.ALL_AREAS
    if "flag_filter" not in st.session_state:
        st.session_state["flag_filter"] = list(insights.FLAG_NAMES.keys())
    if "account_search" not in st.session_state:
        st.session_state["account_search"] = ""
    if "picked_account" not in st.session_state:
        st.session_state["picked_account"] = None
    if "account_sort" not in st.session_state:
        st.session_state["account_sort"] = "kwh"
    if "highlight_segments" not in st.session_state:
        group_fingerprints = data.load_group_fingerprints()
        st.session_state["highlight_segments"] = sorted(group_fingerprints.index)


def reset_area():
    """Puts the area selector back to "All" when the Feeder/Ward toggle changes.
    In: nothing. Out: nothing.
    Why: a feeder name such as "F08" is not a ward, so the old choice would be invalid."""
    st.session_state["area"] = data.ALL_AREAS
    st.session_state["picked_account"] = None


def reset_filters():
    """Puts every filter back to its starting value (the Reset button).
    In: nothing. Out: nothing."""
    st.session_state["level"] = "Feeder level"
    st.session_state["area"] = data.ALL_AREAS
    st.session_state["flag_filter"] = list(insights.FLAG_NAMES.keys())
    st.session_state["account_search"] = ""
    st.session_state["picked_account"] = None
    st.session_state["account_sort"] = "kwh"
    group_fingerprints = data.load_group_fingerprints()
    st.session_state["highlight_segments"] = sorted(group_fingerprints.index)


def format_area_choice(area_name):
    """Text shown for an option of the area selector.
    In: an area name or "All". Out: "All areas" for "All", otherwise the name itself."""
    if area_name == data.ALL_AREAS:
        return "All areas"
    return area_name


# ---------------------------------------------------------------------------
# 1. Header
# ---------------------------------------------------------------------------
def show_dataset_choice():
    """Shows the "Dataset" selector: the demo data, or this session's upload.
    In: nothing. Out: nothing (the choice is kept in st.session_state["dataset"])."""
    options = [data.DEMO_DATASET]
    if st.session_state.get("upload_results_folder") is not None:
        options.append(data.UPLOAD_DATASET)
    if st.session_state["dataset"] not in options:
        st.session_state["dataset"] = data.DEMO_DATASET
    st.radio("Dataset", options=options, horizontal=True, key="dataset",
             on_change=reset_filters,
             help="'My upload' appears after you run the analysis on your own file "
                  "(the 'Upload your data' tab).")


def show_area_choice():
    """Shows the Feeder/Ward toggle and the area selector side by side, if this dataset
    has areas.
    In: nothing. Out: (level, area); level is None when the dataset has no areas."""
    levels = data.available_levels()
    if len(levels) == 0:
        st.caption("Area views are unavailable: this dataset has no feeder or ward "
                   "information (no consumers file was given).")
        st.session_state["area"] = data.ALL_AREAS
        return None, data.ALL_AREAS
    if st.session_state["level"] not in levels:
        st.session_state["level"] = levels[0]
    level_column, area_column = st.columns([1, 1], vertical_alignment="bottom")
    with level_column:
        level = st.radio("Group areas by", options=levels, horizontal=True, key="level",
                         on_change=reset_area)
    area_names = data.get_area_names(level)
    if st.session_state["area"] not in area_names:
        st.session_state["area"] = data.ALL_AREAS
    with area_column:
        area = st.selectbox("Area", options=area_names, key="area",
                            format_func=format_area_choice)
    return level, area


def show_header():
    """Shows the title, the dataset choice, the comparison periods, the area filters and
    a reset button.
    In: nothing. Out: (level, area) that the user picked (level is None without areas)."""
    with st.container(key="card_header"):
        with st.container(key="header_row"):
            title_column, dataset_column = st.columns([2.6, 1.4], vertical_alignment="bottom")
            # The dataset is chosen first, because every number on the page depends on it.
            with dataset_column:
                show_dataset_choice()
            period_dates = data.get_period_dates()
            recent_text = format_period(period_dates["recent_start"], period_dates["recent_end"])
            normal_text = format_period(period_dates["normal_start"], period_dates["normal_end"])
            with title_column:
                show_html(
                    f'<p class="app-title">{PAGE_TITLE}</p>'
                    f'<p class="app-subtitle">Recent use (<b>{recent_text}</b>, the last '
                    f'{data.recent_period_days()} days) compared with normal use '
                    f'(<b>{normal_text}</b>, the first {data.normal_period_days()} days).</p>'
                )
        with st.container(key="filter_row"):
            choice_column, reset_column = st.columns([3, 0.7], vertical_alignment="bottom")
            with choice_column:
                level, area = show_area_choice()
            with reset_column:
                st.button("Reset filters", on_click=reset_filters, width="stretch")
        with st.expander("How the comparison works"):
            show_html(comparison_explainer_html(period_dates))
    return level, area


def comparison_explainer_html(period_dates):
    """Explains the two periods, why they are fair to compare, and how missing
    readings are handled. Every fact is read from the data, not typed in.
    In: the comparison period dates. Out: HTML text (a short bullet list)."""
    normal_text = format_period(period_dates["normal_start"], period_dates["normal_end"])
    recent_text = format_period(period_dates["recent_start"], period_dates["recent_end"])
    normal_weeks = data.normal_period_days() // 7
    recent_weeks = data.recent_period_days() // 7
    earliest_change = data.get_earliest_flagged_change()
    missing_days, all_days = data.count_missing_customer_days()
    missing_share = missing_days / all_days * 100

    items = []
    baseline = (f"<b>Normal (baseline):</b> {normal_text}, the first {data.normal_period_days()} "
                "days of data.")
    if data.normal_period_days() % 7 == 0:
        baseline = baseline + f" That is {normal_weeks} full weeks, so every weekday counts equally."
    if earliest_change > period_dates["normal_end"]:
        baseline = (baseline + " Every flagged change began after it (the earliest on "
                    f"{insights.format_date(earliest_change)}), so it shows each account "
                    "before its change.")
    items.append(baseline)

    recent = (f"<b>Recent:</b> {recent_text}, the last {data.recent_period_days()} days.")
    if data.recent_period_days() % 7 == 0:
        recent = recent + f" Also {recent_weeks} full weeks, so weekends are not over- or under-counted."
    items.append(recent)

    items.append("<b>Daily averages, never totals:</b> the periods have different lengths, so "
                 "every comparison uses kWh <i>per day</i>. Feeders and wards use their average "
                 "day; single accounts use their typical (median) day, so one unusual day cannot "
                 "move them.")
    normal_month = f"{period_dates['normal_start']:%B}"
    recent_month = f"{period_dates['recent_end']:%B}"
    items.append(f"<b>Season:</b> {normal_month} and {recent_month} can differ because of the "
                 "weather, so a feeder's "
                 "change can include seasonal effects. Account flags compare each meter with "
                 "similar customers, so a change shared by a whole group is not flagged.")
    items.append("<b>Recorded vs estimated use:</b> a day with a few readings "
                 "missing is scaled up from the readings it has (a small estimate). "
                 f"{missing_days:,} of {all_days:,} customer-days ({missing_share:.1f}%) had fewer "
                 "than half their readings: account figures leave those days out (charts show a "
                 "gap), while feeder and ward totals fill them in from the neighbouring days "
                 "(an estimate). A missing day is never counted as zero.")
    items.append("The days between the two periods are shown in the account charts but are not "
                 "part of either average.")

    parts = ['<ul class="explain-list">']
    for item in items:
        parts.append(f"<li>{item}</li>")
    parts.append("</ul>")
    return "".join(parts)


def show_filter_strip(level, area, customers_in_area):
    """Shows the dataset and the active filters as small chips under the header.
    In: the level (None without areas), area and the customers in the area. Out: nothing."""
    customer_count = len(customers_in_area)
    if area == data.ALL_AREAS:
        place = f"All customers · {customer_count}"
    else:
        level_word = level.replace(" level", "")
        place = f"{level_word} {area} · {customer_count} customers"
    if data.is_upload():
        dataset_text = "Dataset: my upload (" + st.session_state.get("upload_name", "uploaded file") + ")"
    else:
        dataset_text = "Dataset: demo data (synthetic)"
    chips = [f'<span class="chip chip-strong">{html.escape(dataset_text)}</span>',
             f'<span class="chip chip-strong">Showing: {html.escape(place)}</span>']
    if level is not None:
        chips.append(f'<span class="chip">Grouped by {html.escape(level.lower())}</span>')
    note = insights.few_customers_note(customer_count)
    if note != "":
        chips.append(f'<span class="chip chip-note">{html.escape(note)}</span>')
    show_html('<div class="filter-strip">' + "".join(chips) + "</div>")


# ---------------------------------------------------------------------------
# 2. KPI cards
# ---------------------------------------------------------------------------
def kpi_card_html(label, value, suffix, lines):
    """Builds one KPI card.
    In: the label, the big value, a short note beside the value, and a list of extra
        lines (each already HTML). Out: HTML text."""
    parts = [f'<div class="kpi-card"><div class="kpi-label">{html.escape(label)}</div>',
             f'<div class="kpi-value">{value}</div>',
             f'<div class="kpi-suffix">{html.escape(suffix)}</div>']
    for line in lines:
        parts.append(f'<div class="kpi-line">{line}</div>')
    parts.append("</div>")
    return "".join(parts)


def flag_mix_bar_html(flags_in_area):
    """Builds a thin bar split by flag type, sized by the number of accounts of each type.
    In: the flags of the area. Out: HTML text."""
    total = len(flags_in_area)
    if total == 0:
        return '<div class="kpi-bar"></div>'
    counts = insights.count_flags_by_type(flags_in_area)
    parts = ['<div class="kpi-bar">']
    for flag_type in insights.FLAG_NAMES:
        width = counts[flag_type] / total * 100
        colour = charts.FLAG_COLOURS[flag_type]
        parts.append(f'<span style="width:{width:.1f}%;background-color:{colour}"></span>')
    parts.append("</div>")
    return "".join(parts)


def show_kpis(area, customers_in_area, flags_in_area, advice_in_area, summary):
    """Shows the four KPI cards for the selected area.
    In: the area, the filtered tables and the load summary. Out: nothing."""
    all_customers = data.load_customers()
    customer_count = len(customers_in_area)
    flagged_count = len(flags_in_area)

    # Card 1: customers.
    if area == data.ALL_AREAS:
        if len(data.available_levels()) > 0:
            place_line = "All feeders and wards"
        else:
            place_line = "All customers in this dataset"
    else:
        area_share = customer_count / len(all_customers) * 100
        place_line = f"{html.escape(area)}: {area_share:.0f}% of all {len(all_customers)} customers"
    high_energy_count = int(customers_in_area["high_energy"].sum())
    top_share = 100 - data.high_energy_percentile()
    customers_card = kpi_card_html(
        "Customers", f"{customer_count}", "",
        [place_line,
         f"{insights.count_words(high_energy_count, 'high-energy customer', 'high-energy customers')} "
         f'<span class="kpi-muted">(top {top_share}% of their category)</span>'],
    )

    # Card 2: accounts to review.
    flagged_share = 0
    if customer_count > 0:
        flagged_share = flagged_count / customer_count * 100
    counts = insights.count_flags_by_type(flags_in_area)
    mix_parts = []
    for flag_type in insights.FLAG_NAMES:
        symbol = charts.FLAG_SYMBOLS[flag_type]
        colour = charts.FLAG_COLOURS[flag_type]
        one_word, many_words = insights.FLAG_COUNT_WORDS[flag_type]
        count_text = insights.count_words(counts[flag_type], one_word, many_words)
        mix_parts.append(f'<span style="color:{colour}">{symbol}</span> {count_text}')
    flags_card = kpi_card_html(
        "Accounts to review", f"{flagged_count}", f"{flagged_share:.0f}% of customers",
        [flag_mix_bar_html(flags_in_area),
         " · ".join(mix_parts),
         '<span class="kpi-muted">Meters whose readings changed in a way worth checking</span>'],
    )

    # Card 3: advice opportunities.
    advice_count = len(advice_in_area)
    advised_customers = advice_in_area["consumer_id"].nunique()
    advised_share = 0
    if customer_count > 0:
        advised_share = advised_customers / customer_count * 100
    advice_parts = []
    for advice_type in ADVICE_NAMES:
        is_this_type = advice_in_area["advice_type"] == advice_type
        advice_parts.append(f"{int(is_this_type.sum())} {ADVICE_NAMES[advice_type]}")
    advice_card = kpi_card_html(
        "Advice opportunities", f"{advice_count}",
        f"tips for {advised_customers} customers ({advised_share:.0f}%)",
        [" · ".join(advice_parts),
         '<span class="kpi-muted">Ready-made messages to help customers cut or shift use</span>'],
    )

    # Card 4: load change. The arrow shows direction only; it is not coloured as
    # good or bad, because a rise or a fall can each have good or bad causes.
    change_percent = summary["load_change_percent"]
    arrow = "■"
    if change_percent >= 0.05:
        arrow = "▲"
    if change_percent <= -0.05:
        arrow = "▼"
    peak_text = insights.format_hour(summary["peak_hour"])
    if summary["peak_hour_is_estimate"]:
        peak_text = "about " + peak_text
    load_card = kpi_card_html(
        "Load change", f'{arrow} {insights.format_change(change_percent)}',
        "recent vs normal",
        [f"{insights.format_kwh(summary['recent_kwh_per_day'])} kWh a day now vs "
         f"{insights.format_kwh(summary['normal_kwh_per_day'])} normally "
         f"({insights.format_signed_kwh(summary['change_kwh_per_day'])})",
         f"Without flagged accounts: <b>{insights.format_change(summary['load_change_percent_excl_flagged'])}</b>",
         f'<span class="kpi-muted">Average daily load, last {data.recent_period_days()} days vs '
         f"first {data.normal_period_days()} days · peak hour {peak_text}</span>"],
    )

    with st.container(key="kpi_row"):
        card_columns = st.columns(4)
        all_cards = [customers_card, flags_card, advice_card, load_card]
        for position, card_html in enumerate(all_cards):
            with card_columns[position]:
                show_html(card_html)


# ---------------------------------------------------------------------------
# 3. Load by feeder / ward
# ---------------------------------------------------------------------------
def pick_area_from_table():
    """Runs when the user ticks a row in the area table: filters the page to that area.
    In: nothing (reads the table's selection from st.session_state). Out: nothing.
    Unticking the row goes back to all areas."""
    table_key = st.session_state["area_table_key"]
    picked_rows = st.session_state[table_key]["selection"]["rows"]
    shown_areas = st.session_state["shown_areas"]
    if len(picked_rows) == 0:
        st.session_state["area"] = data.ALL_AREAS
    else:
        st.session_state["area"] = shown_areas[picked_rows[0]]
    st.session_state["picked_account"] = None


def show_area_section(level, area):
    """Shows the load-by-area ranking chart and the comparison table side by side.
    In: the level and the selected area. Out: nothing."""
    if level is None:
        with st.container(key="card_areas"):
            show_section_title("Load by feeder and ward",
                               "Area views are unavailable for this dataset.")
            st.info("No feeder or ward information was given (no consumers file), so loads "
                    "cannot be summarised by area. Every other part of the dashboard works. "
                    "Upload a consumers file with feeder and ward columns to see area views.")
        return
    area_word = "feeder"
    if level == "Ward level":
        area_word = "ward"
    area_table = data.get_area_table(level)

    with st.container(key="card_areas"):
        show_section_title(
            f"Load by {area_word}",
            f"Average daily load in the recent {data.recent_period_days()} days compared with the "
            f"first {data.normal_period_days()} days (kWh a day). Rises and falls are both shown in the same "
            "colour: either can need a check. Hover a bar for details; tick a table row to "
            "filter the whole page to that area.")
        with st.container(key="wrap_areas"):
            chart_column, table_column = st.columns([1, 1.6], gap="medium")
            with chart_column:
                figure = charts.make_area_ranking(area_table, area)
                if len(area_table) > 12:
                    # 39 wards make a very tall chart, so it scrolls in a fixed-height box.
                    with st.container(height=440, border=False):
                        show_chart(figure, "area_ranking")
                else:
                    show_chart(figure, "area_ranking")
            with table_column:
                show_area_table(area_table, area, area_word)
        show_insight(insights.area_insight(area_table, level, area))


def show_area_table(area_table, area, area_word):
    """Shows the sortable comparison table of all feeders (or wards).
    In: the area table, the selected area and the word "feeder" or "ward". Out: nothing."""
    peak_words = []
    for peak_hour in area_table["peak_hour"]:
        peak_words.append(insights.format_hour(peak_hour))
    display_table = pd.DataFrame({
        area_word.capitalize(): list(area_table.index),
        "Customers": list(area_table["customers"]),
        "Flagged": list(area_table["flagged_accounts"]),
        "Normal kWh/day": list(area_table["normal_kwh_per_day"]),
        "Recent kWh/day": list(area_table["recent_kwh_per_day"]),
        "Change kWh/day": list(area_table["change_kwh_per_day"]),
        "Change %": list(area_table["load_change_percent"]),
        "Excl. flagged %": list(area_table["load_change_percent_excl_flagged"]),
        "Peak hour": peak_words,
    })
    shown_areas = list(area_table.index)
    st.session_state["shown_areas"] = shown_areas

    # A new key for each selected area makes the table redraw with the right row ticked.
    table_key = f"area_table_{area_word}_{area}"
    st.session_state["area_table_key"] = table_key
    default_rows = []
    if area in shown_areas:
        default_rows.append(shown_areas.index(area))

    st.caption("Normal, Recent and Change are in kWh a day. \"Excl. flagged %\" is the change "
               "when the flagged accounts are left out: the underlying demand a planner should "
               "plan for. Tick a row to filter the page.")
    st.dataframe(
        display_table,
        hide_index=True,
        height=440,
        row_height=34,
        key=table_key,
        on_select=pick_area_from_table,
        selection_mode="single-row",
        selection_default={"selection": {"rows": default_rows}},
        column_config={
            "Customers": st.column_config.NumberColumn("Customers", format="%d", width=84),
            "Flagged": st.column_config.NumberColumn("Flagged", format="%d", width=72),
            "Normal kWh/day": st.column_config.NumberColumn(
                "Normal", format="%.1f", width=96,
                help="Average day in the first 28 days, empty days filled from neighbouring days"),
            "Recent kWh/day": st.column_config.NumberColumn(
                "Recent", format="%.1f", width=96,
                help="Average day in the last 14 days, empty days filled from neighbouring days"),
            "Change kWh/day": st.column_config.NumberColumn(
                "Change", format="%+.1f", width=96, help="Recent minus normal, in kWh a day"),
            "Change %": st.column_config.NumberColumn("Change %", format="%+.1f%%", width=82),
            "Excl. flagged %": st.column_config.NumberColumn(
                "Excl. flagged %", format="%+.1f%%", width=104,
                help="Load change when the flagged accounts are left out (underlying demand)"),
            "Peak hour": st.column_config.TextColumn("Peak hour", width=80),
        },
    )


# ---------------------------------------------------------------------------
# 4. Accounts to review
# ---------------------------------------------------------------------------
def format_flag_choice(flag_type):
    """Text shown for a flag type in the type filter.
    In: a flag type such as "sudden_decrease". Out: text such as "▼ Sudden drop"."""
    return charts.FLAG_SYMBOLS[flag_type] + " " + insights.FLAG_NAMES[flag_type]


SORT_CHOICES = {
    "kwh": "Change in kWh a day",
    "percent": "Percent change",
    "strength": "Strength of evidence",
}


def format_sort_choice(sort_key):
    """Text shown for one option of the sort control.
    In: "kwh", "percent" or "strength". Out: its plain name."""
    return SORT_CHOICES[sort_key]


def sort_evidence(evidence, sort_key):
    """Orders the accounts table.
    In: the evidence table and the chosen sort ("kwh", "percent" or "strength").
    Out: the same rows, largest first:
        kwh      - size of the change in kWh a day (up or down),
        percent  - size of the change against the account's own normal day,
        strength - the detection score (zero days in a row for zero usage; for jumps and
                   drops, how far outside similar customers the change is)."""
    if sort_key == "percent":
        sort_values = evidence["change_percent"].abs()
    elif sort_key == "strength":
        sort_values = evidence["strength"]
    else:
        sort_values = evidence["change_size"]
    ordered = evidence.assign(sort_value=sort_values)
    ordered = ordered.sort_values("sort_value", ascending=False)
    return ordered


def filter_evidence(evidence):
    """Applies the table filters (flag type and account search) and the chosen order.
    In: the evidence table for the area. Out: the rows that pass both filters, sorted."""
    chosen_types = st.session_state["flag_filter"]
    is_chosen_type = evidence["flag"].isin(chosen_types)
    filtered = evidence[is_chosen_type]

    search_text = st.session_state["account_search"]
    search_text = search_text.strip()
    if search_text != "":
        search_text = search_text.upper()
        matching_ids = []
        for consumer_id in filtered.index:
            if search_text in consumer_id:
                matching_ids.append(consumer_id)
        filtered = filtered.loc[matching_ids]

    sorted_rows = sort_evidence(filtered, st.session_state["account_sort"])
    return sorted_rows


def short_evidence_text(evidence_row):
    """Builds the short "Evidence" text for one table row.
    In: one row of the evidence table.
    Out: text such as "No use for 47 days in a row", "Now 33% of normal since 7 Jun"
         or "Now 2.4× normal since 27 May"."""
    if evidence_row["flag"] == "zero_consumption":
        return f"No use for {int(evidence_row['strength'])} days in a row"
    times_normal = float(evidence_row["times_normal"])
    if times_normal < 1:
        text = f"Now {times_normal * 100:.0f}% of normal"
    else:
        text = f"Now {times_normal:.1f}× normal"
    change_date = evidence_row["change_date"]
    if change_date is not None:
        text = text + f" since {change_date.day} {change_date:%b}"
    return text


def build_review_table(evidence):
    """Makes the accounts-to-review table, ready for display.
    In: the (filtered) evidence table, already in priority order.
    Out: a table with Account, Type, Change, Normal, Recent, Evidence, Feeder, Ward and
         Category columns."""
    type_words = []
    evidence_words = []
    for consumer_id in evidence.index:
        evidence_row = evidence.loc[consumer_id]
        type_words.append(format_flag_choice(evidence_row["flag"]))
        evidence_words.append(short_evidence_text(evidence_row))

    review_table = pd.DataFrame({
        "Account": list(evidence.index),
        "Type": type_words,
        "Change kWh/day": list(evidence["change_kwh_per_day"]),
        "Change %": list(evidence["change_percent"]),
        "Normal kWh/day": list(evidence["normal_kwh_per_day"]),
        "Recent kWh/day": list(evidence["recent_kwh_per_day"]),
        "Evidence": evidence_words,
        "Feeder": list(evidence["feeder"]),
        "Ward": list(evidence["ward"]),
        "Category": list(evidence["category"]),
    })
    return review_table


def colour_type_cell(type_word):
    """Gives a Type cell its chip look.
    In: the type text, such as "▼ Sudden drop". Out: CSS text for that table cell."""
    for flag_type in insights.FLAG_NAMES:
        if type_word == format_flag_choice(flag_type):
            tint = FLAG_CHIP_TINTS[flag_type]
            return f"background-color: {tint}; color: #1f2328; font-weight: 600;"
    return ""


def colour_picked_row(table_row, picked_account):
    """Highlights the row of the account shown in the evidence panel.
    In: one table row and the picked account id. Out: one CSS text per cell."""
    styles = []
    for column_name in table_row.index:
        if table_row["Account"] == picked_account:
            styles.append(f"background-color: {PICKED_ROW_TINT}; font-weight: 700;")
        else:
            styles.append("")
    return styles


def style_review_table(review_table, picked_account):
    """Adds colours and number formats to the accounts table.
    In: the table and the picked account id. Out: a pandas Styler for st.dataframe."""
    styled_table = review_table.style
    styled_table = styled_table.apply(colour_picked_row, axis=1, picked_account=picked_account)
    styled_table = styled_table.map(colour_type_cell, subset=["Type"])
    return styled_table


def pick_account_from_table():
    """Runs when the user ticks a row in the accounts table: shows it in the panel.
    In: nothing (reads the table's selection from st.session_state). Out: nothing."""
    table_key = st.session_state["accounts_table_key"]
    picked_rows = st.session_state[table_key]["selection"]["rows"]
    if len(picked_rows) == 0:
        return
    shown_accounts = st.session_state["shown_accounts"]
    row_number = picked_rows[0]
    if row_number < len(shown_accounts):
        st.session_state["picked_account"] = shown_accounts[row_number]


def show_accounts_section(level, area, customers_in_area, evidence, segment_colours):
    """Shows the flag donut, the flag-type cards, the filterable and sortable accounts
    table, and the open account-details panel under it.
    In: the level, area, the customers of the area, the evidence table for the area
        and the segment colours. Out: nothing."""
    place = insights.describe_place(level, area)
    with st.container(key="card_accounts"):
        show_section_title(
            "Accounts to review",
            "Meters whose readings changed in a way worth checking. A flag is a reason to "
            "look, not proof of a problem.")
        with st.container(key="wrap_flag_overview"):
            donut_column, cards_column = st.columns([1, 2.4], gap="medium")
            with donut_column:
                show_card_title("Flagged accounts by type", "Count of each kind of flag")
                show_chart(charts.make_flag_donut(evidence), "flag_donut")
                show_html(charts.flag_donut_legend_html(evidence))
            with cards_column:
                show_html(charts.make_flag_cards_html(evidence))
                show_insight(insights.flag_donut_insight(evidence))

        filtered = filter_evidence(evidence)
        shown_accounts = list(filtered.index)
        st.session_state["shown_accounts"] = shown_accounts
        # Keep the panel on a listed account: the picked one if it is still listed,
        # otherwise the first (top) account in the current order.
        if st.session_state["picked_account"] not in shown_accounts:
            if len(shown_accounts) > 0:
                st.session_state["picked_account"] = shown_accounts[0]
            else:
                st.session_state["picked_account"] = None
        picked_account = st.session_state["picked_account"]

        # The table gets the full width so no column is squeezed; the details of the
        # ticked account are shown, open, straight under it.
        filter_column, sort_column, search_column = st.columns(
            [1.6, 1.6, 1], vertical_alignment="bottom")
        with filter_column:
            st.pills("Show flag types", options=list(insights.FLAG_NAMES.keys()),
                     selection_mode="multi", format_func=format_flag_choice,
                     key="flag_filter", width="stretch")
        with sort_column:
            st.segmented_control("Sort by", options=list(SORT_CHOICES.keys()),
                                 format_func=format_sort_choice, key="account_sort",
                                 required=True, width="stretch")
        with search_column:
            st.text_input("Find account", key="account_search", placeholder="e.g. C00041")
        st.caption(f"Showing {len(filtered)} of {len(evidence)} flagged accounts, largest first. "
                   "Tick a row to show its details below; click a column name to re-sort.")
        show_review_table(filtered, picked_account, area)
        show_insight(insights.accounts_insight(filtered, len(customers_in_area), place))
        show_account_panel(filtered, picked_account, segment_colours)


def show_review_table(filtered, picked_account, area):
    """Shows the accounts table with the picked account ticked and highlighted.
    In: the filtered evidence table, the picked account id and the area. Out: nothing."""
    review_table = build_review_table(filtered)
    styled_table = style_review_table(review_table, picked_account)

    # A new key whenever the list or the picked account changes makes the table
    # redraw with the right row ticked.
    shown_accounts = list(filtered.index)
    types_text = "-".join(st.session_state["flag_filter"])
    table_key = (f"accounts_{area}_{types_text}_{st.session_state['account_search']}_"
                 f"{st.session_state['account_sort']}_{picked_account}")
    st.session_state["accounts_table_key"] = table_key
    default_rows = []
    if picked_account in shown_accounts:
        default_rows.append(shown_accounts.index(picked_account))

    st.dataframe(
        styled_table,
        hide_index=True,
        height=420,
        key=table_key,
        on_select=pick_account_from_table,
        selection_mode="single-row",
        selection_default={"selection": {"rows": default_rows}},
        # Widths in pixels. The table now has the full section width, so Evidence and
        # Category get enough room to be read without cutting off.
        row_height=36,
        column_config={
            "Account": st.column_config.TextColumn("Account", width=96, pinned=True),
            "Type": st.column_config.TextColumn("Type", width=150),
            "Change kWh/day": st.column_config.NumberColumn(
                "Change (kWh/day)", width=130, format="%+.1f",
                help="Recent typical day minus normal typical day (medians), in kWh a day"),
            "Change %": st.column_config.NumberColumn(
                "Change %", width=96, format="%+.0f%%",
                help="Change against the account's own normal day"),
            "Normal kWh/day": st.column_config.NumberColumn(
                "Normal (kWh/day)", width=130, format="%.1f",
                help="Typical (median) day in the first 28 days"),
            "Recent kWh/day": st.column_config.NumberColumn(
                "Recent (kWh/day)", width=130, format="%.1f",
                help="Typical (median) day in the last 14 days"),
            "Evidence": st.column_config.TextColumn("Evidence", width=300),
            "Feeder": st.column_config.TextColumn("Feeder", width=80),
            "Ward": st.column_config.TextColumn("Ward", width=80),
            "Category": st.column_config.TextColumn("Category", width=130),
        },
    )


def describe_account_choice(consumer_id):
    """Builds the text shown for one account in the panel's selector.
    In: a consumer_id. Out: text such as "C00041 · ▼ Sudden drop · F10 / W03"."""
    flags = data.load_flags()
    flag_row = flags.loc[consumer_id]
    flag_text = format_flag_choice(flag_row["flag"])
    return f"{consumer_id} · {flag_text} · {flag_row['feeder']} / {flag_row['ward']}"


def account_header_html(consumer_id, evidence_row, account_row):
    """Builds the top of the evidence panel: id, type chip and the account's details.
    In: the account id, its evidence row and its customers row. Out: HTML text."""
    flag_type = evidence_row["flag"]
    colour = charts.FLAG_COLOURS[flag_type]
    chip = (f'<span class="type-chip" style="border-color:{colour}">'
            f'<span style="color:{colour}">{charts.FLAG_SYMBOLS[flag_type]}</span> '
            f"{insights.FLAG_NAMES[flag_type]}</span>")
    facts = (f"{account_row['category']} · tariff {account_row['tariff_slab']} · "
             f"{account_row['discom']} · feeder {account_row['feeder']} · ward "
             f"{account_row['ward']} · segment: {account_row['segment_label']}")
    return (f'<div><span class="account-id">{html.escape(consumer_id)}</span>{chip}</div>'
            f'<div class="account-facts">{html.escape(facts)}</div>')


def stat_html(label, value, note, tooltip=""):
    """Builds one small evidence box.
    In: the label, the value, a short note, and optional detail shown on hover.
    Out: HTML text."""
    value_html = html.escape(value)
    if tooltip != "":
        value_html = charts.tooltip_html(value, tooltip)
    return (f'<div class="stat"><div class="stat-label">{html.escape(label)}</div>'
            f'<div class="stat-value">{value_html}</div>'
            f'<div class="stat-note">{html.escape(note)}</div></div>')


def peer_group_name(account_row):
    """Names the group an account is ranked in.
    In: the account's customers row. Out: its peer group (category or behaviour group)."""
    if "peer_group" in account_row.index:
        return str(account_row["peer_group"])
    return str(account_row["category"])


def stat_grid_html(evidence_row, account_row, period_dates):
    """Builds the grid of evidence numbers for one account.
    In: its evidence row, its customers row and the comparison period dates.
    Out: HTML text with six small boxes. Each box names its period and, for
         comparisons, the group it is compared with and how many are in that group."""
    normal_period = format_period(period_dates["normal_start"], period_dates["normal_end"])
    recent_period = format_period(period_dates["recent_start"], period_dates["recent_end"])
    change = float(evidence_row["change_kwh_per_day"])
    normal_level = float(evidence_row["normal_kwh_per_day"])
    change_percent = 0
    if normal_level > 0:
        change_percent = change / normal_level * 100

    boxes = [
        stat_html("Normal day", f"{insights.format_kwh(normal_level)} kWh",
                  f"typical (median) day, {normal_period}"),
        stat_html("Recent day", f"{insights.format_kwh(evidence_row['recent_kwh_per_day'])} kWh",
                  f"typical (median) day, {recent_period}"),
        stat_html("Change per day", f"{insights.format_signed_kwh(change)} kWh",
                  f"{change_percent:+.0f}% against its normal day"),
    ]

    change_date = evidence_row["change_date"]
    segment_label = account_row["segment_label"]
    if evidence_row["flag"] == "zero_consumption":
        boxes.append(stat_html("Zero days in a row", f"{int(evidence_row['strength'])} days",
                               f"since {insights.format_date(change_date)}; flagged from "
                               f"{data.zero_days_limit()} days"))
        boxes.append(stat_html("Similar customers", "Not compared",
                               "zero-usage meters are flagged on their own readings"))
    else:
        peer_count = data.get_peer_group_size(segment_label)
        deviation = round(float(evidence_row["strength"]))
        tip = (f"Score {deviation} (flagged from {data.peer_deviation_limit()}): its change is about "
               f"{deviation} times the usual spread of changes among the {peer_count} customers "
               "in its group.")
        boxes.append(stat_html("Vs similar customers", "Far outside",
                               f"what the {peer_count} {segment_label} customers did",
                               tooltip=tip))
        began_text = "not estimated"
        if change_date is not None:
            began_text = "about " + insights.format_date(change_date)
        boxes.append(stat_html("Change began", began_text, "estimated from the daily readings"))

    position, group_size = data.get_usage_position(account_row)
    boxes.append(stat_html("Usage rank in category", f"{position} of {group_size}",
                           f"{peer_group_name(account_row)} customers by average daily use "
                           f"over all {data.days_in_data()} days (1 = highest)"))
    return '<div class="stat-grid">' + "".join(boxes) + "</div>"


def show_account_panel(filtered, picked_account, segment_colours):
    """Shows everything needed to understand why one account was flagged, open by
    default under the table (the top account until another row is ticked).
    In: the filtered evidence table, the picked account id and the segment colours.
    Out: nothing."""
    if picked_account is None:
        st.caption("No account matches the current filters, so there are no details to show.")
        return

    with st.container(key="panel_account_details", border=True):
        title_column, picker_column = st.columns([2, 1], vertical_alignment="bottom")
        with title_column:
            show_card_title("Account details",
                            "Why this account was flagged: its daily use, its normal and "
                            "recent level, and its daily pattern against its group.")
        with picker_column:
            st.selectbox("Account shown", options=list(filtered.index),
                         format_func=describe_account_choice, key="picked_account")
        consumer_id = st.session_state["picked_account"]
        evidence_row = filtered.loc[consumer_id]
        customers = data.load_customers()
        account_row = customers.loc[consumer_id]
        segment_label = account_row["segment_label"]
        group_fingerprints = data.load_group_fingerprints()
        segment_row = group_fingerprints.loc[segment_label]
        period_dates = data.get_period_dates()

        show_html(account_header_html(consumer_id, evidence_row, account_row))
        show_html(stat_grid_html(evidence_row, account_row, period_dates))

        # Both charts are always visible, side by side (stacked on narrow screens).
        with st.container(key="wrap_account_charts"):
            daily_column, pattern_column = st.columns([1.5, 1], gap="large")
            with daily_column:
                show_card_title("Daily use",
                                "Dashed lines: the typical (median) day of the first "
                                f"{data.normal_period_days()} and last {data.recent_period_days()} "
                                "days. Dotted line: when the change began.")
                daily_values = data.get_account_daily(consumer_id)
                figure = charts.make_account_daily_chart(
                    daily_values,
                    float(evidence_row["normal_kwh_per_day"]),
                    float(evidence_row["recent_kwh_per_day"]),
                    evidence_row["change_date"],
                    evidence_row["flag"],
                    period_dates,
                )
                show_chart(figure, "account_daily")
            with pattern_column:
                show_card_title("24-hour pattern",
                                "Share of the day's use in each hour, against its group's average")
                colour = segment_colours.get(segment_label, charts.SPARE_COLOUR)
                figure = charts.make_account_fingerprint_chart(
                    consumer_id, account_row, segment_row, colour)
                show_chart(figure, "account_fingerprint")
                show_html(charts.account_fingerprint_legend_html(consumer_id, segment_label,
                                                                 colour))
                st.caption(insights.account_pattern_note(account_row, segment_row))

        # The stored detection note, in full: the original "why" for this account.
        reason_text = html.escape(evidence_row["reason"])
        missing_days = int(evidence_row["missing_days"])
        if missing_days > 0:
            reason_text = reason_text + (
                f" <i>({missing_days} days have too few readings; they are left out and "
                "shown as gaps, not counted as zero.)</i>")
        show_html(f'<div class="reason-box"><span class="reason-label">Detection note: '
                  f"</span>{reason_text}</div>")
        show_insight(insights.account_summary(consumer_id, evidence_row, segment_label))

        advice_messages = data.get_account_advice(consumer_id)
        if len(advice_messages) > 0:
            show_card_title("Advice ready for this customer", "")
        for advice_type, message in advice_messages:
            type_name = ADVICE_NAMES.get(advice_type, advice_type)
            show_html(f'<div class="advice-item"><b>{html.escape(type_name.capitalize())}:</b> '
                      f"{html.escape(message)}</div>")


# ---------------------------------------------------------------------------
# 5. Customer segments
# ---------------------------------------------------------------------------
def short_segment_name(segment_label):
    """Shortens a segment name for the highlight buttons, so they fit in one row.
    In: text such as "night-peak (pumping/off-peak)". Out: text such as "night-peak"."""
    bracket_position = segment_label.find(" (")
    if bracket_position == -1:
        return segment_label
    return segment_label[:bracket_position]


def show_segment_section(customers_in_area, flags_in_area, advice_in_area,
                         segment_fingerprints, segment_colours, summary, place):
    """Shows the customer mix (donut), who uses the electricity (bars) and when in the
    day (24-hour pattern).
    In: the filtered tables, the segment fingerprints and colours, the load summary
        and the area name in words. Out: nothing."""
    segment_table = data.summarise_segments(customers_in_area, flags_in_area)
    with st.container(key="card_segments"):
        show_section_title(
            "Customer groups",
            "Customers are grouped by the shape of their typical day. Compare how big each "
            "group is with how much electricity it uses, and when in the day it uses it.")
        with st.container(key="wrap_segments"):
            donut_column, bars_column = st.columns([1, 1.5], gap="medium")
            with donut_column:
                show_card_title("Customer mix by group", f"Number of customers in {place}")
                show_chart(charts.make_group_donut(segment_table, segment_colours), "group_donut")
                show_html(charts.group_donut_legend_html(segment_table, segment_colours))
                show_insight(insights.group_mix_insight(segment_table))
            with bars_column:
                show_card_title("Size versus electricity use",
                                f"Share of customers and share of daily electricity in {place}")
                figure = charts.make_segment_bars(segment_table, segment_colours)
                show_chart(figure, "segment_bars")
                show_html(charts.segment_bars_legend_html())
                show_insight(insights.segment_insight(segment_table, place))

        show_card_title(
            "Typical day by group",
            "Each line shows how a typical customer spreads one day's electricity over "
            f"24 hours (the 24 values add up to 100%). Shaded: {insights.evening_window_text()}.")
        present_segments = sorted(segment_fingerprints.index)
        st.pills("Highlight groups (click to turn a line on or off)",
                 options=present_segments, selection_mode="multi",
                 format_func=short_segment_name, key="highlight_segments",
                 width="stretch")
        highlighted = []
        for segment_label in st.session_state["highlight_segments"]:
            if segment_label in present_segments:
                highlighted.append(segment_label)
        # Nothing picked means "show every group", so the chart is never empty.
        if len(highlighted) == 0:
            highlighted = present_segments
        figure = charts.make_fingerprint_lines(segment_fingerprints, segment_colours,
                                               highlighted)
        show_chart(figure, "fingerprint_lines")
        show_html(charts.fingerprint_legend_html(segment_fingerprints, segment_colours,
                                                 highlighted))
        show_insight(insights.pattern_insight(segment_fingerprints, customers_in_area,
                                              advice_in_area, summary))


# ---------------------------------------------------------------------------
# 6. "How it was built" tab
# ---------------------------------------------------------------------------
def show_cleaning_examples(examples, prefix):
    """Shows one before/after chart per example meter, side by side.
    In: the pipeline_cleaning_example table (may be empty) and a prefix that keeps the
        element keys unique (the report can be drawn in two tabs). Out: nothing."""
    if examples is None or len(examples) == 0:
        st.caption("This run had no gaps to show as examples.")
        return
    example_keys = examples[["consumer_id", "example_type"]]
    example_keys = example_keys.drop_duplicates()
    with st.container(key=f"wrap_{prefix}_cleaning_examples"):
        example_columns = st.columns(len(example_keys), gap="medium")
        for position in range(len(example_keys)):
            consumer_id = example_keys.iloc[position]["consumer_id"]
            example_type = example_keys.iloc[position]["example_type"]
            is_this_example = (examples["consumer_id"] == consumer_id) & (
                examples["example_type"] == example_type)
            example_rows = examples[is_this_example]
            filled_count = int(example_rows["was_filled"].sum())
            is_empty_after = example_rows["kwh_after"].isna()
            empty_count = int(is_empty_after.sum())
            with example_columns[position]:
                show_card_title(f"Example: {example_type}",
                                f"Meter {consumer_id}, a 3-day zoom around the gap")
                show_chart(charts.make_cleaning_example_chart(example_rows),
                           f"{prefix}_cleaning_example_{position}")
                show_html(charts.cleaning_legend_html(filled_count > 0))
                if example_type == "short gap filled":
                    filled_text = insights.count_words(filled_count, "missing reading was",
                                                       "missing readings were")
                    st.caption(f"{filled_text} filled with a straight line.")
                else:
                    empty_text = insights.count_words(empty_count, "reading stays", "readings stay")
                    st.caption(f"{empty_text} empty: the gap is too long to fill safely, and "
                               "empty is never treated as zero.")


def show_build_tab(prefix):
    """Shows how the results were made: the pipeline steps, cleaning, how the number of
    groups was chosen, the hand-picked rules, and (synthetic data only) the accuracy check.
    In: a prefix for the element keys ("build" in its own tab, "upload" on the upload
        page), so the same report can appear twice on the page. Out: nothing."""
    flow = data.load_optional_table("pipeline_flow")
    if flow is None:
        st.info("This run did not save its \"How it was built\" tables. Run "
                "`python run_pipeline.py` again to create them.")
        return
    cleaning = data.load_optional_table("pipeline_cleaning")
    examples = data.load_optional_table("pipeline_cleaning_example")
    silhouette = data.load_optional_table("pipeline_silhouette")
    settings_table = data.load_optional_table("pipeline_settings")
    by_problem = data.load_optional_table("evaluation_by_problem")
    evaluation_summary = data.load_optional_table("evaluation_summary")
    st.caption("This tab describes the whole run; the area filter above does not apply here.")

    with st.container(key=f"card_{prefix}_build_flow"):
        show_section_title("From readings to results",
                           "The six steps of the pipeline, with the headline count of each.")
        show_html(charts.make_flow_strip_html(flow))
        show_insight(insights.flow_insight(flow, cleaning))

    with st.container(key=f"card_{prefix}_build_cleaning"):
        show_section_title("Cleaning",
                           "What was done to the raw readings before any analysis.")
        tiles = []
        for row_number in range(len(cleaning)):
            row = cleaning.iloc[row_number]
            tiles.append(stat_html(str(row["metric"]), f"{int(row['value']):,}", ""))
        show_html('<div class="tile-grid">' + "".join(tiles) + "</div>")
        show_cleaning_examples(examples, prefix)
        show_insight(insights.cleaning_insight(cleaning))

    with st.container(key=f"card_{prefix}_build_groups"):
        show_section_title("Choosing the number of groups",
                           "K-means was run with each group count; the silhouette score picks one.")
        with st.container(key=f"wrap_{prefix}_build_groups"):
            chart_column, insight_column = st.columns([1.2, 1], gap="large",
                                                      vertical_alignment="center")
            with chart_column:
                show_card_title("Silhouette by number of groups", "Higher = clearer groups")
                show_chart(charts.make_silhouette_chart(silhouette), f"{prefix}_silhouette_chart")
            with insight_column:
                show_insight(insights.silhouette_insight(silhouette))

    with st.container(key=f"card_{prefix}_build_rules"):
        show_section_title("Hand-picked rules used in this run",
                           "Every threshold, with what it means in plain words.")
        st.dataframe(
            settings_table,
            hide_index=True,
            row_height=34,
            column_config={
                "stage": st.column_config.TextColumn("Stage", width=130),
                "setting": st.column_config.TextColumn("Rule", width=220),
                "value": st.column_config.TextColumn("Value", width=190),
                "meaning": st.column_config.TextColumn("What it means", width=700),
            },
        )
        show_insight(insights.settings_insight(settings_table))

    # The accuracy check needs an answer key, which only synthetic data has.
    if by_problem is None or evaluation_summary is None:
        return
    with st.container(key=f"card_{prefix}_build_accuracy"):
        show_section_title("Accuracy check", "How many of the planted problems were found.")
        show_html('<div class="synthetic-label"><b>Only possible on synthetic data.</b> The '
                  "planted problems were large, so these numbers are higher than real data "
                  "would give.</div>")
        with st.container(key=f"wrap_{prefix}_build_accuracy"):
            chart_column, numbers_column = st.columns([1, 1], gap="large")
            with chart_column:
                show_card_title("Planted problems caught", "Per type of problem")
                show_chart(charts.make_accuracy_chart(by_problem), f"{prefix}_accuracy_chart")
                show_html(charts.accuracy_legend_html())
            with numbers_column:
                show_card_title("Other checks", "Against the answer key")
                tiles = []
                for row_number in range(len(evaluation_summary)):
                    row = evaluation_summary.iloc[row_number]
                    value = float(row["value"])
                    if value == round(value):
                        value_text = f"{value:.0f}"
                    else:
                        value_text = f"{value:.3f}"
                    tiles.append(stat_html(str(row["metric"]), value_text, str(row["meaning"])))
                show_html('<div class="tile-grid">' + "".join(tiles) + "</div>")
        show_insight(insights.accuracy_insight(by_problem, evaluation_summary))


# ---------------------------------------------------------------------------
# The page, top to bottom
# ---------------------------------------------------------------------------
def main():
    """Builds the whole page: the header, then two tabs. In: nothing. Out: nothing."""
    st.set_page_config(page_title=PAGE_TITLE, page_icon="⚡", layout="wide")
    add_page_style()
    set_starting_state()
    # Uploads are not kept between sessions: the first run of a new session removes
    # the upload folders that earlier sessions left behind.
    upload_page.remove_old_uploads_once()

    level, area = show_header()
    # The tabs keep their state under the key "main_tab", so the app itself can choose
    # which tab is open (it opens "Dashboard" right after an upload run).
    dashboard_tab, build_tab, upload_tab = st.tabs(
        [DASHBOARD_TAB, "How it was built", "Upload your data"],
        key="main_tab", on_change="rerun")

    with dashboard_tab:
        # Cut every table down to the selected area once, then share them with every
        # part of the page, so all cards, charts, insights and tables always agree.
        customers_in_area = data.filter_customers(level, area)
        flags_in_area = data.filter_flags(level, area)
        advice_in_area = data.filter_advice(customers_in_area)
        summary = data.summarise_area(level, area, customers_in_area)
        segment_fingerprints = data.get_segment_fingerprints(level, area, customers_in_area)
        evidence = data.get_flag_evidence(flags_in_area)
        place = insights.describe_place(level, area)

        # Colours are fixed from the full list of segments, so filtering never repaints them.
        group_fingerprints = data.load_group_fingerprints()
        all_segment_labels = list(group_fingerprints.index)
        segment_colours = charts.make_segment_colours(all_segment_labels)

        # A one-time note after an upload run, so it is clear what this tab now shows.
        if st.session_state.pop("just_uploaded", False):
            st.success("Your upload has been analysed. This dashboard now shows "
                       f"**{st.session_state.get('upload_name', 'your file')}**. The data-quality "
                       "report is on the 'Upload your data' tab; switch 'Dataset' at the top to "
                       "go back to the demo data.")
        show_filter_strip(level, area, customers_in_area)
        show_kpis(area, customers_in_area, flags_in_area, advice_in_area, summary)
        show_area_section(level, area)
        show_accounts_section(level, area, customers_in_area, evidence, segment_colours)
        show_segment_section(customers_in_area, flags_in_area, advice_in_area,
                             segment_fingerprints, segment_colours, summary, place)

    with build_tab:
        show_build_tab("build")

    with upload_tab:
        # The upload page shows the same "How it was built" report right after a run.
        upload_page.show_upload_tab(show_build_tab)

main()
