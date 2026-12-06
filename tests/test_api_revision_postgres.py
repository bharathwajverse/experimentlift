"""Revision lifecycle and concurrency evidence against disposable PostgreSQL 16."""

import hashlib
import hmac
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("EXPERIMENTLIFT_TEST_DATABASE_URL"),
    reason="requires disposable PostgreSQL test database",
)


class FakeVerifier:
    def subject(self, token):
        from experimentlift.api.auth import AuthenticationError

        if token not in {"owner", "member", "other"}:
            raise AuthenticationError
        return token


def _app(engine):
    from sqlalchemy.orm import Session

    from experimentlift.api.app import create_app
    from experimentlift.db.experiment_repository import SqlExperimentRepository

    @contextmanager
    def repository():
        with Session(engine) as session:
            yield SqlExperimentRepository(session)

    return create_app(repository, FakeVerifier(), assignment_salt=b"test-only-secret")


def _ai_app(engine, provider=None):
    from sqlalchemy.orm import Session

    from experimentlift.ai.demo import DemoProvider
    from experimentlift.api.app import create_app
    from experimentlift.db.ai_repository import SqlAiRepository
    from experimentlift.db.experiment_repository import SqlExperimentRepository

    @contextmanager
    def repository():
        with Session(engine) as session:
            yield SqlExperimentRepository(session)

    @contextmanager
    def ai_repository():
        with Session(engine) as session:
            yield SqlAiRepository(session)

    return create_app(repository, FakeVerifier(), ai_repository_factory=ai_repository,
                      ai_provider=provider or DemoProvider())


@pytest.fixture
def seeded_database():
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from experimentlift.db.models import User, Workspace, WorkspaceMembership

    url = os.environ["EXPERIMENTLIFT_TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg://")
    engine = create_engine(url)
    with engine.begin() as connection:
        assert connection.scalar(text("select current_setting('server_version_num')::int")) >= 160000
        connection.execute(text("TRUNCATE TABLE users, workspaces CASCADE"))
    workspace_id, other_workspace = uuid4(), uuid4()
    with Session(engine) as session:
        session.add_all([Workspace(id=workspace_id, name="Synthetic A"), Workspace(id=other_workspace, name="Synthetic B")])
        session.flush()
        users = {subject: uuid4() for subject in ("owner", "member", "other")}
        session.add_all([User(id=user_id, external_subject=subject) for subject, user_id in users.items()])
        session.flush()
        session.add_all([
            WorkspaceMembership(workspace_id=workspace_id, user_id=users["owner"], role="owner"),
            WorkspaceMembership(workspace_id=workspace_id, user_id=users["member"], role="member"),
            WorkspaceMembership(workspace_id=other_workspace, user_id=users["other"], role="owner"),
        ])
        session.commit()
    yield url, engine, workspace_id, other_workspace
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE TABLE users, workspaces CASCADE"))
    engine.dispose()


def _auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def _body():
    now = datetime.now(UTC)
    return {
        "allocation": {"control": 0.5, "treatment": 0.5},
        "practical_threshold": 0.01,
        "started_at": (now - timedelta(days=1)).isoformat(),
        "ends_at": (now + timedelta(days=1)).isoformat(),
    }


