"""Authenticated M3 proposal and explicit human-decision HTTP contracts."""

from typing import Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from experimentlift.ai.contracts import Brief
from experimentlift.ai.service import AiService


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(min_length=1, max_length=128)
    brief: Brief

    @field_validator("idempotency_key")
    @classmethod
    def valid_key(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("idempotency_key must be nonblank and contain no NUL")
        return value


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]


def mount_ai_routes(app: FastAPI, service: AiService) -> None:
    path = "/v1/workspaces/{workspace_id}/experiments/{experiment_id}/ai-generations"

    @app.post(path)
    async def generate(workspace_id: UUID, experiment_id: UUID,
                       body: GenerateRequest, request: Request):
        result = await service.generate(request.state.subject, workspace_id,
                                        experiment_id, body.idempotency_key, body.brief)
        return {"success": True, "data": result, "error": None}

    @app.get(path)
    def list_generations(workspace_id: UUID, experiment_id: UUID, request: Request,
                         limit: int = Query(default=20, ge=1, le=100), cursor: UUID | None = None):
        records, next_cursor = service.list(request.state.subject, workspace_id, experiment_id, limit, cursor)
        return {"success": True, "data": records, "error": None,
                "pagination": {"next_cursor": next_cursor}}

    @app.get(path + "/{generation_id}")
    def get_generation(workspace_id: UUID, experiment_id: UUID,
                       generation_id: UUID, request: Request):
        result = service.get(request.state.subject, workspace_id,
                             experiment_id, generation_id)
        return {"success": True, "data": result, "error": None}

    @app.post(path + "/{generation_id}/decision")
    def decide_generation(workspace_id: UUID, experiment_id: UUID,
                          generation_id: UUID, body: DecisionRequest, request: Request):
        result = service.decide(request.state.subject, workspace_id,
                                experiment_id, generation_id, body.decision)
        return {"success": True, "data": result, "error": None}
