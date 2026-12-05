"""Revision lifecycle HTTP contracts, independent of PostgreSQL."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.service import RevisionConflict, RevisionRecord


class FakeVerifier:
    def subject(self, token):
        if token not in {"owner", "member"}:
            raise AuthenticationError
        return token


class FakeRepository:
    def __init__(self, workspace_id, experiment_id):
        self.workspace_id = workspace_id
        self.experiment_id = experiment_id
        self.records = {}

    def membership_role(self, subject, workspace_id):
        if workspace_id != self.workspace_id:
            return None
        return {"owner": "owner", "member": "member"}.get(subject)

    def create_revision(self, workspace_id, experiment_id, draft):
        if workspace_id != self.workspace_id or experiment_id != self.experiment_id:
            return None
        number = len(self.records) + 1
        configuration = {
            "experiment_key": "synthetic", "revision": number,
            "allocation": draft.allocation,
            "practical_threshold": draft.practical_threshold,
            "started_at": draft.started_at.isoformat(),
            "ends_at": draft.ends_at.isoformat(),
            "analysis": draft.analysis.model_dump(mode="json"),
        }
        record = RevisionRecord(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            number=number, state="draft", configuration=configuration,
            configuration_hash="a" * 64, created_at=datetime.now(UTC),
        )
        self.records[record.id] = record
        return record

    def get_revision(self, workspace_id, experiment_id, revision_id):
        if workspace_id != self.workspace_id or experiment_id != self.experiment_id:
            return None
        return self.records.get(revision_id)

    def transition_revision(self, workspace_id, experiment_id, revision_id, target_state):
        from dataclasses import replace

        record = self.get_revision(workspace_id, experiment_id, revision_id)
        if record is None:
            return None
        allowed = {("draft", "active"), ("active", "closed")}
        if (record.state, target_state) not in allowed:
            raise RevisionConflict
        changed = replace(record, state=target_state)
        self.records[revision_id] = changed
        return changed


def _fixture():
    workspace_id, experiment_id = uuid4(), uuid4()
    repository = FakeRepository(workspace_id, experiment_id)
    client = TestClient(create_app(lambda: nullcontext(repository), FakeVerifier()))
    path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"
    return client, repository, path


def _body():
    now = datetime.now(UTC)
    return {
        "allocation": {"control": 0.5, "treatment": 0.5},
        "practical_threshold": 0.01,
        "started_at": (now - timedelta(days=1)).isoformat(),
        "ends_at": (now + timedelta(days=1)).isoformat(),
    }


def _auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def test_owner_creates_drafts_member_reads_and_cannot_write():
    client, _, path = _fixture()
    first = client.post(path, headers=_auth("owner"), json=_body())
    assert first.status_code == 201, first.text
    record = first.json()["data"]
    assert record["number"] == 1 and record["state"] == "draft"
    assert record["configuration"]["allocation"] == {"control": 0.5, "treatment": 0.5}
    assert len(record["configuration_hash"]) == 64
    assert client.post(path, headers=_auth("owner"), json=_body()).json()["data"]["number"] == 2
    assert client.get(f"{path}/{record['id']}", headers=_auth("member")).json()["data"] == record
    assert client.post(path, headers=_auth("member"), json=_body()).status_code == 403
    assert client.post(f"{path}/{record['id']}/activate", headers=_auth("member")).status_code == 403


def test_revision_state_transitions_are_explicit_and_reject_replays():
    client, _, path = _fixture()
    record = client.post(path, headers=_auth("owner"), json=_body()).json()["data"]
    transition = f"{path}/{record['id']}"
    assert client.post(f"{transition}/close", headers=_auth("owner")).status_code == 409
    active = client.post(f"{transition}/activate", headers=_auth("owner"))
    assert active.status_code == 200 and active.json()["data"]["state"] == "active"
    assert client.post(f"{transition}/activate", headers=_auth("owner")).status_code == 409
    closed = client.post(f"{transition}/close", headers=_auth("owner"))
    assert closed.status_code == 200 and closed.json()["data"]["state"] == "closed"
    assert client.post(f"{transition}/close", headers=_auth("owner")).status_code == 409
    assert client.get(transition, headers=_auth("member")).json()["data"]["state"] == "closed"


def test_revision_auth_scope_and_input_fail_closed():
    client, repository, path = _fixture()
    assert client.post(path, json={"allocation": {}}).status_code == 401
    assert repository.records == {}
    assert client.post(path.replace(str(repository.workspace_id), str(uuid4())), headers=_auth("owner"), json=_body()).status_code == 404
    assert client.post(path.replace(str(repository.experiment_id), str(uuid4())), headers=_auth("owner"), json=_body()).status_code == 404
    assert client.get(f"{path}/{uuid4()}", headers=_auth("owner")).status_code == 404
    for invalid in (
        {**_body(), "allocation": {"control": 1.0}},
        {**_body(), "allocation": {"control": 0.6, "treatment": 0.6}},
        {**_body(), "started_at": "2026-01-01T00:00:00"},
        {**_body(), "practical_threshold": -0.01},
        {**_body(), "practical_threshold": "Infinity"},
        {**_body(), "allocation": {"control": 0.33333333333, "treatment": 0.66666666667}},
        {**_body(), "unexpected": True},
    ):
        response = client.post(path, headers=_auth("owner"), json=invalid)
        assert response.status_code == 422, response.text
