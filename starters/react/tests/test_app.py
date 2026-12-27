"""Tests for the example app's API. Run with: python -m pytest tests

These sign in with the library's local "dev" mode, as a person in the
groups each test names, use the roles in tests/roles.test.yaml (not your
real roles.yaml), and keep data in memory.
"""

from pathlib import Path

import pytest

from app import create_app
from app.store import MemoryStore

SAME_SITE = {"Origin": "http://localhost"}
TEST_ROLES = str(Path(__file__).with_name("roles.test.yaml"))


def client_for(email, groups=""):
    env = {"SIGN_IN": "dev", "DEV_USER": email, "DEV_GROUPS": groups, "STORE": "memory", "ROLES_FILE": TEST_ROLES}
    return create_app(environ=env, store=SHARED).test_client()


@pytest.fixture(autouse=True)
def fresh_store():
    global SHARED
    SHARED = MemoryStore()


def test_every_page_address_gets_the_front_end():
    c = client_for("parent@school.org")
    for path in ("/", "/about", "/anything/else"):
        r = c.get(path)
        assert r.status_code == 200 and 'id="root"' in r.text
    assert c.get("/api/nope").status_code == 404


def test_me_says_what_the_page_may_offer():
    assert client_for("parent@school.org").get("/api/me").json["can_post"] is False
    staff = client_for("ms.lee@school.org", "staff@school.org").get("/api/me").json
    assert staff["can_post"] and not staff["can_delete"] and staff["roles"] == ["editor"]


def test_staff_can_post_and_everyone_reads():
    staff = client_for("ms.lee@school.org", "staff@school.org")
    r = staff.post("/api/announcements", json={"text": "Field trip Friday"}, headers=SAME_SITE)
    assert r.status_code == 201 and r.json["announcement"]["author"] == "ms.lee@school.org"
    listed = client_for("parent@school.org").get("/api/announcements").json["announcements"]
    assert [a["text"] for a in listed] == ["Field trip Friday"]
    assert set(listed[0]) == {"id", "text", "author", "created"}  # only what the page needs


def test_the_server_refuses_what_the_page_hides():
    # A viewer never sees the post box, but the server must refuse anyway.
    r = client_for("parent@school.org").post("/api/announcements", json={"text": "hi"}, headers=SAME_SITE)
    assert r.status_code == 403 and "error" in r.json
    staff = client_for("ms.lee@school.org", "staff@school.org")
    doc_id = staff.post("/api/announcements", json={"text": "x"}, headers=SAME_SITE).json["announcement"]["id"]
    assert staff.delete(f"/api/announcements/{doc_id}", headers=SAME_SITE).status_code == 403
    owner = client_for("owner@school.org")
    assert owner.delete(f"/api/announcements/{doc_id}", headers=SAME_SITE).json == {"deleted": doc_id}
    assert owner.delete(f"/api/announcements/{doc_id}", headers=SAME_SITE).status_code == 404


def test_changes_must_be_json_and_from_this_app():
    staff = client_for("ms.lee@school.org", "staff@school.org")
    assert staff.post("/api/announcements", data={"text": "hi"}, headers=SAME_SITE).status_code == 415
    assert staff.post("/api/announcements", json={"text": "hi"}).status_code == 403  # no Origin: another site
    assert staff.post("/api/announcements", json={"text": "  "}, headers=SAME_SITE).json["error"] == "Write something first."
    assert staff.post("/api/announcements", json={"text": "x" * 2001}, headers=SAME_SITE).status_code == 400
