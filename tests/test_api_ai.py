"""M3 HTTP policy, replay and failure isolation with a no-network provider."""

from contextlib import nullcontext
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from experimentlift.ai.contracts import Brief
from experimentlift.ai.demo import DemoProvider
from experimentlift.api.app import create_app
from experimentlift.api.auth import AuthenticationError
from experimentlift.api.service import ExperimentRecord


class Verifier:
    def subject(self, token):
        if token not in {"owner", "member", "other"}:
            raise AuthenticationError
        return token


class ScopeRepository:
    def __init__(self, workspace_id, experiment_id):
        self.workspace_id, self.experiment_id = workspace_id, experiment_id

    def membership_role(self, subject, workspace_id):
        if workspace_id == self.workspace_id:
            return {"owner": "owner", "member": "member"}.get(subject)
        return None

    def get_experiment(self, workspace_id, experiment_id):
        if (workspace_id, experiment_id) == (self.workspace_id, self.experiment_id):
            from datetime import UTC, datetime
            return ExperimentRecord(experiment_id, workspace_id, "synthetic", datetime.now(UTC))
        return None


class MemoryAiStore:
    def __init__(self):
        self.claims = {}
        self.records = {}
        self.decisions = {}
        self.failed = set()

    def claim(self, workspace_id, experiment_id, key, input_hash):
        identity = (workspace_id, experiment_id, key)
        if identity in self.claims:
            request_id, original_hash = self.claims[identity]
            if original_hash != input_hash:
                return "conflict", None
            if request_id in self.failed:
                next_id = uuid4()
                self.claims[identity] = (next_id, input_hash)
                return "new", next_id
            record = self.records.get(request_id)
            return ("replay", record) if record else ("pending", None)
        request_id = uuid4()
        self.claims[identity] = (request_id, input_hash)
        return "new", request_id

    def complete(self, workspace_id, experiment_id, request_id, subject, brief, output, metadata):
        record = {"id": str(uuid4()), "workspace_id": str(workspace_id),
                  "experiment_id": str(experiment_id), "status": "pending_review",
                  "brief": brief.model_dump(), "output": output.model_dump(), **metadata}
        self.records[request_id] = record
        return record

    def fail(self, request_id):
        self.failed.add(request_id)

    def get(self, workspace_id, experiment_id, generation_id):
        return next((record for record in self.records.values()
                     if record["workspace_id"] == str(workspace_id)
                     and record["experiment_id"] == str(experiment_id)
                     and record["id"] == str(generation_id)), None)

    def list(self, workspace_id, experiment_id, limit, cursor):
        records = [record for record in self.records.values()
                if record["workspace_id"] == str(workspace_id)
                and record["experiment_id"] == str(experiment_id)]
        start = 0
        if cursor is not None:
            ids = [record["id"] for record in records]
            if str(cursor) not in ids:
                return None
            start = ids.index(str(cursor)) + 1
        page = records[start:start + limit]
        return page, page[-1]["id"] if len(records) > start + limit else None

    def decide(self, workspace_id, experiment_id, generation_id, subject, decision):
        if self.get(workspace_id, experiment_id, generation_id) is None:
            return None
        previous = self.decisions.get(generation_id)
        if previous is not None and previous != decision:
            return "conflict"
        self.decisions[generation_id] = decision
        return {**self.get(workspace_id, experiment_id, generation_id), "status": decision,
                "decision": {"value": decision, "actor": subject}}


class CountingProvider(DemoProvider):
    def __init__(self):
        self.calls = 0
        self.failure = None

    async def generate(self, brief: Brief):
        self.calls += 1
        if self.failure is not None:
            raise self.failure
        return await super().generate(brief)


def fixture():
    workspace_id, experiment_id = uuid4(), uuid4()
    scope = ScopeRepository(workspace_id, experiment_id)
    store = MemoryAiStore()
    provider = CountingProvider()
    app = create_app(lambda: nullcontext(scope), Verifier(), ai_repository_factory=lambda: nullcontext(store),
                     ai_provider=provider)
    path = f"/v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations"
    return TestClient(app), store, provider, path


def auth(subject):
    return {"Authorization": f"Bearer {subject}"}


def body(key="request-1", goal="Improve signups"):
    return {"idempotency_key": key, "brief": {"campaign_goal": goal,
            "audience": "Returning visitors", "constraints": ["No discount claims"]}}


def test_owner_generation_replay_member_read_and_owner_decision():
    client, store, provider, path = fixture()
    first = client.post(path, headers=auth("owner"), json=body())
    assert first.status_code == 200, first.text
    proposal = first.json()["data"]
    assert proposal["status"] == "pending_review"
    assert proposal["output"]["source"] == "SYNTHETIC"
    assert proposal["provider"] == "demo" and len(proposal["output_hash"]) == 64
    assert client.post(path, headers=auth("owner"), json=body()).json()["data"] == proposal
    assert provider.calls == 1
    assert client.post(path, headers=auth("owner"), json=body(goal="Different goal")).status_code == 409
    assert client.post(path, headers=auth("member"), json=body(key="other")).status_code == 403
    assert client.get(path, headers=auth("member")).json()["data"] == [proposal]
    item = f"{path}/{proposal['id']}"
    assert client.get(item, headers=auth("member")).json()["data"] == proposal
    assert client.post(f"{item}/decision", headers=auth("member"), json={"decision": "approved"}).status_code == 403
    approved = client.post(f"{item}/decision", headers=auth("owner"), json={"decision": "approved"})
    assert approved.status_code == 200 and approved.json()["data"]["decision"]["actor"] == "owner"
    assert client.post(f"{item}/decision", headers=auth("owner"), json={"decision": "rejected"}).status_code == 409
    assert len(store.records) == 1


