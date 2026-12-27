"""The JSON API the front end calls, at /api/... This example is an announcements
board: everyone with a role reads, editors post, admins delete.

json_api() means changes must arrive as JSON (a form on another site can't send
that), and errors come back as {"error": "..."}. The server decides who may do
what: the front end hides buttons only for looks. Send only the fields a page
needs, never whole stored records.
"""

from __future__ import annotations

from flask import Blueprint, abort, current_app, request

from school_apps import audit
from school_apps.flask import current_user, json_api, require_role

from .store import now

api = json_api(Blueprint("api", __name__, url_prefix="/api"))
COLLECTION = "announcements"
MAX_LENGTH = 2000


def store():
    return current_app.extensions["store"]


def out(a: dict) -> dict:
    return {"id": a["id"], "text": a["text"], "author": a["author"], "created": a["created"].isoformat()}


@api.get("/me")
def me():
    return {"email": current_user.email, "roles": sorted(current_user.roles),
            "title": current_app.config["APP_TITLE"], "env": current_app.config["APP_ENV"],
            "can_post": current_user.has_role("editor", "admin"), "can_delete": current_user.has_role("admin")}


@api.get("/announcements")
def announcements():
    return {"announcements": [out(a) for a in store().latest(COLLECTION)]}


@api.post("/announcements")
@require_role("editor", "admin")
def post_announcement():
    text = str((request.get_json(silent=True) or {}).get("text") or "").strip()
    if not text:
        return {"error": "Write something first."}, 400
    if len(text) > MAX_LENGTH:
        return {"error": f"Keep it under {MAX_LENGTH} characters."}, 400
    doc = {"text": text, "author": current_user.email, "created": now()}
    doc_id = store().add(COLLECTION, doc)
    audit(current_user.email, "posted announcement", doc_id)
    return {"announcement": out({**doc, "id": doc_id})}, 201


@api.delete("/announcements/<doc_id>")
@require_role("admin")
def delete_announcement(doc_id):
    if not store().delete(COLLECTION, doc_id):
        abort(404)
    audit(current_user.email, "deleted announcement", doc_id)
    return {"deleted": doc_id}
