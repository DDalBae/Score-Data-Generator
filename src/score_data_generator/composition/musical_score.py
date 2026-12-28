"""R8 orchestration: semantic phrase first, then common engraving."""
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.layout import LayoutFeatures, SystemLayout
from score_data_generator.core.score import Score
from score_data_generator.core.score_features import (GroupedFeatures,
    MusicalFeatures,
    NotationFeatures,
    ScoreProfile)
from dataclasses import replace
from fractions import Fraction
from score_data_generator.core.notation_features import DisplayMeasure, TonalState
from score_data_generator.core.music_types import Relation
from score_data_generator.core.topology import EnsemblePart, PitchRange, TypedStaff, PartVoice, StaffGroup
from score_data_generator.core.navigation import navigation_for_profile
from score_data_generator.core.grouped_layout import grouped_time_layout
from .grouped_profiles import grouped_topology
from .musical import make_time_controls
from .musical_grammar import make_harmonies, phrase_plan, musical_events


def _base_topology(identity, family, intent, density):
    if 'composition_strategy' in intent and family == 'piano_grand_staff':
        from .polyphony import piano_topology
        return piano_topology(identity, intent, voice_count=3)
    if "polyphony" in intent:
        from .polyphony import piano_topology
        topology = None if family == "piano_grand_staff" else grouped_topology(identity, family, intent["part_count"])
        return piano_topology(identity, intent, topology)
    if "instrumentation" in intent:
        from .declarative_profiles import declarative_topology
        return declarative_topology(identity, intent["instrumentation"])
    if family == "lead_sheet":
        parts = (EnsemblePart("part_1", "oboe", "Melody", "Mel.", "woodwind", 0, 0, "pitched", PitchRange(58, 86, 58, 86), "melody"),)
        staves = (TypedStaff("staff_1", "part_1", 1),)
        voices = (PartVoice("voice_1_1", "staff_1", 1, "melody", None, "part_1"),)
        groups = (StaffGroup("staffgrp_" + identity, None, ("staff_1",), (), "none", False, "", "", "full_score"),)
        return parts, staves, voices, groups
    parts, staves, voices, groups = grouped_topology(identity, family, intent["part_count"])
    piano = next((p for p in parts if p.instrument_id == "piano"), None)
    piano_staves = [s for s in staves if piano is not None and s.part_id == piano.part_id]
    result = []
    for i, voice in enumerate(voices):
        part = next(p for p in parts if p.part_id == voice.part_id)
        role = "vocal_melody" if part.family == "vocal" else "rhythm" if part.sound_kind == "unpitched" else "bass" if part.instrument_id in {"cello", "bassoon"} else "melody" if i == 0 else "support"
        if part.instrument_id == "piano":
            role = "bass" if voice.semantic_staff_id == piano_staves[-1].staff_id else "block_chord" if intent["texture"] == "block_chord" else "broken_chord"
        result.append(replace(voice, role=role))
    if family == "piano_vocal" and density == "dense":
        # A bounded second layer rests with its own piano part; no page-wide
        # density escalation is required for ordinary sparse/medium requests.
        upper = piano_staves[0]
        result = [replace(v, stem_direction="up") if v.semantic_staff_id == upper.staff_id else v for v in result]
        result.append(PartVoice(f"voice_{upper.number}_2", upper.staff_id, 2, "support", "down", piano.part_id))
    return parts, staves, tuple(result), groups


def musical_topology(identity, family, intent, density, notation):
    """Shared topology before either material planning or event allocation."""
    parts, staves, voices, groups = _base_topology(identity, family, intent, density)
    if 'ensemble_context' in intent:
        from .ensemble_context import topology
        parts, staves, voices, groups = topology(intent['ensemble_context'], parts, staves, voices, groups)
    if notation is not None and "polyphony" not in intent:
        from .piano_notation import notation_voices
        voices = notation_voices(parts, staves, voices, notation)
    return parts, staves, voices, groups


