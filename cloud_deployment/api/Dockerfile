# Upload API image. Build from the PROJECT ROOT (see deploy/cloudbuild.yaml):
#   docker build -f cloud_deployment/api/Dockerfile .
FROM python:3.12-slim
WORKDIR /app
COPY cloud_deployment/api/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY cloud_deployment/shared/ ./
COPY cloud_deployment/api/main.py ./main.py
COPY cloud_deployment/api/static/ ./static/
# Cloud Run tells the container which port to listen on in $PORT (8080 by default).
CMD exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}
