"""Workspace policy independent from the HTTP and SQL adapters."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from experimentlift.models import AnalysisConfig


class DuplicateExperiment(Exception):
    """A key already belongs to this workspace."""


class ResourceNotFound(Exception):
    """The workspace or resource is not visible to this caller."""


class PermissionDenied(Exception):
    """The member lacks write permission."""


class RevisionConflict(Exception):
    """The requested lifecycle transition is not allowed."""


class AssignmentConflict(Exception):
    """The participant cannot be assigned on this revision."""


class IngestionConflict(Exception):
    """An event or exposure conflicts with persisted evidence or lifecycle."""


class AnalysisConflict(Exception):
    """The revision cannot be analyzed in its current state."""


@dataclass(frozen=True)
class ExperimentRecord:
    id: UUID
    workspace_id: UUID
    experiment_key: str
    created_at: datetime


@dataclass(frozen=True)
class RevisionDraft:
    allocation: dict[str, float]
    practical_threshold: float
    started_at: datetime
    ends_at: datetime
    analysis: AnalysisConfig


@dataclass(frozen=True)
class RevisionRecord:
    id: UUID
    workspace_id: UUID
    experiment_id: UUID
    number: int
    state: str
    configuration: dict
    configuration_hash: str
    created_at: datetime


@dataclass(frozen=True)
class AssignmentRecord:
    id: UUID
    workspace_id: UUID
    experiment_id: UUID
    revision_id: UUID
    variant: str
    participant_id: str
    assignment_id: str
    assigned_at: datetime


@dataclass(frozen=True)
class EventDraft:
    assignment_id: UUID
    idempotency_key: str
    status: str
    source: str
    occurred_at: datetime


@dataclass(frozen=True)
class EventRecord:
    id: UUID
    workspace_id: UUID
    experiment_id: UUID
    revision_id: UUID
    assignment_id: UUID
    idempotency_key: str
    status: str
    source: str
    occurred_at: datetime


@dataclass(frozen=True)
class ExposureDraft:
    assignment_id: UUID
    exposure_id: str
    occurred_at: datetime


@dataclass(frozen=True)
class ExposureRecord:
    id: UUID
    workspace_id: UUID
    experiment_id: UUID
    revision_id: UUID
    assignment_id: UUID
    exposure_id: str
    occurred_at: datetime


@dataclass(frozen=True)
class AnalysisRunRecord:
    id: UUID
    workspace_id: UUID
    experiment_id: UUID
    revision_id: UUID
    run_number: int
    report_version: str
    data_source: str
    result: dict
    report_hash: str
    created_at: datetime


class ExperimentRepository(Protocol):
    def membership_role(self, subject: str, workspace_id: UUID) -> str | None: ...
    def create_experiment(self, workspace_id: UUID, experiment_key: str) -> ExperimentRecord: ...
    def get_experiment(self, workspace_id: UUID, experiment_id: UUID) -> ExperimentRecord | None: ...
    def list_experiments(self, workspace_id: UUID, limit: int,
                         cursor: UUID | None) -> tuple[list[ExperimentRecord], UUID | None] | None: ...
    def list_revisions(self, workspace_id: UUID, experiment_id: UUID, limit: int,
                       cursor: int | None) -> tuple[list[RevisionRecord], int | None] | None: ...
    def create_revision(self, workspace_id: UUID, experiment_id: UUID, draft: RevisionDraft) -> RevisionRecord | None: ...
    def get_revision(self, workspace_id: UUID, experiment_id: UUID, revision_id: UUID) -> RevisionRecord | None: ...
    def transition_revision(self, workspace_id: UUID, experiment_id: UUID, revision_id: UUID, target_state: str) -> RevisionRecord | None: ...
    def assign_participant(self, workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                           participant_id: str, salt: bytes) -> AssignmentRecord | None: ...
    def record_event(self, workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                     draft: EventDraft) -> EventRecord | None: ...
    def record_exposure(self, workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                        draft: ExposureDraft) -> ExposureRecord | None: ...
    def create_analysis(self, workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                        data_source: str) -> AnalysisRunRecord | None: ...
    def get_analysis(self, workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                     run_id: UUID) -> AnalysisRunRecord | None: ...
    def list_analyses(self, workspace_id: UUID, experiment_id: UUID,
                      revision_id: UUID, limit: int, cursor: int | None
                      ) -> tuple[list[AnalysisRunRecord], int | None] | None: ...


class ExperimentService:
    def __init__(self, repository: ExperimentRepository):
        self.repository = repository

    def _role(self, subject: str, workspace_id: UUID) -> str:
        role = self.repository.membership_role(subject, workspace_id)
        if role not in {"owner", "member"}:
            raise ResourceNotFound
        return role

    def membership(self, subject: str, workspace_id: UUID) -> dict:
        return {"workspace_id": workspace_id, "role": self._role(subject, workspace_id)}

    def create(self, subject: str, workspace_id: UUID, experiment_key: str) -> ExperimentRecord:
        if self._role(subject, workspace_id) != "owner":
            raise PermissionDenied
        return self.repository.create_experiment(workspace_id, experiment_key)

    def get(self, subject: str, workspace_id: UUID, experiment_id: UUID) -> ExperimentRecord:
        self._role(subject, workspace_id)
        record = self.repository.get_experiment(workspace_id, experiment_id)
        if record is None:
            raise ResourceNotFound
        return record

    def list_experiments(self, subject: str, workspace_id: UUID, limit: int,
                         cursor: UUID | None) -> tuple[list[ExperimentRecord], UUID | None]:
        self._role(subject, workspace_id)
        page = self.repository.list_experiments(workspace_id, limit, cursor)
        if page is None:
            raise ResourceNotFound
        return page

    def list_revisions(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                       limit: int, cursor: int | None) -> tuple[list[RevisionRecord], int | None]:
        self._role(subject, workspace_id)
        page = self.repository.list_revisions(workspace_id, experiment_id, limit, cursor)
        if page is None:
            raise ResourceNotFound
        return page

    def create_revision(self, subject: str, workspace_id: UUID, experiment_id: UUID, draft: RevisionDraft) -> RevisionRecord:
        if self._role(subject, workspace_id) != "owner":
            raise PermissionDenied
        record = self.repository.create_revision(workspace_id, experiment_id, draft)
        if record is None:
            raise ResourceNotFound
        return record

    def get_revision(self, subject: str, workspace_id: UUID, experiment_id: UUID, revision_id: UUID) -> RevisionRecord:
        self._role(subject, workspace_id)
        record = self.repository.get_revision(workspace_id, experiment_id, revision_id)
        if record is None:
            raise ResourceNotFound
        return record

    def transition_revision(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                            revision_id: UUID, target_state: str) -> RevisionRecord:
        if self._role(subject, workspace_id) != "owner":
            raise PermissionDenied
        record = self.repository.transition_revision(workspace_id, experiment_id, revision_id, target_state)
        if record is None:
            raise ResourceNotFound
        return record

    def assign_participant(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                           revision_id: UUID, participant_id: str,
                           salt: bytes) -> AssignmentRecord:
        if self._role(subject, workspace_id) != "owner":
            raise PermissionDenied
        record = self.repository.assign_participant(
            workspace_id, experiment_id, revision_id, participant_id, salt,
        )
        if record is None:
            raise ResourceNotFound
        return record

    def record_event(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                     revision_id: UUID, draft: EventDraft) -> EventRecord:
        if self._role(subject, workspace_id) != "owner":
            raise PermissionDenied
        record = self.repository.record_event(workspace_id, experiment_id, revision_id, draft)
        if record is None:
            raise ResourceNotFound
        return record

    def record_exposure(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                        revision_id: UUID, draft: ExposureDraft) -> ExposureRecord:
        if self._role(subject, workspace_id) != "owner":
            raise PermissionDenied
        record = self.repository.record_exposure(workspace_id, experiment_id, revision_id, draft)
        if record is None:
            raise ResourceNotFound
        return record

    def create_analysis(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                        revision_id: UUID, data_source: str) -> AnalysisRunRecord:
        if self._role(subject, workspace_id) != "owner":
            raise PermissionDenied
        record = self.repository.create_analysis(workspace_id, experiment_id, revision_id, data_source)
        if record is None:
            raise ResourceNotFound
        return record

    def get_analysis(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                     revision_id: UUID, run_id: UUID) -> AnalysisRunRecord:
        self._role(subject, workspace_id)
        record = self.repository.get_analysis(workspace_id, experiment_id, revision_id, run_id)
        if record is None:
            raise ResourceNotFound
        return record

    def list_analyses(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                      revision_id: UUID, limit: int, cursor: int | None
                      ) -> tuple[list[AnalysisRunRecord], int | None]:
        self._role(subject, workspace_id)
        records = self.repository.list_analyses(workspace_id, experiment_id, revision_id, limit, cursor)
        if records is None:
            raise ResourceNotFound
        return records
