# Working in this repo

This repo holds the shared pieces school apps are built on: the sign-in and
roles library (`platform/`), and soon the template app and setup script.
Schools trust it with student data, so security changes get extra care.

## How changes ship

- Work on a branch and open a pull request. Never push to `main`.
- Run the tests before opening the PR: `cd platform && python -m pytest -q`.
- You have no Google Cloud access, by design. Anything that must run in a
  school's cloud project is written as a script for a person to run in Cloud
  Shell.

## Rules for the sign-in library (`platform/src/school_apps/`)

- Trust only the signed `X-Goog-IAP-JWT-Assertion` header. Never read
  `X-Goog-Authenticated-User-Email` or any other unsigned header for identity.
- Fail closed: missing config stops the app; a check that errors denies.
- `SIGN_IN=dev` must stay impossible on Cloud Run.
- Every security behavior has a test, including the attacks it stops
  (forged signatures, `alg: none`, another service's token).
- Bump the version in `pyproject.toml` and `__init__.py` together.

## Writing

Docs are for teachers and school IT, not engineers: plain words, short
sentences, and say what a person should do.
