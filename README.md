# Google School Apps Template

A free, MIT-licensed starting point for a school to host its own small web
apps on Google Cloud Run. Teachers and staff change their apps by asking
Claude; IT stays in charge of who can sign in and what each app can reach.

**Status: early.** The pieces are here but haven't been run against a real
school's Google Cloud yet. Try it in a test project first.

## How it works

```
 app owner ──asks──▶ Claude ──pull request──▶ GitHub ──tests──┐
                                                               ▼
           preview copy (own data) ◀── Cloud Build ◀── PR opened
           live app                ◀── Cloud Build ◀── merged to main
                     ▲
 staff, students ──Google sign-in (IAP)
```

- **Set up once.** IT runs one script in Google Cloud Shell. It creates the
  app's services, databases, secrets and build triggers.
- **Changed through pull requests.** Each pull request gets a preview copy
  with its own data; merging updates the live app.
- **Claude only works in GitHub.** It never holds Google Cloud access. The
  worst a confused prompt can do is open a pull request that tests or IT stop.
- **Everyone signs in with Google.** Each app checks roles from a
  `roles.yaml` that only IT can approve changes to.
- **Each copy keeps its own data.** Live and preview run as separate service
  accounts with separate databases, secrets and deploy accounts.
- **Every change is looked at in a browser.** Each pull request opens every
  page on a desktop and a phone, in light and dark, and fails on errors,
  sideways scrolling and accessibility problems. The screenshots stay with
  the run.

## Start an app

1. On GitHub, choose **Use this template** to make your app's repo.
2. Choose how its pages are made, once: `python3 scripts/starter.py react`
   for a React front end (best for anything app-like: lists you filter,
   panels, things that change without reloading), or
   `python3 scripts/starter.py plain` to keep simple HTML pages. Commit the
   result in a pull request. Asking Claude to do this is fine.
3. Follow [docs/SETUP.md](docs/SETUP.md) (IT, about 30 minutes).
4. Give the app's owner [docs/OWNERS.md](docs/OWNERS.md).

The example app is an announcements board: everyone with access can read,
staff can post, and the owner can delete. Replace it with your own. The
React version uses [shadcn/ui](https://ui.shadcn.com) components and
Tailwind, already set up to work within the app's strict security headers.

## What's here

| Path | What it is | Who changes it |
| --- | --- | --- |
| `app/`, `tests/` | The app, its tests, and made-up data for trying it (`app/demo.py`) | Owner, through Claude |
| `web/` | The React front end, if the app chose one (see `web/README.md`) | Owner, through Claude |
| `starters/` | The React starter, until the app chooses (`scripts/starter.py`) | Template |
| `quality/` | The quality check: a browser opens every page on a desktop and a phone, in light and dark | Owner, through Claude |
| `app.yaml` | Name, owner, who can open it, secrets | IT approves |
| `roles.yaml` | Roles inside the app | IT approves |
| `platform/` | `school-apps`, the sign-in and roles library | Template |
| `scripts/setup.py` | Sets up and looks after the app in Google Cloud | Template |
| `deploy/` | Cloud Build steps for previews and the live app | Template |
| `.github/` | Tests, code owners, branch rules, updates | Template, IT |

Files marked "Template" come from this repo; a monthly workflow opens a pull
request in each school's copy when they have a new release.

More: [SECURITY.md](SECURITY.md) (what could go wrong and what stops it) · [docs/GITHUB.md](docs/GITHUB.md) · [docs/GOOGLE.md](docs/GOOGLE.md) (people connecting their Google accounts) · [docs/MAINTAINING.md](docs/MAINTAINING.md)

## License

MIT. See [LICENSE](LICENSE).
