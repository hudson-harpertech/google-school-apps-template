"""Entry point for Cloud Run (gunicorn main:app) and local runs (flask --app main run)."""

from app import create_app

app = create_app()
