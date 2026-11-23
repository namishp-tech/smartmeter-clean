# Smart Meter Consumption Analytics – Dashboard

The full set-up steps, the upload tab and the tests are in the main [README](../README.md).

A page for utility officials that shows the saved results of the smart-meter
analysis. It only **reads** the Parquet files in `outputs/results/`; it never
recomputes the analytics.

## Run it (Windows PowerShell, with a virtual environment)

Do every step in PowerShell, from the project folder (the folder that holds `src\`,
`dashboard\` and `outputs\`).

1. Go to the project folder:

   ```powershell
   cd E:\smartmeter-clean
   ```

2. Create the virtual environment (only the first time; skip if `.venv` already exists):

   ```powershell
   python -m venv .venv
   ```

3. Turn it on:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   Your prompt now starts with `(.venv)`. If PowerShell says running scripts is
   disabled, allow it for this window only, then run step 3 again:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```

4. Install the packages (only the first time):

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   pip install -r dashboard\requirements.txt
   ```

5. Make sure the saved results exist. `outputs\results\` must contain
   `customers.parquet`, `flags.parquet`, `advice.parquet`, `rollup_feeder.parquet`,
   `rollup_ward.parquet`, `daily_kwh.parquet` and `group_fingerprints.parquet`.
   If it is empty, create them once with:

   ```powershell
   python run_pipeline.py
   ```

6. Start the dashboard:

   ```powershell
   streamlit run dashboard/app.py
   ```

   A browser tab opens at <http://localhost:8501>. If it does not, open that
   address yourself.

7. To stop it, click the PowerShell window and press `Ctrl + C`.

Start it from the project folder: the light theme lives in `.streamlit\config.toml`
in that folder, and Streamlit only reads it from the folder you start in.

## Using the page

The page compares **recent use** (the last 14 days) with **normal use** (the first
28 days). The header shows the exact dates.

- **Group areas by**: Feeder level or Ward level. Feeders and wards are separate
  labels (a ward is not inside a feeder).
- **Area**: All areas, or one feeder / ward. You can also tick a row in the
  *Load by feeder* table to pick it. Every card, chart, insight and table follows
  this choice. The grey chips under the header show what is selected.
- **Reset filters** puts everything back to all areas, feeder level, all flag types.
- **How the comparison works** (under the title) explains the two periods, why the
  April baseline is a fair "before" picture, and which numbers are recorded and which
  are estimated.
- **Accounts to review**: filter by flag type or search for an account number. The
  table uses the full width; tick a row and its details open in the collapsible panel
  just under it: normal vs recent typical day, when the change began, how it compares
  with similar customers (with the group size), its rank in its category, the stored
  detection note, its daily use, its 24-hour pattern and any advice messages.
  The list is ordered by the size of the change in kWh a day, largest first.
- **Insight boxes** answer three questions: *What* happened, *Why it matters* and
  *What to check* next.
- Wards have only about 6 customers each, so their percentages swing easily. The
  counts are always shown next to them, and a note appears for areas with fewer
  than 10 customers.
- Days with no meter reading are shown as gaps and are never counted as zero use.

## Files

| File | What it does |
|------|--------------|
| `app.py` | Lays out the page from top to bottom. |
| `data.py` | Loads the saved tables (the only file that reads Parquet) and filters them to the selected area. |
| `charts.py` | One function per Plotly chart, plus the legends and flag-type cards. |
| `insights.py` | One function per "Insight" box (What / Why it matters / What to check), built from the data for the current filter. |
| `upload_page.py` | The "Upload your data" tab: templates, file checks, column mapping, advanced settings and the run. |
| `requirements.txt` | Extra packages: Streamlit and Plotly. |
