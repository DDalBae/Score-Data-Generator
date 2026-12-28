"""Typed selection and pre-event component plan on the common Score."""
from dataclasses import dataclass, field
from .tonal_grammar import TonalIntent
from .music_development import DevelopmentBar, DevelopmentIntent
from .advanced_tonality import AdvancedHarmonySelection

@dataclass(frozen=True, slots=True)
class VariationForm:
    kind: str
    body_lengths: tuple[int, ...] | None

@dataclass(frozen=True, slots=True)
class VariationStreamOffsets:
    structure: int
    motive: int
    rhythm: int
    activity: int
    harmony: int
    register: int
    texture: int
    expression: int
    layout: int
    capture: int

@dataclass(frozen=True, slots=True)
class VariationBatchAddress:
    policy_id: str
    root_seed: int
    slot: int
    ordinal: int
    candidate: int
    kind: str
    form: str
    offsets: VariationStreamOffsets

@dataclass(frozen=True, slots=True)
class RuleStreamOffsets:
    structure: int
    motive: int
    harmony: int
    rhythm: int
    activity: int
    pitch: int
    register: int
    texture: int
    expression: int

@dataclass(frozen=True, slots=True)
class RuleSamplingAddress:
    logical_family: str
    seed_index: int
    candidate_index: int
    harmony_mode: str
    stream_offsets: RuleStreamOffsets
    body_measures: int | None = field(default=None, metadata={'omit_none': True})
    primary_pages: int | None = field(default=None, metadata={'omit_none': True})
    music_style: str | None = field(default=None, metadata={'omit_none': True})
    advanced_harmony: AdvancedHarmonySelection | None = field(default=None, metadata={'omit_none': True})
    variety: 'MusicalVarietySelection | None' = field(default=None, metadata={'omit_none': True})
    voicing_search_profile: str | None = field(default=None, metadata={'omit_none': True})
    prepared_suspension_policy: str | None = field(default=None, metadata={'omit_none': True})
    selection_mode: str | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True, slots=True)
class RepetitionWindow:
    voice_id: str
    start_measure: int
    end_measure: int
    intent: str
    material_section: str | None = field(default=None, metadata={'omit_none': True})
    context_voice_id: str | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True, slots=True)
class MusicalVarietySelection:
    development: bool
    expression: bool
    accompaniment: str
    repetition_windows: tuple[RepetitionWindow, ...]
    texture_palette: tuple[str, ...] | None = field(default=None, metadata={'omit_none': True})
    piano_inner_voice: bool | None = field(default=None, metadata={'omit_none': True})
    phrase_form: str | None = field(default=None, metadata={'omit_none': True})
    selection_mode: str | None = field(default=None, metadata={'omit_none': True})
    phrase_interaction: str | None = field(default=None, metadata={'omit_none': True})
    form_scope: str | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True, slots=True)
class VariationPolicy:
    policy_id: str
    level: str
    variation_seed: int
    register_seed: int
    root_seed: int
    form: VariationForm | None = field(default=None, metadata={'omit_none': True})
    register_style: str | None = field(default=None, metadata={'omit_none': True})
    bass_style: str | None = field(default=None, metadata={'omit_none': True})
    difficulty: str | None = field(default=None, metadata={'omit_none': True})
    batch: VariationBatchAddress | None = field(default=None, metadata={'omit_none': True})
    sampling: RuleSamplingAddress | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True, slots=True)
class VariationSection:
    section_id: str
    start_measure: int
    measure_count: int
    function: str
    origin_index: int | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True, slots=True)
class VariationBar:
    voice_id: str
    measure_index: int
    section_id: str
    reference_section: str
    activity: str
    rhythm_variant: int
    texture: str
    register_band: str
    bass_pattern: str | None = field(default=None, metadata={'omit_none': True})
    part_development: bool | None = field(default=None, metadata={'omit_none': True})
    motion_window: bool | None = field(default=None, metadata={'omit_none': True})
    reserved_roll: bool | None = field(default=None, metadata={'omit_none': True})
    phrase_role: str | None = field(default=None, metadata={'omit_none': True})
    development: DevelopmentBar | None = field(default=None, metadata={'omit_none': True})
    tone_order: str | None = field(default=None, metadata={'omit_none': True})

@dataclass(frozen=True, slots=True)
class ScoreVariationPlan:
    policy: VariationPolicy
    kind: str
    measure_count: int
    meter: tuple[int, int]
    sections: tuple[VariationSection, ...]
    bars: tuple[VariationBar, ...]
    theory: TonalIntent | None = field(default=None, metadata={'omit_none': True})
    development: DevelopmentIntent | None = field(default=None, metadata={'omit_none': True})
