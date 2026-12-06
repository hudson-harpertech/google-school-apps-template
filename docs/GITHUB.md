# GitHub settings

These settings are what make "Claude can only open a pull request" true, and
keep the repo from being a way into your school's Google Cloud. Claude can't
change them, by design: someone with admin access does this once.

## 1. Keep the repo private

Make your app's repo **private** (Settings → General → Danger Zone). Build
logs, previews and the app's code are then visible only to your people.

## 2. Protect main

Settings → Rules → Rulesets → **New ruleset → Import a ruleset**, and choose
[`.github/rulesets/main.json`](../.github/rulesets/main.json). It:

- blocks pushing straight to `main`, force-pushing and deleting it
- requires a pull request with one approval, from a code owner when IT-only
  files change, given after the last push
- requires the "App" and "Sign-in library and setup script" checks to pass

If only one person looks after the repo, set the approvals to 0: GitHub
doesn't let you approve your own pull request. Private repos need a paid
GitHub plan for rulesets; GitHub offers its Team plan free to verified
nonprofits.

## 3. Name your code owners

Edit [`.github/CODEOWNERS`](../.github/CODEOWNERS) and replace
`@hudson-harpertech` with your IT person or team. Their approval is then
required for anything that changes sign-in, access, data, packages or
deploys. `setup.py check` reminds you if it's still the template's.

## 4. Limit what can run

Settings → Actions → General:

- **Workflow permissions: Read repository contents.** Each workflow asks for
  only what it needs.
- **Require approval for all external contributors** to run workflows.
- **Allow GitHub Actions to create and approve pull requests**: on, so the
  monthly "Template updates" workflow can open its pull request. (Pull
  requests it opens don't start the tests by themselves; close and reopen it
  to run them.)

## 5. Give Claude this repo only

When you install the Claude GitHub app, choose **Only select repositories**
and pick this one. Claude then can't see or change your other repos.

## 6. Turn on GitHub's security features

Settings → Code security: **Dependabot alerts** and **security updates**, and
where your plan offers them, **secret scanning** and **push protection**
(which stop a password being committed by mistake).

## 7. Optional: preview links on pull requests

Make a fine-grained personal access token for this repo only, with **Pull
requests: Read and write** and nothing else, an expiry date, and store it in
Google Cloud:

```
python3 scripts/setup.py secret github-comment-token
```

Without it, previews still deploy; their link is in the Cloud Build log.
