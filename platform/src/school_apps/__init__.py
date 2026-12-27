"""Sign-in, roles, data and Google connections for school apps on Cloud Run behind Identity-Aware Proxy."""

from .audit import audit
from .groups import CloudIdentityGroups, GroupLookupError, NoGroups, StaticGroups
from .iap import Identity, IAPVerifier, KeyCache, SignInError
from .roles import RolesConfig, RolesFileError, User

__version__ = "0.3.0"
__all__ = [
    "audit", "CloudIdentityGroups", "GroupLookupError", "NoGroups", "StaticGroups",
    "Identity", "IAPVerifier", "KeyCache", "SignInError", "RolesConfig", "RolesFileError", "User",
]
