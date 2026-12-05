"""Event and exposure HTTP contracts without a database."""

from contextlib import nullcontext
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.service import EventRecord, ExposureRecord


class Verifier:
    def subject(self, token):
        if token not in {"owner", "member"}:
            raise AuthenticationError
        return token


class Repository:
    def __init__(self):
        self.workspace_id, self.experiment_id, self.revision_id = uuid4(), uuid4(), uuid4()
        self.assignment_id = uuid4()
        self.events, self.exposures = {}, {}

    def membership_role(self, subject, workspace_id):
        if workspace_id != self.workspace_id:
            return None
        return {"owner": "owner", "member": "member"}.get(subject)

    def record_event(self, workspace_id, experiment_id, revision_id, draft):
        if (workspace_id, experiment_id, revision_id, draft.assignment_id) != (
            self.workspace_id, self.experiment_id, self.revision_id, self.assignment_id
        ):
            return None
        if draft.idempotency_key not in self.events:
            self.events[draft.idempotency_key] = EventRecord(
                uuid4(), workspace_id, experiment_id, revision_id,
                draft.assignment_id, draft.idempotency_key, draft.status,
                draft.source, draft.occurred_at,
            )
        return self.events[draft.idempotency_key]

    def record_exposure(self, workspace_id, experiment_id, revision_id, draft):
        if (workspace_id, experiment_id, revision_id, draft.assignment_id) != (
            self.workspace_id, self.experiment_id, self.revision_id, self.assignment_id
        ):
            return None
        if draft.exposure_id not in self.exposures:
            self.exposures[draft.exposure_id] = ExposureRecord(
                uuid4(), workspace_id, experiment_id, revision_id,
                draft.assignment_id, draft.exposure_id, draft.occurred_at,
            )
        return self.exposures[draft.exposure_id]


def _fixture():
    repo = Repository()
    client = TestClient(create_app(lambda: nullcontext(repo), Verifier()))
    base = (f"/v1/workspaces/{repo.workspace_id}/experiments/{repo.experiment_id}"
            f"/revisions/{repo.revision_id}")
    return client, repo, base


def _auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def _event(assignment_id):
    return {"assignment_id": str(assignment_id), "idempotency_key": "synthetic-event",
            "status": "converted", "source": "synthetic", "occurred_at": datetime.now(UTC).isoformat()}


def _exposure(assignment_id):
    return {"assignment_id": str(assignment_id), "exposure_id": "synthetic-exposure",
            "occurred_at": datetime.now(UTC).isoformat()}


def test_owner_can_record_idempotent_event_and_exposure():
    client, repo, base = _fixture()
    for path, body, records in (
        (f"{base}/events", _event(repo.assignment_id), repo.events),
        (f"{base}/exposures", _exposure(repo.assignment_id), repo.exposures),
    ):
        first = client.post(path, headers=_auth("owner"), json=body)
        assert first.status_code == 200, first.text
        assert client.post(path, headers=_auth("owner"), json=body).json()["data"] == first.json()["data"]
        assert len(records) == 1
        assert client.post(path, headers=_auth("member"), json=body).status_code == 403


def test_ingestion_auth_scope_and_input_validation():
    client, repo, base = _fixture()
    for path, valid in ((f"{base}/events", _event(repo.assignment_id)),
                        (f"{base}/exposures", _exposure(repo.assignment_id))):
        assert client.post(path, json=valid).status_code == 401
        assert client.post(path.replace(str(repo.workspace_id), str(uuid4())),
                           headers=_auth("owner"), json=valid).status_code == 404
        assert client.post(path, headers=_auth("owner"),
                           json={**valid, "assignment_id": str(uuid4())}).status_code == 404
        for invalid in ({**valid, "occurred_at": "2026-01-01T00:00:00"},
                        {**valid, "unexpected": True},
                        {**valid, "assignment_id": "not-a-uuid"}):
            assert client.post(path, headers=_auth("owner"), json=invalid).status_code == 422
    for invalid in ({**_event(repo.assignment_id), "status": "maybe"},
                    {**_event(repo.assignment_id), "idempotency_key": "a\u0000b"},
                    {**_event(repo.assignment_id), "source": " "}):
        assert client.post(f"{base}/events", headers=_auth("owner"), json=invalid).status_code == 422
    assert client.post(f"{base}/exposures", headers=_auth("owner"),
                       json={**_exposure(repo.assignment_id), "exposure_id": "a\u0000b"}).status_code == 422
