"""Typed Score components for the public neutral continuity policy."""
from dataclasses import dataclass
from score_data_generator.notation.phrase_continuity import (POLICY, METERED_POLICY, GROUPED_POLICY, MAX_CANDIDATES, GESTURES,
    normalize_continuity, phrase_variant, register_center, phrase_target, selection_key, arpeggio_target)

@dataclass(frozen=True, slots=True)
class ContinuityPolicy:
    policy_id: str
    phrase_measures: int
    register_radius: int


@dataclass(frozen=True, slots=True)
class ContinuityPhrase:
    voice_id: str
    start_measure: int
    end_measure: int
    role: str
    center_midi: int
    gesture: str
