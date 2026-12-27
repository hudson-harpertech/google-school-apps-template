#!/usr/bin/env python3
"""Set up and look after a school app on Google Cloud. Run it in Google Cloud Shell.

    python3 scripts/setup.py school          once per Google Cloud project
    python3 scripts/setup.py app             once per app, and again after app.yaml changes
    python3 scripts/setup.py access          only update who can open the app, from app.yaml
    python3 scripts/setup.py secret NAME     set a secret's value (it asks for the value)
    python3 scripts/setup.py google          what to set up in Google for people to connect their accounts
    python3 scripts/setup.py check           test that everything is in place
    python3 scripts/setup.py remove          take the app offline (its data is kept)

Add --dry-run to see the gcloud commands without running them.

Each app gets two copies, kept apart so an unreviewed pull request can never
touch real data:

    live      service NAME           runs as NAME-live      database NAME-live
    preview   service NAME-preview   runs as NAME-preview   database NAME-preview

and two deploy accounts for Cloud Build: NAME-deploy (live only, used after a
merge to main) and NAME-pdeploy (preview only, used for pull requests).
"""

from __future__ import annotations

import argparse
import base64
import getpass
import os
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER_IMAGE = "us-docker.pkg.dev/cloudrun/container/hello"
APIS = ["run.googleapis.com", "cloudbuild.googleapis.com", "artifactregistry.googleapis.com",
        "firestore.googleapis.com", "secretmanager.googleapis.com", "iap.googleapis.com",
        "cloudidentity.googleapis.com", "iam.googleapis.com", "cloudresourcemanager.googleapis.com"]
NAME = re.compile(r"^[a-z][a-z0-9-]{1,20}[a-z0-9]$")
SECRET = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
API = re.compile(r"^[a-z][a-z0-9-]{1,60}\.googleapis\.com$")
GOOGLE_SCOPE = re.compile(r"^(https://www\.googleapis\.com/auth/[a-z0-9._/-]{2,100}|openid|email|profile)$")
GOOGLE_SECRETS = ("google_oauth_client_id", "google_oauth_client_secret", "google_token_key")
COLLECTION = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,99}$")
INDEX_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,199}( (asc|desc|array))?$")
EMAIL = re.compile(r"^[^@\s:]+@[^@\s]+\.[a-z]{2,}$")
MEMBER = re.compile(r"^((user|group):[^@\s]+@[^@\s]+\.[a-z]{2,}|domain:[a-z0-9.-]+\.[a-z]{2,})$")
EXAMPLE_DOMAIN = "school.org"


def is_example(value: str) -> bool:
    """True for the template's example domain or an address at it (not myschool.org)."""
    return value.split("@")[-1].split(":")[-1].strip().lower() == EXAMPLE_DOMAIN
ENVS = ("live", "preview")


class SetupError(Exception):
    pass


def plain_text(value, limit: int = 200) -> str:
    """One line of text from app.yaml, safe to print: no control characters
    (which could rewrite the terminal) and not too long."""
    text = "".join(ch for ch in str(value or "") if ch.isprintable())
    return " ".join(text.split())[:limit]


def secret_entry(entry, about: dict) -> str:
    """A secret in app.yaml is a name, or a name with what it's for and how to get it:
         - name: slack_bot_token
           for: Slack messages when tasks are assigned
           how: docs/DOCKET.md, "Slack"
    """
    if isinstance(entry, dict):
        unknown = set(entry) - {"name", "for", "how"}
        if unknown:
            raise SetupError(f"app.yaml: a secret can have name, for and how, not {', '.join(sorted(unknown))}.")
        name = str(entry.get("name", ""))
        about[name] = (plain_text(entry.get("for")), plain_text(entry.get("how")))
        return name
    return str(entry)


# --- The app's description -------------------------------------------------------

