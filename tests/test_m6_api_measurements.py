"""Bounded synthetic measurements of actual API/database report paths."""

import json
import math
import os
import platform
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, insert, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from experimentlift.db.models import Assignment, Event, Exposure, Variant
from experimentlift.report_digest import report_hash
from test_api_revision_postgres import _app, _auth, _body, _create_experiment, seeded_database

pytestmark = pytest.mark.skipif(
    not os.environ.get("EXPERIMENTLIFT_TEST_DATABASE_URL"),
    reason="requires disposable PostgreSQL test database",
)


def percentiles(samples):
    ordered = sorted(samples)
    return {"samples": len(samples), "p50_ms": round(ordered[math.ceil(len(ordered) * .5) - 1], 3),
            "p95_ms": round(ordered[math.ceil(len(ordered) * .95) - 1], 3)}


def seed_evidence(engine, workspace_id, experiment_id, revision_id):
    instant = datetime.now(UTC) - timedelta(hours=36)
    with Session(engine) as session:
        variants = session.scalars(select(Variant).where(Variant.revision_id == revision_id)).all()
        assignments, outcomes, exposures = [], [], []
        for variant in variants:
            for index in range(500):
                identifier = uuid4()
                label = f"synthetic-m6-{variant.arm}-{index}"
                scope = dict(workspace_id=workspace_id, experiment_id=experiment_id, revision_id=revision_id)
                assignments.append(dict(**scope, id=identifier, variant_id=variant.id,
                                        participant_id=label, assignment_id=label, assigned_at=instant))
                outcomes.append(dict(**scope, id=uuid4(), assignment_id=identifier,
                                     idempotency_key=label, source="synthetic-m6-fixture",
                                     status="converted" if index < (100 if variant.arm == "control" else 150)
                                     else "not_converted", occurred_at=instant + timedelta(hours=1)))
                exposures.append(dict(**scope, id=uuid4(), assignment_id=identifier,
                                      exposure_id=label, occurred_at=instant))
        session.execute(insert(Assignment), assignments)
        session.execute(insert(Event), outcomes)
        session.execute(insert(Exposure), exposures)
        session.commit()


def test_real_api_report_cost_bounded_reads_and_failure_recovery(seeded_database, capsys):
    _url, engine, workspace_id, _other_workspace = seeded_database
    statements = []

    def observe(_connection, _cursor, statement, _parameters, _context, _many):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    with TestClient(_app(engine), raise_server_exceptions=False) as client:
        experiment_id = UUID(_create_experiment(client, workspace_id))
        revisions = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
        now = datetime.now(UTC)
        config = {**_body(), "started_at": (now - timedelta(days=2)).isoformat(),
                  "ends_at": (now - timedelta(days=1)).isoformat()}
        response = client.post(revisions, headers=_auth("owner"), json=config)
        assert response.status_code == 201, response.text
        revision_id = UUID(response.json()["data"]["id"])
        base = f"{revisions}/{revision_id}"
        assert client.post(f"{base}/activate", headers=_auth("owner")).status_code == 200
        assert client.post(f"{base}/close", headers=_auth("owner")).status_code == 200
        seed_evidence(engine, workspace_id, experiment_id, revision_id)
        path = f"{base}/analyses"
        posts, post_queries, reads, read_queries = [], [], [], []
        event.listen(engine, "before_cursor_execute", observe)
        try:
            for _ in range(20):
                statements.clear()
                began = time.perf_counter()
                response = client.post(path, headers=_auth("owner"), json={"data_source": "SYNTHETIC"})
                posts.append((time.perf_counter() - began) * 1000)
                assert response.status_code == 201, response.text
                post_queries.append(len(statements))
                run = response.json()["data"]
                report = run["result"]
                assert report["data_source"] == "SYNTHETIC"
                assert report["status"] == "COMPLETE" and report["validity"] == "VALID"
                assert report["arms"]["control"]["assigned"] == report["arms"]["treatment"]["assigned"] == 500
                assert report["arms"]["control"]["conversions"] == 100
                assert report["arms"]["treatment"]["conversions"] == 150
                assert report["risk_difference"] == pytest.approx(.1)
                assert report_hash(report) == run["report_hash"]
            item = f"{path}/{run['id']}"
            for _ in range(20):
                statements.clear()
                began = time.perf_counter()
                response = client.get(item, headers=_auth("member"))
                reads.append((time.perf_counter() - began) * 1000)
                assert response.status_code == 200 and response.json()["data"] == run
                read_queries.append(len(statements))
            assert max(post_queries) <= 10 and set(read_queries) == {3}
            statements.clear()
            began = time.perf_counter()
            with ThreadPoolExecutor(max_workers=4) as pool:
                responses = list(pool.map(lambda _: client.get(item, headers=_auth("member")), range(20)))
            concurrent_ms = (time.perf_counter() - began) * 1000
            assert all(response.status_code == 200 and response.json()["data"] == run for response in responses)
            assert len(statements) == 60
        finally:
            event.remove(engine, "before_cursor_execute", observe)

        failed = []

        def fail_once(_connection, _cursor, statement, _parameters, _context, _many):
            if not failed and statement.lstrip().upper().startswith("SELECT") and "analysis_runs" in statement:
                failed.append(True)
                raise OperationalError("synthetic private database failure", None, Exception("synthetic"))

        event.listen(engine, "before_cursor_execute", fail_once)
        try:
            response = client.get(item, headers=_auth("member"))
            assert response.status_code == 500
            assert "private database" not in response.text and "SELECT" not in response.text
            recovered = client.get(item, headers=_auth("member"))
            assert recovered.status_code == 200 and recovered.json()["data"] == run
        finally:
            event.remove(engine, "before_cursor_execute", fail_once)
        assert failed and engine.pool.checkedout() == 0

    with engine.connect() as connection:
        plans = {}
        for table in ("assignments", "events", "exposures"):
            plans[table] = connection.execute(text(
                f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT * FROM {table} "
                "WHERE workspace_id = :workspace AND experiment_id = :experiment AND revision_id = :revision"
            ), {"workspace": workspace_id, "experiment": experiment_id, "revision": revision_id}).scalar_one()
        measurement = {"source": "SYNTHETIC", "assignments": 1000, "events": 1000, "exposures": 1000,
                       "rates": {"control": .2, "treatment": .3}, "python": platform.python_version(),
                       "postgres": connection.scalar(text("SHOW server_version")), "platform": platform.platform(),
                       "report_post": percentiles(posts), "report_get": percentiles(reads),
                       "report_post_select_counts": sorted(set(post_queries)), "report_get_select_counts": sorted(set(read_queries)),
                       "concurrent_read_workers": 4, "concurrent_reads": 20, "concurrent_batch_ms": round(concurrent_ms, 3),
                       "failed_read_status": 500, "recovered_read_status": 200,
                       "review_targets_ms": {"report_post_p95": 2000, "report_get_p95": 500},
                       "review_targets_met": percentiles(posts)["p95_ms"] < 2000 and percentiles(reads)["p95_ms"] < 500,
                       "plan_scope": "Independent evidence-table filter probes; not complete report transaction plans",
                       "plans": plans}
    with capsys.disabled():
        print("M6_API_MEASUREMENT=" + json.dumps(measurement))
