"""Bounded, cancellable HTTPS JWKS retrieval for the production API."""

import asyncio
import json
import math
import time
from urllib.parse import urlparse

import httpx2 as httpx
import jwt

from experimentlift.api.auth import AuthenticationError, verified_subject


class AsyncOidcJwtVerifier:
    def __init__(self, issuer, audience, jwks_url, *, total_timeout=2, clock=time.monotonic):
        if any(urlparse(url).scheme != "https" or not urlparse(url).netloc
               for url in (issuer, jwks_url)) or not audience.strip():
            raise ValueError("OIDC issuer, audience, and HTTPS JWKS URL are required")
        if not math.isfinite(total_timeout) or total_timeout <= 0:
            raise ValueError("Total timeout must be positive and finite")
        self.issuer, self.audience, self.jwks_url = issuer, audience, jwks_url
        self.total_timeout, self.clock = total_timeout, clock
        self._client = httpx.AsyncClient(timeout=total_timeout, follow_redirects=False,
                                         limits=httpx.Limits(max_connections=8, max_keepalive_connections=2))
        self._refresh_lock = asyncio.Lock()
        self._keys = {}
        self._expires = float("-inf")
        self._last_refresh = float("-inf")

    async def subject_async(self, token):
        try:
            async with asyncio.timeout(self.total_timeout):
                if self._client.is_closed or not isinstance(token, str) or len(token) > 8192:
                    raise AuthenticationError
                header = jwt.get_unverified_header(token)
                kid = header.get("kid")
                if header.get("alg") != "RS256" or not isinstance(kid, str) or not 1 <= len(kid) <= 256:
                    raise AuthenticationError
                if self.clock() >= self._expires or kid not in self._keys:
                    await self._refresh(kid)
                key = self._keys.get(kid)
                if key is None or self.clock() >= self._expires:
                    raise AuthenticationError
                return verified_subject(token, key, self.issuer, self.audience)
        except (TimeoutError, httpx.HTTPError, jwt.PyJWTError, ValueError, TypeError, KeyError, RecursionError) as exc:
            raise AuthenticationError from exc

    async def _refresh(self, kid):
        async with self._refresh_lock:
            now = self.clock()
            if kid in self._keys and now < self._expires:
                return
            # A global cooldown bounds unknown-kid traffic without per-kid state.
            if now - self._last_refresh < 1:
                raise AuthenticationError
            self._last_refresh = now
            async with self._client.stream("GET", self.jwks_url, headers={"Accept-Encoding": "identity"}) as response:
                if response.status_code != 200 or response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise AuthenticationError
                data = bytearray()
                async for chunk in response.aiter_raw():
                    if len(data) + len(chunk) > 65536:
                        raise AuthenticationError
                    data.extend(chunk)
                document = json.loads(data)
            self._keys = self._parse_keys(document)
            self._expires = self.clock() + 300

    @staticmethod
    def _parse_keys(document):
        items = document.get("keys") if isinstance(document, dict) else None
        if not isinstance(items, list) or not 1 <= len(items) <= 32:
            raise AuthenticationError
        keys = {}
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise AuthenticationError
            kid = item.get("kid")
            if not isinstance(kid, str) or not 1 <= len(kid) <= 256 or kid in seen:
                raise AuthenticationError
            seen.add(kid)
            if item.get("kty") != "RSA" or item.get("alg", "RS256") != "RS256" or item.get("use", "sig") != "sig":
                continue
            if "key_ops" in item:
                operations = item["key_ops"]
                if not isinstance(operations, list) or any(not isinstance(op, str) for op in operations):
                    raise AuthenticationError
                if "verify" not in operations:
                    continue
            if any(field in item for field in ("d", "p", "q", "dp", "dq", "qi")):
                raise AuthenticationError
            if not isinstance(item.get("n"), str) or len(item["n"]) > 1400:
                raise AuthenticationError
            if not isinstance(item.get("e"), str) or len(item["e"]) > 8:
                raise AuthenticationError
            key = jwt.algorithms.RSAAlgorithm.from_jwk(item)
            if not 2048 <= key.key_size <= 8192:
                raise AuthenticationError
            keys[kid] = key
        if not keys:
            raise AuthenticationError
        return keys

    async def aclose(self):
        await self._client.aclose()
