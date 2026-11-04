# Build from the FYP root: docker compose builds it with context "." so pipeline/ is included.
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/code:/code/backend
WORKDIR /code
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY pipeline pipeline
COPY backend backend
WORKDIR /code/backend
