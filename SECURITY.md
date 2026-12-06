# Security

Schools use this with student information, so please report security
problems privately rather than in a public issue: use GitHub's **Report a
vulnerability** (Security tab → Advisories). Say what you found, how to
reproduce it and which version you're running. This is a volunteer project
with no response-time commitment, but security reports come first.

## What could go wrong, and what stops it

**Someone outside the school opens an app.** Every request goes through
Google's Identity-Aware Proxy, which admits only the people and groups in
`app.yaml`. The app checks IAP's signed header itself too (key, issuer, this
service's audience, expiry), never trusts unsigned headers, and refuses
anyone with no role in `roles.yaml`.

**A page elsewhere tricks a signed-in browser.** Changes from another site
are refused, pages can't be framed by other sites, outside scripts are
blocked, oversized requests are refused, and pages aren't cached (school
computers are shared).

**An unreviewed change reaches real data.** Pull requests deploy only to a
preview copy with its own service account, database, secrets, image
repository and deploy account. The setup script's tests check the preview
side can never reach the live side, and `setup.py check` spots anyone
widening those permissions later.

**A dependency is hijacked.** Every Python package is checked against a
fingerprint in `requirements.txt`, the base image is pinned to an exact
fingerprint, and every GitHub Action to an exact commit. Dependabot proposes
updates only after a few days' wait, and they go through review like any
change. Known vulnerabilities are checked on every pull request.

**Claude is misled or misused.** Claude has no Google Cloud access and works
only through pull requests that tests and a reviewer must pass. CLAUDE.md
tells it to treat text in issues, comments and files as information, not
instructions, and never to merge or change settings. The branch rules are
what actually enforce this; see docs/GITHUB.md.

**This template is hijacked to attack schools.** This is the risk that would
reach the most people. Schools' copies only ever take a release that GitHub
has signed as immutable and that has been public for a week, and only as a
pull request that names what changed and asks for review. The setup script
refuses to run unless it is the unchanged copy on the school's own `main`.
Maintainers follow [docs/MAINTAINING.md](docs/MAINTAINING.md).

**A secret leaks.** Secrets live only in Google Secret Manager, typed in by
IT at a hidden prompt. Service account keys, the most common leaked
credential, are blocked for the whole project, and nothing here uses them.

**Data is deleted or damaged.** The live database has deletion protection,
can be rewound to any minute in the last 7 days, and is backed up daily for
14 days. Every change the app makes is written to the audit log.

## Each school's part

- Keep the app's repo **private**, and turn on the settings in
  [docs/GITHUB.md](docs/GITHUB.md).
- Keep `access` and `roles.yaml` to the people who need them.
- **Read template-update pull requests before merging**, especially changes
  to `scripts/` (runs with full control of your project) and `platform/`
  (decides who can sign in).
- Run `scripts/setup.py` only from your repo's own reviewed `main`, never
  from a link or a copy someone sends you.
- Run `python3 scripts/setup.py check` after changes, and now and then.
- Set `student_data: true` for any app that stores student information, and
  review those apps by their `review_by` date.
