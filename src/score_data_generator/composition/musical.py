"""Seeded musical requests build one shared score; views remain projections."""
from score_data_generator.notation.rule_sampling import POLICIES as RULE_SAMPLING_POLICIES
from score_data_generator.notation.variation_context import form_graph
from dataclasses import replace
from fractions import Fraction
import re
from score_data_generator.core.musical import QUALITIES, ScopedTimeControl
from score_data_generator.core.time_controls import TimeAnchor
from score_data_generator.notation.text_lanes import COMPACT_V2_POLICY
from score_data_generator.contracts.request_context import attach_request_context
from .intent import METERS

MUSICAL_FAMILIES = ("piano_vocal", "choir_satb_open", "ensemble_score_bounded", "lead_sheet")
TEXTURES = {"piano_vocal": {"block_chord", "broken_chord_bass"}, "choir_satb_open": {"homophonic", "imitative"},
    "ensemble_score_bounded": {"roles", "independent"}, "lead_sheet": {"melody_harmony"},
    "piano_grand_staff": {"block_chord", "broken_chord_bass"}}


def normalize_time_controls(values, *, measure_count, meter, part_count, notation_profile=None, meter_timeline=None, part_rhythm=False, tempo_timeline=None):
    from score_data_generator.core.metronome import BEAT_GLYPHS, EXTENDED_BEAT_GLYPHS
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    expanded_beat = bool(notation_profile) or grouped_meter_selected(meter_timeline) or part_rhythm
    from score_data_generator.notation.tempo_timeline import curve_selected, control_identity
    anchored = curve_selected(tempo_timeline)
    if notation_profile not in {None, "musical-notation-v1"}:
        raise ValueError("UNSUPPORTED_MUSICAL_NOTATION_PROFILE")
    extended = type(tempo_timeline) is dict and tempo_timeline.get('policy_id') == 'anchored-tempo-curve-v2'
    if type(values) is not list or len(values) > (32 if extended else 12):
        raise ValueError("MUSICAL_TIME_CONTROLS_LIST_BUDGET")
    defaults = {"onset": [0, 1], "scope": "global", "part_id": None, "placement": "above", "bpm": None, "beat_unit": 4, "beat_dots": 0}
    result = []
    for value in values:
        if type(value) is not dict or not {"kind", "text", "measure_index"} <= set(value) or set(value) - (set(defaults) | {"kind", "text", "measure_index"} | ({'control_id', 'return_to_control_id'} if anchored else set())):
            raise ValueError("MUSICAL_TIME_CONTROL_FIELDS")
        row = {**defaults, **value}
        point = anchored and row['kind'] == 'tempo'
        if point:
            control_identity(row.get('control_id'))
            row.setdefault('return_to_control_id', None)
            if row['return_to_control_id'] is not None: control_identity(row['return_to_control_id'])
        elif anchored and any(k in value for k in ('control_id', 'return_to_control_id')):
            raise ValueError('TEMPO_CURVE_NON_TEMPO_RETURN')
        onset = row["onset"]
        if (type(row["kind"]) is not str or row["kind"] not in {"tempo", "expression", "rehearsal"} or type(row["text"]) is not str
                or not re.fullmatch(r"[A-Za-z0-9 .-]{0,40}" if point else r"[A-Za-z0-9 .-]{1,40}", row["text"]) or type(row["measure_index"]) is not int
                or not 1 <= row["measure_index"] <= measure_count or type(onset) is not list or len(onset) != 2
                or any(type(n) is not int for n in onset) or onset[1] <= 0):
            raise ValueError("MUSICAL_TIME_CONTROL_VALUE_OR_TIME")
        active_meter = meter
        if meter_timeline is not None:
            from score_data_generator.notation.meter_timeline import meter_for_measure
            active_meter = meter_for_measure(meter_timeline, meter, row["measure_index"])
        if not 0 <= Fraction(*onset) < Fraction(*active_meter):
            raise ValueError("MUSICAL_TIME_CONTROL_VALUE_OR_TIME")
        if (type(row["scope"]) is not str or row["scope"] not in {"global", "part"}
                or type(row["placement"]) is not str or row["placement"] not in {"above", "below"}
                or row["scope"] == "global" and row["part_id"] is not None
                or row["scope"] == "part" and (type(row["part_id"]) is not str or row["part_id"] not in {f"part_{n}" for n in range(1, part_count + 1)})
                or type(row["beat_unit"]) is not int or type(row["beat_dots"]) is not int
                or (row["beat_unit"], row["beat_dots"]) not in (EXTENDED_BEAT_GLYPHS if extended else BEAT_GLYPHS if expanded_beat else {(4, 0)})
                or row["bpm"] is not None and (row["kind"] != "tempo" or type(row["bpm"]) is not int or not 40 <= row["bpm"] <= 200)):
            raise ValueError("MUSICAL_TIME_CONTROL_SCOPE_OR_BEAT")
        rational = Fraction(*onset)
        if point and rational.denominator > (2**20 if extended else 96):
            raise ValueError('TEMPO_CURVE_ONSET_DENOMINATOR')
        denominator = (rational * active_meter[1]).denominator
        for prime in (2, 5):
            while denominator % prime == 0:
                denominator //= prime
        if denominator != 1 and not point:
            raise ValueError("UNSUPPORTED_NONTERMINATING_MUSICAL_TIMESTAMP")
        row["onset"] = [rational.numerator, rational.denominator]
        result.append(row)
    return result


_ABSENT_RESPONSE = object()
_ABSENT_BASS = object()
_ABSENT_TEMPO = object()
_ABSENT_VOICING = object()
_ABSENT_MOTION = object()
_ABSENT_SLASH = object()


