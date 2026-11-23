# Cloud architecture (Google Cloud)

Three small parts, each on **Cloud Run**, plus Google-managed storage:

| Part | Google Cloud service | What it does | Code |
|------|----------------------|--------------|------|
| Upload API + upload page | Cloud Run **service** `meter-api` | Creates a job, hands out upload links, starts the worker, reports progress | `api/main.py`, `api/static/upload.html`, `shared/` |
| Worker | Cloud Run **job** `meter-worker` | Checks + cleans the file and runs the existing `pipeline.run_all()`; saves results; deletes the raw upload | `worker/run_job.py` + the project's `src/` |
| Dashboard | Cloud Run **service** `meter-dashboard` | The existing Streamlit dashboard; `?job=<id>` shows that job | `dashboard/` + `dashboard_cloud/cloud_results.py` |
| Raw uploads | Cloud Storage bucket `<project>-meter-uploads` | Holds a file only until the worker has read it (lifecycle backstop: 1 day) | |
| Results | Cloud Storage bucket `<project>-meter-results` | `jobs/<job_id>/*.parquet` + `run_info.json` (deleted after 7 days) | |
| Job status | Firestore collection `jobs` | status, progress log, errors, warnings, summary | |
| Images | Artifact Registry `meter-images` | The three container images | `deploy/cloudbuild.yaml` |

```mermaid
sequenceDiagram
    autonumber
    actor U as User's browser
    participant API as meter-api (Cloud Run service)
    participant UP as Uploads bucket
    participant FS as Firestore (jobs)
    participant W as meter-worker (Cloud Run job)
    participant RES as Results bucket
    participant D as meter-dashboard (Cloud Run service)

    U->>API: GET /  (upload page)
    U->>API: POST /api/jobs
    API->>FS: create job (waiting_for_files)
    API-->>U: job_id + signed upload link(s), valid 15 min
    U->>UP: PUT readings.csv (+ consumers.csv) directly
    U->>API: POST /api/jobs/{id}/start (optional column names)
    API->>UP: file there? size OK?
    API->>FS: status = queued
    API->>W: run job with JOB_ID=id
    loop every 3 s
        U->>API: GET /api/jobs/{id}
        API->>FS: read status + log
        API-->>U: progress messages
    end
    W->>UP: download file
    W->>W: upload_check (format, interval, days, customers) then pipeline.run_all()
    W->>FS: progress messages, then done + summary (or failed + reason)
    W->>RES: jobs/{id}/*.parquet + run_info.json
    W->>UP: DELETE the raw upload (always, even on failure)
    API-->>U: "Open your dashboard" -> https://dashboard/?job={id}
    U->>D: GET /?job={id}
    D->>RES: copy jobs/{id}/ to the container (once per hour)
    D-->>U: the full dashboard for the user's data
```

## Why it is split this way

- **Files go straight to Cloud Storage.** Cloud Run limits a request to 32 MB; a 5-million-row
  CSV is about 250 MB. Signed upload links let the browser send the file directly to the
  bucket, so neither the API nor the dashboard ever receives the big file.
- **The analysis runs in a Cloud Run Job,** not in the API or dashboard: it can take minutes
  and several GB of memory. A job gets its own machine (8 GB, 4 CPUs here), runs once and
  stops, so you pay only while it works.
- **The dashboard stays read-only,** exactly like the local design: it never recomputes; it
  reads one job's tables.
- **The project code is reused unchanged:** the worker calls `src/upload_check.py` and
  `src/pipeline.py`, the same functions the local upload page uses, so local and cloud
  results are identical for the same file.

## Privacy and security choices

- Region `asia-south1` (Mumbai) keeps data in India. Change `-Region` if you need another.
- Buckets have public access prevention and uniform access; no file is ever public.
- Raw uploads are deleted by the worker as soon as it has read them (in a `finally` block, so
  also on failure), with a 1-day lifecycle rule as a backstop. Results are deleted after 7 days.
- Each part has its own service account with only the rights it needs (see `deploy/deploy.ps1`);
  no key files or passwords exist.
- Job ids are 32 random hex characters; the dashboard refuses anything else. **Anyone with a
  job link can see that job**, so links must be kept private. For real utility data, put the
  services behind sign-in (see README, "Before real users").
