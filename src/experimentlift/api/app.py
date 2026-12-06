"""FastAPI factory; production startup requires explicit OIDC and PostgreSQL config."""

import os
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from math import isfinite
from typing import Callable, ContextManager, Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from experimentlift.api.auth import AuthenticationError, OidcJwtVerifier, TokenVerifier
from experimentlift.api.planning import SampleSizePlan, sample_size_plan
from experimentlift.api.service import (
    AnalysisConflict, AssignmentConflict, DuplicateExperiment, EventDraft, ExperimentRepository,
    ExperimentService, ExposureDraft, IngestionConflict, PermissionDenied,
    ResourceNotFound, RevisionConflict, RevisionDraft,
)
from experimentlift.models import AnalysisConfig, ExperimentConfig


class CreateExperiment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiment_key: str = Field(min_length=1, max_length=128)

    @field_validator("experiment_key")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("experiment_key must not be blank")
        return value


class CreateRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allocation: dict[str, float]
    practical_threshold: float = Field(ge=0, allow_inf_nan=False)
    started_at: datetime
    ends_at: datetime
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)

    @field_validator("allocation")
    @classmethod
    def allocation_fits_storage(cls, allocation: dict[str, float]) -> dict[str, float]:
        unit = Decimal("0.0000000001")
        if any(not isfinite(value) or not 0 < value < 1 for value in allocation.values()):
            raise ValueError("Allocation values must be finite fractions")
        if any(Decimal(str(value)) != Decimal(str(value)).quantize(unit)
               for value in allocation.values()):
            raise ValueError("Allocation supports at most ten decimal places")
        return allocation

    @model_validator(mode="after")
    def valid_configuration(self) -> "CreateRevision":
        try:
            ExperimentConfig(
                experiment_key="validation", revision=1,
                **self.model_dump(),
            )
        except ValidationError as exc:
            raise ValueError("Invalid experiment configuration") from exc
        return self


class CreateAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    participant_id: str = Field(min_length=1, max_length=256)

    @field_validator("participant_id")
    @classmethod
    def nonblank_participant(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("participant_id must be nonblank and contain no NUL")
        return value


def _opaque(value: str) -> str:
    if not value.strip() or "\x00" in value:
        raise ValueError("Value must be nonblank and contain no NUL")
    return value


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("occurred_at must be timezone-aware")
    return value


class CreateEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignment_id: UUID
    idempotency_key: str = Field(min_length=1, max_length=256)
    status: Literal["converted", "not_converted"]
    source: str = Field(min_length=1, max_length=128)
    occurred_at: datetime

    @field_validator("idempotency_key", "source")
    @classmethod
    def valid_text(cls, value: str) -> str:
        return _opaque(value)

    @field_validator("occurred_at")
    @classmethod
    def aware_time(cls, value: datetime) -> datetime:
        return _aware(value)


class CreateExposure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignment_id: UUID
    exposure_id: str = Field(min_length=1, max_length=256)
    occurred_at: datetime

    @field_validator("exposure_id")
    @classmethod
    def valid_text(cls, value: str) -> str:
        return _opaque(value)

    @field_validator("occurred_at")
    @classmethod
    def aware_time(cls, value: datetime) -> datetime:
        return _aware(value)


class CreateAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data_source: Literal["SYNTHETIC", "OBSERVED"]


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={
        "success": False, "data": None, "error": {"code": code, "message": message},
    })


def _subject(request: Request, verifier: TokenVerifier) -> str:
    scheme, separator, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not separator or not token or token.strip() != token:
        raise AuthenticationError
    return verifier.subject(token)


