# The app's container for Cloud Run. IT approves changes to this file.
#
# The base image is pinned to an exact fingerprint (@sha256:...), and every
# Python package is checked against the fingerprints in requirements.txt,
# so nothing can be swapped in underneath a build. Dependabot proposes
# updates to both.

FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --require-hashes --no-deps --only-binary=:all: -r requirements.txt
COPY platform/src ./platform/src
COPY app.yaml roles.yaml main.py ./
COPY app ./app

# Tests run inside the build: if they fail, there is no image to deploy.
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --require-hashes --no-deps -r requirements-dev.txt
COPY tests ./tests
COPY platform/tests ./platform/tests
RUN SIGN_IN=dev DEV_USER=test@example.org STORE=memory python -m pytest -q -p no:cacheprovider tests \
 && PYTHONPATH=platform/src python -m pytest -q -p no:cacheprovider platform/tests

FROM base AS app
RUN useradd --system --uid 10001 --no-create-home app
USER app
CMD exec gunicorn --bind ":${PORT:-8080}" --workers 1 --threads 8 --timeout 0 main:app
