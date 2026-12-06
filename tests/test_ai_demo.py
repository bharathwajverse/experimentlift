"""No-network M3 contracts and deterministic provider behavior."""

import asyncio

import pytest
from pydantic import ValidationError

from experimentlift.ai.contracts import Brief, GenerationOutput
from experimentlift.ai.demo import DemoProvider


def _brief():
    return Brief(campaign_goal="Improve signups", audience="Returning visitors",
                 constraints=["No discount claims"])


def test_brief_rejects_extra_fields_blank_text_and_excessive_constraints():
    with pytest.raises(ValidationError):
        Brief(campaign_goal="Improve signups", audience="Returning visitors",
              constraints=[], secret="should not enter prompt")
    with pytest.raises(ValidationError):
        Brief(campaign_goal=" ", audience="Returning visitors", constraints=[])
    with pytest.raises(ValidationError):
        Brief(campaign_goal="Improve signups", audience="Returning visitors",
              constraints=["x"] * 9)


def test_demo_is_deterministic_bounded_and_explicitly_synthetic():
    provider = DemoProvider()
    first = asyncio.run(provider.generate(_brief()))
    second = asyncio.run(provider.generate(_brief()))
    assert first == second
    assert first.source == "SYNTHETIC"
    assert first.schema_version == "1.0"
    assert 1 <= len(first.hypotheses) <= 3
    assert 1 <= len(first.creatives) <= 3
    assert provider.name == "demo"


def test_provider_output_rejects_more_than_three_alternatives():
    output = asyncio.run(DemoProvider().generate(_brief())).model_dump()
    with pytest.raises(ValidationError):
        GenerationOutput.model_validate({**output, "creatives": output["creatives"] * 4})


def test_provider_output_requires_explicit_source():
    output = asyncio.run(DemoProvider().generate(_brief())).model_dump()
    output.pop("source")
    with pytest.raises(ValidationError):
        GenerationOutput.model_validate(output)


def test_demo_accepts_maximum_valid_brief_without_oversized_output():
    brief = Brief(campaign_goal="G" * 500, audience="A" * 500,
                  constraints=["C" * 200] * 8)
    assert asyncio.run(DemoProvider().generate(brief)).source == "SYNTHETIC"