def _create_experiment(client, workspace_id):
    response = client.post(
        f"/v1/workspaces/{workspace_id}/experiments",
        headers=_auth("owner"), json={"experiment_key": "synthetic"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


def test_m4_lists_are_scoped_paged_and_survive_restart(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import Experiment

    url, engine, workspace_id, other_workspace = seeded_database
    path = f"/v1/workspaces/{workspace_id}/experiments"
    with TestClient(_app(engine)) as client:
        membership = f"/v1/workspaces/{workspace_id}/membership"
        assert client.get(membership).status_code == 401
        assert client.get(membership, headers=_auth("owner")).json()["data"]["role"] == "owner"
        assert client.get(membership, headers=_auth("member")).json()["data"]["role"] == "member"
        assert client.get(membership, headers=_auth("other")).status_code == 404
        assert client.get(membership.replace(str(workspace_id), str(other_workspace)),
                          headers=_auth("owner")).status_code == 404
        ids = []
        for key in ("first", "second", "third"):
            response = client.post(path, headers=_auth("owner"), json={"experiment_key": key})
            assert response.status_code == 201, response.text
            ids.append(response.json()["data"]["id"])
        assert client.get(path).status_code == 401
        assert client.get(path.replace(str(workspace_id), str(other_workspace)),
                          headers=_auth("owner")).status_code == 404
        page1 = client.get(path, params={"limit": 2}, headers=_auth("member"))
        assert page1.status_code == 200, page1.text
        page2 = client.get(path, params={"limit": 2,
                           "cursor": page1.json()["pagination"]["next_cursor"]},
                           headers=_auth("member"))
        assert page2.status_code == 200, page2.text
        listed = page1.json()["data"] + page2.json()["data"]
        assert len(listed) == 3 and {row["id"] for row in listed} == set(ids)
        assert page2.json()["pagination"]["next_cursor"] is None
        with Session(engine) as session:
            ordered = session.scalars(select(Experiment).where(
                Experiment.workspace_id == workspace_id).order_by(
                Experiment.created_at, Experiment.id)).all()
            assert [row["id"] for row in listed] == [str(row.id) for row in ordered]
        revisions = f"{path}/{ids[0]}/revisions"
        assert client.get(revisions, headers=_auth("member")).json()["data"] == []
        for _ in range(3):
            assert client.post(revisions, headers=_auth("owner"), json=_body()).status_code == 201
        first_revisions = client.get(revisions, params={"limit": 2}, headers=_auth("member"))
        assert [row["number"] for row in first_revisions.json()["data"]] == [1, 2]
        assert first_revisions.json()["pagination"]["next_cursor"] == 2
        second_revisions = client.get(revisions, params={"limit": 2, "cursor": 2},
                                      headers=_auth("member"))
        assert [row["number"] for row in second_revisions.json()["data"]] == [3]
        assert second_revisions.json()["pagination"]["next_cursor"] is None
        assert client.get(revisions.replace(ids[0], ids[1]),
                          headers=_auth("member")).json()["data"] == []
        assert client.get(revisions.replace(str(workspace_id), str(other_workspace)),
                          headers=_auth("other")).status_code == 404
    restarted = create_engine(url)
    try:
        with TestClient(_app(restarted)) as client:
            assert [row["id"] for row in client.get(path, headers=_auth("member")).json()["data"]] == [
                row["id"] for row in listed]
            assert [row["number"] for row in client.get(
                revisions, headers=_auth("member")).json()["data"]] == [1, 2, 3]
    finally:
        restarted.dispose()


def test_revision_lifecycle_is_persisted_scoped_and_immutable(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, select, update
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.orm import Session

    from experimentlift.db.models import AuditEvent, ExperimentRevision, Variant

    url, engine, workspace_id, other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        created = client.post(path, headers=_auth("owner"), json=_body())
        assert created.status_code == 201, created.text
        record = created.json()["data"]
        revision_id = record["id"]
        expected = hashlib.sha256(json.dumps(record["configuration"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        assert record["configuration_hash"] == expected
        assert record["state"] == "draft" and record["number"] == 1
        assert client.post(path, headers=_auth("member"), json=_body()).status_code == 403
        assert client.get(f"{path}/{revision_id}", headers=_auth("member")).status_code == 200
        foreign = path.replace(str(workspace_id), str(other_workspace))
        assert client.get(f"{foreign}/{revision_id}", headers=_auth("other")).status_code == 404
        assert client.post(f"{path}/{revision_id}/close", headers=_auth("owner")).status_code == 409
        active = client.post(f"{path}/{revision_id}/activate", headers=_auth("owner"))
        assert active.status_code == 200 and active.json()["data"]["state"] == "active"
        assert client.post(f"{path}/{revision_id}/activate", headers=_auth("owner")).status_code == 409

        with Session(engine) as session:
            row = session.scalar(select(ExperimentRevision).where(ExperimentRevision.id == UUID(revision_id)))
            assert row.configuration_hash == expected
            variants = session.scalars(select(Variant).where(Variant.revision_id == UUID(revision_id))).all()
            assert {variant.arm for variant in variants} == {"control", "treatment"}
            assert sum(variant.allocation for variant in variants) == 1
            with pytest.raises(DBAPIError):
                session.execute(update(ExperimentRevision).where(ExperimentRevision.id == UUID(revision_id)).values(configuration={}))
                session.commit()
            session.rollback()

        closed = client.post(f"{path}/{revision_id}/close", headers=_auth("owner"))
        assert closed.status_code == 200 and closed.json()["data"]["state"] == "closed"
        assert client.post(f"{path}/{revision_id}/close", headers=_auth("owner")).status_code == 409

    restarted = create_engine(url)
    try:
        with TestClient(_app(restarted)) as client:
            read = client.get(f"{path}/{revision_id}", headers=_auth("member"))
            assert read.status_code == 200 and read.json()["data"]["state"] == "closed"
        with Session(restarted) as session:
            actions = session.scalars(select(AuditEvent.action).where(
                AuditEvent.experiment_id == UUID(experiment_id),
            ).order_by(AuditEvent.occurred_at)).all()
            assert actions == ["revision.created", "revision.activated", "revision.closed"]
    finally:
        restarted.dispose()


def test_ai_demo_generation_approval_restart_and_workspace_isolation(seeded_database):
    import hashlib
    import json

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, func, select, update
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.orm import Session

    from experimentlift.db.models import AiDecision, AiGeneration, AnalysisRun, AuditEvent

    url, engine, workspace_id, other_workspace = seeded_database
    body = {"idempotency_key": "synthetic-ai-1", "brief": {
        "campaign_goal": "Improve signups", "audience": "Returning visitors",
        "constraints": ["No discount claims"]}}
    with TestClient(_ai_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations"
        response = client.post(path, headers=_auth("owner"), json=body)
        assert response.status_code == 200, response.text
        proposal = response.json()["data"]
        assert proposal["status"] == "pending_review"
        assert proposal["source"] == proposal["output"]["source"] == "SYNTHETIC"
        canonical = json.dumps(proposal["output"], sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False)
        assert proposal["output_hash"] == hashlib.sha256(canonical.encode()).hexdigest()
        assert client.post(path, headers=_auth("owner"), json=body).json()["data"] == proposal
        assert client.post(path, headers=_auth("owner"), json={**body, "brief": {
            **body["brief"], "campaign_goal": "Different goal"}}).status_code == 409
        assert client.post(path, headers=_auth("member"), json=body).status_code == 403
        assert client.get(path.replace(str(workspace_id), str(other_workspace)),
                          headers=_auth("other")).status_code == 404
        item = f"{path}/{proposal['id']}"
        assert client.get(item, headers=_auth("member")).json()["data"] == proposal
        assert client.post(f"{item}/decision", headers=_auth("member"),
                           json={"decision": "approved"}).status_code == 403
        approved = client.post(f"{item}/decision", headers=_auth("owner"),
                               json={"decision": "approved"})
        assert approved.status_code == 200, approved.text
        assert approved.json()["data"]["decision"]["actor"] == "owner"
        assert client.post(f"{item}/decision", headers=_auth("owner"),
                           json={"decision": "rejected"}).status_code == 409
    restarted = create_engine(url)
    try:
        with TestClient(_ai_app(restarted)) as client:
            record = client.get(item, headers=_auth("member"))
            assert record.status_code == 200
            assert record.json()["data"]["status"] == "approved"
            assert len(client.get(path, headers=_auth("member")).json()["data"]) == 1
        with Session(restarted) as session:
            assert session.scalar(select(func.count()).select_from(AiGeneration)) == 1
            assert session.scalar(select(func.count()).select_from(AiDecision)) == 1
            assert session.scalar(select(func.count()).select_from(AnalysisRun)) == 0
            assert session.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.action == "ai.generated")) == 1
            assert session.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.action == "ai.decision")) == 1
        with pytest.raises(DBAPIError):
            with Session(restarted) as session:
                session.execute(update(AiGeneration).where(AiGeneration.id == UUID(proposal["id"]))
                                .values(output={"tampered": True}))
                session.commit()
    finally:
        restarted.dispose()


def test_ai_demo_concurrent_replay_calls_provider_once_and_failure_is_isolated(seeded_database):
    import asyncio
    from threading import Barrier, Lock

    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from experimentlift.ai.demo import DemoProvider
    from experimentlift.db.models import AiGeneration, AiGenerationRequest, AnalysisRun

    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_ai_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
    path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations"
    body = {"idempotency_key": "concurrent-ai", "brief": {
        "campaign_goal": "Improve signups", "audience": "Returning visitors"}}

    class SlowProvider(DemoProvider):
        def __init__(self):
            self.calls, self.lock = 0, Lock()

        async def generate(self, brief):
            with self.lock:
                self.calls += 1
            await asyncio.sleep(.15)
            return await super().generate(brief)

    provider = SlowProvider()
    barrier = Barrier(2)

    def create():
        barrier.wait()
        with TestClient(_ai_app(engine, provider)) as client:
            return client.post(path, headers=_auth("owner"), json=body).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _index: create(), range(2)))
    assert 200 in statuses and set(statuses).issubset({200, 409})
    assert provider.calls == 1
    with TestClient(_ai_app(engine)) as client:
        assert client.post(path, headers=_auth("owner"), json=body).status_code == 200

    class BadProvider(DemoProvider):
        async def generate(self, _brief):
            return {"untrusted": "malformed"}

    with TestClient(_ai_app(engine, BadProvider())) as client:
        failed = client.post(path, headers=_auth("owner"), json={**body,
            "idempotency_key": "malformed-ai"})
        assert failed.status_code == 503
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AiGeneration)) == 1
        assert session.scalar(select(func.count()).select_from(AnalysisRun)) == 0
        assert session.scalar(select(func.count()).select_from(AiGenerationRequest).where(
            AiGenerationRequest.status == "failed")) == 1


