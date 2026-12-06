"""Analysis HTTP policy and typed response contracts without PostgreSQL."""

from contextlib import nullcontext
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.service import AnalysisRunRecord
from experimentlift.report_digest import report_hash


class Verifier:
    def subject(self, token):
        if token not in {"owner", "member"}:
            raise AuthenticationError
        return token


class Repository:
    def __init__(self):
        self.workspace_id, self.experiment_id, self.revision_id = uuid4(), uuid4(), uuid4()
        self.runs = {}

    def membership_role(self, subject, workspace_id):
        if workspace_id != self.workspace_id:
            return None
        return {"owner": "owner", "member": "member"}.get(subject)

    def create_analysis(self, workspace_id, experiment_id, revision_id, data_source):
        if (workspace_id, experiment_id, revision_id) != (
            self.workspace_id, self.experiment_id, self.revision_id
        ):
            return None
        result = {"data_source": data_source, "configuration_hash": "a" * 64}
        record = AnalysisRunRecord(
            id=uuid4(), workspace_id=workspace_id, experiment_id=experiment_id,
            revision_id=revision_id, run_number=len(self.runs) + 1,
            report_version="0.2", data_source=data_source,
            result=result, report_hash=report_hash(result),
            created_at=datetime.now(UTC),
        )
        self.runs[record.id] = record
        return record

    def get_analysis(self, workspace_id, experiment_id, revision_id, run_id):
        if (workspace_id, experiment_id, revision_id) != (
            self.workspace_id, self.experiment_id, self.revision_id
        ):
            return None
        return self.runs.get(run_id)

    def list_analyses(self, workspace_id, experiment_id, revision_id, limit, cursor):
        if (workspace_id, experiment_id, revision_id) != (
            self.workspace_id, self.experiment_id, self.revision_id
        ):
            return None
        rows = [run for run in self.runs.values() if run.run_number > (cursor or 0)]
        page = rows[:limit]
        return page, page[-1].run_number if len(rows) > limit else None


def _fixture():
    repo = Repository()
    client = TestClient(create_app(lambda: nullcontext(repo), Verifier()))
    base = (f"/v1/workspaces/{repo.workspace_id}/experiments/{repo.experiment_id}"
            f"/revisions/{repo.revision_id}/analyses")
    return client, repo, base


def _auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def test_owner_creates_versioned_runs_member_reads_history():
    client, _, base = _fixture()
    first = client.post(base, headers=_auth("owner"), json={"data_source": "SYNTHETIC"})
    assert first.status_code == 201, first.text
    record = first.json()["data"]
    assert record["run_number"] == 1 and record["data_source"] == "SYNTHETIC"
    assert record["result"]["data_source"] == "SYNTHETIC"
    second = client.post(base, headers=_auth("owner"), json={"data_source": "OBSERVED"})
    assert second.status_code == 201 and second.json()["data"]["run_number"] == 2
    assert client.get(f"{base}/{record['id']}", headers=_auth("member")).json()["data"] == record
    history = client.get(base, headers=_auth("member"))
    assert history.status_code == 200
    assert [run["run_number"] for run in history.json()["data"]] == [1, 2]
    assert client.post(base, headers=_auth("member"), json={"data_source": "OBSERVED"}).status_code == 403


def test_analysis_auth_scope_and_provenance_validation():
    client, repo, base = _fixture()
    assert client.post(base, json={"data_source": "SYNTHETIC"}).status_code == 401
    assert client.post(base, headers=_auth("owner"), json={"data_source": "unknown"}).status_code == 422
    assert client.post(base, headers=_auth("owner"), json={}).status_code == 422
    assert client.post(base, headers=_auth("owner"), json={"data_source": "OBSERVED", "extra": 1}).status_code == 422
    foreign = base.replace(str(repo.workspace_id), str(uuid4()))
    assert client.post(foreign, headers=_auth("owner"), json={"data_source": "SYNTHETIC"}).status_code == 404
    assert client.get(foreign, headers=_auth("owner")).status_code == 404
    assert client.get(f"{base}/{uuid4()}", headers=_auth("owner")).status_code == 404


def test_analysis_history_is_bounded_and_cursor_paged():
    client, repo, base = _fixture()
    for _ in range(3):
        assert client.post(base, headers=_auth("owner"), json={"data_source": "SYNTHETIC"}).status_code == 201
    first = client.get(base, params={"limit": 2}, headers=_auth("member"))
    assert [run["run_number"] for run in first.json()["data"]] == [1, 2]
    assert first.json()["pagination"]["next_cursor"] == 2
    second = client.get(base, params={"limit": 2, "cursor": 2}, headers=_auth("member"))
    assert [run["run_number"] for run in second.json()["data"]] == [3]
    assert second.json()["pagination"]["next_cursor"] is None
    for query in ({"limit": 0}, {"limit": 101}, {"cursor": 0}, {"cursor": -1}):
        assert client.get(base, params=query, headers=_auth("member")).status_code == 422


def test_sample_plan_is_member_readable_scoped_and_matches_reference():
    client, repo, _ = _fixture()
    path = f"/v1/workspaces/{repo.workspace_id}/sample-size-plans"
    body = {"baseline_conversion": .10, "treatment_conversion": .13, "power": .80, "alpha": .05}
    assert client.post(path, json=body).status_code == 401
    for subject in ("owner", "member"):
        response = client.post(path, headers=_auth(subject), json=body)
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["sample_size_per_arm"] == 1774 and data["total_sample_size"] == 3548
        assert data["inputs"] == body
        assert data["method"] == "two-sided-two-proportion-normal-approximation"
        assert data["version"] == "1.0" and "planning" in data["caveat"].lower()
    assert client.post(path.replace(str(repo.workspace_id), str(uuid4())), headers=_auth("owner"), json=body).status_code == 404
    invalid = [{"treatment_conversion": .10}, {"alpha": 1e-30}, {"power": .1},
               {"baseline_conversion": 0}, {"treatment_conversion": .10000000000001},
               {"extra": 1}, {"power": "NaN"}, {"alpha": "Infinity"}, {"power": True},
               {"baseline_conversion": .5, "treatment_conversion": .500002}]
    for changes in invalid:
        assert client.post(path, headers=_auth("member"), json={**body, **changes}).status_code == 422
