# Maintaining the template

For the people who look after this template repo. Every school that uses it
trusts what you release, so this repo is a more valuable target than any one
school's app. These steps keep a single compromised account or bad change
from reaching them.

## Your account

- Sign in to GitHub with a **passkey** or a security key, and turn on
  two-factor authentication. Avoid SMS codes.
- Give the Claude GitHub app access to **this repo only**.
- Review the apps and tokens with access to your account now and then
  (Settings → Applications, and Developer settings → Personal access tokens),
  and remove any you don't recognize or use.

## Repo settings (Settings, as an admin)

- **Rules → Rulesets:** import [`.github/rulesets/main.json`](../.github/rulesets/main.json)
  and [`.github/rulesets/tags.json`](../.github/rulesets/tags.json). The tag
  rule means only admins can create, move or delete release tags, so the
  Claude app and other write access can't publish a release.
- **Require one approval** on `main` as soon as there's a second maintainer.
  Until then, merge only pull requests you've read yourself.
- **General → Releases → Enable release immutability.** Schools' copies
  refuse any release GitHub hasn't signed as immutable.
- **Code security:** turn on private vulnerability reporting, Dependabot
  alerts and security updates, secret scanning and push protection, and
  CodeQL (the workflow is already here).
- **Actions → General:** workflow permissions **Read repository contents**,
  and **Require approval for all external contributors** to run workflows.

## Releasing

1. Merge only reviewed pull requests with every check passing.
2. Read the whole diff since the last release, especially `scripts/`,
   `platform/` and `deploy/`, which schools take as they are.
3. Bump the version in `platform/pyproject.toml` and
   `platform/src/school_apps/__init__.py`.
4. Publish a release with a `vX.Y.Z` tag and notes that say what schools need
   to do after updating.

Schools are offered a release one week after it's published. If a release
turns out to be bad, delete it within that week and publish a fixed one;
nobody will have been offered it.

## Dependabot's pull requests

- Their preview builds wait for approval in Google Cloud Build, because a bot
  isn't a collaborator. That's on purpose; the tests still run on GitHub.
- If one falls behind `main`, use **Update branch** on the pull request so the
  tests run against today's code, then merge once they pass.
- Close an update you don't want yet (a new major version, say). To stop it
  coming back, add an `ignore` entry for that version in
  `.github/dependabot.yml`.

## If something goes wrong

If you think your account or this repo was compromised: revoke sessions and
tokens, delete any release you didn't make, open a security advisory, and
tell schools not to merge template updates until you say it's safe.
