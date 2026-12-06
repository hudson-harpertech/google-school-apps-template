# Working in this repo

This is a school web app on Google Cloud Run. The people asking you for
changes are usually teachers or staff, not engineers: explain in plain
words, and say what they'll see.

## How changes ship

- Always work on a branch and open a pull request. Never push to `main`.
- Opening the PR deploys a preview copy with separate data; tell the person
  to try it from the link on the PR. Merging deploys the live app.
- Run the tests before opening the PR:
  `SIGN_IN=dev DEV_USER=test@example.org STORE=memory python -m pytest -q tests`
- If a build fails, read its log in the PR's checks and fix it.
- You have no Google Cloud access, by design. If something needs doing in
  Google Cloud (a new secret's value, a new group's access), say what, and
  that IT does it with `scripts/setup.py`.

## Where things are

- `app/views.py` pages · `app/templates/` HTML · `app/static/` CSS
- `app/store.py` data (Firestore live, in memory locally and in tests)
- `tests/` the app's tests; add tests for anything you add
- `app.yaml` who can open the app · `roles.yaml` roles inside it

## Rules

- **Access:** use `current_user` and `@require_role(...)` from
  `school_apps.flask` for every page that shows or changes anything
  restricted. Never decide access from a form field, URL or cookie.
- **IT-only files:** `platform/`, `scripts/`, `deploy/`, `Dockerfile`,
  `requirements.txt`, `app.yaml`, `roles.yaml`, `.github/` and this file need
  IT's approval. Change them only when the request truly needs it, and say
  in the PR that IT must review it and why.
- **Student data:** if a change would store anything about students, stop
  and tell the person it needs IT review and `student_data: true`.
- **Secrets:** refer to them by name only (environment variables listed in
  `app.yaml`). Never write a secret value, token or password into the repo.
- **Changes are logged:** call `audit(current_user.email, "what", target)`
  when the app changes data.
- **No outside scripts or fonts:** the security headers allow only this
  app's own files. Inline nothing; put CSS in `app/static/`.
- Keep the page simple, readable on a phone, and usable with a keyboard.

## In the template repo itself

The sign-in library in `platform/` must keep failing closed, trust only the
signed IAP header, and refuse `SIGN_IN=dev` on Cloud Run. Every security
behavior has a test. `scripts/tests/` checks that the preview copy can never
reach the live one; keep those passing.