def create_app(
    repository_factory: Callable[[], ContextManager[ExperimentRepository]],
    verifier: TokenVerifier,
    assignment_salt: bytes | None = None,
    ai_repository_factory: Callable[[], ContextManager] | None = None,
    ai_provider=None,
) -> FastAPI:
    app = FastAPI(title="ExperimentLift API", version="0.1.0")

    @app.middleware("http")
    async def authenticate_api(request: Request, call_next):
        if request.url.path.startswith("/v1/"):
            try:
                request.state.subject = _subject(request, verifier)
            except AuthenticationError:
                return _error(401, "unauthorized", "A valid bearer token is required")
        return await call_next(request)

    @app.exception_handler(AuthenticationError)
    async def unauthorized(_request: Request, _exc: AuthenticationError):
        return _error(401, "unauthorized", "A valid bearer token is required")

    @app.exception_handler(ResourceNotFound)
    async def not_found(_request: Request, _exc: ResourceNotFound):
        return _error(404, "not_found", "Resource not found")

    @app.exception_handler(PermissionDenied)
    async def forbidden(_request: Request, _exc: PermissionDenied):
        return _error(403, "forbidden", "Insufficient workspace permission")

    @app.exception_handler(DuplicateExperiment)
    async def conflict(_request: Request, _exc: DuplicateExperiment):
        return _error(409, "conflict", "Experiment key already exists")

    @app.exception_handler(RevisionConflict)
    async def revision_conflict(_request: Request, _exc: RevisionConflict):
        return _error(409, "conflict", "Revision transition is not allowed")

    @app.exception_handler(AssignmentConflict)
    async def assignment_conflict(_request: Request, _exc: AssignmentConflict):
        return _error(409, "conflict", "Participant cannot be assigned on this revision")

    @app.exception_handler(IngestionConflict)
    async def ingestion_conflict(_request: Request, _exc: IngestionConflict):
        return _error(409, "conflict", "Evidence conflicts with assignment or revision")

    @app.exception_handler(AnalysisConflict)
    async def analysis_conflict(_request: Request, _exc: AnalysisConflict):
        return _error(409, "conflict", "Revision cannot be analyzed")

    from experimentlift.ai.service import AiConflict, AiUnavailable

    @app.exception_handler(AiConflict)
    async def ai_conflict(_request: Request, _exc: AiConflict):
        return _error(409, "conflict", "AI generation or decision conflicts with existing history")

    @app.exception_handler(AiUnavailable)
    async def ai_unavailable(_request: Request, _exc: AiUnavailable):
        return _error(503, "unavailable", "AI generation did not complete; retry the same request")

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, _exc: RequestValidationError):
        return _error(422, "validation_error", "Invalid request")

    @app.get("/v1/workspaces/{workspace_id}/membership")
    def membership(workspace_id: UUID, request: Request):
        with repository_factory() as repository:
            record = ExperimentService(repository).membership(request.state.subject, workspace_id)
        return {"success": True, "data": record, "error": None}

    @app.post("/v1/workspaces/{workspace_id}/experiments", status_code=201)
    def create_experiment(workspace_id: UUID, body: CreateExperiment, request: Request):
        subject = request.state.subject
        with repository_factory() as repository:
            record = ExperimentService(repository).create(subject, workspace_id, body.experiment_key)
        return {"success": True, "data": record, "error": None}

    @app.post("/v1/workspaces/{workspace_id}/sample-size-plans")
    def plan_sample_size(workspace_id: UUID, body: SampleSizePlan, request: Request):
        with repository_factory() as repository:
            ExperimentService(repository).membership(request.state.subject, workspace_id)
        return {"success": True, "data": sample_size_plan(body), "error": None}

    @app.get("/v1/workspaces/{workspace_id}/experiments")
    def list_experiments(workspace_id: UUID, request: Request,
                         limit: int = Query(default=20, ge=1, le=100),
                         cursor: UUID | None = None):
        with repository_factory() as repository:
            records, next_cursor = ExperimentService(repository).list_experiments(
                request.state.subject, workspace_id, limit, cursor,
            )
        return {"success": True, "data": records, "error": None,
                "pagination": {"next_cursor": next_cursor}}

    @app.get("/v1/workspaces/{workspace_id}/experiments/{experiment_id}")
    def get_experiment(workspace_id: UUID, experiment_id: UUID, request: Request):
        subject = request.state.subject
        with repository_factory() as repository:
            record = ExperimentService(repository).get(subject, workspace_id, experiment_id)
        return {"success": True, "data": record, "error": None}

    revision_path = "/v1/workspaces/{workspace_id}/experiments/{experiment_id}/revisions"

    @app.get(revision_path)
    def list_revisions(workspace_id: UUID, experiment_id: UUID, request: Request,
                       limit: int = Query(default=20, ge=1, le=100),
                       cursor: int | None = Query(default=None, ge=1)):
        with repository_factory() as repository:
            records, next_cursor = ExperimentService(repository).list_revisions(
                request.state.subject, workspace_id, experiment_id, limit, cursor,
            )
        return {"success": True, "data": records, "error": None,
                "pagination": {"next_cursor": next_cursor}}

    @app.post(revision_path, status_code=201)
    def create_revision(workspace_id: UUID, experiment_id: UUID, body: CreateRevision, request: Request):
        draft = RevisionDraft(
            allocation=body.allocation,
            practical_threshold=body.practical_threshold,
            started_at=body.started_at,
            ends_at=body.ends_at,
            analysis=body.analysis,
        )
        with repository_factory() as repository:
            record = ExperimentService(repository).create_revision(
                request.state.subject, workspace_id, experiment_id, draft,
            )
        return {"success": True, "data": record, "error": None}

    @app.get(revision_path + "/{revision_id}")
    def get_revision(workspace_id: UUID, experiment_id: UUID, revision_id: UUID, request: Request):
        with repository_factory() as repository:
            record = ExperimentService(repository).get_revision(
                request.state.subject, workspace_id, experiment_id, revision_id,
            )
        return {"success": True, "data": record, "error": None}

    def transition(workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                   request: Request, state: str):
        with repository_factory() as repository:
            record = ExperimentService(repository).transition_revision(
                request.state.subject, workspace_id, experiment_id, revision_id, state,
            )
        return {"success": True, "data": record, "error": None}

    @app.post(revision_path + "/{revision_id}/activate")
    def activate_revision(workspace_id: UUID, experiment_id: UUID, revision_id: UUID, request: Request):
        return transition(workspace_id, experiment_id, revision_id, request, "active")

    @app.post(revision_path + "/{revision_id}/close")
    def close_revision(workspace_id: UUID, experiment_id: UUID, revision_id: UUID, request: Request):
        return transition(workspace_id, experiment_id, revision_id, request, "closed")

    @app.post(revision_path + "/{revision_id}/assignments")
    def assign_participant(workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                           body: CreateAssignment, request: Request):
        if assignment_salt is None:
            return _error(503, "unavailable", "Assignment is not configured")
        with repository_factory() as repository:
            record = ExperimentService(repository).assign_participant(
                request.state.subject, workspace_id, experiment_id, revision_id,
                body.participant_id, assignment_salt,
            )
        return {"success": True, "data": record, "error": None}

    @app.post(revision_path + "/{revision_id}/events")
    def ingest_event(workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                     body: CreateEvent, request: Request):
        with repository_factory() as repository:
            record = ExperimentService(repository).record_event(
                request.state.subject, workspace_id, experiment_id, revision_id,
                EventDraft(**body.model_dump()),
            )
        return {"success": True, "data": record, "error": None}

    @app.post(revision_path + "/{revision_id}/exposures")
    def ingest_exposure(workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                        body: CreateExposure, request: Request):
        with repository_factory() as repository:
            record = ExperimentService(repository).record_exposure(
                request.state.subject, workspace_id, experiment_id, revision_id,
                ExposureDraft(**body.model_dump()),
            )
        return {"success": True, "data": record, "error": None}

    analyses_path = revision_path + "/{revision_id}/analyses"

    @app.post(analyses_path, status_code=201)
    def create_analysis(workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                        body: CreateAnalysis, request: Request):
        with repository_factory() as repository:
            record = ExperimentService(repository).create_analysis(
                request.state.subject, workspace_id, experiment_id, revision_id,
                body.data_source,
            )
        return {"success": True, "data": record, "error": None}

    @app.get(analyses_path)
    def list_analyses(workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                      request: Request, limit: int = Query(default=20, ge=1, le=100),
                      cursor: int | None = Query(default=None, ge=1)):
        with repository_factory() as repository:
            records, next_cursor = ExperimentService(repository).list_analyses(
                request.state.subject, workspace_id, experiment_id, revision_id, limit, cursor,
            )
        return {"success": True, "data": records, "error": None,
                "pagination": {"next_cursor": next_cursor}}

    @app.get(analyses_path + "/{run_id}")
    def get_analysis(workspace_id: UUID, experiment_id: UUID, revision_id: UUID,
                     run_id: UUID, request: Request):
        with repository_factory() as repository:
            record = ExperimentService(repository).get_analysis(
                request.state.subject, workspace_id, experiment_id, revision_id, run_id,
            )
        return {"success": True, "data": record, "error": None}

    if ai_provider is not None and ai_repository_factory is not None:
        from experimentlift.ai.service import AiService
        from experimentlift.api.ai_routes import mount_ai_routes

        mount_ai_routes(app, AiService(repository_factory, ai_repository_factory, ai_provider))
    return app


