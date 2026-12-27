import pytest
from flask import Flask

from school_apps.flask import SchoolApps, SetupError, current_user, require_role
from school_apps.groups import StaticGroups
from school_apps.roles import RolesConfig

from .conftest import AUDIENCE

ROLES = RolesConfig.parse({
    "roles": {
        "admin": {"users": ["it@school.org"]},
        "teacher": {"groups": ["faculty@school.org"]},
    },
})
GROUPS = StaticGroups({"faculty@school.org": {"ms.lee@school.org"}})


def make_app(**kwargs):
    app = Flask(__name__)
    SchoolApps(app, roles=ROLES, **kwargs)

    @app.get("/")
    def home():
        return f"hello {current_user.email}"

    @app.post("/settings")
    @require_role("admin")
    def settings():
        return "saved"

    @app.get("/api/me")
    def me():
        return {"email": current_user.email, "roles": sorted(current_user.roles)}

    return app.test_client()


@pytest.fixture
def client(verifier):
    return make_app(sign_in=verifier, groups=GROUPS, environ={})


def signed(iap, email):
    return {"X-Goog-IAP-JWT-Assertion": iap.token(email=email)}


def test_signed_in_person_with_a_role(client, iap):
    r = client.get("/", headers=signed(iap, "ms.lee@school.org"))
    assert r.status_code == 200 and r.text == "hello ms.lee@school.org"


def test_no_header_is_401(client):
    assert client.get("/").status_code == 401


def test_plain_email_header_is_ignored(client):
    r = client.get("/", headers={"X-Goog-Authenticated-User-Email": "accounts.google.com:it@school.org"})
    assert r.status_code == 401


def test_signed_in_without_a_role_is_403(client, iap):
    assert client.get("/", headers=signed(iap, "parent@school.org")).status_code == 403


SAME_SITE = {"Origin": "http://localhost"}


def test_require_role(client, iap):
    assert client.post("/settings", headers={**signed(iap, "ms.lee@school.org"), **SAME_SITE}).status_code == 403
    assert client.post("/settings", headers={**signed(iap, "it@school.org"), **SAME_SITE}).status_code == 200


@pytest.mark.parametrize("source", [
    {},                                                   # no Origin or Referer
    {"Origin": "https://evil.example"},
    {"Origin": "null"},
    {"Referer": "https://evil.example/page"},
    {"Origin": "http://localhost.evil.example"},
])
def test_cross_site_changes_are_refused(client, iap, source):
    assert client.post("/settings", headers={**signed(iap, "it@school.org"), **source}).status_code == 403


def test_same_site_referer_is_accepted(client, iap):
    headers = {**signed(iap, "it@school.org"), "Referer": "http://localhost/settings"}
    assert client.post("/settings", headers=headers).status_code == 200


def test_security_headers(client, iap):
    r = client.get("/", headers=signed(iap, "ms.lee@school.org"))
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store"
    assert "max-age" in r.headers["Strict-Transport-Security"]
    assert "camera=()" in r.headers["Permissions-Policy"]


def test_oversized_requests_are_refused(client, iap):
    headers = {**signed(iap, "it@school.org"), **SAME_SITE}
    r = client.post("/settings", headers=headers, data=b"x" * (3 * 1024 * 1024),
                    content_type="application/octet-stream")
    assert r.status_code == 413


def test_refusals_carry_security_headers(client):
    r = client.get("/")
    assert r.status_code == 401 and r.headers["X-Frame-Options"] == "DENY"


def test_api_refusals_are_json(client):
    r = client.get("/api/me")
    assert r.status_code == 401 and "error" in r.json


def test_another_apps_token_is_refused(client, iap):
    other = iap.token(email="it@school.org", audience=AUDIENCE.replace("demo-app", "other-app"))
    assert client.get("/", headers={"X-Goog-IAP-JWT-Assertion": other}).status_code == 401


def test_dev_sign_in_locally():
    c = make_app(environ={"SIGN_IN": "dev", "DEV_USER": "ms.lee@school.org", "DEV_GROUPS": "faculty@school.org"})
    assert c.get("/api/me").json == {"email": "ms.lee@school.org", "roles": ["teacher"]}


