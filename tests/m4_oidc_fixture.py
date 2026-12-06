"""Loopback-only disposable HTTPS OIDC issuer for integration tests.

Not installed with the package. Keys are generated per CI run, never committed.
"""

import argparse
import base64
import hashlib
import hmac
import html
import ipaddress
import json
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode

import jwt
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

ISSUER = "https://127.0.0.1:8443"
CLIENT = "disposable-ci-client"
CLIENT_SECRET = "disposable-ci-only"
REDIRECT = "http://localhost:3000/api/auth/callback/experimentlift"
RUNTIME = Path(__file__).resolve().parents[1] / ".oidc-runtime"


@dataclass(frozen=True)
class IssuerKeys:
    private_key: rsa.RSAPrivateKey

    @classmethod
    def generate(cls):
        return cls(rsa.generate_private_key(public_exponent=65537, key_size=2048))

    @property
    def public_key(self):
        return self.private_key.public_key()

    def jwk(self):
        return {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.public_key)),
                "kid": "disposable-m4", "use": "sig", "alg": "RS256"}


class CodeStore:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.codes = {}

    def issue(self, subject, redirect_uri, challenge, nonce):
        now = self.clock()
        self.codes = {key: value for key, value in self.codes.items() if value["expires"] > now}
        if len(self.codes) >= 100:
            raise ValueError("fixture capacity reached")
        code = secrets.token_urlsafe(32)
        self.codes = {**self.codes, code: {"subject": subject, "redirect": redirect_uri,
            "challenge": challenge, "nonce": nonce, "expires": now + 60}}
        return code

    def consume(self, code, redirect_uri, verifier):
        value = self.codes.get(code)
        self.codes = {key: entry for key, entry in self.codes.items() if key != code}
        actual = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        if (not value or value["expires"] <= self.clock() or value["redirect"] != redirect_uri
                or not 43 <= len(verifier) <= 128 or not hmac.compare_digest(actual, value["challenge"])):
            raise ValueError("invalid authorization code")
        return value


def issue_tokens(keys, grant):
    now = int(time.time())
    common = {"iss": ISSUER, "sub": grant["subject"], "iat": now, "exp": now + 300}
    access = jwt.encode({**common, "aud": "experimentlift-test-api"}, keys.private_key,
                        algorithm="RS256", headers={"kid": "disposable-m4"})
    identity = jwt.encode({**common, "aud": CLIENT, "name": "Synthetic owner",
        "email": "synthetic@example.invalid", **({"nonce": grant["nonce"]} if grant["nonce"] else {})},
        keys.private_key, algorithm="RS256", headers={"kid": "disposable-m4"})
    return {"access_token": access, "id_token": identity, "token_type": "Bearer",
            "expires_in": 300, "scope": "openid profile email"}


async def form(request):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 4096:
            raise ValueError("fixture body too large")
    values = parse_qs(body.decode(), strict_parsing=True)
    if any(len(value) != 1 for value in values.values()):
        raise ValueError("duplicate parameter")
    return {key: value[0] for key, value in values.items()}


def create_issuer(keys):
    app = FastAPI(docs_url=None, redoc_url=None)
    codes = CodeStore()
    requests = {}

    @app.get("/.well-known/openid-configuration")
    def discovery():
        return {"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize",
            "token_endpoint": f"{ISSUER}/token", "jwks_uri": f"{ISSUER}/jwks",
            "userinfo_endpoint": f"{ISSUER}/userinfo", "response_types_supported": ["code"],
            "subject_types_supported": ["public"], "id_token_signing_alg_values_supported": ["RS256"],
            "token_endpoint_auth_methods_supported": ["client_secret_basic"],
            "code_challenge_methods_supported": ["S256"], "scopes_supported": ["openid", "profile", "email"]}

    @app.get("/jwks")
    def jwks():
        return {"keys": [keys.jwk()]}

    @app.get("/authorize")
    def authorize(request: Request):
        params = request.query_params
        if (params.get("client_id") != CLIENT or params.get("redirect_uri") != REDIRECT
                or params.get("response_type") != "code" or params.get("code_challenge_method") != "S256"
                or len(params.get("code_challenge", "")) != 43 or not params.get("state")
                or "openid" not in params.get("scope", "").split()):
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        now = time.monotonic()
        expired = [key for key, value in requests.items() if value["expires"] <= now]
        for key in expired:
            del requests[key]
        if len(requests) >= 100:
            return JSONResponse({"error": "temporarily_unavailable"}, status_code=503)
        ticket = secrets.token_urlsafe(32)
        requests[ticket] = {**dict(params), "expires": now + 60}
        return HTMLResponse('<h1>Disposable test identity</h1><form method="post" action="/approve">'
            f'<input type="hidden" name="ticket" value="{html.escape(ticket)}">'
            '<button type="submit">Continue as synthetic owner</button></form>')

    @app.post("/approve")
    async def approve(request: Request):
        try:
            values = await form(request)
            grant = requests.pop(values.get("ticket", ""), None)
            if not grant or grant["expires"] <= time.monotonic():
                raise ValueError("expired request")
            code = codes.issue("owner", REDIRECT, grant["code_challenge"], grant.get("nonce"))
            return RedirectResponse(f'{REDIRECT}?{urlencode({"code": code, "state": grant["state"]})}', status_code=303)
        except ValueError:
            return JSONResponse({"error": "invalid_request"}, status_code=400)

    @app.post("/token")
    async def token(request: Request):
        try:
            expected = "Basic " + base64.b64encode(f"{CLIENT}:{CLIENT_SECRET}".encode()).decode()
            if not hmac.compare_digest(request.headers.get("authorization", ""), expected):
                return JSONResponse({"error": "invalid_client"}, status_code=401)
            values = await form(request)
            if values.get("grant_type") != "authorization_code":
                raise ValueError("unsupported grant")
            grant = codes.consume(values.get("code", ""), values.get("redirect_uri", ""), values.get("code_verifier", ""))
            return JSONResponse(issue_tokens(keys, grant), headers={"cache-control": "no-store"})
        except ValueError:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)

    @app.get("/userinfo")
    def userinfo(request: Request):
        try:
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            payload = jwt.decode(token, keys.public_key, algorithms=["RS256"],
                                 audience="experimentlift-test-api", issuer=ISSUER)
            return {"sub": payload["sub"], "name": "Synthetic owner", "email": "synthetic@example.invalid"}
        except jwt.PyJWTError:
            return JSONResponse({"error": "invalid_token"}, status_code=401)

    return app


def prepare():
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    keys = IssuerKeys.generate()
    key_data = keys.private_key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    key_path = RUNTIME / "key.pem"
    key_path.write_bytes(key_data)
    key_path.chmod(0o600)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Disposable M4 loopback test")])
    now = datetime.now(UTC)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(keys.public_key).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(hours=2))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            x509.DNSName("localhost")]), critical=False).sign(keys.private_key, hashes.SHA256()))
    (RUNTIME / "ca.pem").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare()
    else:
        key = serialization.load_pem_private_key((RUNTIME / "key.pem").read_bytes(), password=None)
        uvicorn.run(create_issuer(IssuerKeys(key)), host="127.0.0.1", port=8443,
            ssl_keyfile=str(RUNTIME / "key.pem"), ssl_certfile=str(RUNTIME / "ca.pem"), log_level="warning")
