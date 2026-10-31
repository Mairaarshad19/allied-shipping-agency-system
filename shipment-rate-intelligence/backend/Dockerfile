FROM python:3.12-slim
ENV PIP_DEFAULT_TIMEOUT=200 PIP_RETRIES=10

WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt
COPY backend /app/backend

ENV PYTHONPATH=/app
