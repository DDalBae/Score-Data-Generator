"""Typed common Score variant for the explicit piano accompaniment policy."""
from dataclasses import dataclass, field
from fractions import Fraction

from .polyphony import PolyphonyVoice


@dataclass(frozen=True, slots=True)
class AccompanimentPolicy:
    policy_id: str
    piano_voice_count: int
    patterns: tuple[str, ...]
    chord_size: int


@dataclass(frozen=True, slots=True)
class AccompanimentPhrase:
    start_measure: int
    end_measure: int
    pattern: str
    event_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AccompanimentIntervalPattern:
    measure_index: int
    onset: Fraction
    duration: Fraction
    intent_pattern: str
    pattern: str
    candidate_patterns: tuple[str, ...]
    selection_law: str


@dataclass(frozen=True, slots=True)
class AccompanimentPlan:
    policy: AccompanimentPolicy
    part_id: str
    voice_roles: tuple[PolyphonyVoice, ...]
    phrases: tuple[AccompanimentPhrase, ...]
    interval_patterns: tuple[AccompanimentIntervalPattern, ...] | None = field(
        default=None, metadata={'omit_none': True})