def create_app_from_env() -> FastAPI:
    """Construct the deployed API; never fall back to unauthenticated mode."""
    required = ("DATABASE_URL", "EXPERIMENTLIFT_OIDC_ISSUER", "EXPERIMENTLIFT_OIDC_AUDIENCE", "EXPERIMENTLIFT_OIDC_JWKS_URL")
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        raise ValueError(f"Missing API configuration: {', '.join(missing)}")
    configured_salt = os.environ.get("EXPERIMENTLIFT_ASSIGNMENT_SALT")
    assignment_salt = configured_salt.encode("utf-8") if configured_salt else None
    if assignment_salt is not None and len(assignment_salt) < 32:
        raise ValueError("EXPERIMENTLIFT_ASSIGNMENT_SALT must be at least 32 bytes")

    from sqlalchemy.orm import Session

    from experimentlift.db.experiment_repository import SqlExperimentRepository
    from experimentlift.db.session import create_database_engine

    engine = create_database_engine(os.environ["DATABASE_URL"])
    verifier = OidcJwtVerifier(
        os.environ["EXPERIMENTLIFT_OIDC_ISSUER"],
        os.environ["EXPERIMENTLIFT_OIDC_AUDIENCE"],
        os.environ["EXPERIMENTLIFT_OIDC_JWKS_URL"],
    )

    @contextmanager
    def repository():
        with Session(engine) as session:
            yield SqlExperimentRepository(session)

    ai_mode = os.environ.get("EXPERIMENTLIFT_AI_PROVIDER", "").strip().lower()
    if ai_mode not in {"", "demo"}:
        raise ValueError("EXPERIMENTLIFT_AI_PROVIDER supports only demo")
    if ai_mode == "demo":
        from experimentlift.ai.demo import DemoProvider
        from experimentlift.db.ai_repository import SqlAiRepository

        @contextmanager
        def ai_repository():
            with Session(engine) as session:
                yield SqlAiRepository(session)

        return create_app(repository, verifier, assignment_salt=assignment_salt,
                          ai_repository_factory=ai_repository, ai_provider=DemoProvider())
    return create_app(repository, verifier, assignment_salt=assignment_salt)
