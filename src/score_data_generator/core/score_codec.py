"""Current score wire contract over capability profiles of one typed score model."""
from .event_types import MeasureRest, PitchedEvent, UnpitchedEvent, RhythmOnlyEvent
from .music_types import Event, Measure, NotationState, Part, Relation, Staff, Voice
from .musical import Harmony, PhrasePlan, ScopedTimeControl, AnchoredTempoControl, MetricTempoControl
from .musical_notation import MusicalNotation, encode_notation, decode_notation
from .harmony_display import HarmonyDisplay
from .grammar import GrammarPlan
from .music_features import MusicCompositionPlan
from .instrumentation import Instrumentation
from .tablature import TabFeatures
from .tablature_techniques import encode_tablature, decode_tablature
from .instrument_techniques import InstrumentTechniques, ExtendedInstrumentTechniques
from .polyphony import PolyphonyPlan, PhrasePolyphonyPlan
from score_data_generator.notation.rhythm_section import RhythmSectionPlan
from .pedal_timeline import PedalTimeline
from .navigation import RepeatNavigation
from .notation_features import DisplayMeasure, GraceGroup, NotationControl, TonalState
from .score_features import (GroupedFeatures, MusicalFeatures, NotationFeatures,
                             PercussionFeatures, ScoreProfile)
from .score_views import ScoreView
from .time_controls import TimeControl
from .topology import EnsemblePart, TypedStaff, PartVoice, StaffGroup
from .wire import _wire_payload, _wire_value, json_value


from score_data_generator.contracts.score_schema import score_profile, score_metadata

_COMMON = {"score_id": str, "document_id": str, "input_plan_id": str, "seed": int,
    "family": str, "split": str, "parts": tuple[Part, ...], "staves": tuple[Staff, ...],
    "voices": tuple[Voice, ...], "measures": tuple[Measure, ...], "events": tuple[Event, ...],
    "state_timeline": tuple[NotationState, ...], "relations": tuple[Relation, ...],
    "accidental_policy": str}


def _anchored_time_controls(value):
    if type(value) is not list or any(type(row) is not dict for row in value):
        raise ValueError('TEMPO_CURVE_CONTROL_LIST')
    return tuple(_wire_value(MetricTempoControl if 'timeline_policy' in row else AnchoredTempoControl if 'return_to_control_id' in row else ScopedTimeControl,
        row, f'score.time_controls[{index}]') for index, row in enumerate(value))


def _metadata(profile):
    pitch = "typed_pitched_spelling_and_unpitched_display_locator" if profile.is_grouped else (
        "unpitched_display_position_not_frequency" if profile.is_percussion else
        "display_spelling_plus_explicit_sounding_midi")
    return score_metadata(profile.value) | {"time_unit": "whole_note", "pitch_convention": pitch}


def _field_types(profile):
    fields = dict(_COMMON)
    if profile.expanded_notation:
        fields.update(measures=tuple[DisplayMeasure, ...], state_timeline=tuple[TonalState, ...],
            notation_controls=tuple[NotationControl, ...], grace_groups=tuple[GraceGroup, ...],
            navigation=RepeatNavigation)
    if profile.is_percussion:
        fields.update(events=tuple[UnpitchedEvent, ...], kit_map_id=str, sound_kind=str)
    if profile.is_grouped:
        fields.update(parts=tuple[EnsemblePart, ...], staves=tuple[TypedStaff, ...], voices=tuple[PartVoice, ...],
            staff_groups=tuple[StaffGroup, ...], time_controls=tuple[TimeControl, ...],
            score_kind=str, notation_capabilities=tuple[str, ...])
    if profile.is_musical:
        fields.update(time_controls=tuple[ScopedTimeControl, ...], harmonies=tuple[Harmony, ...],
            phrase_plan=PhrasePlan | None, view_projection=ScoreView | None)
    return fields


