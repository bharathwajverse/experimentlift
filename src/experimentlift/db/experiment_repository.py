"""PostgreSQL adapter for the first experiment API slice."""

from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from experimentlift.analysis import configuration_hash
from experimentlift.assignment import choose_variant, derive_assignment_key
from experimentlift.api.service import (
    AssignmentConflict, AssignmentRecord, DuplicateExperiment, ExperimentRecord,
    RevisionConflict, RevisionDraft, RevisionRecord,
)
from experimentlift.db.models import (
    Assignment as DbAssignment, AuditEvent, Experiment, ExperimentRevision,
    User, Variant, WorkspaceMembership,
)
from experimentlift.models import ExperimentConfig
from experimentlift.db.store import AssignmentConflict as StoreAssignmentConflict, assign


def _record(row: Experiment) -> ExperimentRecord:
    return ExperimentRecord(row.id, row.workspace_id, row.experiment_key, row.created_at)


def _revision_record(row: ExperimentRevision) -> RevisionRecord:
    return RevisionRecord(
        row.id, row.workspace_id, row.experiment_id, row.number, row.state,
        row.configuration, row.configuration_hash, row.created_at,
    )


def _assignment_record(row, variant: str) -> AssignmentRecord:
    return AssignmentRecord(
        row.id, row.workspace_id, row.experiment_id, row.revision_id,
        variant, row.participant_id, row.assignment_id, row.assigned_at,
    )


