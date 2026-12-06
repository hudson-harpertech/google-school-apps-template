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
        unknown = set(data) - {"domain", "domains", "default_role", "roles"}
        if unknown:
            raise RolesFileError(f"{source}: unknown keys {sorted(unknown)}.")
        raw_roles = data.get("roles") or {}
        if not isinstance(raw_roles, dict) or not raw_roles:
            raise RolesFileError(f"{source}: 'roles' must list at least one role.")
        roles = {}
        for name, rule in raw_roles.items():
            if not isinstance(name, str) or not ROLE_NAME.match(name):
                raise RolesFileError(f"{source}: role name {name!r} must be lowercase letters, digits, - or _.")
            rule = rule or {}
            if not isinstance(rule, dict) or set(rule) - {"users", "groups"}:
                raise RolesFileError(f"{source}: role {name!r} may only have 'users' and 'groups'.")
            users = _emails(rule.get("users"), f"{source}: {name}.users")
            groups = _emails(rule.get("groups"), f"{source}: {name}.groups")
            roles[name] = RoleRule(users=frozenset(users), groups=tuple(groups))
        domains = data.get("domains") or ([data["domain"]] if data.get("domain") else [])
        default = data.get("default_role")
        if default is not None and default not in roles:
            raise RolesFileError(f"{source}: default_role {default!r} isn't one of the roles.")
        return cls(roles=roles, domains=frozenset(d.lower().lstrip("@") for d in domains), default_role=default)

    def domain_allowed(self, identity: Identity) -> bool:
        if not self.domains:
            return True
        return identity.email.rsplit("@", 1)[1] in self.domains

    def roles_for(self, identity: Identity, groups: GroupChecker | None = None) -> frozenset[str]:
        """Every role this person holds. Empty means no access."""
        if not self.domain_allowed(identity):
            return frozenset()
        groups = groups or NoGroups()
        held = set()
        for name, rule in self.roles.items():
            if identity.email in rule.users:
                held.add(name)
                continue
            for group in rule.groups:
                try:
                    if groups.is_member(identity.email, group):
                        held.add(name)
                        break
                except GroupLookupError as e:
                    # A broken group check denies that role rather than granting it.
                    log.error("roles: %s", e)
        if not held and self.default_role:
            held.add(self.default_role)
        return frozenset(held)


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