def test_ai_stale_reservation_is_reclaimed_without_duplicate_proposals(seeded_database):
    from datetime import UTC, datetime, timedelta

    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from experimentlift.ai.contracts import Brief
    from experimentlift.ai.demo import DemoProvider
    from experimentlift.ai.service import AiConflict
    from experimentlift.db.ai_repository import SqlAiRepository
    from experimentlift.db.models import AiGeneration, AiGenerationRequest
    from experimentlift.report_digest import report_hash

    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_ai_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
    path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations"
    request = {"idempotency_key": "expired-request", "brief": {
        "campaign_goal": "Improve signups", "audience": "Returning visitors"}}
    brief = Brief.model_validate(request["brief"])
    old_id = uuid4()
    with Session(engine) as session:
        session.add(AiGenerationRequest(id=old_id, workspace_id=workspace_id,
            experiment_id=experiment_id, idempotency_key=request["idempotency_key"],
            input_hash=report_hash(brief.model_dump(mode="json")), status="pending",
            lease_expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        session.commit()
    with TestClient(_ai_app(engine)) as client:
        assert client.post(path, headers=_auth("owner"), json={**request, "brief": {
            **request["brief"], "campaign_goal": "Different"}}).status_code == 409
        response = client.post(path, headers=_auth("owner"), json=request)
        assert response.status_code == 200, response.text
        proposal_id = UUID(response.json()["data"]["id"])
        assert client.post(path, headers=_auth("owner"), json=request).json()["data"]["id"] == str(proposal_id)
    with Session(engine) as session:
        row = session.scalar(select(AiGenerationRequest).where(
            AiGenerationRequest.workspace_id == workspace_id,
            AiGenerationRequest.idempotency_key == request["idempotency_key"]))
        assert row.id != old_id and row.status == "complete"
        assert session.get(AiGeneration, proposal_id) is not None
    import asyncio

    old_output = asyncio.run(DemoProvider().generate(brief))
    with Session(engine) as session:
        with pytest.raises(AiConflict):
            SqlAiRepository(session).complete(workspace_id, experiment_id, old_id,
                "owner", brief, old_output, {"input_hash": report_hash(brief.model_dump(mode="json"))})
        session.rollback()
        SqlAiRepository(session).fail(old_id)
    with Session(engine) as session:
        row = session.scalar(select(AiGenerationRequest).where(
            AiGenerationRequest.workspace_id == workspace_id,
            AiGenerationRequest.idempotency_key == request["idempotency_key"]))
        assert row.status == "complete"
        assert session.scalar(select(AiGeneration).where(
            AiGeneration.request_id == row.id)).id == proposal_id


def test_concurrent_revision_numbers_and_single_active_revision(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import ExperimentRevision

    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
    path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"

    def create():
        with TestClient(_app(engine)) as client:
            response = client.post(path, headers=_auth("owner"), json=_body())
            assert response.status_code == 201, response.text
            return response.json()["data"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _index: create(), range(2)))
    assert {first["number"], second["number"]} == {1, 2}
    with TestClient(_app(engine)) as client:
        first_path, second_path = f"{path}/{first['id']}", f"{path}/{second['id']}"
        assert client.post(f"{first_path}/activate", headers=_auth("owner")).status_code == 200
        assert client.post(f"{second_path}/activate", headers=_auth("owner")).status_code == 409
        assert client.post(f"{first_path}/close", headers=_auth("owner")).status_code == 200
        assert client.post(f"{second_path}/activate", headers=_auth("owner")).status_code == 200
    with Session(engine) as session:
        assert len(session.scalars(select(ExperimentRevision).where(ExperimentRevision.experiment_id == UUID(experiment_id))).all()) == 2


def test_assignment_is_deterministic_durable_scoped_and_active_only(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import Session

    from experimentlift.assignment import derive_assignment_key
    from experimentlift.db.models import Assignment

    url, engine, workspace_id, other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        revision = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]
        revision_id = revision["id"]
        path = f"{revisions}/{revision_id}/assignments"
        payload = {"participant_id": "synthetic-participant-1"}
        assert client.post(path, headers=_auth("owner"), json=payload).status_code == 409
        assert client.post(f"{revisions}/{revision_id}/activate", headers=_auth("owner")).status_code == 200
        assert client.post(path, headers=_auth("member"), json=payload).status_code == 403
        foreign = path.replace(str(workspace_id), str(other_workspace))
        assert client.post(foreign, headers=_auth("other"), json=payload).status_code == 404
        first = client.post(path, headers=_auth("owner"), json=payload)
        assert first.status_code == 200, first.text
        assigned = first.json()["data"]
        assert (datetime.fromisoformat(revision["configuration"]["started_at"])
                <= datetime.fromisoformat(assigned["assigned_at"])
                <= datetime.fromisoformat(revision["configuration"]["ends_at"]))
        scoped_key = derive_assignment_key(b"test-only-secret", workspace_id, UUID(experiment_id))
        digest = hmac.new(scoped_key, b"synthetic:1:synthetic-participant-1", hashlib.sha256).digest()
        expected = "control" if int.from_bytes(digest[:8], "big") / 2**64 < 0.5 else "treatment"
        assert assigned["variant"] == expected
        assert client.post(path, headers=_auth("owner"), json=payload).json()["data"] == assigned
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(Assignment)) == 1
        assert client.post(f"{revisions}/{revision_id}/close", headers=_auth("owner")).status_code == 200
        assert client.post(path, headers=_auth("owner"), json=payload).json()["data"] == assigned
        assert client.post(path, headers=_auth("owner"), json={"participant_id": "synthetic-new"}).status_code == 409
    restarted = create_engine(url)
    try:
        with Session(restarted) as session:
            row = session.scalar(select(Assignment).where(Assignment.id == UUID(assigned["id"])))
            assert row is not None and row.assignment_id == assigned["assignment_id"]
    finally:
        restarted.dispose()


def test_concurrent_assignment_replay_has_one_persisted_row(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import Assignment

    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        revision_id = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]["id"]
        assert client.post(f"{revisions}/{revision_id}/activate", headers=_auth("owner")).status_code == 200
    path = f"{revisions}/{revision_id}/assignments"

    def assign_once():
        with TestClient(_app(engine)) as client:
            response = client.post(path, headers=_auth("owner"), json={"participant_id": "synthetic-race"})
            assert response.status_code == 200, response.text
            return response.json()["data"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _index: assign_once(), range(2)))
    assert first == second
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Assignment)) == 1


