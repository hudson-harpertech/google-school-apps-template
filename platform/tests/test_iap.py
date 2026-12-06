import base64
import json

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from school_apps.iap import IAPVerifier, KeyCache, SignInError, keys_from_jwks


def test_valid_token_gives_the_email(iap, verifier):
    who = verifier.verify(iap.token(email="Teacher@School.org"))
    assert who.email == "teacher@school.org"
    assert who.domain == "school.org"


def test_missing_header_is_refused(verifier):
    with pytest.raises(SignInError, match="No IAP"):
        verifier.verify(None)


@pytest.mark.parametrize("change", [
    {"audience": "/projects/123456/locations/us-west1/services/other-app"},  # another app's token
    {"issuer": "https://accounts.google.com"},
    {"lifetime": -3600},  # expired
])
def test_wrong_claims_are_refused(iap, verifier, change):
    with pytest.raises(SignInError):
        verifier.verify(iap.token(**change))


@pytest.mark.parametrize("claim", ["email", "sub", "exp"])
def test_missing_claims_are_refused(iap, verifier, claim):
    with pytest.raises(SignInError):
        verifier.verify(iap.token(drop=[claim]))


def test_token_signed_by_another_key_is_refused(iap, verifier):
    forged = iap.token(key=ec.generate_private_key(ec.SECP256R1()))
    with pytest.raises(SignInError):
        verifier.verify(forged)


def test_unknown_key_id_is_refused(iap, verifier):
    with pytest.raises(SignInError, match="key"):
        verifier.verify(iap.token(kid="not-a-google-key"))


def _b64(data) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def test_unsigned_token_is_refused(iap, verifier):
    good = jwt.decode(iap.token(), options={"verify_signature": False})
    unsigned = f"{_b64({'alg': 'none', 'kid': iap.kid})}.{_b64(good)}."
    with pytest.raises(SignInError, match="algorithm"):
        verifier.verify(unsigned)


def test_hmac_token_is_refused(iap, verifier):
    # The classic attack: sign with HS256 using a public value as the "secret".
    good = jwt.decode(iap.token(), options={"verify_signature": False})
    forged = jwt.encode(good, "a" * 32, algorithm="HS256", headers={"kid": iap.kid})
    with pytest.raises(SignInError, match="algorithm"):
        verifier.verify(forged)


def test_garbage_is_refused(verifier):
    with pytest.raises(SignInError):
        verifier.verify("not.a.token")


def test_audience_is_required():
    with pytest.raises(ValueError, match="IAP_AUDIENCE"):
        IAPVerifier("")


def test_keys_are_cached_and_refreshed_for_new_key_ids(iap):
    now = [0.0]
    cache = KeyCache(fetch=iap.keys, clock=lambda: now[0])
    v = IAPVerifier("/projects/123456/locations/us-west1/services/demo-app", keys=cache)
    for _ in range(5):
        v.verify(iap.token())
    assert iap.fetches == 1
    now[0] = 30
    with pytest.raises(SignInError):
        v.verify(iap.token(kid="rotated"))
    assert iap.fetches == 1  # an unknown key id doesn't refetch more than once a minute
    now[0] = 120
    with pytest.raises(SignInError):
        v.verify(iap.token(kid="rotated"))
    assert iap.fetches == 2
    now[0] = 4000
    v.verify(iap.token())
    assert iap.fetches == 3  # stale after an hour


def test_keys_from_jwks_reads_ec_keys(iap):
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(iap.private_key.public_key()))
    jwk["kid"] = "k1"
    keys = keys_from_jwks({"keys": [jwk, {"kid": "r1", "kty": "RSA"}]})
    assert list(keys) == ["k1"]
