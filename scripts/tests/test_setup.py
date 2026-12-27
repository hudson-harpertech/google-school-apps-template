"""Tests for scripts/setup.py. They run it in --dry-run mode and check the
gcloud commands it would run, especially that the preview copy and its
deploy account can never reach the live copy."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "setup.py"
spec = importlib.util.spec_from_file_location("setup_script", SCRIPT)
setup = importlib.util.module_from_spec(spec)
sys.modules["setup_script"] = setup
spec.loader.exec_module(setup)

GOOD = {"name": "hello-school", "title": "Hello", "owner": "it@example.edu", "region": "us-west1",
        "access": ["group:staff@example.edu"], "preview_access": ["user:it@example.edu"],
        "secrets": ["api_key"]}


@pytest.mark.parametrize("change", [
    {"name": "Hello"}, {"name": "ab"}, {"name": "a" * 23}, {"name": "hello--school"}, {"name": "hello-"},
    {"access": []}, {"access": ["staff@example.edu"]}, {"access": ["group:staff"]},
    {"secrets": ["API-KEY"]}, {"owner": ""}, {"preview_access": ["domain:example.edu"]}, {"access": ["domain:"]},
])
def test_bad_app_yaml_is_rejected(change):
    with pytest.raises(setup.SetupError):
        setup.AppConfig.parse({**GOOD, **change})


def test_placeholders_are_spotted():
    cfg = setup.AppConfig.parse({**GOOD, "owner": "owner@school.org"})
    assert cfg.placeholders() == ["owner@school.org"]
    assert setup.AppConfig.parse(GOOD).placeholders() == []
    assert setup.AppConfig.parse({**GOOD, "owner": "it@myschool.org"}).placeholders() == []


def test_this_repos_app_yaml_is_valid():
    # Checks your real app.yaml, whatever the app is called.
    cfg = setup.AppConfig.load()
    assert setup.NAME.match(cfg.name)


def test_names_fit_google_limits():
    n = setup.Names(app="a" * 22, project="p", number="1", region="us-west1")
    for env in setup.ENVS:
        for email in (n.runtime_sa(env), n.deploy_sa(env)):
            assert 6 <= len(email.split("@")[0]) <= 30
        assert 4 <= len(n.database(env)) <= 63


def test_database_condition_cannot_reach_a_sibling():
    n = setup.Names(app="abc", project="p", number="1", region="r")
    live = n.database_condition("live")
    assert '"projects/p/databases/abc-live"' in live
    assert 'startsWith("projects/p/databases/abc-live/")' in live  # trailing slash: not abc-live-2


def dry_run(tmp_path, monkeypatch, command="app", extra=()):
    cloud = setup.Cloud("demo-project", dry_run=True)
    args = setup.argparse.Namespace(command=command, name=None, project="demo-project", project_number="42",
                                    repo="school/hello", which="both", dry_run=True, yes=True,
                                    allow_unreviewed=False)
    for k, v in extra:
        setattr(args, k, v)
    monkeypatch.setattr(setup.AppConfig, "load", classmethod(lambda cls, path=None: cls.parse(GOOD)))
    setup.COMMANDS[command](cloud, args)
    return [" ".join(c) for c in cloud.done]


def find(cmds, *parts):
    return [c for c in cmds if all(p in c for p in parts)]


def test_app_setup_keeps_preview_away_from_live(tmp_path, monkeypatch):
    cmds = dry_run(tmp_path, monkeypatch)
    pdeploy = "serviceAccount:hello-school-pdeploy@demo-project.iam.gserviceaccount.com"
    deploy = "serviceAccount:hello-school-deploy@demo-project.iam.gserviceaccount.com"

    # The preview deploy account is bound only to preview things.
    for c in find(cmds, pdeploy):
        assert ("hello-school-preview" in c or "school-apps-preview" in c or "github-comment-token" in c
                or "roles/logging.logWriter" in c), c
    # The live deploy account is bound only to live things.
    for c in find(cmds, deploy):
        assert "preview" not in c and "github-comment-token" not in c, c
    # Neither deploy account gets project-wide Cloud Run, IAM or data roles.
    for c in find(cmds, "projects add-iam-policy-binding"):
        if "-deploy@" in c or "-pdeploy@" in c:
            assert "roles/logging.logWriter" in c, c


def test_each_copy_reaches_only_its_own_database(tmp_path, monkeypatch):
    cmds = dry_run(tmp_path, monkeypatch)
    for env in ("live", "preview"):
        [binding] = find(cmds, "roles/datastore.user", f"hello-school-{env}@")
        assert f"databases/hello-school-{env}" in binding
        other = "preview" if env == "live" else "live"
        assert f"databases/hello-school-{other}" not in binding


def test_services_are_behind_sign_in(tmp_path, monkeypatch):
    cmds = dry_run(tmp_path, monkeypatch)
    for env, svc in (("live", "hello-school"), ("preview", "hello-school-preview")):
        [deploy] = find(cmds, f"run deploy {svc} ")
        assert "--iap" in deploy and "--no-allow-unauthenticated" in deploy
        assert f"IAP_AUDIENCE=/projects/42/locations/us-west1/services/{svc}" in deploy
        assert f"--service-account=hello-school-{env}@" in deploy
        assert find(cmds, f"add-iam-policy-binding {svc} ", "gcp-sa-iap", "roles/run.invoker")
    assert "API_KEY=hello-school-api_key:latest" in find(cmds, "run deploy hello-school ")[0]
    assert "API_KEY=hello-school-preview-api_key:latest" in find(cmds, "run deploy hello-school-preview ")[0]


def test_triggers_use_the_right_accounts(tmp_path, monkeypatch):
    cmds = dry_run(tmp_path, monkeypatch)
    [prod] = find(cmds, "triggers create github", "--name=hello-school-prod")
    [preview] = find(cmds, "triggers create github", "--name=hello-school-preview")
    assert "--branch-pattern=^main$" in prod and "hello-school-deploy@" in prod
    assert "--pull-request-pattern=^main$" in preview and "hello-school-pdeploy@" in preview
    assert "COMMENTS_ENABLED_FOR_EXTERNAL_CONTRIBUTORS_ONLY" in preview
    assert "deploy/cloudbuild-preview.yaml" in preview and "deploy/cloudbuild-prod.yaml" in prod


def test_access_matches_app_yaml(tmp_path, monkeypatch):
    cmds = dry_run(tmp_path, monkeypatch, command="access")
    assert find(cmds, "iap web add-iam-policy-binding", "group:staff@example.edu", "--service=hello-school ")
    assert find(cmds, "iap web add-iam-policy-binding", "user:it@example.edu", "--service=hello-school-preview")
    assert not find(cmds, "group:staff@example.edu", "--service=hello-school-preview")


def test_secret_must_be_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(setup.getpass, "getpass", lambda prompt: "s3cret")
    with pytest.raises(setup.SetupError, match="isn't in app.yaml"):
        dry_run(tmp_path, monkeypatch, command="secret", extra=[("name", "other")])
    cmds = dry_run(tmp_path, monkeypatch, command="secret", extra=[("name", "api_key")])
    assert not any("s3cret" in c for c in cmds)  # the value goes in on stdin, never in a command
    assert find(cmds, "secrets versions add hello-school-api_key")
    assert find(cmds, "secrets versions add hello-school-preview-api_key")


def test_github_repo_parsing():
    assert setup.github_repo("https://github.com/a/b.git") == ("a", "b")
    assert setup.github_repo("git@github.com:a/b.git") == ("a", "b")
    assert setup.github_repo("a/b") == ("a", "b")


def test_live_database_is_protected_and_backed_up(tmp_path, monkeypatch):
    cmds = dry_run(tmp_path, monkeypatch)
    [live] = find(cmds, "firestore databases create", "--database=hello-school-live")
    assert "--delete-protection" in live and "--enable-pitr" in live
    assert find(cmds, "backups schedules create", "--database=hello-school-live", "--recurrence=daily")


def test_school_blocks_service_account_keys(tmp_path, monkeypatch):
    cmds = dry_run(tmp_path, monkeypatch, command="school")
    assert find(cmds, "org-policies enable-enforce iam.disableServiceAccountKeyCreation")
    assert find(cmds, "org-policies enable-enforce iam.disableServiceAccountKeyUpload")


class Fake:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.returncode = stdout, returncode


@pytest.mark.parametrize("head, main, dirty, ok", [
    ("abc", "abc", "", True),
    ("abc", "def", "", False),        # a branch, fork or old commit
    ("abc", "abc", " M scripts/setup.py", False),  # edited locally
])
def test_setup_runs_only_from_reviewed_main(monkeypatch, head, main, dirty, ok):
    answers = {"HEAD": head, "origin/main": main}

    def run(cmd, capture_output=True, text=True):
        if "rev-parse" in cmd:
            return Fake(answers[cmd[-1]])
        if "status" in cmd:
            return Fake(dirty)
        return Fake()

    monkeypatch.setattr(setup.subprocess, "run", run)
    args = setup.argparse.Namespace(dry_run=False, allow_unreviewed=False)
    if ok:
        setup.require_reviewed_code(args)
    else:
        with pytest.raises(setup.SetupError, match="reviewed"):
            setup.require_reviewed_code(args)
        args.allow_unreviewed = True
        setup.require_reviewed_code(args)


def test_widened_permissions_are_spotted():
    n = setup.Names(app="hello", project="p", number="1", region="r")

    class Cloud(setup.Cloud):
        def json(self, *args):
            return {"bindings": [
                {"role": "roles/datastore.user", "members": [f"serviceAccount:{n.runtime_sa('live')}"],
                 "condition": {"expression": "..."}},
                {"role": "roles/logging.logWriter", "members": [f"serviceAccount:{n.deploy_sa('preview')}"]},
                {"role": "roles/datastore.user", "members": [f"serviceAccount:{n.runtime_sa('preview')}"]},
                {"role": "roles/run.admin", "members": [f"serviceAccount:{n.deploy_sa('preview')}"]},
                {"role": "roles/owner", "members": ["user:it@example.edu"]},
            ]}

    found = setup.extra_project_roles(Cloud("p"), n)
    assert len(found) == 2
    assert any("every database" in f and "hello-preview" in f for f in found)
    assert any("roles/run.admin" in f for f in found)


def test_extra_apis_from_app_yaml(tmp_path, monkeypatch):
    with pytest.raises(setup.SetupError, match="Google API"):
        setup.AppConfig.parse({**GOOD, "apis": ["evil.example.com"]})
    monkeypatch.setattr(setup.AppConfig, "load",
                        classmethod(lambda cls, path=None: cls.parse({**GOOD, "apis": ["calendar-json.googleapis.com"]})))
    cloud = setup.Cloud("demo-project", dry_run=True)
    args = setup.argparse.Namespace(command="app", name=None, project="demo-project", project_number="42",
                                    repo="school/hello", which="both", dry_run=True, yes=True, allow_unreviewed=False)
    setup.cmd_app(cloud, args)
    assert any("services enable calendar-json.googleapis.com" in " ".join(c) for c in cloud.done)


def test_example_settings_suggest_the_person_running_setup(monkeypatch):
    monkeypatch.setattr(setup.subprocess, "run", lambda cmd, **kw: Fake("pat@myschool.edu\n"))
    cfg = setup.AppConfig.parse({**GOOD, "owner": "owner@school.org"})
    args = setup.argparse.Namespace(dry_run=False)
    with pytest.raises(setup.SetupError) as e:
        setup.check_starting_settings(cfg, "domain: school.org\n", args)
    msg = str(e.value)
    assert "owner@school.org" in msg and "roles.yaml still has the template's examples: school.org" in msg
    assert "owner: pat@myschool.edu" in msg and "- user:pat@myschool.edu" in msg
    assert "domain: myschool.edu" in msg
    # Real settings pass, and nothing is suggested for a robot account.
    setup.check_starting_settings(setup.AppConfig.parse(GOOD), "domain: example.edu\n", args)
    monkeypatch.setattr(setup.subprocess, "run", lambda cmd, **kw: Fake("ci@p.iam.gserviceaccount.com"))
    assert setup.signed_in_account() == ""


def test_roles_placeholders():
    assert setup.roles_placeholders("domain: school.org\nroles:\n  admin:\n    users: [a@school.org]\n") == \
        ["a@school.org", "school.org"]
    assert setup.roles_placeholders("domain: myschool.org\nroles:\n  admin:\n    users: [a@myschool.org]\n") == []


def test_permission_clashes_are_retried(monkeypatch):
    results = [Fake(returncode=1), Fake(returncode=1), Fake()]
    errors = ["ERROR: There were concurrent policy changes. Please retry the whole read-modify-write",
              "ERROR: The request's ETag did not match the current policy's ETag", ""]
    calls, waits = [], []

    def run(cmd, input=None, text=True, capture_output=True):
        calls.append(cmd)
        r = results[len(calls) - 1]
        r.stderr = errors[len(calls) - 1]
        return r

    monkeypatch.setattr(setup.subprocess, "run", run)
    monkeypatch.setattr(setup.time, "sleep", waits.append)
    cloud = setup.Cloud("p")
    assert cloud.do("projects", "add-iam-policy-binding", "p", "--member=user:a@b.edu", "--role=r") == 0
    assert len(calls) == 3 and waits == [5, 15]
    assert setup.Cloud._transient(["add-iam-policy-binding"],
                                  "ERROR: Service account a-live@p.iam.gserviceaccount.com does not exist.")


def test_real_errors_are_not_retried(monkeypatch):
    calls = []

    def run(cmd, input=None, text=True, capture_output=True):
        calls.append(cmd)
        r = Fake(returncode=1)
        r.stderr = "ERROR: Group staff@example.edu does not exist."
        return r

    monkeypatch.setattr(setup.subprocess, "run", run)
    monkeypatch.setattr(setup.time, "sleep", lambda s: None)
    with pytest.raises(setup.SetupError, match="does not exist"):
        setup.Cloud("p").do("projects", "add-iam-policy-binding", "p", "--member=group:staff@example.edu")
    assert len(calls) == 1
    # Other commands are never retried, even with a clash message.
    calls.clear()
    with pytest.raises(setup.SetupError):
        setup.Cloud("p").do("run", "deploy", "x")
    assert len(calls) == 1


def test_generated_secrets_get_their_own_random_key(monkeypatch):
    cfg = setup.AppConfig.parse({**GOOD, "generated_secrets": ["token_key"]})
    assert cfg.secrets == ["api_key", "token_key"] and cfg.generated == ["token_key"]
    with pytest.raises(setup.SetupError, match="not both"):
        setup.AppConfig.parse({**GOOD, "generated_secrets": ["api_key"]})

    created = {}

    class Cloud(setup.Cloud):
        def exists(self, *args):
            return False

        def do(self, *args, stdin=None, check=True):
            if args[:2] == ("secrets", "create"):
                created[args[2]] = stdin
            return 0

    n = setup.Names(app="hello", project="p", number="1", region="r")
    setup.secrets(Cloud("p"), n, cfg)
    live, preview = created["hello-token_key"], created["hello-preview-token_key"]
    assert live != preview and len(setup.base64.b64decode(live)) == 32
    assert created["hello-api_key"] == "unset"  # people still type these in


def test_unset_generated_secret_is_filled_in(monkeypatch):
    cfg = setup.AppConfig.parse({**GOOD, "secrets": [], "generated_secrets": ["token_key"]})
    added = []

    class Cloud(setup.Cloud):
        def exists(self, *args):
            return True

        def query(self, *args):
            return 0, "unset\n"

        def do(self, *args, stdin=None, check=True):
            if args[:3] == ("secrets", "versions", "add"):
                added.append((args[3], stdin))
            return 0

    setup.secrets(Cloud("p"), setup.Names(app="hello", project="p", number="1", region="r"), cfg)
    assert [a[0] for a in added] == ["hello-token_key", "hello-preview-token_key"]
    assert all(v != "unset" for _, v in added)


def test_next_steps_ignores_commented_groups(capsys):
    n = setup.Names(app="hello", project="p", number="1", region="r")
    cfg = setup.AppConfig.parse({**GOOD, "generated_secrets": ["token_key"]})
    setup.next_steps(n, cfg, "domain: a.edu\nroles:\n  admin: {}\n# guests:\n#   groups: [g@a.edu]\n")
    out = capsys.readouterr().out
    assert "If the app uses Google Groups" in out and "roles.yaml names" not in out
    assert "secret api_key" in out and "secret token_key" not in out
    setup.next_steps(n, cfg, "roles:\n  staff:\n    groups: [staff@a.edu]\n")
    assert "roles.yaml names Google Groups" in capsys.readouterr().out


def test_secrets_can_say_what_theyre_for(capsys):
    cfg = setup.AppConfig.parse({**GOOD, "secrets": [
        "api_key",
        {"name": "slack_token", "for": "Slack messages\x1b[2J when tasks change", "how": 'docs/APP.md, "Slack"'},
    ]})
    assert cfg.secrets == ["api_key", "slack_token"]
    assert cfg.explain("slack_token") == ["For: Slack messages[2J when tasks change",  # no terminal escapes
                                          'How to get it: docs/APP.md, "Slack"']
    assert cfg.explain("api_key") == []
    with pytest.raises(setup.SetupError, match="name, for and how"):
        setup.AppConfig.parse({**GOOD, "secrets": [{"name": "x_key", "value": "oops"}]})
    with pytest.raises(setup.SetupError, match="secret name"):
        setup.AppConfig.parse({**GOOD, "secrets": [{"for": "no name"}]})

    setup.next_steps(setup.Names(app="hello", project="p", number="1", region="r"), cfg, "domain: a.edu\n")
    out = capsys.readouterr().out
    assert "  - slack_token\n      For: Slack messages" in out
    assert "Then: python3 scripts/setup.py secret slack_token" in out


def test_setup_says_how_to_open_the_app(capsys):
    n = setup.Names(app="hello", project="p", number="1", region="us-west1")
    cfg = setup.AppConfig.parse(GOOD)

    class Cloud(setup.Cloud):
        def query(self, *args):
            return 0, "https://hello-1.us-west1.run.app\n"

    setup.next_steps(n, cfg, "domain: a.edu\n", Cloud("p"))
    out = capsys.readouterr().out
    assert "How people open Hello:\n  https://hello-1.us-west1.run.app" in out
    setup.next_steps(n, cfg, "domain: a.edu\n")  # before the first deploy: say where to find it
    assert "gcloud run services describe hello --region us-west1" in capsys.readouterr().out


def test_access_can_be_a_whole_domain(tmp_path, monkeypatch):
    cfg = setup.AppConfig.parse({**GOOD, "access": ["domain:example.edu"]})
    assert cfg.access == ["domain:example.edu"]
    assert setup.AppConfig.parse({**GOOD, "access": ["domain:school.org"]}).placeholders() == ["domain:school.org"]


def test_indexes_from_app_yaml(monkeypatch):
    for bad in ({"collection": "tasks", "fields": ["a"]}, {"collection": "tasks", "fields": ["a", "b; rm -rf"]},
                {"collection": "a b", "fields": ["a", "b"]}):
        with pytest.raises(setup.SetupError, match="index"):
            setup.AppConfig.parse({**GOOD, "indexes": [bad]})
    wanted = {**GOOD, "indexes": [{"collection": "tasks", "fields": ["people array", "due desc"]}]}
    monkeypatch.setattr(setup.AppConfig, "load", classmethod(lambda cls, path=None: cls.parse(wanted)))
    cloud = setup.Cloud("demo-project", dry_run=True)
    args = setup.argparse.Namespace(command="app", name=None, project="demo-project", project_number="42",
                                    repo="school/hello", which="both", dry_run=True, yes=True, allow_unreviewed=False)
    setup.cmd_app(cloud, args)
    made = [" ".join(c) for c in cloud.done if "indexes composite create" in " ".join(c)]
    assert len(made) == 2  # live and preview
    for env, c in zip(("live", "preview"), made):
        assert f"--database=hello-school-{env}" in c and "--collection-group=tasks" in c
        assert "field-path=people,array-config=contains" in c and "field-path=due,order=descending" in c


CAL = "https://www.googleapis.com/auth/calendar.app.created"


def test_google_connect_brings_its_secrets(monkeypatch):
    cfg = setup.AppConfig.parse({**GOOD, "google_connect": {"scopes": [{"scope": CAL, "for": "your calendar"}]}})
    assert {"google_oauth_client_id", "google_oauth_client_secret", "google_token_key"} <= set(cfg.secrets)
    assert cfg.generated == ["google_token_key"] and cfg.google_scopes == [(CAL, "your calendar")]
    assert any("setup.py google" in line for line in cfg.explain("google_oauth_client_id"))
    for bad in ({"scope": "calendar", "for": "x"}, {"scope": CAL}, {"scope": CAL + "; rm -rf /", "for": "x"}):
        with pytest.raises(setup.SetupError, match="google_connect"):
            setup.AppConfig.parse({**GOOD, "google_connect": {"scopes": [bad]}})
    with pytest.raises(setup.SetupError, match="comes with google_connect"):
        setup.AppConfig.parse({**GOOD, "secrets": ["google_token_key"],
                               "google_connect": {"scopes": [{"scope": CAL, "for": "x"}]}})


def test_google_command_prints_the_exact_addresses_and_permissions(monkeypatch, capsys):
    wanted = {**GOOD, "google_connect": {"scopes": [{"scope": CAL, "for": "your calendar"}]}}
    monkeypatch.setattr(setup.AppConfig, "load", classmethod(lambda cls, path=None: cls.parse(wanted)))
    cloud = setup.Cloud("demo-project", dry_run=True)
    urls = {"hello-school": "https://hello-school-42.us-west1.run.app",
            "hello-school-preview": "https://hello-school-preview-42.us-west1.run.app"}
    monkeypatch.setattr(cloud, "query", lambda *a: (0, urls.get(a[3], "")) if a[:3] == ("run", "services", "describe") else (1, ""))
    args = setup.argparse.Namespace(command="google", name=None, project="demo-project", project_number="42",
                                    repo="school/hello", which="both", dry_run=True, yes=True, allow_unreviewed=False)
    assert setup.cmd_google(cloud, args) == 0
    out = capsys.readouterr().out
    assert "https://hello-school-42.us-west1.run.app/google/callback" in out
    assert "https://hello-school-preview-42.us-west1.run.app/google/callback" in out
    assert CAL in out and "your calendar" in out and "Internal" in out
    assert "setup.py secret google_oauth_client_secret" in out
    assert not cloud.done  # it only reads
