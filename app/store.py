"""Where the app keeps its data.

On Cloud Run this is the app's own Firestore database (FIRESTORE_DATABASE),
which only this app's service account can reach. Locally and in tests
(STORE=memory) it's an in-memory stand-in that forgets everything on restart.

Keep student information out of the store unless app.yaml says
student_data: true and IT has reviewed the app.
"""

from __future__ import annotations

import itertools
import os
import threading
from datetime import datetime, timezone


def now() -> datetime:
    return datetime.now(timezone.utc)


class MemoryStore:
    def __init__(self):
        self._data: dict[str, dict[str, dict]] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def add(self, collection: str, doc: dict) -> str:
        with self._lock:
            doc_id = f"m{next(self._ids)}"
            self._data.setdefault(collection, {})[doc_id] = dict(doc)
            return doc_id

    def get(self, collection: str, doc_id: str) -> dict | None:
        doc = self._data.get(collection, {}).get(doc_id)
        return {**doc, "id": doc_id} if doc else None

    def latest(self, collection: str, field: str = "created", limit: int = 50) -> list[dict]:
        docs = [{**d, "id": i} for i, d in self._data.get(collection, {}).items()]
        return sorted(docs, key=lambda d: d[field], reverse=True)[:limit]

    def delete(self, collection: str, doc_id: str) -> bool:
        with self._lock:
            return self._data.get(collection, {}).pop(doc_id, None) is not None


class FirestoreStore:
    def __init__(self, database: str, project: str | None = None):
        from google.cloud import firestore

        self._firestore = firestore
        self._db = firestore.Client(project=project, database=database)

    def add(self, collection: str, doc: dict) -> str:
        _, ref = self._db.collection(collection).add(doc)
        return ref.id

    def get(self, collection: str, doc_id: str) -> dict | None:
        snap = self._db.collection(collection).document(doc_id).get()
        return {**snap.to_dict(), "id": snap.id} if snap.exists else None

    def latest(self, collection: str, field: str = "created", limit: int = 50) -> list[dict]:
        query = self._db.collection(collection).order_by(
            field, direction=self._firestore.Query.DESCENDING).limit(limit)
        return [{**s.to_dict(), "id": s.id} for s in query.stream()]

    def delete(self, collection: str, doc_id: str) -> bool:
        ref = self._db.collection(collection).document(doc_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True


def make_store(environ=os.environ):
    kind = environ.get("STORE", "firestore")
    if kind == "memory":
        return MemoryStore()
    database = environ.get("FIRESTORE_DATABASE")
    if not database:
        raise RuntimeError("FIRESTORE_DATABASE is not set. Locally, use STORE=memory.")
    return FirestoreStore(database, project=environ.get("GOOGLE_CLOUD_PROJECT"))
