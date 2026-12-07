"""Private Linux Docker/PostgreSQL rehearsal, synthetic fixtures only.

Never starts a listener on port 8000. The accepted M6 wheel is built separately
from its actual Git commit, retained as an image archive, removed and restored.
"""

import argparse
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import UUID, uuid4

import httpx2 as httpx
import jwt
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from m4_oidc_fixture import prepare, RUNTIME
from test_m6_api_measurements import seed_evidence
from experimentlift.db.models import User, Workspace, WorkspaceMembership
from experimentlift.report_digest import report_hash

BASELINE = "61468c56ea8045a54f64afc9c06401c23554ac82"
BASE = "http://127.0.0.1:18080"


def run(*args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def wait(url, status=200):
    for _ in range(100):
        try:
            response = httpx.get(url, timeout=2)
            if response.status_code == status:
                return response
        except httpx.HTTPError:
            pass
        time.sleep(.1)
    raise AssertionError("Private rehearsal endpoint did not become available")


@contextmanager
def container(image, environment):
    arguments = ["docker", "run", "--detach", "--name", "experimentlift-m7-api", "--network", "host",
                 "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                 "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m", "--mount", f"type=bind,src={RUNTIME / 'ca.pem'},dst=/ca.pem,readonly"]
    # Values are injected via environment, never printed or stored in a dotenv.
    for key in environment:
        arguments.extend(["--env", key])
    arguments.extend([image, "python", "-m", "uvicorn", "experimentlift.api.app:create_app_from_env",
                      "--factory", "--host", "127.0.0.1", "--port", "18080", "--no-access-log"])
    run(*arguments, env={**os.environ, **environment}, stdout=subprocess.DEVNULL)
    try:
        yield
    finally:
        run("docker", "rm", "--force", "experimentlift-m7-api", stdout=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--previous-context", type=Path, required=True)
    args = parser.parse_args()
    database = os.environ["EXPERIMENTLIFT_TEST_DATABASE_URL"]
    url = make_url(database)
    if url.database != "experimentlift_test" or url.host not in {"localhost", "127.0.0.1"}:
        raise ValueError("An explicitly disposable loopback experimentlift_test database is required")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    runtime = ROOT / ".m7-runtime"
    runtime.mkdir(exist_ok=True)
    # Baseline context contains only a wheel built from the immutable M6 checkout.
    previous_wheels = list((args.previous_context / "dist").glob("experimentlift-0.1.0-*.whl"))
    assert len(previous_wheels) == 1
    run("docker", "build", "-f", str(ROOT / "deploy/Dockerfile"), "--target", "api",
        "--build-arg", f"BUILD_SHA={BASELINE}", "--build-arg", "VERSION=0.1.0",
        "-t", "experimentlift-api:previous", str(args.previous_context.resolve()))
    previous_id = subprocess.check_output(["docker", "image", "inspect", "experimentlift-api:previous", "--format", "{{.Id}}"], text=True).strip()
    retained = runtime / "previous-image.tar"
    run("docker", "save", "--output", str(retained), "experimentlift-api:previous")
    previous_digest = hashlib.sha256(retained.read_bytes()).hexdigest()
    run("docker", "rmi", "experimentlift-api:previous", stdout=subprocess.DEVNULL)
    # Bootstrap credentials are test administration only. The migration image
    # receives a distinct non-superuser schema-creator identity, not this URL.
    engine = create_engine(database)
    with engine.begin() as connection:
        connection.execute(text("CREATE ROLE experimentlift_migrator LOGIN PASSWORD 'disposable_m7_migration_only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"))
        connection.execute(text("GRANT USAGE, CREATE ON SCHEMA public TO experimentlift_migrator"))
    migration_url = url.set(username="experimentlift_migrator", password="disposable_m7_migration_only").render_as_string(hide_password=False)
    run("docker", "run", "--rm", "--network", "host", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--env", "MIGRATION_DATABASE_URL", "experimentlift-migrate:m7",
        env={**os.environ, "MIGRATION_DATABASE_URL": migration_url})
    with engine.begin() as connection:
        assert connection.scalar(text("SELECT tableowner FROM pg_tables WHERE schemaname='public' AND tablename='experiments'")) == 'experimentlift_migrator'
        assert connection.execute(text("SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname='experimentlift_migrator'")).one() == (False, False, False)
        connection.execute(text("CREATE ROLE experimentlift_runtime LOGIN PASSWORD 'disposable_m7_only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"))
        connection.execute(text("GRANT USAGE ON SCHEMA public TO experimentlift_runtime"))
        connection.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA public TO experimentlift_runtime"))
        connection.execute(text("""GRANT INSERT ON experiments, experiment_revisions, variants, assignments,
            exposures, events, metrics, analysis_runs, ai_generation_requests, ai_generations,
            ai_decisions, audit_events TO experimentlift_runtime"""))
        # SELECT ... FOR SHARE/UPDATE also requires UPDATE privilege on the
        # locked relation; membership locks serialize revocation with requests.
        connection.execute(text("GRANT UPDATE(id) ON workspace_memberships, experiments, assignments, ai_generations TO experimentlift_runtime"))
        connection.execute(text("GRANT UPDATE ON experiment_revisions, ai_generation_requests TO experimentlift_runtime"))
        connection.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO experimentlift_runtime"))
    runtime_url = url.set(username="experimentlift_runtime", password="disposable_m7_only").render_as_string(hide_password=False)
    restricted = create_engine(runtime_url)
    with restricted.connect() as connection:
        assert connection.execute(text("SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user")).one() == (False, False, False)
        assert connection.scalar(text("SELECT has_schema_privilege(current_user,'public','CREATE')")) is False
    prepare()
    issuer_log = (runtime / "issuer.log").open("w")
    issuer = subprocess.Popen([sys.executable, "tests/m4_oidc_fixture.py"], cwd=ROOT, stdout=issuer_log, stderr=issuer_log)
    with httpx.Client(verify=str(RUNTIME / "ca.pem"), timeout=2) as issuer_client:
        for _ in range(100):
            try:
                if issuer_client.get("https://127.0.0.1:8443/jwks").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(.1)
        else:
            issuer.terminate()
            issuer.wait(timeout=10)
            raise AssertionError("Disposable issuer did not become ready")
    environment = {"DATABASE_URL": runtime_url, "EXPERIMENTLIFT_OIDC_ISSUER": "https://127.0.0.1:8443",
                   "EXPERIMENTLIFT_OIDC_AUDIENCE": "experimentlift-test-api",
                   "EXPERIMENTLIFT_OIDC_JWKS_URL": "https://127.0.0.1:8443/jwks", "SSL_CERT_FILE": "/ca.pem",
                   "EXPERIMENTLIFT_ASSIGNMENT_SALT": "disposable-synthetic-m7-salt-not-real-123", "EXPERIMENTLIFT_AI_PROVIDER": "demo"}
    key = load_pem_private_key((RUNTIME / "key.pem").read_bytes(), password=None)
    now = datetime.now(UTC)
    token = jwt.encode({"iss": environment["EXPERIMENTLIFT_OIDC_ISSUER"], "aud": environment["EXPERIMENTLIFT_OIDC_AUDIENCE"],
                        "sub": "synthetic-m7-owner", "iat": now, "exp": now + timedelta(minutes=15)},
                       key, algorithm="RS256", headers={"kid": "disposable-m4"})
    workspace, user = uuid4(), uuid4()
    with Session(engine) as session:
        session.add(Workspace(id=workspace, name="Synthetic deployment rehearsal"))
        session.add(User(id=user, external_subject="synthetic-m7-owner"))
        session.flush()
        session.add(WorkspaceMembership(workspace_id=workspace, user_id=user, role="owner"))
        session.commit()
    try:
        with container("experimentlift-api:m7", environment), httpx.Client(base_url=BASE, headers={"Authorization": "Bearer " + token}, timeout=5) as client:
            assert wait(BASE + "/health/live").json()["version"] == "0.2.0"
            assert wait(BASE + "/health/ready").json()["build_sha"] == sha
            assert client.get(f"/v1/workspaces/{workspace}/experiments", headers={"Authorization": "Bearer invalid"}).status_code == 401
            response = client.post(f"/v1/workspaces/{workspace}/experiments", json={"experiment_key": "synthetic-m7"})
            assert response.status_code == 201, response.text
            experiment = response.json()["data"]["id"]
            proposals = f"/v1/workspaces/{workspace}/experiments/{experiment}/ai-generations"
            response = client.post(proposals, json={"idempotency_key": "synthetic-m7-proposal",
                "brief": {"campaign_goal": "Synthetic checkout experiment", "audience": "Synthetic users"}})
            assert response.status_code == 200, response.text
            proposal = response.json()["data"]
            assert proposal["status"] == "pending_review" and proposal["output"]["source"] == "SYNTHETIC"
            proposal_item = proposals + "/" + proposal["id"]
            response = client.post(proposal_item + "/decision", json={"decision": "approved"})
            assert response.status_code == 200, response.text
            approved = response.json()["data"]
            assert approved["status"] == "approved"
            revisions = f"/v1/workspaces/{workspace}/experiments/{experiment}/revisions"
            response = client.post(revisions, json={"allocation": {"control": .5, "treatment": .5}, "practical_threshold": .01,
                "started_at": (now - timedelta(days=2)).isoformat(), "ends_at": (now - timedelta(days=1)).isoformat()})
            assert response.status_code == 201, response.text
            revision = response.json()["data"]["id"]
            base = f"{revisions}/{revision}"
            assert client.post(base + "/activate").status_code == 200
            assert client.post(base + "/close").status_code == 200
            seed_evidence(engine, workspace, UUID(experiment), UUID(revision))
            response = client.post(base + "/analyses", json={"data_source": "SYNTHETIC"})
            assert response.status_code == 201, response.text
            saved = response.json()["data"]
            item = base + "/analyses/" + saved["id"]
            assert abs(saved["result"]["risk_difference"] - .1) < 1e-12
            assert saved["report_hash"] == report_hash(saved["result"])
            # Readiness detects a real missing relation, while liveness stays live.
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE experiments RENAME TO synthetic_hidden_experiments"))
            try:
                failed = client.get("/health/ready")
                assert failed.status_code == 503 and "postgres" not in failed.text and "password" not in failed.text
                assert client.get("/health/live").status_code == 200
            finally:
                with engine.begin() as connection:
                    connection.execute(text("ALTER TABLE synthetic_hidden_experiments RENAME TO experiments"))
            assert client.get("/health/ready").status_code == 200
            assert client.get(item).json()["data"] == saved
            configuration = json.loads(subprocess.check_output(["docker", "inspect", "experimentlift-m7-api"], text=True))[0]["Config"]
            assert configuration["User"] == "10001:10001"
            assert not any(value.startswith("MIGRATION_DATABASE_URL=") for value in configuration["Env"])
        # Restore the retained real previous image, not the current one relabelled.
        run("docker", "load", "--input", str(retained), stdout=subprocess.DEVNULL)
        restored_id = subprocess.check_output(["docker", "image", "inspect", "experimentlift-api:previous", "--format", "{{.Id}}"], text=True).strip()
        assert restored_id == previous_id
        with container("experimentlift-api:previous", environment), httpx.Client(base_url=BASE, headers={"Authorization": "Bearer " + token}, timeout=5) as client:
            assert wait(BASE + "/openapi.json").json()["info"]["version"] == "0.1.0"
            response = client.get(item)
            assert response.status_code == 200 and response.json()["data"] == saved
            assert client.get(proposal_item).json()["data"] == approved
            with engine.connect() as connection:
                assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0003_ai_generations"
        print(json.dumps({"data_source": "SYNTHETIC", "release_sha": sha, "previous_sha": BASELINE,
            "previous_version": "0.1.0", "previous_archive_sha256": previous_digest, "previous_image_restored": previous_id,
            "migration": "separate", "migration_role": "experimentlift_migrator", "runtime_user": 10001, "schema_loss_recovery": "passed",
            "report_hash_unchanged": saved["report_hash"], "database_downgrade": False}))
    finally:
        issuer.terminate()
        issuer.wait(timeout=10)
        issuer_log.close()
        restricted.dispose()
        engine.dispose()


if __name__ == "__main__":
    main()