def encode_score(score):
    if score.temporal_domain is not None:
        from .temporal_codec import encode
        return encode(score)
    # Only fields belonging to this wire contract are emitted. Empty modern
    # components are never injected into historical canonical identities.
    payload = _metadata(score.profile) | {name: json_value(getattr(score, name))
                                         for name in _field_types(score.profile)}
    if score.rhythm_slash is not None:
        payload['rhythm_slash'] = json_value(score.rhythm_slash)
    if score.composition_strategy is not None:
        payload['composition_strategy'] = json_value(score.composition_strategy)
    if score.register_plan is not None:
        payload['register_plan'] = json_value(score.register_plan)
    if score.score_variation is not None:
        payload['score_variation'] = json_value(score.score_variation)
    if score.piano_hand_plan is not None:
        payload['piano_hand_plan'] = score.piano_hand_plan.as_mapping()
    if score.fingering_plan is not None:
        payload['fingering_plan'] = score.fingering_plan.as_mapping()
    if score.piano_display_plan is not None:
        payload['piano_display_plan'] = score.piano_display_plan.as_mapping()
    if score.ossia_plan is not None:
        payload['ossia_plan'] = score.ossia_plan.as_mapping()
    if score.ensemble_context is not None:
        payload['ensemble_context'] = score.ensemble_context.as_mapping()
    if score.profile.expanded_notation:
        from score_data_generator.notation.spans import encode_control
        payload["notation_controls"] = [encode_control(c) for c in score.notation_controls]
    if score.percussion is not None and score.percussion.grace_plan is not None:
        payload["percussion_grace_plan"] = json_value(score.percussion.grace_plan)
    if score.percussion is not None and score.percussion.technique_plan is not None:
        payload['percussion_technique_plan'] = json_value(score.percussion.technique_plan)
    if score.percussion is not None and score.percussion.measure_repeats is not None:
        payload['measure_repeats'] = json_value(score.percussion.measure_repeats)
    if score.percussion is not None and score.percussion.groove is not None:
        payload['percussion_groove'] = json_value(score.percussion.groove)
        payload['time_controls'] = json_value(score.time_controls)
    if score.musical_notation is not None:
        payload["musical_notation"] = encode_notation(score.musical_notation)
        if score.musical is not None:
            payload["harmony_displays"] = json_value(score.harmony_displays)
    if score.musical is not None and score.musical.grammar_plan is not None:
        payload["grammar_plan"] = json_value(score.musical.grammar_plan)
    if score.musical is not None and score.musical.instrumentation is not None:
        payload["instrumentation"] = json_value(score.musical.instrumentation)
    if score.musical is not None and score.musical.tablature is not None:
        payload["tablature"] = encode_tablature(score.musical.tablature)
    if score.musical is not None and score.musical.instrument_techniques is not None:
        payload["instrument_techniques"] = json_value(score.musical.instrument_techniques)
    if score.musical is not None and score.musical.polyphony is not None:
        payload["polyphony"] = json_value(score.musical.polyphony)
    if score.musical is not None and score.musical.rhythm_section is not None:
        payload["rhythm_section"] = json_value(score.musical.rhythm_section)
    if score.musical is not None and score.musical.pedal_timeline is not None:
        payload["pedal_timeline"] = json_value(score.musical.pedal_timeline)
    if score.musical is not None and score.musical.structured_harmony is not None:
        payload["structured_harmony"] = json_value(score.musical.structured_harmony)
    if score.musical is not None and score.musical.measure_repeats is not None:
        payload["measure_repeats"] = json_value(score.musical.measure_repeats)
    if score.musical is not None and score.musical.beat_repeats is not None:
        payload["beat_repeats"] = json_value(score.musical.beat_repeats)
    if score.musical is not None and score.musical.piano_layout is not None:
        payload["piano_layout"] = json_value(score.musical.piano_layout)
    if score.musical is not None and score.musical.ensemble_interaction is not None:
        payload["ensemble_interaction"] = json_value(score.musical.ensemble_interaction)
    if score.musical is not None and score.musical.composition is not None:
        payload["composition"] = json_value(score.musical.composition)
    if score.musical is not None and score.musical.harmony_response is not None:
        payload["harmony_response"] = json_value(score.musical.harmony_response)
    if score.musical is not None and score.musical.harmony_bass is not None:
        payload["harmony_bass"] = json_value(score.musical.harmony_bass)
    if score.musical is not None and score.musical.phrase_distribution is not None:
        payload["phrase_distribution"] = json_value(score.musical.phrase_distribution)
    if score.musical is not None and score.musical.pitch_motion is not None:
        payload["pitch_motion"] = json_value(score.musical.pitch_motion)
    if score.musical is not None and score.musical.voicing is not None:
        from .constrained_voicing import ConstrainedVoicingPlan
        plan = score.musical.voicing
        payload['voicing'] = plan.as_mapping() if type(plan) is ConstrainedVoicingPlan else json_value(plan)
    if score.musical is not None and score.musical.tempo_timeline is not None:
        payload["tempo_timeline"] = json_value(score.musical.tempo_timeline)
    return payload