def build_musical_intent(family, *, measure_count=4, page_count=1, meter=(4, 4), part_count=None, texture=None, concert_fifths=0, register_profile='normal', time_controls=None, navigation='none', rest_plan='planned', harmony=None, notation=None, grammar=None, instrumentation=None, tablature=None, page_layout=None, techniques=None, polyphony=None, rhythm_section=None, repedal=None, measure_repeats=None, piano_layout=None, beat_repeats=None, ensemble_interaction=None, composition=None, harmony_response=_ABSENT_RESPONSE, harmony_bass=_ABSENT_BASS, tempo_timeline=_ABSENT_TEMPO, voicing=_ABSENT_VOICING, pitch_motion=_ABSENT_MOTION, phrase_distribution=_ABSENT_MOTION, rhythm_slash=_ABSENT_SLASH, register_plan=_ABSENT_MOTION, score_variation=_ABSENT_MOTION, piano_hand_plan=_ABSENT_MOTION, fingering_plan=_ABSENT_MOTION, ossia_plan=_ABSENT_MOTION, ensemble_context=_ABSENT_MOTION, composition_strategy=None):
    if composition_strategy is not None:
        strategy_tab = composition_strategy.get('policy_id') in ('instrumental-section-strategy-v1',)
        if any((v is not None for v in (grammar, None if strategy_tab else tablature, techniques, polyphony, rhythm_section, None, repedal, measure_repeats, piano_layout, beat_repeats, ensemble_interaction))) or any((v is not _ABSENT_MOTION for v in (pitch_motion, phrase_distribution, register_plan, score_variation, piano_hand_plan, fingering_plan, ossia_plan))) or harmony_response is not _ABSENT_RESPONSE or (harmony_bass is not _ABSENT_BASS) or (tempo_timeline is not _ABSENT_TEMPO and composition_strategy.get('policy_id') not in ('instrumental-section-strategy-v1',)) or (voicing is not _ABSENT_VOICING) or (rhythm_slash is not _ABSENT_SLASH):
            raise ValueError('COMPOSITION_STRATEGY_COMPONENT_COMBINATION')
        from .planned_strategy import build_intent
        return build_intent(family, composition_strategy=composition_strategy, measure_count=measure_count, page_count=page_count, meter=meter, part_count=part_count, texture=texture, concert_fifths=concert_fifths, register_profile=register_profile, time_controls=time_controls, navigation=navigation, rest_plan=rest_plan, harmony=harmony, notation=notation, instrumentation=instrumentation, page_layout=page_layout, composition=composition, **{'tempo_timeline': tempo_timeline} if tempo_timeline is not _ABSENT_TEMPO else {}, **{'tablature': tablature} if strategy_tab and tablature is not None else {}, **{'ensemble_context': ensemble_context} if ensemble_context is not _ABSENT_MOTION else {})
    from score_data_generator.core.navigation import navigation_for_profile
    if ossia_plan is not _ABSENT_MOTION:
        from score_data_generator.notation.ossia import normalize
        ossia_plan = normalize(ossia_plan)
        if composition is None or family not in {'piano_grand_staff', 'ensemble_score_bounded', 'lead_sheet'}:
            raise ValueError('OSSIA_COMPOSABLE_PITCHED_CONTEXT')
    if fingering_plan is not _ABSENT_MOTION:
        from score_data_generator.notation.fingering_plan import normalize
        fingering_plan = normalize(fingering_plan)
        if composition is None or piano_hand_plan is _ABSENT_MOTION:
            raise ValueError('FINGERING_PLAN_COMPOSABLE_HAND_REQUIRED')
    if piano_hand_plan is not _ABSENT_MOTION:
        from score_data_generator.notation.piano_hand_plan import normalize
        piano_hand_plan = normalize(piano_hand_plan)
        if composition is None:
            raise ValueError('PIANO_HAND_PLAN_COMPOSABLE_REQUIRED')
    if register_plan is not _ABSENT_MOTION:
        from score_data_generator.notation.register_plan import normalize_policy
        register_plan = normalize_policy(register_plan)
        if composition is None:
            raise ValueError('REGISTER_PLAN_COMPOSABLE_REQUIRED')
    if rhythm_slash is not _ABSENT_SLASH:
        from score_data_generator.notation.rhythm_slash import normalize_policy
        rhythm_slash = normalize_policy(rhythm_slash, measure_count)
        if composition is None:
            raise ValueError('RHYTHM_SLASH_COMPOSABLE_REQUIRED')
    from score_data_generator.notation.part_rhythm import selected as part_rhythm_selected
    if part_rhythm_selected({'grammar': grammar}) and composition is None:
        raise ValueError('PART_RHYTHM_COMPOSABLE_REQUIRED')
    part_rhythm = composition is not None and part_rhythm_selected({'grammar': grammar})
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    metric_rhythm = metric_selected({'grammar': grammar})
    from score_data_generator.notation.phrase_piano import selected as phrase_piano_selected
    phrase_piano = phrase_piano_selected({'polyphony': polyphony})
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    beat_chain = beat_v2(beat_repeats)
    if phrase_piano and composition is None:
        raise ValueError('PHRASE_PIANO_COMPOSABLE_REQUIRED')
    point_notation = composition is not None and notation is not None
    if composition is None and type(notation) is dict and ('expression_plan' in notation):
        raise ValueError('EXPRESSION_PLAN_REQUIRES_COMPOSABLE_MUSIC')
    from score_data_generator.notation.sectional_form import selected_v2 as form_v2
    from score_data_generator.notation.rhythm_section import timed_band
    horizon = measure_count if form_v2(grammar) or beat_chain or timed_band(rhythm_section) else 8
    if point_notation:
        from score_data_generator.notation.composable_expressions import check_selection
        check_selection(notation, phrase_piano=phrase_piano, measure_count=horizon)
    if phrase_distribution is not _ABSENT_MOTION:
        from score_data_generator.notation.phrase_distribution import normalize_policy
        phrase_distribution = normalize_policy(phrase_distribution)
    if pitch_motion is not _ABSENT_MOTION:
        from score_data_generator.notation.pitch_motion import normalize_policy
        pitch_motion = normalize_policy(pitch_motion)
        if composition is None:
            raise ValueError('PITCH_MOTION_COMPOSABLE_REQUIRED')
    if voicing is not _ABSENT_VOICING:
        from score_data_generator.notation.voicing import normalize_policy
        voicing = normalize_policy(voicing, harmony)
        if composition is None or piano_layout is not None:
            raise ValueError('VOICING_COMPONENT_CONTEXT')
    if tempo_timeline is not _ABSENT_TEMPO:
        from score_data_generator.notation.tempo_timeline import normalize_policy
        tempo_timeline = normalize_policy(tempo_timeline)
        if composition is None:
            raise ValueError('TEMPO_TIMELINE_COMPOSABLE_REQUIRED')
    if harmony_response is not _ABSENT_RESPONSE:
        from score_data_generator.notation.harmony_response import normalize_policy
        harmony_response = normalize_policy(harmony_response)
        if composition is None:
            raise ValueError('HARMONY_RESPONSE_COMPOSABLE_PLANNED_PIANO_REQUIRED')
    from score_data_generator.notation.meter_timeline import GROUPED_METERS, selected as grouped_meter_selected
    grouped = grouped_meter_selected({'grammar': grammar})
    if family not in MUSICAL_FAMILIES and (not (family == 'piano_grand_staff' and (polyphony is not None or composition is not None))):
        raise ValueError('UNSUPPORTED_MUSICAL_FAMILY')
    if composition is not None and family == 'piano_grand_staff' and (not phrase_piano) and (type(grammar) is not dict or 'continuity' not in grammar or polyphony is None):
        missing_path = 'grammar' if type(grammar) is not dict else 'grammar.continuity' if 'continuity' not in grammar else 'polyphony'
        raise attach_request_context(ValueError('DEPENDENCY_MISSING:composition.piano:C1+A1+planned-grammar'), request_path=missing_path, owner='composition.musical.build_musical_intent', dependencies=[{'request_path': 'grammar', 'required_by_path': 'composition', 'policy_id': 'planned-tonal-rhythm-v1', 'state': 'PRESENT_NOT_VALIDATED' if type(grammar) is dict else 'MISSING'}, {'request_path': 'grammar.continuity', 'required_by_path': 'polyphony', 'policy_id': 'role-aware-phrase-continuity-v1', 'state': 'PRESENT_NOT_VALIDATED' if type(grammar) is dict and 'continuity' in grammar else 'MISSING'}, {'request_path': 'polyphony', 'required_by_path': 'composition', 'policy_id': 'piano-accompaniment-patterns-v1', 'state': 'PRESENT_NOT_VALIDATED' if polyphony is not None else 'MISSING'}])
    if repedal is not None:
        from score_data_generator.core.pedal_timeline import normalize_repedal
        if family not in {'piano_vocal', 'piano_grand_staff'}:
            raise ValueError('REPEDAL_PIANO_SCOPE_OR_OVERLAPPING_NOTATION')
        repedal = normalize_repedal(repedal, measures=measure_count, meter=meter)
    if polyphony is not None:
        from score_data_generator.core.polyphony import normalize_polyphony
        polyphony = normalize_polyphony(polyphony, family=family, meter=meter, measures=measure_count, grammar=grammar)
        grammar = {} if grammar is None else grammar
        texture = 'broken_chord_bass' if texture is None else texture
    if notation is not None and 'combination_policy' in notation:
        from score_data_generator.notation.phrase_piano import selected as phrase_piano_selected
        from score_data_generator.notation.planned_ottava import selected as planned_ottava
        if composition is None or family != 'piano_grand_staff' or (not (phrase_piano_selected({'polyphony': polyphony}) or (planned_ottava(notation) and form_graph(score_variation)))):
            raise ValueError('PITCHED_SPAN_CONTEXT_REQUIRES_COMPOSABLE_PHRASE_PIANO')
    if instrumentation is not None:
        from score_data_generator.core.instrumentation import normalize_instrumentation
        if family != 'ensemble_score_bounded':
            raise ValueError('INSTRUMENTATION_REQUIRES_ENSEMBLE_FAMILY')
        instrumentation = normalize_instrumentation(instrumentation)
        if grammar is not None and (not part_rhythm) and (not metric_rhythm):
            raise ValueError('INSTRUMENTATION_PLANNED_GRAMMAR_NOT_IMPLEMENTED')
        if part_count is None:
            part_count = len(instrumentation['parts'])
    if rhythm_section is not None:
        from score_data_generator.notation.rhythm_section import normalize_rhythm_section, PHRASE_POLICY
        if instrumentation is None or grammar is not None or register_profile != 'normal':
            raise ValueError('RHYTHM_SECTION_COMBINATION_SCOPE')
        rhythm_section = normalize_rhythm_section(rhythm_section, instrumentation=instrumentation, meter=meter)
        if 'form_measures' in rhythm_section and rhythm_section['form_measures'] != measure_count:
            raise ValueError('RHYTHM_SECTION_FORM_MEASURES')
        if tablature is not None and rhythm_section['policy_id'] != PHRASE_POLICY:
            raise ValueError('BAND_TAB_REQUIRES_PHRASE_POLICY')
        if rhythm_section['policy_id'] == PHRASE_POLICY and measure_count < 8:
            raise ValueError('BAND_PHRASE_REQUIRES_EIGHT_MEASURES')
    if instrumentation is not None and instrumentation['policy_id'] == 'declarative-instruments-v2' and (rhythm_section is None):
        raise ValueError('FULL_KIT_REQUIRES_RHYTHM_SECTION')
    if tablature is not None:
        from score_data_generator.core.tablature import normalize_tablature
        if instrumentation is None:
            raise ValueError('TAB_REQUIRES_DECLARED_INSTRUMENTATION')
        tablature = normalize_tablature(tablature, instrumentation)
        if tablature.get('bends') and (register_profile != 'normal' or rest_plan != 'none'):
            raise ValueError('TAB_BEND_REGISTER_OR_REST_PLAN_SCOPE')
        simple_tied_tab = tablature['policy_id'] == 'modern-string-tab-v2' and notation is not None and (notation['policy'] == 'common-pitched-notation-v1') and (set(notation['targets']) <= {'relation:tie', 'relation:slur'})
        from score_data_generator.notation.rule_music import instrumental_route
        from score_data_generator.notation.phrase_expression import LEVEL_TARGETS
        route = instrumental_route({'score_variation': score_variation, 'instrumentation': instrumentation}, family)
        rule_tab = (route is not None and route.logical_family == 'fretted_guitar'
            and notation is not None and notation['policy'] == 'common-pitched-notation-v1'
            and set(notation['targets']) <= {*LEVEL_TARGETS,
                'articulation:tenuto', 'articulation:staccato', 'articulation:accent',
                'hairpin:cres', 'hairpin:dim'})
        if notation is not None and (not (simple_tied_tab or rule_tab)) or navigation != 'none':
            raise ValueError('TAB_COMPLEX_NOTATION_NOT_IMPLEMENTED')
        if tablature.get('techniques') and (register_profile != 'normal' or measure_count - (2 if rest_plan == 'planned' else 0) < len(tablature['techniques']['kinds'])):
            raise ValueError('TAB_TECHNIQUE_REGISTER_OR_ACTIVE_PHRASE_BUDGET')
    if page_layout is not None:
        from score_data_generator.planning.page_request import page_policy
        page_layout = page_policy(page_layout)
        if 'part_labels' in page_layout:
            from score_data_generator.notation.part_labels import normalize_for_instrumentation
            if family != 'ensemble_score_bounded' or instrumentation is None or page_count != 1 or (tablature is not None):
                raise ValueError('PART_LABELS_INTENT_SCOPE')
            page_layout['part_labels'] = normalize_for_instrumentation(page_layout['part_labels'], instrumentation).as_mapping()
    count = {'piano_grand_staff': 1, 'piano_vocal': 2, 'choir_satb_open': 4, 'ensemble_score_bounded': 6, 'lead_sheet': 1}[family] if part_count is None else part_count
    verses = 0
    texture = texture or {'piano_grand_staff': 'broken_chord_bass', 'piano_vocal': 'block_chord', 'choir_satb_open': 'homophonic', 'ensemble_score_bounded': 'roles', 'lead_sheet': 'melody_harmony'}[family]
    if any((type(n) is not int for n in (measure_count, page_count, count, verses, concert_fifths, *meter))) or not 4 <= measure_count <= (page_layout['max_measures'] if page_layout else 16) or (not 1 <= page_count <= 4) or (not page_layout and (measure_count % page_count or not 2 <= measure_count // page_count <= 8)) or (tuple(meter) not in (GROUPED_METERS if grouped else METERS if grammar is not None else {(4, 4), (3, 4), (6, 8)})):
        raise ValueError('MUSICAL_MEASURE_PAGE_METER_BUDGET')
    allowed_count = {'piano_grand_staff': {1}, 'piano_vocal': {2}, 'choir_satb_open': {4}, 'ensemble_score_bounded': {6, 7, 8}, 'lead_sheet': {1}}[family]
    if instrumentation is not None:
        allowed_count = {len(instrumentation['parts'])}
    if count not in allowed_count or texture not in TEXTURES[family] or verses not in ({0, 1, 2} if family in {'piano_vocal', 'choir_satb_open'} else {0}) or (not (-7 if grammar is not None else -2) <= concert_fifths <= (7 if grammar is not None else 2)) or (register_profile not in {'normal', 'low', 'high'}) or (rest_plan not in {'planned', 'none'}):
        raise ValueError('UNSUPPORTED_MUSICAL_PROFILE')
    if ensemble_context is not _ABSENT_MOTION:
        from score_data_generator.notation.ensemble_context import normalize
        ensemble_context = normalize(ensemble_context, instrumentation=instrumentation, measure_count=measure_count)
        if family != 'ensemble_score_bounded' or instrumentation is None or composition is None or (grammar is None):
            raise ValueError('ENSEMBLE_CONTEXT_COMPOSABLE_INSTRUMENTAL_REQUIRED')
    if ensemble_interaction is not None:
        from score_data_generator.notation.ensemble_interaction import normalize_policy, check_context
        ensemble_interaction = normalize_policy(ensemble_interaction)
        check_context(family=family, instrumentation=instrumentation, meter=meter, measure_count=measure_count, page_count=page_count, texture=texture, register_profile=register_profile, rest_plan=rest_plan, navigation=navigation, grammar=grammar, extras=(notation, tablature, techniques, polyphony, rhythm_section, None, repedal, measure_repeats, piano_layout, beat_repeats))
    minor_context = None
    if type(grammar) is dict and grammar.get('mode') == 'minor' and (composition is not None):
        minor_context = {'composition': composition, 'grammar': grammar, 'polyphony': polyphony, 'harmony': harmony, 'page_layout': page_layout, 'measure_count': measure_count, 'page_count': page_count, 'meter_count': meter[0], 'meter_unit': meter[1], 'part_count': count, 'texture': texture, 'concert_fifths': concert_fifths, 'register_profile': register_profile, 'navigation': navigation, 'rest_plan': rest_plan, **{k: v for k, v in (('notation', notation), ('instrumentation', instrumentation), ('tablature', tablature), ('techniques', techniques), ('rhythm_section', rhythm_section), ('repedal', repedal), ('measure_repeats', measure_repeats), ('beat_repeats', beat_repeats), ('ensemble_interaction', ensemble_interaction), ('piano_layout', piano_layout)) if v is not None}, **({'harmony_response': harmony_response} if harmony_response is not _ABSENT_RESPONSE else {}), **({'harmony_bass': harmony_bass} if harmony_bass is not _ABSENT_BASS else {}), **({'voicing': voicing} if voicing is not _ABSENT_VOICING else {}), **({'score_variation': score_variation} if isinstance(score_variation, dict) and score_variation.get('policy_id') in {'rule-sampled-tonal-music-v1', 'rule-sampled-advanced-tonal-music-v1', 'rule-sampled-varied-tonal-music-v1', 'rule-sampled-varied-tonal-music-v2', 'rule-sampled-varied-tonal-music-v3', 'rule-sampled-varied-tonal-music-v4'} else {}), **({'pitch_motion': pitch_motion} if pitch_motion is not _ABSENT_MOTION else {})}
    if grammar is not None:
        from score_data_generator.planning.grammar_request import normalize_grammar
        grammar_context = minor_context if minor_context is not None else {'phrase_distribution': phrase_distribution} if phrase_distribution is not _ABSENT_MOTION else None
        if beat_chain:
            grammar_context = {**(grammar_context or {}), 'beat_repeats': beat_repeats}
        grammar = normalize_grammar(grammar, meter=meter, measure_count=measure_count, family=family, fifths=concert_fifths, **{'music_context': grammar_context} if grammar_context is not None else {})
    timeline = grammar.get('meter_timeline') if grammar is not None else None
    from score_data_generator.notation.accompaniment_patterns import METERED_POLICY, POLICIES
    metered = polyphony is not None and polyphony['policy_id'] == METERED_POLICY
    from score_data_generator.notation.phrase_continuity import METERED_POLICY as METERED_CONTINUITY
    if metered or (grammar is not None and grammar.get('continuity', {}).get('policy_id') == METERED_CONTINUITY):
        if not (metered and timeline is not None and (grammar.get('continuity', {}).get('policy_id') == METERED_CONTINUITY)):
            raise ValueError('METERED_PIANO_REQUIRES_ALL_COMPONENTS')
    if timeline is not None and grouped and (not metric_rhythm):
        if composition is None or family != 'piano_grand_staff' or count != 1 or (verses != 0) or (register_profile != 'normal') or (page_count != 1) or (not 4 <= measure_count <= 8) or (navigation != 'none') or (rest_plan != 'none') or (polyphony is None) or (polyphony['policy_id'] != ('grouped-piano-accompaniment-v2' if voicing is not _ABSENT_VOICING else 'grouped-piano-accompaniment-v1')) or (grammar.get('continuity', {}).get('policy_id') != 'role-aware-phrase-continuity-v3') or any((x is not None for x in (None if point_notation else notation, instrumentation, tablature, rhythm_section, None, repedal, techniques, measure_repeats, beat_repeats))) or (page_layout is None) or (page_layout['profile'] != 'standard') or (page_layout['length_mode'] != 'fixed') or (page_layout['page_format'] != 'A4_portrait'):
            raise ValueError('GROUPED_METER_COMPOSITION_SCOPE')
    elif timeline is not None and (not metric_rhythm):
        if family != ('piano_grand_staff' if metered else 'lead_sheet') or count != 1 or verses != 0 or (register_profile != 'normal') or (page_count != 1) or (not 4 <= measure_count <= 16) or (navigation != 'none') or (not metered and polyphony is not None) or any((x is not None for x in (notation, instrumentation, tablature, rhythm_section, None, repedal, techniques))) or (page_layout is not None and (page_layout['profile'] not in {'standard', 'sparse_excerpt'} or page_layout['length_mode'] != 'fixed')) or (not metered and harmony is not None and (type(harmony) is not dict or 'policy_id' in harmony)):
            raise ValueError('METER_TIMELINE_COMBINATION_NOT_IMPLEMENTED')
    if grammar is not None and 'continuity' in grammar:
        from score_data_generator.notation.accompaniment_patterns import supports_planned_piano
        from score_data_generator.notation.pedal_policy import metric_axes_context
        metric_pedals = metric_axes_context(family, composition, grammar, repedal)
        if any((x is not None for x in (None, None if point_notation else notation, tablature, instrumentation, None if metric_pedals else repedal, techniques))) or navigation != 'none' or register_profile != 'normal' or (polyphony is not None and (not supports_planned_piano(polyphony))):
            raise ValueError('CONTINUITY_NOTATION_OR_TEXTURE_NOT_IMPLEMENTED')
    if polyphony is not None and polyphony['policy_id'] in POLICIES:
        from score_data_generator.notation.accompaniment_patterns import check_context
        check_context(family=family, meter=meter, grammar=grammar, register_profile=register_profile, rest_plan=rest_plan, policy_id=polyphony['policy_id'], **{'music_context': minor_context} if minor_context is not None else {'music_context': {'voicing': voicing, **({'score_variation': score_variation} if score_variation is not _ABSENT_MOTION else {})}} if voicing is not _ABSENT_VOICING else {'music_context': {'score_variation': score_variation}} if isinstance(score_variation, dict) and score_variation.get('policy_id') in RULE_SAMPLING_POLICIES else {})
    if grammar is not None and 'nested_tuplet' in grammar:
        if family != 'lead_sheet' or tuple(meter) != (4, 4) or any((x is not None for x in (polyphony, None, notation, tablature, instrumentation, repedal))) or (navigation != 'none'):
            raise ValueError('NESTED_TUPLET_COMBINATION_NOT_IMPLEMENTED')
    if grammar is not None and 'mixed_tuplet' in grammar:
        if polyphony is not None or (notation or {}).get('joints') or grammar['midbar_clef']:
            raise ValueError('MIXED_TUPLET_COMBINATION_NOT_IMPLEMENTED')
    harmony = {'qualities': ['major', 'minor', 'dominant7'], 'slash_bass': True, 'display': family == 'lead_sheet'} if harmony is None else harmony
    from score_data_generator.planning.harmony_request import structured, check_context, normalize_policy
    if structured(harmony):
        harmony = normalize_policy(harmony)
        check_context(harmony, family=family, grammar=grammar, polyphony=polyphony, tablature=tablature, rhythm_section=rhythm_section, techniques=techniques, repedal=repedal, notation=notation, register_profile=register_profile, navigation=navigation, meter=meter, measure_count=measure_count, page_count=page_count, part_count=count, texture=texture, rest_plan=rest_plan, page_layout=page_layout, instrumentation=instrumentation, ensemble_interaction=ensemble_interaction, measure_repeats=measure_repeats, beat_repeats=beat_repeats, piano_layout=piano_layout, composable=composition is not None, rule_selection=score_variation, **{'harmony_response': harmony_response} if harmony_response is not _ABSENT_RESPONSE else {})
    elif type(harmony) is not dict or set(harmony) != {'qualities', 'slash_bass', 'display'} or type(harmony['qualities']) is not list or (not harmony['qualities']) or (len(set(harmony['qualities'])) != len(harmony['qualities'])) or any((q not in QUALITIES for q in harmony['qualities'])) or any((type(harmony[k]) is not bool for k in ('slash_bass', 'display'))):
        raise ValueError('UNSUPPORTED_HARMONY_REQUEST')
    if harmony_bass is not _ABSENT_BASS:
        from score_data_generator.notation.harmony_bass import normalize_policy as normalize_bass
        harmony_bass = normalize_bass(harmony_bass, harmony)
        if composition is None:
            raise ValueError('HARMONY_BASS_COMPOSABLE_PLANNED_PIANO_REQUIRED')
    if piano_layout is not None:
        from score_data_generator.notation.piano_layout import normalize_policy, check_context
        piano_layout = normalize_policy(piano_layout)
        if 'register_window' in piano_layout and composition is None:
            raise ValueError('PIANO_LAYOUT_REGISTER_WINDOW_COMPOSABLE_REQUIRED')
        check_context(family=family, measures=measure_count, pages=page_count, meter=meter, grammar=grammar, polyphony=polyphony, register=register_profile, rest_plan=rest_plan, navigation=navigation, extras=(None if point_notation else notation, instrumentation, tablature, techniques, rhythm_section, None, repedal, measure_repeats, beat_repeats), **{'music_context': minor_context} if minor_context is not None else {'music_context': {'phrase_distribution': phrase_distribution}} if phrase_distribution is not _ABSENT_MOTION else {})
    navigation_for_profile(navigation, 'validation', measure_count)
    from score_data_generator.planning.notation_request import normalize_notation
    from score_data_generator.core.musical_notation import POLICY
    notation = normalize_notation(notation, family, measure_count=horizon) if notation is not None else None
    from score_data_generator.notation.music_combinations import validate_repedal_notation_combination
    validate_repedal_notation_combination(repedal, notation)
    if grammar is not None and notation is not None:
        if notation['joints'] or {'tremolo_pair:measured', 'cross_staff:beam'} & set(notation['targets']):
            if notation.get('policy') != 'common-pitched-notation-v1' or not notation['joints'] or tuple(meter) != (4, 4):
                raise ValueError('GRAMMAR_PIANO_JOINT_PACKET_COMBINATION_NOT_IMPLEMENTED')
        if 'relation:tie' in notation['targets'] and 'relation:tie' not in grammar['rhythm_targets']:
            raise ValueError('GRAMMAR_NOTATION_TIE_REQUIRES_PLANNED_RHYTHM_TIE')
    controls = normalize_time_controls(time_controls or [], measure_count=measure_count, meter=meter, part_count=count, tempo_timeline=None if tempo_timeline is _ABSENT_TEMPO else tempo_timeline, **{'notation_profile': POLICY} if notation is not None else {}, **{'meter_timeline': timeline} if timeline is not None else {}, **{'part_rhythm': True} if part_rhythm else {})
    if measure_repeats is not None:
        from score_data_generator.notation.measure_repeats import normalize_policy, selected_v2
        measure_repeats = normalize_policy(measure_repeats, measure_count)
        if not selected_v2(measure_repeats) and (family != 'lead_sheet' or tuple(meter) != (4, 4) or count != 1 or (verses != 0) or (page_count != 1) or (not 4 <= measure_count <= 12) or (register_profile != 'normal') or (navigation != 'none') or any((x is not None for x in (notation, grammar, instrumentation, tablature, techniques, polyphony, rhythm_section, None, repedal))) or ('policy_id' in harmony) or (page_layout is not None and (page_layout['profile'] not in {'standard', 'sparse_excerpt'} or page_layout['length_mode'] != 'fixed'))):
            raise ValueError('MEASURE_REPEAT_SCOPE_NOT_IMPLEMENTED')
        if not selected_v2(measure_repeats) and rest_plan == 'planned' and any((n in {2, 3} or n - 1 in {2, 3} for n in measure_repeats['measures'])):
            raise ValueError('MEASURE_REPEAT_PLANNED_SILENCE_CONFLICT')
        pairs = {m for n in measure_repeats.get('measures', ()) for m in (n - 1, n)}
        if any((c['measure_index'] in pairs and (not (c['measure_index'] == 1 and c['onset'] == [0, 1] and (c['kind'] == 'tempo'))) for c in controls)):
            raise ValueError('MEASURE_REPEAT_LOCAL_TIME_CONTROL_SCOPE')
    if beat_repeats is not None:
        from score_data_generator.notation.beat_repeats import normalize_policy, selected_v2 as beat_v2
        beat_repeats = normalize_policy(beat_repeats, measure_count)
        if not beat_v2(beat_repeats) and (family != 'lead_sheet' or tuple(meter) != (4, 4) or count != 1 or (verses != 0) or (page_count != 1) or (not 4 <= measure_count <= 8) or (register_profile != 'normal') or (navigation != 'none') or any((x is not None for x in (notation, grammar, instrumentation, tablature, techniques, polyphony, rhythm_section, None, repedal, measure_repeats, piano_layout))) or ('policy_id' in harmony) or (page_layout is not None and (page_layout['profile'] not in {'standard', 'sparse_excerpt'} or page_layout['length_mode'] != 'fixed' or ('text_lanes' in page_layout and page_layout['text_lanes']['policy_id'] != COMPACT_V2_POLICY)))):
            raise ValueError('BEAT_REPEAT_SCOPE_NOT_IMPLEMENTED')
        if not beat_v2(beat_repeats) and (len(controls) > 1 or any((c['kind'] != 'tempo' or c['measure_index'] != 1 or c['onset'] != [0, 1] or (c['scope'] != 'global') or ((c['beat_unit'], c['beat_dots']) != (4, 0)) for c in controls))):
            raise ValueError('BEAT_REPEAT_INITIAL_TEMPO_ONLY')
    if tempo_timeline is not _ABSENT_TEMPO:
        from score_data_generator.notation.tempo_timeline import check_controls
        from score_data_generator.notation.rational_tuplets import selected as rational
        durations = None
        if rational(grammar):
            from score_data_generator.notation.meter_timeline import metric_context
            durations = [m.duration for m in metric_context(timeline, meter, grammar['beat_groups'], measure_count, pickup_duration=Fraction(*grammar['pickup_duration']) if grammar.get('pickup_duration') is not None else None)]
        check_controls(controls, measure_count, tempo_timeline, meter=meter, measure_durations=durations, grammar=grammar)
    if page_layout is not None:
        from score_data_generator.notation.document_presentation import validate_tempo_request
        validate_tempo_request(page_layout, controls, None if tempo_timeline is _ABSENT_TEMPO else tempo_timeline)
    if timeline is not None and tempo_timeline is _ABSENT_TEMPO:
        tempos = [c for c in controls if c['kind'] == 'tempo']
        if len(tempos) > 1 or any((c['measure_index'] != 1 or c['onset'] != [0, 1] or (not grouped and (c['beat_unit'], c['beat_dots']) != (4, 0)) for c in tempos)):
            raise ValueError('METER_TIMELINE_FIXED_INITIAL_QUARTER_TEMPO')
    if composition is None and page_layout is not None and ('text_lanes' in page_layout):
        if family not in {'lead_sheet', 'piano_grand_staff'} or count != 1 or verses or (page_count != 1) or (not 4 <= measure_count <= 8) or (navigation != 'none') or ((grammar or {}).get('mode', 'major') != 'major') or any((x is not None for x in (tablature, instrumentation, None, techniques, repedal, measure_repeats))) or (beat_repeats is not None and page_layout['text_lanes']['policy_id'] != COMPACT_V2_POLICY) or (not harmony['display']) or (len(controls) != 1) or (controls[0]['kind'] != 'tempo') or (controls[0]['scope'] != 'global') or (controls[0]['placement'] != 'above') or (controls[0]['measure_index'] != 1) or (controls[0]['onset'] != [0, 1]) or (controls[0]['bpm'] is None):
            raise ValueError('TEXT_LANES_REQUEST_SCOPE')
    if techniques is not None:
        from score_data_generator.core.instrument_techniques import normalize_techniques
        techniques = normalize_techniques(techniques, instrumentation, measure_count=measure_count, meter=meter)
        if len(controls) + len(techniques['states']) > 12:
            raise ValueError('TECHNIQUE_AND_TIME_CONTROL_BUDGET')
    if grammar is not None and grammar['pickup_duration'] and any((c['measure_index'] == 1 and Fraction(*c['onset']) >= Fraction(*grammar['pickup_duration']) for c in controls)):
        raise ValueError('GRAMMAR_TIME_CONTROL_OUTSIDE_PICKUP')
    targets = ['topology:staff_groups', 'music:phrase_plan']
    if tablature is not None and tablature.get('techniques'):
        targets.extend(('tablature_technique:' + kind for kind in tablature['techniques']['kinds']))
    if tablature is not None and tablature.get('bends'):
        targets.extend(('tablature_bend:' + kind for kind in tablature['bends']['kinds']))
    if polyphony is not None and polyphony['policy_id'] in POLICIES:
        from score_data_generator.notation.accompaniment_patterns import pattern_for_measure
        phrase_measures = grammar['continuity']['phrase_measures']
        scheduled = {pattern_for_measure(polyphony['patterns'], phrase_measures, number, policy_id=polyphony['policy_id']) for number in range(1, measure_count + 1, phrase_measures)}
        targets.extend(('texture:piano_accompaniment_' + pattern for pattern in scheduled))
    elif texture in {'block_chord', 'broken_chord_bass'}:
        targets.append('texture:' + texture)
    if navigation != 'none':
        nav = navigation_for_profile(navigation, 'validation', measure_count)
        if nav.repeats:
            targets.append('navigation:repeat')
        if nav.endings:
            targets.append('navigation:ending')
        targets += ['navigation:' + m.kind for m in nav.marks]
    if register_profile != 'normal':
        targets.append('register:' + ('lower' if register_profile == 'low' else 'upper'))
    if rest_plan == 'planned':
        targets += ['rest:full_measure', 'rest:planned_reentry']
    if harmony['display']:
        targets += ['harmony:timed_symbols']
    if beat_repeats is not None:
        targets.append('repeat:previous_beat')
    targets += ['time:' + c['kind'] for c in controls]
    if any((c['bpm'] for c in controls)):
        targets.append('time:metronome_glyph')
    if notation is not None:
        targets.extend(notation['targets'])
        targets.extend(('joint:' + joint for joint in notation['joints']))
    if grammar is not None:
        from score_data_generator.planning.grammar_request import grammar_targets
        targets.extend(grammar_targets(grammar, meter, concert_fifths))
    modern = grammar is not None or (notation is not None and notation.get('policy') == 'common-pitched-notation-v1')
    result = {'schema_version': 'sdg_musical_intent', 'measure_count': measure_count, 'page_count': page_count, 'meter_count': meter[0], 'meter_unit': meter[1], 'part_count': count, 'texture': texture, 'concert_fifths': concert_fifths, 'register_profile': register_profile, 'time_controls': controls, 'navigation': navigation, 'rest_plan': rest_plan, 'harmony': harmony, 'targets': sorted(set(targets)), **({'notation': notation} if notation is not None else {}), **({'grammar': grammar} if grammar is not None else {}), **({'instrumentation': instrumentation} if instrumentation is not None else {}), **({'ensemble_interaction': ensemble_interaction} if ensemble_interaction is not None else {}), **({'rhythm_section': rhythm_section} if rhythm_section is not None else {}), **{}, **({'repedal': repedal} if repedal is not None else {}), **({'measure_repeats': measure_repeats} if measure_repeats is not None else {}), **({'beat_repeats': beat_repeats} if beat_repeats is not None else {}), **({'rhythm_slash': rhythm_slash} if rhythm_slash is not _ABSENT_SLASH else {}), **({'piano_layout': piano_layout} if piano_layout is not None else {}), **({'harmony_response': harmony_response} if harmony_response is not _ABSENT_RESPONSE else {}), **({'harmony_bass': harmony_bass} if harmony_bass is not _ABSENT_BASS else {}), **({'voicing': voicing} if voicing is not _ABSENT_VOICING else {}), **({'pitch_motion': pitch_motion} if pitch_motion is not _ABSENT_MOTION else {}), **({'register_plan': register_plan} if register_plan is not _ABSENT_MOTION else {}), **({'score_variation': score_variation} if score_variation is not _ABSENT_MOTION else {}), **({'piano_hand_plan': piano_hand_plan} if piano_hand_plan is not _ABSENT_MOTION else {}), **({'fingering_plan': fingering_plan} if fingering_plan is not _ABSENT_MOTION else {}), **({'ossia_plan': ossia_plan} if ossia_plan is not _ABSENT_MOTION else {}), **({'ensemble_context': ensemble_context} if ensemble_context is not _ABSENT_MOTION else {}), **({'phrase_distribution': phrase_distribution} if phrase_distribution is not _ABSENT_MOTION else {}), **({'tempo_timeline': tempo_timeline} if tempo_timeline is not _ABSENT_TEMPO else {}), **({'tablature': tablature} if tablature is not None else {}), **({'techniques': techniques} if techniques is not None else {}), **({'polyphony': polyphony} if polyphony is not None else {}), **({'page_layout': page_layout} if page_layout is not None else {})}
    from score_data_generator.notation.measure_repeats import selected_v2, check_context as repeat_context
    if selected_v2(measure_repeats):
        repeat_context(family, result)
    if composition is not None:
        from score_data_generator.notation.music_features import normalize_selector, check_scope
        result['composition'] = normalize_selector(composition, canonical='harmony_display_selection' in composition, display_explicit=type(harmony) is dict and 'display' in harmony)
        check_scope(family, result)
    from score_data_generator.notation.piano_engraving import check_context
    check_context(family, result)
    from score_data_generator.notation.adaptive_staff_gap import check_context as check_gap
    check_gap(family, result)
    return result


def validate_musical_intent(value, family):
    if type(value) is not dict or value.get('schema_version') != 'sdg_musical_intent':
        raise ValueError('INVALID_MUSICAL_INTENT_CONTRACT')
    if type(value) is dict and 'composition_strategy' in value:
        from score_data_generator.notation.composition_strategy import validate_intent
        validate_intent(value, family)
        normalized = build_musical_intent(family, **{k: v for k, v in value.items() if k not in {'schema_version', 'meter_count', 'meter_unit', 'targets'}}, meter=(value['meter_count'], value['meter_unit']))
        if normalized != value:
            raise ValueError('COMPOSITION_STRATEGY_INTENT_NOT_CANONICAL')
        return
    fields = {'schema_version', 'measure_count', 'page_count', 'meter_count', 'meter_unit', 'part_count', 'texture', 'concert_fifths', 'register_profile', 'time_controls', 'navigation', 'rest_plan', 'harmony', 'targets'}
    fields.update(k for k in ('notation', 'grammar', 'instrumentation', 'tablature') if k in value)
    if type(value) is dict and 'page_layout' in value:
        fields.add('page_layout')
    if type(value) is dict and 'techniques' in value:
        fields.add('techniques')
    if type(value) is dict and 'rhythm_section' in value:
        fields.add('rhythm_section')
    if type(value) is dict and 'repedal' in value:
        fields.add('repedal')
    if type(value) is dict and 'measure_repeats' in value:
        from score_data_generator.notation.measure_repeats import normalize_policy
        normalize_policy(value['measure_repeats'], value.get('measure_count'))
        fields.add('measure_repeats')
    if type(value) is dict and 'beat_repeats' in value:
        from score_data_generator.notation.beat_repeats import normalize_policy
        normalize_policy(value['beat_repeats'], value.get('measure_count'))
        fields.add('beat_repeats')
    if type(value) is dict and 'rhythm_slash' in value:
        from score_data_generator.notation.rhythm_slash import normalize_policy
        normalize_policy(value['rhythm_slash'], value.get('measure_count'))
        fields.add('rhythm_slash')
    if type(value) is dict and 'piano_layout' in value:
        from score_data_generator.notation.piano_layout import normalize_policy
        normalize_policy(value['piano_layout'])
        fields.add('piano_layout')
    if type(value) is dict and 'polyphony' in value:
        fields.add('polyphony')
    if type(value) is dict and 'ensemble_interaction' in value:
        fields.add('ensemble_interaction')
    if type(value) is dict and 'composition' in value:
        fields.add('composition')
    if type(value) is dict and 'harmony_response' in value:
        from score_data_generator.notation.harmony_response import normalize_policy
        normalize_policy(value['harmony_response'])
        fields.add('harmony_response')
    if type(value) is dict and 'phrase_distribution' in value:
        from score_data_generator.notation.phrase_distribution import normalize_policy
        normalize_policy(value['phrase_distribution'])
        fields.add('phrase_distribution')
    if type(value) is dict and 'pitch_motion' in value:
        from score_data_generator.notation.pitch_motion import normalize_policy
        normalize_policy(value['pitch_motion'])
        fields.add('pitch_motion')
    if type(value) is dict and 'register_plan' in value:
        from score_data_generator.notation.register_plan import normalize_policy
        normalize_policy(value['register_plan'])
        fields.add('register_plan')
    if type(value) is dict and 'score_variation' in value:
        from score_data_generator.notation.score_variation import normalize
        normalize(value['score_variation'])
        fields.add('score_variation')
    if type(value) is dict and 'piano_hand_plan' in value:
        from score_data_generator.notation.piano_hand_plan import normalize
        normalize(value['piano_hand_plan'])
        fields.add('piano_hand_plan')
    if type(value) is dict and 'fingering_plan' in value:
        from score_data_generator.notation.fingering_plan import normalize
        normalize(value['fingering_plan'])
        fields.add('fingering_plan')
    if type(value) is dict and 'ossia_plan' in value:
        from score_data_generator.notation.ossia import normalize
        normalize(value['ossia_plan'])
        fields.add('ossia_plan')
    if type(value) is dict and 'ensemble_context' in value:
        from score_data_generator.notation.ensemble_context import normalize
        normalize(value['ensemble_context'], instrumentation=value.get('instrumentation'), measure_count=value.get('measure_count'))
        fields.add('ensemble_context')
    if type(value) is dict and 'voicing' in value:
        from score_data_generator.notation.voicing import normalize_policy
        normalize_policy(value['voicing'], value.get('harmony'))
        fields.add('voicing')
    if type(value) is dict and 'harmony_bass' in value:
        from score_data_generator.notation.harmony_bass import normalize_policy
        normalize_policy(value['harmony_bass'], value.get('harmony'))
        fields.add('harmony_bass')
    if type(value) is dict and 'tempo_timeline' in value:
        from score_data_generator.notation.tempo_timeline import normalize_policy
        normalize_policy(value['tempo_timeline'])
        fields.add('tempo_timeline')
    if type(value) is not dict or set(value) != fields:
        raise ValueError('MUSICAL_INTENT_FIELDS')
    normalized = build_musical_intent(family, **{k: v for k, v in value.items() if k not in {'schema_version', 'meter_count', 'meter_unit', 'targets'}}, meter=(value['meter_count'], value['meter_unit']))
    if normalized != value:
        raise ValueError('MUSICAL_INTENT_NOT_CANONICAL')


def compose_musical(request):
    from .musical_score import compose_musical_score
    return compose_musical_score(request)


def make_time_controls(identity, intent, staves):
    from score_data_generator.core.metronome import DISPLAY_POLICY
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    from score_data_generator.notation.tempo_timeline import curve_selected
    from score_data_generator.core.musical import AnchoredTempoControl, MetricTempoControl
    from score_data_generator.core.music_features import MetricTempoRelation
    result = []
    for n, row in enumerate(intent["time_controls"], 1):
        staff = next(s for s in staves if row["scope"] == "global" or s.part_id == row["part_id"])
        anchored = curve_selected(intent.get('tempo_timeline')) and row['kind'] == 'tempo'
        metric = next((r for r in intent.get('tempo_timeline',{}).get('metric_relations',[]) if r['control_id']==row.get('control_id')),None)
        cls = MetricTempoControl if intent.get("tempo_timeline",{}).get("policy_id")=="anchored-tempo-curve-v2" and anchored else AnchoredTempoControl if anchored else ScopedTimeControl
        result.append(cls(row['control_id'] if anchored else f"time_{identity}_{n:03d}", row["kind"], row["text"],
            TimeAnchor(row["measure_index"], Fraction(*row["onset"]), staff.part_id, staff.staff_id),
            placement=row["placement"], metronome_quarter_bpm=row["bpm"] if (row["beat_unit"], row["beat_dots"]) == (4, 0) else None,
            scope=row["scope"], beat_unit=row["beat_unit"], beat_dots=row["beat_dots"], metronome_bpm=row["bpm"],
            display_policy=DISPLAY_POLICY if "notation" in intent or grouped_meter_selected(intent)
                or "part_rhythm_plan" in intent.get("grammar", {})
                or intent.get('pattern_policy', {}).get('policy_id') == 'phrase-aware-drum-grooves-v1'
                else "native_metrend_quarter_glyph_v1",
            **({'return_to_control_id': row['return_to_control_id']} if anchored else {}),
            **({'metric_relation':MetricTempoRelation(**metric)} if metric else {})))
    return tuple(result)
