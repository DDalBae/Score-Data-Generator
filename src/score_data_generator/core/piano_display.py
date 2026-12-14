"""Immutable request and resolved components for piano display notation."""
from dataclasses import dataclass
from .notation_features import TonalState


@dataclass(frozen=True, slots=True)
class DisplayAnchor:
    measure_index: int
    onset: tuple[int, int]


@dataclass(frozen=True, slots=True)
class DisplayClef:
    id: str
    staff_number: int
    at: DisplayAnchor
    clef: str


@dataclass(frozen=True, slots=True)
class DisplayRoute:
    id: str
    voice_id: str
    start: DisplayAnchor
    end: DisplayAnchor
    staff_number: int


@dataclass(frozen=True, slots=True)
class DisplayOttava:
    id: str
    staff_number: int
    start: DisplayAnchor
    end: DisplayAnchor
    octaves: int


@dataclass(frozen=True, slots=True)
class DisplayWindow:
    id: str
    start: DisplayAnchor
    end: DisplayAnchor
    staff_numbers: tuple[int, ...]
    allow_routing: bool
    allow_ottava: bool


@dataclass(frozen=True, slots=True)
class PianoDisplaySelection:
    policy_id: str
    mode: str
    display_seed: int
    clefs: tuple[DisplayClef, ...]
    routes: tuple[DisplayRoute, ...]
    ottavas: tuple[DisplayOttava, ...]
    windows: tuple[DisplayWindow, ...]

    @classmethod
    def from_mapping(cls, value):
        from .wire import _wire_value
        from score_data_generator.notation.piano_display import normalize
        return _wire_value(cls, normalize(value), 'piano_display')

    def as_mapping(self):
        from .wire import json_value
        return json_value(self)

    def validate(self):
        from score_data_generator.notation.piano_display import normalize
        if normalize(self.as_mapping()) != self.as_mapping():
            raise ValueError('PIANO_DISPLAY_NONCANONICAL_SELECTION')


@dataclass(frozen=True, slots=True)
class DisplayProgram:
    clefs: tuple[DisplayClef, ...]
    routes: tuple[DisplayRoute, ...]
    ottavas: tuple[DisplayOttava, ...]


@dataclass(frozen=True, slots=True)
class DisplayEventRoute:
    event_id: str
    origin_display_staff_id: str
    display_staff_id: str


@dataclass(frozen=True, slots=True)
class DisplayControlOwner:
    control_id: str
    origin_staff_id: str
    staff_id: str


@dataclass(frozen=True, slots=True)
class DisplayRelationOwner:
    relation_id: str
    origin_staff_id: str
    staff_id: str


@dataclass(frozen=True, slots=True)
class DisplayOttavaSpan:
    relation_id: str
    staff_id: str
    start: tuple[int, int]
    end: tuple[int, int]
    octaves: int
    event_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DisplaySearch:
    status: str
    expanded_states: int
    candidate_count: int
    selected_index: int
    cost: tuple[int, ...]
    candidate_program_sha256: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LedgerMetrics:
    maximum: int
    excess_sum: int
    note_leaves: int
    four_plus_leaves: int
    longest_four_plus_run: int


@dataclass(frozen=True, slots=True)
class DisplayLedger:
    before: LedgerMetrics
    after: LedgerMetrics


@dataclass(frozen=True, slots=True)
class PianoDisplayPlan:
    policy_id: str
    selection: PianoDisplaySelection
    origin_score_id: str
    origin_document_id: str
    origin_semantic_sha256: str
    origin_music_content_key: str
    origin_state_timeline: tuple[TonalState, ...]
    program: DisplayProgram
    event_routes: tuple[DisplayEventRoute, ...]
    control_owners: tuple[DisplayControlOwner, ...]
    relation_owners: tuple[DisplayRelationOwner, ...]
    ottava_spans: tuple[DisplayOttavaSpan, ...]
    search: DisplaySearch
    ledger: DisplayLedger

    @classmethod
    def from_mapping(cls, value):
        from .wire import _wire_value
        result = _wire_value(cls, value, 'piano_display_plan')
        result.selection.validate()
        return result

    def as_mapping(self):
        from .wire import json_value
        return json_value(self)
