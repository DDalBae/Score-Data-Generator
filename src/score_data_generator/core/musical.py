"""Typed bounded harmony, phrase and metronome meaning, independent of ink."""
from dataclasses import dataclass, field
from .music_features import MetricTempoRelation
from fractions import Fraction
from score_data_generator.core.time_controls import TimeAnchor, TimeControl

QUALITIES = ("major", "minor", "dominant7", "major7", "minor7", "diminished", "sus4")
QUALITY_INTERVALS = {"major": (0, 4, 7), "minor": (0, 3, 7), "dominant7": (0, 4, 7, 10),
    "major7": (0, 4, 7, 11), "minor7": (0, 3, 7, 10), "diminished": (0, 3, 6), "sus4": (0, 5, 7)}


@dataclass(frozen=True, slots=True)
class Harmony:
    harmony_id: str
    anchor: TimeAnchor
    duration: Fraction
    root_step: str
    root_alter: int
    quality: str
    extension: int | None = None
    bass_step: str | None = None
    bass_alter: int = 0
    scope: str = "global"
    display: bool = True
    spelling_policy: str = "concert_basic_latin_v1"


@dataclass(frozen=True, slots=True)
class ScopedTimeControl(TimeControl):
    scope: str = "global"
    beat_unit: int = 4
    beat_dots: int = 0
    metronome_bpm: int | None = None
    display_policy: str = "native_metrend_quarter_glyph_v1"

    @property
    def quarter_equivalent_bpm(self):
        from .metronome import quarter_equivalent
        return quarter_equivalent(self.beat_unit, self.beat_dots, self.metronome_bpm)


@dataclass(frozen=True, slots=True)
class AnchoredTempoControl(ScopedTimeControl):
    return_to_control_id: str | None = None


@dataclass(frozen=True, slots=True)
class MetricTempoControl(AnchoredTempoControl):
    timeline_policy: str = 'anchored-tempo-curve-v2'
    metric_relation: MetricTempoRelation | None = field(default=None, metadata={'omit_none':True})


@dataclass(frozen=True, slots=True)
class PhraseVoice:
    voice_id: str
    role: str
    motive_id: str
    entry_measure: int
    rest_measures: tuple[int, ...]
    reentry_measures: tuple[int, ...]
    rhythm_transform: str
    register_direction: str = "none"
    minimum_consecutive_ledger_events: int = 0
    entry_onset: Fraction = Fraction(0)


@dataclass(frozen=True, slots=True)
class PhrasePlan:
    component_seed: int
    texture: str
    motive_id: str
    motive_degrees: tuple[int, ...]
    harmony_ids: tuple[str, ...]
    voices: tuple[PhraseVoice, ...]
    grammar_version: str = "musical-role-phrase-v1"
    ledger_policy: str = "consecutive_events_all_chord_notes_eligible_rest_or_tie_breaks_v1"


def harmony_text(harmony):
    from score_data_generator.notation.structured_harmony import SUPPORTED_POLICIES
    if getattr(harmony, "semantic_policy", None) in SUPPORTED_POLICIES:
        from .wire import json_value
        from score_data_generator.notation.structured_harmony import text_for
        row = {k: getattr(harmony, k) for k in ("root_step", "root_alter", "bass_step", "bass_alter",
            "harmony_kind", "quality", "suffix_convention")}
        row["degrees"] = json_value(harmony.degrees)
        return text_for(row, policy_id=harmony.semantic_policy)
    from score_data_generator.notation.structured_harmony import SUFFIXES
    def spelling(step, alter):
        return step.upper() + {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}[alter]
    suffix = SUFFIXES['letters'][harmony.quality]
    return spelling(harmony.root_step, harmony.root_alter) + suffix + (
        "/" + spelling(harmony.bass_step, harmony.bass_alter) if harmony.bass_step else "")