def test_event_and_exposure_ingestion_replay_provenance_and_restart(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import Event, Exposure

    url, engine, workspace_id, other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        revision_id = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]["id"]
        assert client.post(f"{revisions}/{revision_id}/activate", headers=_auth("owner")).status_code == 200
        assignment = client.post(f"{revisions}/{revision_id}/assignments", headers=_auth("owner"),
                                 json={"participant_id": "synthetic-ingest"}).json()["data"]
        base = f"{revisions}/{revision_id}"
        event = {"assignment_id": assignment["id"], "idempotency_key": "synthetic-key",
                 "status": "converted", "source": "synthetic",
                 "occurred_at": assignment["assigned_at"]}
        exposure = {"assignment_id": assignment["id"], "exposure_id": "synthetic-view",
                    "occurred_at": assignment["assigned_at"]}
        for path, body in ((f"{base}/events", event), (f"{base}/exposures", exposure)):
            first = client.post(path, headers=_auth("owner"), json=body)
            assert first.status_code == 200, first.text
            assert client.post(path, headers=_auth("owner"), json=body).json()["data"] == first.json()["data"]
            assert client.post(path, headers=_auth("member"), json=body).status_code == 403
            foreign = path.replace(str(workspace_id), str(other_workspace))
            assert client.post(foreign, headers=_auth("other"), json=body).status_code == 404
        assert client.post(f"{base}/events", headers=_auth("owner"),
                           json={**event, "status": "not_converted"}).status_code == 409
        assert client.post(f"{base}/events", headers=_auth("owner"),
                           json={**event, "idempotency_key": "different", "status": "not_converted"}).status_code == 409
        second = client.post(f"{base}/assignments", headers=_auth("owner"),
                             json={"participant_id": "synthetic-other"}).json()["data"]
        assert client.post(f"{base}/exposures", headers=_auth("owner"),
                           json={**exposure, "assignment_id": second["id"]}).status_code == 409
        assert client.post(f"{base}/events", headers=_auth("owner"),
                           json={**event, "assignment_id": str(uuid4())}).status_code == 404
        assert client.post(f"{base}/exposures", headers=_auth("owner"),
                           json={**exposure, "assignment_id": str(uuid4())}).status_code == 404
        assert client.post(f"{base}/close", headers=_auth("owner")).status_code == 200
        assert client.post(f"{base}/events", headers=_auth("owner"), json=event).status_code == 200
        assert client.post(f"{base}/exposures", headers=_auth("owner"), json=exposure).status_code == 200
        assert client.post(f"{base}/events", headers=_auth("owner"),
                           json={**event, "idempotency_key": "new"}).status_code == 409
        assert client.post(f"{base}/exposures", headers=_auth("owner"),
                           json={**exposure, "exposure_id": "new"}).status_code == 409
    restarted = create_engine(url)
    try:
        with Session(restarted) as session:
            assert session.scalar(select(func.count()).select_from(Event)) == 1
            assert session.scalar(select(func.count()).select_from(Exposure)) == 1
    finally:
        restarted.dispose()


