"""Checking who is signed in, from the header Identity-Aware Proxy (IAP) adds.

IAP signs every request it lets through with a short-lived JWT in the
``X-Goog-IAP-JWT-Assertion`` header. This module verifies that token against
Google's published keys, its issuer and its audience (which names this one
Cloud Run service), and only then trusts the email inside it.

IAP also sends a plain ``X-Goog-Authenticated-User-Email`` header. Anyone who
can reach the service without going through IAP could set that header to
anything, so this library never reads it.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Callable, Mapping

import jwt
import requests

ASSERTION_HEADER = "X-Goog-IAP-JWT-Assertion"
ISSUER = "https://cloud.google.com/iap"
KEYS_URL = "https://www.gstatic.com/iap/verify/public_key-jwk"
ALGORITHMS = ["ES256"]  # IAP signs with ES256 only; anything else is refused.


class SignInError(Exception):
    """The request carries no valid IAP sign-in. The message is safe to log."""


@dataclass(frozen=True)
class Identity:
    """Who IAP says is signed in. Roles are worked out separately (roles.py)."""

    email: str
    subject: str
    domain: str | None = None


def fetch_iap_keys(timeout: float = 5.0) -> dict[str, object]:
    """Google's current IAP signing keys, as {key id: public key}."""
    response = requests.get(KEYS_URL, timeout=timeout)
    response.raise_for_status()
    return keys_from_jwks(response.json())


def keys_from_jwks(jwks: Mapping) -> dict[str, object]:
    keys = {}
    for entry in jwks.get("keys", []):
        kid = entry.get("kid")
        if kid and entry.get("kty") == "EC":
            keys[kid] = jwt.algorithms.ECAlgorithm.from_jwk(json.dumps(entry))
    return keys


class KeyCache:
    """Keeps IAP's public keys for an hour, and re-fetches early (at most once a
    minute) when a token names a key it hasn't seen, since Google rotates them."""

    def __init__(self, fetch: Callable[[], dict[str, object]] = fetch_iap_keys,
                 max_age: float = 3600, min_refresh: float = 60, clock: Callable[[], float] = time.monotonic):
        self._fetch, self._max_age, self._min_refresh, self._clock = fetch, max_age, min_refresh, clock
        self._keys: dict[str, object] = {}
        self._fetched_at: float | None = None
        self._lock = threading.Lock()

    def get(self, kid: str):
        with self._lock:
            now = self._clock()
            stale = self._fetched_at is None or now - self._fetched_at > self._max_age
            unknown = kid not in self._keys
            may_refresh = self._fetched_at is None or now - self._fetched_at > self._min_refresh
            if stale or (unknown and may_refresh):
                self._keys = self._fetch()
                self._fetched_at = now
            return self._keys.get(kid)


class IAPVerifier:
    """Verifies IAP's signed header for one audience.

    ``audience`` is the value IAP puts in the token for this service. For IAP
    turned on directly on a Cloud Run service it has the form
    ``/projects/PROJECT_NUMBER/locations/REGION/services/SERVICE``; the setup
    script sets it in the ``IAP_AUDIENCE`` environment variable.
    """

    def __init__(self, audience: str, keys: KeyCache | None = None, leeway: int = 30):
        if not audience:
            raise ValueError("IAP_AUDIENCE is not set, so sign-ins can't be checked.")
        self.audience = audience
        self.keys = keys or KeyCache()
        self.leeway = leeway

    def verify(self, token: str | None) -> Identity:
        if not token:
            raise SignInError("No IAP sign-in header on the request.")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as e:
            raise SignInError(f"IAP header is not a valid token: {e}") from None
        if header.get("alg") not in ALGORITHMS:
            raise SignInError(f"IAP header uses algorithm {header.get('alg')!r}, not ES256.")
        key = self.keys.get(header.get("kid", ""))
        if key is None:
            raise SignInError("IAP header was signed with a key Google doesn't publish.")
        try:
            claims = jwt.decode(
                token, key, algorithms=ALGORITHMS, audience=self.audience, issuer=ISSUER,
                leeway=self.leeway, options={"require": ["exp", "iat", "aud", "iss", "sub", "email"]},
            )
        except jwt.InvalidTokenError as e:
            raise SignInError(f"IAP header failed verification: {e}") from None
        email = str(claims["email"]).strip().lower()
        if "@" not in email:
            raise SignInError("IAP header has no usable email.")
        domain = claims.get("hd")
        return Identity(email=email, subject=str(claims["sub"]), domain=domain.lower() if domain else None)
