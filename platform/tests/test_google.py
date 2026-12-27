"""Each person's Google connection: connecting, keeping the permission safe,
using it, and the addresses that do it. Google itself is played by FakeGoogle."""

import base64
import hashlib
import os
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask

from school_apps.flask import SchoolApps
from school_apps.google import (ConnectError, GoogleConnection, NotConnected, Scope, TokenBox, google_routes,
                                scopes_from_app_yaml)
from school_apps.roles import RolesConfig
from school_apps.store import MemoryStore, now

CAL = "https://www.googleapis.com/auth/calendar.app.created"
FILES = "https://www.googleapis.com/auth/drive.file"
SCOPES = [Scope(CAL, "your calendar"), Scope(FILES, "files the app makes")]
KEY = base64.b64encode(os.urandom(32)).decode()


class Response:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}
        self.content = b"x" if body is not None else b""

    def json(self):
        return self._body


class FakeGoogle:
    def __init__(self, scope=f"{CAL} {FILES}"):
        self.scope, self.calls, self.refresh_ok, self.api_status = scope, [], True, [200]
        self.challenge = None

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url, data))
        if url.endswith("/token") and data["grant_type"] == "authorization_code":
            digest = base64.urlsafe_b64encode(hashlib.sha256(data["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if digest != self.challenge or data["code"] != "good-code":
                return Response(400, {"error": "invalid_grant"})
            return Response(200, {"access_token": "at-1", "refresh_token": "rt-secret", "expires_in": 3600, "scope": self.scope})
        if url.endswith("/token"):
            if not self.refresh_ok:
                return Response(400, {"error": "invalid_grant"})
            return Response(200, {"access_token": "at-2", "expires_in": 3600})
        return Response(200, {})  # revoke

    def request(self, method, url, headers=None, timeout=None, **kw):
        self.calls.append((method, url, headers))
        return Response(self.api_status.pop(0) if len(self.api_status) > 1 else self.api_status[0], {"ok": True})


def connect(google, fake, who="kim@school.org", then="/settings"):
    url = google.start(who, "https://app.example/google/callback", then)
    q = parse_qs(urlsplit(url).query)
    fake.challenge = q["code_challenge"][0]
    return google.finish(who, q["state"][0], "good-code"), q


@pytest.fixture
def setup():
    store, fake = MemoryStore(), FakeGoogle()
    return GoogleConnection(store, "client-id", "client-secret", KEY, SCOPES, session=fake), store, fake


def test_connecting_asks_only_for_app_yaml_permissions(setup):
    google, store, fake = setup
    (granted, then), q = connect(google, fake)
    assert q["scope"][0].split() == [CAL, FILES] and q["code_challenge_method"] == ["S256"]
    assert q["access_type"] == ["offline"] and q["login_hint"] == ["kim@school.org"]
    assert granted == [CAL, FILES] and then == "/settings"
    assert google.connected("kim@school.org") and google.missing("kim@school.org") == []


def test_the_lasting_permission_is_encrypted_and_tied_to_the_person(setup):
    google, store, fake = setup
    connect(google, fake)
    saved = store.get("google_links", "kim@school.org")
    assert "rt-secret" not in str(saved)
    box = TokenBox(KEY)
    assert box.open(saved["token"], "kim@school.org") == "rt-secret"
    with pytest.raises(Exception):
        box.open(saved["token"], "lee@school.org")  # copied to someone else's record, it won't open
    with pytest.raises(ValueError):
        TokenBox("too-short")


def test_only_the_person_who_started_can_finish_in_time(setup):
    google, store, fake = setup
    url = google.start("kim@school.org", "https://app.example/google/callback")
    q = parse_qs(urlsplit(url).query)
    fake.challenge = q["code_challenge"][0]
    with pytest.raises(ConnectError, match="wasn't yours"):
        google.finish("lee@school.org", q["state"][0], "good-code")
    with pytest.raises(ConnectError):  # the state was used up by that attempt
        google.finish("kim@school.org", q["state"][0], "good-code")
    url = google.start("kim@school.org", "https://app.example/google/callback")
    state = parse_qs(urlsplit(url).query)["state"][0]
    store.update("google_states", state, {"at": now() - timedelta(minutes=11)})
    with pytest.raises(ConnectError, match="expired"):
        google.finish("kim@school.org", state, "good-code")


def test_ticking_nothing_the_app_needs_connects_nothing(setup):
    google, store, fake = setup
    fake.scope = "openid https://www.googleapis.com/auth/gmail.send"  # not in app.yaml
    with pytest.raises(ConnectError, match="didn't tick"):
        connect(google, fake)
    assert not google.connected("kim@school.org")
    assert any(c[1].endswith("/revoke") for c in fake.calls)


def test_partial_permission_is_remembered(setup):
    google, store, fake = setup
    fake.scope = CAL
    connect(google, fake)
    assert google.has("kim@school.org", CAL) and not google.has("kim@school.org", FILES)
    assert [s.scope for s in google.missing("kim@school.org")] == [FILES]


def test_requests_go_only_to_google_and_refresh_when_needed(setup):
    google, store, fake = setup
    connect(google, fake)
    google.request("kim@school.org", "GET", "https://www.googleapis.com/calendar/v3/users/me/calendarList")
    assert fake.calls[-1][2]["Authorization"] == "Bearer at-1"
    fake.api_status = [401, 200]  # the cached token stopped working
    google.request("kim@school.org", "GET", "https://www.googleapis.com/calendar/v3/x")
    assert fake.calls[-1][2]["Authorization"] == "Bearer at-2"
    with pytest.raises(ValueError, match="isn't a Google API"):
        google.request("kim@school.org", "GET", "https://evil.example/steal")


def test_withdrawn_permission_means_not_connected(setup):
    google, store, fake = setup
    connect(google, fake)
    google._access.clear()
    fake.refresh_ok = False
    with pytest.raises(NotConnected):
        google.token("kim@school.org")
    assert not google.connected("kim@school.org")


def test_disconnect_revokes_and_forgets(setup):
    google, store, fake = setup
    connect(google, fake)
    google.disconnect("kim@school.org")
    assert not google.connected("kim@school.org")
    assert ("POST", "https://oauth2.googleapis.com/revoke", {"token": "rt-secret"}) in fake.calls
    with pytest.raises(NotConnected):
        google.token("kim@school.org")


def test_app_yaml_scopes_are_checked():
    assert scopes_from_app_yaml({"google_connect": {"scopes": [{"scope": CAL, "for": "x"}]}}) == [Scope(CAL, "x")]
    assert scopes_from_app_yaml({}) == []
    for bad in ({"scope": "calendar", "for": "x"}, {"scope": CAL}):
        with pytest.raises(ValueError):
            scopes_from_app_yaml({"google_connect": {"scopes": [bad]}})


def test_off_until_every_setting_is_there():
    info = {"google_connect": {"scopes": [{"scope": CAL, "for": "x"}]}}
    full = {"GOOGLE_OAUTH_CLIENT_ID": "id", "GOOGLE_OAUTH_CLIENT_SECRET": "s", "GOOGLE_TOKEN_KEY": KEY}
    assert GoogleConnection.from_settings(MemoryStore(), info, full) is not None
    assert GoogleConnection.from_settings(MemoryStore(), info, {**full, "GOOGLE_OAUTH_CLIENT_SECRET": "unset"}) is None
    assert GoogleConnection.from_settings(MemoryStore(), {}, full) is None


# --- The addresses -----------------------------------------------------------------------------

def make_app(google):
    app = Flask(__name__)
    SchoolApps(app, roles=RolesConfig.parse({"default_role": "viewer", "domain": "school.org", "roles": {"viewer": {}}}),
               environ={"SIGN_IN": "dev", "DEV_USER": "kim@school.org"})
    app.extensions["store"] = google.store if google else MemoryStore()
    app.extensions["google"] = google
    app.register_blueprint(google_routes())
    return app.test_client()


SAME_SITE = {"Origin": "http://localhost"}


def test_connect_round_trip_through_the_addresses(setup):
    google, store, fake = setup
    c = make_app(google)
    r = c.get("/google/connect?then=/settings?tab=1")
    assert r.status_code == 302 and r.location.startswith("https://accounts.google.com/")
    q = parse_qs(urlsplit(r.location).query)
    assert q["redirect_uri"] == ["http://localhost/google/callback"]
    fake.challenge = q["code_challenge"][0]
    r = c.get(f"/google/callback?state={q['state'][0]}&code=good-code")
    assert r.status_code == 302 and r.location.endswith("/settings?tab=1&google=connected")
    assert google.connected("kim@school.org")
    r = c.post("/google/disconnect", json={}, headers=SAME_SITE)
    assert r.json == {"disconnected": True} and not google.connected("kim@school.org")


@pytest.mark.parametrize("then", ["https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)"])
def test_coming_back_stays_inside_the_app(setup, then):
    google, store, fake = setup
    r = make_app(google).get("/google/connect", query_string={"then": then})
    state = parse_qs(urlsplit(r.location).query)["state"][0]
    assert store.get("google_states", state)["then"] == "/"


def test_cancelling_at_google_comes_back_quietly(setup):
    google, store, fake = setup
    c = make_app(google)
    r = c.get("/google/connect?then=/settings")
    state = parse_qs(urlsplit(r.location).query)["state"][0]
    r = c.get(f"/google/callback?state={state}&error=access_denied")
    assert r.status_code == 302 and r.location.endswith("/settings?google=cancelled")


def test_disconnect_must_come_from_the_app_itself(setup):
    google, store, fake = setup
    connect(google, fake)
    assert make_app(google).post("/google/disconnect").status_code == 403  # no Origin: another site
    assert google.connected("kim@school.org")


def test_addresses_say_when_it_isnt_set_up():
    r = make_app(None).get("/google/connect")
    assert r.status_code == 503 and "isn't set up" in r.text
