"""Persist review-gated AI proposals, reservations and decisions.

Revision ID: 0003_ai_generations
Revises: 0002_report_hash
"""

from alembic import op


revision = "0003_ai_generations"
down_revision = "0002_report_hash"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE ai_generation_requests (
            id UUID PRIMARY KEY, workspace_id UUID NOT NULL, experiment_id UUID NOT NULL,
            idempotency_key VARCHAR(128) NOT NULL, input_hash VARCHAR(64) NOT NULL,
            status VARCHAR(16) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            lease_expires_at TIMESTAMPTZ NOT NULL,
            resolved_at TIMESTAMPTZ,
            CONSTRAINT fk_ai_request_experiment FOREIGN KEY (workspace_id, experiment_id)
                REFERENCES experiments(workspace_id, id),
            CONSTRAINT uq_ai_request_scope_id UNIQUE (workspace_id, experiment_id, id),
            CONSTRAINT uq_ai_request_key UNIQUE (workspace_id, experiment_id, idempotency_key),
            CONSTRAINT ck_ai_request_key CHECK (length(trim(idempotency_key)) > 0),
            CONSTRAINT ck_ai_request_hash CHECK (input_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ai_request_status CHECK (status IN ('pending', 'complete', 'failed'))
        )
    """)
    op.execute("""
        CREATE TABLE ai_generations (
            id UUID PRIMARY KEY, workspace_id UUID NOT NULL, experiment_id UUID NOT NULL,
            request_id UUID NOT NULL, brief JSONB NOT NULL, output JSONB NOT NULL,
            provider VARCHAR(64) NOT NULL, model VARCHAR(64) NOT NULL,
            prompt_version VARCHAR(64) NOT NULL, schema_version VARCHAR(16) NOT NULL,
            source VARCHAR(32) NOT NULL, input_hash VARCHAR(64) NOT NULL,
            prompt_hash VARCHAR(64) NOT NULL, output_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT fk_ai_generation_request FOREIGN KEY (workspace_id, experiment_id, request_id)
                REFERENCES ai_generation_requests(workspace_id, experiment_id, id),
            CONSTRAINT uq_ai_generation_request UNIQUE (request_id),
            CONSTRAINT uq_ai_generation_scope_id UNIQUE (workspace_id, experiment_id, id),
            CONSTRAINT ck_ai_generation_source CHECK (source IN ('SYNTHETIC', 'MODEL_GENERATED')),
            CONSTRAINT ck_ai_generation_input_hash CHECK (input_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ai_generation_prompt_hash CHECK (prompt_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_ai_generation_output_hash CHECK (output_hash ~ '^[0-9a-f]{64}$')
        )
    """)
    op.execute("CREATE INDEX ix_ai_generation_experiment_created ON ai_generations (experiment_id, created_at)")
    op.execute("""
        CREATE TABLE ai_decisions (
            id UUID PRIMARY KEY, workspace_id UUID NOT NULL, experiment_id UUID NOT NULL,
            generation_id UUID NOT NULL, actor_user_id UUID NOT NULL,
            decision VARCHAR(16) NOT NULL, decided_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT fk_ai_decision_generation FOREIGN KEY (workspace_id, experiment_id, generation_id)
                REFERENCES ai_generations(workspace_id, experiment_id, id),
            CONSTRAINT fk_ai_decision_actor FOREIGN KEY (actor_user_id) REFERENCES users(id),
            CONSTRAINT uq_ai_decision_generation UNIQUE (generation_id),
            CONSTRAINT ck_ai_decision_value CHECK (decision IN ('approved', 'rejected'))
        )
    """)
    for table in ("ai_generations", "ai_decisions"):
        op.execute(f"""CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table}
                   FOR EACH ROW EXECUTE FUNCTION experimentlift_immutable_row()""")


def downgrade():
    op.execute("DROP TABLE ai_decisions")
    op.execute("DROP TABLE ai_generations")
    op.execute("DROP TABLE ai_generation_requests")
