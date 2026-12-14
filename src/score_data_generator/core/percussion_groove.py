"""Typed groove cells; portable planning and reader logic live in notation."""
from dataclasses import dataclass, field
from fractions import Fraction
from .music_features import PhraseDistributionPolicy

@dataclass(frozen=True, slots=True)
class GrooveCell:
    base: int
    instruments: tuple[str, ...]

@dataclass(frozen=True, slots=True)
class GrooveBar:
    measure_index: int
    voice_id: str
    section: str
    copied_from_measure: int | None
    cells: tuple[GrooveCell, ...]

@dataclass(frozen=True, slots=True)
class GrooveExchange:
    policy_id: str
    measure_index: int
    donor_voice_id: str
    response_voice_id: str
    response_onset: Fraction
    atom_bases: tuple[int, ...]
    accented_atom: int
    transformation: str


@dataclass(frozen=True, slots=True)
class GroovePlan:
    policy_id: str
    phrase_distribution: PhraseDistributionPolicy
    toms: bool
    bars: tuple[GrooveBar, ...]
    exchange: GrooveExchange | None = field(default=None, metadata={"omit_none": True})
