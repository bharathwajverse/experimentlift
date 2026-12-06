"""Add a report digest and backfill existing immutable analysis runs.

Revision ID: 0002_report_hash
Revises: 0001_initial
"""

import hashlib
import json

from alembic import op
from sqlalchemy import text


revision = "0002_report_hash"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _digest(report: dict) -> str:
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def upgrade():
    connection = op.get_bind()
    op.execute("ALTER TABLE analysis_runs ADD COLUMN report_hash VARCHAR(64)")
    # DDL and backfill share one migration transaction. Dropping this trigger
    # takes a table lock, so no concurrent writer can bypass the guard.
    op.execute("DROP TRIGGER analysis_runs_append_only ON analysis_runs")
    for row in connection.execute(text("SELECT id, result FROM analysis_runs")).mappings():
        connection.execute(
            text("UPDATE analysis_runs SET report_hash = :digest WHERE id = :id"),
            {"digest": _digest(row["result"]), "id": row["id"]},
        )
    op.execute("ALTER TABLE analysis_runs ALTER COLUMN report_hash SET NOT NULL")
    op.execute("""
        ALTER TABLE analysis_runs ADD CONSTRAINT ck_analysis_report_hash
        CHECK (report_hash ~ '^[0-9a-f]{64}$')
    """)
    op.execute("""
        CREATE TRIGGER analysis_runs_append_only
        BEFORE UPDATE OR DELETE ON analysis_runs
        FOR EACH ROW EXECUTE FUNCTION experimentlift_immutable_row()
    """)


def downgrade():
    op.execute("ALTER TABLE analysis_runs DROP CONSTRAINT ck_analysis_report_hash")
    op.execute("ALTER TABLE analysis_runs DROP COLUMN report_hash")
