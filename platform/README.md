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

## Settings

| Variable | Meaning |
| --- | --- |
| `SIGN_IN` | `iap` (default) or `dev` for local runs only |
| `IAP_AUDIENCE` | This service's IAP audience, `/projects/NUMBER/locations/REGION/services/NAME`; the setup script sets it |
| `ROLES_FILE` | Path to `roles.yaml` (default `roles.yaml`) |
| `GROUPS` | `cloud-identity` (default) or `none` |
| `DEV_USER`, `DEV_GROUPS` | Who you are, and which groups you're in, with `SIGN_IN=dev` |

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