@dataclass
class AppConfig:
    name: str
    title: str
    owner: str
    region: str
    access: list[str]
    preview_access: list[str]
    secrets: list[str] = field(default_factory=list)     # every secret the app reads, generated ones too
    generated: list[str] = field(default_factory=list)   # filled with a random key by setup
    about: dict[str, tuple[str, str]] = field(default_factory=dict)  # name: (what it's for, where the steps are)
    student_data: bool = False
    apis: list[str] = field(default_factory=list)
    indexes: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)  # (collection, fields)
    google_scopes: list[tuple[str, str]] = field(default_factory=list)  # (scope, what it's for)

    @classmethod
    def load(cls, path: Path = ROOT / "app.yaml") -> "AppConfig":
        data = yaml.safe_load(path.read_text()) or {}
        return cls.parse(data)

    @classmethod
    def parse(cls, data: dict) -> "AppConfig":
        name = str(data.get("name", ""))
        if not NAME.match(name) or "--" in name:
            raise SetupError("app.yaml: name must be 3-22 lowercase letters, digits or single hyphens, "
                             "starting with a letter.")
        for key in ("owner", "region"):
            if not data.get(key):
                raise SetupError(f"app.yaml: {key} is required.")
        access, preview = data.get("access") or [], data.get("preview_access") or []
        for member in access + preview:
            if not MEMBER.match(str(member)):
                raise SetupError(f"app.yaml: {member!r} should look like group:staff@school.org, domain:school.org or "
                                 "user:someone@school.org.")
        if not access:
            raise SetupError("app.yaml: access must name at least one group or person.")
        if any(str(m).startswith("domain:") for m in preview):
            # Previews run code nobody has reviewed yet, so they stay with a few named people.
            raise SetupError("app.yaml: preview_access can't be a whole domain. Name people or a small group.")
        about: dict[str, tuple[str, str]] = {}
        secrets = [secret_entry(e, about) for e in data.get("secrets") or []]
        generated = [secret_entry(e, about) for e in data.get("generated_secrets") or []]
        for s in secrets + generated:
            if not SECRET.match(str(s)):
                raise SetupError(f"app.yaml: secret name {s!r} must be lowercase letters, digits or _.")
        if set(secrets) & set(generated):
            raise SetupError("app.yaml: a secret can be under secrets or generated_secrets, not both.")
        apis = data.get("apis") or []
        for a in apis:
            if not API.match(str(a)):
                raise SetupError(f"app.yaml: {a!r} should be a Google API name, like calendar-json.googleapis.com.")
        indexes = []
        for entry in data.get("indexes") or []:
            collection = str((entry or {}).get("collection") or "")
            fields = tuple(" ".join(str(f).split()) for f in (entry or {}).get("fields") or [])
            if not COLLECTION.match(collection) or len(fields) < 2 or not all(INDEX_FIELD.match(f) for f in fields):
                raise SetupError(f"app.yaml: index {entry!r} needs a collection and two or more fields, each a "
                                 "name, optionally followed by asc, desc or array.")
            indexes.append((collection, fields))
        google_scopes = []
        for entry in ((data.get("google_connect") or {}).get("scopes") or []):
            scope, why = str((entry or {}).get("scope") or ""), plain_text((entry or {}).get("for"))
            if not GOOGLE_SCOPE.match(scope):
                raise SetupError(f"app.yaml google_connect: {scope!r} should be a Google permission, like "
                                 "https://www.googleapis.com/auth/calendar.app.created.")
            if not why:
                raise SetupError(f"app.yaml google_connect: say what {scope} is for, under for:.")
            google_scopes.append((scope, why))
        if google_scopes:
            # People connecting their own Google accounts needs the app's OAuth client and a key
            # that encrypts each person's permission. Setup adds them; app.yaml needn't list them.
            for s in GOOGLE_SECRETS:
                if s in secrets or s in generated:
                    raise SetupError(f"app.yaml: {s} comes with google_connect; don't list it under secrets.")
            secrets += ["google_oauth_client_id", "google_oauth_client_secret"]
            generated += ["google_token_key"]
            about["google_oauth_client_id"] = ("letting people connect their Google accounts (with the client secret)",
                                               "python3 scripts/setup.py google, and docs/GOOGLE.md")
            about["google_oauth_client_secret"] = ("letting people connect their Google accounts (with the client ID)",
                                                   "python3 scripts/setup.py google, and docs/GOOGLE.md")
        return cls(name=name, title=str(data.get("title") or name), owner=str(data["owner"]),
                   region=str(data["region"]), access=list(access), preview_access=list(preview),
                   secrets=list(secrets) + list(generated), generated=list(generated), about=about,
                   student_data=bool(data.get("student_data")), apis=list(apis), indexes=indexes,
                   google_scopes=google_scopes)

    def explain(self, name: str) -> list[str]:
        """Plain lines saying what a secret is for and where the steps to get it are."""
        what, how = self.about.get(name, ("", ""))
        lines = [f"For: {what}"] if what else []
        if how:
            lines.append(f"How to get it: {how}")
        return lines

    def placeholders(self) -> list[str]:
        """Template values that haven't been changed to the school's own."""
        values = [self.owner, *self.access, *self.preview_access]
        return [v for v in values if is_example(v)]


@dataclass(frozen=True)
class Names:
    """Every resource name for one app, worked out in one place."""

    app: str
    project: str
    number: str
    region: str

    def service(self, env): return self.app if env == "live" else f"{self.app}-preview"
    def runtime_sa(self, env): return f"{self.app}-{env}@{self.project}.iam.gserviceaccount.com"
    def deploy_sa(self, env):
        return f"{self.app}-{'deploy' if env == 'live' else 'pdeploy'}@{self.project}.iam.gserviceaccount.com"
    def database(self, env): return f"{self.app}-{env}"
    def secret(self, env, name): return f"{self.app}-{name}" if env == "live" else f"{self.app}-preview-{name}"
    def registry(self, env): return "school-apps" if env == "live" else "school-apps-preview"
    def trigger(self, env): return f"{self.app}-{'prod' if env == 'live' else 'preview'}"
    def audience(self, env): return f"/projects/{self.number}/locations/{self.region}/services/{self.service(env)}"
    def comment_secret(self): return f"{self.app}-github-comment-token"
    def iap_agent(self): return f"service-{self.number}@gcp-sa-iap.iam.gserviceaccount.com"

    def database_condition(self, env) -> str:
        db = f"projects/{self.project}/databases/{self.database(env)}"
        return f'resource.name == "{db}" || resource.name.startsWith("{db}/")'


# --- Talking to gcloud -----------------------------------------------------------

# Errors Google gives while it's still catching up, for example just after a
# service is switched on or an account is created. Waiting and retrying fixes them.
TRANSIENT = ("concurrent policy changes", "did not match the current policy's etag")
RETRY_WAITS = (5, 15, 30, 60)
SERVICE_ACCOUNT_IN_ERROR = re.compile(r"service account|@[a-z0-9-]+\.iam\.gserviceaccount\.com\b")


