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

    def list_analyses(self, workspace_id, experiment_id, revision_id):
        if (workspace_id, experiment_id, revision_id) != (
            self.workspace_id, self.experiment_id, self.revision_id
        ):
            return None
        return list(self.runs.values())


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
