# The app's container for Cloud Run. IT approves changes to this file.
#
# The base image is pinned to an exact fingerprint (@sha256:...), and every
# Python package is checked against the fingerprints in requirements.txt,
# so nothing can be swapped in underneath a build. Dependabot proposes
# updates to both.

# An app with a React front end (web/, from scripts/starter.py react) has it built
# first, and only what the build makes is kept: one script, one stylesheet and the
# font files. Node and the build tools never reach the app. Node comes from Debian's
# signed packages on the same pinned base; every npm package is checked against the
# fingerprints in web/package-lock.json, and none may run install scripts. Apps
# without web/ skip all of this.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS web
WORKDIR /src
COPY . .
RUN mkdir -p /out/dist /out/web \
 && if [ -f web/package.json ]; then \
      apt-get update && apt-get install -y --no-install-recommends nodejs npm && rm -rf /var/lib/apt/lists/* \
      && cd web && npm ci --ignore-scripts --no-audit --no-fund && npm run check && npm run build \
      && cp -R /src/app/static/dist/. /out/dist/ \
      && cp -R /src/web/src /src/web/package.json /src/web/package-lock.json /out/web/; \
    fi

FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --require-hashes --no-deps --only-binary=:all: -r requirements.txt
COPY platform/src ./platform/src
COPY app.yaml roles.yaml main.py ./
COPY app ./app
COPY --from=web /out/dist ./app/static/dist

# Tests run inside the build: if they fail, there is no image to deploy.
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --require-hashes --no-deps -r requirements-dev.txt
COPY tests ./tests
COPY --from=web /out/web ./web
COPY platform/tests ./platform/tests
RUN SIGN_IN=dev DEV_USER=test@example.org STORE=memory python -m pytest -q -p no:cacheprovider tests \
 && PYTHONPATH=platform/src python -m pytest -q -p no:cacheprovider platform/tests

FROM base AS app
RUN useradd --system --uid 10001 --no-create-home app
USER app
CMD exec gunicorn --bind ":${PORT:-8080}" --workers 1 --threads 8 --timeout 0 main:app
