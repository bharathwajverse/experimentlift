"""Workspace policy independent from the HTTP and SQL adapters."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


class DuplicateExperiment(Exception):
    """A key already belongs to this workspace."""


class ResourceNotFound(Exception):
    """The workspace or resource is not visible to this caller."""


class PermissionDenied(Exception):
    """The member lacks write permission."""


@dataclass(frozen=True)
class ExperimentRecord:
    id: UUID
    workspace_id: UUID
    experiment_key: str
    created_at: datetime


class ExperimentRepository(Protocol):
    def membership_role(self, subject: str, workspace_id: UUID) -> str | None: ...
    def create_experiment(self, workspace_id: UUID, experiment_key: str) -> ExperimentRecord: ...
    def get_experiment(self, workspace_id: UUID, experiment_id: UUID) -> ExperimentRecord | None: ...


class ExperimentService:
    def __init__(self, repository: ExperimentRepository):
        self.repository = repository

    def _role(self, subject: str, workspace_id: UUID) -> str:
        role = self.repository.membership_role(subject, workspace_id)
        if role not in {"owner", "member"}:
            raise ResourceNotFound
        return role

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
