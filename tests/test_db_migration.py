"""Migration round-trip checks use only an explicitly disposable PostgreSQL DB."""

import os
import hashlib
import json
import subprocess
import sys
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("EXPERIMENTLIFT_TEST_DATABASE_URL"),
    reason="requires disposable PostgreSQL test database",
)


def test_upgrade_downgrade_reupgrade_and_drift():
    from sqlalchemy import create_engine, inspect
    from experimentlift.db.models import Base

    assert os.environ["DATABASE_URL"] == os.environ["EXPERIMENTLIFT_TEST_DATABASE_URL"]
    assert os.environ["DATABASE_URL"].startswith("postgresql+psycopg://")
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "base"], check=True)
        assert not (set(Base.metadata.tables) & set(inspect(engine).get_table_names()))
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
        assert set(Base.metadata.tables).issubset(inspect(engine).get_table_names())
        subprocess.run([sys.executable, "-m", "alembic", "check"], check=True)
    finally:
        engine.dispose()


def test_existing_analysis_report_hash_is_backfilled_and_immutable():
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError

    assert os.environ["DATABASE_URL"] == os.environ["EXPERIMENTLIFT_TEST_DATABASE_URL"]
    engine = create_engine(os.environ["DATABASE_URL"])
    report = {"arms": {"control": 1}, "report_version": "0.2"}
    expected = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":"),
                                        ensure_ascii=True).encode("utf-8")).hexdigest()
    workspace_id, experiment_id, revision_id, run_id = (uuid4() for _ in range(4))
    try:
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0001_initial"], check=True)
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO workspaces (id, name) VALUES (:id, 'migration test')"),
                               {"id": workspace_id})
            connection.execute(text("""INSERT INTO experiments (id, workspace_id, experiment_key)
                VALUES (:id, :workspace_id, 'migration-test')"""),
                {"id": experiment_id, "workspace_id": workspace_id})
            connection.execute(text("""INSERT INTO experiment_revisions
                (id, workspace_id, experiment_id, number, configuration,
                 configuration_hash, starts_at, ends_at)
                VALUES (:id, :workspace_id, :experiment_id, 1, '{}'::jsonb,
                        :configuration_hash, now(), now() + interval '1 day')"""),
                {"id": revision_id, "workspace_id": workspace_id,
                 "experiment_id": experiment_id, "configuration_hash": "a" * 64})
            connection.execute(text("""INSERT INTO analysis_runs
                (id, workspace_id, revision_id, run_number, report_version, data_source, result)
                VALUES (:id, :workspace_id, :revision_id, 1, '0.2', 'SYNTHETIC',
                        CAST(:result AS jsonb))"""),
                {"id": run_id, "workspace_id": workspace_id, "revision_id": revision_id,
                 "result": json.dumps(report)})
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT report_hash FROM analysis_runs WHERE id=:id"),
                                     {"id": run_id}) == expected
        with pytest.raises(DBAPIError):
            with engine.begin() as connection:
                connection.execute(text("UPDATE analysis_runs SET report_hash=:digest WHERE id=:id"),
                                   {"digest": "b" * 64, "id": run_id})
    finally:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
        engine.dispose()
