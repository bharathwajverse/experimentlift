"""Assignment HTTP policy and validation without a database."""

from contextlib import nullcontext
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.service import AssignmentRecord
from experimentlift.assignment import derive_assignment_key


class Verifier:
    def subject(self, token):
        if token not in {"owner", "member"}:
            raise AuthenticationError
        return token


class Repository:
    def __init__(self):
        self.workspace_id, self.experiment_id, self.revision_id = uuid4(), uuid4(), uuid4()
        self.records = {}

    def membership_role(self, subject, workspace_id):
        if workspace_id != self.workspace_id:
            return None
        return {"owner": "owner", "member": "member"}.get(subject)

    def assign_participant(self, workspace_id, experiment_id, revision_id, participant_id, salt):
        if (workspace_id, experiment_id, revision_id) != (
            self.workspace_id, self.experiment_id, self.revision_id
        ):
            return None
        if participant_id not in self.records:
            self.records[participant_id] = AssignmentRecord(
                id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
                revision_id=revision_id, variant="control", participant_id=participant_id,
                assignment_id=uuid4().hex, assigned_at=datetime.now(UTC),
            )
        return self.records[participant_id]


def _fixture():
    repository = Repository()
    client = TestClient(create_app(lambda: nullcontext(repository), Verifier(), assignment_salt=b"test-only-secret"))
    path = (f"/v1/workspaces/{repository.workspace_id}/experiments/"
            f"{repository.experiment_id}/revisions/{repository.revision_id}/assignments")
    return client, repository, path


def _auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def test_owner_assignment_is_idempotent_and_member_is_denied():
    client, repository, path = _fixture()
    first = client.post(path, headers=_auth("owner"), json={"participant_id": "synthetic-1"})
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["variant"] == "control" and data["participant_id"] == "synthetic-1"
    assert client.post(path, headers=_auth("owner"), json={"participant_id": "synthetic-1"}).json()["data"] == data
    assert len(repository.records) == 1
    assert client.post(path, headers=_auth("member"), json={"participant_id": "synthetic-2"}).status_code == 403


def test_assignment_auth_scope_and_validation_fail_closed():
    client, repository, path = _fixture()
    assert client.post(path, json={"participant_id": "synthetic-1"}).status_code == 401
    assert client.post(path.replace(str(repository.workspace_id), str(uuid4())),
                       headers=_auth("owner"), json={"participant_id": "synthetic-1"}).status_code == 404
    assert client.post(path.replace(str(repository.revision_id), str(uuid4())),
                       headers=_auth("owner"), json={"participant_id": "synthetic-1"}).status_code == 404
    for body in ({}, {"participant_id": " "}, {"participant_id": "a\u0000b"},
                 {"participant_id": "x", "extra": 1},
                 {"participant_id": "x" * 257}):
        assert client.post(path, headers=_auth("owner"), json=body).status_code == 422
    assert repository.records == {}


def test_assignment_hmac_namespace_is_independent_across_workspaces():
    workspace_a, workspace_b, experiment_id = uuid4(), uuid4(), uuid4()
    secret = b"test-only-secret"
    assert derive_assignment_key(secret, workspace_a, experiment_id) != derive_assignment_key(
        secret, workspace_b, experiment_id,
    )
