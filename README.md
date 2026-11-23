# Smart Meter Analytics (proof of concept)

A batch pipeline turns raw smart-meter interval readings into results (customer groups,
accounts to review, advice messages, feeder and ward summaries), and a Streamlit dashboard
shows them to utility officials. You can also upload your own readings in the dashboard.

> **Built and tested on synthetic data only.** There is no real utility data in this project.
> No result here says anything about accuracy on real meters. See [LIMITATIONS.md](LIMITATIONS.md).

Other documents: [ARCHITECTURE.md](ARCHITECTURE.md) (how the parts fit together),
[DEMO_SCRIPT.md](DEMO_SCRIPT.md) (a 5-minute walkthrough), [LIMITATIONS.md](LIMITATIONS.md).

---

## Set up and run (Windows PowerShell, with a virtual environment)

You need Python 3.10 or newer. Do every step in PowerShell.

1. Go to the project folder (the folder with `run_pipeline.py` in it):

   ```powershell
   cd E:\smartmeter-clean
   ```

2. Create the virtual environment (first time only; skip if `.venv` already exists):

   ```powershell
   python -m venv .venv
   ```

3. Turn it on:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   The prompt now starts with `(.venv)`. If PowerShell says running scripts is disabled,
   allow it for this window only and repeat step 3:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```

4. Install the packages (first time only):

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

5. Run the analysis on the demo data (makes the synthetic data the first time, then saves the
   results in `outputs\results\`; about 10-20 seconds):

   ```powershell
   python run_pipeline.py
   ```

   It ends with the **regression numbers**. On the demo data they must always be:

   ```text
   1,077,800 rows in; 1,077 duplicates merged; 2,125 gaps filled; 1,152 left empty
   k=5 chosen (silhouette 0.816)
   42 flagged accounts (16 zero usage, 14 drops, 12 jumps)
   87 advice messages
   feeder F08 +16.0%
   ```

6. Start the dashboard:

   ```powershell
   streamlit run dashboard/app.py
   ```

   A browser tab opens at <http://localhost:8501> (open it yourself if it does not).
   Start it from the project folder: the theme and upload size live in `.streamlit\config.toml`.

7. To stop the dashboard, click the PowerShell window and press `Ctrl + C`.

### Optional: run the upload tests

```powershell
python tests/make_test_files.py
python tests/run_checks.py
```

The first command builds test uploads from the demo data in `tests\files\` (hourly,
15-minute, other column names, no consumers file, and five invalid files). The second runs
each one through the same checks and analysis as the upload page and prints PASS or FAIL.

### Optional: chart of the customer groups

```powershell
python show_segments.py
```

---

## The dashboard

| Tab | What it shows |
|-----|---------------|
| **Dashboard** | KPI cards, load by feeder or ward (with and without flagged accounts), accounts to review with an open drill-down, customer groups and their typical day. Every chart has a *What / Why it matters / What to check* box. |
| **How it was built** | The six pipeline steps with counts, what cleaning did (with before/after examples), how the number of groups was chosen, the hand-picked rules, and (demo only) the accuracy check against the synthetic answer key. |
| **Upload your data** | Run the same analysis on your own CSV (long format). Templates and a format guide are on the page. Uploads stay on this computer and are deleted after the run. |

The **Dataset** selector at the top switches every tab between the demo data and your upload.

---

## Files

```text
run_pipeline.py          thin script: runs src/pipeline.run_all() on the demo data
show_segments.py         optional matplotlib chart of the groups
src/
  config.py              every setting, plus default_settings() (one dictionary)
  pipeline.py            run_all(): the whole analysis as one reusable function
  synth.py               makes the synthetic demo data + its secret answer key
  ingest.py              cleaning (interval worked out from the data)
  features.py            24-number fingerprint + summary numbers per customer
  segment.py             K-means grouping + rule-based group names
  anomaly.py             zero-usage and sudden jump/drop detection
  ranking.py             high-energy customers within their peer group
  advisory.py            advice messages
  rollup.py              feeder / ward summaries (with and without flagged accounts)
  reporting.py           the "How it was built" tables
  evaluate.py            accuracy check against the answer key (synthetic data only)
  storage.py             save / load result tables in a given folder
  upload_check.py        checks for uploaded files, column guessing, templates
dashboard/
  app.py                 page layout (three tabs)
  data.py                reads the selected dataset (the only dashboard file that reads Parquet)
  charts.py              one function per chart
  insights.py            one function per insight text
  upload_page.py         the "Upload your data" tab
tests/
  make_test_files.py     builds test uploads from the demo data
  run_checks.py          runs them and prints PASS / FAIL
outputs/results/         demo results (Parquet + run_info.json)
outputs/uploads/<id>/    results of one browser session's upload (removed later)
```
