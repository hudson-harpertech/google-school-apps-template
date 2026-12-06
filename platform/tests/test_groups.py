import pytest

from school_apps.groups import CloudIdentityGroups, GroupLookupError


class Response:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body


class FakeSession:
    """Answers like the Cloud Identity API for one group with one member."""

    def __init__(self, lookup_status=200):
        self.calls, self.lookup_status = [], lookup_status

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if url.endswith("/groups:lookup"):
            if self.lookup_status != 200:
                return Response(self.lookup_status)
            return Response(200, {"name": "groups/abc123"})
        assert url.endswith("/groups/abc123/memberships:lookup")
        if params["memberKey.id"] == "ms.lee@school.org":
            return Response(200, {"name": "groups/abc123/memberships/1"})
        return Response(404)


def test_membership_and_caching():
    now = [0.0]
    session = FakeSession()
    groups = CloudIdentityGroups(session=session, clock=lambda: now[0])
    assert groups.is_member("Ms.Lee@school.org", "faculty@school.org")
    assert not groups.is_member("sam@school.org", "faculty@school.org")
    calls = len(session.calls)
    assert groups.is_member("ms.lee@school.org", "faculty@school.org")
    assert len(session.calls) == calls  # remembered
    now[0] = 601
    groups.is_member("ms.lee@school.org", "faculty@school.org")
    assert len(session.calls) == calls + 1  # asked again after 10 minutes


@pytest.mark.parametrize("status", [403, 404])
def test_unknown_or_forbidden_group_raises(status):
    groups = CloudIdentityGroups(session=FakeSession(lookup_status=status))
    with pytest.raises(GroupLookupError, match="Groups Reader"):
        groups.is_member("ms.lee@school.org", "faculty@school.org")
