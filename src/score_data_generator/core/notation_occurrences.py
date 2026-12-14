"""Typed, explicit occurrences over existing events; never musical events."""
from dataclasses import dataclass, field
from .music_types import WrittenPitch


@dataclass(frozen=True, slots=True)
class OccurrenceAnchor:
    part_id: str
    voice_role: str
    measure_index: int
    event_selector: str
    index: int = 0
    leaf_index: int | None = None


@dataclass(frozen=True, slots=True)
class OccurrencePresentation:
    policy_id: str
    occurrence_id: str
    attachment: str
    priority: int
    text: str | None = None
    modifiers: tuple[str, ...] = ()
    auxiliary_upper: str | None = None
    auxiliary_lower: str | None = None
    delayed: bool = False
    editorial_pitch_alter: int | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class GraceOccurrenceStyle:
    pitches: tuple[WrittenPitch, ...]
    duration_base: int
    slashed: bool


@dataclass(frozen=True, slots=True)
class NotationOccurrence:
    id: str
    target: str
    anchors: tuple[OccurrenceAnchor, ...]
    attachment: str = 'event'
    placement: str = 'above'
    priority: int = 0
    strokes: int | None = None
    text: str | None = None
    modifiers: tuple[str, ...] = ()
    auxiliary_upper: str | None = None
    auxiliary_lower: str | None = None
    delayed: bool = False
    grace: GraceOccurrenceStyle | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class NotationOccurrencePlan:
    policy_id: str
    occurrences: tuple[NotationOccurrence, ...]

    def validate(self, targets, *, measure_count):
        from .wire import json_value
        from score_data_generator.notation.occurrences import normalize
        value = json_value(self)
        if normalize(value, targets, measure_count=measure_count) != value:
            raise ValueError('NOTATION_OCCURRENCE_NONCANONICAL')
