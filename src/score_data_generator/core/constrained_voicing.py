"""Typed selected lane/bridge plan on the common musical Score."""
from dataclasses import dataclass,field
from fractions import Fraction
from .voicing import VoicingPolicy
from .music_types import WrittenPitch
from score_data_generator.notation.path_sampling import PathSamplingResult

@dataclass(frozen=True,slots=True)
class PrincipalVoicing:
    voicing: VoicingPolicy|None = field(default=None,metadata={'omit_none':True})

@dataclass(frozen=True,slots=True)
class DegreeOccurrence:
    lane_id: str
    degree: int
    octave_offset: int

@dataclass(frozen=True,slots=True)
class VoicingSlot:
    voice_id: str
    harmony_ref: str
    placement: str
    occurrences: tuple[DegreeOccurrence,...]
    required_degrees: tuple[int,...]
    register: tuple[int,int]
    lane_order: tuple[str, ...] | None = field(default=None, metadata={'omit_none': True})
    degree_options: tuple[int, ...] | None = field(default=None, metadata={'omit_none': True})
    interior_degrees: tuple[int, ...] | None = field(default=None, metadata={'omit_none': True})
    degree_allocations: tuple[tuple[int, ...], ...] | None = field(default=None, metadata={'omit_none': True})
    placement_options: tuple[str, ...] | None = field(default=None, metadata={'omit_none': True})
    coverage_scope: str | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True,slots=True)
class PassingWindow:
    window_id: str
    voice_id: str
    from_harmony: str
    to_harmony: str
    interior_onsets: tuple[tuple[int,int],...]
    kind: str

@dataclass(frozen=True,slots=True)
class PassingPolicy:
    policy_id: str
    windows: tuple[PassingWindow,...]

@dataclass(frozen=True,slots=True)
class ConstrainedPolicy:
    policy_id: str
    algorithm: str
    principal: PrincipalVoicing
    slots: tuple[VoicingSlot,...]
    passing: PassingPolicy
    search_profile: str | None = field(default=None, metadata={'omit_none': True})
    arrangement_order: str | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True,slots=True)
class LanePitch:
    lane_id: str
    degree: int
    written_pitch: WrittenPitch
    sounding_midi: int

@dataclass(frozen=True,slots=True)
class LaneRealization:
    voice_id: str
    harmony_id: str
    measure_index: int
    onset: Fraction
    end: Fraction
    event_id: str
    note_ids: tuple[str,...]
    precursor: tuple[LanePitch,...]
    final_leaves: tuple[LanePitch,...]
    moved_lane: str|None
    candidate_count: int

@dataclass(frozen=True,slots=True)
class PassingRealization:
    window_id: str
    function: str
    from_harmony: str
    to_harmony: str
    anchor_event_ids: tuple[str,str]
    interior_event_ids: tuple[str,...]
    interior_note_ids: tuple[str,...]

@dataclass(frozen=True,slots=True)
class OptimizationReceipt:
    algorithm: str
    path: tuple[int,...]
    total_cost: int
    layer_state_counts: tuple[int,...]
    total_states: int
    checked_transitions: int
    legal_transitions: int
    initial_cost: int
    terminal_cost: int
    tie_break: str

@dataclass(frozen=True,slots=True)
class ConstrainedVoicingPlan:
    policy: ConstrainedPolicy
    realizations: tuple[LaneRealization,...]
    passings: tuple[PassingRealization,...]
    optimization: OptimizationReceipt | None = field(default=None, metadata={'omit_none': True})
    texture_groups: tuple['VoicedTextureGroup', ...] | None = field(default=None, metadata={'omit_none': True})
    sampling: PathSamplingResult | None = field(default=None, metadata={'omit_none': True})

    def __post_init__(self):
        if (self.optimization is None) == (self.sampling is None):
            raise ValueError('CONSTRAINED_SELECTION_RECEIPT_AUTHORITY')

    def as_mapping(self):
        from dataclasses import fields
        from .wire import json_value
        from score_data_generator.notation.path_sampling import result_mapping
        row = {item.name: json_value(getattr(self, item.name)) for item in fields(self)
            if item.name != 'sampling' and getattr(self, item.name) is not None}
        if self.sampling is not None:
            row['sampling'] = result_mapping(self.sampling, policy=row['policy'])
        return row

@dataclass(frozen=True,slots=True)
class VoicedTextureGroup:
    voice_id: str
    measure_index: int
    onset: Fraction
    end: Fraction
    event_ids: tuple[str, ...]
    lane_ids: tuple[str, ...]
