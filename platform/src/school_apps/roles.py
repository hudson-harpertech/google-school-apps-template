"""Who has which role in an app, from its roles.yaml.

roles.yaml lives in the app's repo and changes only through a reviewed pull
request (CODEOWNERS makes IT approve it). Example:

    domain: school.org          # optional: only these accounts, even if IAP lets others in
    default_role: null          # role for anyone signed in who matches nothing; null means no access
    roles:
      admin:
        users: [it@school.org]
      teacher:
        groups: [faculty@school.org]
      student:
        groups: [students@school.org]

A person can hold several roles. Role names are up to each app.

Guests from outside the school's domain hold no role unless a "guests"
section names them. Then they get the one role "guest", and nothing else:
not default_role, and no role listed under "roles" even if an address or
group there would match. Apps give guests only what they've been invited to.

    guests:
      groups: [app-guests@school.org]   # a Google Group allowed outside members
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .groups import GroupChecker, GroupLookupError, NoGroups
from .iap import Identity

log = logging.getLogger(__name__)
ROLE_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
GUEST = "guest"


class RolesFileError(ValueError):
    """roles.yaml is missing or malformed. Apps refuse to start rather than guess."""


@dataclass(frozen=True)
class RoleRule:
    users: frozenset[str] = frozenset()
    groups: tuple[str, ...] = ()


@dataclass(frozen=True)
class RolesConfig:
    roles: dict[str, RoleRule]
    domains: frozenset[str] = frozenset()
    default_role: str | None = None
    guests: RoleRule | None = None

    @classmethod
    def load(cls, path: str | Path) -> "RolesConfig":
        path = Path(path)
        if not path.is_file():
            raise RolesFileError(f"{path} not found. Every app needs a roles.yaml.")
        try:
            data = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError as e:
            raise RolesFileError(f"{path} isn't valid YAML: {e}") from None
        return cls.parse(data, source=str(path))

    @classmethod
    def parse(cls, data: dict, source: str = "roles.yaml") -> "RolesConfig":
        if not isinstance(data, dict):
            raise RolesFileError(f"{source}: expected a mapping at the top level.")
        unknown = set(data) - {"domain", "domains", "default_role", "roles", "guests"}
        if unknown:
            raise RolesFileError(f"{source}: unknown keys {sorted(unknown)}.")
        raw_roles = data.get("roles") or {}
        if not isinstance(raw_roles, dict) or not raw_roles:
            raise RolesFileError(f"{source}: 'roles' must list at least one role.")
        roles = {}
        for name, rule in raw_roles.items():
            if not isinstance(name, str) or not ROLE_NAME.match(name):
                raise RolesFileError(f"{source}: role name {name!r} must be lowercase letters, digits, - or _.")
            if name == GUEST:
                raise RolesFileError(f"{source}: 'guest' is reserved for the guests section.")
            roles[name] = _rule(rule, f"{source}: role {name!r}")
        domains = data.get("domains") or ([data["domain"]] if data.get("domain") else [])
        default = data.get("default_role")
        if default is not None and default not in roles:
            raise RolesFileError(f"{source}: default_role {default!r} isn't one of the roles.")
        guests = None
        if data.get("guests") is not None:
            if not domains:
                raise RolesFileError(f"{source}: guests needs a domain, so the app can tell who is a guest.")
            guests = _rule(data["guests"], f"{source}: guests")
        return cls(roles=roles, domains=frozenset(d.lower().lstrip("@") for d in domains), default_role=default,
                   guests=guests)

    def domain_allowed(self, identity: Identity) -> bool:
        if not self.domains:
            return True
        return identity.email.rsplit("@", 1)[1] in self.domains

    def roles_for(self, identity: Identity, groups: GroupChecker | None = None) -> frozenset[str]:
        """Every role this person holds. Empty means no access."""
        groups = groups or NoGroups()
        if not self.domain_allowed(identity):
            if self.guests and _matches(identity.email, self.guests, groups):
                return frozenset({GUEST})
            return frozenset()
        held = {name for name, rule in self.roles.items() if _matches(identity.email, rule, groups)}
        if not held and self.default_role:
            held.add(self.default_role)
        return frozenset(held)


def _matches(email: str, rule: RoleRule, groups: GroupChecker) -> bool:
    if email in rule.users:
        return True
    for group in rule.groups:
        try:
            if groups.is_member(email, group):
                return True
        except GroupLookupError as e:
            # A broken group check denies rather than grants.
            log.error("roles: %s", e)
    return False


def _rule(rule, where: str) -> RoleRule:
    rule = rule or {}
    if not isinstance(rule, dict) or set(rule) - {"users", "groups"}:
        raise RolesFileError(f"{where} may only have 'users' and 'groups'.")
    users = _emails(rule.get("users"), f"{where}.users")
    groups = _emails(rule.get("groups"), f"{where}.groups")
    return RoleRule(users=frozenset(users), groups=tuple(groups))


def _emails(value, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and "@" in v for v in value):
        raise RolesFileError(f"{where} must be a list of email addresses.")
    return [v.strip().lower() for v in value]


@dataclass(frozen=True)
class User:
    """The signed-in person and the roles they hold in this app."""

    email: str
    roles: frozenset[str] = field(default_factory=frozenset)
    domain: str | None = None

    def has_role(self, *names: str) -> bool:
        return bool(self.roles.intersection(names))

    @property
    def is_guest(self) -> bool:
        return GUEST in self.roles
