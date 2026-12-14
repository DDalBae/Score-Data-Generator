"""Cohesive typed score features selected by an explicit semantic profile."""
from dataclasses import dataclass
from .music_features import PhraseDistributionPolicy, MusicCompositionPlan, HarmonyResponsePolicy, TempoTimelinePolicy, AnchoredTempoPolicy, AnchoredTempoPolicyV2
from enum import Enum

from .musical import Harmony, PhrasePlan, ScopedTimeControl, AnchoredTempoControl
from .musical_notation import MusicalNotation
from .harmony_display import HarmonyDisplay
from .grammar import GrammarPlan
from .navigation import RepeatNavigation
from .notation_features import GraceGroup, NotationControl
from score_data_generator.notation.percussion_grace import UnpitchedGracePlan
from score_data_generator.notation.percussion_techniques import HitTechniquePlan
from .score_views import ScoreView
from .time_controls import TimeControl
from .topology import StaffGroup
from .instrumentation import Instrumentation
from .tablature import TabFeatures
from .instrument_techniques import InstrumentTechniques, ExtendedInstrumentTechniques
from .polyphony import PolyphonyPlan
from .accompaniment_patterns import AccompanimentPlan
from score_data_generator.notation.rhythm_section import RhythmSectionPlan
from .pedal_timeline import PedalTimeline
from .structured_harmony import StructuredHarmonyPlan
from .measure_repeats import MeasureRepeats, VoiceMeasureRepeats, PartMeasureRepeats
from .percussion_groove import GroovePlan
from .beat_repeats import BeatRepeats, MetricBeatRepeats
from .piano_layout import PianoLayoutPlan
from .ensemble_interaction import EnsembleInteractionPlan
from .harmony_bass import HarmonyBassPlan
from .voicing import VoicingPlan
from .constrained_voicing import ConstrainedVoicingPlan
from .music_features import PitchMotionPolicy


class ScoreProfile(Enum):
    POLYPHONIC = "polyphonic"
    NOTATED = "notated"
    VOCAL = "vocal"
    PERCUSSION = "unpitched"
    GROUPED = "grouped"
    MUSICAL = "musical"

    @property
    def expanded_notation(self):
        return self is not ScoreProfile.POLYPHONIC



    @property
    def is_grouped(self):
        return self in {ScoreProfile.GROUPED, ScoreProfile.MUSICAL}

    @property
    def is_musical(self):
        return self is ScoreProfile.MUSICAL

    @property
    def is_percussion(self):
        return self is ScoreProfile.PERCUSSION


@dataclass(frozen=True, slots=True)
class NotationFeatures:
    controls: tuple[NotationControl, ...] = ()
    graces: tuple[GraceGroup, ...] = ()
    navigation: RepeatNavigation = RepeatNavigation()




GROUPED_CAPABILITIES = ("grouped_topology", "typed_event_sound", "contextual_mrest",
                      "musical_time_controls")


@dataclass(frozen=True, slots=True)
class GroupedFeatures:
    staff_groups: tuple[StaffGroup, ...] = ()
    time_controls: tuple[TimeControl | ScopedTimeControl | AnchoredTempoControl, ...] = ()
    score_kind: str = "grouped_score"
    notation_capabilities: tuple[str, ...] = GROUPED_CAPABILITIES


@dataclass(frozen=True, slots=True)
class MusicalFeatures:
    harmonies: tuple[Harmony, ...] = ()
    phrase_plan: PhrasePlan | None = None
    view_projection: ScoreView | None = None
    notation: MusicalNotation | None = None
    harmony_displays: tuple[HarmonyDisplay, ...] = ()
    grammar_plan: GrammarPlan | None = None
    instrumentation: Instrumentation | None = None
    tablature: TabFeatures | None = None
    instrument_techniques: InstrumentTechniques | ExtendedInstrumentTechniques | None = None
    polyphony: PolyphonyPlan | AccompanimentPlan | None = None
    rhythm_section: RhythmSectionPlan | None = None
    pedal_timeline: PedalTimeline | None = None
    structured_harmony: StructuredHarmonyPlan | None = None
    measure_repeats: MeasureRepeats | VoiceMeasureRepeats | None = None
    piano_layout: PianoLayoutPlan | None = None
    beat_repeats: BeatRepeats | MetricBeatRepeats | None = None
    ensemble_interaction: EnsembleInteractionPlan | None = None
    composition: MusicCompositionPlan | None = None
    harmony_response: HarmonyResponsePolicy | None = None
    harmony_bass: HarmonyBassPlan | None = None
    tempo_timeline: TempoTimelinePolicy | AnchoredTempoPolicy | AnchoredTempoPolicyV2 | None = None
    voicing: VoicingPlan | ConstrainedVoicingPlan | None = None
    pitch_motion: PitchMotionPolicy | None = None
    phrase_distribution: PhraseDistributionPolicy | None = None


@dataclass(frozen=True, slots=True)
class PercussionFeatures:
    kit_map_id: str = "omr-bounded-drum-kit-v1"
    sound_kind: str = "unpitched"
    grace_plan: UnpitchedGracePlan | None = None
    measure_repeats: MeasureRepeats | VoiceMeasureRepeats | PartMeasureRepeats | None = None
    groove: GroovePlan | None = None
    time_controls: tuple[ScopedTimeControl, ...] = ()
    notation: MusicalNotation | None = None
    technique_plan: HitTechniquePlan | None = None
