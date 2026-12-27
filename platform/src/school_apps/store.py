"""Where an app keeps its data: its own Firestore database on Cloud Run, and an
in-memory stand-in locally and in tests that behaves like Firestore.

    from school_apps.store import make_store, now

    store = make_store()                       # STORE=memory, or FIRESTORE_DATABASE
    doc_id = store.add("notes", {"text": "Hi", "created": now()})
    store.find("notes", ("author", "==", "kim@school.org"), order_by="created", descending=True)

The stand-in is strict on purpose: tests pass only if the live app would too.
Like Firestore, it

- refuses values Firestore can't store (dates without a time, sets, times
  without a time zone, lists inside lists, documents over 1 MiB);
- hands back copies, so changing what you read doesn't change what's stored;
- matches ``("field", "==", None)`` only where the field is there and empty,
  and leaves out documents that don't have a field you filter on with <, >,
  != or not-in, or sort by (!= and not-in leave out empty ones too);
- refuses ``in`` and ``not-in`` lists of more than 30 values;
- refuses queries Firestore can only answer with a composite index, unless
  the app lists that index (app.yaml ``indexes:``, which setup creates).

The same tests run against Google's Firestore emulator in CI, so the two stay
alike. Keep student information out of the store unless the app's app.yaml
says ``student_data: true`` and IT has reviewed the app.
"""

from __future__ import annotations

import copy
import json
import os
import secrets
import string
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Iterable

Filter = tuple[str, str, object]
OPS = ("==", "!=", "<", "<=", ">", ">=", "in", "not-in", "array_contains", "array_contains_any")
RANGE = ("!=", "<", "<=", ">", ">=", "not-in")
EQUALITY = ("==", "in")
ARRAY = ("array_contains", "array_contains_any")
MAX_LIST = 30            # values in an in / not-in / array_contains_any list
MAX_DOC_BYTES = 1_048_000  # Firestore's limit is 1 MiB, including field names
ID_CHARS = string.ascii_letters + string.digits


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    """A document ID like Firestore's own: 20 letters and digits."""
    return "".join(secrets.choice(ID_CHARS) for _ in range(20))


class NeedsIndex(RuntimeError):
    """Firestore can only answer this query with a composite index the app hasn't listed."""


@dataclass(frozen=True)
class Index:
    """A composite index: a collection and its fields, as app.yaml lists them,
    e.g. {"collection": "tasks", "fields": ["project_id", "due desc"]}.
    A field ending in " array" is for array_contains."""

    collection: str
    fields: tuple[str, ...]

    @classmethod
    def parse(cls, entry: dict) -> "Index":
        collection = str((entry or {}).get("collection") or "")
        raw = (entry or {}).get("fields") or []
        fields = []
        for f in raw:
            parts = str(f).split()
            if not parts or len(parts) > 2 or (len(parts) == 2 and parts[1] not in ("asc", "desc", "array")):
                raise ValueError(f"Index field {f!r} should be a name, then optionally asc, desc or array.")
            fields.append(" ".join(parts))
        if not collection or len(fields) < 2:
            raise ValueError("An index needs a collection and at least two fields.")
        return cls(collection, tuple(fields))

    @property
    def names(self) -> frozenset[str]:
        return frozenset(f.split()[0] for f in self.fields)


def load_indexes(entries) -> list[Index]:
    return [Index.parse(e) for e in entries or []]


# --- What Firestore can store -----------------------------------------------------------------

def check_value(value, where: str = "value", top: bool = True) -> None:
    """Raise TypeError or ValueError for anything Firestore would refuse."""
    if value is None or isinstance(value, (bool, str, bytes, float)):
        return
    if isinstance(value, int):
        if not -(2 ** 63) <= value < 2 ** 63:
            raise ValueError(f"{where}: Firestore stores whole numbers up to 64 bits.")
        return
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise TypeError(f"{where}: give times a time zone (use store.now(), or datetime(..., tzinfo=timezone.utc)).")
        return
    if isinstance(value, date):
        raise TypeError(f"{where}: Firestore can't store a date on its own. Store it as text (date.isoformat()) "
                        "or as a datetime.")
    if isinstance(value, list):
        for n, item in enumerate(value):
            if isinstance(item, list):
                raise TypeError(f"{where}[{n}]: Firestore can't store a list inside a list. Use a list of dicts.")
            check_value(item, f"{where}[{n}]", top=False)
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str) or not k:
                raise TypeError(f"{where}: field names must be non-empty text, not {k!r}.")
            if k.startswith("__") and k.endswith("__"):
                raise ValueError(f"{where}: field names like {k!r} are reserved by Firestore.")
            check_value(v, f"{where}.{k}" if not top else k, top=False)
        return
    raise TypeError(f"{where}: Firestore can't store {type(value).__name__} values. "
                    "Use text, numbers, true/false, times, lists or dicts.")


