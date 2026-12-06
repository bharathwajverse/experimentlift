"""Bounded HTTP contract for equal-allocation sample-size planning."""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from experimentlift.power import required_sample_size_per_arm


class SampleSizePlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    baseline_conversion: float = Field(ge=1e-6, le=1 - 1e-6, allow_inf_nan=False)
    treatment_conversion: float = Field(ge=1e-6, le=1 - 1e-6, allow_inf_nan=False)
    power: float = Field(ge=.5, le=1 - 1e-6, allow_inf_nan=False)
    alpha: float = Field(default=.05, ge=1e-6, le=.5, allow_inf_nan=False)

    @model_validator(mode="after")
    def supported_plan(self):
        if abs(self.treatment_conversion - self.baseline_conversion) < 1e-6:
            raise ValueError("Absolute rate difference must be at least 0.000001")
        if required_sample_size_per_arm(**self.model_dump()) > 1_000_000_000:
            raise ValueError("Plan exceeds one billion participants per arm")
        return self


def sample_size_plan(body: SampleSizePlan) -> dict:
    inputs = body.model_dump()
    per_arm = required_sample_size_per_arm(**inputs)
    return {"inputs": inputs, "sample_size_per_arm": per_arm,
            "total_sample_size": 2 * per_arm,
            "method": "two-sided-two-proportion-normal-approximation", "version": "1.0",
            "caveat": "Planning estimate only: equal allocation, independent binary outcomes, "
                      "fixed horizon and a two-sided normal approximation; not evidence of an effect."}
