"""Typed metrical events, pitch, ownership and source relations."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class WrittenPitch:
    step: str
    octave: int
    alter: int = 0

    @property
    def midi(self) -> int:
        return 12 * (self.octave + 1) + {"c": 0, "d": 2, "e": 4,
            "f": 5, "g": 7, "a": 9, "b": 11}[self.step] + self.alter

    @property
    def diatonic(self) -> int:
        return self.octave * 7 + "cdefgab".index(self.step)


@dataclass(frozen=True, slots=True)
class NotatedDuration:
    base: int
    dots: int = 0
    tuplet_ratio: tuple[int, int] | None = None

    @property
    def effective(self) -> Fraction:
        value = Fraction(1, self.base) * sum((Fraction(1, 2**dot)
            for dot in range(self.dots + 1)), Fraction(0))
        if self.tuplet_ratio:
            value *= Fraction(self.tuplet_ratio[1], self.tuplet_ratio[0])
        return value

    @property
    def beam_level(self) -> int:
        return max(0, self.base.bit_length() - 3)


def binary_durations(total: Fraction) -> tuple[NotatedDuration, ...]:
    """Deterministic finite binary decomposition shared by cells and readers."""
    from score_data_generator.notation.binary_rhythm import split_binary
    return tuple(NotatedDuration(*row) for row in split_binary(total))


@dataclass(frozen=True, slots=True)
class Note:
    note_id: str
    written_pitch: WrittenPitch
    sounding_midi: int
    accidental_display: str = "auto"


@dataclass(frozen=True, slots=True)
class Event:
    event_id: str
    source_event_id: str
    measure_index: int
    onset: Fraction
    duration: Fraction
    notated_duration: NotatedDuration
    kind: str
    notes: tuple[Note, ...]
    semantic_staff_id: str
    display_staff_id: str
    voice_id: str
    beam_group_id: str | None = None
    tuplet_group_id: str | None = None
    articulations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Part:
    part_id: str
    instrument_id: str
    label: str
    abbreviation: str
    family: str
    transposition_semitones: int = 0
    transposition_diatonic: int = 0


@dataclass(frozen=True, slots=True)
class Staff:
    staff_id: str
    part_id: str
    number: int
    line_count: int = 5


@dataclass(frozen=True, slots=True)
class Voice:
    voice_id: str
    semantic_staff_id: str
    number: int
    role: str
    stem_direction: str | None = None


@dataclass(frozen=True, slots=True)
class Measure:
    measure_id: str
    number: int
    duration: Fraction
    kind: str = "complete"


@dataclass(frozen=True, slots=True)
class NotationState:
    state_id: str
    measure_index: int
    onset: Fraction
    staff_id: str
    clef_shape: str
    clef_line: int
    key_fifths: int
    meter_count: int
    meter_unit: int
    transposition_semitones: int = 0
    transposition_diatonic: int = 0


@dataclass(frozen=True, slots=True)
class BeamBreak:
    after_event_id: str
    remaining_levels: int


@dataclass(frozen=True, slots=True)
class Relation:
    relation_id: str
    kind: str
    event_ids: tuple[str, ...]
    note_ids: tuple[str, ...] = ()
    staff_id: str | None = None
    voice_id: str | None = None
    value: str | None = None
    ratio: tuple[int, int] | None = None
    beam_levels: tuple[int, ...] = ()
    breaks: tuple[BeamBreak, ...] = ()
