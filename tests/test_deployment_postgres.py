"""Readiness contracts require real disposable PostgreSQL; never SQLite."""

import asyncio
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest
from sqlalchemy import text

from experimentlift.deployment import postgres_readiness
from experimentlift.api.runtime import api_event_loop
from test_api_revision_postgres import seeded_database

pytestmark = pytest.mark.skipif(not os.environ.get("EXPERIMENTLIFT_TEST_DATABASE_URL"),
                                reason="requires disposable PostgreSQL test database")


def run_probe(probe):
    # Exercise the event loop used by the supported API launcher on every OS.
    try:
        with asyncio.Runner(loop_factory=api_event_loop) as runner:
            return runner.run(probe())
    finally:
        asyncio.set_event_loop(None)


def test_supported_launcher_has_real_database_readiness(seeded_database):
    import socket
    import httpx2 as httpx

    url, *_ = seeded_database
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    environment = {**os.environ, "DATABASE_URL": url,
        "EXPERIMENTLIFT_OIDC_ISSUER": "https://identity.example.invalid",
        "EXPERIMENTLIFT_OIDC_AUDIENCE": "synthetic-runtime-test",
        "EXPERIMENTLIFT_OIDC_JWKS_URL": "https://identity.example.invalid/jwks"}
    process = subprocess.Popen([sys.executable, "-m", "experimentlift.api.runtime", "--port", str(port)],
        env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=.5) as client:
            for _ in range(100):
                assert process.poll() is None, "Supported API launcher exited before readiness"
                try:
                    response = client.get("/health/ready")
                    if response.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.1)
            else:
                pytest.fail("Supported API launcher did not become database-ready")
            assert response.json()["status"] == "ready"
            assert client.get("/health/live").json()["status"] == "live"
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def test_readiness_missing_marker_table_database_and_recovery(seeded_database):
    url, engine, *_ = seeded_database
    assert run_probe(postgres_readiness(url)) is True
    for before, after in (
        ("ALTER TABLE alembic_version RENAME TO hidden_alembic_version", "ALTER TABLE hidden_alembic_version RENAME TO alembic_version"),
        ("UPDATE alembic_version SET version_num='stale_schema'", "UPDATE alembic_version SET version_num='0003_ai_generations'"),
        ("ALTER TABLE experiments RENAME TO hidden_experiments", "ALTER TABLE hidden_experiments RENAME TO experiments"),
    ):
        with engine.begin() as connection:
            connection.execute(text(before))
        try:
            assert run_probe(postgres_readiness(url)) is False
        finally:
            with engine.begin() as connection:
                connection.execute(text(after))
        assert run_probe(postgres_readiness(url)) is True
    from sqlalchemy.engine import make_url
    missing = make_url(url).set(database="nonexistent_synthetic_m7_database")
    assert run_probe(postgres_readiness(missing.render_as_string(hide_password=False))) is False


def test_migration_wrapper_rejects_concurrent_operation(seeded_database):
    import psycopg
    url, *_ = seeded_database
    with psycopg.connect(url.replace('postgresql+psycopg://', 'postgresql://'), autocommit=True) as connection:
        connection.execute('SELECT pg_advisory_lock(7057001)')
        try:
            root = Path(__file__).resolve().parents[1]
            response = subprocess.run([sys.executable, str(root / 'deploy/migrate.py')], cwd=root,
                env={**os.environ, 'MIGRATION_DATABASE_URL': url}, capture_output=True, text=True, timeout=10)
            assert response.returncode != 0
            assert 'Another migration operation is active' in response.stderr
            assert url not in response.stderr
        finally:
            connection.execute('SELECT pg_advisory_unlock(7057001)')


def test_readiness_locked_schema_is_bounded_and_recovers(seeded_database):
    url, engine, *_ = seeded_database
    with engine.begin() as holder:
        holder.execute(text('LOCK TABLE experiments IN ACCESS EXCLUSIVE MODE'))
        began = time.monotonic()
        assert run_probe(postgres_readiness(url)) is False
        assert time.monotonic() - began < 3
    assert run_probe(postgres_readiness(url)) is True
