"""Each person's own Google account, connected once, so the app can use Google
APIs as them: their calendar, files it makes in their Drive, and so on.

The app lists the permissions it needs, and why, in app.yaml::

    google_connect:
      scopes:
        - scope: https://www.googleapis.com/auth/calendar.app.created
          for: putting your due dates on a calendar the app makes in Google Calendar

and uses them like this::

    google = current_app.extensions.get("google")       # None until IT sets it up
    if google and google.has(current_user.email, CALENDAR):
        r = google.request(current_user.email, "GET", "https://www.googleapis.com/calendar/v3/...")

People connect at /google/connect (``?then=/somewhere`` to come back there),
and disconnect with a POST to /google/disconnect. When the app later asks for
a permission someone hasn't given, ``missing(email)`` lists it so the page can
offer "Connect again".

Safety:

- Each person's lasting permission (Google's refresh token) is encrypted with
  a key only the app has (GOOGLE_TOKEN_KEY, made by setup), tied to their
  email, so the database alone is useless to anyone who reads it.
- The connect step can only be finished by the person who started it, within
  10 minutes, using a one-time state and PKCE.
- Only the permissions in app.yaml are ever asked for; any extra Google grants
  are ignored.
- Disconnecting tells Google to withdraw the permission, then forgets it.

Settings (setup.py creates the secrets; docs/GOOGLE.md says how to get the
first two): GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET, GOOGLE_TOKEN_KEY.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlencode

log = logging.getLogger(__name__)

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
GOOGLE_HOSTS = ("https://www.googleapis.com/", "https://googleapis.com/", "https://oauth2.googleapis.com/")
STATE_MINUTES = 10
LINKS = "google_links"
STATES = "google_states"
ENV = ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "GOOGLE_TOKEN_KEY")


class ConnectError(Exception):
    """Connecting didn't work; the message says why, for the person."""


class NotConnected(LookupError):
    """The person hasn't connected, or withdrew the permission in their Google account."""


@dataclass(frozen=True)
class Scope:
    scope: str
    why: str


def scopes_from_app_yaml(info: dict) -> list[Scope]:
    found = []
    for entry in ((info or {}).get("google_connect") or {}).get("scopes") or []:
        scope, why = str(entry.get("scope") or ""), str(entry.get("for") or "")
        if not scope.startswith("https://www.googleapis.com/auth/") and scope not in ("openid", "email", "profile"):
            raise ValueError(f"app.yaml google_connect: {scope!r} isn't a Google permission (scope).")
        if not why:
            raise ValueError(f"app.yaml google_connect: say what {scope} is for, under for:.")
        found.append(Scope(scope, why))
    return found


