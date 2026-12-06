"""Flask integration: every request is signed in and has a role, or it's refused.

    from flask import Flask
    from school_apps.flask import SchoolApps, current_user, require_role

    app = Flask(__name__)
    SchoolApps(app)

    @app.get("/")
    def home():                      # any role in roles.yaml may see this
        return f"Hello {current_user.email}"

    @app.post("/settings")
    @require_role("admin")           # only admins
    def settings(): ...

Settings come from environment variables, which the setup script sets on
Cloud Run:

    SIGN_IN       "iap" (the default) or "dev" for local runs only
    IAP_AUDIENCE  this service's IAP audience (required with "iap")
    ROLES_FILE    path to roles.yaml (default: roles.yaml)
    GROUPS        "cloud-identity" (default with "iap") or "none"
    DEV_USER      who you are signed in as with "dev"
    DEV_GROUPS    comma-separated groups DEV_USER is in, with "dev"

"dev" refuses to start on Cloud Run, so a deployed app can't skip sign-in.

It also refuses changes (POST, PUT, DELETE...) whose Origin or Referer is
another site, so a page elsewhere can't use a signed-in person's browser to
change things here, and adds security headers that stop the app being shown
inside other sites' frames.
"""

from __future__ import annotations

import logging
import os
from functools import wraps
from urllib.parse import urlsplit

from flask import Flask, abort, current_app, g, jsonify, request
from werkzeug.exceptions import Forbidden, Unauthorized
from werkzeug.local import LocalProxy

from .groups import CloudIdentityGroups, GroupChecker, NoGroups, StaticGroups
from .iap import ASSERTION_HEADER, Identity, IAPVerifier, SignInError
from .roles import RolesConfig, User

log = logging.getLogger(__name__)
EXTENSION = "school_apps"


class SetupError(RuntimeError):
    """The app is configured in a way that would be unsafe or can't work."""


def on_cloud_run(environ=os.environ) -> bool:
    return bool(environ.get("K_SERVICE") or environ.get("CLOUD_RUN_JOB"))


class DevSignIn:
    """Pretends one person is signed in. Local runs and tests only."""

    def __init__(self, email: str):
        if not email or "@" not in email:
            raise SetupError("SIGN_IN=dev needs DEV_USER set to an email address.")
        self.email = email.strip().lower()

    def verify(self, _token) -> Identity:
        return Identity(email=self.email, subject=f"dev:{self.email}", domain=self.email.rsplit("@", 1)[1])


class SchoolApps:
    def __init__(self, app: Flask | None = None, *, roles: RolesConfig | None = None,
                 sign_in=None, groups: GroupChecker | None = None, environ=None,
                 check_origin: bool = True, security_headers: bool = True):
        self._roles, self._sign_in, self._groups = roles, sign_in, groups
        self.check_origin, self.security_headers = check_origin, security_headers
        self._environ = os.environ if environ is None else environ
        if app is not None:
            self.init_app(app)

    def init_app(self, app: Flask) -> None:
        env = self._environ
        mode = env.get("SIGN_IN", "iap").strip().lower()
        if mode not in ("iap", "dev"):
            raise SetupError(f"SIGN_IN must be 'iap' or 'dev', not {mode!r}.")
        if mode == "dev" and on_cloud_run(env):
            raise SetupError("SIGN_IN=dev is for local runs only and can't be used on Cloud Run.")

        self.roles = self._roles or RolesConfig.load(env.get("ROLES_FILE", "roles.yaml"))
        if self._sign_in is not None:
            self.sign_in = self._sign_in
        elif mode == "dev":
            self.sign_in = DevSignIn(env.get("DEV_USER", ""))
        else:
            self.sign_in = IAPVerifier(env.get("IAP_AUDIENCE", ""))

        if self._groups is not None:
            self.groups = self._groups
        elif mode == "dev":
            dev_groups = [x.strip() for x in env.get("DEV_GROUPS", "").split(",") if x.strip()]
            self.groups = StaticGroups({grp: {self.sign_in.email} for grp in dev_groups})
        elif env.get("GROUPS", "cloud-identity") == "none":
            self.groups = NoGroups()
        else:
            self.groups = CloudIdentityGroups()

        if mode == "dev":
            log.warning("Sign-in is in dev mode: everyone is %s.", self.sign_in.email)
        app.extensions[EXTENSION] = self
        # Refuse oversized uploads and forms rather than reading them into memory.
        # (Flask's defaults are None, meaning no limit, so set them unless the app chose its own.)
        if app.config.get("MAX_CONTENT_LENGTH") is None:
            app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
        if app.config.get("MAX_FORM_MEMORY_SIZE") is None:
            app.config["MAX_FORM_MEMORY_SIZE"] = 512 * 1024
        app.before_request(self._load_user)
        if self.security_headers:
            app.after_request(_add_security_headers)
        app.register_error_handler(Unauthorized, _refusal)
        app.register_error_handler(Forbidden, _refusal)

    def _load_user(self):
        limit = current_app.config.get("MAX_CONTENT_LENGTH")
        if limit and (request.content_length or 0) > limit:
            abort(413)
        try:
            identity = self.sign_in.verify(request.headers.get(ASSERTION_HEADER))
        except SignInError as e:
            log.warning("Refused a request to %s: %s", request.path, e)
            abort(401)
        roles = self.roles.roles_for(identity, self.groups)
        g.school_user = User(email=identity.email, roles=roles, domain=identity.domain)
        if not roles:
            log.info("%s is signed in but holds no role here.", identity.email)
            abort(403)
        if self.check_origin and request.method not in SAFE_METHODS and not _same_origin():
            # A page on another site can't make a signed-in person's browser change things here.
            log.warning("Refused a cross-site %s to %s from %s.", request.method, request.path,
                        request.headers.get("Origin") or request.headers.get("Referer") or "nowhere")
            abort(403)


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _same_origin() -> bool:
    source = request.headers.get("Origin") or request.headers.get("Referer")
    if not source or source == "null":
        return False
    return urlsplit(source).netloc.lower() == request.host.lower()


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                                "base-uri 'none'; form-action 'self'; object-src 'none'"),
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _add_security_headers(response):
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.endpoint != "static":
        # Pages can show private information: don't keep them in shared or
        # back-button caches (school computers are often shared).
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def _get_user() -> User:
    user = g.get("school_user")
    if user is None:
        raise RuntimeError("No signed-in user. Is SchoolApps(app) set up?")
    return user


current_user: User = LocalProxy(_get_user)  # type: ignore[assignment]


def require_role(*names: str):
    """Only people holding at least one of these roles may use the view."""
    if not names:
        raise ValueError("require_role needs at least one role name.")

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not _get_user().has_role(*names):
                abort(403)
            return view(*args, **kwargs)

        wrapper.required_roles = frozenset(names)
        return wrapper

    return decorator


MESSAGES = {
    401: "You're not signed in. Open the app from its link so Google can sign you in.",
    403: "You're signed in, but you don't have access to this. Ask the app's owner if you need it.",
}


def _refusal(error):
    code = error.code
    if request.accept_mimetypes.best == "application/json" or request.path.startswith("/api/"):
        return jsonify(error=MESSAGES[code]), code
    return (f"<!doctype html><meta charset=utf-8><title>No access</title>"
            f"<p style='font:16px system-ui;margin:3rem auto;max-width:32rem'>{MESSAGES[code]}</p>"), code