@pytest.mark.parametrize("kind", ["events", "exposures"])
def test_concurrent_ingestion_replay_is_single_row(seeded_database, kind):
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import Event, Exposure

    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        revision_id = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]["id"]
        assert client.post(f"{revisions}/{revision_id}/activate", headers=_auth("owner")).status_code == 200
        assignment = client.post(f"{revisions}/{revision_id}/assignments", headers=_auth("owner"),
                                 json={"participant_id": "synthetic-race-event"}).json()["data"]
    path = f"{revisions}/{revision_id}/{kind}"
    body = {"assignment_id": assignment["id"], "occurred_at": assignment["assigned_at"]}
    if kind == "events":
        body.update(idempotency_key="synthetic-race-key", status="converted", source="synthetic")
    else:
        body.update(exposure_id="synthetic-race-exposure")

    def once():
        with TestClient(_app(engine)) as client:
            response = client.post(path, headers=_auth("owner"), json=body)
            assert response.status_code == 200, response.text
            return response.json()["data"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _index: once(), range(2)))
    assert first == second
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Event if kind == "events" else Exposure)) == 1


def test_concurrent_conflicting_outcomes_have_one_winner(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import Event

    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        revision_id = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]["id"]
        assert client.post(f"{revisions}/{revision_id}/activate", headers=_auth("owner")).status_code == 200
        assignment = client.post(f"{revisions}/{revision_id}/assignments", headers=_auth("owner"),
                                 json={"participant_id": "synthetic-conflict-race"}).json()["data"]
    path = f"{revisions}/{revision_id}/events"

    def write(status):
        body = {"assignment_id": assignment["id"], "idempotency_key": f"race-{status}",
                "status": status, "source": "synthetic", "occurred_at": assignment["assigned_at"]}
        with TestClient(_app(engine)) as client:
            return client.post(path, headers=_auth("owner"), json=body).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(write, ("converted", "not_converted")))
    assert sorted(codes) == [200, 409]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 1


