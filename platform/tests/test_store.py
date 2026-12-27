"""The store's promises. Every test runs against the in-memory stand-in, and
against Google's Firestore emulator too when FIRESTORE_EMULATOR_HOST is set
(CI does this), so the stand-in can't drift from the real thing."""

import os
import threading
from datetime import date, datetime, timedelta, timezone

import pytest

from school_apps.store import FirestoreStore, Index, MemoryStore, NeedsIndex, check_query, load_indexes, make_store, now

EMULATOR = os.environ.get("FIRESTORE_EMULATOR_HOST")
INDEXES = load_indexes([{"collection": "tasks", "fields": ["project", "due desc"]},
                        {"collection": "tasks", "fields": ["people array", "done"]}])


@pytest.fixture(params=["memory"] + (["firestore"] if EMULATOR else []))
def store(request):
    if request.param == "memory":
        return MemoryStore(INDEXES)
    s = FirestoreStore("(default)", project="demo-school-apps", indexes=INDEXES)
    for name in ("tasks", "notes", "counters"):  # the emulator keeps data between tests
        for doc in s._db.collection(name).list_documents():
            doc.delete()
    return s


T0 = datetime(2026, 9, 1, 8, tzinfo=timezone.utc)


def seed(store):
    store.set("tasks", "a", {"title": "A", "project": "p1", "due": "2026-09-03", "people": ["kim"], "done": False})
    store.set("tasks", "b", {"title": "B", "project": "p1", "due": "2026-09-01", "people": ["kim", "lee"], "done": True})
    store.set("tasks", "c", {"title": "C", "project": None, "due": None, "people": [], "done": False})
    store.set("tasks", "d", {"title": "D", "people": ["lee"], "done": False})  # no project field at all


def keys(docs):
    return sorted(d["id"] for d in docs)


def test_add_get_update_delete(store):
    doc_id = store.add("notes", {"text": "Hi", "created": T0})
    assert len(doc_id) == 20 and doc_id.isalnum()
    got = store.get("notes", doc_id)
    assert got == {"text": "Hi", "created": T0, "id": doc_id}
    store.update("notes", doc_id, {"text": "Hello", "tags.x": 1})  # a dot is part of the name, not a path
    got = store.get("notes", doc_id)
    assert got["text"] == "Hello" and got["tags.x"] == 1
    with pytest.raises(LookupError):
        store.update("notes", "nope", {"text": "x"})
    assert store.delete("notes", doc_id) and not store.delete("notes", doc_id)
    assert store.get("notes", doc_id) is None


def test_reads_are_copies(store):
    store.set("notes", "n", {"tags": ["a"], "meta": {"k": 1}})
    got = store.get("notes", "n")
    got["tags"].append("b")
    got["meta"]["k"] = 2
    assert store.get("notes", "n") == {"tags": ["a"], "meta": {"k": 1}, "id": "n"}


def test_null_matches_only_a_field_that_is_there_and_empty(store):
    seed(store)
    assert keys(store.find("tasks", ("project", "==", None))) == ["c"]  # not d, which has no project
    assert keys(store.find("tasks", ("project", "==", "p1"))) == ["a", "b"]


def test_range_and_sort_leave_out_missing_fields(store):
    seed(store)
    store.set("tasks", "e", {"title": "E", "project": "p2", "people": [], "done": False})
    assert keys(store.find("tasks", ("project", "!=", "p1"))) == ["e"]  # not c (empty) or d (missing)
    assert keys(store.find("tasks", ("project", "!=", None))) == ["a", "b", "e"]
    store.delete("tasks", "e")
    # Null sorts first, ties go by document ID, and d (no project) is left out.
    assert [d["id"] for d in store.find("tasks", order_by="project")] == ["c", "a", "b"]
    assert keys(store.find("tasks", ("due", ">=", "2026-09-02"))) == ["a"]  # null and missing aren't text


