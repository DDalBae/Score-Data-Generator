"""Optional typed part/bar packet selection; old grammar wires stay unchanged."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PartRhythmBar:
    measure_index: int
    cells: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PartRhythmPart:
    part_id: str
    bars: tuple[PartRhythmBar, ...]


@dataclass(frozen=True, slots=True)
class PartRhythmPlan:
    policy_id: str
    parts: tuple[PartRhythmPart, ...]


@dataclass(frozen=True, slots=True)
class AutomaticPartRhythmPlan(PartRhythmPlan):
    selection_seed: int


@dataclass(frozen=True, slots=True)
class PartSilenceWindow:
    part_id: str
    start_measure: int
    end_measure: int


@dataclass(frozen=True, slots=True)
class PartSilenceWindows:
    policy_id: str
    windows: tuple[PartSilenceWindow, ...]


@dataclass(frozen=True, slots=True)
class SilentAutomaticPartRhythmPlan(AutomaticPartRhythmPlan):
    silence_windows: PartSilenceWindows
