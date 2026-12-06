"""Tests for the example app. Run with: python -m pytest tests

These sign in with the library's local "dev" mode, as a person in the
groups each test names, and keep data in memory.
"""

import pytest

from app import create_app
from app.store import MemoryStore

SAME_SITE = {"Origin": "http://localhost"}


def client_for(email, groups=""):
    env = {"SIGN_IN": "dev", "DEV_USER": email, "DEV_GROUPS": groups, "STORE": "memory"}
    return create_app(environ=env, store=SHARED).test_client()


@pytest.fixture(autouse=True)
def fresh_store():
    global SHARED
    SHARED = MemoryStore()


def test_viewer_sees_the_board_but_no_form():
    r = client_for("parent@school.org").get("/")
    assert r.status_code == 200
    assert "Nothing yet." in r.text
    assert "New announcement" not in r.text


def test_staff_can_post_and_everyone_reads():
    staff = client_for("ms.lee@school.org", "staff@school.org")
    assert "New announcement" in staff.get("/").text
    r = staff.post("/announcements", data={"text": "Field trip Friday"}, headers=SAME_SITE)
    assert r.status_code == 302
    assert "Field trip Friday" in client_for("parent@school.org").get("/").text


def test_viewers_cannot_post():
    r = client_for("parent@school.org").post("/announcements", data={"text": "hi"}, headers=SAME_SITE)
    assert r.status_code == 403


def test_empty_post_is_explained():
    staff = client_for("ms.lee@school.org", "staff@school.org")
    r = staff.post("/announcements", data={"text": "  "}, headers=SAME_SITE)
    assert r.status_code == 400 and "Write something first." in r.text


def test_only_admins_delete():
    staff = client_for("ms.lee@school.org", "staff@school.org")
    staff.post("/announcements", data={"text": "Oops"}, headers=SAME_SITE)
    doc_id = SHARED.latest("announcements")[0]["id"]
    assert staff.post(f"/announcements/{doc_id}/delete", headers=SAME_SITE).status_code == 403
    admin = client_for("owner@school.org")
    assert admin.post(f"/announcements/{doc_id}/delete", headers=SAME_SITE).status_code == 302
    assert SHARED.latest("announcements") == []


def test_other_domains_are_refused():
    assert client_for("someone@gmail.com").get("/").status_code == 403


def test_text_is_escaped():
    staff = client_for("ms.lee@school.org", "staff@school.org")
    staff.post("/announcements", data={"text": "<script>alert(1)</script>"}, headers=SAME_SITE)
    page = staff.get("/").text
    assert "<script>alert(1)" not in page and "&lt;script&gt;" in page
