"""Typed, pitch-unspecified rhythmic instructions and explicit realization lineage."""
from dataclasses import dataclass
from .music_types import WrittenPitch


@dataclass(frozen=True, slots=True)
class RhythmSlashPolicy:
    policy_id: str
    part_id: str
    voice_id: str
    measures: tuple[int, ...]
    display_staff_step: int
    origin_music_sha256: str
    origin_preserved_music_sha256: str


@dataclass(frozen=True, slots=True)
class RhythmPitchAssignment:
    event_id: str
    notes: tuple[WrittenPitch, ...]


@dataclass(frozen=True, slots=True)
class RhythmRealization:
    policy_id: str
    pitches: tuple[RhythmPitchAssignment, ...]


@dataclass(frozen=True, slots=True)
class RhythmSlashBinding:
    event_id: str
    original_kind: str
    original_note_ids: tuple[str, ...]
    harmony_id: str


@dataclass(frozen=True, slots=True)
class RhythmSlashPlan:
    policy: RhythmSlashPolicy
    status: str
    origin_score_id: str
    origin_music_key: str
    origin_music_sha256: str
    chart_score_id: str
    bindings: tuple[RhythmSlashBinding, ...]
    realization: RhythmRealization | None
    preserved_music_sha256: str
