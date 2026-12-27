# Setting up an app

This guide takes a school from a new repo to a running app. It's written for
whoever looks after the school's Google Cloud and GitHub, and assumes no
other experience. Nothing needs installing on your computer: everything runs
in Google Cloud Shell, in your browser.

Allow about an hour the first time, most of it waiting for Google.

## Before you start

### Who needs to be involved

At many schools these are different people. Line them up first, because
setup pauses at each one.

| Who | Why they're needed | When |
| --- | --- | --- |
| **Google Cloud project Owner**, with billing | Runs the setup script, which creates everything | Steps 3–4 |
| **Google Cloud organization admin** | Lets setup turn on a school-wide block on downloadable service account keys | Step 3, once per school |
| **Google Workspace super admin** | Lets the app look up Google Groups (the Groups Reader role) | Step 5 |
| **GitHub repo admin** | Connects the repo to Cloud Build and turns on the branch rules | Steps 4 and 6 |

One person can be all four. If they're different people, the Owner can do
everything else and hand over the specific step.

### What you need

- **A Google Cloud project** inside your school's Google Workspace
  organization, with billing turned on. Being inside the organization
  matters: Google sign-in then works with no extra console setup, and setup
  can block service account keys.
- **A GitHub repo** made from this template (**Use this template** on
  GitHub), set to **private**.
- **A GitHub plan that enforces rules on private repos** (Team or higher).
  Without it, GitHub won't enforce the rules in step 6 on a private repo, so
  nothing stops a change going straight to the live app. GitHub offers Team
  free to verified nonprofits. You can test without it, but don't run a real
  app that way.

### What only a person can do, and why

Setup does everything it safely can. These steps stay manual on purpose:

| Step | Why setup can't do it |
| --- | --- |
| Connect GitHub to Cloud Build | Google requires you to approve it in your browser, signed in to GitHub |
| Give the app Groups Reader | It's a Google Workspace admin role, not a Google Cloud permission. Automating it would mean giving setup super admin powers |
| Slack, Calendar or other outside keys | They only exist once someone creates them in that service's own console |
| A GitHub token for preview links | GitHub tokens can only be made by a person on github.com |
| Branch rules and code owners | Only a GitHub admin can set them, and nothing in this repo is allowed to change them |

## 1. Describe the app

Edit two files in your repo, by pull request or directly on GitHub:

- **`app.yaml`**: the app's short name, title, owner, region, whether it
  stores anything about students, who can open it (`access`) and who can
  open previews (`preview_access`). Access can name people (`user:`), Google
  Groups (`group:`), or everyone at your domain (`domain:`). Use a whole
  domain only for an app that keeps its own list of who may use it, since it
  includes students if they share the domain. Previews always stay with
  named people.
- **`roles.yaml`**: your school's domain, and who holds each role inside the
  app.

You don't need groups yet. If either file still has the template's
`school.org` examples, setup stops and prints the lines to start with just
yourself as owner, the only person who can open the app, and admin. Add
Google Groups later by pull request.

The first admins are whoever `roles.yaml` lists under `admin`, not whoever
runs setup.

## 2. Open Cloud Shell and get the code