def _rhythm_origin_request(request):
    """Bind a selected annotation to one legacy event allocation, before engraving."""
    intent = request["intent"]
    if "rhythm_slash" not in intent:
        return request, None
    from score_data_generator.core.music_features import MusicCompositionPlan
    from score_data_generator.core.wire import _wire_value
    from score_data_generator.notation.music_features import composition_binding, rhythm_slash_base_intent
    from score_data_generator.notation.rhythm_slash import chart_selection, derived_music_key
    receipt = request.get("composition")
    if type(receipt) is not dict or receipt != composition_binding(intent, request["family"], request["seed"],
            receipt.get("music_content_key"), principal_source_id=receipt.get("principal_source_id"),
            principal_music_content_key=receipt.get("principal_music_content_key")):
        raise ValueError("COMPOSITION_REQUEST_COMPONENT_BINDING")
    base_key = receipt.get("principal_music_content_key")
    if (type(base_key) is not str or len(base_key) != 64
            or any(c not in "0123456789abcdef" for c in base_key)
            or derived_music_key(base_key, intent["rhythm_slash"]) != receipt["music_content_key"]):
        raise ValueError("RHYTHM_SLASH_PRINCIPAL_MUSIC_KEY")
    base = rhythm_slash_base_intent(intent)
    from score_data_generator.notation.constrained_voicing import selected as constrained
    extended = (base.get("tempo_timeline", {}).get("policy_id") == "anchored-tempo-curve-v2"
        or constrained(base.get("voicing")))
    origin_binding = composition_binding(base, request["family"], request["seed"], base_key,
        principal_source_id=receipt.get("principal_source_id") if extended else None)
    selected = chart_selection(intent["rhythm_slash"])
    chart_intent = {**base, "rhythm_slash": selected}
    chart_binding = composition_binding(chart_intent, request["family"], request["seed"],
        derived_music_key(base_key, selected), principal_source_id=receipt.get("principal_source_id"),
        principal_music_content_key=base_key)
    derived = (request, _wire_value(MusicCompositionPlan, chart_binding, "request.chart_composition"),
        _wire_value(MusicCompositionPlan, receipt, "request.composition"))
    return {**request, "intent": base, "score_id": "composition-" + base_key[:24],
        "composition": origin_binding}, derived


def _piano_hand_origin_request(request):
    """Compose one unchanged base before attaching explicit hand ownership."""
    intent = request['intent']
    if 'piano_hand_plan' not in intent:
        return request, None
    from score_data_generator.core.music_features import MusicCompositionPlan
    from score_data_generator.core.wire import _wire_value
    from score_data_generator.notation.music_features import (
        composition_binding, piano_hand_base_intent, piano_hand_music_key, piano_hand_source_identity)
    receipt = request.get('composition')
    if type(receipt) is not dict or receipt != composition_binding(intent, request['family'], request['seed'],
            receipt.get('music_content_key'), principal_source_id=receipt.get('principal_source_id'),
            principal_music_content_key=receipt.get('principal_music_content_key')):
        raise ValueError('COMPOSITION_REQUEST_COMPONENT_BINDING')
    base_key = receipt.get('principal_music_content_key')
    if (type(base_key) is not str or len(base_key) != 64
            or any(c not in '0123456789abcdef' for c in base_key)
            or piano_hand_music_key(base_key, intent['piano_hand_plan']) != receipt['music_content_key']
            or request['score_id'] != piano_hand_source_identity(receipt['music_content_key'],
                receipt['resolved_presentation'].get('piano_hands'))):
        raise ValueError('PIANO_HAND_PRINCIPAL_MUSIC_KEY')
    base = piano_hand_base_intent(intent)
    origin_id = 'composition-' + base_key[:24]
    from score_data_generator.notation.constrained_voicing import selected as constrained
    extended = (base.get('tempo_timeline', {}).get('policy_id') == 'anchored-tempo-curve-v2'
        or constrained(base.get('voicing')))
    if not extended and receipt.get('principal_source_id') != origin_id:
        raise ValueError('PIANO_HAND_PRINCIPAL_SOURCE_ID')
    origin_binding = composition_binding(base, request['family'], request['seed'], base_key,
        principal_source_id=receipt.get('principal_source_id') if extended else None)
    derived = (request, _wire_value(MusicCompositionPlan, receipt, 'request.composition'), origin_id, base_key)
    return {**request, 'intent': base, 'score_id': origin_id, 'composition': origin_binding}, derived


def _fingering_origin_request(request):
    """Compose the preserved hand source once, then attach leaf fingers."""
    intent = request['intent']
    if 'fingering_plan' not in intent:
        return request, None
    from score_data_generator.core.music_features import MusicCompositionPlan
    from score_data_generator.core.wire import _wire_value
    from score_data_generator.notation.music_features import (composition_binding, fingering_base_intent,
        fingering_music_key, fingering_source_identity, piano_hand_music_key, piano_hand_source_identity)
    receipt = request.get('composition')
    if type(receipt) is not dict or receipt != composition_binding(intent, request['family'], request['seed'],
            receipt.get('music_content_key'), principal_source_id=receipt.get('principal_source_id'),
            principal_music_content_key=receipt.get('principal_music_content_key')):
        raise ValueError('COMPOSITION_REQUEST_COMPONENT_BINDING')
    base = fingering_base_intent(intent)
    origin_key = piano_hand_music_key(receipt.get('principal_music_content_key'), base['piano_hand_plan'])
    presentation = receipt['resolved_presentation']
    origin_id = piano_hand_source_identity(origin_key, presentation.get('piano_hands'))
    if (receipt['music_content_key'] != fingering_music_key(origin_key, intent['fingering_plan'])
            or request['score_id'] != fingering_source_identity(receipt['music_content_key'],
                presentation.get('piano_hands'), presentation.get('fingering'))):
        raise ValueError('FINGERING_REQUEST_LINEAGE')
    origin_binding = composition_binding(base, request['family'], request['seed'], origin_key,
        principal_source_id=receipt.get('principal_source_id'),
        principal_music_content_key=receipt.get('principal_music_content_key'))
    derived = (request, _wire_value(MusicCompositionPlan, receipt, 'request.composition'), origin_id, origin_key)
    return {**request, 'intent': base, 'score_id': origin_id, 'composition': origin_binding}, derived


