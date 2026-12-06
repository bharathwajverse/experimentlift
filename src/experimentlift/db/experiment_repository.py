"""PostgreSQL adapter for the first experiment API slice."""

from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from experimentlift.analysis import analyze_experiment, configuration_hash
from experimentlift.assignment import choose_variant, derive_assignment_key
from experimentlift.api.service import (
    AnalysisConflict, AnalysisRunRecord, AssignmentConflict, AssignmentRecord,
    DuplicateExperiment, ExperimentRecord,
    EventDraft, EventRecord, ExposureDraft, ExposureRecord, IngestionConflict,
    RevisionConflict, RevisionDraft, RevisionRecord,
)
from experimentlift.db.models import (
    AnalysisRun, Assignment as DbAssignment, AuditEvent, Event, Experiment,
    ExperimentRevision, Exposure, User, Variant, WorkspaceMembership,
)
from experimentlift.models import (
    Assignment as DomainAssignment, Exposure as DomainExposure,
    ExperimentConfig, OutcomeEvent,
)
from experimentlift.report_digest import report_hash as digest_report
from experimentlift.db.store import AssignmentConflict as StoreAssignmentConflict, assign
from experimentlift.db.store import (
    EventConflict as StoreEventConflict, ExposureConflict as StoreExposureConflict,
    record_event as store_event, record_exposure as store_exposure,
)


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


def _event_record(row: Event) -> EventRecord:
    return EventRecord(
        row.id, row.workspace_id, row.experiment_id, row.revision_id,
        row.assignment_id, row.idempotency_key, row.status, row.source,
        row.occurred_at,
    )


def _exposure_record(row: Exposure) -> ExposureRecord:
    return ExposureRecord(
        row.id, row.workspace_id, row.experiment_id, row.revision_id,
        row.assignment_id, row.exposure_id, row.occurred_at,
    )