Open [Google Cloud Shell](https://shell.cloud.google.com). Your repo is
private, so sign in to GitHub first:

```
gh auth login
```

Answer **GitHub.com**, **HTTPS**, **Yes** (authenticate Git), and **Login
with a web browser**. It shows a one-time code and a link: open the link in
a new tab, enter the code and approve. Then:

```
git clone https://github.com/YOUR-ORG/YOUR-APP-REPO
cd YOUR-APP-REPO
gcloud config set project YOUR-PROJECT-ID
```

If `gh` isn't there, run `git clone` and paste a GitHub token as the
password: on github.com go to **Settings → Developer settings → Fine-grained
tokens**, and make one for this repo only with **Contents: Read**.

## 3. Set up the school (once per Google Cloud project)

```
python3 scripts/setup.py school
```

This turns on the Google services apps need and blocks downloadable service
account keys, a common way into school clouds. If it says you lack
permission for the organization policy, ask your organization admin to run
this one command.

## 4. Set up the app

```
python3 scripts/setup.py app
```

This creates two copies of the app, live and preview. Each has its own
account, its own database only it can reach, its own secrets, a Cloud Run
service behind Google sign-in, and a build trigger with its own deploy
account.

**Partway through, it pauses to connect GitHub.** It prints a link. Open it,
then:

1. Choose **GitHub (Cloud Build GitHub App)**, then **Continue**, and sign in
   to GitHub if asked.
2. When GitHub asks where to install **Google Cloud Build**, pick your
   account or organization, choose **Only select repositories**, pick this
   repo, and **Install**.
3. Back in Google Cloud, tick the repo, agree to the terms, and choose
   **Connect**.
4. If it offers to create a trigger, skip it: setup makes its own.
5. Return to Cloud Shell and press **Enter**.

At the end, setup starts the first deploy and prints what's left, split into
**Needed** and **Optional**.

## 5. Let the app read Google Groups

**Who:** a Google Workspace super admin.

In the [Google Admin console](https://admin.google.com), go to
**Account → Admin roles → Groups Reader → Assign service accounts**, and add
the two accounts setup printed. They end in
`@YOUR-PROJECT-ID.iam.gserviceaccount.com`.

Without this, roles given to a group aren't granted, and features built on
groups (like team lists) are empty. It's read-only: the app can see who is
in a group but can't change it.

## 6. GitHub settings

**Who:** a GitHub repo admin. Follow [GITHUB.md](GITHUB.md): branch rules,
code owners and Actions permissions. These are what make sure every change
is reviewed before it reaches the live app.

## 7. Check everything

When the first build has finished (a few minutes; you can watch it under
**Cloud Build → History**):

```
python3 scripts/setup.py check
```

It confirms every account can reach only what it should, and lists anything
that has drifted.

## 8. Open the app and share it

Setup and `check` both finish by printing the app's address. It looks like
`https://YOUR-APP-123456789.us-west1.run.app`. You can also find it any time
in the Google Cloud console: open **Cloud Run** and click the app's name.

**What people see:** a Google sign-in page (skipped if they're already
signed in to their school account), then the app. Anyone not in `access`
sees a Google page saying they don't have access, and never reaches the app.

**Share it** the way your school shares links: bookmark it, add it to your
intranet or staff handbook, or pin it in a Slack channel. The address never
changes unless the app is removed and set up again.

Previews have different addresses, one per pull request. They're posted on
the pull request, and only people in `preview_access` can open them.

## Optional extras

- **Secrets** for outside services (Slack, Calendar and so on) are set
  whenever you turn those features on, with
  `python3 scripts/setup.py secret NAME`. You type the value into a hidden
  prompt, and it never goes to GitHub. The app works without them. Keys
  listed under `generated_secrets` in `app.yaml` are made by setup, so there's
  nothing to type.
- **People connecting their Google accounts:** if `app.yaml` has a
  `google_connect` section, run `python3 scripts/setup.py google`. It lists
  each step in Google with this app's exact addresses and permissions to
  paste (about 10 minutes; see [GOOGLE.md](GOOGLE.md)). Until then the app
  works, just without those features.
- **Preview links on pull requests:** make a fine-grained GitHub token for
  this repo only, with **Pull requests: read and write**, and run
  `python3 scripts/setup.py secret github-comment-token`. Without it, each
  preview's address is in its build log instead.

## What's normal

- **"Google is still catching up; trying again..."** Just after services are
  turned on or accounts are made, Google updates the project's permissions
  itself, and setup's changes can clash with that. Setup waits and retries on
  its own.
- **Setup says it isn't the reviewed copy.** Setup runs only from your repo's
  latest `main`, unchanged, because it has full control of the project. Run
  `git pull`, then run it again.
- **Running a command twice is safe.** Every command skips what's already
  done and changes only what's needed.

## Day to day

| To... | Do this |
| --- | --- |
| Change the app | The owner asks Claude; Claude opens a pull request with a preview |
| Change who can open it | Edit `access` in `app.yaml` by pull request, then `git pull` and `python3 scripts/setup.py access` |
| Change roles inside it | Edit `roles.yaml` by pull request; merging deploys it |
| Add or remove people | In Google Groups, as usual; it takes effect right away |
| Change a secret | `python3 scripts/setup.py secret NAME` |
| Take it offline | `python3 scripts/setup.py remove` (keeps the data) |

## What it costs

Cloud Run scales to zero, so an app nobody is using costs close to nothing.
Firestore, Secret Manager and Cloud Build have free tiers that small school
apps usually stay within. Set a budget alert under **Billing → Budgets &
alerts** anyway.

## If something goes wrong

- **A setup step failed:** copy the whole message, including the command it
  shows, to whoever is helping you, or to Claude. Fix the cause and run the
  same command again.
- **A build failed:** the pull request's check links to the Cloud Build log.
  Claude can read it there and fix the change.
- **"You don't have access":** either the person isn't in `access` (they
  can't open the app at all), or they hold no role in `roles.yaml` (they can
  open it but can't use it).
- **Group roles don't work:** step 5 is missing, or the person is only in a
  group nested inside the named group (only direct members count).
