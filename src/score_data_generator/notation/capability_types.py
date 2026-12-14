"""Portable typed instrument/role facts shared by Score and reader boundaries."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CapabilityPart:
    part_id: str
    instrument_id: str
    role: str
    pitch_kind: str
    written_range: tuple[int, int] | None
    sounding_range: tuple[int, int] | None
    chromatic_transposition: int
    diatonic_transposition: int
    clef: str
    capabilities: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CapabilityRoute:
    policy_id: str
    logical_family: str
    wire_family: str
    parts: tuple[CapabilityPart, ...]
    roles: tuple[str, ...]
    grades: tuple[str, ...]
    body_measures: tuple[int, ...]
    meters: tuple[tuple[int, int], ...]
    views: tuple[str, ...]
