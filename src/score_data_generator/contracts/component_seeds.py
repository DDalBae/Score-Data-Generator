"""Schedule-independent deterministic component seed derivation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Iterable

from score_data_generator.contracts.json_codec import canonical_json_bytes

SEED_ALGORITHM = "sha256-domain-separated-u63-v1"


def _derive(root_seed: int, component: str) -> int:
    payload = {
        "algorithm": SEED_ALGORITHM,
        "component": component,
        "root_seed": root_seed,
    }
    digest = hashlib.sha256(canonical_json_bytes(payload)).digest()
    return int.from_bytes(digest[:8], "big") & ((1 << 63) - 1)


@dataclass(frozen=True, slots=True)
class ComponentSeedTree:
    """Independent seeds keyed by component, with no sequential RNG coupling."""

    root_seed: int
    component_seeds: tuple[tuple[str, int], ...]
    algorithm: str = SEED_ALGORITHM

    def __post_init__(self) -> None:
        if (
            not isinstance(self.root_seed, int)
            or isinstance(self.root_seed, bool)
            or self.root_seed < 0
        ):
            raise ValueError("root_seed must be a non-negative integer")
        if self.algorithm != SEED_ALGORITHM:
            raise ValueError("unsupported component seed algorithm")
        ordered = tuple(sorted(self.component_seeds))
        names = [name for name, _ in ordered]
        if not names or len(names) != len(set(names)):
            raise ValueError("component names must be non-empty and unique")
        expected = tuple((name, _derive(self.root_seed, name)) for name in names)
        if ordered != expected:
            raise ValueError("component seeds do not match independent derivation")
        object.__setattr__(self, "component_seeds", ordered)

    @classmethod
    def derive(cls, root_seed: int, components: Iterable[str]) -> "ComponentSeedTree":
        names = tuple(sorted(components))
        if any(not isinstance(name, str) or not name for name in names):
            raise ValueError("component names must be non-empty strings")
        return cls(root_seed, tuple((name, _derive(root_seed, name)) for name in names))

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> "ComponentSeedTree":
        if set(value) != {"root_seed", "component_seeds", "algorithm"}:
            raise ValueError("invalid ComponentSeedTree fields")
        if any(set(item) != {"component", "seed"} for item in value["component_seeds"]):
            raise ValueError("invalid component seed fields")
        seeds = tuple(
            (item["component"], item["seed"]) for item in value["component_seeds"]
        )
        return cls(value["root_seed"], seeds, value["algorithm"])

    def seed_for(self, component: str) -> int:
        try:
            return dict(self.component_seeds)[component]
        except KeyError as exc:
            raise KeyError(f"component seed not declared: {component}") from exc

    def as_mapping(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "component_seeds": [
                {"component": component, "seed": seed}
                for component, seed in self.component_seeds
            ],
            "root_seed": self.root_seed,
        }