class SqlExperimentRepository:
    def __init__(self, session: Session):
        self.session = session

    def membership_role(self, subject: str, workspace_id: UUID) -> str | None:
        statement = (
            select(WorkspaceMembership.role)
            .join(User, WorkspaceMembership.user_id == User.id)
            .where(User.external_subject == subject, WorkspaceMembership.workspace_id == workspace_id)
            .with_for_update(read=True, of=WorkspaceMembership)
        )
        return self.session.scalar(statement)

    def create_experiment(self, workspace_id: UUID, experiment_key: str) -> ExperimentRecord:
        row = Experiment(id=uuid4(), workspace_id=workspace_id, experiment_key=experiment_key)
        self.session.add(row)
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            if getattr(getattr(exc, "orig", None), "diag", None) is not None and exc.orig.diag.constraint_name == "uq_experiment_key":
                raise DuplicateExperiment from exc
            raise
        self.session.refresh(row)
        return _record(row)

    def get_experiment(self, workspace_id: UUID, experiment_id: UUID) -> ExperimentRecord | None:
        row = self.session.scalar(select(Experiment).where(
            Experiment.workspace_id == workspace_id, Experiment.id == experiment_id,
        ))
        return _record(row) if row else None

    def _locked_experiment(self, workspace_id: UUID, experiment_id: UUID) -> Experiment | None:
        return self.session.scalar(
            select(Experiment).where(
                Experiment.workspace_id == workspace_id,
                Experiment.id == experiment_id,
            ).with_for_update()
        )

    def _audit(self, workspace_id: UUID, experiment_id: UUID,
               revision_id: UUID, number: int, action: str) -> None:
        self.session.add(AuditEvent(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            action=action, detail={"revision_id": str(revision_id), "number": number},
        ))

    def create_revision(self, workspace_id: UUID, experiment_id: UUID,
                        draft: RevisionDraft) -> RevisionRecord | None:
        experiment = self._locked_experiment(workspace_id, experiment_id)
        if experiment is None:
            return None
        latest = self.session.scalar(select(func.max(ExperimentRevision.number)).where(
            ExperimentRevision.workspace_id == workspace_id,
            ExperimentRevision.experiment_id == experiment_id,
        ))
        number = (latest or 0) + 1
        config = ExperimentConfig(
            experiment_key=experiment.experiment_key, revision=number,
            allocation=draft.allocation, practical_threshold=draft.practical_threshold,
            started_at=draft.started_at, ends_at=draft.ends_at, analysis=draft.analysis,
        )
        # Numeric(12, 10) must retain an exact unit sum after storage.
        control = Decimal(str(config.allocation["control"])).quantize(Decimal("0.0000000001"))
        treatment = Decimal("1") - control
        if (
            not (Decimal("0") < treatment < Decimal("1"))
            or Decimal(str(config.allocation["control"])) != control
            or Decimal(str(config.allocation["treatment"])) != treatment
        ):
            raise RevisionConflict
        row = ExperimentRevision(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            number=number, configuration=config.model_dump(mode="json"),
            configuration_hash=configuration_hash(config),
            starts_at=config.started_at, ends_at=config.ends_at, state="draft",
        )
        self.session.add(row)
        self.session.flush()
        self.session.add_all([
            Variant(id=uuid4(), workspace_id=workspace_id, revision_id=row.id,
                    arm="control", allocation=control),
            Variant(id=uuid4(), workspace_id=workspace_id, revision_id=row.id,
                    arm="treatment", allocation=treatment),
        ])
        self._audit(workspace_id, experiment_id, row.id, number, "revision.created")
        self.session.commit()
        self.session.refresh(row)
        return _revision_record(row)

    def get_revision(self, workspace_id: UUID, experiment_id: UUID,
                     revision_id: UUID) -> RevisionRecord | None:
        row = self.session.scalar(select(ExperimentRevision).where(
            ExperimentRevision.workspace_id == workspace_id,
            ExperimentRevision.experiment_id == experiment_id,
            ExperimentRevision.id == revision_id,
        ))
        return _revision_record(row) if row else None

    def transition_revision(self, workspace_id: UUID, experiment_id: UUID,
                            revision_id: UUID, target_state: str) -> RevisionRecord | None:
        if self._locked_experiment(workspace_id, experiment_id) is None:
            return None
        row = self.session.scalar(select(ExperimentRevision).where(
            ExperimentRevision.workspace_id == workspace_id,
            ExperimentRevision.experiment_id == experiment_id,
            ExperimentRevision.id == revision_id,
        ).with_for_update())
        if row is None:
            return None
        if (row.state, target_state) not in {("draft", "active"), ("active", "closed")}:
            raise RevisionConflict
        if target_state == "active":
            active = self.session.scalar(select(ExperimentRevision.id).where(
                ExperimentRevision.workspace_id == workspace_id,
                ExperimentRevision.experiment_id == experiment_id,
                ExperimentRevision.state == "active",
            ))
            if active is not None:
                raise RevisionConflict
        row.state = target_state
        action = "revision.activated" if target_state == "active" else "revision.closed"
        self._audit(workspace_id, experiment_id, revision_id, row.number, action)
        self.session.commit()
        self.session.refresh(row)
        return _revision_record(row)

    def assign_participant(self, workspace_id: UUID, experiment_id: UUID,
                           revision_id: UUID, participant_id: str,
                           salt: bytes) -> AssignmentRecord | None:
        revision = self.session.scalar(select(ExperimentRevision).where(
            ExperimentRevision.workspace_id == workspace_id,
            ExperimentRevision.experiment_id == experiment_id,
            ExperimentRevision.id == revision_id,
        ).with_for_update(read=True))
        if revision is None:
            return None
        existing = self.session.scalar(select(DbAssignment).where(
            DbAssignment.workspace_id == workspace_id,
            DbAssignment.experiment_id == experiment_id,
            DbAssignment.participant_id == participant_id,
        ))
        if existing is not None:
            if existing.revision_id != revision_id:
                raise AssignmentConflict
            original_variant = self.session.scalar(select(Variant).where(
                Variant.workspace_id == workspace_id,
                Variant.revision_id == revision_id,
                Variant.id == existing.variant_id,
            ))
            if original_variant is None:
                raise RuntimeError("persisted assignment has no variant")
            return _assignment_record(existing, original_variant.arm)
        now = self.session.scalar(select(func.clock_timestamp()))
        if revision.state != "active" or not revision.starts_at <= now <= revision.ends_at:
            raise AssignmentConflict
        allocation = revision.configuration["allocation"]
        scoped_key = derive_assignment_key(salt, workspace_id, experiment_id)
        arm = choose_variant(
            scoped_key, revision.configuration["experiment_key"], revision.number,
            participant_id, allocation,
        )
        variant = self.session.scalar(select(Variant).where(
            Variant.workspace_id == workspace_id,
            Variant.revision_id == revision_id,
            Variant.arm == arm,
        ))
        if variant is None:
            raise RuntimeError("active revision has no matching variant")
        try:
            row = assign(
                self.session, workspace_id, experiment_id, revision_id,
                participant_id, variant.id, assigned_at=now,
            )
        except StoreAssignmentConflict as exc:
            raise AssignmentConflict from exc
        self.session.commit()
        self.session.refresh(row)
        return _assignment_record(row, arm)