class TokenBox:
    """Encrypts each person's Google permission with the app's key, tied to their email."""

    def __init__(self, key_b64: str):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        try:
            key = base64.b64decode(key_b64, validate=True)
        except ValueError:
            key = b""
        if len(key) != 32:
            raise ValueError("GOOGLE_TOKEN_KEY must be 32 random bytes, base64-encoded (setup makes it).")
        self._aes = AESGCM(key)

    def seal(self, value: str, who: str) -> str:
        nonce = secrets.token_bytes(12)
        return base64.b64encode(nonce + self._aes.encrypt(nonce, value.encode(), who.encode())).decode()

    def open(self, sealed: str, who: str) -> str:
        raw = base64.b64decode(sealed)
        return self._aes.decrypt(raw[:12], raw[12:], who.encode()).decode()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class GoogleConnection:
    def __init__(self, store, client_id: str, client_secret: str, token_key: str, scopes: list[Scope],
                 session=None, timeout: float = 8):
        import requests

        if not client_id or not client_secret:
            raise ValueError("Google connections need GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET.")
        if not scopes:
            raise ValueError("app.yaml lists no google_connect scopes.")
        self.store, self.client_id, self.client_secret = store, client_id, client_secret
        self.box = TokenBox(token_key)
        self.scopes = list(scopes)
        self.session = session or requests.Session()
        self.timeout = timeout
        self._access: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, store, info: dict, environ) -> "GoogleConnection | None":
        """The app's connection, or None if app.yaml asks for none or IT hasn't set the secrets yet."""
        scopes = scopes_from_app_yaml(info)
        values = [environ.get(k, "") for k in ENV]
        if not scopes or not all(v and v != "unset" for v in values):
            if scopes:
                log.info("Google connections are off until IT sets %s.", ", ".join(k for k, v in zip(ENV, values) if not v or v == "unset"))
            return None
        return cls(store, values[0], values[1], values[2], scopes)

    # --- Connecting -------------------------------------------------------------------------

    def start(self, who: str, redirect_uri: str, then: str = "/") -> str:
        """Google's consent page for this person, asking for the app.yaml permissions."""
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        self.store.set(STATES, state, {"email": who, "at": _now(), "redirect_uri": redirect_uri,
                                       "verifier": self.box.seal(verifier, who), "then": then})
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        return AUTH + "?" + urlencode({
            "client_id": self.client_id, "redirect_uri": redirect_uri, "response_type": "code",
            "scope": " ".join(s.scope for s in self.scopes), "access_type": "offline", "prompt": "consent",
            "state": state, "login_hint": who, "include_granted_scopes": "false",
            "code_challenge": challenge, "code_challenge_method": "S256"})

    def finish(self, who: str, state: str, code: str) -> tuple[list[str], str]:
        """Finish connecting. Returns the permissions given, and where to go next."""
        saved = self.store.get(STATES, state) if state else None
        if saved:
            self.store.delete(STATES, state)
        at = saved and saved["at"]
        if at and at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        if not saved or saved["email"] != who or (_now() - at).total_seconds() > STATE_MINUTES * 60:
            raise ConnectError("That Google sign-in expired or wasn't yours. Try connecting again.")
        try:
            r = self.session.post(TOKEN, timeout=self.timeout, data={
                "code": code, "client_id": self.client_id, "client_secret": self.client_secret,
                "redirect_uri": saved["redirect_uri"], "grant_type": "authorization_code",
                "code_verifier": self.box.open(saved["verifier"], who)})
            body = r.json()
        except Exception as e:  # network, or not JSON
            log.warning("google: token exchange failed: %s", e)
            raise ConnectError("Google didn't answer. Try connecting again in a minute.") from None
        if r.status_code != 200 or "refresh_token" not in body:
            log.warning("google: token exchange refused: HTTP %s %s", r.status_code, body.get("error"))
            raise ConnectError("Google didn't confirm the connection. Try again.")
        wanted = {s.scope for s in self.scopes}
        granted = [s for s in body.get("scope", "").split() if s in wanted]
        if not granted:
            self._revoke(body["refresh_token"])
            raise ConnectError("You didn't tick any of the permissions the app asked for, so it isn't connected.")
        with self._lock:
            self._access[who] = (body["access_token"], time.time() + int(body.get("expires_in", 3000)) - 60)
        self.store.set(LINKS, who, {"token": self.box.seal(body["refresh_token"], who), "scopes": granted,
                                    "connected": _now()})
        return granted, saved.get("then") or "/"

    def connected(self, who: str) -> bool:
        return self.store.get(LINKS, who) is not None

    def granted(self, who: str) -> list[str]:
        link = self.store.get(LINKS, who)
        return list(link.get("scopes", [])) if link else []

    def has(self, who: str, scope: str) -> bool:
        return scope in self.granted(who)

    def missing(self, who: str) -> list[Scope]:
        """Permissions in app.yaml this person hasn't given (all of them if not connected)."""
        have = set(self.granted(who))
        return [s for s in self.scopes if s.scope not in have]

    def disconnect(self, who: str) -> None:
        link = self.store.get(LINKS, who)
        if not link:
            return
        try:
            self._revoke(self.box.open(link["token"], who))
        finally:
            self.store.delete(LINKS, who)
            with self._lock:
                self._access.pop(who, None)

    # --- Using it ---------------------------------------------------------------------------

    def token(self, who: str) -> str:
        """A short-lived access token for this person (NotConnected if they aren't)."""
        with self._lock:
            cached = self._access.get(who)
        if cached and cached[1] > time.time():
            return cached[0]
        link = self.store.get(LINKS, who)
        if not link:
            raise NotConnected(who)
        r = self.session.post(TOKEN, timeout=self.timeout, data={
            "client_id": self.client_id, "client_secret": self.client_secret,
            "refresh_token": self.box.open(link["token"], who), "grant_type": "refresh_token"})
        body = r.json() if r.content else {}
        if r.status_code in (400, 401) and body.get("error") in ("invalid_grant", "unauthorized_client"):
            self.store.delete(LINKS, who)  # they withdrew it in their Google account
            raise NotConnected(who)
        if r.status_code != 200:
            raise RuntimeError(f"Google token refresh failed: HTTP {r.status_code}")
        with self._lock:
            self._access[who] = (body["access_token"], time.time() + int(body.get("expires_in", 3000)) - 60)
        return body["access_token"]

    def request(self, who: str, method: str, url: str, **kwargs):
        """Call a Google API as this person. Only Google's API addresses are allowed, so a
        person's permission can't be sent anywhere else."""
        if not url.startswith(GOOGLE_HOSTS):
            raise ValueError(f"{url.split('?')[0]} isn't a Google API address.")
        kwargs.setdefault("timeout", self.timeout)
        headers = dict(kwargs.pop("headers", None) or {})
        for attempt in (1, 2):
            headers["Authorization"] = f"Bearer {self.token(who)}"
            r = self.session.request(method, url, headers=headers, **kwargs)
            if r.status_code != 401 or attempt == 2:
                return r
            with self._lock:  # the cached token stopped working: get a fresh one
                self._access.pop(who, None)
        return r

    def _revoke(self, token: str) -> None:
        try:
            self.session.post(REVOKE, data={"token": token}, timeout=self.timeout)
        except Exception as e:  # still forget it here
            log.warning("google: revoke failed: %s", e)


