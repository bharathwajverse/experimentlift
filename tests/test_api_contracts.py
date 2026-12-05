"""HTTP contract tests use a repository fake; PostgreSQL has separate tests."""

from contextlib import nullcontext
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.service import DuplicateExperiment, ExperimentRecord


class FakeVerifier:
    def subject(self, token: str) -> str:
        if token not in {"owner", "member"}:
            raise AuthenticationError
        return token


class FakeRepository:
    def __init__(self, workspace_id):
        self.workspace_id = workspace_id
        self.records = {}
        self.calls = 0

    def membership_role(self, subject, workspace_id):
        self.calls += 1
        if workspace_id != self.workspace_id:
            return None
        return {"owner": "owner", "member": "member"}.get(subject)

    def create_experiment(self, workspace_id, experiment_key):
        self.calls += 1
        if any(record.experiment_key == experiment_key for record in self.records.values()):
            raise DuplicateExperiment
        record = ExperimentRecord(
            id=uuid4(), workspace_id=workspace_id,
            experiment_key=experiment_key, created_at=datetime.now(UTC),
        )
        self.records[record.id] = record
        return record

    def get_experiment(self, workspace_id, experiment_id):
        self.calls += 1
        record = self.records.get(experiment_id)
        return record if record and record.workspace_id == workspace_id else None


def _client():
    workspace_id = uuid4()
    repository = FakeRepository(workspace_id)
    app = create_app(lambda: nullcontext(repository), FakeVerifier())
    return TestClient(app), repository, workspace_id


def _auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def test_authentication_fails_closed_before_repository_access():
    client, repository, workspace_id = _client()
    path = f"/v1/workspaces/{workspace_id}/experiments/{uuid4()}"
    for headers in ({}, _auth("invalid")):
        response = client.get(path, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"
        assert response.json()["data"] is None
    assert repository.calls == 0


def test_unauthenticated_invalid_body_is_denied_before_validation():
    client, repository, workspace_id = _client()
    response = client.post(f"/v1/workspaces/{workspace_id}/experiments", json={"experiment_key": " "})
    assert response.status_code == 401
    assert repository.calls == 0


def test_owner_creates_and_member_reads_without_write_access():
    client, _, workspace_id = _client()
    path = f"/v1/workspaces/{workspace_id}/experiments"
    created = client.post(path, headers=_auth("owner"), json={"experiment_key": "synthetic-demo"})
    assert created.status_code == 201
    assert created.json()["success"] is True
    record = created.json()["data"]
    assert record["experiment_key"] == "synthetic-demo"
    assert record["workspace_id"] == str(workspace_id)
    read = client.get(f"{path}/{record['id']}", headers=_auth("member"))
    assert read.status_code == 200
    assert read.json()["data"] == record
    denied = client.post(path, headers=_auth("member"), json={"experiment_key": "other"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"


def test_foreign_workspace_and_unknown_resource_are_not_exposed():
    client, _, workspace_id = _client()
    foreign = uuid4()
    assert foreign != workspace_id
    foreign_path = f"/v1/workspaces/{foreign}/experiments"
    assert client.post(foreign_path, headers=_auth("owner"), json={"experiment_key": "x"}).status_code == 404
    assert client.get(f"{foreign_path}/{uuid4()}", headers=_auth("owner")).status_code == 404
    own_path = f"/v1/workspaces/{workspace_id}/experiments/{uuid4()}"
    assert client.get(own_path, headers=_auth("owner")).status_code == 404


def test_duplicate_and_invalid_input_have_consistent_errors():
    client, _, workspace_id = _client()
    path = f"/v1/workspaces/{workspace_id}/experiments"
    assert client.post(path, headers=_auth("owner"), json={"experiment_key": "same"}).status_code == 201
    duplicate = client.post(path, headers=_auth("owner"), json={"experiment_key": "same"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"
    for body in ({"experiment_key": "   "}, {"experiment_key": "x", "admin": True}):
        invalid = client.post(path, headers=_auth("owner"), json=body)
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "validation_error"
