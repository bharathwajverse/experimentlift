"""Explicit release operation; never imported or invoked by API startup."""

import os
import subprocess
import sys
import psycopg

url = os.environ.get("MIGRATION_DATABASE_URL", "")
if not url.startswith("postgresql+psycopg://"):
    raise SystemExit("MIGRATION_DATABASE_URL must be a PostgreSQL Psycopg 3 URL")
try:
    with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://", 1),
                         connect_timeout=2, autocommit=True) as connection:
        if not connection.execute("SELECT pg_try_advisory_lock(7057001)").fetchone()[0]:
            raise SystemExit("Another migration operation is active")
        # Hold the session lock through the separate Alembic process; session
        # close releases it even when the operation fails.
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                       env={**os.environ, "DATABASE_URL": url}, check=True)
except psycopg.Error:
    raise SystemExit("Migration database is unavailable; check configuration") from None
