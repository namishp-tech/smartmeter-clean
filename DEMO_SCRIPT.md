# 5-minute demo script

Before the demo: run `python run_pipeline.py` once, then `streamlit run dashboard/app.py`,
and have `tests\files\hourly.csv` ready (from `python tests/make_test_files.py`).
Open the browser at <http://localhost:8501>, full screen.

---

## 0:00 - 0:30  The problem and the honest caveat

**Click:** nothing yet (the Dashboard tab is open).

**Say:** "Utilities now get a reading from every smart meter every 30 minutes. That is far too
much to look at by hand. This tool turns those readings into three things an official can act
on: which accounts need a check, which areas are changing, and which customers could use
advice. One caveat first: there is no public smart-meter data for this region, so everything
you see runs on **synthetic data** that we generated with known problems planted in it."

## 0:30 - 1:15  The headline numbers

**Click:** point at the four KPI cards.

**Say:** "250 customers. 42 accounts to review: 16 with no usage, 14 sudden drops, 12 sudden
jumps. 87 advice messages ready to send. Overall load is down 5.6% comparing the last two
weeks with the first four; **without the flagged accounts it is down 3.1%**, so part of the
change comes from a few unusual meters, not from everyone."

**Click:** *How the comparison works* (under the title).

**Say:** "Every comparison is daily averages: the first 28 days against the last 14, both full
weeks, and the baseline ends before any flagged change began."

## 1:15 - 2:00  Which areas need attention

**Click:** the **Load by feeder** section; hover the top bar (F08).

**Say:** "Feeder F08 has the biggest rise, plus 16 percent. But look at the *Excl. flagged*
column: without its five flagged accounts it is actually **down 2.5%**. So F08 does not need
new capacity; it needs those five accounts checked."

**Click:** tick the **F08** row in the table.

**Say:** "Ticking a row filters the whole page to that feeder."

**Click:** *Reset filters*.

## 2:00 - 3:15  Why a specific account was flagged

**Click:** scroll to **Accounts to review**; point at the donut and the three cards.

**Say:** "Each flag type is explained in plain words. Zero usage and drops mean less recorded
energy, which may be a vacancy, a faulty meter or a possible bypass; jumps mean extra load.
We never say 'theft': a flag is a reason to check, not proof."

**Click:** *Sort by* -> **Percent change**, then back to **Change in kWh a day**.

**Say:** "The list starts with the biggest effect on the network. The top account, C00041, is
open below."

**Click:** scroll to **Account details**; hover *Far outside* in the "Vs similar customers" box.

**Say:** "Its typical day fell to about a third of its normal level around 7 June: the dotted
line. Similar customers did not change like this; the score behind 'far outside' is in the
tooltip. On the right, its daily pattern against its group's average."

## 3:15 - 4:00  How it was built

**Click:** the **How it was built** tab.

**Say:** "This is the audit trail: 1,077,800 readings, 1,077 duplicates merged, 2,125 short gaps
filled, 1,152 readings left empty because the gap was too long. A missing reading is never
treated as zero. K-means tried 3 to 6 groups and chose 5 by the silhouette score. Every
hand-picked rule is listed in plain words."

**Click:** scroll to **Accuracy check**.

**Say:** "Because we planted the problems, we can check: all 42 were caught. But read the
yellow label: the planted problems were large, so real data would score lower."

## 4:00 - 5:00  Your own data

**Click:** the **Upload your data** tab.

**Say:** "An official can run the same analysis on their own readings. Files stay on this
computer and are deleted after the run."

**Click:** upload `tests\files\hourly.csv`; show the preview and the guessed columns; click
**Check the files and run the analysis**.

**Say:** "It works out that these are hourly readings, checks there are enough days and
customers, and reports each step. Without a consumers file it still works; it just says the
feeder and ward views are unavailable."

**Click:** after the run, point at the **Dataset: My upload** selector and the report.

**Say:** "The whole dashboard now shows the upload. Next steps would be real, anonymised data
from a pilot feeder, and checking the thresholds against cases a field team has confirmed."
