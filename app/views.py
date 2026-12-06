"""The app's pages. This example is an announcements board:

- everyone with a role can read announcements
- editors can post them
- admins can also delete them

Replace it with your own app; keep using current_user, @require_role and
audit() so access stays consistent and changes are logged.
"""

from __future__ import annotations

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for

from school_apps import audit
from school_apps.flask import current_user, require_role

from .store import now

bp = Blueprint("main", __name__)
COLLECTION = "announcements"
MAX_LENGTH = 2000


def store():
    return current_app.extensions["store"]


@bp.get("/")
def home():
    return render_template("home.html", announcements=store().latest(COLLECTION), user=current_user)


@bp.post("/announcements")
@require_role("editor", "admin")
def post_announcement():
    text = (request.form.get("text") or "").strip()
    problem = ("Write something first." if not text else
               f"Keep it under {MAX_LENGTH} characters." if len(text) > MAX_LENGTH else None)
    if problem:
        return render_template("home.html", announcements=store().latest(COLLECTION), user=current_user,
                               problem=problem, draft=text), 400
    doc_id = store().add(COLLECTION, {"text": text, "author": current_user.email, "created": now()})
    audit(current_user.email, "posted announcement", doc_id)
    return redirect(url_for("main.home"))


@bp.post("/announcements/<doc_id>/delete")
@require_role("admin")
def delete_announcement(doc_id):
    if not store().delete(COLLECTION, doc_id):
        abort(404)
    audit(current_user.email, "deleted announcement", doc_id)
    return redirect(url_for("main.home"))