class Cloud:
    """Runs gcloud. query() only reads; do() changes things and is skipped in a dry run."""

    def __init__(self, project: str, dry_run: bool = False):
        self.project, self.dry_run = project, dry_run
        self.done: list[list[str]] = []

    def _cmd(self, args):
        return ["gcloud", *args, f"--project={self.project}", "--quiet"]

    def query(self, *args) -> tuple[int, str]:
        if self.dry_run:
            return 1, ""
        p = subprocess.run(self._cmd(args), capture_output=True, text=True)
        return p.returncode, p.stdout

    def exists(self, *args) -> bool:
        return self.query(*args, "--format=value(name)")[0] == 0

    def json(self, *args):
        code, out = self.query(*args, "--format=json")
        return json.loads(out) if code == 0 and out.strip() else None

    def do(self, *args, stdin: str | None = None, check: bool = True) -> int:
        cmd = self._cmd(args)
        self.done.append(cmd)
        shown = " ".join(cmd)
        print(f"  $ {shown}")
        if self.dry_run:
            return 0
        p = subprocess.run(cmd, input=stdin, text=True, capture_output=True)
        if p.returncode != 0 and "--iap" in args and "unrecognized arguments" in p.stderr:
            # Older gcloud has IAP-on-Cloud-Run only under beta.
            p = subprocess.run(["gcloud", "beta", *cmd[1:]], input=stdin, text=True, capture_output=True)
        for wait in RETRY_WAITS:
            if p.returncode == 0 or not self._transient(args, p.stderr):
                break
            print(f"    Google is still catching up; trying again in {wait} seconds...")
            time.sleep(wait)
            p = subprocess.run(cmd, input=stdin, text=True, capture_output=True)
        if p.returncode != 0 and check:
            raise SetupError(f"This failed:\n  {shown}\n{p.stderr.strip()}")
        return p.returncode

    @staticmethod
    def _transient(args, stderr: str) -> bool:
        """Only permission changes are retried, and only for errors that mean
        "not yet", so a real mistake still stops the script straight away."""
        err = stderr.lower()
        if "add-iam-policy-binding" not in args and "remove-iam-policy-binding" not in args:
            return False
        if any(t in err for t in TRANSIENT):
            return True
        # A service account made a moment ago can take a few seconds to show up.
        return "does not exist" in err and bool(SERVICE_ACCOUNT_IN_ERROR.search(err))


def say(text=""): print(text)
def step(text): print(f"\n== {text}")


def ask_yes(question: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def signed_in_account() -> str:
    """The Google account gcloud is signed in as, or "" if it can't tell."""
    try:
        p = subprocess.run(["gcloud", "config", "get-value", "account"], capture_output=True, text=True)
    except OSError:
        return ""
    account = p.stdout.strip()
    if not EMAIL.match(account) or account.endswith(".gserviceaccount.com"):
        return ""  # only suggest a person, never a robot account
    return account


def starting_settings(account: str) -> str:
    """Lines to paste into app.yaml and roles.yaml so the person running setup
    is the first owner and admin. Groups can be added later."""
    if not account:
        return ""
    domain = account.split("@", 1)[1]
    return (
        "\n\nTo start with just you, signed in as " + account + ":\n\n"
        "  app.yaml\n"
        f"    owner: {account}\n"
        "    access:\n"
        f"      - user:{account}\n"
        "    preview_access:\n"
        f"      - user:{account}\n\n"
        "  roles.yaml\n"
        f"    domain: {domain}\n"
        "    roles:\n"
        "      admin:\n"
        "        users:\n"
        f"          - {account}\n\n"
        "Make the change in a pull request so it's reviewed, merge it, then run this again. "
        "You can add Google Groups to access and roles at any time."
    )


def current_project(arg: str | None) -> str:
    if arg:
        return arg
    p = subprocess.run(["gcloud", "config", "get-value", "project"], capture_output=True, text=True)
    project = p.stdout.strip()
    if not project:
        raise SetupError("No Google Cloud project chosen. Run: gcloud config set project YOUR_PROJECT_ID")
    return project


def project_number(cloud: Cloud, arg: str | None) -> str:
    if arg:
        return arg
    code, out = cloud.query("projects", "describe", cloud.project, "--format=value(projectNumber)")
    if code != 0 or not out.strip():
        raise SetupError(f"Couldn't read project {cloud.project}. Check the ID and that you're signed in.")
    return out.strip()


def github_repo(arg: str | None) -> tuple[str, str]:
    url = arg or subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                                capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url) or re.match(r"^([^/\s]+)/([^/\s]+)$", url)
    if not m:
        raise SetupError("Couldn't tell which GitHub repo this is. Pass --repo OWNER/NAME.")
    return m.group(1), m.group(2)


# --- Steps -----------------------------------------------------------------------

def enable_apis(cloud: Cloud):
    step("Turning on Google Cloud services")
    cloud.do("services", "enable", *APIS)
    cloud.do("beta", "services", "identity", "create", "--service=iap.googleapis.com", check=False)


def registries(cloud: Cloud, n: Names):
    step("Image repositories")
    for env in ENVS:
        if not cloud.exists("artifacts", "repositories", "describe", n.registry(env), f"--location={n.region}"):
            cloud.do("artifacts", "repositories", "create", n.registry(env), "--repository-format=docker",
                     f"--location={n.region}", f"--description=School app images ({env})")


def service_accounts(cloud: Cloud, n: Names, cfg: AppConfig):
    step("Service accounts")
    for env in ENVS:
        for email, title in ((n.runtime_sa(env), f"{cfg.title} ({env})"),
                             (n.deploy_sa(env), f"{cfg.title} deploys ({env})")):
            if not cloud.exists("iam", "service-accounts", "describe", email):
                cloud.do("iam", "service-accounts", "create", email.split("@")[0], f"--display-name={title}")


def index_flags(fields: tuple[str, ...]) -> list[str]:
    flags = []
    for f in fields:
        name, _, how = f.partition(" ")
        flags.append(f"--field-config=field-path={name}," +
                     ("array-config=contains" if how == "array" else f"order={'descending' if how == 'desc' else 'ascending'}"))
    return flags


