"""Serves the front end: the same page for every address, which then shows the
right screen. The page loads one script and one stylesheet from
app/static/dist, which the container builds from web/ (never edit or commit it).
"""

from __future__ import annotations

import json
from pathlib import Path

from flask import Blueprint, current_app, render_template

bp = Blueprint("main", __name__)
DIST = Path(__file__).resolve().parent / "static" / "dist"


def bundle() -> dict | None:
    """The built files' names (they carry a fingerprint, so browsers never use a stale copy)."""
    try:
        return json.loads((DIST / "manifest.json").read_text())
    except (OSError, ValueError):
        return None


@bp.get("/")
@bp.get("/<path:path>")
def page(path: str = ""):
    if path == "api" or path.startswith("api/"):
        return {"error": "Not found."}, 404
    return current_app.make_response(render_template("app.html", bundle=bundle()))
