import pytest

from school_apps.groups import GroupLookupError, StaticGroups
from school_apps.iap import Identity
from school_apps.roles import RolesConfig, RolesFileError

CONFIG = {
    "domain": "school.org",
    "roles": {
        "admin": {"users": ["IT@school.org"]},
        "teacher": {"groups": ["faculty@school.org"]},
        "student": {"groups": ["students@school.org"]},
    },
}
GROUPS = StaticGroups({"faculty@school.org": {"ms.lee@school.org", "it@school.org"},
                       "students@school.org": {"sam@school.org"}})


def person(email):
    return Identity(email=email, subject="x")


def test_users_and_groups_give_roles():
    cfg = RolesConfig.parse(CONFIG)
    assert cfg.roles_for(person("it@school.org"), GROUPS) == {"admin", "teacher"}
    assert cfg.roles_for(person("ms.lee@school.org"), GROUPS) == {"teacher"}
    assert cfg.roles_for(person("sam@school.org"), GROUPS) == {"student"}


def test_nobody_else_gets_a_role():
    cfg = RolesConfig.parse(CONFIG)
    assert cfg.roles_for(person("parent@school.org"), GROUPS) == frozenset()


def test_other_domains_get_nothing_even_if_listed():
    cfg = RolesConfig.parse({**CONFIG, "roles": {"admin": {"users": ["it@gmail.com"]}}})
    assert cfg.roles_for(person("it@gmail.com")) == frozenset()


def test_default_role():
    cfg = RolesConfig.parse({**CONFIG, "default_role": "student"})
    assert cfg.roles_for(person("parent@school.org"), GROUPS) == {"student"}
    assert cfg.roles_for(person("ms.lee@school.org"), GROUPS) == {"teacher"}


def test_a_failed_group_check_denies_rather_than_grants():
    class Broken:
        def is_member(self, email, group):
            raise GroupLookupError("no permission")

    cfg = RolesConfig.parse(CONFIG)
    assert cfg.roles_for(person("ms.lee@school.org"), Broken()) == frozenset()


@pytest.mark.parametrize("bad", [
    {},
    {"roles": {}},
    {"roles": {"Admin!": {"users": ["a@b.org"]}}},
    {"roles": {"admin": {"users": "a@b.org"}}},
    {"roles": {"admin": {"users": ["not-an-email"]}}},
    {"roles": {"admin": {"members": ["a@b.org"]}}},
    {"roles": {"admin": {}}, "default_role": "teacher"},
    {"roles": {"admin": {}}, "everyone": True},
])
def test_malformed_files_are_rejected(bad):
    with pytest.raises(RolesFileError):
        RolesConfig.parse(bad)


def test_load_needs_the_file(tmp_path):
    with pytest.raises(RolesFileError, match="not found"):
        RolesConfig.load(tmp_path / "roles.yaml")
    (tmp_path / "roles.yaml").write_text("roles:\n  admin:\n    users: [a@b.org]\n")
    assert "admin" in RolesConfig.load(tmp_path / "roles.yaml").roles
