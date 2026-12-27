# school-apps: sign-in and roles

The library every app built from this template uses to know who is signed in
and what they may do. It assumes the app runs on Cloud Run with
Identity-Aware Proxy (IAP) turned on, which the setup script does.

## What it does

- **Checks the sign-in.** IAP signs each request it lets through. The library
  verifies that signature against Google's published keys, and checks that the
  token was issued by IAP, for this one service, and hasn't expired. It never
  reads IAP's unsigned email header.
- **Works out roles** from the app's `roles.yaml`, which names people and
  Google Groups for each role. A person signed in with no role is refused
  everywhere.
- **Fails closed.** A missing or malformed `roles.yaml` stops the app from
  starting. A group that can't be checked denies that role. Local "dev"
  sign-in refuses to run on Cloud Run.
- **Logs changes** with `audit(...)`, as structured Cloud Logging entries.

## Using it in an app

```python
from flask import Flask
from school_apps.flask import SchoolApps, current_user, require_role

app = Flask(__name__)
SchoolApps(app)

@app.get("/")
def home():
    return f"Hello {current_user.email}"

@app.post("/settings")
@require_role("admin")
def settings():
    ...
```

Apps made from the template install it from their own `platform/` folder
(`platform/src`, put first on the import path). That folder is kept in step
with the template's releases by the "Template updates" workflow, which opens
a pull request when there's a new one.

It also refuses changes (POST and the like) coming from another site, and
adds security headers that keep the app out of other sites' frames.

## Request sizes

Every request is limited to 2 MB, so nobody can tie the app up with a huge
one. Allow more where the app needs it, for one view rather than the whole
app:

```python
from school_apps.flask import MB, request_limit

@app.post("/api/files")
@request_limit(25 * MB)
def upload(): ...
```

`SchoolApps(app, request_limit=5 * MB)` changes the limit for the whole app.
The limit also stops a request whose body runs on past the size it declared.

## JSON APIs for a front end

An app with a front end in React (or anything that calls the server with
`fetch`) puts its API on a blueprint and passes it to `json_api`:

```python
from flask import Blueprint
from school_apps.flask import accepts_upload, json_api, request_limit, MB

api = json_api(Blueprint("api", __name__, url_prefix="/api"))

@api.post("/notes")
def add_note(): ...          # changes must be sent as JSON, or get 415

@api.post("/files")
@request_limit(25 * MB)
@accepts_upload              # a multipart upload, sent with the X-Upload: 1 header
def upload(): ...
```

A form on another site can't send JSON or add the `X-Upload` header without
the browser asking this app first, which it refuses. So this backs up the
same-site check. The API's errors come back as `{"error": "..."}`.

## People's own Google accounts: `school_apps.google`

For an app that does things in each person's own Google account (their
calendar, Docs in their Drive). Each person connects once at
`/google/connect`; the app keeps their permission, encrypted with a key only
it has and tied to their email, until they disconnect.

```python
google = current_app.extensions.get("google")      # None until IT sets it up
if google and google.has(current_user.email, CALENDAR):
    google.request(current_user.email, "GET", "https://www.googleapis.com/calendar/v3/...")
```

- It asks only for the permissions listed under `google_connect:` in
  `app.yaml`, each with what it's for. `missing(email)` lists any someone
  hasn't given, so the app can offer "Connect again".
- Connecting uses a one-time state, tied to the person, that runs out after 10
  minutes, plus PKCE. `?then=` only returns to an address inside the app.
- `request()` only calls Google's own API addresses, so a permission can't be
  sent anywhere else. It refreshes access as needed, and notices when someone
  withdraws the permission in their Google account.
- `google_routes()` gives `/google/connect`, `/google/callback` and
  `/google/disconnect` (a POST, from the app's own pages).

`python3 scripts/setup.py google` prints the steps in Google with this app's
exact addresses and permissions. See [docs/GOOGLE.md](../docs/GOOGLE.md).

## Data: `school_apps.store`

`make_store()` gives the app's own Firestore database on Cloud Run
(`FIRESTORE_DATABASE`, set by setup), or an in-memory stand-in with
`STORE=memory` for local runs and tests. Both have the same methods: `add`,
`set`, `get`, `update`, `delete`, `find`, `latest` and `increment`.

The stand-in behaves like Firestore on purpose, so a test that passes means
the live app works too:

- It refuses what Firestore can't store, such as a `date` without a time, a
  time without a time zone (use `now()`), a set, a list inside a list, or a
  document over 1 MiB.
- What you read is a copy, so changing it doesn't change what's stored.
- `("field", "==", None)` matches only documents where the field is there and
  empty. Filters with `<`, `>`, `!=` or `not-in`, and sorting, leave out
  documents that don't have the field at all; `!=` and `not-in` leave out
  empty ones too.
- `in` and `not-in` take up to 30 values.
- Results come in document-ID order unless sorted, with ties broken by ID.

The same tests run against Google's Firestore emulator in CI, so the two
can't drift apart.

### Indexes

Firestore answers a query on one field, or on several fields that are all
`==` or `in`, without help. Anything else needs a composite index: an
`array_contains` together with another filter, a `<` or `>` together with a
filter on another field, or sorting by one field while filtering on another.
Without the index, the live app fails with an error.

The stand-in refuses those queries too (`NeedsIndex`), unless the app lists
the index in `app.yaml`:

```yaml
indexes:
  - collection: tasks
    fields: [project_id, due desc]        # filter on project_id, newest due first
  - collection: tasks
    fields: [assignees array, done]       # array_contains on assignees, and done ==
```

`python3 scripts/setup.py app` creates each listed index in both databases.
Firestore takes a few minutes to build a new one.

## Settings

| Variable | Meaning |
| --- | --- |
| `SIGN_IN` | `iap` (default) or `dev` for local runs only |
| `IAP_AUDIENCE` | This service's IAP audience, `/projects/NUMBER/locations/REGION/services/NAME`; the setup script sets it |
| `ROLES_FILE` | Path to `roles.yaml` (default `roles.yaml`) |
| `GROUPS` | `cloud-identity` (default) or `none` |
| `DEV_USER`, `DEV_GROUPS` | Who you are, and which groups you're in, with `SIGN_IN=dev` |
| `STORE` | `memory` for local runs and tests; otherwise Firestore |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_TOKEN_KEY` | People's Google connections, when `app.yaml` has `google_connect`; setup makes them |
| `FIRESTORE_DATABASE` | The app's database; the setup script sets it |

## Google Groups

Group checks use the Cloud Identity API as the app's own service account. A
Google Workspace admin gives that account the **Groups Reader** admin role
once. v1 counts direct members only: someone in a group nested inside a named
group doesn't count.

## Guests from outside the school

`roles.yaml` can let in people from outside your domain, as guests:

```yaml
guests:
  groups: [app-guests@school.org]   # a Google Group that allows outside members
```

They get the single role `guest` and nothing else: never `default_role`, and
never a role under `roles`, even if an address there matches. Apps give
guests only what they've been invited to; `current_user.is_guest` tells you.
Google sign-in must also accept outside accounts (IAP with an External
OAuth client).

## Listing a group's members

`groups.members("staff@school.org")` returns the email addresses of a
group's direct members who are people, for things like assignee lists. It
uses the same Groups Reader admin role as membership checks.

## Tests

```
pip install --require-hashes --no-deps -r ../requirements.txt -r ../requirements-dev.txt
PYTHONPATH=src python -m pytest
```
