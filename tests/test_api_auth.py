"""OIDC verifier rejects untrusted JWTs without making a real network call."""

import json
from urllib.error import URLError
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from experimentlift.api.auth import AuthenticationError, OidcJwtVerifier


@pytest.fixture
def signer(monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = "test-key"
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _self: {"keys": [public_jwk]})

    def make_token(**changes):
        now = datetime.now(UTC)
        claims = {
            "iss": "https://issuer.example",
            "aud": "experimentlift-api",
            "sub": "user-123",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        }
        claims.update(changes)
        return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "test-key"})

    return make_token


def _verifier():
    return OidcJwtVerifier(
        issuer="https://issuer.example",
        audience="experimentlift-api",
        jwks_url="https://issuer.example/keys",
    )


def test_valid_oidc_token_maps_to_subject(signer):
    assert _verifier().subject(signer()) == "user-123"


@pytest.mark.parametrize("changes", [
    {"iss": "https://other.example"},
    {"aud": "other-api"},
    {"exp": datetime.now(UTC) - timedelta(minutes=1)},
    {"sub": ""},
    {"sub": "x" * 257},
    {"exp": None},
])
def test_invalid_claims_are_rejected(signer, changes):
    with pytest.raises(AuthenticationError):
        _verifier().subject(signer(**changes))


def test_malformed_or_wrongly_signed_token_is_rejected(signer):
    verifier = _verifier()
    with pytest.raises(AuthenticationError):
        verifier.subject("not-a-token")
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(UTC)
    forged = jwt.encode({
        "iss": "https://issuer.example", "aud": "experimentlift-api",
        "sub": "user-123", "iat": now, "exp": now + timedelta(minutes=5),
    }, other_key, algorithm="RS256", headers={"kid": "test-key"})
    with pytest.raises(AuthenticationError):
        verifier.subject(forged)


def test_untrusted_jwks_endpoint_is_rejected():
    with pytest.raises(ValueError):
        OidcJwtVerifier(
            issuer="https://issuer.example", audience="experimentlift-api",
            jwks_url="http://issuer.example/keys",
        )


def test_jwks_outage_fails_authentication(monkeypatch, signer):
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _self: (_ for _ in ()).throw(URLError("unavailable")))
    with pytest.raises(AuthenticationError):
        _verifier().subject(signer())