def indexes(cloud: Cloud, n: Names, cfg: AppConfig):
    say("  Indexes from app.yaml (Firestore builds each in a few minutes; existing ones are kept):")
    for env in ENVS:
        db = f"--database={n.database(env)}"
        have = cloud.json("firestore", "indexes", "composite", "list", db) or []
        existing = {(i.get("name", "").split("/collectionGroups/")[-1].split("/")[0],
                     tuple(sorted(json.dumps(f, sort_keys=True) for f in i.get("fields", []) if f.get("fieldPath") != "__name__")))
                    for i in have}
        for collection, fields in cfg.indexes:
            want = []
            for f in fields:
                name, _, how = f.partition(" ")
                want.append(json.dumps({"fieldPath": name, **({"arrayConfig": "CONTAINS"} if how == "array" else
                                        {"order": "DESCENDING" if how == "desc" else "ASCENDING"})}, sort_keys=True))
            if (collection, tuple(sorted(want))) in existing:
                continue
            cloud.do("firestore", "indexes", "composite", "create", db, f"--collection-group={collection}",
                     "--query-scope=collection", *index_flags(fields), "--async", check=False)


def databases(cloud: Cloud, n: Names, cfg: AppConfig | None = None):
    step("Databases (each copy reaches only its own)")
    for env in ENVS:
        db = f"--database={n.database(env)}"
        if not cloud.exists("firestore", "databases", "describe", db):
            # The live database can't be deleted by accident, and can be rewound
            # to any minute in the last 7 days if its data is damaged.
            extra = ["--delete-protection", "--enable-pitr"] if env == "live" else []
            cloud.do("firestore", "databases", "create", db, f"--location={n.region}", "--type=firestore-native",
                     *extra)
        cloud.do("projects", "add-iam-policy-binding", n.project, f"--member=serviceAccount:{n.runtime_sa(env)}",
                 "--role=roles/datastore.user",
                 f"--condition=expression={n.database_condition(env)},title=only-{n.database(env)}",
                 "--format=none")
    live = f"--database={n.database('live')}"
    if cfg.indexes:
        indexes(cloud, n, cfg)
    if not cloud.query("firestore", "backups", "schedules", "list", live, "--format=value(name)")[1].strip():
        say("  Daily backups of the live database, kept for 14 days:")
        cloud.do("firestore", "backups", "schedules", "create", live, "--recurrence=daily", "--retention=14d")


def random_key() -> str:
    """32 random bytes, base64: for keys nobody needs to know or type."""
    return base64.b64encode(os.urandom(32)).decode()


def secret_value(cloud: Cloud, name: str) -> str | None:
    """A secret's current value, used only to tell whether it's still unset. Never printed."""
    code, out = cloud.query("secrets", "versions", "access", "latest", f"--secret={name}")
    return out.strip() if code == 0 else None


def secrets(cloud: Cloud, n: Names, cfg: AppConfig):
    step("Secrets (values are set separately, with the secret command)")
    wanted = [(n.secret(env, s), n.runtime_sa(env), s in cfg.generated) for env in ENVS for s in cfg.secrets]
    wanted.append((n.comment_secret(), n.deploy_sa("preview"), False))
    for name, reader, generate in wanted:
        placeholder = "none" if name == n.comment_secret() else "unset"
        if not cloud.exists("secrets", "describe", name):
            # Generated keys get their own random value, different for live and preview.
            cloud.do("secrets", "create", name, "--replication-policy=automatic", "--data-file=-",
                     stdin=random_key() if generate else placeholder)
        elif generate and secret_value(cloud, name) == "unset":
            cloud.do("secrets", "versions", "add", name, "--data-file=-", stdin=random_key())
        cloud.do("secrets", "add-iam-policy-binding", name, f"--member=serviceAccount:{reader}",
                 "--role=roles/secretmanager.secretAccessor", "--format=none")


def service_settings(n: Names, cfg: AppConfig, env: str) -> list[str]:
    env_vars = {"APP_ENV": env, "IAP_AUDIENCE": n.audience(env), "FIRESTORE_DATABASE": n.database(env),
                "GOOGLE_CLOUD_PROJECT": n.project}
    flags = [f"--region={n.region}", f"--service-account={n.runtime_sa(env)}", "--iap",
             "--set-env-vars=" + ",".join(f"{k}={v}" for k, v in env_vars.items()),
             "--min-instances=0", f"--max-instances={10 if env == 'live' else 2}"]
    if cfg.secrets:
        flags.append("--set-secrets=" + ",".join(f"{s.upper()}={n.secret(env, s)}:latest" for s in cfg.secrets))
    return flags


def services(cloud: Cloud, n: Names, cfg: AppConfig):
    step("Cloud Run services, behind Google sign-in (IAP)")
    for env in ENVS:
        svc = n.service(env)
        if cloud.exists("run", "services", "describe", svc, f"--region={n.region}"):
            cloud.do("run", "services", "update", svc, *service_settings(n, cfg, env))
        else:
            cloud.do("run", "deploy", svc, f"--image={PLACEHOLDER_IMAGE}", "--no-allow-unauthenticated",
                     *service_settings(n, cfg, env))
        cloud.do("run", "services", "add-iam-policy-binding", svc, f"--region={n.region}",
                 f"--member=serviceAccount:{n.iap_agent()}", "--role=roles/run.invoker", "--format=none")


def iap_members(cloud: Cloud, n: Names, env: str) -> set[str]:
    policy = cloud.json("iap", "web", "get-iam-policy", f"--region={n.region}", "--resource-type=cloud-run",
                        f"--service={n.service(env)}") or {}
    members = set()
    for b in policy.get("bindings", []):
        if b.get("role") == "roles/iap.httpsResourceAccessor" and not b.get("condition"):
            members.update(b.get("members", []))
    return members