def _analysis_record(row: AnalysisRun, experiment_id: UUID) -> AnalysisRunRecord:
    if digest_report(row.result) != row.report_hash:
        raise RuntimeError("persisted analysis report hash mismatch")
    return AnalysisRunRecord(
        row.id, row.workspace_id, experiment_id, row.revision_id, row.run_number,
        row.report_version, row.data_source, row.result, row.report_hash,
        row.created_at,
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

    def list_experiments(self, workspace_id: UUID, limit: int,
                         cursor: UUID | None) -> tuple[list[ExperimentRecord], UUID | None] | None:
        statement = select(Experiment).where(Experiment.workspace_id == workspace_id)
        if cursor is not None:
            prior = self.session.scalar(select(Experiment).where(
                Experiment.workspace_id == workspace_id, Experiment.id == cursor))
            if prior is None:
                return None
            statement = statement.where(or_(
                Experiment.created_at > prior.created_at,
                and_(Experiment.created_at == prior.created_at, Experiment.id > prior.id),
            ))
        rows = self.session.scalars(statement.order_by(
            Experiment.created_at, Experiment.id).limit(limit + 1)).all()
        page = rows[:limit]
        next_cursor = page[-1].id if len(rows) > limit else None
        return [_record(row) for row in page], next_cursor

    def list_revisions(self, workspace_id: UUID, experiment_id: UUID, limit: int,
                       cursor: int | None) -> tuple[list[RevisionRecord], int | None] | None:
        if self.get_experiment(workspace_id, experiment_id) is None:
            return None
        statement = select(ExperimentRevision).where(
            ExperimentRevision.workspace_id == workspace_id,
            ExperimentRevision.experiment_id == experiment_id,
        )
        if cursor is not None:
            statement = statement.where(ExperimentRevision.number > cursor)
        rows = self.session.scalars(statement.order_by(
            ExperimentRevision.number).limit(limit + 1)).all()
        page = rows[:limit]
        next_cursor = page[-1].number if len(rows) > limit else None
        return [_revision_record(row) for row in page], next_cursor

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

    def _ingestion_scope(self, workspace_id: UUID, experiment_id: UUID,
                         revision_id: UUID, assignment_id: UUID):
        revision = self.session.scalar(select(ExperimentRevision).where(
            ExperimentRevision.workspace_id == workspace_id,
            ExperimentRevision.experiment_id == experiment_id,
            ExperimentRevision.id == revision_id,
        ).with_for_update(read=True))
        if revision is None:
            return None
        assignment = self.session.scalar(select(DbAssignment).where(
            DbAssignment.workspace_id == workspace_id,
            DbAssignment.experiment_id == experiment_id,
            DbAssignment.revision_id == revision_id,
            DbAssignment.id == assignment_id,
        ).with_for_update())
        return (revision, assignment) if assignment is not None else None

    def _ingestion_is_open(self, revision: ExperimentRevision,
                           assignment: DbAssignment, occurred_at) -> None:
        now = self.session.scalar(select(func.clock_timestamp()))
        if (
            revision.state != "active"
            or not assignment.assigned_at <= occurred_at <= revision.ends_at
            or occurred_at > now
        ):
            raise IngestionConflict

    def record_event(self, workspace_id: UUID, experiment_id: UUID,
                     revision_id: UUID, draft: EventDraft) -> EventRecord | None:
        scope = self._ingestion_scope(workspace_id, experiment_id, revision_id, draft.assignment_id)
        if scope is None:
            return None
        revision, assignment = scope
        existing = self.session.scalar(select(Event).where(
            Event.workspace_id == workspace_id,
            Event.idempotency_key == draft.idempotency_key,
        ))
        if existing is not None:
            if (
                existing.experiment_id != experiment_id
                or existing.revision_id != revision_id
                or existing.assignment_id != draft.assignment_id
                or existing.status != draft.status
                or existing.source != draft.source
                or existing.occurred_at != draft.occurred_at
            ):
                raise IngestionConflict
            return _event_record(existing)
        self._ingestion_is_open(revision, assignment, draft.occurred_at)
        prior_status = self.session.scalar(select(Event.status).where(
            Event.workspace_id == workspace_id,
            Event.assignment_id == draft.assignment_id,
        ).limit(1))
        if prior_status is not None and prior_status != draft.status:
            raise IngestionConflict
        try:
            row = store_event(
                self.session, workspace_id, experiment_id, revision_id,
                draft.assignment_id, draft.idempotency_key, draft.status,
                draft.source, draft.occurred_at,
            )
        except StoreEventConflict as exc:
            raise IngestionConflict from exc
        self.session.commit()
        self.session.refresh(row)
        return _event_record(row)

    def record_exposure(self, workspace_id: UUID, experiment_id: UUID,
                        revision_id: UUID, draft: ExposureDraft) -> ExposureRecord | None:
        scope = self._ingestion_scope(workspace_id, experiment_id, revision_id, draft.assignment_id)
        if scope is None:
            return None
        revision, assignment = scope
        existing = self.session.scalar(select(Exposure).where(
            Exposure.workspace_id == workspace_id,
            Exposure.exposure_id == draft.exposure_id,
        ))
        if existing is not None:
            if (
                existing.experiment_id != experiment_id
                or existing.revision_id != revision_id
                or existing.assignment_id != draft.assignment_id
                or existing.occurred_at != draft.occurred_at
            ):
                raise IngestionConflict
            return _exposure_record(existing)
        self._ingestion_is_open(revision, assignment, draft.occurred_at)
        try:
            row = store_exposure(
                self.session, workspace_id, experiment_id, revision_id,
                draft.assignment_id, draft.exposure_id, draft.occurred_at,
            )
        except StoreExposureConflict as exc:
            raise IngestionConflict from exc
        self.session.commit()
        self.session.refresh(row)
        return _exposure_record(row)

    def _analysis_revision(self, workspace_id: UUID, experiment_id: UUID,
                           revision_id: UUID, *, lock: bool = False) -> ExperimentRevision | None:
        statement = select(ExperimentRevision).where(
            ExperimentRevision.workspace_id == workspace_id,
            ExperimentRevision.experiment_id == experiment_id,
            ExperimentRevision.id == revision_id,
        )
        if lock:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def create_analysis(self, workspace_id: UUID, experiment_id: UUID,
                        revision_id: UUID, data_source: str) -> AnalysisRunRecord | None:
        revision = self._analysis_revision(workspace_id, experiment_id, revision_id, lock=True)
        if revision is None:
            return None
        if revision.state == "draft":
            raise AnalysisConflict
        config = ExperimentConfig.model_validate(revision.configuration)
        if configuration_hash(config) != revision.configuration_hash:
            raise RuntimeError("persisted revision configuration hash mismatch")

        assignment_rows = self.session.execute(
            select(DbAssignment, Variant.arm)
            .join(Variant, DbAssignment.variant_id == Variant.id)
            .where(DbAssignment.workspace_id == workspace_id,
                   DbAssignment.experiment_id == experiment_id,
                   DbAssignment.revision_id == revision_id)
        ).all()
        participants = {row.id: row.participant_id for row, _arm in assignment_rows}
        assignments = [DomainAssignment(
            experiment_key=config.experiment_key, experiment_revision=config.revision,
            participant_id=row.participant_id, variant=arm,
            assignment_id=row.assignment_id, assigned_at=row.assigned_at,
        ) for row, arm in assignment_rows]
        event_rows = self.session.scalars(select(Event).where(
            Event.workspace_id == workspace_id, Event.experiment_id == experiment_id,
            Event.revision_id == revision_id,
        )).all()
        events = [OutcomeEvent(
            experiment_key=config.experiment_key, experiment_revision=config.revision,
            idempotency_key=row.idempotency_key, participant_id=participants[row.assignment_id],
            status=row.status, occurred_at=row.occurred_at,
        ) for row in event_rows]
        exposure_rows = self.session.scalars(select(Exposure).where(
            Exposure.workspace_id == workspace_id, Exposure.experiment_id == experiment_id,
            Exposure.revision_id == revision_id,
        )).all()
        exposures = [DomainExposure(
            experiment_key=config.experiment_key, experiment_revision=config.revision,
            participant_id=participants[row.assignment_id], exposure_id=row.exposure_id,
            occurred_at=row.occurred_at,
        ) for row in exposure_rows]
        now = self.session.scalar(select(func.clock_timestamp()))
        report = analyze_experiment(
            config, assignments, events, exposures=exposures, now=now,
            data_source=data_source,
        )
        latest = self.session.scalar(select(func.max(AnalysisRun.run_number)).where(
            AnalysisRun.workspace_id == workspace_id, AnalysisRun.revision_id == revision_id,
        ))
        number = (latest or 0) + 1
        result = report.model_dump(mode="json")
        row = AnalysisRun(
            id=uuid4(), workspace_id=workspace_id, revision_id=revision_id,
            run_number=number, report_version=report.report_version,
            data_source=report.data_source, result=result,
            report_hash=digest_report(result),
        )
        self.session.add(row)
        self.session.add(AuditEvent(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            action="analysis.created",
            detail={"revision_id": str(revision_id), "analysis_id": str(row.id),
                    "run_number": number, "data_source": data_source},
        ))
        self.session.commit()
        self.session.refresh(row)
        return _analysis_record(row, experiment_id)

    def get_analysis(self, workspace_id: UUID, experiment_id: UUID,
                     revision_id: UUID, run_id: UUID) -> AnalysisRunRecord | None:
        if self._analysis_revision(workspace_id, experiment_id, revision_id) is None:
            return None
        row = self.session.scalar(select(AnalysisRun).where(
            AnalysisRun.workspace_id == workspace_id,
            AnalysisRun.revision_id == revision_id,
            AnalysisRun.id == run_id,
        ))
        return _analysis_record(row, experiment_id) if row else None

    def list_analyses(self, workspace_id: UUID, experiment_id: UUID,
                      revision_id: UUID, limit: int, cursor: int | None
                      ) -> tuple[list[AnalysisRunRecord], int | None] | None:
        if self._analysis_revision(workspace_id, experiment_id, revision_id) is None:
            return None
        rows = self.session.scalars(select(AnalysisRun).where(
            AnalysisRun.workspace_id == workspace_id,
            AnalysisRun.revision_id == revision_id,
            AnalysisRun.run_number > (cursor or 0),
        ).order_by(AnalysisRun.run_number).limit(limit + 1)).all()
        page = rows[:limit]
        return ([_analysis_record(row, experiment_id) for row in page],
                page[-1].run_number if len(rows) > limit else None)
