"""Optional typed advanced selection and functional interval provenance."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AdvancedHarmonySelection:
    policy_id: str
    productions: tuple[str, ...]
    nonchords: tuple[str, ...]
    modulation: str
    development: bool
    modal_collection: str


@dataclass(frozen=True, slots=True)
class HarmonicProduction:
    kind: str
    target_harmony: str
    target_degree: int
    borrowed_from: str | None


@dataclass(frozen=True, slots=True)
class AutomaticModulationIntent:
    kind: str
    key_change_measure: int
    before_harmony: str
    after_harmony: str
    cadence: tuple[str, str]
