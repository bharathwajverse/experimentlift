"""Synthetic stored outcomes for M5 browser tests, never production data.

Revision creation/lifecycle and report generation use the real repository.
Historical assignments are seeded directly so completed-window scenarios do
not require altering immutable timestamps or sleeping through a live window.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from experimentlift.api.service import RevisionDraft
from experimentlift.db.experiment_repository import SqlExperimentRepository
from experimentlift.db.models import Assignment, Event, Experiment, Exposure, Variant
from experimentlift.models import AnalysisConfig


SCENARIOS = {"inconclusive": 61, "invalid": 62, "provisional": 63, "sparse": 64}


def seed_m5_scenarios(engine, workspace_id):
    now = datetime.now(UTC)
    for name, suffix in SCENARIOS.items():
        experiment_id = UUID(f"66666666-6666-4666-8666-{suffix:012d}")
        with Session(engine) as session:
            session.add(Experiment(id=experiment_id, workspace_id=workspace_id,
                                   experiment_key=f"synthetic-{name}"))
            session.commit()
            repository = SqlExperimentRepository(session)
            revision = repository.create_revision(workspace_id, experiment_id, RevisionDraft(
                allocation={"control": .5, "treatment": .5}, practical_threshold=.01,
                started_at=now - timedelta(days=2),
                ends_at=now + timedelta(days=1) if name == "provisional" else now - timedelta(days=1),
                analysis=AnalysisConfig(),
            ))
            repository.transition_revision(workspace_id, experiment_id, revision.id, "active")
            if name != "provisional":
                repository.transition_revision(workspace_id, experiment_id, revision.id, "closed")
            variants = session.scalars(select(Variant).where(Variant.revision_id == revision.id)).all()
            for variant in variants:
                size = 20 if name == "sparse" else 100
                conversions = (0 if variant.arm == "control" else 3) if name == "sparse" else (20 if variant.arm == "control" else 30)
                for index in range(size):
                    assignment_id = uuid4()
                    session.add(Assignment(id=assignment_id, workspace_id=workspace_id,
                        experiment_id=experiment_id, revision_id=revision.id, variant_id=variant.id,
                        participant_id=f"synthetic-{name}-{variant.arm}-{index}",
                        assignment_id=f"synthetic-{name}-{variant.arm}-{index}", assigned_at=now - timedelta(hours=47)))
                    session.flush()
                    if not (name == "invalid" and variant.arm == "control" and index == size - 1):
                        session.add(Event(id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
                            revision_id=revision.id, assignment_id=assignment_id,
                            idempotency_key=f"m5-{name}-{variant.arm}-{index}", source="synthetic-fixture",
                            status="converted" if index < conversions else "not_converted",
                            occurred_at=now - timedelta(hours=46)))
                    session.add(Exposure(id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
                        revision_id=revision.id, assignment_id=assignment_id,
                        exposure_id=f"m5-{name}-{variant.arm}-{index}", occurred_at=now - timedelta(hours=47)))
            session.commit()
