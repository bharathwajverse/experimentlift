"""Transactional PostgreSQL storage for M3 synthetic proposal review."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from experimentlift.ai.contracts import Brief, GenerationOutput
from experimentlift.ai.service import AiConflict
from experimentlift.api.service import PermissionDenied
from experimentlift.db.models import (
    AiDecision, AiGeneration, AiGenerationRequest, AuditEvent, User, WorkspaceMembership,
)
from experimentlift.report_digest import report_hash


class SqlAiRepository:
    LEASE_SECONDS = 60

    def __init__(self, session: Session):
        self.session = session

    def _owner_user(self, subject: str, workspace_id: UUID) -> UUID:
        actor = self.session.scalar(
            select(User.id).join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
            .where(User.external_subject == subject, WorkspaceMembership.workspace_id == workspace_id,
                   WorkspaceMembership.role == "owner")
            .with_for_update(of=WorkspaceMembership)
        )
        if actor is None:
            raise PermissionDenied
        return actor

    def claim(self, workspace_id: UUID, experiment_id: UUID, key: str,
              input_hash: str) -> tuple[str, object]:
        request_id = uuid4()
        statement = insert(AiGenerationRequest).values(
            id=request_id, workspace_id=workspace_id, experiment_id=experiment_id,
            idempotency_key=key, input_hash=input_hash, status="pending",
            lease_expires_at=func.now() + text("interval '60 seconds'"),
        ).on_conflict_do_nothing(constraint="uq_ai_request_key").returning(AiGenerationRequest.id)
        inserted = self.session.scalar(statement)
        if inserted is not None:
            self.session.commit()
            return "new", request_id
        row = self.session.scalar(select(AiGenerationRequest).where(
            AiGenerationRequest.workspace_id == workspace_id,
            AiGenerationRequest.experiment_id == experiment_id,
            AiGenerationRequest.idempotency_key == key,
        ).with_for_update())
        if row is None or row.input_hash != input_hash:
            return "conflict", None
        if row.status == "complete":
            generation = self.session.scalar(select(AiGeneration).where(
                AiGeneration.request_id == row.id))
            return ("replay", self._record(generation)) if generation else ("conflict", None)
        db_now = self.session.scalar(select(func.now()))
        if row.status == "failed" or (row.status == "pending" and row.lease_expires_at <= db_now):
            # A new UUID fences off any original worker that resumes after its
            # lease expired. No generation can reference a pending request.
            row.id = request_id
            row.status = "pending"
            row.lease_expires_at = db_now + timedelta(seconds=self.LEASE_SECONDS)
            row.resolved_at = None
            self.session.commit()
            return "new", request_id
        return row.status, None

    def fail(self, request_id: UUID) -> None:
        row = self.session.get(AiGenerationRequest, request_id, with_for_update=True)
        if row is not None and row.status == "pending":
            row.status = "failed"
            row.resolved_at = datetime.now(UTC)
            self.session.commit()

    def complete(self, workspace_id: UUID, experiment_id: UUID, request_id: UUID,
                 subject: str, brief: Brief, output: GenerationOutput, metadata: dict):
        self._owner_user(subject, workspace_id)
        request = self.session.scalar(select(AiGenerationRequest).where(
            AiGenerationRequest.id == request_id,
            AiGenerationRequest.workspace_id == workspace_id,
            AiGenerationRequest.experiment_id == experiment_id,
        ).with_for_update())
        if request is None or request.status != "pending" or request.input_hash != metadata["input_hash"]:
            raise AiConflict
        result = output.model_dump(mode="json")
        if report_hash(result) != metadata["output_hash"]:
            raise AiConflict
        row = AiGeneration(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            request_id=request_id, brief=brief.model_dump(mode="json"), output=result,
            **metadata,
        )
        self.session.add(row)
        self.session.add(AuditEvent(id=uuid4(), workspace_id=workspace_id,
                                    experiment_id=experiment_id, action="ai.generated",
                                    detail={"generation_id": str(row.id), "source": metadata["source"]}))
        request.status = "complete"
        request.resolved_at = datetime.now(UTC)
        self.session.commit()
        self.session.refresh(row)
        return self._record(row)

    def _record(self, row: AiGeneration) -> dict:
        decision = self.session.scalar(select(AiDecision).where(
            AiDecision.generation_id == row.id))
        actor = self.session.scalar(select(User.external_subject).where(
            User.id == decision.actor_user_id)) if decision else None
        return self._render_record(row, decision, actor)

    @staticmethod
    def _render_record(row: AiGeneration, decision: AiDecision | None, actor: str | None) -> dict:
        if report_hash(row.output) != row.output_hash or report_hash(row.brief) != row.input_hash:
            raise RuntimeError("persisted AI proposal hash mismatch")
        return {
            "id": str(row.id), "workspace_id": str(row.workspace_id),
            "experiment_id": str(row.experiment_id), "status": decision.decision if decision else "pending_review",
            "brief": row.brief, "output": row.output,
            "provider": row.provider, "model": row.model,
            "prompt_version": row.prompt_version, "schema_version": row.schema_version,
            "source": row.source, "input_hash": row.input_hash,
            "prompt_hash": row.prompt_hash, "output_hash": row.output_hash,
            "created_at": row.created_at,
            "decision": {"value": decision.decision, "actor": actor,
                         "decided_at": decision.decided_at} if decision else None,
        }

    def get(self, workspace_id: UUID, experiment_id: UUID, generation_id: UUID):
        row = self.session.scalar(select(AiGeneration).where(
            AiGeneration.workspace_id == workspace_id,
            AiGeneration.experiment_id == experiment_id,
            AiGeneration.id == generation_id,
        ))
        return self._record(row) if row else None

    def list(self, workspace_id: UUID, experiment_id: UUID, limit: int, cursor: UUID | None):
        statement = select(AiGeneration, AiDecision, User.external_subject).outerjoin(
            AiDecision, AiDecision.generation_id == AiGeneration.id,
        ).outerjoin(User, User.id == AiDecision.actor_user_id).where(
            AiGeneration.workspace_id == workspace_id,
            AiGeneration.experiment_id == experiment_id,
        )
        if cursor is not None:
            prior = self.session.execute(select(AiGeneration.created_at, AiGeneration.id).where(
                AiGeneration.workspace_id == workspace_id,
                AiGeneration.experiment_id == experiment_id, AiGeneration.id == cursor,
            )).first()
            if prior is None:
                return None
            statement = statement.where(tuple_(AiGeneration.created_at, AiGeneration.id) > tuple_(prior.created_at, prior.id))
        rows = self.session.execute(statement.order_by(
            AiGeneration.created_at, AiGeneration.id).limit(limit + 1)).all()
        page = rows[:limit]
        next_cursor = page[-1][0].id if len(rows) > limit else None
        return [self._render_record(row, decision, actor) for row, decision, actor in page], next_cursor

    def decide(self, workspace_id: UUID, experiment_id: UUID,
               generation_id: UUID, subject: str, decision: str):
        actor_id = self._owner_user(subject, workspace_id)
        row = self.session.scalar(select(AiGeneration).where(
            AiGeneration.workspace_id == workspace_id,
            AiGeneration.experiment_id == experiment_id,
            AiGeneration.id == generation_id,
        ).with_for_update())
        if row is None:
            return None
        existing = self.session.scalar(select(AiDecision).where(
            AiDecision.generation_id == generation_id))
        if existing is not None:
            return self._record(row) if existing.decision == decision else "conflict"
        self.session.add(AiDecision(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            generation_id=generation_id, actor_user_id=actor_id, decision=decision,
        ))
        self.session.add(AuditEvent(id=uuid4(), workspace_id=workspace_id,
                                    experiment_id=experiment_id, action="ai.decision",
                                    detail={"generation_id": str(generation_id), "decision": decision}))
        self.session.commit()
        return self._record(row)