def test_analysis_run_reconstructs_stored_evidence_and_survives_restart(seeded_database):
    import hashlib
    import json
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import AnalysisRun, AuditEvent

    url, engine, workspace_id, other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        created = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]
        revision_id = created["id"]
        base = f"{revisions}/{revision_id}"
        analyses = f"{base}/analyses"
        assert client.post(analyses, headers=_auth("owner"),
                           json={"data_source": "SYNTHETIC"}).status_code == 409
        assert client.post(f"{base}/activate", headers=_auth("owner")).status_code == 200
        assignment = client.post(f"{base}/assignments", headers=_auth("owner"),
                                 json={"participant_id": "synthetic-report-person"}).json()["data"]
        assert client.post(f"{base}/events", headers=_auth("owner"), json={
            "assignment_id": assignment["id"], "idempotency_key": "synthetic-report-outcome",
            "status": "converted", "source": "synthetic",
            "occurred_at": assignment["assigned_at"],
        }).status_code == 200
        assert client.post(f"{base}/exposures", headers=_auth("owner"), json={
            "assignment_id": assignment["id"], "exposure_id": "synthetic-report-view",
            "occurred_at": assignment["assigned_at"],
        }).status_code == 200
        response = client.post(analyses, headers=_auth("owner"), json={"data_source": "SYNTHETIC"})
        assert response.status_code == 201, response.text
        run = response.json()["data"]
        canonical = json.dumps(run["result"], sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False)
        expected_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        assert run["report_hash"] == expected_hash
        assert run["run_number"] == 1 and run["data_source"] == "SYNTHETIC"
        assert run["result"]["configuration_hash"] == created["configuration_hash"]
        assert run["result"]["report_version"] == run["report_version"]
        assert run["result"]["data_source"] == "SYNTHETIC"
        arms = run["result"]["arms"]
        assert sum(arm["assigned"] for arm in arms.values()) == 1
        assert sum(arm["conversions"] for arm in arms.values()) == 1
        assert sum(arm["exposed"] for arm in arms.values()) == 1
        assert client.get(f"{analyses}/{run['id']}", headers=_auth("member")).json()["data"] == run
        assert client.post(analyses, headers=_auth("member"),
                           json={"data_source": "SYNTHETIC"}).status_code == 403
        assert client.get(analyses.replace(str(workspace_id), str(other_workspace)),
                          headers=_auth("other")).status_code == 404
        assert client.get(f"{analyses}/{uuid4()}", headers=_auth("owner")).status_code == 404
    restarted = create_engine(url)
    try:
        with TestClient(_app(restarted)) as client:
            history = client.get(analyses, headers=_auth("member"))
            assert history.status_code == 200 and history.json()["data"] == [run]
            second = client.post(analyses, headers=_auth("owner"),
                                 json={"data_source": "OBSERVED"})
            assert second.status_code == 201 and second.json()["data"]["run_number"] == 2
            assert second.json()["data"]["result"]["data_source"] == "OBSERVED"
        with Session(restarted) as session:
            assert session.scalar(select(func.count()).select_from(AnalysisRun)) == 2
            assert session.get(AnalysisRun, run["id"]).report_hash == expected_hash
            assert session.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.action == "analysis.created")) == 2
    finally:
        restarted.dispose()


