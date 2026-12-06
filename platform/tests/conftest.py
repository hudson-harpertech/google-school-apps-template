import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from school_apps.iap import ISSUER, IAPVerifier, KeyCache

AUDIENCE = "/projects/123456/locations/us-west1/services/demo-app"


class FakeIAP:
    """Signs tokens the way IAP does, with a key the verifier is told to trust."""

    def __init__(self):
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.kid = "test-key-1"
        self.fetches = 0

    def keys(self):
        self.fetches += 1
        return {self.kid: self.private_key.public_key()}

    def token(self, email="teacher@school.org", audience=AUDIENCE, issuer=ISSUER, lifetime=600,
              kid=None, key=None, extra=None, drop=()):
        now = int(time.time())
        claims = {"iss": issuer, "aud": audience, "sub": f"accounts.google.com:{abs(hash(email))}",
                  "email": email, "hd": email.rsplit("@", 1)[-1], "iat": now, "exp": now + lifetime}
        claims.update(extra or {})
        for name in drop:
            claims.pop(name, None)
        return jwt.encode(claims, key or self.private_key, algorithm="ES256", headers={"kid": kid or self.kid})


@pytest.fixture
def iap():
    return FakeIAP()


@pytest.fixture
def verifier(iap):
    return IAPVerifier(AUDIENCE, keys=KeyCache(fetch=iap.keys))
