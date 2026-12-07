"""Production async verification against a disposable, trusted HTTPS issuer."""

import asyncio
import ipaddress
import json
import ssl
import threading
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from experimentlift.api.async_auth import AsyncOidcJwtVerifier
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.boundaries import ApiLimits, AuthExecutor, IdentityUnavailable


@pytest.fixture
def issuer(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "loopback test")])
    now = datetime.now(UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(key, hashes.SHA256()))
    cert_path, key_path = tmp_path / "ca.pem", tmp_path / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    monkeypatch.setenv("SSL_CERT_FILE", str(cert_path))

    class State:
        mode = "normal"
        count = 0
        started = threading.Event()
        release = threading.Event()
        chunks = 0
        keys = {"first": key}
        body = None

        def document(self):
            return {"keys": [{**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(value.public_key())),
                              "kid": kid, "alg": "RS256", "use": "sig"} for kid, value in self.keys.items()]}

        def token(self, kid="first", **claims):
            return jwt.encode({"iss": self.url, "aud": "test-api", "sub": "owner", "exp": time.time() + 300,
                               **claims}, self.keys.get(kid, key), algorithm="RS256", headers={"kid": kid})

        def verifier(self, **options):
            return AsyncOidcJwtVerifier(self.url, "test-api", self.url + "/jwks", **options)

    state = State()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            state.count += 1
            state.started.set()
            mode = state.mode
            if mode == "stall":
                state.release.wait(5)
            body = state.body if state.body is not None else json.dumps(state.document()).encode()
            self.send_response(302 if mode == "redirect" else 200)
            if mode == "redirect":
                self.send_header("Location", state.url + "/other")
            if mode == "encoded":
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            try:
                if mode == "trickle":
                    for byte in body:
                        self.wfile.write(bytes([byte]))
                        self.wfile.flush()
                        state.chunks += 1
                        if state.release.wait(.05):
                            break
                else:
                    self.wfile.write(body)
            except (ConnectionError, ssl.SSLError):
                pass  # Expected when the client cancels/closes its stream.

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    state.url = f"https://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()
        thread.join(5)


def test_real_https_cache_and_close_without_sync_network(issuer, monkeypatch):
    monkeypatch.setattr(jwt, "PyJWKClient", lambda *_a, **_kw: pytest.fail("sync network path used"))

    async def run():
        verifier = issuer.verifier()
        try:
            assert await verifier.subject_async(issuer.token()) == "owner"
            assert await verifier.subject_async(issuer.token()) == "owner"
            assert issuer.count == 1
        finally:
            await verifier.aclose()
        assert verifier._client.is_closed
        with pytest.raises(AuthenticationError):
            await verifier.subject_async(issuer.token())
    asyncio.run(run())


@pytest.mark.parametrize("mode", ["stall", "trickle"])
def test_total_deadline_closes_real_stream_and_recovers(issuer, mode):
    async def run():
        issuer.mode = mode
        clock = [100.0]
        verifier = issuer.verifier(total_timeout=.5, clock=lambda: clock[0])
        try:
            with pytest.raises(AuthenticationError):
                await asyncio.wait_for(verifier.subject_async(issuer.token()), 3)
            if mode == "trickle":
                assert issuer.chunks > 1  # Per-read activity cannot reset the total deadline.
            issuer.release.set()
            issuer.mode = "normal"
            clock[0] += 2
            assert await verifier.subject_async(issuer.token()) == "owner"
        finally:
            await verifier.aclose()
    asyncio.run(run())


def test_cancellation_releases_admission_and_refresh_lock(issuer):
    async def run():
        issuer.mode = "stall"
        clock = [100.0]
        verifier = issuer.verifier(clock=lambda: clock[0])
        executor = AuthExecutor(verifier, ApiLimits(auth_workers=1, auth_timeout=2))
        try:
            task = asyncio.create_task(executor.subject(issuer.token()))
            assert await asyncio.to_thread(issuer.started.wait, 3)
            with pytest.raises(IdentityUnavailable):
                await executor.subject(issuer.token())
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            issuer.release.set()
            issuer.mode = "normal"
            clock[0] += 2
            assert await executor.subject(issuer.token()) == "owner"
            assert executor.pool is None  # Actual async path creates no native auth executor.
        finally:
            await executor.aclose()
        assert verifier._client.is_closed
    asyncio.run(run())


def test_deadline_includes_refresh_lock_wait(issuer):
    async def run():
        verifier = issuer.verifier(total_timeout=.5)
        try:
            async with verifier._refresh_lock:
                with pytest.raises(AuthenticationError):
                    await asyncio.wait_for(verifier.subject_async(issuer.token()), 3)
            assert issuer.count == 0
            assert await verifier.subject_async(issuer.token()) == "owner"
        finally:
            await verifier.aclose()
    asyncio.run(run())