# --- The connect and disconnect addresses ----------------------------------------------------

def _safe_then(value: str | None) -> str:
    value = value or "/"
    if not value.startswith("/") or value.startswith("//") or "\\" in value or "\n" in value or "\r" in value:
        return "/"
    return value


def google_routes():
    """/google/connect, /google/callback and /google/disconnect. Register on the app
    after SchoolApps; they use app.extensions["google"] (None until set up)."""
    from flask import Blueprint, current_app, jsonify, redirect, request, url_for

    from .audit import audit
    from .flask import current_user

    bp = Blueprint("google", __name__, url_prefix="/google")

    def connection():
        google = current_app.extensions.get("google")
        if google is None:
            return None
        return google

    def not_set_up():
        message = "Connecting Google accounts isn't set up for this app yet. IT turns it on (docs/GOOGLE.md)."
        if request.accept_mimetypes.best == "application/json":
            return jsonify(error=message), 503
        return f"<!doctype html><meta charset=utf-8><title>Not set up</title><p>{message}</p>", 503

    def with_message(then: str, message: str) -> str:
        return then + ("&" if "?" in then else "?") + "google=" + message

    @bp.get("/connect")
    def connect():
        google = connection()
        if google is None:
            return not_set_up()
        then = _safe_then(request.args.get("then"))
        return redirect(google.start(current_user.email, url_for("google.callback", _external=True), then))

    @bp.get("/callback")
    def callback():
        google = connection()
        if google is None:
            return not_set_up()
        state = request.args.get("state", "")
        if request.args.get("error"):
            saved = current_app.extensions["store"].get(STATES, state) if state else None
            then = _safe_then(saved.get("then")) if saved and saved.get("email") == current_user.email else "/"
            return redirect(with_message(then, "cancelled"))
        try:
            granted, then = google.finish(current_user.email, state, request.args.get("code", ""))
        except ConnectError as e:
            return (f"<!doctype html><meta charset=utf-8><title>Not connected</title>"
                    f"<p>{e}</p><p><a href='/'>Back to the app</a></p>"), 400
        audit(current_user.email, "connected google account", ",".join(s.rsplit("/", 1)[-1] for s in granted))
        return redirect(with_message(_safe_then(then), "connected"))

    @bp.post("/disconnect")
    def disconnect():
        google = connection()
        if google is None:
            return not_set_up()
        google.disconnect(current_user.email)
        audit(current_user.email, "disconnected google account", current_user.email)
        if request.is_json or request.accept_mimetypes.best == "application/json":
            return jsonify(disconnected=True)
        return redirect(with_message(_safe_then(request.form.get("then")), "disconnected"))

    return bp