def test_concurrent_analysis_runs_allocate_unique_numbers(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import AnalysisRun

    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        revision_id = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]["id"]
        assert client.post(f"{revisions}/{revision_id}/activate", headers=_auth("owner")).status_code == 200
    analyses = f"{revisions}/{revision_id}/analyses"

    def create():
        with TestClient(_app(engine)) as client:
            response = client.post(analyses, headers=_auth("owner"),
                                   json={"data_source": "SYNTHETIC"})
            assert response.status_code == 201, response.text
            return response.json()["data"]["run_number"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(lambda _index: create(), range(2))) == {1, 2}
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AnalysisRun)) == 2


def test_complete_two_arm_synthetic_api_to_database_decision(seeded_database):
    """Exercise every API stage and compare the final decision to direct counts."""
    import time

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import Session

    from experimentlift.assignment import choose_variant, derive_assignment_key
    from experimentlift.db.models import AnalysisRun

    url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_app(engine)) as client:
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        window = _body()
        ends_at = datetime.now(UTC) + timedelta(seconds=15)
        window["ends_at"] = ends_at.isoformat()
        created = client.post(revisions, headers=_auth("owner"), json=window)
        assert created.status_code == 201, created.text
        revision = created.json()["data"]
        base = f"{revisions}/{revision['id']}"
        assert client.post(f"{base}/activate", headers=_auth("owner")).status_code == 200

        salt = derive_assignment_key(b"test-only-secret", workspace_id, UUID(experiment_id))
        participants = {}
        for index in range(100):
            participant = f"synthetic-complete-{index}"
            arm = choose_variant(salt, "synthetic", 1, participant,
                                 {"control": 0.5, "treatment": 0.5})
            participants.setdefault(arm, participant)
            if len(participants) == 2:
                break
        assert set(participants) == {"control", "treatment"}

        for arm, participant in participants.items():
            assigned = client.post(f"{base}/assignments", headers=_auth("owner"),
                                   json={"participant_id": participant})
            assert assigned.status_code == 200, assigned.text
            assignment = assigned.json()["data"]
            assert assignment["variant"] == arm
            status = "converted" if arm == "treatment" else "not_converted"
            outcome = client.post(f"{base}/events", headers=_auth("owner"), json={
                "assignment_id": assignment["id"], "idempotency_key": f"outcome-{arm}",
                "status": status, "source": "synthetic-e2e",
                "occurred_at": assignment["assigned_at"],
            })
            assert outcome.status_code == 200, outcome.text
            exposure = client.post(f"{base}/exposures", headers=_auth("owner"), json={
                "assignment_id": assignment["id"], "exposure_id": f"view-{arm}",
                "occurred_at": assignment["assigned_at"],
            })
            assert exposure.status_code == 200, exposure.text

        assert client.post(f"{base}/close", headers=_auth("owner")).status_code == 200
        time.sleep(max(0, (ends_at - datetime.now(UTC)).total_seconds() + 0.3))
        analyses = f"{base}/analyses"
        response = client.post(analyses, headers=_auth("owner"),
                               json={"data_source": "SYNTHETIC"})
        assert response.status_code == 201, response.text
        run = response.json()["data"]
        report = run["result"]
        assert report["status"] == "COMPLETE" and report["validity"] == "VALID"
        assert report["data_source"] == "SYNTHETIC"
        assert report["configuration_hash"] == revision["configuration_hash"]
        assert report["report_version"] == run["report_version"]
        assert report["arms"]["control"]["assigned"] == 1
        assert report["arms"]["treatment"]["assigned"] == 1
        assert report["arms"]["control"]["conversions"] == 0
        assert report["arms"]["treatment"]["conversions"] == 1
        assert report["arms"]["control"]["exposed"] == 1
        assert report["arms"]["treatment"]["exposed"] == 1
        assert report["risk_difference"] == 1.0
        assert report["primary_test"]["method"] == "fisher_exact"
        assert report["primary_test"]["p_value"] == 1.0
        assert report["verdict"] == "inconclusive"
        assert not report["critical_issues"]
        assert all(participant not in json.dumps(report)
                   for participant in participants.values())

    restarted = create_engine(url)
    try:
        with TestClient(_app(restarted)) as client:
            assert client.get(f"{analyses}/{run['id']}",
                              headers=_auth("member")).json()["data"] == run
            assert client.get(analyses, headers=_auth("member")).json()["data"] == [run]
        with Session(restarted) as session:
            assert session.scalar(select(func.count()).select_from(AnalysisRun)) == 1
    finally:
        restarted.dispose()


