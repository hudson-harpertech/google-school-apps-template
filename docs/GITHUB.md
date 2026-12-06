# GitHub settings

These settings are what make "Claude can only open a pull request" true.
Claude can't change them, by design: someone with admin access to the repo
does this once.

## 1. Protect main

Settings → Rules → Rulesets → **New ruleset → Import a ruleset**, and choose
[`.github/rulesets/main.json`](../.github/rulesets/main.json). It:

- blocks pushing straight to `main`, force-pushing and deleting it
- requires a pull request with one approval, from a code owner when IT-only
  files change, given after the last push
- requires both test jobs ("App" and "Sign-in library and setup script") to pass

If only one person looks after the repo, set the approvals to 0: GitHub
doesn't let you approve your own pull request.

Private repos need a paid GitHub plan for rulesets. GitHub offers its Team
plan free to verified nonprofits.

## 2. Name your code owners

Edit [`.github/CODEOWNERS`](../.github/CODEOWNERS) and replace
`@hudson-harpertech` with your IT person or team. Their approval is then
required for anything that changes sign-in, access, data or deploys.

## 3. Give Claude this repo only

When you install the Claude GitHub app, choose **Only select repositories**
and pick this one. Claude then can't see or change your other repos.

## 4. Allow template updates

Settings → Actions → General → **Allow GitHub Actions to create and approve
pull requests**. This lets the monthly "Template updates" workflow open a
pull request when the shared files have a new release. (Pull requests it
opens don't start the tests by themselves; close and reopen it to run them.)

## 5. Optional: preview links on pull requests

Make a fine-grained personal access token for this repo only, with **Pull
requests: Read and write** and nothing else, and store it in Google Cloud:

```
python3 scripts/setup.py secret github-comment-token
```

Without it, previews still deploy; their link is in the Cloud Build log.
