"""Typed source alternatives; auxiliary print surfaces never become players."""
from dataclasses import dataclass

from .event_types import PitchedEvent
from .music_types import WrittenPitch, Relation
from .wire import _wire_value, json_value
from score_data_generator.notation.ossia import OssiaDisplay, normalize, display_policy


@dataclass(frozen=True, slots=True)
class OssiaAnchor:
    measure: int
    onset: tuple[int, int]


@dataclass(frozen=True, slots=True)
class OssiaEventSelection:
    id: str
    voice_id: str
    measure: int
    onset: tuple[int, int]
    base: int
    dots: int
    pitches: tuple[WrittenPitch, ...]


@dataclass(frozen=True, slots=True)
class OssiaRelationSelection:
    id: str
    kind: str
    event_ids: tuple[str, ...]
    value: str | None


@dataclass(frozen=True, slots=True)
class OssiaAlternativeSelection:
    id: str
    label: str
    events: tuple[OssiaEventSelection, ...]
    relations: tuple[OssiaRelationSelection, ...]


@dataclass(frozen=True, slots=True)
class OssiaEndpointSelection:
    alternative_id: str
    body_note_id: str
    alternative_event_id: str
    note_index: int


@dataclass(frozen=True, slots=True)
class OssiaWindowSelection:
    id: str
    host_part_index: int
    voice_ids: tuple[str, ...]
    start: OssiaAnchor
    end: OssiaAnchor
    alternatives: tuple[OssiaAlternativeSelection, ...]
    endpoint_mappings: tuple[OssiaEndpointSelection, ...]


@dataclass(frozen=True, slots=True)
class OssiaSelection:
    policy_id: str
    windows: tuple[OssiaWindowSelection, ...]


@dataclass(frozen=True, slots=True)
class OssiaEndpoint:
    body_note_id: str
    alternative_note_id: str


@dataclass(frozen=True, slots=True)
class OssiaAlternative:
    alternative_id: str
    label: str
    events: tuple[PitchedEvent, ...]
    relations: tuple[Relation, ...]
    endpoint_mappings: tuple[OssiaEndpoint, ...]


@dataclass(frozen=True, slots=True)
class OssiaWindow:
    window_id: str
    host_part_id: str
    host_voice_ids: tuple[str, ...]
    host_staff_ids: tuple[str, ...]
    start: OssiaAnchor
    end: OssiaAnchor
    start_time: tuple[int, int]
    end_time: tuple[int, int]
    body_event_ids: tuple[str, ...]
    crossing_relation_ids: tuple[str, ...]
    alternatives: tuple[OssiaAlternative, ...]
    performance_choice: str


@dataclass(frozen=True, slots=True)
class OssiaPlan:
    policy_id: str
    selection: OssiaSelection
    display: OssiaDisplay
    body_music_sha256: str
    windows: tuple[OssiaWindow, ...]

    @classmethod
    def from_mapping(cls, value):
        normalize(value['selection'])
        display_policy(value['display'], value['selection'])
        return _wire_value(cls, value, 'score.ossia_plan')

    def as_mapping(self):
        return json_value(self)
