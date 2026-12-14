"""Written meter, nonmetrical notes and explicit notation controls."""
from dataclasses import dataclass
from fractions import Fraction
from .music_types import Measure, NotationState, NotatedDuration, WrittenPitch
from score_data_generator.notation.spans import SpanNotation
from .notation_occurrences import OccurrencePresentation


@dataclass(frozen=True, slots=True)
class DisplayMeasure(Measure):
    nominal_duration: Fraction = Fraction(1)
    display_number: str = "1"


@dataclass(frozen=True, slots=True)
class TonalState(NotationState):
    key_mode: str = "major"
    minor_policy: str = "natural"
    concert_key_fifths: int = 0
    beat_groups: tuple[int, ...] = (1, 1, 1, 1)
    meter_display: str = "numeric"


@dataclass(frozen=True, slots=True)
class NotationControl:
    control_id: str
    kind: str
    value: str
    event_ids: tuple[str, ...]
    note_ids: tuple[str, ...]
    staff_id: str
    voice_id: str
    placement: str = "above"
    strokes: int | None = None
    performance_policy: str = "NOT_COMPUTED_PERFORMANCE"
    display_policy: str = "ordinary"
    span: SpanNotation | None = None
    occurrence: OccurrencePresentation | None = None


@dataclass(frozen=True, slots=True)
class GraceNote:
    note_id: str
    written_pitch: WrittenPitch
    sounding_midi: int
    notated_duration: NotatedDuration


@dataclass(frozen=True, slots=True)
class GraceGroup:
    group_id: str
    anchor_event_id: str
    notes: tuple[GraceNote, ...]
    placement: str = "before"
    slashed: bool = True
    performance_policy: str = "NOT_COMPUTED_PERFORMANCE"


from .event_types import UnpitchedHit

@dataclass(frozen=True, slots=True)
class UnpitchedGraceNote(UnpitchedHit):
    notated_duration: NotatedDuration = NotatedDuration(16)

@dataclass(frozen=True, slots=True)
class UnpitchedGraceGroup(GraceGroup):
    notes: tuple[UnpitchedGraceNote, ...]
    sound_kind: str = "unpitched"
