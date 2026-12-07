"""Validated deployment input and bounded, read-only PostgreSQL readiness."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from importlib.resources import files
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

VERSION = "0.2.0"
SCHEMA_REVISION = "0003_ai_generations"


def build_sha() -> str:
    metadata = files("experimentlift").joinpath("_build.json")
    return json.loads(metadata.read_text())["sha"] if metadata.is_file() else "unknown"


def require_https(value: str, key: str) -> None:
    try:
        url = urlsplit(value)
        valid = (not any(character.isspace() for character in value) and url.scheme == "https"
                 and url.hostname and (url.port is None or 1 <= url.port <= 65535)
                 and not url.username and not url.password and not url.fragment)
        if not valid:
            raise ValueError
    except ValueError:
        raise ValueError(f"{key} must be an absolute HTTPS URL with a valid port, without credentials or fragment") from None


@dataclass(frozen=True)
class ApiSettings:
    database_url: str = field(repr=False)
    issuer: str
    audience: str
    jwks_url: str
    assignment_salt: bytes | None = field(repr=False)
    ai_provider: str
    sha: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]):
        required = ("DATABASE_URL", "EXPERIMENTLIFT_OIDC_ISSUER", "EXPERIMENTLIFT_OIDC_AUDIENCE", "EXPERIMENTLIFT_OIDC_JWKS_URL")
        missing = [key for key in required if not env.get(key, "").strip()]
        if missing:
            raise ValueError(f"Missing API configuration: {', '.join(missing)}")
        try:
            url = make_url(env["DATABASE_URL"])
            if url.drivername != "postgresql+psycopg" or not url.host or not url.database:
                raise ValueError
        except Exception:
            raise ValueError("DATABASE_URL must be a PostgreSQL Psycopg 3 URL with host and database") from None
        require_https(env[required[1]], required[1])
        require_https(env[required[3]], required[3])
        salt = env.get("EXPERIMENTLIFT_ASSIGNMENT_SALT", "").encode() or None
        if salt is not None and len(salt) < 32:
            raise ValueError("EXPERIMENTLIFT_ASSIGNMENT_SALT must be at least 32 bytes")
        ai = env.get("EXPERIMENTLIFT_AI_PROVIDER", "").strip().lower()
        if ai not in {"", "demo"}:
            raise ValueError("EXPERIMENTLIFT_AI_PROVIDER supports only demo or empty")
        embedded_sha = build_sha()
        sha = env.get("EXPERIMENTLIFT_BUILD_SHA", embedded_sha)
        if sha != "unknown" and not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("EXPERIMENTLIFT_BUILD_SHA must be a full lowercase Git SHA")
        if embedded_sha != "unknown" and sha != embedded_sha:
            raise ValueError("EXPERIMENTLIFT_BUILD_SHA differs from the installed release")
        return cls(env[required[0]], env[required[1]], env[required[2]], env[required[3]], salt, ai, sha)


class ReadinessProbe:
    """One in-flight, cancellable probe per process; never queue probe requests."""

    def __init__(self, query: Callable[[], Awaitable[bool]], timeout: float = 2):
        self.query = query
        self.timeout = timeout
        self.lock = asyncio.Lock()

    async def __call__(self) -> bool:
        if self.lock.locked():
            return False
        async with self.lock:
            try:
                async with asyncio.timeout(self.timeout):
                    return await self.query() is True
            except Exception:
                # Probe failures expose neither driver messages nor configuration.
                return False


def postgres_readiness(url: str) -> ReadinessProbe:
    import psycopg
    from psycopg import sql

    async def query():
        async with await psycopg.AsyncConnection.connect(
            url.replace("postgresql+psycopg://", "postgresql://", 1), connect_timeout=1,
            options="-c statement_timeout=500 -c lock_timeout=500 -c default_transaction_read_only=on",
        ) as connection:
            async with connection.cursor() as cursor:
                await cursor.execute("SELECT version_num FROM alembic_version")
                rows = await cursor.fetchall()
                if rows != [(SCHEMA_REVISION,)]:
                    return False
                # Fixed SQL verifies every required relation and runtime read access.
                for table in ("workspaces", "users", "workspace_memberships", "experiments",
                              "experiment_revisions", "variants", "assignments", "exposures", "events",
                              "metrics", "analysis_runs", "ai_generation_requests", "ai_generations",
                              "ai_decisions", "audit_events"):
                    await cursor.execute(sql.SQL("SELECT * FROM {} LIMIT 0").format(sql.Identifier(table)))
                return True

    return ReadinessProbe(query)
