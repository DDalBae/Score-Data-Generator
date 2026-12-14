"""Typed stable player/instrument/section bindings over the common Score."""
from dataclasses import dataclass
from .wire import _wire_value, json_value
from score_data_generator.notation.ensemble_context import normalize
from .music_types import WrittenPitch


@dataclass(frozen=True, slots=True)
class InstrumentInstance:
    instance_id: str
    instrument_id: str


@dataclass(frozen=True, slots=True)
class InstrumentChange:
    measure_index: int
    onset: tuple[int,int]
    instance_id: str


@dataclass(frozen=True, slots=True)
class Player:
    player_id: str
    part_id: str
    kind: str
    instruments: tuple[InstrumentInstance,...]
    changes: tuple[InstrumentChange,...]
    subgroups: tuple[str,...]


@dataclass(frozen=True, slots=True)
class SectionState:
    player_id: str
    measure_index: int
    mode: str
    active_subgroups: tuple[str,...]


@dataclass(frozen=True, slots=True)
class UnisonWindow:
    leader_part_id: str
    follower_part_id: str
    start_measure: int
    end_measure: int


@dataclass(frozen=True, slots=True)
class EnsembleSelection:
    policy_id: str
    players: tuple[Player,...]
    section_states: tuple[SectionState,...]
    unison_windows: tuple[UnisonWindow,...]


@dataclass(frozen=True, slots=True)
class EnsembleVoiceOwner:
    voice_id: str
    semantic_staff_id: str
    part_id: str
    player_id: str
    subgroup_id: str | None


@dataclass(frozen=True, slots=True)
class EnsembleContext:
    policy_id: str
    selection: EnsembleSelection
    voice_owners: tuple[EnsembleVoiceOwner,...]

    @classmethod
    def from_mapping(cls,value):
        normalize(value['selection'])
        return _wire_value(cls,value,'score.ensemble_context')

    def as_mapping(self):
        return json_value(self)


@dataclass(frozen=True, slots=True)
class CondensingGroup:
    part_ids: tuple[str,...]
    boundaries: tuple[int,...]
    modes: tuple[str,...]


@dataclass(frozen=True, slots=True)
class EnsembleDisplaySelection:
    policy_id: str
    selection: str
    groups: tuple[CondensingGroup,...]
    section_mode: str
    hide_empty: bool


@dataclass(frozen=True, slots=True)
class DisplayPhrase:
    start_measure: int
    end_measure: int
    voice_ids: tuple[str,...]
    mode: str
    reasons: tuple[str,...]


@dataclass(frozen=True, slots=True)
class DisplayBinding:
    voice_id: str
    display_staff_id: str
    layer_number: int
    stem_direction: str | None
    lyric_verse_offset: int


@dataclass(frozen=True, slots=True)
class DisplayMeasure:
    measure_index: int
    voice_bindings: tuple[DisplayBinding,...]


@dataclass(frozen=True, slots=True)
class PrintedNoteOwners:
    carrier_id: str
    pitch: WrittenPitch
    note_ids: tuple[str,...]


@dataclass(frozen=True, slots=True)
class PrintedEventOwners:
    measure_index: int
    mode: str
    carrier_id: str
    event_ids: tuple[str,...]
    notes: tuple[PrintedNoteOwners,...]
    display_staff_id: str
    layer_number: int


@dataclass(frozen=True, slots=True)
class PrintedRelationOwners:
    carrier_id: str
    source_ids: tuple[str,...]


@dataclass(frozen=True, slots=True)
class EnsembleDisplay:
    policy_id: str
    selection: EnsembleDisplaySelection
    phrases: tuple[DisplayPhrase,...]
    measures: tuple[DisplayMeasure,...]
    carriers: tuple[PrintedEventOwners,...]
    relation_carriers: tuple[PrintedRelationOwners,...]

    @classmethod
    def from_mapping(cls,value):
        from score_data_generator.notation.ensemble_context import normalize_display
        normalize_display(value['selection'])
        return _wire_value(cls,value,'score.view_projection.ensemble_display')

    def as_mapping(self):
        return json_value(self)


def effective_part(part, selected, measure, onset):
    """Transient pitch domain; never replace the stable semantic Part owner."""
    from dataclasses import replace
    from .topology import PitchRange
    from score_data_generator.notation.ensemble_context import effective_instrument
    profile = effective_instrument(selected, part.part_id, measure, onset)
    # The initial instance retains a user's narrower declared range. Other
    # explicit instances use their registry contract, never a clipped pitch.
    if profile['instrument_id'] == part.instrument_id:
        return part
    return replace(part, instrument_id=profile['instrument_id'],
        label=profile['label'], abbreviation=profile['abbreviation'], family=profile['family'],
        transposition_semitones=profile['transposition_semitones'],
        transposition_diatonic=profile['transposition_diatonic'],
        declared_range=PitchRange(*profile['written_range'], *profile['sounding_range']))
