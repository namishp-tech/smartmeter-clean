# Connecting the dashboard to the cloud (do this when you deploy)

Nothing in `src/` or `dashboard/` has been changed yet. When you are ready to host, make the
small edits below. They only ADD a cloud path: run locally without the `RESULTS_BUCKET`
environment variable and the dashboard behaves exactly as today.

The worker uses `src/` **unchanged** (it calls `pipeline.run_all()` and `upload_check`), so
only the dashboard needs these edits.

---

## Step 1 - `dashboard/cloud_results.py`

Nothing to do by hand: `dashboard_cloud/Dockerfile` copies
`cloud_deployment/dashboard_cloud/cloud_results.py` into the image as
`dashboard/cloud_results.py`. (To try it locally, copy the file there yourself.)

## Step 2 - `dashboard/data.py`: read a job's results when the address has `?job=...`

Add `import os` at the top, next to the other imports.

Add this new function just ABOVE `def get_results_folder():`

```python
def get_cloud_job_folder():
    """Gives the results folder of an uploaded job when the dashboard runs in the cloud.
    In: nothing (reads ?job=<id> from the page address).
    Out: a local folder with that job's tables, or None (not in the cloud, no ?job=...,
         or no results for that id)."""
    if os.environ.get("RESULTS_BUCKET", "") == "":
        return None                       # running locally: no cloud jobs
    import cloud_results                  # only needed in the cloud
    job_id = cloud_results.job_id_from_address()
    if job_id is None:
        return None
    return cloud_results.job_results_folder(job_id)
```

Then make the FIRST lines inside `get_results_folder()` this:

```python
    cloud_folder = get_cloud_job_folder()
    if cloud_folder is not None:
        return cloud_folder
```

(the rest of the function stays as it is). Every part of the dashboard reads through
`get_results_folder()`, so all tabs now show the job.

## Step 3 - `dashboard/app.py`: say which job is shown, and point uploads to the upload page

**3a.** In `show_dataset_choice()`, add these lines at the very top of the function body:

```python
    if data.get_cloud_job_folder() is not None:
        st.caption("Showing your uploaded data. Remove ?job=... from the address to see the "
                   "demo data.")
        return
```

**3b.** In `main()`, just after `set_starting_state()`, add a clear message for an expired
or wrong link:

```python
    if st.query_params.get("job") is not None and data.get_cloud_job_folder() is None:
        st.error("No results were found for this link. Results are deleted after 7 days, "
                 "or the link may be incomplete. Please upload your data again.")
```

**3c.** On Cloud Run the in-app upload tab should NOT run the analysis itself (Cloud Run
limits each request to 32 MB, and the analysis needs more memory than the dashboard has).
Replace the body of the `with upload_tab:` block in `main()` with:

```python
    with upload_tab:
        upload_page_url = os.environ.get("UPLOAD_PAGE_URL", "")
        if upload_page_url != "":
            st.markdown("### Analyse your own smart-meter data")
            st.link_button("Open the upload page", upload_page_url)
            st.caption("Your files are processed in the cloud; you get a private link to "
                       "your own dashboard when the analysis finishes.")
        else:
            # Running locally: keep the in-app upload page.
            upload_page.show_upload_tab(show_build_tab)
```

and add `import os` at the top of `app.py`. Then give the dashboard the upload page address
(after the API is deployed):

```powershell
gcloud run services update meter-dashboard --region=asia-south1 `
    --update-env-vars="UPLOAD_PAGE_URL=https://meter-api-xxxxxxxx-el.a.run.app"
```

## Step 4 - check locally before building

```powershell
python run_pipeline.py
streamlit run dashboard/app.py
```

The dashboard must look exactly as before (there is no `RESULTS_BUCKET` locally). Then run
`.\cloud_deployment\deploy\deploy.ps1 -ProjectId your-project-id`.

## Keeping to the code style

The snippets above follow the project rules (one action per line, plain-words docstrings,
no lambdas or chained calls). Add the new functions to each file's call graph comment:

- `data.py`: `get_results_folder() -> get_cloud_job_folder() -> cloud_results.job_results_folder()`
- `app.py`: `main() -> data.get_cloud_job_folder()`; `show_dataset_choice() -> data.get_cloud_job_folder()`
