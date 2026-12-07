"""Checking Google Group membership, so roles.yaml can name groups.

The app's service account asks the Cloud Identity API whether a person is in
a group. For that to work, a Google Workspace admin gives the app's service
account the "Groups Reader" admin role once (the setup script explains how).
No domain-wide delegation is needed.

v1 checks direct membership only: a person in a group that is itself inside
the named group doesn't count. Name the groups people are actually in.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Protocol
from urllib.parse import quote

API = "https://cloudidentity.googleapis.com/v1"
SCOPE = "https://www.googleapis.com/auth/cloud-identity.groups.readonly"


class GroupLookupError(Exception):
    """The group couldn't be checked (not found, or no permission)."""


class GroupChecker(Protocol):
    def is_member(self, email: str, group: str) -> bool: ...

    def members(self, group: str) -> list[str]:
        """Email addresses of the group's direct members who are people."""
        ...


class NoGroups:
    """For apps whose roles.yaml names only people, or when group checks are off."""

    def is_member(self, email: str, group: str) -> bool:
        return False

    def members(self, group: str) -> list[str]:
        return []


class StaticGroups:
    """Fixed memberships, for local runs and tests: {group: {emails}}."""

    def __init__(self, members: dict[str, set[str]]):
        self._members = {g.lower(): {e.lower() for e in es} for g, es in members.items()}

    def is_member(self, email: str, group: str) -> bool:
        return email.lower() in self._members.get(group.lower(), set())

    def members(self, group: str) -> list[str]:
        return sorted(self._members.get(group.lower(), set()))


class CloudIdentityGroups:
    """Direct membership from the Cloud Identity API, remembered for a while so
    each page load doesn't make an API call."""

    def __init__(self, session=None, ttl: float = 600, clock: Callable[[], float] = time.monotonic):
        self._session = session
        self._ttl, self._clock = ttl, clock
        self._names: dict[str, str] = {}
        self._answers: dict[tuple[str, str], tuple[bool, float]] = {}
        self._lists: dict[str, tuple[list[str], float]] = {}
        self._lock = threading.Lock()

    @property
    def session(self):
        if self._session is None:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession

            credentials, _ = google.auth.default(scopes=[SCOPE])
            self._session = AuthorizedSession(credentials)
        return self._session

    def _group_name(self, group: str) -> str:
        if group not in self._names:
            r = self.session.get(f"{API}/groups:lookup", params={"groupKey.id": group}, timeout=10)
            if r.status_code != 200:
                raise GroupLookupError(
                    f"Couldn't find group {group} (HTTP {r.status_code}). Check the address, and that the "
                    "app's service account has the Groups Reader admin role in Google Workspace.")
            self._names[group] = r.json()["name"]
        return self._names[group]

    def is_member(self, email: str, group: str) -> bool:
        email, group = email.lower(), group.lower()
        now = self._clock()
        with self._lock:
            cached = self._answers.get((email, group))
            if cached and now - cached[1] < self._ttl:
                return cached[0]
            name = self._group_name(group)
            r = self.session.get(f"{API}/{quote(name, safe='/')}/memberships:lookup",
                                 params={"memberKey.id": email}, timeout=10)
            if r.status_code == 200:
                answer = True
            elif r.status_code == 404:
                answer = False
            else:
                raise GroupLookupError(f"Couldn't check membership of {group} (HTTP {r.status_code}).")
            self._answers[(email, group)] = (answer, now)
            return answer

    def members(self, group: str) -> list[str]:
        """Direct members who are people (not groups or service accounts), remembered for a while."""
        group = group.lower()
        now = self._clock()
        with self._lock:
            cached = self._lists.get(group)
            if cached and now - cached[1] < self._ttl:
                return list(cached[0])
            name = self._group_name(group)
            found, token = [], None
            for _ in range(50):  # at most 10,000 members
                params = {"pageSize": 200, **({"pageToken": token} if token else {})}
                r = self.session.get(f"{API}/{quote(name, safe='/')}/memberships", params=params, timeout=10)
                if r.status_code != 200:
                    raise GroupLookupError(f"Couldn't list members of {group} (HTTP {r.status_code}).")
                body = r.json()
                for m in body.get("memberships", []):
                    if m.get("type", "USER") == "USER":
                        email = (m.get("preferredMemberKey") or {}).get("id", "").lower()
                        if "@" in email:
                            found.append(email)
                token = body.get("nextPageToken")
                if not token:
                    break
            found = sorted(set(found))
            self._lists[group] = (found, now)
            return list(found)
