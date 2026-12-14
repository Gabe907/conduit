FROM python:3.12-slim

WORKDIR /app

# Keeps Python logs unbuffered so they show up immediately in `docker compose logs`
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ ./api/
COPY worker/ ./worker/
COPY shared/ ./shared/
COPY alembic/ ./alembic/
COPY alembic.ini .