def test_in_array_contains_and_limits(store):
    seed(store)
    assert keys(store.find("tasks", ("title", "in", ["A", "D"]))) == ["a", "d"]
    assert store.find("tasks", ("title", "in", [])) == []
    assert keys(store.find("tasks", ("people", "array_contains", "lee"))) == ["b", "d"]
    assert keys(store.find("tasks", ("people", "array_contains_any", ["kim", "zed"]))) == ["a", "b"]
    with pytest.raises(ValueError, match="at most 30"):
        store.find("tasks", ("title", "in", [str(n) for n in range(31)]))
    with pytest.raises(ValueError):
        store.find("tasks", ("title", "like", "A"))


def test_order_and_limit(store):
    for n in range(5):
        store.add("notes", {"n": n, "created": T0 + timedelta(minutes=n)})
    assert [d["n"] for d in store.latest("notes", limit=3)] == [4, 3, 2]
    assert [d["n"] for d in store.find("notes", order_by="n", limit=2)] == [0, 1]


def test_listed_indexes_allow_combined_queries(store):
    seed(store)
    assert [d["id"] for d in store.find("tasks", ("project", "==", "p1"), order_by="due", descending=True)] == ["a", "b"]
    assert keys(store.find("tasks", ("people", "array_contains", "kim"), ("done", "==", False))) == ["a"]
    # Equalities on several fields need no index: Firestore merges single-field ones.
    assert keys(store.find("tasks", ("project", "==", "p1"), ("done", "==", True))) == ["b"]


def test_unlisted_indexes_are_caught_before_they_reach_the_live_app():
    with pytest.raises(NeedsIndex, match="tasks"):
        check_query("tasks", [("project", "==", "p1")], "title", INDEXES)
    with pytest.raises(NeedsIndex):
        check_query("tasks", [("people", "array_contains", "kim"), ("project", "==", "p1")], None, INDEXES)
    with pytest.raises(NeedsIndex):
        check_query("tasks", [("done", "==", False), ("due", ">", "2026")], None, [])
    check_query("tasks", [("due", ">", "2026")], "due", [])  # one field: fine


@pytest.mark.parametrize("value, problem", [
    (date(2026, 9, 1), "date on its own"),
    (datetime(2026, 9, 1), "time zone"),
    ({"a", "b"}, "can't store set"),
    ([[1, 2]], "list inside a list"),
    (2 ** 70, "64 bits"),
    ({1: "x"}, "field names"),
    (object(), "can't store object"),
])
def test_refuses_what_firestore_cant_store(store, value, problem):
    with pytest.raises((TypeError, ValueError), match=problem):
        store.set("notes", "x", {"v": value})


def test_refuses_huge_documents(store):
    with pytest.raises(ValueError, match="1 MiB"):
        store.set("notes", "x", {"v": "x" * 1_100_000})


def test_times_come_back_in_utc(store):
    pacific = timezone(timedelta(hours=-8))
    store.set("notes", "t", {"at": datetime(2026, 9, 1, 0, 30, tzinfo=pacific)})
    at = store.get("notes", "t")["at"]
    assert at == datetime(2026, 9, 1, 8, 30, tzinfo=timezone.utc) and at.utcoffset() == timedelta(0)


def test_increment_is_safe_when_requests_overlap(store):
    results, errors = [], []

    def add_one():
        try:
            results.append(store.increment("counters", "tasks", "n"))
        except Exception as e:  # noqa: BLE001 - shown below
            errors.append(e)

    threads = [threading.Thread(target=add_one) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert sorted(results) == list(range(1, 9))


def test_index_entries_are_checked():
    assert Index.parse({"collection": "tasks", "fields": ["a", "b desc"]}).names == {"a", "b"}
    for bad in ({"collection": "tasks", "fields": ["a"]}, {"fields": ["a", "b"]},
                {"collection": "t", "fields": ["a", "b sideways"]}):
        with pytest.raises(ValueError):
            Index.parse(bad)


def test_make_store():
    assert isinstance(make_store({"STORE": "memory"}), MemoryStore)
    with pytest.raises(RuntimeError, match="FIRESTORE_DATABASE"):
        make_store({})
    assert now().tzinfo is not None
