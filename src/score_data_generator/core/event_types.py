"""Explicit pitched, unpitched and contextual-silence event alternatives."""
from dataclasses import dataclass
from .music_types import Event


@dataclass(frozen=True, slots=True)
class UnpitchedHit:
    note_id: str
    instrument_id: str
    display_staff_step: int
    notehead_kind: str
    technique: str
    playback_midi_key: int | None
    sound_kind: str = "unpitched"


@dataclass(frozen=True, slots=True)
class UnpitchedEvent(Event):
    notes: tuple[UnpitchedHit, ...]
    simultaneous_hit_group_id: str | None = None
    sound_kind: str = "unpitched"


@dataclass(frozen=True, slots=True)
class PitchedEvent(Event):
    sound_kind: str = "pitched"


@dataclass(frozen=True, slots=True)
class RhythmOnlyEvent(Event):
    """A timed attack instruction; the staff locator is never a musical pitch."""
    sound_kind: str = "unspecified"
    pitch_status: str = "UNSPECIFIED_BY_NOTATION"
    harmony_id: str = ""
    display_staff_step: int = 4


@dataclass(frozen=True, slots=True)
class MeasureRest(Event):
    sound_kind: str = "pitched"
    silence_scope: str = "one_complete_voice_measure"