def check_doc(doc: dict) -> None:
    if not isinstance(doc, dict):
        raise TypeError("A document must be a dict.")
    check_value(doc)
    size = len(json.dumps(doc, default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v)).encode())
    if size > MAX_DOC_BYTES:
        raise ValueError(f"That document is about {size // 1024} KB; Firestore keeps each one under 1 MiB. "
                         "Split it up, or keep big things (like files) in Google Drive or Cloud Storage.")


def check_query(collection: str, filters: Iterable[Filter], order_by: str | None, indexes: list[Index]) -> None:
    """Refuse filters Firestore refuses, and queries that need a composite index the app hasn't listed."""
    fields: dict[str, str] = {}
    ranges: set[str] = set()
    arrays = 0
    for f in filters:
        if not (isinstance(f, tuple) and len(f) == 3):
            raise TypeError(f"Filters are (field, op, value) tuples, not {f!r}.")
        field, op, value = f
        if op not in OPS:
            raise ValueError(f"Firestore has no {op!r} filter. Use one of: {', '.join(OPS)}.")
        if value is None and op != "==" and op != "!=":
            raise ValueError(f"({field!r}, {op!r}, None): only == and != work with None.")
        if op in ("in", "not-in", "array_contains_any"):
            if not isinstance(value, list):
                raise TypeError(f"({field!r}, {op!r}, ...) needs a list.")
            if len(value) > MAX_LIST:
                raise ValueError(f"({field!r}, {op!r}, ...): Firestore takes at most {MAX_LIST} values. Split the list.")
        if op in RANGE:
            ranges.add(field)
        if op in ARRAY:
            arrays += 1
        fields[field] = op
    if len(ranges) > 1 and not _listed(collection, set(fields) | ({order_by} if order_by else set()), indexes):
        raise NeedsIndex(f"Filtering {collection} with <, >, != or not-in on more than one field "
                         f"({', '.join(sorted(ranges))}) needs a composite index.")
    if arrays > 1:
        raise ValueError("Firestore allows one array_contains or array_contains_any filter per query.")
    used = set(fields) | ({order_by} if order_by else set())
    simple = (
        len(used) <= 1                                                        # one field: single-field index
        or (all(op in EQUALITY for op in fields.values()) and not order_by)   # equalities only: index merging
    )
    if not simple and not _listed(collection, used, indexes):
        shown = ", ".join(sorted(used))
        raise NeedsIndex(f"Firestore needs a composite index on {collection} ({shown}) for this query. "
                         f"List it in app.yaml under indexes: (see the sign-in library's README, \"Indexes\"), "
                         "or change the query to filter on fewer fields and sort in Python.")


def _listed(collection: str, used: set[str], indexes: list[Index]) -> bool:
    return any(i.collection == collection and i.names == frozenset(used) for i in indexes)


# --- The in-memory stand-in -------------------------------------------------------------------

_MISSING = object()


def _get(doc: dict, field: str):
    value = doc
    for part in field.split("."):
        if not isinstance(value, dict) or part not in value:
            return _MISSING
        value = value[part]
    return value