@pytest.mark.parametrize("case", ["bytes", "keys", "duplicate", "malformed", "redirect", "encoded"])
def test_untrusted_or_oversized_documents_fail_closed(issuer, case):
    if case == "bytes":
        issuer.body = b" " * (65536 + 1)
    elif case == "keys":
        issuer.body = json.dumps({"keys": [{}] * 33}).encode()
    elif case == "duplicate":
        issuer.body = json.dumps({"keys": issuer.document()["keys"] * 2}).encode()
    elif case == "malformed":
        issuer.body = b"not JSON"
    else:
        issuer.mode = case

    async def run():
        verifier = issuer.verifier()
        try:
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token())
            assert issuer.count == 1
        finally:
            await verifier.aclose()
    asyncio.run(run())


def test_unknown_kids_singleflight_cooldown_rotation_and_expiry(issuer):
    async def run():
        clock = [100.0]
        verifier = issuer.verifier(clock=lambda: clock[0])
        try:
            assert await verifier.subject_async(issuer.token()) == "owner"
            tokens = [issuer.token(kid=f"unknown-{i}") for i in range(40)]
            results = await asyncio.gather(*(verifier.subject_async(token) for token in tokens), return_exceptions=True)
            assert all(isinstance(result, AuthenticationError) for result in results)
            assert issuer.count == 1
            clock[0] += 2
            results = await asyncio.gather(*(verifier.subject_async(token) for token in tokens), return_exceptions=True)
            assert all(isinstance(result, AuthenticationError) for result in results)
            assert issuer.count == 2  # One refresh, no per-random-kid state or request storm.
            issuer.keys = {"second": rsa.generate_private_key(public_exponent=65537, key_size=2048)}
            clock[0] += 2
            assert await verifier.subject_async(issuer.token("second")) == "owner"
            assert issuer.count == 3
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token("first"))
            clock[0] += 301
            assert await verifier.subject_async(issuer.token("second")) == "owner"
            assert issuer.count == 4
        finally:
            await verifier.aclose()
    asyncio.run(run())


@pytest.mark.parametrize("claims", [{"iss": "https://wrong.example"}, {"aud": "wrong"}, {"sub": ""},
                                   {"sub": " "}, {"sub": "x" * 257}, {"exp": 1}, {"exp": None}])
def test_real_signed_wrong_claims_rejected(issuer, claims):
    async def run():
        verifier = issuer.verifier()
        try:
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token(**claims))
        finally:
            await verifier.aclose()
    asyncio.run(run())


def test_runtime_ca_required_and_https_only(issuer, monkeypatch):
    with pytest.raises(ValueError):
        AsyncOidcJwtVerifier(issuer.url, "test-api", "http://127.0.0.1/jwks")
    monkeypatch.delenv("SSL_CERT_FILE")

    async def run():
        verifier = issuer.verifier()
        try:
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token())
            assert issuer.count == 0
        finally:
            await verifier.aclose()
    asyncio.run(run())


@pytest.mark.parametrize("body", [
    b"[" * 2000 + b"]" * 2000,
    b'{"keys":[]}', b'{"keys":[null]}', b'{"keys":[{"kid":"x","kty":"EC"}]}',
], ids=["deep-json", "empty", "null-key", "unsupported-key"])
def test_hostile_json_and_unsupported_keys_rejected(issuer, body):
    issuer.body = body

    async def run():
        verifier = issuer.verifier()
        try:
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token())
        finally:
            await verifier.aclose()
    asyncio.run(run())


@pytest.mark.parametrize("changes", [
    {"n": "x" * 1401}, {"e": "x" * 9}, {"use": "enc"}, {"alg": "HS256"},
    {"d": "private"}, {"key_ops": ["sign"]}, {"key_ops": "verify"},
    {"key_ops": ["verify", 3]}, {"kid": ""},
])
def test_key_material_policy_rejected(issuer, changes):
    issuer.body = json.dumps({"keys": [{**issuer.document()["keys"][0], **changes}]}).encode()

    async def run():
        verifier = issuer.verifier()
        try:
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token())
        finally:
            await verifier.aclose()
    asyncio.run(run())


def test_forged_signature_rejected_on_async_path(issuer):
    attacker = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode({"iss": issuer.url, "aud": "test-api", "sub": "owner", "exp": time.time() + 300},
                       attacker, algorithm="RS256", headers={"kid": "first"})

    async def run():
        verifier = issuer.verifier()
        try:
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(token)
        finally:
            await verifier.aclose()
    asyncio.run(run())


def test_bad_headers_do_not_fetch_and_expired_cache_fails_closed(issuer):
    async def run():
        clock = [100.0]
        verifier = issuer.verifier(clock=lambda: clock[0])
        try:
            for token in ("malformed", "x" * 8193,
                          jwt.encode({"sub": "owner"}, "synthetic-test-key-with-32-bytes-minimum", algorithm="HS256", headers={"kid": "first"})):
                with pytest.raises(AuthenticationError):
                    await verifier.subject_async(token)
            assert issuer.count == 0
            assert await verifier.subject_async(issuer.token()) == "owner"
            clock[0] += 301
            issuer.body = b"invalid"
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token())
            with pytest.raises(AuthenticationError):
                await verifier.subject_async(issuer.token())
            assert issuer.count == 2
        finally:
            await verifier.aclose()
    asyncio.run(run())