def _piano_display_origin_request(request):
    """Compose the unchanged inner source before its presentation transform."""
    intent = request['intent']
    if 'piano_display' not in intent.get('page_layout', {}):
        return request, None
    from copy import deepcopy
    from score_data_generator.notation.music_features import (composition_binding, piano_display_base_intent,
        fingering_source_identity, piano_hand_source_identity)
    from score_data_generator.notation.piano_display import display_source_identity
    receipt = request.get('composition')
    if type(receipt) is not dict or receipt != composition_binding(intent, request['family'], request['seed'],
            receipt.get('music_content_key'), principal_source_id=receipt.get('principal_source_id'),
            principal_music_content_key=receipt.get('principal_music_content_key')):
        raise ValueError('COMPOSITION_REQUEST_COMPONENT_BINDING')
    page = receipt['resolved_presentation']
    key = receipt['music_content_key']
    origin_id = (fingering_source_identity(key, page.get('piano_hands'), page.get('fingering'))
        if 'fingering_plan' in intent else piano_hand_source_identity(key, page.get('piano_hands'))
        if 'piano_hand_plan' in intent else 'composition-' + key[:24])
    if request['score_id'] != display_source_identity(origin_id, intent['page_layout']['piano_display']):
        raise ValueError('PIANO_DISPLAY_REQUEST_LINEAGE')
    base = piano_display_base_intent(intent)
    origin_binding = deepcopy(receipt)
    origin_binding['resolved_presentation'].pop('piano_display')
    inner = {**request, 'intent': base, 'score_id': origin_id, 'composition': origin_binding}
    if 'print_page_layout' in inner:
        inner['print_page_layout'] = deepcopy(inner['print_page_layout'])
        inner['print_page_layout'].pop('piano_display', None)
    return inner, request


