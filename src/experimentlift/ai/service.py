"""Provider-neutral orchestration; never mixes generation with analysis writes."""

import asyncio
import re
from contextlib import AbstractContextManager
from typing import Callable
from uuid import UUID

from experimentlift.ai.contracts import Brief, GenerationOutput
from experimentlift.ai.provider import GenerationProvider
from experimentlift.api.service import ExperimentService, PermissionDenied, ResourceNotFound
from experimentlift.report_digest import report_hash


PROVIDER_TIMEOUT_SECONDS = 10


class AiConflict(Exception):
    """An idempotency key or decision conflicts with existing history."""


class AiUnavailable(Exception):
    """A provider failed without returning an approved proposal."""


class AiService:
    def __init__(self, repository_factory: Callable[[], AbstractContextManager],
                 ai_repository_factory: Callable[[], AbstractContextManager],
                 provider: GenerationProvider):
        self.repository_factory = repository_factory
        self.ai_repository_factory = ai_repository_factory
        self.provider = provider

    def _scope(self, subject: str, workspace_id: UUID, experiment_id: UUID,
               *, owner: bool = False) -> None:
        with self.repository_factory() as repository:
            ExperimentService(repository).get(subject, workspace_id, experiment_id)
            if owner and repository.membership_role(subject, workspace_id) != "owner":
                raise PermissionDenied

    async def generate(self, subject: str, workspace_id: UUID, experiment_id: UUID,
                       key: str, brief: Brief):
        self._scope(subject, workspace_id, experiment_id, owner=True)
        input_hash = report_hash(brief.model_dump(mode="json"))
        with self.ai_repository_factory() as repository:
            status, result = repository.claim(workspace_id, experiment_id, key, input_hash)
        if status == "replay":
            return result
        if status != "new":
            raise AiConflict
        request_id = result
        try:
            async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
                output = GenerationOutput.model_validate(await self.provider.generate(brief))
            fields = (self.provider.name, self.provider.model, self.provider.prompt_version)
            if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,64}", value)
                   for value in fields):
                raise ValueError("Invalid provider provenance")
            metadata = {
                "provider": fields[0], "model": fields[1], "prompt_version": fields[2],
                "schema_version": output.schema_version, "source": output.source,
                "input_hash": input_hash,
                "prompt_hash": report_hash({"provider": fields[0], "model": fields[1],
                                            "prompt_version": fields[2],
                                            "material": self.provider.prompt_material(brief)}),
                "output_hash": report_hash(output.model_dump(mode="json")),
            }
            self._scope(subject, workspace_id, experiment_id, owner=True)
            with self.ai_repository_factory() as repository:
                return repository.complete(workspace_id, experiment_id, request_id,
                                           subject, brief, output, metadata)
        except (PermissionDenied, ResourceNotFound):
            with self.ai_repository_factory() as repository:
                repository.fail(request_id)
            raise
        except asyncio.CancelledError:
            with self.ai_repository_factory() as repository:
                repository.fail(request_id)
            raise
        except AiConflict:
            with self.ai_repository_factory() as repository:
                repository.fail(request_id)
            raise
        except Exception as exc:
            with self.ai_repository_factory() as repository:
                repository.fail(request_id)
            raise AiUnavailable from exc

    def get(self, subject: str, workspace_id: UUID, experiment_id: UUID,
            generation_id: UUID):
        self._scope(subject, workspace_id, experiment_id)
        with self.ai_repository_factory() as repository:
            record = repository.get(workspace_id, experiment_id, generation_id)
        if record is None:
            raise ResourceNotFound
        return record

    def list(self, subject: str, workspace_id: UUID, experiment_id: UUID,
             limit: int, cursor: UUID | None):
        self._scope(subject, workspace_id, experiment_id)
        with self.ai_repository_factory() as repository:
            page = repository.list(workspace_id, experiment_id, limit, cursor)
        if page is None:
            raise ResourceNotFound
        return page

    def decide(self, subject: str, workspace_id: UUID, experiment_id: UUID,
               generation_id: UUID, decision: str):
        self._scope(subject, workspace_id, experiment_id, owner=True)
        with self.ai_repository_factory() as repository:
            result = repository.decide(workspace_id, experiment_id,
                                       generation_id, subject, decision)
        if result is None:
            raise ResourceNotFound
        if result == "conflict":
            raise AiConflict
        return result
