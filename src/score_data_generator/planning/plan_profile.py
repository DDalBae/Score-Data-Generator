"""Capabilities of the current execution contract; retired plans fail closed."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PlanProfile:
    notation_intent: bool = False
    continuity: bool = False
    rejection_diagnostic_version: int | None = None
    native_call_observation: bool = False
    score_views: bool = False
    joint_facts: bool = False


def plan_profile(schema: str) -> PlanProfile:
    if schema != "sdg_factory_plan":
        raise ValueError("UNSUPPORTED_FACTORY_PLAN_SCHEMA")
    return PlanProfile(True, True, 6, True, True, joint_facts=True)
