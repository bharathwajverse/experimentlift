"""M2 API persistence and tenant-denial checks against disposable PostgreSQL 16."""

import os
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("EXPERIMENTLIFT_TEST_DATABASE_URL"),
    reason="requires disposable PostgreSQL test database",
)


class FakeVerifier:
    """Test-only token mapping; production uses the OIDC verifier."""

    def subject(self, token):
        from experimentlift.api.auth import AuthenticationError

        subjects = {"owner-token": "owner", "member-token": "member", "other-token": "other"}
        if token not in subjects:
            raise AuthenticationError
        return subjects[token]


def _app(engine):
    from experimentlift.api.app import create_app
    from experimentlift.db.experiment_repository import SqlExperimentRepository
    from sqlalchemy.orm import Session

    @contextmanager
    def repository():
        with Session(engine) as session:
            yield SqlExperimentRepository(session)

    return create_app(repository, FakeVerifier())


@pytest.fixture
def seeded_database():
    from sqlalchemy import create_engine, inspect, text
    from sqlalchemy.orm import Session

    from experimentlift.db.models import Base, User, Workspace, WorkspaceMembership

    url = os.environ["EXPERIMENTLIFT_TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg://")
    engine = create_engine(url)
    with engine.begin() as connection:
        assert connection.scalar(text("select current_setting('server_version_num')::int")) >= 160000
        connection.execute(text("TRUNCATE TABLE users, workspaces CASCADE"))
    assert set(Base.metadata.tables).issubset(inspect(engine).get_table_names())

    own_workspace, other_workspace = uuid4(), uuid4()
    with Session(engine) as session:
        session.add_all([
            Workspace(id=own_workspace, name="Synthetic A"),
            Workspace(id=other_workspace, name="Synthetic B"),
        ])
        session.flush()
        users = {subject: uuid4() for subject in ("owner", "member", "other")}
        session.add_all([User(id=user_id, external_subject=subject) for subject, user_id in users.items()])
        session.flush()
        session.add_all([
            WorkspaceMembership(workspace_id=own_workspace, user_id=users["owner"], role="owner"),
            WorkspaceMembership(workspace_id=own_workspace, user_id=users["member"], role="member"),
            WorkspaceMembership(workspace_id=other_workspace, user_id=users["other"], role="owner"),
        ])
        session.commit()
    yield url, engine, own_workspace, other_workspace
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE TABLE users, workspaces CASCADE"))
    engine.dispose()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_persisted_experiment_survives_new_engine_and_enforces_membership(seeded_database):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from experimentlift.db.models import Experiment

    url, engine, own_workspace, other_workspace = seeded_database
    own_path = f"/v1/workspaces/{own_workspace}/experiments"
    with TestClient(_app(engine)) as client:
        assert client.get(f"{own_path}/{uuid4()}").status_code == 401
        created = client.post(own_path, headers=_auth("owner-token"), json={"experiment_key": "synthetic"})
        assert created.status_code == 201, created.text
        experiment_id = created.json()["data"]["id"]
        assert client.post(own_path, headers=_auth("owner-token"), json={"experiment_key": "synthetic"}).status_code == 409
        assert client.post(own_path, headers=_auth("member-token"), json={"experiment_key": "denied"}).status_code == 403
        assert client.get(f"/v1/workspaces/{other_workspace}/experiments/{experiment_id}", headers=_auth("owner-token")).status_code == 404
        assert client.get(f"/v1/workspaces/{other_workspace}/experiments/{experiment_id}", headers=_auth("other-token")).status_code == 404

    restarted_engine = create_engine(url)
    try:
        with TestClient(_app(restarted_engine)) as restarted:
            read = restarted.get(f"{own_path}/{experiment_id}", headers=_auth("member-token"))
            assert read.status_code == 200
            assert read.json()["data"] == created.json()["data"]
        with Session(restarted_engine) as session:
            records = session.scalars(select(Experiment)).all()
            assert len(records) == 1
            assert records[0].workspace_id == own_workspace
    finally:
        restarted_engine.dispose()


def test_membership_revocation_waits_for_authorized_transaction(seeded_database):
    from sqlalchemy import delete, select
    from sqlalchemy.orm import Session

    from experimentlift.db.experiment_repository import SqlExperimentRepository
    from experimentlift.db.models import User, WorkspaceMembership

    _url, engine, own_workspace, _other_workspace = seeded_database
    with Session(engine) as session:
        assert SqlExperimentRepository(session).membership_role("owner", own_workspace) == "owner"

        def revoke():
            with Session(engine) as other:
                membership_id = other.scalar(
                    select(WorkspaceMembership.id)
                    .join(User, WorkspaceMembership.user_id == User.id)
                    .where(User.external_subject == "owner", WorkspaceMembership.workspace_id == own_workspace)
                )
                other.execute(delete(WorkspaceMembership).where(WorkspaceMembership.id == membership_id))
                other.commit()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(revoke)
            try:
                with pytest.raises(FutureTimeout):
                    future.result(timeout=0.25)
            finally:
                session.rollback()
            future.result(timeout=5)
