"""Immutable typed piano hand annotations; absent on historical wire sources."""
from dataclasses import dataclass
from copy import deepcopy


@dataclass(frozen=True, slots=True)
class HandAnchor:
    measure_index: int
    onset: tuple[int, int]


@dataclass(frozen=True, slots=True)
class HandVoiceDefault:
    voice_id: str
    hand: str


@dataclass(frozen=True, slots=True)
class HandGroupSelection:
    id: str
    hand: str
    voice_id: str
    kind: str
    start: HandAnchor
    end: HandAnchor | None
    leaf_indices: str | tuple[int, ...]
    placement: str


@dataclass(frozen=True, slots=True)
class HandSelection:
    policy_id: str
    coverage: str
    part_id: str
    voice_defaults: tuple[HandVoiceDefault, ...]
    groups: tuple[HandGroupSelection, ...]


@dataclass(frozen=True, slots=True)
class HandAssignment:
    note_id: str
    event_id: str
    voice_id: str
    part_id: str
    semantic_staff: str
    display_staff: str
    hand: str
    group_id: str | None
    provenance: str


@dataclass(frozen=True, slots=True)
class ResolvedHandGroup:
    group_id: str
    hand: str
    voice_id: str
    part_id: str
    kind: str
    placement: str
    event_ids: tuple[str, ...]
    note_ids: tuple[str, ...]
    start_note_id: str
    end_note_id: str
    start: tuple[int, int]
    end: tuple[int, int]
    return_note_id: str | None
    return_hand: str | None


@dataclass(frozen=True, slots=True)
class PianoHandPlan:
    policy_id: str
    selection: HandSelection
    origin_score_id: str
    origin_music_content_key: str
    origin_music_sha256: str
    assignments: tuple[HandAssignment, ...]
    groups: tuple[ResolvedHandGroup, ...]

    @classmethod
    def from_mapping(cls, value):
        from score_data_generator.notation.piano_hand_plan import normalize
        selection = normalize(value['selection'])
        def anchor(row):
            return None if row is None else HandAnchor(row['measure_index'], tuple(row['onset']))
        def group(row):
            return HandGroupSelection(**{**row, 'start': anchor(row['start']), 'end': anchor(row['end']),
                'leaf_indices': row['leaf_indices'] if row['leaf_indices'] == 'all' else tuple(row['leaf_indices'])})
        typed = HandSelection(**{**selection,
            'voice_defaults': tuple(HandVoiceDefault(**r) for r in selection['voice_defaults']),
            'groups': tuple(group(r) for r in selection['groups'])})
        return cls(**{**value, 'selection': typed,
            'assignments': tuple(HandAssignment(**r) for r in value['assignments']),
            'groups': tuple(ResolvedHandGroup(**{**r, **{k: tuple(r[k]) for k in
                ('event_ids', 'note_ids', 'start', 'end')}}) for r in value['groups'])})

    def as_mapping(self):
        from dataclasses import fields, is_dataclass
        def wire(value):
            if is_dataclass(value):
                return {f.name: wire(getattr(value, f.name)) for f in fields(value)}
            if isinstance(value, tuple):
                return [wire(v) for v in value]
            return deepcopy(value)
        return wire(self)
