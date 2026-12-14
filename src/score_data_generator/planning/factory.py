"""Bounded, immutable everyday generation plans; no migration prerequisites."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import safe_parts
from score_data_generator.contracts.component_seeds import ComponentSeedTree



def _integer(value: Any, low: int, high: int, role: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{role} must be an integer in {low}..{high}")
    return value


@dataclass(frozen=True)
class FactoryPlan:
    content: dict

    @property
    def profile(self):
        from .plan_profile import plan_profile
        return plan_profile(self.content["schema_version"])

    @property
    def plan_id(self) -> str:
        return "factory-plan-sha256-" + canonical_sha256(self.content)

    @property
    def parents(self) -> tuple[dict, ...]:
        return tuple(self.content["parents"])

    def as_mapping(self) -> dict:
        return {"plan_id": self.plan_id, **self.content}

    def request(self, parent: dict) -> dict:
        if parent not in self.parents:
            raise ValueError("parent is not in immutable plan")
        keys = ("score_id", "seed", "split", "family", "score_index", "complexity", "scenario", "page_count")
        if self.profile.notation_intent:
            keys += ("intent", "engraving_seed")
        if self.profile.continuity:
            keys += ("continuity",)
        result = {key: parent[key] for key in keys} | {"input_plan_id": self.plan_id}
        if "composition" in parent:
            result["composition"] = parent["composition"]
        if "print_allocation" in self.content:
            from .print_allocation import composition_request_pages
            result.update(composition_request_pages(self.content, parent))
        from score_data_generator.core.state_display import algorithms_selected, StateDisplayPolicy
        result['state_display'] = (StateDisplayPolicy().as_mapping()
            if algorithms_selected(self.content['algorithms']) else None)
        return result

    def validate(self) -> None:
        from .plan_profile import plan_profile
        plan_profile(self.content.get("schema_version"))
        from .generation_plan import validate_plan
        validate_plan(self)

    @classmethod
    def from_mapping(cls, value: dict) -> FactoryPlan:
        if not isinstance(value, dict) or "plan_id" not in value:
            raise ValueError("missing immutable factory plan identity")
        plan = cls({key: item for key, item in value.items() if key != "plan_id"})
        plan.validate()
        if canonical_json_bytes(plan.as_mapping()) != canonical_json_bytes(value):
            raise ValueError("factory plan content identity differs")
        return plan

    @classmethod
    def load(cls, path) -> FactoryPlan:
        return cls.from_mapping(read_json(path))


def _variant_seeds(seed: int) -> dict[str, int]:
    return dict(ComponentSeedTree.derive(seed, ("mild_scan", "smooth_page_warp")).component_seeds)
