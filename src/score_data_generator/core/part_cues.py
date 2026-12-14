"""Typed printed-reference overlay belonging exclusively to a ScoreView."""
from dataclasses import dataclass, fields

from .music_types import WrittenPitch, NotatedDuration, BeamBreak
from .wire import _wire_value, json_value


@dataclass(frozen=True, slots=True)
class CueWindowSelection:
    id: str
    donor_part_index: int
    donor_voice_index: int
    start_measure: int
    end_measure: int


@dataclass(frozen=True, slots=True)
class CueSelection:
    policy_id: str
    target_part_index: int
    cue_scale: float
    windows: tuple[CueWindowSelection, ...]


@dataclass(frozen=True, slots=True)
class CueNoteReference:
    cue_note_id: str
    donor_note_id: str
    donor_written_pitch: WrittenPitch
    sounding_pitch: WrittenPitch
    sounding_midi: int
    written_pitch: WrittenPitch
    visible_accidental: str | None


@dataclass(frozen=True, slots=True)
class CueEventReference:
    cue_event_id: str
    donor_event_id: str
    measure_id: str
    measure_index: int
    onset: tuple[int, int]
    duration: tuple[int, int]
    notated_duration: NotatedDuration
    kind: str
    donor_state_id: str
    target_state_id: str
    donor_transposition_semitones: int
    donor_transposition_diatonic: int
    target_transposition_semitones: int
    target_transposition_diatonic: int
    cue_beam_id: str | None
    notes: tuple[CueNoteReference, ...]


@dataclass(frozen=True, slots=True)
class CueRelationReference:
    cue_relation_id: str
    donor_relation_id: str
    kind: str
    event_ids: tuple[str, ...]
    note_ids: tuple[str, ...]
    beam_levels: tuple[int, ...]
    breaks: tuple[BeamBreak, ...]


@dataclass(frozen=True, slots=True)
class CueWindow:
    id: str
    cue_id: str
    donor_part_id: str
    donor_staff_id: str
    donor_voice_id: str
    label: str
    start_measure: int
    end_measure: int
    target_rest_event_ids: tuple[str, ...]
    events: tuple[CueEventReference, ...]
    relations: tuple[CueRelationReference, ...]


@dataclass(frozen=True, slots=True)
class PartCueOverlay:
    policy_id: str
    role: str
    cue_scale: float
    source_score_id: str
    source_semantic_sha256: str
    view_id: str
    selection: CueSelection
    target_part_id: str
    target_staff_id: str
    target_voice_id: str
    cue_layer_number: int
    windows: tuple[CueWindow, ...]

    @classmethod
    def from_mapping(cls, value):
        from score_data_generator.notation.part_cue_overlay import normalize, SCALE, require
        require(type(value) is dict and set(value) == {f.name for f in fields(cls)}, 'OVERLAY_FIELDS')
        require(type(value['cue_scale']) is float and value['cue_scale'] == SCALE, 'POLICY_OR_SCALE')
        selection = normalize(value['selection'])
        require(selection == value['selection'], 'SELECTION_CANONICAL')
        typed = CueSelection(**{**selection, 'windows': _wire_value(tuple[CueWindowSelection, ...], selection['windows'], 'cue.selection.windows')})
        decoded = {f.name: _wire_value(f.type, value[f.name], 'cue.' + f.name)
            for f in fields(cls) if f.name not in {'cue_scale', 'selection'}}
        return cls(**decoded, cue_scale=SCALE, selection=typed)

    def as_mapping(self):
        return json_value(self)
