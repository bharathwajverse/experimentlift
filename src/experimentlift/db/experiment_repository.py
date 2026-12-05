"""PostgreSQL adapter for the first experiment API slice."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from experimentlift.api.service import DuplicateExperiment, ExperimentRecord
from experimentlift.db.models import Experiment, User, WorkspaceMembership


def _record(row: Experiment) -> ExperimentRecord:
    return ExperimentRecord(row.id, row.workspace_id, row.experiment_key, row.created_at)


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
