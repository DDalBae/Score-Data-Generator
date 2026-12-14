"""Portable pre-event instrument resource facts, independent of producers."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class InstrumentResource:
    part_id: str
    instrument_id: str
    family: str
    sustain_kind: str
    voice_ids: tuple[str, ...]
    max_simultaneous_leaves: int
    sounding_range: tuple[int, int] | None
    written_range: tuple[int, int] | None
    transposition_semitones: int
    transposition_diatonic: int
    techniques: tuple[str, ...]
