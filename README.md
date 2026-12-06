# Google School Apps Template

A free, MIT-licensed way for a school to host its own small web apps on
Google Cloud Run, where teachers and staff change their apps by asking
Claude, and the school's IT stays in charge of who can sign in and what each
app can reach.

**Status: early development.** Nothing here is ready to deploy yet.

## The idea

- **Set up once.** IT runs one script in Google Cloud Shell. It turns on
  what's needed in the school's Google Cloud project and connects the app's
  GitHub repo.
- **Changed through pull requests.** An app's owner asks Claude for a
  change. Claude opens a pull request, tests run, and a preview copy of the
  app is deployed for the owner to check. Merging deploys it for everyone.
- **Claude only works in GitHub.** It never holds Google Cloud access. The
  worst a confused prompt can do is open a pull request that tests or IT stop.
- **Everyone signs in with Google** through Identity-Aware Proxy (IAP).
  Each app checks roles from a `roles.yaml` that only IT can approve changes
  to.
- **Each app keeps its own data.** Preview and live copies have separate
  service accounts, databases and secrets, so an unreviewed change can't
  touch real data.

## What's here so far

| Folder | What it is |
| --- | --- |
| [`platform/`](platform/) | `school-apps`, the sign-in and roles library every app uses |

Coming next: the template app, the setup script, and the GitHub guardrails.

## License

MIT. See [LICENSE](LICENSE).
