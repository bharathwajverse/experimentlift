"""Deployment contracts; fake probes are distinct from PostgreSQL evidence."""

import asyncio
import os
from pathlib import Path
import subprocess
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.deployment import ApiSettings, ReadinessProbe, VERSION


def environment(**changes):
    return {"DATABASE_URL": "postgresql+psycopg://runtime:private-password@db/app",
            "EXPERIMENTLIFT_OIDC_ISSUER": "https://issuer.example.invalid",
            "EXPERIMENTLIFT_OIDC_AUDIENCE": "experimentlift",
            "EXPERIMENTLIFT_OIDC_JWKS_URL": "https://issuer.example.invalid/jwks", **changes}


def test_config_preserves_optional_salt_and_rejects_invalid_without_values():
    assert ApiSettings.from_env(environment()).assignment_salt is None
    assert ApiSettings.from_env(environment(EXPERIMENTLIFT_ASSIGNMENT_SALT="x" * 32)).assignment_salt == b"x" * 32
    representation = repr(ApiSettings.from_env(environment(EXPERIMENTLIFT_ASSIGNMENT_SALT="private-salt-" * 4)))
    assert "private-password" not in representation and "private-salt" not in representation
    for changes in ({"DATABASE_URL": "sqlite:///private-password"},
                    {"EXPERIMENTLIFT_OIDC_JWKS_URL": "http://private-password.invalid"},
                    {"EXPERIMENTLIFT_OIDC_JWKS_URL": "https://issuer.example.invalid:private-password/jwks"},
                    {"EXPERIMENTLIFT_OIDC_ISSUER": "https://issuer.example.invalid:65536"},
                    {"EXPERIMENTLIFT_AI_PROVIDER": "private-password"},
                    {"EXPERIMENTLIFT_ASSIGNMENT_SALT": "private-password"},
                    {"EXPERIMENTLIFT_BUILD_SHA": "private-password"}):
        with pytest.raises(ValueError) as failure:
            ApiSettings.from_env(environment(**changes))
        assert "private-password" not in str(failure.value)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        ApiSettings.from_env({})


def test_release_build_identity_cannot_be_overridden(monkeypatch):
    import experimentlift.deployment as deployment
    monkeypatch.setattr(deployment, 'build_sha', lambda: 'a' * 40)
    assert ApiSettings.from_env(environment()).sha == 'a' * 40
    with pytest.raises(ValueError, match='differs from the installed release'):
        ApiSettings.from_env(environment(EXPERIMENTLIFT_BUILD_SHA='b' * 40))


class Verifier:
    def subject(self, _token):
        raise AssertionError("Public probes must not verify identities")


@contextmanager
def unused():
    raise AssertionError("Liveness must not access the repository")
    yield


def test_health_ready_redaction_recovery_and_build_metadata():
    state = {"ready": False}

    async def probe():
        if not state["ready"]:
            raise RuntimeError("postgresql://private-password@db private-salt")
        return True

    with TestClient(create_app(unused, Verifier(), readiness=probe)) as client:
        assert client.get('/health/live').json() == {"status": "live", "version": VERSION, "build_sha": "unknown"}
        response = client.get('/health/ready')
        assert response.status_code == 503
        assert "private" not in response.text and "postgresql" not in response.text
        state["ready"] = True
        assert client.get('/health/ready').json() == {"status": "ready", "version": VERSION, "build_sha": "unknown"}


async def probe_scenario():
    started, release = asyncio.Event(), asyncio.Event()

    async def query():
        started.set()
        await release.wait()
        return True

    probe = ReadinessProbe(query, timeout=.03)
    first = asyncio.create_task(probe())
    await started.wait()
    assert await probe() is False
    assert await first is False
    release.set()
    assert await probe() is True


def test_probe_cancellation_and_concurrent_admission_are_bounded():
    asyncio.run(probe_scenario())


def test_unconfigured_readiness_is_not_false_ready():
    with TestClient(create_app(unused, Verifier())) as client:
        assert client.get('/health/live').status_code == 200
        assert client.get('/health/ready').status_code == 503


def test_web_runtime_validation_redacts_values():
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, 'AUTH_SECRET': 'synthetic-secret-12345678901234567890',
           'EXPERIMENTLIFT_OIDC_ISSUER': 'https://issuer.example.invalid',
           'EXPERIMENTLIFT_OIDC_CLIENT_ID': 'synthetic', 'EXPERIMENTLIFT_OIDC_CLIENT_SECRET': 'disposable',
           'EXPERIMENTLIFT_API_URL': 'http://127.0.0.1:18080'}
    for key in ('AUTH_URL', 'NEXTAUTH_URL', 'NEXTAUTH_URL_INTERNAL', 'EXPERIMENTLIFT_APP_ORIGIN'):
        env[key] = 'http://localhost:18081'
    command = ['node', str(root / 'deploy/start-web.mjs'), '--check-only']
    assert subprocess.run(command, env=env, capture_output=True).returncode == 0
    env['EXPERIMENTLIFT_OIDC_ISSUER'] = 'private-secret-invalid-url'
    failure = subprocess.run(command, env=env, capture_output=True, text=True)
    assert failure.returncode == 1 and 'private-secret' not in failure.stderr
