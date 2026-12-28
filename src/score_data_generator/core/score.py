"""One immutable semantic score composed from typed feature owners.

The wire codec owns the current field shapes. Feature profiles govern current
validation and execution without a hierarchy of milestone score classes.
"""
from score_data_generator.dataset.validation_session import source_validation_scope
from dataclasses import dataclass

from score_data_generator.contracts import canonical_sha256
from .event_types import MeasureRest, PitchedEvent, UnpitchedEvent
from .music_types import Event, Measure, NotationState, Part, Relation, Staff, Voice
from .notation_features import DisplayMeasure, TonalState
from .score_features import (GroupedFeatures, MusicalFeatures, NotationFeatures,
                             PercussionFeatures, ScoreProfile)
from .topology import EnsemblePart, TypedStaff, PartVoice
from .temporal import LocalTimeDomain, CadenzaTimeDomain, PartClockDomain
from .rhythm_slash import RhythmSlashPlan
from .register_plan import RegisterPlan
from .score_variation import ScoreVariationPlan
from .piano_hand_plan import PianoHandPlan
from .fingering_plan import FingeringPlan
from .piano_display import PianoDisplayPlan
from .ossia import OssiaPlan
from .ensemble_context import EnsembleContext
from score_data_generator.contracts.composition_strategy import ProceduralStrategyPlan