def access(cloud: Cloud, n: Names, cfg: AppConfig):
    step("Who can open the app (from app.yaml)")
    for env, wanted in (("live", cfg.access), ("preview", cfg.preview_access)):
        have = iap_members(cloud, n, env)
        target = [f"--region={n.region}", "--resource-type=cloud-run", f"--service={n.service(env)}",
                  "--role=roles/iap.httpsResourceAccessor", "--condition=None", "--format=none"]
        for member in sorted(set(wanted) - have):
            cloud.do("iap", "web", "add-iam-policy-binding", f"--member={member}", *target)
        for member in sorted(have - set(wanted)):
            cloud.do("iap", "web", "remove-iam-policy-binding", f"--member={member}", *target)
        say(f"  {env}: {', '.join(wanted) or 'nobody'}")


def deployers(cloud: Cloud, n: Names):
    step("Deploy accounts (each can reach only its own copy)")
    for env in ENVS:
        member = f"--member=serviceAccount:{n.deploy_sa(env)}"
        cloud.do("run", "services", "add-iam-policy-binding", n.service(env), f"--region={n.region}", member,
                 "--role=roles/run.developer", "--format=none")
        cloud.do("iam", "service-accounts", "add-iam-policy-binding", n.runtime_sa(env), member,
                 "--role=roles/iam.serviceAccountUser", "--format=none")
        cloud.do("artifacts", "repositories", "add-iam-policy-binding", n.registry(env), f"--location={n.region}",
                 member, "--role=roles/artifactregistry.writer", "--format=none")
        cloud.do("projects", "add-iam-policy-binding", n.project, member, "--role=roles/logging.logWriter",
                 "--condition=None", "--format=none")


def connect_github(cloud: Cloud, owner: str, repo: str, assume_yes: bool):
    step("GitHub connection")
    url = f"https://console.cloud.google.com/cloud-build/triggers;region=global/connect?project={cloud.project}"
    say(f"  Cloud Build needs to be connected to {owner}/{repo}. If it isn't yet:")
    say(f"  1. Open {url}")
    say("  2. Choose GitHub (Cloud Build GitHub App), sign in, and install it on this one repo.")
    say("  3. Tick the repo and choose Connect. Skip creating a trigger there; this script does it.")
    if not assume_yes:
        input("  Press Enter once it's connected (or if it already was)... ")


def triggers(cloud: Cloud, n: Names, owner: str, repo: str):
    step("Build triggers")
    subs = f"--substitutions=_APP={n.app},_REGION={n.region}"
    for env in ENVS:
        name = n.trigger(env)
        if cloud.exists("builds", "triggers", "describe", name):
            cloud.do("builds", "triggers", "delete", name)
        when = (["--branch-pattern=^main$"] if env == "live" else
                ["--pull-request-pattern=^main$", "--comment-control=COMMENTS_ENABLED_FOR_EXTERNAL_CONTRIBUTORS_ONLY"])
        config = "deploy/cloudbuild-prod.yaml" if env == "live" else "deploy/cloudbuild-preview.yaml"
        cloud.do("builds", "triggers", "create", "github", f"--name={name}", f"--repo-owner={owner}",
                 f"--repo-name={repo}", *when, f"--build-config={config}",
                 f"--service-account=projects/{n.project}/serviceAccounts/{n.deploy_sa(env)}",
                 subs, "--include-logs-with-status")


# --- Commands --------------------------------------------------------------------

def require_reviewed_code(args):
    """This script runs with full control of the project, so it should only ever
    be the reviewed copy on main, unchanged, never a fork, branch or edited copy."""
    if args.dry_run or args.allow_unreviewed:
        return

    def git(*a):
        return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True)

    git("fetch", "-q", "origin", "main")
    head, main = git("rev-parse", "HEAD").stdout.strip(), git("rev-parse", "origin/main").stdout.strip()
    dirty = git("status", "--porcelain").stdout.strip()
    if not head or head != main or dirty:
        raise SetupError(
            "This copy of the setup script isn't the reviewed one on main"
            + (" (it has local edits)" if dirty else " (it's on another branch or commit)") + ".\n"
            "It runs with full control of your Google Cloud project, so run it only from your repo's main:\n"
            "  git checkout main && git reset --hard origin/main\n"
            "If you're sure, add --allow-unreviewed.")


def block_service_account_keys(cloud: Cloud):
    step("Blocking downloadable service account keys")
    say("  Keys are long-lived passwords for service accounts. Nothing here needs them, and a leaked one")
    say("  is a common way in, so this project refuses to create or upload them.")
    for policy in ("iam.disableServiceAccountKeyCreation", "iam.disableServiceAccountKeyUpload"):
        if cloud.do("resource-manager", "org-policies", "enable-enforce", policy, check=False) != 0:
            say(f"  Couldn't set {policy}: you need the Organization Policy Administrator role.")
            say("  Ask your Google Workspace admin to turn it on for this project.")


def cmd_school(cloud: Cloud, args):
    require_reviewed_code(args)
    say(f"Setting up project {cloud.project} for school apps.")
    enable_apis(cloud)
    block_service_account_keys(cloud)
    code, parent = cloud.query("projects", "describe", cloud.project, "--format=value(parent.type)")
    if code == 0 and parent.strip() != "organization":
        say("\n  Note: this project isn't in a Google Workspace organization. Sign-in still works, but IAP's")
        say("  OAuth client has to be set up once in the console first (Security > Identity-Aware Proxy).")
    say("\nDone. Next, from an app's repo folder: python3 scripts/setup.py app")
    say("Tip: set a budget alert in Billing > Budgets & alerts so a surprise bill can't happen.")


def setup_names(cloud: Cloud, cfg: AppConfig, args) -> Names:
    return Names(app=cfg.name, project=cloud.project, number=project_number(cloud, args.project_number),
                 region=cfg.region)


