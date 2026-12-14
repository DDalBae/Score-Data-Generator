"""Explicit phrase selection and its immutable pre-event realization."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PhraseVariationSelection:
    policy_id: str
    form: str
    variation_seed: int


@dataclass(frozen=True, slots=True)
class PhraseSection:
    start_measure: int
    end_measure: int
    function: str
    reference_section: int | None
    transform: str
    rhythm_variant: int


@dataclass(frozen=True, slots=True)
class RapidWindow:
    start_measure: int
    end_measure: int


@dataclass(frozen=True, slots=True)
class PhraseVariationPlan:
    policy_id: str
    source_seed: int
    form: str
    variation_seed: int
    sections: tuple[PhraseSection, ...]
    rapid_windows: tuple[RapidWindow, ...]
    grace_measure: int | None
    burst_measure: int
    melody_variants: tuple[int, ...]
    motion_variants: tuple[int, ...]
    bass_variants: tuple[int, ...]
    inner_variants: tuple[int, ...]


def typed_plan(value):
    from .wire import _wire_value
    return _wire_value(PhraseVariationPlan, value, "phrase_variation")