def compose_musical_score(request):
    from score_data_generator.contracts.composition_request import validate_request_fields
    validate_request_fields(request)
    from .musical import validate_musical_intent
    validate_musical_intent(request["intent"], request["family"])
    request, display_derivative = _piano_display_origin_request(request)
    request, finger_derivative = _fingering_origin_request(request)
    request, hand_derivative = _piano_hand_origin_request(request)
    request, rhythm_derivative = _rhythm_origin_request(request)
    intent, identity = request["intent"], request["score_id"]
    composition = None
    harmony_response = None
    harmony_bass = None
    tempo_timeline = None
    voicing_plan = None
    pitch_motion = None
    register_plan = None
    phrase_distribution = None
    if "phrase_distribution" in intent:
        from score_data_generator.core.music_features import PhraseDistributionPolicy
        phrase_distribution = PhraseDistributionPolicy(**intent["phrase_distribution"])
    if "pitch_motion" in intent:
        from score_data_generator.core.music_features import typed_pitch_motion
        pitch_motion = typed_pitch_motion(intent["pitch_motion"])
    if "tempo_timeline" in intent:
        from score_data_generator.core.music_features import typed_tempo_policy
        tempo_timeline = typed_tempo_policy(intent["tempo_timeline"])
    if "harmony_response" in intent:
        from score_data_generator.core.music_features import HarmonyResponsePolicy
        from score_data_generator.notation.harmony_response import normalize_policy
        harmony_response = HarmonyResponsePolicy(**normalize_policy(intent["harmony_response"]))
    if "composition" in intent:
        from score_data_generator.core.music_features import MusicCompositionPlan
        from score_data_generator.core.wire import _wire_value
        from score_data_generator.notation.music_features import composition_binding
        receipt = request.get("composition")
        if type(receipt) is not dict or receipt != composition_binding(intent, request["family"], request["seed"], receipt.get("music_content_key"), principal_source_id=receipt.get("principal_source_id"), principal_music_content_key=receipt.get("principal_music_content_key")):
            raise ValueError("COMPOSITION_REQUEST_COMPONENT_BINDING")
        composition = _wire_value(MusicCompositionPlan, receipt, "request.composition")
    identity = request.get("composition", {}).get("principal_source_id", identity)
    print_pages = request.get("print_page_count", intent["page_count"])
    from score_data_generator.notation.sectional_form import selected_v2 as form_v2
    long_document = (form_v2(intent) and request.get('print_page_layout', {}).get('document_context', {}).get('policy_id')
        == 'bounded-document-context-v3')
    from score_data_generator.notation.instrumental_strategy import POLICY as STRATEGY, print_page_limit
    strategy = intent.get('composition_strategy', {})
    physical = request.get('print_page_layout', {}).get('document_context', {})
    maximum_print_pages = 16 if long_document else 4
    if strategy.get('policy_id') == STRATEGY and physical.get('policy_id') == 'bounded-document-context-v3':
        maximum_print_pages = print_page_limit(strategy, request['family'], intent['measure_count'])
        if type(print_pages) is int and print_pages > 8:
            from score_data_generator.notation.document_context import DocumentContext
            context = DocumentContext.from_mapping(physical)
            if context.measure_count != intent['measure_count'] or context.page_count != print_pages:
                raise ValueError("MUSICAL_PRINT_PAGE_BOUND_OR_POLICY")
    if "print_page_count" in request and (type(print_pages) is not int or not 1 <= print_pages <= maximum_print_pages
            or "page_layout" not in intent):
        raise ValueError("MUSICAL_PRINT_PAGE_BOUND_OR_POLICY")
    from score_data_generator.planning.notation_request import notation_for_intent
    notation = notation_for_intent(intent)
    from score_data_generator.planning.grammar_request import typed_grammar
    grammar = typed_grammar(intent, source_seed=request["seed"])
    if request["page_count"] != intent["page_count"]:
        raise ValueError("MUSICAL_REQUEST_PAGE_MISMATCH")
    density = request.get("complexity", "medium")
    parts, staves, voices, groups = musical_topology(identity, request["family"], intent, density, notation)
    duration = Fraction(intent["meter_count"], intent["meter_unit"])
    measures = tuple(DisplayMeasure(f"m_{identity}_{n:03d}", n, duration, nominal_duration=duration, display_number=str(n))
        for n in range(1, intent["measure_count"] + 1))
    states = []
    for staff in staves:
        part = next(p for p in parts if p.part_id == staff.part_id)
        bass = part.instrument_id in {"voice_tenor", "voice_bass", "cello", "bassoon"}
        if part.instrument_id == "piano":
            bass = staff != next(s for s in staves if s.part_id == part.part_id)
        shape, line = ("perc", 1) if staff.sound_kind == "unpitched" else ("C", 3) if part.instrument_id == "viola" else ("F", 4) if bass else ("G", 2)
        if "instrumentation" in intent:
            from score_data_generator.core.instrumentation import INSTRUMENTS
            local = [s for s in staves if s.part_id == part.part_id].index(staff)
            shape = "F" if part.instrument_id == "piano" and local else INSTRUMENTS[part.instrument_id][-1]
            line = 3 if part.instrument_id == "drumset" else {"G": 2, "F": 4, "C": 3, "perc": 1}[shape]
        fifths = 0 if staff.sound_kind == "unpitched" else intent["concert_fifths"]
        written_fifths = fifths + (2 if part.instrument_id == "clarinet_bb" else 0)
        if "instrumentation" in intent:
            from score_data_generator.core.instrumentation import written_key_fifths
            written_fifths = written_key_fifths(fifths, part)
        states.append(TonalState(f"state_{identity}_s{staff.number}_m001", 1, Fraction(0), staff.staff_id,
            shape, line, written_fifths, intent["meter_count"], intent["meter_unit"],
            part.transposition_semitones, part.transposition_diatonic, concert_key_fifths=fifths,
            beat_groups=(tuple(intent['composition_strategy']['beat_groups']) if intent.get('composition_strategy', {}).get('policy_id') in ('instrumental-section-strategy-v1',) else (3, 3) if intent["meter_unit"] == 8 else (1,) * intent["meter_count"])))
    grammar_plan, rhythm_relations, interaction_feature = None, (), None
    strategy_plan = None
    polyphony = None
    if 'composition_strategy' in intent:
        from .planned_strategy import allocate
        prepared_strategy = None
        if ('meter_timeline' in intent['composition_strategy']
                or 'meter_timeline_auto' in intent['composition_strategy']):
            from score_data_generator.notation.composition_strategy import plan as plan_strategy
            from score_data_generator.notation.composition_strategy import metric_for_plan,pitch_domains_for_intent
            from .state_context import grouped_metric_structure
            prepared_strategy = plan_strategy(intent['composition_strategy'], request['seed'],
                len(measures), voices, parts, meter=(intent['meter_count'], intent['meter_unit']),
                pitch_domains=pitch_domains_for_intent(intent,voices),concert_fifths=intent['concert_fifths'],ensemble_context=intent.get('ensemble_context'),
                string_setups=intent.get('tablature', {}).get('parts', ()))
            metric = metric_for_plan(prepared_strategy, len(measures))
            measures, states = grouped_metric_structure(identity, measures, states, metric,
                prepared_strategy.meter_timeline)
        if 'ensemble_context' in intent:
            from .ensemble_context import states as instrument_states
            states = instrument_states(intent['ensemble_context'], parts, staves, measures, states)
        from score_data_generator.notation.authority_boundaries import apply_tonal_states
        states = apply_tonal_states(identity, intent['composition_strategy'], parts, measures, states)
        events, rhythm_relations, plan, strategy_plan = allocate(identity, request['seed'],
            intent, parts, staves, voices, measures, states, prepared_strategy=prepared_strategy)
        from score_data_generator.notation.authority_boundaries import bind_harmonies
        harmonies = bind_harmonies(identity, strategy_plan, parts, staves,
            display=intent['page_layout'].get('staffed_chord_symbols', False))
        if harmonies:plan=replace(plan,harmony_ids=tuple(h.harmony_id for h in harmonies))
    elif grammar is None:
        harmonies = make_harmonies(identity, request["seed"], intent, staves, measures)
        plan = phrase_plan(identity, request["seed"], intent, parts, staves, voices, states, harmonies,
                           density=density)
        interaction = None
        if "ensemble_interaction" in intent:
            from .ensemble_interaction import plan_interaction, beam_interaction_events
            interaction = plan_interaction(identity, request["seed"], intent,
                parts, staves, voices, measures, states, harmonies, plan)
            plan = interaction.phrase_plan
        events = musical_events(identity, request["seed"], intent, parts, staves, voices,
            measures, states, harmonies, plan, density, interaction=interaction)
        if interaction is not None:
            interaction_feature = interaction.bind(events)
            events, rhythm_relations = beam_interaction_events(identity, events)
    else:
        from .planned_grammar import planned_structure, compose_planned
        if pitch_motion is not None:
            from score_data_generator.notation.pitch_motion import validate_targets
            validate_targets(intent["pitch_motion"], voices, parts)
        measures, states = planned_structure(identity, grammar, parts, staves, measures, states)
        if 'ensemble_context' in intent:
            from .ensemble_context import states as instrument_states
            states = instrument_states(intent['ensemble_context'], parts, staves, measures, states)
        (events, rhythm_relations, states, harmonies, plan, grammar_plan,
         voicing_plan, register_plan, polyphony) = compose_planned(
            identity, request["seed"], intent, grammar, parts, staves, voices, measures, states, density,
            **({'target_identity':request['score_id']} if intent.get('voicing',{}).get('policy_id')=='constrained-spelled-voicing-v2' else {}))
    if "rhythm_section" in intent:
        from .rhythm_section import beam_band_events
        events, rhythm_relations = beam_band_events(identity, events, parts, staves, voices, intent)
    # Phrasing belongs to explicit continuity, phrase distribution or the
    # context expression owner. The first populated bar is not a phrase: its
    # first/last attacks can bracket real rests, unrelated material or a breath.
    # In particular expression-off must not add a decorative surprise slur.
    primary = sorted((e for e in events if e.voice_id == voices[0].voice_id and e.notes), key=lambda e: (e.measure_index, e.onset))
    relations = rhythm_relations
    if phrase_distribution is not None:
        from .phrase_distribution import phrase_slurs
        relations += phrase_slurs(identity, events, voices)
    spans = set((request.get("continuity") or {}).get("span_kinds", ()))
    if spans - ({"slur", "hairpin", "ottava", "pedal"} if notation is not None else {"slur", "hairpin"}):
        raise ValueError("NOT_IMPLEMENTED_MUSICAL_CONTINUITY_SPAN")
    if spans:
        first, last = primary[0], primary[-1]
        if "slur" in spans and not any(r.kind == "slur" for r in relations):
            relations += (Relation(f"slur_{identity}_phrase", "slur", (first.event_id, last.event_id),
                (first.notes[0].note_id, last.notes[0].note_id), first.semantic_staff_id, first.voice_id, "above"),)
        if "hairpin" in spans:
            relations += (Relation(f"hairpin_{identity}_phrase", "hairpin", (first.event_id, last.event_id),
                (), first.semantic_staff_id, first.voice_id, "cres"),)
    if 'harmony_bass' in intent:
        from score_data_generator.core.harmony_bass import bind
        harmony_bass = bind(intent['harmony_bass'], harmonies, intent['harmony'])
    score = Score(request["score_id"], request["score_id"], request["input_plan_id"], request["seed"], request["family"],
        request["split"], parts, staves, voices, measures, events, tuple(states), relations,
        profile=ScoreProfile.MUSICAL, composition_strategy=strategy_plan,
        notation=NotationFeatures(navigation=navigation_for_profile(intent["navigation"], identity, len(measures))),
        grouping=GroupedFeatures(staff_groups=groups, time_controls=make_time_controls(identity, intent, staves)),
        musical=MusicalFeatures(harmonies=harmonies, phrase_plan=plan, notation=notation,
            grammar_plan=grammar_plan, ensemble_interaction=interaction_feature, composition=composition,
            harmony_response=harmony_response, harmony_bass=harmony_bass, tempo_timeline=tempo_timeline,
            voicing=voicing_plan, pitch_motion=pitch_motion, phrase_distribution=phrase_distribution))
    if register_plan is not None:
        from score_data_generator.core.register_plan import RegisterPlan
        from score_data_generator.core.wire import _wire_value
        score = replace(score, register_plan=_wire_value(RegisterPlan, register_plan, 'register_plan'))
    if 'score_variation' in intent:
        from score_data_generator.notation.score_variation import plan, kind_for
        from score_data_generator.notation.metric_rhythm import pickup_selected
        from score_data_generator.core.score_variation import ScoreVariationPlan
        from score_data_generator.core.wire import _wire_value
        resolved = plan(intent['score_variation'], kind_for(score.family, intent.get('polyphony')),
            len(measures), (intent['meter_count'], intent['meter_unit']), [(v.voice_id, v.role) for v in voices],
            pickup=pickup_selected(intent), music_context=intent)
        score = replace(score, score_variation=_wire_value(ScoreVariationPlan, resolved, 'score_variation'))
    from score_data_generator.notation.structured_harmony import SUPPORTED_POLICIES
    if intent["harmony"] is not None and intent["harmony"].get("policy_id") in SUPPORTED_POLICIES:
        from score_data_generator.core.structured_harmony import typed_plan
        score = replace(score, musical=replace(score.musical, structured_harmony=typed_plan(intent["harmony"], harmonies, planned=grammar is not None, composable=composition is not None)))
    if "polyphony" in intent:
        if polyphony is None:
            raise ValueError("MISSING_PLANNED_PIANO_POLYPHONY")
        score = replace(score, musical=replace(score.musical, polyphony=polyphony))
    if "instrumentation" in intent:
        from score_data_generator.core.instrumentation import typed_instrumentation
        score = replace(score, musical=replace(score.musical, instrumentation=typed_instrumentation(intent["instrumentation"])))
    if 'ensemble_context' in intent:
        from .ensemble_context import bind, labels
        score = replace(score, ensemble_context=bind(intent['ensemble_context'], staves, voices),
            grouping=replace(score.grouping,time_controls=(*score.time_controls,*labels(intent['ensemble_context'],staves))))
    if "rhythm_section" in intent:
        from score_data_generator.notation.rhythm_section import rhythm_section_plan
        score = replace(score, musical=replace(score.musical, rhythm_section=rhythm_section_plan(
            intent["rhythm_section"], density, parts, len(measures))))
    if "measure_repeats" in intent:
        from score_data_generator.core.measure_repeats import bind_repeats
        score = replace(score, musical=replace(score.musical, measure_repeats=bind_repeats(
            identity, intent["measure_repeats"], measures, events)))
    if "beat_repeats" in intent:
        from score_data_generator.core.beat_repeats import bind_repeats
        score = replace(score, musical=replace(score.musical, beat_repeats=bind_repeats(
            identity, intent["beat_repeats"], measures, events, staves, states)))
    if "piano_layout" in intent:
        from score_data_generator.core.piano_layout import bind_layout
        score = replace(score, musical=replace(score.musical,
            piano_layout=bind_layout(intent["piano_layout"], parts, voices)))
    if "repedal" in intent:
        from score_data_generator.core.pedal_timeline import timeline_for_score, add_axis_labels
        score = replace(score, musical=replace(score.musical, pedal_timeline=timeline_for_score(score,intent["repedal"])))
        score = add_axis_labels(score)
    if "tablature" in intent and intent['tablature']['policy_id'] != 'modern-string-tab-v2':
        from score_data_generator.core.tablature import tab_features
        score = replace(score, musical=replace(score.musical, tablature=tab_features(score, intent)))
    if notation is not None and notation.policy_id == "musical-notation-v1":
        from .piano_notation import add_piano_notation
        score = add_piano_notation(score, request.get("continuity"))
    if request.get("continuity"):
        if notation is not None and request["continuity"].get("tie_at_page_boundary"):
            from .piano_notation import piano_boundary_tie
            score = piano_boundary_tie(score, intent["page_count"])
        elif request["continuity"].get("tie_at_page_boundary"):
            boundary = (len(measures) + intent["page_count"] - 1) // intent["page_count"]
            if boundary in plan.voices[0].rest_measures or boundary + 1 in plan.voices[0].rest_measures:
                raise ValueError("MUSICAL_TIE_BOUNDARY_CONFLICTS_WITH_PLANNED_SILENCE")
        from .continuation import extend_document_spans
        continuity = {**request["continuity"], "tie_at_page_boundary": False} if notation is not None else request["continuity"]
        score = extend_document_spans(score, continuity, {"layout": {"page_count": intent["page_count"]}})
    if notation is not None:
        if notation.policy_id == "common-pitched-notation-v1":
            from .common_notation import add_common_notation
            score = add_common_notation(score, request)
        else:
            from .piano_marks import add_piano_marks
            score = add_piano_marks(score, notation.targets)
        from score_data_generator.planning.joint_observations import source_joint_facts
        facts = source_joint_facts(score.as_mapping(), request)["facts"]
        if any(not facts[joint]["witness_count"] for joint in notation.joints):
            raise ValueError("REQUIRED_MUSICAL_JOINT_NOT_COMPOSED")
    from .instrument_techniques import add_instrument_techniques
    score = add_instrument_techniques(score, intent)
    if intent.get('tablature',{}).get('policy_id') == 'modern-string-tab-v2':
        from score_data_generator.core.tablature import tab_features
        score = replace(score,musical=replace(score.musical,tablature=tab_features(score,intent)))
    if "polyphony" in intent:
        from .polyphony import add_meter_graces
        score = add_meter_graces(score)
    if intent.get('tempo_timeline',{}).get('policy_id') == 'anchored-tempo-curve-v2':
        from score_data_generator.notation.tempo_timeline import hold_notation_controls
        from score_data_generator.core.notation_features import NotationControl
        from score_data_generator.core.wire import _wire_value
        added=tuple(NotationControl(**{**row,'event_ids':tuple(row['event_ids']),'note_ids':tuple(row['note_ids'])}) for row in hold_notation_controls(score.as_mapping()))
        score=replace(score,notation=replace(score.notation,controls=score.notation_controls+added))
    from score_data_generator.notation.accompaniment_patterns import metric_beaming_selected, syncopated_tails
    if metric_beaming_selected(intent.get('score_variation')):
        from .ensemble_interaction import beam_interaction_events
        from score_data_generator.notation.accompaniment_patterns import beam_intervals
        initial = score.state_timeline[0]
        bars = beam_intervals(intent['score_variation'], grammar,
            (initial.meter_count, initial.meter_unit), initial.beat_groups, len(measures))
        protected = {eid for c in score.notation_controls if c.kind.startswith('tremolo_') for eid in c.event_ids}
        grouped_events, ordinary_beams = beam_interaction_events(identity, score.events,
            metric_groups_by_measure=bars,
            ordinary_only=True, protected_events=protected,
            syncopated_tail=syncopated_tails(intent['score_variation'], intent.get('grammar')))
        from score_data_generator.core.music_types import BeamBreak
        from score_data_generator.notation.metric_rhythm import secondary_partitions
        actual = {event.event_id: event for event in grouped_events}
        def subdivide(rel):
            if rel.kind != 'beam' or len(rel.event_ids) < 4 or rel.breaks or rel.value:
                return rel
            members = [actual[eid] for eid in rel.event_ids]
            if any(e.tuplet_group_id or e.event_id in protected or not e.notes
                   or e.semantic_staff_id != e.display_staff_id
                   or e.measure_index != members[0].measure_index for e in members):
                return rel
            cuts = secondary_partitions(bars[members[0].measure_index],
                [e.onset for e in members], rel.beam_levels)
            return replace(rel, breaks=tuple(BeamBreak(rel.event_ids[j], 1) for j in cuts)) if cuts else rel
        score = replace(score, events=grouped_events,
            relations=tuple(subdivide(rel) for rel in score.relations + ordinary_beams))
    if 'ossia_plan' in intent:
        from score_data_generator.core.ossia import OssiaPlan
        from score_data_generator.notation.ossia import bind
        score=replace(score,ossia_plan=OssiaPlan.from_mapping(bind(score.as_mapping(),
            intent['ossia_plan'],intent.get('page_layout',{}).get('ossia'))))
    if 'staff_clefs' in intent.get('page_layout', {}):
        from score_data_generator.notation.register_reading import staff_readings
        proposed = staff_readings(score.as_mapping())
        rows = []
        for state in score.state_timeline:
            if (choice := proposed.get(state.staff_id)) is not None:
                if (state.clef_shape, state.clef_line) != ('F', 4):
                    raise ValueError('REGISTER_CLEF_ORIGIN')
                state = replace(state, clef_shape=choice[0], clef_line=int(choice[1]))
            rows.append(state)
        score = replace(score, state_timeline=tuple(rows))
    score.validate()
    if rhythm_derivative is not None:
        from score_data_generator.notation.rhythm_slash import with_rhythmic_slashes, realize_rhythmic_slashes
        request, chart_composition, final_composition = rhythm_derivative
        intent = request["intent"]
        selection = intent["rhythm_slash"]
        score = with_rhythmic_slashes(score, selection, composition=chart_composition)
        if "realization" in selection:
            score = realize_rhythmic_slashes(score, selection["realization"], composition=final_composition)
        if score.score_id != request["score_id"]:
            raise ValueError("RHYTHM_SLASH_DERIVED_SOURCE_IDENTITY")
        identity = score.score_id
    if hand_derivative is not None:
        from score_data_generator.core.piano_hand_plan import PianoHandPlan
        from score_data_generator.notation.piano_hand_plan import bind, validate_source
        request, final_composition, origin_id, origin_key = hand_derivative
        intent = request['intent']
        hand_plan = bind(score.as_mapping(), intent['piano_hand_plan'],
            origin_score_id=origin_id, origin_music_content_key=origin_key)
        score = replace(score, score_id=request['score_id'], document_id=request['score_id'],
            musical=replace(score.musical, composition=final_composition),
            piano_hand_plan=PianoHandPlan.from_mapping(hand_plan))
        validate_source(score.as_mapping())
        score.validate()
        identity = score.score_id
    if finger_derivative is not None:
        from score_data_generator.core.fingering_plan import FingeringPlan
        from score_data_generator.notation.fingering_plan import bind, notation_controls, validate_source
        from score_data_generator.core.notation_features import NotationControl
        request, final_composition, origin_id, origin_key = finger_derivative
        intent = request['intent']
        finger_plan = bind(score.as_mapping(), intent['fingering_plan'],
            origin_score_id=origin_id, origin_music_content_key=origin_key)
        controls = tuple(NotationControl(**{**row, 'event_ids': tuple(row['event_ids']),
            'note_ids': tuple(row['note_ids'])}) for row in notation_controls(finger_plan))
        score = replace(score, score_id=request['score_id'], document_id=request['score_id'],
            musical=replace(score.musical, composition=final_composition),
            notation=replace(score.notation, controls=score.notation_controls + controls),
            fingering_plan=FingeringPlan.from_mapping(finger_plan))
        validate_source(score.as_mapping())
        score.validate()
        identity = score.score_id
    if display_derivative is not None:
        from score_data_generator.notation.piano_display import bind, apply
        request = display_derivative
        intent = request['intent']
        source = score.as_mapping()
        score = Score.from_mapping(apply(source, bind(source, intent['page_layout']['piano_display'])))
        if score.score_id != request['score_id']:
            raise ValueError('PIANO_DISPLAY_DERIVED_SOURCE_IDENTITY')
        identity = score.score_id
    if 'ossia_plan' in intent:
        from score_data_generator.core.ossia import OssiaPlan
        from score_data_generator.notation.ossia import bind
        body=score.as_mapping();body.pop('ossia_plan',None)
        score = replace(score, ossia_plan=OssiaPlan.from_mapping(bind(body,
            intent['ossia_plan'], intent.get('page_layout', {}).get('ossia'))))
        score.validate()
    if "page_layout" in intent:
        from score_data_generator.core.printable_layout import printable_engraving
        return score, printable_engraving(score, request.get('print_page_layout', intent["page_layout"]), print_pages, request["engraving_seed"])
    per_page = len(measures) // intent["page_count"]
    systems = []
    for page in range(intent["page_count"]):
        local = measures[page * per_page:(page + 1) * per_page]
        for offset in range(0, len(local), 2):
            n = len(systems) + 1
            systems.append(SystemLayout(f"sys_{identity}_{n:03d}", n, page + 1, tuple(m.number for m in local[offset:offset + 2])))
    engraving = EngravingPlan(identity, score.semantic_sha256, "bravura", "Bravura", tuple(systems),
        page_width=2970, page_height=4200, profile="modern_full_score_core_v2",
        layout=LayoutFeatures(engraving_seed=request["engraving_seed"],
                              time_control_layout=grouped_time_layout(score)))
    engraving.validate(score)
    return score, engraving