def roles_placeholders(roles_text: str) -> list[str]:
    """The template's example domain or addresses still in roles.yaml."""
    found: list[str] = []

    def walk(value):
        if isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, str) and is_example(value):
            found.append(value)

    walk(yaml.safe_load(roles_text) or {})
    return sorted(set(found))


def check_starting_settings(cfg: AppConfig, roles_text: str, args):
    """Stop if app.yaml or roles.yaml still has the template's examples, and
    suggest the person running setup as the first owner and admin."""
    if args.dry_run:
        return
    problems = []
    left = cfg.placeholders()
    if left:
        problems.append("app.yaml still has the template's example addresses: " + ", ".join(left) + ".")
    left = roles_placeholders(roles_text)
    if left:
        problems.append("roles.yaml still has the template's examples: " + ", ".join(left) + ".")
    if problems:
        raise SetupError(" ".join(problems) + starting_settings(signed_in_account()))


def cmd_app(cloud: Cloud, args):
    require_reviewed_code(args)
    cfg = AppConfig.load()
    roles_text = (ROOT / "roles.yaml").read_text()
    check_starting_settings(cfg, roles_text, args)
    owner, repo = github_repo(args.repo)
    n = setup_names(cloud, cfg, args)
    say(f"Setting up {cfg.title} ({cfg.name}) from {owner}/{repo} in {n.project}, {n.region}.")
    enable_apis(cloud)
    if cfg.apis:
        say("  Google APIs this app uses, from app.yaml:")
        cloud.do("services", "enable", *cfg.apis)
    registries(cloud, n)
    service_accounts(cloud, n, cfg)
    databases(cloud, n, cfg)
    secrets(cloud, n, cfg)
    services(cloud, n, cfg)
    access(cloud, n, cfg)
    deployers(cloud, n)
    connect_github(cloud, owner, repo, args.yes)
    triggers(cloud, n, owner, repo)
    step("First deploy of the live app")
    cloud.do("builds", "triggers", "run", n.trigger("live"), "--branch=main", check=False)
    next_steps(n, cfg, roles_text, cloud)


def live_address(cloud: Cloud, n: Names) -> str:
    """The live app's web address, or "" if Cloud Run doesn't have one yet."""
    code, out = cloud.query("run", "services", "describe", n.service("live"), f"--region={n.region}",
                            "--format=value(status.url)")
    url = out.strip()
    return url if code == 0 and url.startswith("https://") else ""


def how_to_open(n: Names, cfg: AppConfig, url: str):
    say(f"\nHow people open {cfg.title}:")
    if url:
        say(f"  {url}")
    else:
        say("  Its address appears once the first deploy finishes. To see it:")
        say(f"    gcloud run services describe {n.service('live')} --region {n.region} --format='value(status.url)'")
        say("  or open Cloud Run in the Google Cloud console and click " + n.service("live") + ".")
    say("  Share this link (bookmark it, or put it on your intranet). People sign in with their school")
    say("  Google account; only those in app.yaml's access get in. Previews have their own links, posted")
    say("  on each pull request.")


def roles_groups(roles_text: str) -> list[str]:
    """Google Groups that roles.yaml actually names (comments don't count)."""
    data = yaml.safe_load(roles_text) or {}
    found = list((data.get("guests") or {}).get("groups") or [])
    for rule in (data.get("roles") or {}).values():
        found += (rule or {}).get("groups") or []
    return found


def next_steps(n: Names, cfg: AppConfig, roles_text: str, cloud: Cloud | None = None):
    say("\nAlmost done.")
    how_to_open(n, cfg, live_address(cloud, n) if cloud is not None else "")
    say("\nNeeded:")
    say("  - When the first build finishes, run: python3 scripts/setup.py check")
    reason = ("roles.yaml names Google Groups" if roles_groups(roles_text)
              else "If the app uses Google Groups (for example for teams)")
    say(f"  - {reason}: in the Google Admin console, go to Account > Admin roles > Groups Reader >")
    say("    Assign service accounts, and add these two so the app can check membership:")
    for env in ENVS:
        say(f"      {n.runtime_sa(env)}")
    manual = [s for s in cfg.secrets if s not in cfg.generated]
    if cloud is not None and not cloud.dry_run:
        manual = [s for s in manual if secret_value(cloud, n.secret("live", s)) in (None, "unset")]
    say("\nOptional, when you turn on what they're for (the app works without them):")
    for s in manual:
        say(f"  - {s}")
        for line in cfg.explain(s):
            say(f"      {line}")
        say(f"      Then: python3 scripts/setup.py secret {s}")
    if cfg.google_scopes:
        say("  - People connecting their Google accounts: python3 scripts/setup.py google lists every step,")
        say("    with the exact addresses and permissions to paste into Google.")
    say("  - Let previews comment their link on pull requests, with a fine-grained GitHub token")
    say("    (this repo only, Pull requests: read and write): python3 scripts/setup.py secret github-comment-token")
    say("  - If you haven't yet: put your IT person or team in .github/CODEOWNERS and turn on the branch")
    say("    rules in docs/GITHUB.md.")


def cmd_access(cloud: Cloud, args):
    require_reviewed_code(args)
    cfg = AppConfig.load()
    access(cloud, setup_names(cloud, cfg, args), cfg)


def service_address(cloud: Cloud, n: Names, env: str) -> str:
    code, out = cloud.query("run", "services", "describe", n.service(env), f"--region={n.region}",
                            "--format=value(status.url)")
    return out.strip() if code == 0 and out.strip().startswith("https://") else ""


