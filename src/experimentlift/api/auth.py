"""Verify externally issued OIDC access tokens before database access."""

from typing import Protocol
from urllib.error import URLError
from urllib.parse import urlparse

import jwt


class AuthenticationError(Exception):
    """The caller has no verified identity."""


class TokenVerifier(Protocol):
    def subject(self, token: str) -> str: ...


def verified_subject(token, key, issuer, audience):
    """Apply the same fixed algorithm and required claims to both transports."""
    claims = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer, audience=audience,
                        options={"require": ["iss", "aud", "sub", "exp"]})
    subject = claims["sub"]
    if not isinstance(subject, str) or not 1 <= len(subject) <= 256 or not subject.strip():
        raise AuthenticationError
    return subject


class OidcJwtVerifier:
    def __init__(self, issuer: str, audience: str, jwks_url: str):
        issuer_url = urlparse(issuer)
        keys_url = urlparse(jwks_url)
        if (
            issuer_url.scheme != "https" or not issuer_url.netloc
            or keys_url.scheme != "https" or not keys_url.netloc
            or not audience.strip()
        ):
            raise ValueError("OIDC issuer, audience, and HTTPS JWKS URL are required")
        self.issuer = issuer
        self.audience = audience
        self.keys = jwt.PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=300, timeout=2)

    def subject(self, token: str) -> str:
        try:
            signing_key = self.keys.get_signing_key_from_jwt(token)
            return verified_subject(token, signing_key.key, self.issuer, self.audience)
        except (jwt.PyJWTError, jwt.PyJWKClientError, URLError, KeyError, TypeError, ValueError) as exc:
            raise AuthenticationError from exc