def _grouped_events(value, musical):
    if type(value) is not list:
        raise ValueError("MUSICAL_SCORE_FIELDS" if musical else "GROUPED_EVENTS_ARRAY_REQUIRED")
    events = []
    for row in value:
        if type(row) is not dict:
            raise ValueError("GROUPED_EVENT_OBJECT_REQUIRED")
        kind = RhythmOnlyEvent if row.get('kind') == 'rhythm' else MeasureRest if row.get("kind") == "mrest" else {
            "pitched": PitchedEvent, "unpitched": UnpitchedEvent}.get(row.get("sound_kind"))
        if kind is None:
            raise ValueError("MUSICAL_EVENT_DISCRIMINATOR" if musical else "GROUPED_EVENT_DISCRIMINATOR")
        events.append(_wire_value(kind, row, "score.events"))
    return tuple(events)


def _relations(value):
    from .nested_tuplets import NestedTupletRelation, GlobalTupletRelation, GlobalBeamRelation
    if type(value) is not list or any(type(row) is not dict for row in value):
        raise ValueError("SCORE_RELATIONS_ARRAY_REQUIRED")
    return tuple(_wire_value(GlobalBeamRelation if 'fragment_policy' in row else GlobalTupletRelation if 'logical_leaves' in row else NestedTupletRelation if "parent_tuplet_id" in row else Relation,
        row, "score.relations") for row in value)


def _view_projection(value, expected):
    if type(value) is dict and 'ensemble_display' in value:
        from dataclasses import replace
        from .ensemble_context import EnsembleDisplay
        if expected != ScoreView | None:
            raise ValueError('ENSEMBLE_STANDARD_VIEW_REQUIRED')
        plain=_view_projection({k:v for k,v in value.items() if k!='ensemble_display'},expected)
        return replace(plain,ensemble_display=EnsembleDisplay.from_mapping(value['ensemble_display']))
    if type(value) is dict and 'ossia_display' in value:
        from dataclasses import replace
        from .ossia import OssiaDisplay
        if expected != ScoreView | None:
            raise ValueError('OSSIA_STANDARD_VIEW_REQUIRED')
        plain=_view_projection({k:v for k,v in value.items() if k!='ossia_display'},expected)
        return replace(plain,ossia_display=OssiaDisplay.from_mapping(value['ossia_display']))
    if type(value) is dict and 'cue_overlay' in value:
        from dataclasses import replace
        from .part_cues import PartCueOverlay
        if expected != ScoreView | None:
            raise ValueError('PART_CUE_STANDARD_VIEW_REQUIRED')
        plain = _wire_value(ScoreView, {k: v for k, v in value.items() if k != 'cue_overlay'}, 'score.view_projection')
        return replace(plain, cue_overlay=PartCueOverlay.from_mapping(value['cue_overlay']))
    return _wire_value(expected, value, 'score.view_projection')




