"""Explicit functional intent and actual event witnesses, independent of layout."""
from dataclasses import dataclass, field
from .advanced_tonality import HarmonicProduction, AutomaticModulationIntent


@dataclass(frozen=True, slots=True)
class FunctionalInterval:
    harmony_ref: str
    section_ref: str
    measure_index: int
    onset: tuple[int, int]
    duration: tuple[int, int]
    degree: int
    seventh: bool
    function: str
    production: str
    advanced: HarmonicProduction | None = field(default=None, metadata={'omit_none': True})
    collection: str | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class CadenceGoal:
    section_ref: str
    kind: str
    from_harmony: str
    to_harmony: str


@dataclass(frozen=True, slots=True)
class SuspensionIntent:
    voice_id: str
    from_measure: int
    from_harmony: str
    to_harmony: str
    kind: str | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class PedalIntent:
    voice_id: str
    start_measure: int
    harmonies: tuple[str,str,str]


@dataclass(frozen=True, slots=True)
class TonalIntent:
    policy_id: str
    style: str
    intervals: tuple[FunctionalInterval, ...]
    cadences: tuple[CadenceGoal, ...]
    suspensions: tuple[SuspensionIntent, ...]
    modulation: AutomaticModulationIntent | None = field(default=None, metadata={'omit_none': True})
    pedals: tuple[PedalIntent,...] | None = field(default=None, metadata={'omit_none': True})