def _kind(v):
    """Firestore only compares values of the same kind (numbers with numbers, text with text...)."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    return type(v).__name__


# How Firestore orders values of different kinds when sorting.
KIND_ORDER = {"null": 0, "bool": 1, "number": 2, "datetime": 3, "str": 4, "bytes": 5, "list": 8, "dict": 9}


def _sort_key(v):
    kind = _kind(v)
    if kind == "null":
        return (0, 0)
    if kind in ("list", "dict"):
        return (KIND_ORDER[kind], json.dumps(v, sort_keys=True, default=str))
    return (KIND_ORDER.get(kind, 7), v)


def _same(a, b) -> bool:
    return _kind(a) == _kind(b) and a == b


def _matches(doc: dict, filters: Iterable[Filter]) -> bool:
    for field, op, value in filters:
        have = _get(doc, field)
        if op == "==":
            if have is _MISSING or not _same(have, value):
                return False
        elif op == "!=":
            # Like not-in, != leaves out documents where the field is missing or empty.
            if have is _MISSING or (have is None and value is not None) or _same(have, value):
                return False
        elif op == "in":
            if have is _MISSING or not any(_same(have, v) for v in value):
                return False
        elif op == "not-in":
            if have is _MISSING or have is None or any(_same(have, v) for v in value):
                return False
        elif op == "array_contains":
            if not isinstance(have, list) or not any(_same(x, value) for x in have):
                return False
        elif op == "array_contains_any":
            if not isinstance(have, list) or not any(_same(x, v) for x in have for v in value):
                return False
        else:  # <, <=, >, >=
            if have is _MISSING or _kind(have) != _kind(value):
                return False
            if not {"<": have < value, "<=": have <= value, ">": have > value, ">=": have >= value}[op]:
                return False
    return True


def _utc(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    if isinstance(value, dict):
        return {k: _utc(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_utc(v) for v in value]
    return value


class MemoryStore:
    """Firestore's behaviour, kept in memory. Locally and in tests only."""

    def __init__(self, indexes: list[Index] | None = None):
        self._data: dict[str, dict[str, dict]] = {}
        self._lock = threading.RLock()
        self.indexes = list(indexes or [])

    def add(self, collection: str, doc: dict) -> str:
        doc_id = new_id()
        self.set(collection, doc_id, doc)
        return doc_id

    def set(self, collection: str, doc_id: str, doc: dict) -> None:
        doc = {k: v for k, v in doc.items() if k != "id"}
        check_doc(doc)
        with self._lock:
            self._data.setdefault(collection, {})[doc_id] = _utc(copy.deepcopy(doc))

    def get(self, collection: str, doc_id: str) -> dict | None:
        doc = self._data.get(collection, {}).get(doc_id)
        return {**copy.deepcopy(doc), "id": doc_id} if doc is not None else None

    def update(self, collection: str, doc_id: str, fields: dict) -> None:
        """Change some fields of a document that exists (LookupError if it doesn't)."""
        fields = {k: v for k, v in fields.items() if k != "id"}
        check_value(fields)
        with self._lock:
            doc = self._data.get(collection, {}).get(doc_id)
            if doc is None:
                raise LookupError(f"No {collection} document {doc_id}.")
            merged = {**doc, **_utc(copy.deepcopy(fields))}
            check_doc(merged)
            self._data[collection][doc_id] = merged

    def delete(self, collection: str, doc_id: str) -> bool:
        with self._lock:
            return self._data.get(collection, {}).pop(doc_id, None) is not None

    def find(self, collection: str, *filters: Filter, order_by: str | None = None,
             descending: bool = False, limit: int | None = None) -> list[dict]:
        check_query(collection, filters, order_by, self.indexes)
        if any(op in ("in", "array_contains_any") and not value for _, op, value in filters):
            return []
        with self._lock:
            docs = [(i, d) for i, d in self._data.get(collection, {}).items() if _matches(d, filters)]
        docs.sort(key=lambda x: x[0])  # Firestore's own order: by document ID
        if order_by:
            docs = [(i, d) for i, d in docs if _get(d, order_by) is not _MISSING]
            # Ties go by document ID, in the same direction, as in Firestore.
            docs.sort(key=lambda x: (_sort_key(_get(x[1], order_by)), x[0]), reverse=descending)
        if limit is not None:
            docs = docs[:limit]
        return [{**copy.deepcopy(d), "id": i} for i, d in docs]

    def latest(self, collection: str, field: str = "created", limit: int = 50) -> list[dict]:
        return self.find(collection, order_by=field, descending=True, limit=limit)

    def increment(self, collection: str, doc_id: str, field: str, by: int = 1) -> int:
        """Add to a number and return the new value, safely when two requests do it at once."""
        with self._lock:
            doc = self._data.setdefault(collection, {}).setdefault(doc_id, {})
            doc[field] = int(doc.get(field) or 0) + by
            return doc[field]


# --- Firestore ---------------------------------------------------------------------------------

