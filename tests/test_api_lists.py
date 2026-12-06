"""M4 listing HTTP contracts without a database dependency."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.service import ExperimentRecord, RevisionRecord


class Verifier:
    def subject(self, token):
        if token not in {"owner", "member", "other"}:
            raise AuthenticationError
        return token


class Repository:
    def __init__(self):
        self.workspace_id = uuid4()
        self.experiment_id = uuid4()
        now = datetime.now(UTC)
        self.experiments = [ExperimentRecord(uuid4(), self.workspace_id, key, now + timedelta(seconds=i))
                            for i, key in enumerate(("alpha", "beta", "gamma"))]
        self.revisions = [RevisionRecord(uuid4(), self.workspace_id, self.experiment_id, i,
                          "draft", {}, "a" * 64, now) for i in (1, 2)]
        self.calls = 0

    def membership_role(self, subject, workspace_id):
        self.calls += 1
        return {"owner": "owner", "member": "member"}.get(subject) if workspace_id == self.workspace_id else None

    def get_experiment(self, workspace_id, experiment_id):
        self.calls += 1
        return self.experiments[0] if workspace_id == self.workspace_id and experiment_id == self.experiment_id else None

    def list_experiments(self, workspace_id, limit, cursor):
        self.calls += 1
        assert workspace_id == self.workspace_id
        if cursor and cursor not in [record.id for record in self.experiments]:
            return None
        start = next((i + 1 for i, record in enumerate(self.experiments) if record.id == cursor), 0)
        items = self.experiments[start:start + limit]
        next_cursor = items[-1].id if start + limit < len(self.experiments) else None
        return items, next_cursor

    def list_revisions(self, workspace_id, experiment_id, limit, cursor):
        self.calls += 1
        if workspace_id != self.workspace_id or experiment_id != self.experiment_id:
            return None
        rows = [row for row in self.revisions if cursor is None or row.number > cursor]
        page = rows[:limit]
        return page, page[-1].number if len(rows) > limit else None


def _client():
    repository = Repository()
    return TestClient(create_app(lambda: nullcontext(repository), Verifier())), repository


def _auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def test_membership_role_is_scoped_and_requires_authentication():
    client, repo = _client()
    path = f"/v1/workspaces/{repo.workspace_id}/membership"
    assert client.get(path).status_code == 401
    owner = client.get(path, headers=_auth("owner"))
    assert owner.status_code == 200
    assert owner.json()["data"] == {"workspace_id": str(repo.workspace_id), "role": "owner"}
    member = client.get(path, headers=_auth("member"))
    assert member.status_code == 200
    assert member.json()["data"]["role"] == "member"
    assert client.get(path, headers=_auth("other")).status_code == 404
    assert client.get(f"/v1/workspaces/{uuid4()}/membership", headers=_auth("owner")).status_code == 404


def test_experiment_listing_is_bounded_cursor_paged_and_member_readable():
    client, repo = _client()
    path = f"/v1/workspaces/{repo.workspace_id}/experiments"
    first = client.get(path, params={"limit": 2}, headers=_auth("member"))
    assert first.status_code == 200, first.text
    assert [record["experiment_key"] for record in first.json()["data"]] == ["alpha", "beta"]
    cursor = first.json()["pagination"]["next_cursor"]
    assert cursor == str(repo.experiments[1].id)
    second = client.get(path, params={"limit": 2, "cursor": cursor}, headers=_auth("owner"))
    assert [record["experiment_key"] for record in second.json()["data"]] == ["gamma"]
    assert second.json()["pagination"]["next_cursor"] is None
    for limit in (0, 101, -1):
        assert client.get(path, params={"limit": limit}, headers=_auth("owner")).status_code == 422
    assert client.get(path, params={"cursor": str(uuid4())}, headers=_auth("owner")).status_code == 404


def test_revision_listing_is_ordered_scoped_and_denies_unauthenticated():
    client, repo = _client()
    path = f"/v1/workspaces/{repo.workspace_id}/experiments/{repo.experiment_id}/revisions"
    assert client.get(path).status_code == 401
    assert repo.calls == 0
    response = client.get(path, params={"limit": 1}, headers=_auth("member"))
    assert response.status_code == 200, response.text
    assert [revision["number"] for revision in response.json()["data"]] == [1]
    assert response.json()["pagination"]["next_cursor"] == 1
    next_page = client.get(path, params={"limit": 1, "cursor": 1}, headers=_auth("member"))
    assert [revision["number"] for revision in next_page.json()["data"]] == [2]
    assert next_page.json()["pagination"]["next_cursor"] is None
    for limit in (0, 101):
        assert client.get(path, params={"limit": limit}, headers=_auth("member")).status_code == 422
    assert client.get(path.replace(str(repo.experiment_id), str(uuid4())),
                      headers=_auth("owner")).status_code == 404
    assert client.get(path.replace(str(repo.workspace_id), str(uuid4())),
                      headers=_auth("owner")).status_code == 404
    assert client.get(f"/v1/workspaces/{uuid4()}/experiments",
                      headers=_auth("other")).status_code == 404
