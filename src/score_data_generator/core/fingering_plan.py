"""Immutable selected piano finger assignments and their canonical source receipt."""
from dataclasses import dataclass

from .piano_hand_plan import HandAnchor


@dataclass(frozen=True, slots=True)
class DeclaredFinger:
    id: str
    voice_id: str
    at: HandAnchor
    leaf_index: int
    hand: str
    digit: int
    placement: str


@dataclass(frozen=True, slots=True)
class FingerWindow:
    id: str
    mode: str
    hand: str
    start: HandAnchor
    end: HandAnchor
    finger_seed: int
    placement: str


@dataclass(frozen=True, slots=True)
class FingerBracket:
    id: str
    voice_id: str
    at: HandAnchor
    hand: str
    leaf_indices: tuple[int, ...]
    side: str


@dataclass(frozen=True, slots=True)
class FingeringSelection:
    policy_id: str
    coverage: str
    part_id: str
    declared: tuple[DeclaredFinger, ...]
    windows: tuple[FingerWindow, ...]
    brackets: tuple[FingerBracket, ...]


@dataclass(frozen=True, slots=True)
class FingerAssignment:
    note_id: str
    event_id: str
    voice_id: str
    part_id: str
    semantic_staff_id: str
    display_staff_id: str
    hand: str
    digit: int
    chain_start_note_id: str
    start: tuple[int, int]
    end: tuple[int, int]
    provenance: str
    window_id: str | None


@dataclass(frozen=True, slots=True)
class FingerKey:
    midi: int
    digit: int


@dataclass(frozen=True, slots=True)
class ResolvedFingerWindow:
    window_id: str
    hand: str
    start: tuple[int, int]
    end: tuple[int, int]
    note_ids: tuple[str, ...]
    carry_in_note_ids: tuple[str, ...]
    unknown_note_ids: tuple[str, ...]
    coverage: str
    keys: tuple[int, ...]
    key_fingers: tuple[FingerKey, ...]
    candidate_count: int
    candidate_index: int


@dataclass(frozen=True, slots=True)
class FingerControl:
    control_id: str
    note_id: str
    event_id: str
    voice_id: str
    part_id: str
    semantic_staff_id: str
    display_staff_id: str
    hand: str
    digit: int
    placement: str
    provenance: str
    window_id: str | None
    sparse: bool


@dataclass(frozen=True, slots=True)
class ResolvedFingerGroup:
    group_id: str
    event_id: str
    note_ids: tuple[str, ...]
    control_ids: tuple[str, ...]
    hand: str
    voice_id: str
    part_id: str
    semantic_staff_id: str
    display_staff_id: str
    side: str


@dataclass(frozen=True, slots=True)
class FingeringPlan:
    policy_id: str
    selection: FingeringSelection
    origin_score_id: str
    origin_music_content_key: str
    origin_music_sha256: str
    assignments: tuple[FingerAssignment, ...]
    windows: tuple[ResolvedFingerWindow, ...]
    controls: tuple[FingerControl, ...]
    groups: tuple[ResolvedFingerGroup, ...]

    @classmethod
    def from_mapping(cls, value):
        from score_data_generator.notation.fingering_plan import normalize
        from .wire import _wire_value
        if type(value) is not dict or value.get('selection') != normalize(value.get('selection')):
            raise ValueError('FINGERING_NONCANONICAL_SELECTION')
        return _wire_value(cls, value, 'fingering_plan')

    def as_mapping(self):
        from .wire import json_value
        return json_value(self)