def cmd_google(cloud: Cloud, args):
    """Everything to set up in Google so people can connect their own accounts, with
    the exact values to paste, for this app."""
    cfg = AppConfig.load()
    if not cfg.google_scopes:
        say("app.yaml has no google_connect section, so this app doesn't ask people to connect Google.")
        return 0
    n = setup_names(cloud, cfg, args)
    live, preview = service_address(cloud, n, "live"), service_address(cloud, n, "preview")
    if not live or not preview:
        say("Run python3 scripts/setup.py app first: the app needs its web addresses before Google can be told them.")
        if not cloud.dry_run:
            return 1
        live, preview = live or "https://LIVE-ADDRESS", preview or "https://PREVIEW-ADDRESS"
    console = f"https://console.cloud.google.com/auth/clients?project={n.project}"
    say(f"\nLetting people connect their Google accounts to {cfg.title}")
    say("\n1. The consent screen (once per project; skip if another app set it up)")
    say(f"   https://console.cloud.google.com/auth/overview?project={n.project}")
    say("   Choose Get started. Audience: Internal (only people at your school). Fill in the app name")
    say("   and a support email, and save.")
    say("\n2. The permissions, under Data access > Add or remove scopes. Paste these:")
    for scope, why in cfg.google_scopes:
        say(f"     {scope}")
        say(f"       for {why}")
    say("   Google calls some of these sensitive or restricted. That's fine for an Internal app.")
    say("\n3. The app's OAuth client:")
    say(f"   {console}")
    say("   Create client > Web application. Name it after the app. Under Authorized redirect URIs, add both:")
    say(f"     {live}/google/callback")
    say(f"     {preview}/google/callback")
    say("   (If someone sees redirect_uri_mismatch, one of these is missing or mistyped.) Create, then copy")
    say("   the Client ID and Client secret.")
    say("\n4. Give them to the app (each asks for the value, hidden):")
    say("     python3 scripts/setup.py secret google_oauth_client_id")
    say("     python3 scripts/setup.py secret google_oauth_client_secret")
    say("   The key that encrypts each person's permission (google_token_key) is already made.")
    say("\n5. Turn on the Google APIs the app calls, if app.yaml's apis: doesn't already, and run")
    say("   python3 scripts/setup.py app again after any change to app.yaml.")
    say("\nPeople then connect from the app (it sends them to /google/connect). docs/GOOGLE.md has more.")
    return 0


def cmd_secret(cloud: Cloud, args):
    require_reviewed_code(args)
    cfg = AppConfig.load()
    n = setup_names(cloud, cfg, args)
    if args.name == "github-comment-token":
        targets = [n.comment_secret()]
    elif args.name in cfg.secrets:
        envs = {"live": ["live"], "preview": ["preview"], "both": list(ENVS)}[args.which]
        targets = [n.secret(env, args.name) for env in envs]
    else:
        raise SetupError(f"{args.name} isn't in app.yaml's secrets. Add it there (by pull request) first.")
    for line in ([] if args.name == "github-comment-token" else cfg.explain(args.name)):
        say(f"  {line}")
    # Typed at a hidden prompt, never on the command line, so it stays out of shell history.
    value = getpass.getpass(f"Value for {args.name} (hidden): ")
    if not value:
        raise SetupError("No value given; nothing changed.")
    for name in targets:
        cloud.do("secrets", "versions", "add", name, "--data-file=-", stdin=value)
    if args.name != "github-comment-token" and args.which in ("live", "both"):
        say("  Restarting the live app so it reads the new value.")
        cloud.do("run", "services", "update", n.service("live"), f"--region={n.region}",
                 "--update-labels=secret-changed=yes", check=False)
    say("Saved. The value never appears in GitHub or in build logs.")