@pytest.mark.parametrize("env", [{"K_SERVICE": "demo-app"}, {"CLOUD_RUN_JOB": "nightly"}])
def test_dev_sign_in_refuses_to_start_on_cloud_run(env):
    with pytest.raises(SetupError, match="Cloud Run"):
        make_app(environ={"SIGN_IN": "dev", "DEV_USER": "x@school.org", **env})


def test_iap_mode_needs_an_audience():
    with pytest.raises(ValueError, match="IAP_AUDIENCE"):
        make_app(environ={})


def test_unknown_mode_refuses_to_start():
    with pytest.raises(SetupError):
        make_app(environ={"SIGN_IN": "off"})


# --- Request sizes and JSON APIs ---------------------------------------------------------------

from flask import Blueprint, request  # noqa: E402

from school_apps.flask import MB, accepts_upload, json_api, request_limit  # noqa: E402


def api_app(verifier, **kwargs):
    app = Flask(__name__)
    SchoolApps(app, roles=ROLES, sign_in=verifier, groups=GROUPS, environ={}, **kwargs)
    bp = json_api(Blueprint("api", __name__, url_prefix="/api"))

    @bp.post("/notes")
    def add_note():
        return {"saved": request.get_json()["text"]}

    @bp.delete("/notes/<n>")
    def delete_note(n):
        return {"deleted": n}

    @bp.post("/files")
    @request_limit(5 * MB)
    @accepts_upload
    def upload():
        return {"size": len(request.files["file"].read())}

    @bp.get("/admin")
    @require_role("admin")
    def admin():
        return {"ok": True}

    app.register_blueprint(bp)

    @app.post("/form")
    def form():
        return "ok"

    return app.test_client()


def as_lee(iap, **extra):
    return {**signed(iap, "ms.lee@school.org"), **SAME_SITE, **extra}


def upload(c, iap, size, header=True):
    import io
    headers = as_lee(iap, **({"X-Upload": "1"} if header else {}))
    return c.post("/api/files", data={"file": (io.BytesIO(b"x" * size), "a.pdf")}, headers=headers,
                  content_type="multipart/form-data")


def test_requests_are_limited_to_2_mb_unless_a_view_allows_more(verifier, iap):
    c = api_app(verifier)
    assert c.post("/form", data={"x": "y" * (3 * MB)}, headers=as_lee(iap)).status_code == 413
    assert upload(c, iap, 3 * MB).json == {"size": 3 * MB}
    r = upload(c, iap, 6 * MB)
    assert r.status_code == 413 and r.json == {"error": "That's too big to send."}


def test_the_app_can_choose_its_own_limit(verifier, iap):
    c = api_app(verifier, request_limit=8 * MB)
    assert c.post("/form", data={"x": "y" * (3 * MB)}, headers=as_lee(iap)).status_code == 200


def test_json_api_takes_changes_only_as_json(verifier, iap):
    c = api_app(verifier)
    assert c.post("/api/notes", json={"text": "hi"}, headers=as_lee(iap)).json == {"saved": "hi"}
    r = c.post("/api/notes", data={"text": "hi"}, headers=as_lee(iap))  # what a form on another site sends
    assert r.status_code == 415 and r.json["error"] == "Send changes as JSON."
    r = c.post("/api/notes", data="text=hi", content_type="text/plain", headers=as_lee(iap))
    assert r.status_code == 415
    assert c.delete("/api/notes/7", headers=as_lee(iap)).json == {"deleted": "7"}  # no body is fine


def test_uploads_need_the_header_another_site_cant_send(verifier, iap):
    c = api_app(verifier)
    assert upload(c, iap, 10, header=False).status_code == 415
    assert upload(c, iap, 10).status_code == 200


def test_json_api_errors_are_json(verifier, iap):
    c = api_app(verifier)
    r = c.get("/api/admin", headers=signed(iap, "ms.lee@school.org"))
    assert r.status_code == 403 and "don't have access" in r.json["error"]
    r = c.post("/api/notes", json={"text": "hi"}, headers=signed(iap, "ms.lee@school.org"))  # no Origin
    assert r.status_code == 403 and r.is_json
    with pytest.raises(ValueError):
        request_limit(0)
