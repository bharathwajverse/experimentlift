"""Disposable PostgreSQL-backed API server for M4 browser tests only."""

import os
from contextlib import contextmanager
from uuid import UUID

import uvicorn
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.async_auth import AsyncOidcJwtVerifier
from experimentlift.db.experiment_repository import SqlExperimentRepository
from experimentlift.db.models import Experiment, User, Workspace, WorkspaceMembership


WORKSPACE = UUID("22222222-2222-4222-8222-222222222222")
OTHER = UUID("33333333-3333-4333-8333-333333333333")
STUDY = UUID("11111111-1111-4111-8111-111111111111")


class FixtureVerifier:
    def subject(self, token):
        if token not in {"owner", "member"}:
            raise AuthenticationError
        return token


def main():
    url = os.environ["EXPERIMENTLIFT_TEST_DATABASE_URL"]
    if not url.startswith("postgresql+psycopg://"):
        raise RuntimeError("M4 browser fixture requires disposable PostgreSQL")
    engine = create_engine(url)
    with engine.begin() as connection:
        if connection.scalar(text("select current_setting('server_version_num')::int")) < 160000:
            raise RuntimeError("PostgreSQL 16 required")
        connection.execute(text("TRUNCATE TABLE users, workspaces CASCADE"))
    with Session(engine) as session:
        session.add_all([Workspace(id=WORKSPACE, name="Synthetic workspace"),
                         Workspace(id=OTHER, name="Foreign workspace")])
        session.flush()
        owner = User(id=UUID("44444444-4444-4444-8444-444444444444"), external_subject="owner")
        member = User(id=UUID("55555555-5555-4555-8555-555555555555"), external_subject="member")
        session.add_all([owner, member])
        session.flush()
        session.add_all([WorkspaceMembership(workspace_id=WORKSPACE, user_id=owner.id, role="owner"),
                         WorkspaceMembership(workspace_id=WORKSPACE, user_id=member.id, role="member"),
                         Experiment(id=STUDY, workspace_id=WORKSPACE, experiment_key="seeded-study")])
        session.commit()

    from m5_web_scenarios import seed_m5_scenarios
    seed_m5_scenarios(engine, WORKSPACE)

    @contextmanager
    def repository():
        with Session(engine) as session:
            yield SqlExperimentRepository(session)

    # This flag exists only in the disposable tests/ fixture, never app code.
    issuer = os.environ.get("M4_TEST_OIDC_ISSUER")
    verifier = AsyncOidcJwtVerifier(issuer, "experimentlift-test-api", f"{issuer}/jwks") if issuer else FixtureVerifier()
    uvicorn.run(create_app(repository, verifier), host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
