"""Direct API availability and byte/rate boundaries without external services."""

import asyncio
from contextlib import asynccontextmanager, contextmanager
from threading import Event, current_thread
from threading import Timer

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.boundaries import ApiLimits
from experimentlift.api.boundaries import AuthExecutor, IdentityUnavailable, SubjectRates


class Verifier:
    def subject(self, token):
        if token == "bad":
            raise AuthenticationError
        return token


def app(verifier=None, **settings):
    @contextmanager
    def unused():
        raise AssertionError("Boundary probe must not access database")
        yield

    instance = create_app(unused, verifier or Verifier(), api_limits=ApiLimits(**settings))

    @instance.get("/ping")
    async def ping():
        return {"ok": True}

    @instance.post("/v1/probe")
    async def probe():
        return {"ok": True}

    return instance


@asynccontextmanager
async def client_for(instance):
    # ASGITransport does not drive lifespan; TestClient does, ensuring each
    # dedicated executor receives shutdown even when an assertion fails.
    with TestClient(instance):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=instance), base_url="http://test") as client:
            yield client


def test_stalled_verifier_does_not_block_unrelated_requests_and_recovers():
    started, release = Event(), Event()

    class Stalled(Verifier):
        def subject(self, token):
            if token == "slow":
                started.set()
                release.wait()
            return super().subject(token)

    async def run():
        async with client_for(app(Stalled())) as client:
            watchdog = Timer(5, release.set)
            watchdog.start()
            pending = asyncio.create_task(client.post("/v1/probe", headers={"authorization": "Bearer slow"}))
            try:
                assert await asyncio.to_thread(started.wait, 2)
                assert (await client.get("/ping")).status_code == 200
                assert not release.is_set(), "Public route must finish while verifier is still blocked"
            finally:
                release.set()
                watchdog.cancel()
            assert (await pending).status_code == 200
            assert (await client.post("/v1/probe", headers={"authorization": "Bearer next"})).status_code == 200
    asyncio.run(run())


def test_timeout_and_cancellation_keep_auth_capacity_until_worker_finishes():
    started, release = Event(), Event()

    class Stalled(Verifier):
        def subject(self, token):
            if token == "slow":
                started.set()
                release.wait(2)
            return token

    async def run():
        instance = app(Stalled(), auth_workers=1, auth_timeout=.05, auth_queue_timeout=.01)
        async with client_for(instance) as client:
            async def recovered():
                async with asyncio.timeout(2):
                    while True:
                        result = await client.post("/v1/probe", headers={"authorization": "Bearer next"})
                        if result.status_code == 200:
                            return
                        assert result.status_code == 503
                        await asyncio.sleep(.005)
            try:
                assert (await client.post("/v1/probe", headers={"authorization": "Bearer slow"})).status_code == 503
                assert (await client.post("/v1/probe", headers={"authorization": "Bearer next"})).status_code == 503
                assert (await client.get("/ping")).status_code == 200
            finally:
                release.set()
            await recovered()
            started.clear(); release.clear()
            pending = asyncio.create_task(client.post("/v1/probe", headers={"authorization": "Bearer slow"}))
            assert await asyncio.to_thread(started.wait, 2)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            try:
                assert (await client.post("/v1/probe", headers={"authorization": "Bearer next"})).status_code == 503
            finally:
                release.set()
            await recovered()
    asyncio.run(run())


@pytest.mark.parametrize("length", [None, "1", "10000", "not-a-number"])
def test_streaming_bodies_are_bounded_even_without_trustworthy_length(length):
    async def chunks():
        yield b"a" * 32
        yield b"b" * 32

    async def run():
        headers = {"authorization": "Bearer owner"}
        if length is not None:
            headers["content-length"] = length
        async with client_for(app(max_body_bytes=48)) as client:
            assert (await client.post("/v1/probe", headers=headers, content=chunks())).status_code == 413
            assert (await client.post("/v1/probe", headers={"authorization": "Bearer owner"}, content=b"a" * 48)).status_code == 200
            assert (await client.post("/v1/probe", headers={"authorization": "Bearer bad"})).status_code == 401
    asyncio.run(run())


