"""Security contracts for the disposable OIDC issuer, never production auth."""

import base64
import hashlib

import jwt
import pytest

from m4_oidc_fixture import CLIENT, CLIENT_SECRET, REDIRECT, CodeStore, IssuerKeys, create_issuer, issue_tokens


def challenge(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def test_authorization_code_is_bound_to_pkce_redirect_and_one_use():
    store = CodeStore()
    code = store.issue("owner", "https://app.example/callback", challenge("v" * 43), None)
    with pytest.raises(ValueError):
        store.consume(code, "https://app.example/callback", "wrong" * 10)
    # A failed exchange burns the code as well; no oracle/retry window.
    with pytest.raises(ValueError):
        store.consume(code, "https://app.example/callback", "v" * 43)
    code = store.issue("owner", "https://app.example/callback", challenge("v" * 43), "nonce")
    assert store.consume(code, "https://app.example/callback", "v" * 43)["subject"] == "owner"
    with pytest.raises(ValueError):
        store.consume(code, "https://app.example/callback", "v" * 43)


def test_expired_or_wrong_redirect_codes_are_rejected():
    now = [100.0]
    store = CodeStore(clock=lambda: now[0])
    code = store.issue("owner", "https://app.example/callback", challenge("v" * 43), None)
    now[0] = 161
    with pytest.raises(ValueError):
        store.consume(code, "https://app.example/callback", "v" * 43)
    code = store.issue("owner", "https://app.example/callback", challenge("v" * 43), None)
    with pytest.raises(ValueError):
        store.consume(code, "https://evil.example/callback", "v" * 43)


def test_tokens_have_separate_audiences_and_explicit_signed_provenance():
    keys = IssuerKeys.generate()
    tokens = issue_tokens(keys, {"subject": "owner", "nonce": "nonce"})
    access = jwt.decode(tokens["access_token"], keys.public_key, algorithms=["RS256"],
                        audience="experimentlift-test-api", issuer="https://127.0.0.1:8443")
    identity = jwt.decode(tokens["id_token"], keys.public_key, algorithms=["RS256"],
                          audience="disposable-ci-client", issuer="https://127.0.0.1:8443")
    assert access["sub"] == identity["sub"] == "owner"
    assert identity["nonce"] == "nonce"
    with pytest.raises(jwt.InvalidAudienceError):
        jwt.decode(tokens["id_token"], keys.public_key, algorithms=["RS256"], audience="experimentlift-test-api")


def test_discovery_and_code_exchange_require_pkce_client_and_exact_redirect():
    import re
    from urllib.parse import parse_qs, urlparse

    from fastapi.testclient import TestClient

    keys = IssuerKeys.generate()
    with TestClient(create_issuer(keys)) as client:
        assert client.get("/.well-known/openid-configuration").json()["code_challenge_methods_supported"] == ["S256"]
        params = {"client_id": CLIENT, "redirect_uri": REDIRECT, "response_type": "code",
                  "code_challenge_method": "S256", "code_challenge": challenge("v" * 43),
                  "state": "state", "scope": "openid profile"}
        assert client.get("/authorize", params={**params, "redirect_uri": "https://evil.example"}).status_code == 400
        assert client.get("/authorize", params={**params, "code_challenge_method": "plain"}).status_code == 400
        page = client.get("/authorize", params=params)
        ticket = re.search(r'name="ticket" value="([^"]+)"', page.text).group(1)
        response = client.post("/approve", data={"ticket": ticket}, follow_redirects=False)
        returned = parse_qs(urlparse(response.headers["location"]).query)
        assert returned["state"] == ["state"]
        body = {"grant_type": "authorization_code", "code": returned["code"][0],
                "redirect_uri": REDIRECT, "code_verifier": "v" * 43}
        assert client.post("/token", data=body).status_code == 401
        basic = "Basic " + base64.b64encode(f"{CLIENT}:{CLIENT_SECRET}".encode()).decode()
        tokens = client.post("/token", data=body, headers={"authorization": basic})
        assert tokens.status_code == 200
        access = tokens.json()["access_token"]
        assert client.get("/userinfo", headers={"authorization": f"Bearer {access}"}).json()["sub"] == "owner"
        assert client.post("/token", data=body, headers={"authorization": basic}).status_code == 400
        assert client.get("/userinfo", headers={"authorization": "Bearer invalid"}).status_code == 401