def test_m5_planning_and_history_pages_survive_restart(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine

    url, engine, workspace_id, other_workspace = seeded_database
    planning = f"/v1/workspaces/{workspace_id}/sample-size-plans"
    plan = {"baseline_conversion": .1, "treatment_conversion": .13, "power": .8}
    with TestClient(_app(engine)) as client:
        assert client.post(planning, json=plan).status_code == 401
        for subject in ("owner", "member"):
            response = client.post(planning, headers=_auth(subject), json=plan)
            assert response.status_code == 200, response.text
            assert response.json()["data"]["sample_size_per_arm"] == 1774
        assert client.post(planning.replace(str(workspace_id), str(other_workspace)),
                           headers=_auth("owner"), json=plan).status_code == 404
        experiment_id = _create_experiment(client, workspace_id)
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        revision = client.post(revisions, headers=_auth("owner"), json=_body()).json()["data"]
        base = f"{revisions}/{revision['id']}"
        assert client.post(f"{base}/activate", headers=_auth("owner")).status_code == 200
        analyses = f"{base}/analyses"
        runs = [client.post(analyses, headers=_auth("owner"),
                            json={"data_source": "SYNTHETIC"}).json()["data"] for _ in range(3)]
        first = client.get(analyses, params={"limit": 2}, headers=_auth("member"))
        assert first.json()["data"] == runs[:2]
        assert first.json()["pagination"]["next_cursor"] == 2
        assert client.get(analyses.replace(str(workspace_id), str(other_workspace)),
                          headers=_auth("owner")).status_code == 404
        assert client.get(analyses.replace(revision["id"], str(uuid4())),
                          headers=_auth("owner")).status_code == 404
    restarted = create_engine(url)
    try:
        with TestClient(_app(restarted)) as client:
            second = client.get(analyses, params={"limit": 2, "cursor": 2}, headers=_auth("member"))
            assert second.json()["data"] == runs[2:]
            assert second.json()["pagination"]["next_cursor"] is None
            assert client.get(analyses, params={"cursor": 999}, headers=_auth("member")).json()["data"] == []
            assert client.get(f"{analyses}/{runs[0]['id']}", headers=_auth("member")).json()["data"] == runs[0]
    finally:
        restarted.dispose()