def decode_score(value):
    profile_name = score_profile(value)
    if profile_name == "local_time":
        from .temporal_codec import decode
        return decode(value)
    from .score import Score
    if type(value) is not dict:
        raise ValueError("EXPECTED_JSON_OBJECT:score")
    profile = ScoreProfile(profile_name)
    payload = _wire_payload(value, _metadata(profile), "score")
    types = _field_types(profile)
    if 'score_variation' in payload:
        from .score_variation import ScoreVariationPlan
        types['score_variation'] = ScoreVariationPlan
    if profile.is_musical and 'rhythm_slash' in payload:
        from .rhythm_slash import RhythmSlashPlan
        types['rhythm_slash'] = RhythmSlashPlan
    if profile.is_musical and 'register_plan' in payload:
        from .register_plan import RegisterPlan
        types['register_plan'] = RegisterPlan
    if profile.is_musical and 'composition_strategy' in payload:
        from score_data_generator.contracts.composition_strategy import ProceduralStrategyPlan
        types['composition_strategy'] = ProceduralStrategyPlan
    if profile.is_musical and 'piano_hand_plan' in payload:
        from .piano_hand_plan import PianoHandPlan
        types['piano_hand_plan'] = PianoHandPlan
    if profile.is_musical and 'fingering_plan' in payload:
        from .fingering_plan import FingeringPlan
        types['fingering_plan'] = FingeringPlan
    if profile.is_musical and 'piano_display_plan' in payload:
        from .piano_display import PianoDisplayPlan
        types['piano_display_plan'] = PianoDisplayPlan
    if profile.is_musical and 'ossia_plan' in payload:
        from .ossia import OssiaPlan
        types['ossia_plan'] = OssiaPlan
    if profile.is_musical and 'ensemble_context' in payload:
        from .ensemble_context import EnsembleContext
        types['ensemble_context'] = EnsembleContext
    if profile.is_percussion and 'percussion_technique_plan' in payload:
        from score_data_generator.notation.percussion_techniques import HitTechniquePlan
        types['percussion_technique_plan'] = HitTechniquePlan
    if profile.is_percussion and "percussion_grace_plan" in payload:
        from score_data_generator.notation.percussion_grace import UnpitchedGracePlan
        from .notation_features import UnpitchedGraceGroup
        types["percussion_grace_plan"] = UnpitchedGracePlan
        types["grace_groups"] = tuple[UnpitchedGraceGroup, ...]
    if profile.is_musical and (payload.get("view_projection") or {}).get("kind") == "compact_satb":
        from .compact_satb import CompactScoreView
        types["view_projection"] = CompactScoreView
    if profile.is_musical and "musical_notation" in payload:
        types.update(musical_notation=MusicalNotation, harmony_displays=tuple[HarmonyDisplay, ...])
    if profile.is_percussion and "musical_notation" in payload:
        types['musical_notation'] = MusicalNotation
    if profile.is_musical and "grammar_plan" in payload:
        types["grammar_plan"] = GrammarPlan
    if profile.is_musical and "composition" in payload:
        types["composition"] = MusicCompositionPlan
    if profile.is_musical and "harmony_response" in payload:
        from .music_features import HarmonyResponsePolicy
        types["harmony_response"] = HarmonyResponsePolicy
    if profile.is_musical and "tempo_timeline" in payload:
        from .music_features import TempoTimelinePolicy
        types["tempo_timeline"] = TempoTimelinePolicy
    if profile.is_musical and "harmony_bass" in payload:
        from .harmony_bass import HarmonyBassPlan
        types["harmony_bass"] = HarmonyBassPlan
    if profile.is_musical and 'phrase_distribution' in payload:
        from .music_features import PhraseDistributionPolicy
        types['phrase_distribution'] = PhraseDistributionPolicy
    if profile.is_musical and 'pitch_motion' in payload:
        from .music_features import PitchMotionPolicy
        types['pitch_motion'] = PitchMotionPolicy
    if profile.is_musical and 'voicing' in payload:
        from .voicing import VoicingPlan
        from .constrained_voicing import ConstrainedVoicingPlan
        from score_data_generator.notation.constrained_voicing import selected
        types['voicing'] = ConstrainedVoicingPlan if selected(payload['voicing'].get('policy')) else VoicingPlan
        if types['voicing'] is ConstrainedVoicingPlan and 'sampling' in payload['voicing']:
            from score_data_generator.notation.path_sampling import result_values
            row = payload['voicing']
            payload['voicing'] = {**row, 'sampling': result_values(row['sampling'], policy=row.get('policy'))}
    if profile.is_musical and "instrumentation" in payload:
        types["instrumentation"] = Instrumentation
    if profile.is_musical and "tablature" in payload:
        types["tablature"] = TabFeatures
    if profile.is_musical and "instrument_techniques" in payload:
        types["instrument_techniques"] = ExtendedInstrumentTechniques if payload["instrument_techniques"].get("policy_id") == "instrument-techniques-v2" else InstrumentTechniques
    if profile.is_musical and "polyphony" in payload:
        from .accompaniment_patterns import AccompanimentPlan
        from score_data_generator.notation.accompaniment_patterns import POLICIES
        polyphony = payload["polyphony"]
        types["polyphony"] = (AccompanimentPlan if type(polyphony) is dict
            and type(polyphony.get("policy")) is dict
            and polyphony["policy"].get("policy_id") in POLICIES else PhrasePolyphonyPlan if type(polyphony) is dict
            and type(polyphony.get("policy")) is dict
            and polyphony["policy"].get("policy_id") == "sustained-piano-polyphony-v3" else PolyphonyPlan)
    if profile.is_musical and "rhythm_section" in payload:
        types["rhythm_section"] = RhythmSectionPlan
    if profile.is_musical and "pedal_timeline" in payload:
        from .pedal_timeline import AxisPedalTimeline
        from score_data_generator.notation.pedal_policy import POLICY_V2 as PEDAL_V2
        types["pedal_timeline"] = AxisPedalTimeline if payload["pedal_timeline"].get("policy_id") == PEDAL_V2 else PedalTimeline
    if (profile.is_musical or profile.is_percussion) and "measure_repeats" in payload:
        from .measure_repeats import MeasureRepeats, VoiceMeasureRepeats, PartMeasureRepeats
        row = payload['measure_repeats']
        types["measure_repeats"] = {'previous-measure-repeat-v2': VoiceMeasureRepeats,
            'previous-measure-repeat-v3': PartMeasureRepeats}.get(row.get('policy', {}).get('policy_id'), MeasureRepeats) if type(row) is dict else MeasureRepeats
    if profile.is_percussion and 'percussion_groove' in payload:
        from .percussion_groove import GroovePlan
        types['percussion_groove'] = GroovePlan
        types['time_controls'] = tuple[ScopedTimeControl, ...]
    if profile.is_musical and "beat_repeats" in payload:
        from .beat_repeats import BeatRepeats, MetricBeatRepeats
        types["beat_repeats"] = (MetricBeatRepeats if payload['beat_repeats']['policy'].get('policy_id')
            == 'previous-beat-repeat-v2' else BeatRepeats)
    if profile.is_musical and "piano_layout" in payload:
        from .piano_layout import PianoLayoutPlan
        types["piano_layout"] = PianoLayoutPlan
    if profile.is_musical and "ensemble_interaction" in payload:
        from .ensemble_interaction import EnsembleInteractionPlan
        types["ensemble_interaction"] = EnsembleInteractionPlan
    if profile.is_musical and "structured_harmony" in payload:
        from .structured_harmony import StructuredHarmonyPlan, PlannedHarmonyPlan
        row = payload["structured_harmony"]
        types["structured_harmony"] = PlannedHarmonyPlan if type(row) is dict and "schedule_policy" in row else StructuredHarmonyPlan
    if set(payload) != set(types):
        if profile.is_grouped:
            raise ValueError("MUSICAL_SCORE_FIELDS" if profile.is_musical else "GROUPED_SCORE_FIELDS")
        raise ValueError("INVALID_OBJECT_KEYS:score:"
            f"missing={sorted(set(types) - set(payload))}:extra={sorted(set(payload) - set(types))}")
    from score_data_generator.notation.spans import decode_control
    from .grammar import decode_grammar_plan
    from .piano_layout import decode_layout
    from .harmony_bass import decode_plan as decode_bass_plan
    from .music_features import decode_tempo_policy
    from .structured_harmony import decode_harmonies
    from score_data_generator.notation.tempo_timeline import curve_selected
    from score_data_generator.notation.sectional_form import selected_v2 as form_v2
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    notation_measures = len(payload.get('measures', ())) if 'composition_strategy' in payload or form_v2(payload) or beat_v2(payload.get('beat_repeats', {}).get('policy')) else 8
    if profile.expanded_notation and type(payload["notation_controls"]) is not list:
        raise ValueError("NOTATION_CONTROLS_ARRAY_REQUIRED")
    decoded = {name: tuple(decode_control(c, f"score.notation_controls[{i}]") for i, c in enumerate(item))
        if name == "notation_controls" else decode_grammar_plan(item) if name == "grammar_plan" else decode_layout(item) if name == "piano_layout" else decode_tablature(item) if name == "tablature" else decode_notation(item, measure_count=notation_measures) if name == "musical_notation" else _grouped_events(item, profile.is_musical)
        if name == "events" and profile.is_grouped else _relations(item) if name == "relations" and profile.is_musical
        else decode_harmonies(item) if name == "harmonies" and profile.is_musical
        else decode_bass_plan(item) if name == 'harmony_bass' and profile.is_musical
        else decode_tempo_policy(item) if name == 'tempo_timeline' and profile.is_musical
        else PianoHandPlan.from_mapping(item) if name == 'piano_hand_plan' and profile.is_musical
        else FingeringPlan.from_mapping(item) if name == 'fingering_plan' and profile.is_musical
        else PianoDisplayPlan.from_mapping(item) if name == 'piano_display_plan' and profile.is_musical
        else OssiaPlan.from_mapping(item) if name == 'ossia_plan' and profile.is_musical
        else EnsembleContext.from_mapping(item) if name == 'ensemble_context' and profile.is_musical
        else _view_projection(item, types[name]) if name == 'view_projection' and profile.is_musical
        else _anchored_time_controls(item)
            if name == 'time_controls' and profile.is_musical and curve_selected(payload.get('tempo_timeline'))
        else _wire_value(types[name], item, "score." + name)
        for name, item in payload.items()}
    components = {}
    if profile.expanded_notation:
        components["notation"] = NotationFeatures(decoded["notation_controls"], decoded["grace_groups"], decoded["navigation"])
    if profile.is_percussion:
        components["percussion"] = PercussionFeatures(decoded["kit_map_id"], decoded["sound_kind"], decoded.get("percussion_grace_plan"), decoded.get('measure_repeats'), decoded.get('percussion_groove'), decoded.get('time_controls', ()), decoded.get('musical_notation'), decoded.get('percussion_technique_plan'))
    if profile.is_grouped:
        components["grouping"] = GroupedFeatures(decoded["staff_groups"], decoded["time_controls"],
            decoded["score_kind"], decoded["notation_capabilities"])
    if profile.is_musical:
        components["musical"] = MusicalFeatures(decoded["harmonies"], decoded["phrase_plan"], decoded["view_projection"],
            decoded.get("musical_notation"), decoded.get("harmony_displays", ()), decoded.get("grammar_plan"), decoded.get("instrumentation"), decoded.get("tablature"), decoded.get("instrument_techniques"), decoded.get("polyphony"), decoded.get("rhythm_section"), decoded.get("pedal_timeline"), decoded.get("structured_harmony"), decoded.get("measure_repeats"), decoded.get("piano_layout"), decoded.get("beat_repeats"), decoded.get("ensemble_interaction"), decoded.get("composition"), decoded.get("harmony_response"), decoded.get("harmony_bass"), decoded.get("tempo_timeline"), decoded.get('voicing'), decoded.get('pitch_motion'), decoded.get('phrase_distribution'))
    score = Score(**{name: decoded[name] for name in _COMMON}, profile=profile,
        **({'rhythm_slash': decoded['rhythm_slash']} if 'rhythm_slash' in decoded else {}),
        **({'register_plan': decoded['register_plan']} if 'register_plan' in decoded else {}),
        **({'composition_strategy': decoded['composition_strategy']} if 'composition_strategy' in decoded else {}),
        **({'score_variation': decoded['score_variation']} if 'score_variation' in decoded else {}),
        **({'piano_hand_plan': decoded['piano_hand_plan']} if 'piano_hand_plan' in decoded else {}),
        **({'fingering_plan': decoded['fingering_plan']} if 'fingering_plan' in decoded else {}),
        **({'piano_display_plan': decoded['piano_display_plan']} if 'piano_display_plan' in decoded else {}),
        **({'ossia_plan': decoded['ossia_plan']} if 'ossia_plan' in decoded else {}),
        **({'ensemble_context': decoded['ensemble_context']} if 'ensemble_context' in decoded else {}), **components)
    score.validate()
    return score
