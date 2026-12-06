"""Deterministic no-network proposal adapter for synthetic demonstrations."""

from experimentlift.ai.contracts import Brief, CreativeAlternative, GenerationOutput, Hypothesis


class DemoProvider:
    name = "demo"
    model = "template-1"
    prompt_version = "demo-1"
    hypothesis_template = "A clearer message may improve {goal} for {audience}."
    message_template = "Explore a clearer path to {goal}."
    hypothesis_rationale = "Synthetic idea only; validate with a controlled experiment."
    creative_rationale = "Synthetic draft requiring human review before use."

    def prompt_material(self, brief: Brief) -> dict:
        """The exact input and template literals that determine demo output."""
        return {"brief": brief.model_dump(mode="json"),
                "hypothesis_template": self.hypothesis_template,
                "message_template": self.message_template,
                "hypothesis_rationale": self.hypothesis_rationale,
                "creative_rationale": self.creative_rationale,
                "outcome_metric": "conversion rate", "creative_title": "Clear benefit"}

    async def generate(self, brief: Brief) -> GenerationOutput:
        # Do not interpolate arbitrary brief text into executable instructions.
        # Labels identify the synthetic scenario without claiming measured effect.
        goal = brief.campaign_goal[:180]
        audience = brief.audience[:180]
        return GenerationOutput(
            source="SYNTHETIC",
            hypotheses=[Hypothesis(
                statement=self.hypothesis_template.format(goal=goal, audience=audience),
                outcome_metric="conversion rate",
                rationale=self.hypothesis_rationale,
            )],
            creatives=[CreativeAlternative(
                title="Clear benefit",
                message=self.message_template.format(goal=goal),
                rationale=self.creative_rationale,
            )],
        )
