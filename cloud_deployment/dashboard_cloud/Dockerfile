# Dashboard image (Cloud Run service). Build from the PROJECT ROOT:
#   docker build -f cloud_deployment/dashboard_cloud/Dockerfile .
# Before building, do the small changes in cloud_deployment/INTEGRATION.md.
FROM python:3.12-slim
WORKDIR /app
COPY cloud_deployment/dashboard_cloud/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ ./src/
COPY dashboard/ ./dashboard/
COPY .streamlit/ ./.streamlit/
COPY cloud_deployment/dashboard_cloud/cloud_results.py ./dashboard/cloud_results.py
# The demo results are shown when no ?job=... is given. Run "python run_pipeline.py"
# locally before building, so outputs/results/ exists.
COPY outputs/results/ ./outputs/results/
# Cloud Run sends traffic to $PORT. CORS/XSRF stay on (Streamlit's defaults).
CMD exec streamlit run dashboard/app.py --server.port ${PORT:-8080} --server.address 0.0.0.0 --server.headless true
