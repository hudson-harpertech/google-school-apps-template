# The app's container for Cloud Run. IT approves changes to this file.
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

COPY platform ./platform
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app.yaml roles.yaml main.py ./
COPY app ./app

RUN useradd --system --uid 10001 app
USER app

CMD exec gunicorn --bind ":${PORT:-8080}" --workers 1 --threads 8 --timeout 0 main:app
