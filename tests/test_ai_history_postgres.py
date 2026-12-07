"""Synthetic AI history bounds and query measurements on PostgreSQL 16."""

import asyncio
import json
import math
import os
import platform
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, insert, select, text
from sqlalchemy.orm import Session

from experimentlift.ai.contracts import Brief
from experimentlift.ai.demo import DemoProvider
from experimentlift.db.ai_repository import SqlAiRepository
from experimentlift.db.models import AiDecision, AiGeneration, AiGenerationRequest, User
from experimentlift.report_digest import report_hash
from test_api_revision_postgres import _ai_app, _auth, _create_experiment, seeded_database

pytestmark = pytest.mark.skipif(
    not os.environ.get("EXPERIMENTLIFT_TEST_DATABASE_URL"),
    reason="requires disposable PostgreSQL test database",
)


def seed_history(engine, workspace_id, experiment_id, *, count=1000, start=1, corrupt=False):
    brief = Brief(campaign_goal="Synthetic history probe", audience="Synthetic visitors", constraints=[])
    output = asyncio.run(DemoProvider().generate(brief)).model_dump(mode="json")
    material = brief.model_dump(mode="json")
    instant = datetime(2026, 1, 1, tzinfo=UTC)
    ids = [UUID(int=start + index) for index in range(count)]
    requests = [dict(id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
                     idempotency_key=f"synthetic-history-{index}", input_hash=report_hash(material),
                     status="complete", created_at=instant, resolved_at=instant,
                     lease_expires_at=instant + timedelta(minutes=1)) for index in range(count)]
    generations = [dict(id=identifier, workspace_id=workspace_id, experiment_id=experiment_id,
                        request_id=request["id"], brief=material, output=output, provider="demo",
                        model="deterministic-no-network", prompt_version="synthetic-history-probe",
                        schema_version=output["schema_version"], source="SYNTHETIC",
                        input_hash=report_hash(material), output_hash="0" * 64 if corrupt else report_hash(output),
                        prompt_hash=report_hash({"probe": "synthetic"}), created_at=instant)
                   for identifier, request in zip(ids, requests)]
    with Session(engine) as session:
        session.execute(insert(AiGenerationRequest), requests)
        session.execute(insert(AiGeneration), generations)
        actor = session.scalar(select(User.id).where(User.external_subject == "owner"))
        session.execute(insert(AiDecision), [dict(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            generation_id=identifier, actor_user_id=actor, decision="approved", decided_at=instant,
        ) for identifier in ids[::2]])
        session.commit()
    return ids


def test_representative_history_pages_and_constant_query_count(seeded_database, capsys):
    _url, engine, workspace_id, other_workspace = seeded_database
    with TestClient(_ai_app(engine)) as client:
        experiment_id = UUID(_create_experiment(client, workspace_id))
        ids = seed_history(engine, workspace_id, experiment_id)
        response = client.post(f"/v1/workspaces/{other_workspace}/experiments", headers=_auth("other"),
                               json={"experiment_key": "foreign-synthetic"})
        assert response.status_code == 201, response.text
        foreign_experiment = UUID(response.json()["data"]["id"])
        foreign_ids = seed_history(engine, other_workspace, foreign_experiment, count=1, start=2001)
        path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations"
        assert len(client.get(path, headers=_auth("member")).json()["data"]) == 20
        cursor, received = None, []
        while True:
            params = {"limit": 100, **({"cursor": cursor} if cursor else {})}
            response = client.get(path, headers=_auth("member"), params=params)
            assert response.status_code == 200, response.text
            page = response.json()
            assert len(page["data"]) == 100
            received.extend(row["id"] for row in page["data"])
            for row in page["data"]:
                assert row["output_hash"] == report_hash(row["output"])
                assert row["input_hash"] == report_hash(row["brief"])
                if UUID(row["id"]).int % 2:
                    assert row["status"] == "approved" and row["decision"]["actor"] == "owner"
                else:
                    assert row["status"] == "pending_review" and row["decision"] is None
            cursor = page["pagination"]["next_cursor"]
            if cursor is None:
                break
        assert received == [str(identifier) for identifier in ids]
        for unknown in (uuid4(), foreign_ids[0]):
            assert client.get(path, params={"cursor": str(unknown)}, headers=_auth("member")).status_code == 404
        empty = client.get(path, params={"cursor": str(ids[-1])}, headers=_auth("member")).json()
        assert empty["data"] == [] and empty["pagination"]["next_cursor"] is None

    statements = []

    def observe(_connection, _cursor, statement, _parameters, _context, _many):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", observe)
    try:
        with Session(engine) as session:
            repository = SqlAiRepository(session)
            first, next_cursor = repository.list(workspace_id, experiment_id, 100, None)
            assert len(first) == 100 and next_cursor == ids[99]
            assert len(statements) == 1
            statements.clear()
            second, _ = repository.list(workspace_id, experiment_id, 100, next_cursor)
            assert len(second) == 100 and second[0]["id"] == str(ids[100])
            assert len(statements) == 2
            statements.clear()
            # Reproduce the original all-history N+1 shape, without restoring it
            # to production. This records the actual representative query cost.
            began = time.perf_counter()
            rows = session.scalars(select(AiGeneration).where(AiGeneration.experiment_id == experiment_id)).all()
            legacy = [repository._record(row) for row in rows]
            baseline_ms = (time.perf_counter() - began) * 1000
            assert len(legacy) == 1000 and len(statements) == 1501
            timings = []
            for _ in range(20):
                began = time.perf_counter()
                repository.list(workspace_id, experiment_id, 100, None)
                timings.append((time.perf_counter() - began) * 1000)
            ordered = sorted(timings)
            plan = session.execute(text("""EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
                SELECT g.*, d.*, u.external_subject FROM ai_generations g
                LEFT JOIN ai_decisions d ON d.generation_id = g.id
                LEFT JOIN users u ON u.id = d.actor_user_id
                WHERE g.workspace_id = :workspace AND g.experiment_id = :experiment
                ORDER BY g.created_at, g.id LIMIT 101"""),
                {"workspace": workspace_id, "experiment": experiment_id}).scalar_one()
            measurement = {"source": "SYNTHETIC", "rows": 1000, "decisions": 500, "page_size": 100,
                           "samples": len(timings), "python": platform.python_version(),
                           "postgres": session.scalar(text("SHOW server_version")),
                           "platform": platform.platform(), "legacy_all_queries": 1501,
                           "legacy_all_ms": round(baseline_ms, 3), "first_page_queries": 1,
                           "cursor_page_queries": 2,
                           "warm_page_p50_ms": round(ordered[math.ceil(len(ordered) * .5) - 1], 3),
                           "warm_page_p95_ms": round(ordered[math.ceil(len(ordered) * .95) - 1], 3),
                           "plan": plan}
        with capsys.disabled():
            print("M6_AI_HISTORY_MEASUREMENT=" + json.dumps(measurement))
    finally:
        event.remove(engine, "before_cursor_execute", observe)


def test_history_join_retains_persisted_hash_verification(seeded_database):
    _url, engine, workspace_id, _other_workspace = seeded_database
    with TestClient(_ai_app(engine)) as client:
        experiment_id = UUID(_create_experiment(client, workspace_id))
    seed_history(engine, workspace_id, experiment_id, count=1, corrupt=True)
    with Session(engine) as session:
        with pytest.raises(RuntimeError, match="persisted AI proposal hash mismatch"):
            SqlAiRepository(session).list(workspace_id, experiment_id, 20, None)
