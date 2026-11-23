# Architecture

Two separate parts:

1. A **batch pipeline** (`src/pipeline.py`, started by `run_pipeline.py`) does all the heavy
   work once and saves result tables (Parquet files) in an output folder.
2. A **dashboard** (`dashboard/`) only **reads** those tables, so it opens instantly and never
   recomputes the analysis.

An **upload** enters through the dashboard's "Upload your data" tab: the file is checked
(`src/upload_check.py`), then the *same* pipeline function `run_all()` runs on it and writes to
a separate folder for that browser session. The dashboard's Dataset selector then reads that
folder instead of the demo folder.

```mermaid
flowchart LR
    subgraph BATCH["Batch pipeline (src/)"]
        direction TB
        RAW["Readings CSV<br/>consumer_id, timestamp, kwh"] --> INGEST["ingest.py<br/>clean, infer interval,<br/>fill short gaps"]
        CONS["Consumers CSV (optional)<br/>category, feeder, ward"] --> RUN
        INGEST --> FEAT["features.py<br/>24-hour fingerprint"]
        FEAT --> SEG["segment.py<br/>K-means groups + names"]
        SEG --> ANOM["anomaly.py<br/>zero usage, jumps, drops"]
        SEG --> RANK["ranking.py<br/>high-energy within peers"]
        ANOM --> ADV["advisory.py<br/>advice messages"]
        RANK --> ADV
        ANOM --> ROLL["rollup.py<br/>feeder / ward summaries<br/>(with and without flagged)"]
        ROLL --> RUN
        ADV --> RUN["pipeline.run_all()<br/>+ reporting.py<br/>+ evaluate.py (answer key only)"]
        RUN --> STORE["storage.py<br/>save tables to a folder"]
    end

    STORE --> DEMO[("outputs/results/<br/>demo results")]
    STORE --> UPRES[("outputs/uploads/&lt;id&gt;/results/<br/>one session's upload")]

    subgraph DASH["Dashboard (dashboard/) - reads only"]
        direction TB
        SELECT{"Dataset selector<br/>Demo data / My upload"} --> DATA["data.py<br/>reads the chosen folder"]
        DATA --> APP["app.py<br/>Dashboard tab<br/>How it was built tab"]
        CHARTS["charts.py"] --> APP
        INS["insights.py"] --> APP
        UPLOAD["upload_page.py<br/>Upload your data tab"]
    end

    DEMO --> SELECT
    UPRES --> SELECT

    USER(["Official's CSV file"]) --> UPLOAD
    UPLOAD -->|"upload_check.py:<br/>long format? columns?<br/>15/30/60 min? 42+ days?<br/>20+ customers?"| RUN
    SCRIPT(["python run_pipeline.py<br/>(demo data + answer key)"]) --> RUN
```

## What crosses the line between the two parts

Only files. The pipeline writes, the dashboard reads:

| File | Made by | Read by |
|------|---------|---------|
| `customers`, `flags`, `advice`, `daily_kwh`, `group_fingerprints` | pipeline steps 2-6 | Dashboard tab |
| `rollup_feeder`, `rollup_ward` (only with a consumers file) | rollup.py | Dashboard tab, area views |
| `pipeline_cleaning`, `pipeline_cleaning_example`, `pipeline_silhouette`, `pipeline_flow`, `pipeline_settings` | reporting.py / ingest.py | How it was built tab |
| `evaluation_by_problem`, `evaluation_summary` (only with an answer key) | evaluate.py / reporting.py | Accuracy section |
| `run_info.json` | pipeline.py | data.py (the settings used, the reading interval, which views exist) |

## Settings

All thresholds live in `src/config.py` and are gathered by `config.default_settings()`. The
pipeline receives a settings dictionary (the defaults, or the upload page's "Advanced
settings"), and saves the settings it used in `run_info.json`, so the dashboard always
describes the run on screen with the right numbers.

## Privacy path for uploads

1. The browser sends the CSV to the Streamlit process on this computer (it stays in memory).
2. The checked rows are written to `outputs/uploads/<random id>/` only for the run, and
   **deleted as soon as the run ends**.
3. Results stay in that folder for the session; folders older than 10 minutes are removed when
   a new browser session starts. Nothing leaves the computer.
