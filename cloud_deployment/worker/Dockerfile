# Worker image (Cloud Run Job). Build from the PROJECT ROOT:
#   docker build -f cloud_deployment/worker/Dockerfile .
FROM python:3.12-slim
WORKDIR /app
COPY cloud_deployment/worker/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
# The project's own analysis code, unchanged.
COPY src/ ./src/
COPY cloud_deployment/shared/ ./
COPY cloud_deployment/worker/run_job.py ./run_job.py
CMD ["python", "run_job.py"]
