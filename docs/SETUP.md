# Setting up an app

For the person in charge of the school's Google Cloud and GitHub. It takes
about 30 minutes the first time, and nothing needs installing on your
computer: everything runs in Google Cloud Shell in your browser.

## What you need

- A Google Cloud project with billing turned on, where you're an Owner.
  Ideally it sits in your school's Google Workspace organization.
- Admin access to your school's Google Workspace (for the Groups step).
- A GitHub repo made from this template ("Use this template" on GitHub).

## 1. Describe the app

In your new repo, edit two files (pull requests are fine, or edit on GitHub):

- **`app.yaml`**: the app's short name, title, owner, region, whether it
  stores anything about students, and who can open it (`access`) and its
  previews (`preview_access`).
- **`roles.yaml`**: your school's domain, and which people or Google Groups
  hold each role inside the app.

The setup script stops if either still has the template's `school.org`
examples, and prints the lines to use if you want to start with just
yourself as owner and admin. The first admins are whoever `roles.yaml` lists
under `admin`, not whoever runs setup. You can add Google Groups later by
pull request.

## 2. Run the setup

Open [Google Cloud Shell](https://shell.cloud.google.com), then:

```
git clone https://github.com/YOUR-ORG/YOUR-APP-REPO
cd YOUR-APP-REPO
gcloud config set project YOUR-PROJECT-ID
python3 scripts/setup.py school      # once per project
python3 scripts/setup.py app
```

`app` creates, for both the live app and its preview copy: a service
account, a Firestore database only that account can reach, secrets, a Cloud
Run service behind Google sign-in, and a build trigger with its own deploy
account. Partway through it asks you to connect the repo to Cloud Build in
the console, then waits.

Run `app` again whenever `app.yaml` changes; it only changes what's needed.
Add `--dry-run` to any command to see what it would do first.

## 3. Finish up

The script ends with a short list. Usually:

- **Google Groups:** if `roles.yaml` names groups, open the Google Admin
  console, go to **Admin roles**, and assign **Groups Reader** to the two
  service accounts the script printed. Without it, group-based roles are
  simply not granted.
- **Secrets:** `python3 scripts/setup.py secret NAME` for each secret.
  You type the value; it never goes to GitHub. Secrets under
  `generated_secrets` in `app.yaml` are filled with a random key for you.
- **GitHub settings:** follow [GITHUB.md](GITHUB.md).

Then check everything:

```
python3 scripts/setup.py check
```

## Day to day

| To... | Do this |
| --- | --- |
| Change the app | The owner asks Claude; Claude opens a pull request with a preview |
| Change who can open it | Edit `access` in `app.yaml` by pull request, then `python3 scripts/setup.py access` |
| Change roles inside it | Edit `roles.yaml` by pull request; merging deploys it |
| Change a secret | `python3 scripts/setup.py secret NAME` |
| Take it offline | `python3 scripts/setup.py remove` (keeps the data) |

## What it costs

Cloud Run scales to zero, so an app nobody is using costs close to nothing.
Firestore, Secret Manager and Cloud Build have free tiers that small school
apps usually stay within. Set a budget alert under **Billing → Budgets &
alerts** anyway.

## If something goes wrong

- **A build failed:** the pull request's check shows the Cloud Build log.
  Claude can read it there and fix the change.
- **"You don't have access":** the person isn't in `access` (can't open the
  app) or holds no role in `roles.yaml` (can open it, can't use it).
- **Group roles don't work:** the Groups Reader step above is missing, or
  the person is only in a group nested inside the named group.