def test_generation_denies_foreign_workspace_and_provider_failure_is_isolated():
    client, store, provider, path = fixture()
    assert client.post(path, headers=auth("other"), json=body()).status_code == 404
    assert client.post(path, json=body()).status_code == 401
    provider.failure = RuntimeError("private provider details")
    response = client.post(path, headers=auth("owner"), json=body())
    assert response.status_code == 503
    assert "private provider details" not in response.text
    assert not store.records and store.failed
    provider.failure = None
    retried = client.post(path, headers=auth("owner"), json=body())
    assert retried.status_code == 200 and len(store.records) == 1


def test_malformed_and_timed_out_provider_never_create_proposals(monkeypatch):
    import asyncio

    from experimentlift.ai import service as ai_service

    client, store, provider, path = fixture()

    async def malformed(_brief):
        return {"creatives": [], "hypotheses": []}

    provider.generate = malformed
    response = client.post(path, headers=auth("owner"), json=body(key="malformed"))
    assert response.status_code == 503 and not store.records

    async def delayed(_brief):
        await asyncio.sleep(.05)
        return await DemoProvider().generate(_brief)

    provider.generate = delayed
    monkeypatch.setattr(ai_service, "PROVIDER_TIMEOUT_SECONDS", .001)
    response = client.post(path, headers=auth("owner"), json=body(key="timed-out"))
    assert response.status_code == 503 and not store.records
    assert len(store.failed) == 2


def test_prompt_hash_changes_when_demo_template_changes():
    client, _store, provider, path = fixture()
    first = client.post(path, headers=auth("owner"), json=body(key="template-a"))
    assert first.status_code == 200
    baseline = first.json()["data"]["prompt_hash"]
    provider.message_template = "Try a different path to {goal}."
    second = client.post(path, headers=auth("owner"), json=body(key="template-b"))
    assert second.status_code == 200
    assert second.json()["data"]["prompt_hash"] != baseline


def test_cancelled_generation_releases_its_reservation():
    import asyncio

    from experimentlift.ai.service import AiService

    workspace_id, experiment_id = uuid4(), uuid4()
    store, provider = MemoryAiStore(), CountingProvider()
    async def cancelled(_brief):
        raise asyncio.CancelledError
    provider.generate = cancelled
    service = AiService(lambda: nullcontext(ScopeRepository(workspace_id, experiment_id)),
                        lambda: nullcontext(store), provider)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(service.generate("owner", workspace_id, experiment_id,
                                     "cancelled", Brief(**body()["brief"])))
    assert store.failed


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=1.5", "cursor=invalid"])
def test_ai_history_rejects_invalid_page_parameters(query):
    client, _store, _provider, path = fixture()
    assert client.get(f"{path}?{query}", headers=auth("member")).status_code == 422


def test_ai_history_paging_preserves_data_array_and_scope():
    client, _store, _provider, path = fixture()
    proposals = [client.post(path, headers=auth("owner"), json=body(key=f"history-{i}")).json()["data"]
                 for i in range(5)]
    first = client.get(path, params={"limit": 2}, headers=auth("member"))
    assert first.status_code == 200
    assert first.json()["data"] == proposals[:2]
    assert first.json()["pagination"]["next_cursor"] == proposals[1]["id"]
    second = client.get(path, params={"limit": 2, "cursor": proposals[1]["id"]}, headers=auth("member"))
    assert second.json()["data"] == proposals[2:4]
    last = client.get(path, params={"limit": 2, "cursor": proposals[3]["id"]}, headers=auth("member"))
    assert last.json()["data"] == proposals[4:]
    assert last.json()["pagination"]["next_cursor"] is None
    empty = client.get(path, params={"cursor": proposals[4]["id"]}, headers=auth("member"))
    assert empty.json()["data"] == [] and empty.json()["pagination"]["next_cursor"] is None
    assert client.get(path, params={"cursor": str(uuid4())}, headers=auth("member")).status_code == 404
    assert client.get(path, params={"cursor": proposals[0]["id"]}, headers=auth("other")).status_code == 404
    assert client.get(path).status_code == 401


def test_ai_history_default_page_is_bounded():
    client, _store, _provider, path = fixture()
    for i in range(21):
        assert client.post(path, headers=auth("owner"), json=body(key=f"default-{i}")).status_code == 200
    response = client.get(path, headers=auth("member"))
    assert len(response.json()["data"]) == 20
    assert response.json()["pagination"]["next_cursor"] == response.json()["data"][-1]["id"]
