"""Where the app keeps its data: its own Firestore database on Cloud Run, and an
in-memory stand-in locally and in tests (STORE=memory) that behaves like
Firestore. Both come from the sign-in library (platform/src/school_apps/store.py),
which says what each method does.

    store.add(collection, doc) -> id         store.get(collection, id)
    store.set(collection, id, doc)           store.update(collection, id, fields)
    store.delete(collection, id)             store.increment(collection, id, field)
    store.find(collection, (field, op, value), ..., order_by=..., descending=..., limit=...)
    store.latest(collection, field="created", limit=50)

A query on more than one field, or filtered on one field and sorted by
another, needs a composite index: list it in app.yaml under indexes:, and
tests will tell you when you've missed one.

Keep student information out of the store unless app.yaml says
student_data: true and IT has reviewed the app.
"""

from school_apps.store import FirestoreStore, MemoryStore, NeedsIndex, load_indexes, make_store, now  # noqa: F401
