"""Strict and bounded M3 brief and proposal schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _text(value: str) -> str:
    cleaned = value.strip()
    if not cleaned or "\x00" in cleaned:
        raise ValueError("Text must be nonblank and contain no NUL")
    return cleaned


class Brief(_Strict):
    campaign_goal: str = Field(min_length=1, max_length=500)
    audience: str = Field(min_length=1, max_length=500)
    constraints: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("campaign_goal", "audience")
    @classmethod
    def valid_text(cls, value: str) -> str:
        return _text(value)

    @field_validator("constraints")
    @classmethod
    def valid_constraints(cls, values: list[str]) -> list[str]:
        if any(len(value) > 200 for value in values):
            raise ValueError("Each constraint must have at most 200 characters")
        return [_text(value) for value in values]


class Hypothesis(_Strict):
    statement: str = Field(min_length=1, max_length=500)
    outcome_metric: str = Field(min_length=1, max_length=128)
    rationale: str = Field(min_length=1, max_length=500)

    @field_validator("statement", "outcome_metric", "rationale")
    @classmethod
    def valid_text(cls, value: str) -> str:
        return _text(value)


class CreativeAlternative(_Strict):
    title: str = Field(min_length=1, max_length=160)
    message: str = Field(min_length=1, max_length=1000)
    rationale: str = Field(min_length=1, max_length=500)

    @field_validator("title", "message", "rationale")
    @classmethod
    def valid_text(cls, value: str) -> str:
        return _text(value)


class GenerationOutput(_Strict):
    schema_version: Literal["1.0"] = "1.0"
    source: Literal["SYNTHETIC", "MODEL_GENERATED"] = "SYNTHETIC"
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=3)
    creatives: list[CreativeAlternative] = Field(min_length=1, max_length=3)