@dataclass(frozen=True, slots=True)
class Score:
    score_id: str
    document_id: str
    input_plan_id: str
    seed: int
    family: str
    split: str
    parts: tuple[Part | EnsemblePart, ...]
    staves: tuple[Staff | TypedStaff, ...]
    voices: tuple[Voice | PartVoice, ...]
    measures: tuple[Measure | DisplayMeasure, ...]
    events: tuple[Event | PitchedEvent | UnpitchedEvent | MeasureRest, ...]
    state_timeline: tuple[NotationState | TonalState, ...]
    relations: tuple[Relation, ...]
    accidental_policy: str = "per_voice_display_staff_octave_bar_v1"
    profile: ScoreProfile = ScoreProfile.POLYPHONIC
    notation: NotationFeatures | None = None
    grouping: GroupedFeatures | None = None
    musical: MusicalFeatures | None = None
    percussion: PercussionFeatures | None = None
    temporal_domain: LocalTimeDomain | CadenzaTimeDomain | PartClockDomain | None = None
    rhythm_slash: RhythmSlashPlan | None = None
    register_plan: RegisterPlan | None = None
    score_variation: ScoreVariationPlan | None = None
    piano_hand_plan: PianoHandPlan | None = None
    fingering_plan: FingeringPlan | None = None
    piano_display_plan: PianoDisplayPlan | None = None
    ossia_plan: OssiaPlan | None = None
    ensemble_context: EnsembleContext | None = None
    composition_strategy: ProceduralStrategyPlan | None = None

    def as_mapping(self):
        from .score_codec import encode_score
        return encode_score(self)

    @property
    def measure_repeats(self):
        return self.musical.measure_repeats if self.musical is not None else self.percussion.measure_repeats if self.percussion is not None else None

    @classmethod
    def from_mapping(cls, value):
        from .score_codec import decode_score
        return decode_score(value)

    @property
    def semantic_sha256(self):
        return canonical_sha256(self.as_mapping())

    @source_validation_scope()
    def validate(self):
        # Own one immutable wire snapshot in this call. Each validator gets
        # isolated nested containers; none can mutate a later check or Score.
        # JSON decoding is substantially cheaper than recursive Python copies.
        # This is an input snapshot, never a persisted validation claim.
        import json
        from score_data_generator.contracts import canonical_json_bytes
        snapshot = None
        def mapping():
            nonlocal snapshot
            if snapshot is None:
                snapshot = canonical_json_bytes(self.as_mapping())
            return json.loads(snapshot)

        if (self.musical is not None and self.musical.composition is not None
                and self.musical.composition.resolved_presentation.staff_clefs is not None):
            from score_data_generator.notation.register_reading import check_readings
            check_readings(mapping())
        if self.composition_strategy is not None:
            if type(self.composition_strategy) is not ProceduralStrategyPlan or self.profile is not ScoreProfile.MUSICAL:
                raise ValueError('COMPOSITION_STRATEGY_TYPED_SCORE')
            from score_data_generator.dataset.composition_strategy import validate_source
            validate_source(mapping())
        if self.ensemble_context is not None:
            if type(self.ensemble_context) is not EnsembleContext or self.profile is not ScoreProfile.MUSICAL:
                raise ValueError('ENSEMBLE_CONTEXT_TYPED_SOURCE_REQUIRED')
            from score_data_generator.dataset.ensemble_context import validate_source
            validate_source(mapping())
        if self.ossia_plan is not None:
            if type(self.ossia_plan) is not OssiaPlan or self.profile is not ScoreProfile.MUSICAL:
                raise ValueError('OSSIA_TYPED_SOURCE_REQUIRED')
            from score_data_generator.notation.ossia import validate_source
            validate_source(mapping())
        presentation = getattr(getattr(self.musical, 'composition', None), 'resolved_presentation', None)
        if getattr(presentation, 'adaptive_staff_gap', None) is not None:
            from score_data_generator.notation.adaptive_staff_gap import validate_source
            validate_source(mapping())
        if (self.piano_display_plan is None and self.musical is not None and self.musical.composition is not None
                and self.musical.composition.resolved_presentation.piano_display is not None):
            raise ValueError('PIANO_DISPLAY_MISSING_PLAN')
        if self.piano_display_plan is not None:
            if (type(self.piano_display_plan) is not PianoDisplayPlan or self.profile is not ScoreProfile.MUSICAL
                    or self.temporal_domain is not None):
                raise ValueError('PIANO_DISPLAY_TYPED_SCOPE')
            from score_data_generator.notation.piano_display import origin_source
            # Every old domain and provenance guard runs against the exact
            # recovered source. The displayed source then passes actual core
            # pitch/state/group/control checks in its new notation context.
            Score.from_mapping(origin_source(mapping()))
            from .topology import validate_topology
            from .score_validation import validate_score
            from .notation_validation import validate_expanded_notation
            from .grouped_validation import validate_grouped_additions
            validate_topology(self)
            validate_score(self, expanded=True)
            validate_expanded_notation(self)
            validate_grouped_additions(self)
            return
        if self.fingering_plan is not None:
            if (type(self.fingering_plan) is not FingeringPlan or self.profile is not ScoreProfile.MUSICAL
                    or self.piano_hand_plan is None or self.temporal_domain is not None):
                raise ValueError('FINGERING_PLAN_TYPED_SCOPE')
            from score_data_generator.notation.fingering_plan import validate_source
            validate_source(mapping())
        if self.piano_hand_plan is not None:
            if (type(self.piano_hand_plan) is not PianoHandPlan or self.profile is not ScoreProfile.MUSICAL
                    or self.temporal_domain is not None):
                raise ValueError('PIANO_HAND_PLAN_TYPED_SCOPE')
            from score_data_generator.notation.piano_hand_plan import validate_source
            validate_source(mapping())
        from score_data_generator.dataset.score_variation import validate_source as validate_variation
        validate_variation(mapping())
        from score_data_generator.dataset.register_plan import validate_source as validate_register
        validate_register(mapping())
        if self.register_plan is not None and (type(self.register_plan) is not RegisterPlan
                or not self.profile.is_musical or self.temporal_domain is not None):
            raise ValueError('REGISTER_PLAN_TYPED_SCOPE')
        from score_data_generator.dataset.rhythm_slash import validate_source as validate_rhythm_slash
        validate_rhythm_slash(mapping())
        if self.rhythm_slash is not None and (type(self.rhythm_slash) is not RhythmSlashPlan
                or not self.profile.is_musical or self.temporal_domain is not None):
            raise ValueError('RHYTHM_SLASH_TYPED_COMPONENT_SCOPE')
        if self.temporal_domain is not None:
            from score_data_generator.dataset.local_time import validate_source
            validate_source(mapping())
            if (self.profile is not ScoreProfile.POLYPHONIC or self.measures or
                    any(v is not None for v in (self.notation, self.grouping, self.musical, self.percussion))):
                raise ValueError("TEMPORAL_UNSELECTED_COMPONENT")
            return
        from .score_validation import validate_score
        if not isinstance(self.profile, ScoreProfile):
            raise ValueError("UNSUPPORTED_SCORE_FEATURE_PROFILE")
        expected = ((self.notation, NotationFeatures, self.profile.expanded_notation),
            (self.grouping, GroupedFeatures, self.profile.is_grouped),
            (self.musical, MusicalFeatures, self.profile.is_musical),
            (self.percussion, PercussionFeatures, self.profile.is_percussion))
        if any((type(value) is not kind) if required else value is not None
               for value, kind, required in expected):
            raise ValueError("SCORE_FEATURE_PROFILE_COMPONENT_MISMATCH")
        if self.profile.is_grouped:
            from .topology import validate_topology
            validate_topology(self)
        validate_score(self, expanded=self.profile.expanded_notation)
        if self.profile.is_percussion:
            from .percussion import validate_percussion
            validate_percussion(self)
            if self.measure_repeats is not None:
                from .measure_repeats import VoiceMeasureRepeats, PartMeasureRepeats
                if type(self.measure_repeats) not in (VoiceMeasureRepeats, PartMeasureRepeats):
                    raise ValueError('MEASURE_REPEAT_TYPED_PLAN_REQUIRED')
                from score_data_generator.dataset.measure_repeats import validate_repeat_source
                validate_repeat_source(mapping())
            from score_data_generator.dataset.percussion_groove import validate_source as validate_groove
            validate_groove(mapping())
        if self.profile.expanded_notation:
            from .notation_validation import validate_expanded_notation
            validate_expanded_notation(self)
        if self.profile.is_grouped:
            from .grouped_validation import validate_grouped_additions
            validate_grouped_additions(self)
        if self.profile.is_musical:
            if self.musical.phrase_distribution is not None:
                from .music_features import PhraseDistributionPolicy
                if type(self.musical.phrase_distribution) is not PhraseDistributionPolicy:
                    raise ValueError("PHRASE_DISTRIBUTION_TYPED_POLICY_REQUIRED")
            from score_data_generator.dataset.phrase_distribution import validate_phrase_distribution_source
            validate_phrase_distribution_source(mapping())
            if self.musical.pitch_motion is not None:
                from .music_features import PitchMotionPolicy
                if type(self.musical.pitch_motion) is not PitchMotionPolicy:
                    raise ValueError("PITCH_MOTION_TYPED_POLICY_REQUIRED")
                from score_data_generator.dataset.pitch_motion import validate_pitch_motion_source
                validate_pitch_motion_source(mapping())
            if self.musical.harmony_bass is not None:
                from .harmony_bass import validate_typed_plan
                validate_typed_plan(self.musical.harmony_bass)
            if self.musical.voicing is not None:
                from .voicing import VoicingPlan
                from .constrained_voicing import ConstrainedVoicingPlan
                if type(self.musical.voicing) not in (VoicingPlan, ConstrainedVoicingPlan):
                    raise ValueError('VOICING_TYPED_PLAN_REQUIRED')
            from score_data_generator.dataset.voicing import validate_voicing_source
            validate_voicing_source(mapping())
            from score_data_generator.dataset.harmony_bass import validate_bass_plan
            validate_bass_plan(mapping())
            if self.musical.harmony_response is not None:
                from .music_features import HarmonyResponsePolicy
                if type(self.musical.harmony_response) is not HarmonyResponsePolicy:
                    raise ValueError("HARMONY_RESPONSE_TYPED_POLICY_REQUIRED")
            from score_data_generator.dataset.harmony_response import validate_response_source
            validate_response_source(mapping())
            if self.musical.ensemble_interaction is not None:
                from .ensemble_interaction import validate_interaction
                validate_interaction(self)
            if self.musical.piano_layout is not None:
                from .piano_layout import PianoLayoutPlan
                if type(self.musical.piano_layout) is not PianoLayoutPlan:
                    raise ValueError("PIANO_LAYOUT_TYPED_PLAN_REQUIRED")
            from score_data_generator.dataset.piano_layout import validate_layout_source
            validate_layout_source(mapping())
            if self.musical.measure_repeats is not None:
                from .measure_repeats import MeasureRepeats, VoiceMeasureRepeats
                if type(self.musical.measure_repeats) not in (MeasureRepeats, VoiceMeasureRepeats):
                    raise ValueError("MEASURE_REPEAT_TYPED_PLAN_REQUIRED")
            from score_data_generator.dataset.measure_repeats import validate_repeat_source
            validate_repeat_source(mapping())
            if self.musical.beat_repeats is not None:
                from .beat_repeats import BeatRepeats, MetricBeatRepeats
                if type(self.musical.beat_repeats) not in (BeatRepeats, MetricBeatRepeats):
                    raise ValueError("BEAT_REPEAT_TYPED_PLAN_REQUIRED")
                from score_data_generator.dataset.beat_repeats import validate_repeat_source as validate_beat_repeat_source
                validate_beat_repeat_source(mapping())
            from score_data_generator.dataset.rhythm_section import validate_rhythm_section
            validate_rhythm_section(mapping())
            from score_data_generator.dataset.pedal_timeline import validate_pedal_source
            validate_pedal_source(mapping())
            if self.musical.instrumentation is not None:
                from .instrumentation import validate_instrumentation
                validate_instrumentation(self)
            if self.musical.tablature is not None:
                from .tablature import validate_tablature
                validate_tablature(self)
            if self.musical.instrument_techniques is not None:
                from .instrument_techniques import InstrumentTechniques, ExtendedInstrumentTechniques
                if type(self.musical.instrument_techniques) not in (InstrumentTechniques, ExtendedInstrumentTechniques):
                    raise ValueError("INSTRUMENT_TECHNIQUE_COMPONENT_TYPE")
                from score_data_generator.dataset.instrument_techniques import validate_technique_source
                validate_technique_source(mapping())
            if self.musical.notation is not None:
                from .musical_notation import MusicalNotation
                if type(self.musical.notation) is not MusicalNotation:
                    raise ValueError("MUSICAL_NOTATION_COMPONENT_TYPE")
                from score_data_generator.notation.composable_expressions import source_notation_bars
                self.musical.notation.validate(measure_count=source_notation_bars(mapping()))
                from score_data_generator.notation.spans import validate_span_requests
                validate_span_requests(self)
            from .musical_validation import validate_musical_score
            validate_musical_score(self)
            if self.musical.view_projection is not None:
                from .score_views import validate_view_projection
                validate_view_projection(self)
            from .harmony_display import validate_harmony_displays
            validate_harmony_displays(self)
            if self.musical.grammar_plan is not None:
                from .grammar import validate_grammar
                validate_grammar(self)
            if self.musical.polyphony is not None:
                from .polyphony import PolyphonyPlan, PhrasePolyphonyPlan
                from .accompaniment_patterns import AccompanimentPlan
                from score_data_generator.notation.accompaniment_patterns import POLICIES
                from score_data_generator.dataset.polyphony import validate_polyphony_source
                expected = AccompanimentPlan if getattr(getattr(self.musical.polyphony, "policy", None), "policy_id", None) in POLICIES else PhrasePolyphonyPlan if getattr(getattr(self.musical.polyphony, "policy", None), "policy_id", None) == "sustained-piano-polyphony-v3" else PolyphonyPlan
                if type(self.musical.polyphony) is not expected:
                    raise ValueError("POLYPHONY_TYPED_PLAN_REQUIRED")
                validate_polyphony_source(mapping())

    # Direct domain reads remain convenient; mutation replaces the typed
    # component, and feature availability is always read from the profile.
    @property
    def notation_controls(self):
        return self.notation.controls if self.notation else ()

    @property
    def grace_groups(self):
        return self.notation.graces if self.notation else ()

    @property
    def navigation(self):
        return self.notation.navigation if self.notation else None



    @property
    def staff_groups(self):
        return self.grouping.staff_groups if self.grouping else ()

    @property
    def time_controls(self):
        return self.grouping.time_controls if self.grouping else self.percussion.time_controls if self.percussion else ()

    @property
    def score_kind(self):
        return self.grouping.score_kind if self.grouping else None

    @property
    def notation_capabilities(self):
        return self.grouping.notation_capabilities if self.grouping else ()

    @property
    def harmonies(self):
        return self.musical.harmonies if self.musical else ()

    @property
    def musical_notation(self):
        return self.musical.notation if self.musical else self.percussion.notation if self.percussion else None

    @property
    def harmony_displays(self):
        return self.musical.harmony_displays if self.musical else ()

    @property
    def phrase_plan(self):
        return self.musical.phrase_plan if self.musical else None

    @property
    def view_projection(self):
        return self.musical.view_projection if self.musical else None

    @property
    def kit_map_id(self):
        return self.percussion.kit_map_id if self.percussion else None

    @property
    def sound_kind(self):
        return self.percussion.sound_kind if self.percussion else None
