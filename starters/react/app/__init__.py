"""The app. Start here when changing what it does.

create_app() builds the Flask app: sign-in and roles come from the shared
school_apps library (don't change how that works here), data goes through
app/store.py, the JSON API the front end calls is app/api.py, and app/views.py
serves the front end (web/, built into app/static/dist) for every page.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The sign-in library is loaded from this repo's own platform/ folder, ahead
# of anything else installed, so the reviewed copy is always the one used.
sys.path.insert(0, str(ROOT / "platform" / "src"))

import yaml  # noqa: E402
from flask import Flask  # noqa: E402

from school_apps.flask import SchoolApps  # noqa: E402
from school_apps.google import GoogleConnection, google_routes  # noqa: E402

from .api import api  # noqa: E402
from .store import load_indexes, make_store  # noqa: E402
from .views import bp  # noqa: E402


def create_app(environ=None, store=None) -> Flask:
    environ = os.environ if environ is None else environ
    app = Flask(__name__)
    info = yaml.safe_load((ROOT / "app.yaml").read_text())
    app.config.update(APP_TITLE=info.get("title") or info["name"], APP_ENV=environ.get("APP_ENV", "local"))
    env = dict(environ)
    env.setdefault("ROLES_FILE", str(ROOT / "roles.yaml"))
    SchoolApps(app, environ=env)
    app.extensions["store"] = store or make_store(environ, load_indexes(info.get("indexes")))
    if store is None and environ.get("DEMO") == "1" and environ.get("STORE") == "memory":
        from .demo import fill  # made-up data for local runs; never on Cloud Run's real database
        fill(app.extensions["store"])
    # People's own Google accounts, if app.yaml asks for them and IT has set them up (docs/GOOGLE.md).
    app.extensions["google"] = GoogleConnection.from_settings(app.extensions["store"], info, environ)
    app.register_blueprint(google_routes())
    app.register_blueprint(api)
    app.register_blueprint(bp)
    return app
