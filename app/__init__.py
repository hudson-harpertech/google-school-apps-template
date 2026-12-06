"""The app. Start here when changing what it does.

create_app() builds the Flask app: sign-in and roles come from the shared
school_apps library (don't change how that works here), data goes through
app/store.py, and pages are in app/views.py with templates in app/templates.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from flask import Flask

from school_apps.flask import SchoolApps

from .store import make_store
from .views import bp

ROOT = Path(__file__).resolve().parent.parent


def create_app(environ=None, store=None) -> Flask:
    environ = os.environ if environ is None else environ
    app = Flask(__name__)
    info = yaml.safe_load((ROOT / "app.yaml").read_text())
    app.config.update(APP_TITLE=info.get("title") or info["name"], APP_ENV=environ.get("APP_ENV", "local"))
    env = dict(environ)
    env.setdefault("ROLES_FILE", str(ROOT / "roles.yaml"))
    SchoolApps(app, environ=env)
    app.extensions["store"] = store or make_store(environ)
    app.register_blueprint(bp)
    return app
