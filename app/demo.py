"""Made-up data for local runs (DEMO=1) and the quality check, so pages show
what they look like with things in them. Never real people or students.
Keep it in step with what the app stores."""

from datetime import timedelta

from .store import now


def fill(store) -> None:
    start = now()
    for n, text in enumerate([
        "The library is open until 6pm this week for exam study.",
        "Picture day is Thursday. Forms are at the front desk.",
        "Staff meeting moved to Room 12, 3:30pm.",
    ]):
        store.add("announcements", {"text": text, "author": "ms.lee@school.org", "created": start - timedelta(hours=n * 26)})