class FirestoreStore:
    """The app's own Firestore database. Same methods as MemoryStore."""

    def __init__(self, database: str, project: str | None = None, indexes: list[Index] | None = None):
        from google.api_core import exceptions
        from google.cloud import firestore
        from google.cloud.firestore_v1.base_query import FieldFilter

        self._firestore, self._errors, self._filter = firestore, exceptions, FieldFilter
        self._db = firestore.Client(project=project, database=database)
        self.indexes = list(indexes or [])

    def add(self, collection: str, doc: dict) -> str:
        doc_id = new_id()
        self.set(collection, doc_id, doc)
        return doc_id

    def set(self, collection: str, doc_id: str, doc: dict) -> None:
        doc = {k: v for k, v in doc.items() if k != "id"}
        check_doc(doc)
        self._db.collection(collection).document(doc_id).set(doc)

    def get(self, collection: str, doc_id: str) -> dict | None:
        snap = self._db.collection(collection).document(doc_id).get()
        return {**snap.to_dict(), "id": snap.id} if snap.exists else None

    def update(self, collection: str, doc_id: str, fields: dict) -> None:
        fields = {k: v for k, v in fields.items() if k != "id"}
        check_value(fields)
        # Firestore reads dots in update() keys as paths into maps; set(merge=True) keeps names as they are.
        ref = self._db.collection(collection).document(doc_id)
        try:
            ref.update({self._db.field_path(k): v for k, v in fields.items()})
        except self._errors.NotFound:
            raise LookupError(f"No {collection} document {doc_id}.") from None

    def delete(self, collection: str, doc_id: str) -> bool:
        ref = self._db.collection(collection).document(doc_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def find(self, collection: str, *filters: Filter, order_by: str | None = None,
             descending: bool = False, limit: int | None = None) -> list[dict]:
        check_query(collection, filters, order_by, self.indexes)
        query = self._db.collection(collection)
        for field, op, value in filters:
            if op in ("in", "array_contains_any") and not value:
                return []
            query = query.where(filter=self._filter(field, op, value))
        if order_by:
            query = query.order_by(order_by, direction=self._firestore.Query.DESCENDING if descending
                                   else self._firestore.Query.ASCENDING)
        if limit is not None:
            query = query.limit(limit)
        try:
            return [{**s.to_dict(), "id": s.id} for s in query.stream()]
        except self._errors.FailedPrecondition as e:
            if "index" in str(e).lower():
                # Google's message includes a link that creates the index; app.yaml is the lasting fix.
                raise NeedsIndex(f"Firestore needs an index for this query. Add it to app.yaml under indexes: "
                                 f"and run setup again. Google said: {e}") from None
            raise

    def latest(self, collection: str, field: str = "created", limit: int = 50) -> list[dict]:
        return self.find(collection, order_by=field, descending=True, limit=limit)

    def increment(self, collection: str, doc_id: str, field: str, by: int = 1) -> int:
        ref = self._db.collection(collection).document(doc_id)

        @self._firestore.transactional
        def bump(transaction):
            snap = ref.get(transaction=transaction)
            value = int((snap.to_dict() or {}).get(field) or 0) + by if snap.exists else by
            transaction.set(ref, {field: value}, merge=True)
            return value

        # Many people adding at once can make Firestore turn transactions away; wait a
        # moment (longer each time, with a little randomness) and try again.
        for attempt in range(30):
            try:
                return bump(self._db.transaction(max_attempts=3))
            except (self._errors.Aborted, self._errors.Conflict, ValueError) as e:
                if isinstance(e, ValueError) and "transaction" not in str(e).lower():
                    raise
                time.sleep(min(2.0, 0.02 * 2 ** min(attempt, 6)) * (0.5 + secrets.randbelow(1000) / 1000))
        raise RuntimeError(f"Couldn't add to {collection}/{doc_id}.{field}: too many changes at once. Try again.")


def make_store(environ=os.environ, indexes: list[Index] | None = None):
    """STORE=memory for local runs and tests; otherwise the database in FIRESTORE_DATABASE."""
    kind = environ.get("STORE", "firestore")
    if kind == "memory":
        return MemoryStore(indexes)
    database = environ.get("FIRESTORE_DATABASE")
    if not database:
        raise RuntimeError("FIRESTORE_DATABASE is not set. Locally, use STORE=memory.")
    return FirestoreStore(database, project=environ.get("GOOGLE_CLOUD_PROJECT"), indexes=indexes)