def http_status(url: str) -> int:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    try:
        request = urllib.request.Request(url, headers={"Accept": "text/html"})
        return urllib.request.build_opener(NoRedirect).open(request, timeout=15).status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def cmd_check(cloud: Cloud, args) -> int:
    cfg = AppConfig.load()
    n = setup_names(cloud, cfg, args)
    problems = []

    def result(ok: bool, what: str, fix: str = ""):
        print(f"  {'ok ' if ok else 'NO '} {what}")
        if not ok:
            problems.append(f"{what}: {fix}" if fix else what)

    for env in ENVS:
        step(f"{env} copy")
        svc = cloud.json("run", "services", "describe", n.service(env), f"--region={n.region}")
        result(bool(svc), f"service {n.service(env)} exists", "run: python3 scripts/setup.py app")
        if not svc:
            continue
        iap_flag = svc.get("metadata", {}).get("annotations", {}).get("run.googleapis.com/iap-enabled")
        if iap_flag is not None:
            result(iap_flag == "true", "Google sign-in (IAP) is on", "run: python3 scripts/setup.py app")
        spec = svc.get("spec", {}).get("template", {}).get("spec", {})
        result(spec.get("serviceAccountName") == n.runtime_sa(env), f"runs as {n.runtime_sa(env)}")
        image = (spec.get("containers") or [{}])[0].get("image", "")
        if env == "live":
            result(PLACEHOLDER_IMAGE not in image, "the app (not the placeholder) is deployed",
                   f"check Cloud Build history for {n.trigger(env)}")
        url = svc.get("status", {}).get("url")
        if url:
            code = http_status(url)
            result(code in (302, 401), f"strangers are sent to sign in ({url} answered {code})",
                   "IAP may not be in front of the service")
        result(cloud.exists("firestore", "databases", "describe", f"--database={n.database(env)}"),
               f"database {n.database(env)} exists")
        result(cloud.exists("builds", "triggers", "describe", n.trigger(env)), f"trigger {n.trigger(env)} exists",
               "connect GitHub to Cloud Build, then run setup.py app")
        have = iap_members(cloud, n, env)
        wanted = set(cfg.access if env == "live" else cfg.preview_access)
        result(have == wanted, "who can open it matches app.yaml", "run: python3 scripts/setup.py access")
    step("Safety")
    db = n.database("live")
    live_db = cloud.json("firestore", "databases", "describe", f"--database={db}") or {}
    if live_db:
        result(live_db.get("deleteProtectionState") == "DELETE_PROTECTION_ENABLED",
               f"{db} can't be deleted by accident")
        result(live_db.get("pointInTimeRecoveryEnablement") == "POINT_IN_TIME_RECOVERY_ENABLED",
               f"{db} can be rewound up to 7 days", f"gcloud firestore databases update --database={db} --enable-pitr")
        backups = cloud.query("firestore", "backups", "schedules", "list", f"--database={db}", "--format=value(name)")
        result(bool(backups[1].strip()), f"{db} is backed up daily", "run: python3 scripts/setup.py app")
    for env in ENVS:
        for email in (n.runtime_sa(env), n.deploy_sa(env)):
            keys = cloud.query("iam", "service-accounts", "keys", "list", f"--iam-account={email}",
                               "--managed-by=user", "--format=value(name)")
            result(keys[0] == 0 and not keys[1].strip(), f"no downloadable keys for {email.split('@')[0]}",
                   "delete them: gcloud iam service-accounts keys list --iam-account=" + email)
        policy = cloud.json("run", "services", "get-iam-policy", n.service(env), f"--region={n.region}") or {}
        public = [m for b in policy.get("bindings", []) for m in b.get("members", [])
                  if m in ("allUsers", "allAuthenticatedUsers")]
        result(not public, f"{n.service(env)} can't be called without signing in",
               f"remove {', '.join(public)} from the service's Cloud Run Invoker role")
    for problem in extra_project_roles(cloud, n):
        result(False, problem, "remove it in IAM; the setup script never grants it")
    step("This repo")
    owners = (ROOT / ".github" / "CODEOWNERS")
    owner, _ = github_repo(args.repo)
    names_upstream = owners.exists() and "@hudson-harpertech" in owners.read_text() and owner != "hudson-harpertech"
    result(not names_upstream, "CODEOWNERS names your own IT person or team", "edit .github/CODEOWNERS")
    print()
    if problems:
        print(f"{len(problems)} thing(s) to fix:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("Everything checked is in place.")
    how_to_open(n, cfg, live_address(cloud, n))
    return 0


ALLOWED_PROJECT_ROLES = {"runtime": {"roles/datastore.user"}, "deploy": {"roles/logging.logWriter"}}


def extra_project_roles(cloud: Cloud, n: Names) -> list[str]:
    """Project-wide roles held by the app's accounts beyond what setup grants:
    someone widened them, by mistake or otherwise."""
    policy = cloud.json("projects", "get-iam-policy", n.project) or {}
    accounts = {f"serviceAccount:{n.runtime_sa(e)}": "runtime" for e in ENVS}
    accounts.update({f"serviceAccount:{n.deploy_sa(e)}": "deploy" for e in ENVS})
    found = []
    for b in policy.get("bindings", []):
        for member in b.get("members", []):
            kind = accounts.get(member)
            if not kind:
                continue
            allowed = b["role"] in ALLOWED_PROJECT_ROLES[kind]
            if kind == "runtime" and allowed and not b.get("condition"):
                found.append(f"{member.split(':')[1]} can reach every database, not just its own")
            elif not allowed:
                found.append(f"{member.split(':')[1]} has project-wide {b['role']}")
    return found


def cmd_remove(cloud: Cloud, args):
    require_reviewed_code(args)
    cfg = AppConfig.load()
    n = setup_names(cloud, cfg, args)
    say(f"This takes {cfg.title} offline: it deletes both build triggers and both services.")
    say("Its databases, secrets and service accounts are kept, so nothing is lost.")
    if not args.yes and input(f"Type the app's name ({cfg.name}) to go ahead: ").strip() != cfg.name:
        raise SetupError("Name didn't match; nothing changed.")
    for env in ENVS:
        cloud.do("builds", "triggers", "delete", n.trigger(env), check=False)
        cloud.do("run", "services", "delete", n.service(env), f"--region={n.region}", check=False)
    say("\nRemoved. To delete its data too, delete these in the console when you're sure:")
    for env in ENVS:
        say(f"  database {n.database(env)}, service accounts {n.runtime_sa(env)} and {n.deploy_sa(env)}")
    for s in cfg.secrets:
        say(f"  secrets {n.secret('live', s)} and {n.secret('preview', s)}")


COMMANDS = {"school": cmd_school, "app": cmd_app, "access": cmd_access, "secret": cmd_secret,
            "google": cmd_google, "check": cmd_check, "remove": cmd_remove}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("name", nargs="?", help="secret name, for the secret command")
    parser.add_argument("--project", help="Google Cloud project ID (default: gcloud's current project)")
    parser.add_argument("--project-number", help=argparse.SUPPRESS)
    parser.add_argument("--repo", help="GitHub repo as OWNER/NAME (default: this folder's origin)")
    parser.add_argument("--which", choices=["live", "preview", "both"], default="both",
                        help="secret: which copy gets the value (default both)")
    parser.add_argument("--allow-unreviewed", action="store_true",
                        help="run even though this isn't the reviewed copy on main (not recommended)")
    parser.add_argument("--dry-run", action="store_true", help="print the commands without running them")
    parser.add_argument("--yes", action="store_true", help="don't stop to ask")
    args = parser.parse_args(argv)
    if args.command == "secret" and not args.name:
        parser.error("secret needs a NAME")
    try:
        cloud = Cloud(current_project(args.project), dry_run=args.dry_run)
        if args.dry_run and not args.project_number:
            args.project_number = "PROJECT_NUMBER"
        result = COMMANDS[args.command](cloud, args)
        return result if isinstance(result, int) else 0
    except SetupError as e:
        print(f"\n{e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