def test_authenticated_subject_rate_limit_isolated_and_ignores_forwarded_headers():
    async def run():
        async with client_for(app(requests_per_window=2, rate_window=.05)) as client:
            headers = {"authorization": "Bearer owner"}
            assert (await client.post("/v1/probe", headers=headers)).status_code == 200
            assert (await client.post("/v1/probe", headers=headers)).status_code == 200
            denied = await client.post("/v1/probe", headers={**headers, "x-forwarded-for": "different"})
            assert denied.status_code == 429
            assert int(denied.headers["retry-after"]) >= 1
            assert (await client.post("/v1/probe", headers={"authorization": "Bearer other"})).status_code == 200
            await asyncio.sleep(.06)
            assert (await client.post("/v1/probe", headers=headers)).status_code == 200
    asyncio.run(run())


def test_auth_failure_releases_capacity_and_rate_state_fails_closed_at_capacity():
    async def run():
        executor = AuthExecutor(Verifier(), ApiLimits(auth_workers=1))
        try:
            with pytest.raises(AuthenticationError):
                await executor.subject("bad")
            assert await executor.subject("owner") == "owner"
        finally:
            executor.close()
    asyncio.run(run())
    rates = SubjectRates(ApiLimits(max_rate_subjects=2))
    assert rates.admit("one") is None
    assert rates.admit("two") is None
    with pytest.raises(IdentityUnavailable):
        rates.admit("three")
    assert len(rates.entries) == 2


def test_jwks_network_timeout_is_explicit(monkeypatch):
    import jwt
    from experimentlift.api.auth import OidcJwtVerifier

    configured = {}
    monkeypatch.setattr(jwt, "PyJWKClient", lambda _url, **kwargs: configured.update(kwargs))
    OidcJwtVerifier("https://issuer.example", "api", "https://issuer.example/keys")
    assert configured["timeout"] == 2


def test_incomplete_body_times_out_without_running_route():
    async def chunks():
        yield b"a"
        await asyncio.sleep(.2)
        yield b"b"

    async def run():
        async with client_for(app(body_timeout=.02)) as client:
            result = await client.post("/v1/probe", headers={"authorization": "Bearer owner"}, content=chunks())
            assert result.status_code == 408
            assert (await client.get("/ping")).status_code == 200
    asyncio.run(run())


def test_oversize_rejection_is_not_timed_out_while_sending_response():
    async def run():
        messages = []
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": "POST", "scheme": "http", "path": "/v1/probe", "raw_path": b"/v1/probe",
                 "query_string": b"", "headers": [(b"authorization", b"Bearer owner")],
                 "client": ("127.0.0.1", 1), "server": ("test", 80)}
        async def receive():
            return {"type": "http.request", "body": b"oversized", "more_body": False}
        async def send(message):
            messages.append(message)
            if message["type"] == "http.response.start":
                await asyncio.sleep(.05)
        instance = app(max_body_bytes=1, body_timeout=.02)
        with TestClient(instance):
            await instance(scope, receive, send)
        assert [message["status"] for message in messages if message["type"] == "http.response.start"] == [413]
    asyncio.run(run())


def test_empty_stream_chunks_cannot_starve_the_body_deadline():
    async def empty_chunks():
        while True:
            yield b""

    async def run():
        async with client_for(app(body_timeout=.02)) as client:
            result = await client.post("/v1/probe", headers={"authorization": "Bearer owner"}, content=empty_chunks())
            assert result.status_code == 408
    asyncio.run(run())


def test_lifespan_shutdown_releases_completed_verification_threads():
    observed = []

    class Observed(Verifier):
        def subject(self, token):
            observed.append(current_thread())
            return token

    async def run():
        async with client_for(app(Observed())) as client:
            assert (await client.post("/v1/probe", headers={"authorization": "Bearer owner"})).status_code == 200
        assert len(observed) == 1
        observed[0].join(timeout=2)
        assert not observed[0].is_alive()
    asyncio.run(run())
