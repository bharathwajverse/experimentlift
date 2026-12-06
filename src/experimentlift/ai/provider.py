"""Provider interface; adapters return data only and never persist results."""

from typing import Protocol

from experimentlift.ai.contracts import Brief, GenerationOutput


class GenerationProvider(Protocol):
    name: str
    model: str
    prompt_version: str

    def prompt_material(self, brief: Brief) -> dict: ...
    async def generate(self, brief: Brief) -> GenerationOutput: ...
