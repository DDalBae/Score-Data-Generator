"""Portable request-to-parent joins for the explicitly composable mode.

The immutable normalized request is replayed without a compiler, composer or
typed Score. Per-parent stages and both identities are reconstructed from its
choices; an embedded receipt or prior validation result is never authority.
"""
from copy import deepcopy
from score_data_generator.notation.ossia import complete_piano_view

from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.notation.music_features import (
    POLICY as COMPOSITION, normalize_selector, source_identity, composition_binding, engraving_key,
    principal_source_identity, principal_music_content_key)
from score_data_generator.notation.structured_harmony import normalize_policy as harmony_policy
from score_data_generator.notation.accompaniment_patterns import (
    POLICY as A1, normalize_policy as accompaniment_policy, pattern_for_measure)
from score_data_generator.notation.phrase_continuity import normalize_continuity, POLICY as C1
from .contract import canonical_digest, digest, portable_text, require
from .harmony_source_authority import MAX_OWNER_BYTES, _MUSIC_FIELDS, _controls, _seed, _rank
from score_data_generator.notation.meter_timeline import selected as grouped_meter, GROUPED_METERS, normalize_timeline

from score_data_generator.notation.part_rhythm import selected as part_selected, BUNDLE as PART_BUNDLE
from score_data_generator.notation.phrase_piano import selected as phrase_piano_selected
from score_data_generator.notation.metric_rhythm import (selected as metric_selected,
    pickup_selected, metric_context_from_grammar)
from score_data_generator.notation.sectional_form import selected_v2, normalize as normalize_form

POLICY = "composable-music-source-authority-v1"
_CONTEXTS = {"lead_sheet": (1, 0, "melody_harmony"),
    "piano_vocal": (2, 0, "broken_chord_bass"), "piano_grand_staff": (1, 0, "broken_chord_bass")}
_GRAMMAR_FIELDS = {"policy_id", "style", "mode", "minor_policy", "beat_groups", "meter_display",
    "rhythm_targets", "pickup_duration", "key_changes", "midbar_clef"}
_PARENT_FIELDS = {"score_id", "score_index", "seed", "engraving_seed", "split", "family", "complexity",
    "scenario", "page_count", "fonts", "variant_seeds", "intent", "continuity",
    "capture_specs", "paired_capture_seeds", "layout_candidates", "score_views", "composition", "engraving_key"}


def _selected(value):
    return type(value) is dict and value.get("policy_id") == COMPOSITION


def _grammar(value, meter=(4, 4), measures=4, *, family=None, music=None):
    grouped = grouped_meter({'grammar': value})
    part_rhythm = part_selected({'grammar': value})
    phrase_piano = phrase_piano_selected(music)
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    beat_policy = (music or {}).get('beat_repeats')
    beat_chain = beat_v2(beat_policy)
    metric = metric_selected(value)
    long_form = selected_v2(value)
    if long_form:
        require(metric and value['section_form'] == normalize_form(value['section_form'], measures), 'COMPOSITION_REQUEST_SECTION_FORM_CONTEXT')
    phrase = type(value) is dict and 'phrase_variation' in value
    optional = {'part_rhythm_plan'} if part_rhythm else {'continuity', 'meter_timeline'} if grouped else {'continuity'}
    if phrase_piano:
        optional = {'tuplet_presentation'}
    if metric:
        optional |= {'metric_rhythm', 'tuplet_presentation', 'state_context', 'section_form'}
    context = type(value) is dict and 'state_context' in value
    tonal = type(value) is dict and 'tonal_context' in value
    if tonal:
        from score_data_generator.notation.tonal_context import grammar_scope as tonal_scope, normalize_policy
        require(value['tonal_context'] == normalize_policy(value['tonal_context']), 'COMPOSITION_REQUEST_TONAL_CONTEXT')
        tonal_scope(value, family=family, meter=meter, measures=measures)
        optional.add('tonal_context')
    if context:
        from score_data_generator.notation.state_context import grammar_scope, normalize as normalize_state
        expected_context = normalize_state(value['state_context'], **{'measure_count': measures} if long_form else {}) if tonal or metric else grammar_scope(value, family=family, meter=meter, measures=measures, phrase_distribution=(music or {}).get('phrase_distribution'))
        require((part_rhythm or phrase_piano or tonal or metric) and value['state_context'] == expected_context, 'COMPOSITION_REQUEST_STATE_CONTEXT')
        optional.add('state_context')
    require(type(value) is dict and set(value) - (optional | ({'phrase_variation'} if phrase else set())) == _GRAMMAR_FIELDS, 'COMPOSITION_REQUEST_GRAMMAR_FIELDS')
    row = deepcopy(value)
    if metric:
        from score_data_generator.notation.metric_rhythm import validate_canonical_grammar
        validate_canonical_grammar(row, meter=meter, measure_count=measures, family=family)
    if phrase_piano and 'tuplet_presentation' in row:
        display = row['tuplet_presentation']
        require(type(display) is dict and set(display) == {'number_format', 'bracket', 'beam_subdivision'} and (display['number_format'] in {'number', 'ratio'}) and (display['bracket'] in {'auto', 'visible', 'hidden'}) and (type(display['beam_subdivision']) is int) and (display['beam_subdivision'] in {0, 2, 3}), 'COMPOSITION_REQUEST_PHRASE_TUPLET_PRESENTATION')
    if phrase:
        from score_data_generator.notation.phrase_variation import normalize
        require((phrase_piano or part_rhythm) and row['phrase_variation'] == normalize(row['phrase_variation']), 'COMPOSITION_REQUEST_PHRASE_VARIATION')
    minor = not tonal and row.get('mode') == 'minor' and (type(music) is dict) and _selected(music.get('composition'))
    if minor:
        from score_data_generator.notation.composable_minor import check_music
        check_music(family, music, grammar=row)
    require(row['policy_id'] == 'planned-tonal-rhythm-v1' and row['style'] in {'naturalistic', 'notation_stress'} and (row['mode'] == 'major' and row['minor_policy'] == 'natural' or minor or tonal) and (row['meter_display'] in ({'numeric'} if grouped else {'numeric', 'common', 'additive'})) and (type(row['rhythm_targets']) is list and row['rhythm_targets'] in ([], ['rhythm:tuplet_3_2']) if phrase_piano else row['rhythm_targets'] == []) and (row['pickup_duration'] is None or pickup_selected(row)) and (row['key_changes'] == [] or context or tonal) and (row['midbar_clef'] is False), 'COMPOSITION_REQUEST_GRAMMAR_SCOPE')
    groups = row['beat_groups']
    require(groups is None or (type(groups) is list and groups and all((type(n) is int and n >= 1 for n in groups)) and (sum(groups) == meter[0])), 'COMPOSITION_REQUEST_GRAMMAR_GROUPS')
    row['beat_groups'] = groups or ([3, 3] if (part_rhythm or phrase_piano or beat_chain) and tuple(meter) == (6, 8) else [1] * meter[0] if phrase_piano or beat_chain else [1, 1, 1, 1])
    if part_rhythm:
        from score_data_generator.notation.part_rhythm import normalize_plan
        require(row['part_rhythm_plan'] == normalize_plan(row['part_rhythm_plan'], part_ids=[p['part_id'] for p in music['instrumentation']['parts']], measure_count=measures, group_count=len(row['beat_groups']), beat_repeats=beat_policy), 'COMPOSITION_REQUEST_PART_RHYTHM_PLAN')
    if grouped:
        require(row['meter_timeline'] == normalize_timeline(row['meter_timeline'], initial_meter=meter, initial_groups=groups, measure_count=measures, **{'section_form': row['section_form']} if long_form else {}), 'COMPOSITION_REQUEST_METRIC_POLICY')
    if 'continuity' in row:
        require(row['continuity'] == normalize_continuity(row['continuity']) and row['continuity']['policy_id'] == ('role-aware-phrase-continuity-v3' if grouped else C1), 'COMPOSITION_REQUEST_CONTINUITY')
    return row


def _intent(music, family, root, count, local):
    """Reconstruct selected musical intent from canonical request axes."""
    if type(music) is dict and 'composition_strategy' in music:
        from .composition_strategy import request_intent
        return request_intent(music, family)
    part_rhythm = type(music) is dict and part_selected(music)
    from .navigation import selected as navigation_selected, from_request
    navigation = part_rhythm and navigation_selected(music.get('navigation'))
    metric = metric_selected(music)
    long_form = selected_v2(music)
    if long_form:
        require(metric and type(music.get('measure_counts')) is list and (len(music['measure_counts']) == 1) and (type(music['measure_counts'][0]) is int) and (4 <= music['measure_counts'][0] <= 128), 'COMPOSITION_REQUEST_SECTION_FORM_LENGTH_AXIS')
    instrumental = part_rhythm or (metric and family == 'ensemble_score_bounded')
    from score_data_generator.notation.rule_music import instrumental_route
    rule_route = instrumental_route(music, family)
    fretted = rule_route is not None and rule_route.logical_family == 'fretted_guitar'
    phrase_piano = phrase_piano_selected(music)
    from score_data_generator.notation.pedal_policy import metric_axes_context
    metric_pedals = metric_axes_context(family, music.get('composition'), music.get('grammar'), music.get('repedal'))
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    beat_chain = beat_v2(music.get('beat_repeats'))
    require(type(music) is dict and set(music) - ({'composition', 'grammar', 'polyphony', 'piano_layout', 'piano_hand_plan', 'fingering_plan', 'ossia_plan', 'ensemble_context', 'harmony_response', 'harmony_bass', 'tempo_timeline', 'voicing', 'pitch_motion', 'phrase_distribution', 'notation', 'measure_repeats', 'rhythm_slash', 'register_plan', 'score_variation'} | ({'beat_repeats'} if beat_chain else set()) | ({'tablature'} if fretted else set()) | ({'instrumentation', 'techniques'} if instrumental else set()) | ({'repedal'} if metric_pedals or (phrase_piano and ('combination_policy' in music.get('notation', {}) or music.get('repedal', {}).get('policy_id') == 'piano-independent-pedals-v2')) else set())) == _MUSIC_FIELDS and ('composition' in music) and (family == 'ensemble_score_bounded' if instrumental else family in _CONTEXTS), 'COMPOSITION_REQUEST_CLOSED_FIELDS')
    notation = None
    if 'notation' in music:
        if phrase_piano:
            from score_data_generator.notation.phrase_piano import check_notation as check_selection
        else:
            from score_data_generator.notation.composable_expressions import check_selection
        notation = deepcopy(music['notation'])
        check_selection(notation, **{'measure_count': music['measure_counts'][0]} if (long_form or beat_chain) and (not phrase_piano) else {})
        require(set(notation) == {'policy', 'targets', 'joints', 'spans', 'fingering', 'attachments'} | ({'expression_plan'} if 'expression_plan' in notation else set()) | ({'combination_policy'} if 'combination_policy' in notation else set()) | ({'occurrence_plan'} if 'occurrence_plan' in notation else set()) | ({'grace_selection'} if 'grace_selection' in notation else set()) and notation['targets'] == sorted(notation['targets']), 'COMPOSITION_REQUEST_NOTATION_CANONICAL')
        if 'expression_plan' in notation:
            from score_data_generator.notation.expression_plan import normalize_plan
            from score_data_generator.notation.planned_ottava import expression_targets
            require(normalize_plan(notation['expression_plan'], expression_targets(notation), **{'measure_count': music['measure_counts'][0]} if long_form or beat_chain else {}) == notation['expression_plan'], 'COMPOSITION_REQUEST_EXPRESSION_PLAN_CANONICAL')
    if instrumental:
        from score_data_generator.notation.instrumental_views import instrumentation
        parts, verses, texture = (len(instrumentation(music.get('instrumentation'), ensemble_context=music.get('ensemble_context'), rule_selection=music.get('score_variation'), guitar_chart=music.get('tablature', {}).get('harmony_chart'))), 0, 'roles')
    else:
        parts, verses, texture = _CONTEXTS[family]
    grouped = grouped_meter(music)
    from score_data_generator.notation.metric_rhythm import rational_pickup
    for key, allowed in (('densities', {'sparse', 'medium', 'dense'}), ('concert_fifths', {0} if phrase_piano else set(range(-7, 8)) if 'grammar' in music else set(range(-2, 3))), ('measure_counts', set(range(4, 129)) if long_form else set(range(9, 33)) if rational_pickup(music) else set(range(4, 33)) if beat_chain else {8, 16, 32} if metric else {8} if phrase_piano else set(range(4, 9)))):
        values = music[key]
        kind = str if key == 'densities' else int
        require(type(values) is list and values and all((type(v) is kind for v in values)) and (len(values) == len(set(values))) and (set(values) <= allowed), 'COMPOSITION_REQUEST_CHOICE_AXES')
    meters = music['meters']
    require(type(meters) is list and meters and all((type(m) is list and len(m) == 2 and all((type(n) is int for n in m)) for m in meters)) and (len({tuple(m) for m in meters}) == len(meters)), 'COMPOSITION_REQUEST_METER_AXES')
    allowed_meters = {(2, 4), (3, 4), (4, 4), (6, 8)} if beat_chain else {(3, 4), (4, 4), (6, 8)} if phrase_piano else {(4, 4), (6, 8)} if part_rhythm else set(GROUPED_METERS) if grouped else {(4, 4)}
    require(music['register_profiles'] == ['normal'] and all((tuple(m) in allowed_meters for m in meters)) and all((type(n) is int for n in music['meters'][0])) and (music['page_counts'] == [1]) and (music['part_counts'] == [parts]) and (music['textures'] == [texture]) and ([0] == [verses]) and all((type(n) is int for k in ('page_counts', 'part_counts') for n in music[k])) and (navigation or music['navigation'] == 'none') and (music['rest_plan'] == 'none') and (music['continuity_spans'] == []) and (music['tie_at_page_boundary'] is False) and (music['continuity_policy'] in {'all_selected_pages', 'multi_page_only'}), 'COMPOSITION_REQUEST_FRAME_AXES')
    expected_views = {'part_indices': [], 'page_count': 1, 'compress_rests': False, 'written_policy': 'written', 'parent_count': None}
    if notation is not None:
        expected_views['harmony_policy'] = 'written'
    if instrumental:
        from score_data_generator.notation.part_rhythm import validate_music_selection
        validate_music_selection(music, family)
        expected_views.update(part_indices=music['views']['part_indices'])
        if fretted:
            expected_views['tab_part_indices'] = music['views']['tab_part_indices']
        from score_data_generator.notation.part_silence import selection
        if selection(music) is not None:
            expected_views['compress_rests'] = music['views']['compress_rests']
            if 'uncompressed_control_part' in music['views']:
                expected_views['uncompressed_control_part'] = music['views']['uncompressed_control_part']
        if 'bundle_policy' in music['views']:
            expected_views['bundle_policy'] = {'policy_id': PART_BUNDLE}
        if 'repeat_expanded_control_part' in music['views']:
            expected_views['repeat_expanded_control_part'] = music['views']['repeat_expanded_control_part']
        if 'page_layout' in music['views']:
            expected_views['page_layout'] = music['views']['page_layout']
        if 'cue_overlay' in music['views']:
            from .part_cue_overlay import normalize_selection
            expected_views['cue_overlay'] = normalize_selection(music['views']['cue_overlay'])
            expected_views['compress_rests'] = music['views']['compress_rests']
    if 'ensemble_views' in music['views']:
        from score_data_generator.notation.ensemble_display import normalize_views
        expected_views['ensemble_views'] = normalize_views(music['views']['ensemble_views'], music.get('ensemble_context'))
    if 'page_components' in music['views']:
        from score_data_generator.notation.view_page_components import ViewPageComponents
        expected_views['page_components'] = ViewPageComponents.from_mapping(music['views']['page_components']).as_mapping()
    if 'ossia_views' in music['views']:
        from score_data_generator.notation.ossia import normalize_views
        expected_views['ossia_views'] = normalize_views(music['views']['ossia_views'], music.get('ossia_plan'))
        if 'page_layout' in music['views']:
            expected_views['page_layout'] = music['views']['page_layout']
    require(music['views'] == expected_views and type(music['views']['page_count']) is int and (type(music['views']['compress_rests']) is bool), 'COMPOSITION_REQUEST_FULL_SCORE')
    selector = normalize_selector(music['composition'], canonical=True)
    harmony = deepcopy(music['harmony'])
    require(type(harmony) is dict, 'COMPOSITION_REQUEST_HARMONY')
    if 'policy_id' in harmony:
        require(harmony == harmony_policy(harmony), 'COMPOSITION_REQUEST_HARMONY_CANONICAL')
    else:
        require(set(harmony) == {'qualities', 'slash_bass', 'display'} and type(harmony['qualities']) is list and harmony['qualities'] and (len(harmony['qualities']) == len(set(harmony['qualities']))) and all((type(q) is str and q in {'major', 'minor', 'dominant7', 'major7', 'minor7', 'diminished', 'sus4'} for q in harmony['qualities'])) and all((type(harmony[k]) is bool for k in ('slash_bass', 'display'))), 'COMPOSITION_REQUEST_BASIC_HARMONY')
    require(selector['harmony_display_selection'] != 'default' or harmony['display'] is True, 'COMPOSITION_REQUEST_DEFAULT_DISPLAY')
    choose = lambda key: music[key][_rank(root, count, f'{family}/{key}', local) % len(music[key])]
    measures, density, fifths = (choose('measure_counts'), choose('densities'), choose('concert_fifths'))
    meter = choose('meters')
    nav = from_request(music['navigation'], 'context', measures) if navigation else None
    from .page_policy import validate_page_policy
    page = music['page_layout']
    validate_page_policy(page)
    breaks = page['exact_breaks']
    require(page['profile'] == 'standard' and page['length_mode'] == 'fixed'
            and page['page_format'] == 'A4_portrait'
            and (not breaks or (len(breaks) == 1 and all(sum(breaks[0]) == n for n in music['measure_counts']))),
            'COMPOSITION_REQUEST_FIXED_A4')
    if 'part_labels' in page:
        from score_data_generator.notation.capability_routing import NUMBERED_PART_FAMILIES
        from score_data_generator.notation.part_labels import normalize_for_instrumentation
        require(music.get('ensemble_context') is not None or
                (rule_route is not None and rule_route.logical_family in NUMBERED_PART_FAMILIES),
                'COMPOSITION_REQUEST_PART_LABEL_SCOPE')
        require(page['part_labels'] == normalize_for_instrumentation(page['part_labels'], music['instrumentation']).as_mapping(), 'COMPOSITION_REQUEST_PART_LABELS')
    grammar = _grammar(music['grammar'], meter, measures, family=family, music=music) if 'grammar' in music else None
    metric = metric_context_from_grammar(grammar, meter, grammar['beat_groups'], measures) if grouped else None
    from .tempo_curve import selected as curve_selected
    curve = curve_selected(music)
    if curve:
        from fractions import Fraction
        from .tempo_curve import validate_request_controls
        durations = tuple((m.duration for m in metric)) if metric is not None else (Fraction(*meter),) * measures
        validate_request_controls(music['time_controls'], durations, music['tempo_timeline'], grammar=grammar)
        _controls([c for c in music['time_controls'] if c['kind'] != 'tempo'], min(music['measure_counts']), parts, metric_context=metric)
    elif part_rhythm or phrase_piano:
        from score_data_generator.notation.part_rhythm import initial_control
        from score_data_generator.notation.part_silence import selection
        require(initial_control(music['time_controls'], silence=selection(music) is not None, navigation=navigation) == music['time_controls'], 'COMPOSITION_REQUEST_PART_TEMPO')
    else:
        _controls(music['time_controls'], min(music['measure_counts']), parts, metric_context=metric)
    poly = deepcopy(music.get('polyphony'))
    if poly is not None:
        if phrase_piano:
            from score_data_generator.notation.phrase_piano import normalize_polyphony
            require(poly == normalize_polyphony(poly, family=family, meter=meter, measures=measures, grammar=grammar), 'COMPOSITION_REQUEST_PHRASE_POLYPHONY')
        else:
            require(poly == accompaniment_policy(poly) and poly['policy_id'] == (poly['policy_id'] if 'score_variation' in music and poly['policy_id'] in {'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'} else ('grouped-piano-accompaniment-v2' if 'voicing' in music else 'grouped-piano-accompaniment-v1') if grouped else A1) and (grammar is not None) and (grammar.get('continuity', {}).get('phrase_measures') in {2, 4}), 'COMPOSITION_REQUEST_ACCOMPANIMENT')
    targets = {'topology:staff_groups', 'music:phrase_plan'}
    if nav is not None:
        if nav['repeats']:
            targets.add('navigation:repeat')
        if nav['endings']:
            targets.add('navigation:ending')
        targets.update(('navigation:' + mark['kind'] for mark in nav['marks']))
    if notation is not None:
        targets.update(notation['targets'])
    if poly is not None and (not phrase_piano):
        phrase = grammar['continuity']['phrase_measures']
        targets.update(('texture:piano_accompaniment_' + pattern_for_measure(poly['patterns'], phrase, n, policy_id=poly['policy_id']) for n in range(1, measures + 1, phrase)))
    elif texture in {'block_chord', 'broken_chord_bass'}:
        targets.add('texture:' + texture)
    if harmony['display']:
        targets.add('harmony:timed_symbols')
    if fretted:
        from .document_authority import _guitar_selection
        _guitar_selection(music.get('tablature'), music['instrumentation']['parts'][0]['part_id'], modern=True)
        for key, prefix in (('techniques', 'tablature_technique:'), ('bends', 'tablature_bend:')):
            targets.update((prefix + kind for kind in music['tablature'].get(key, {}).get('kinds', [])))
    targets.update(('time:' + row['kind'] for row in music['time_controls']))
    if any((row['bpm'] for row in music['time_controls'])):
        targets.add('time:metronome_glyph')
    if grammar is not None:
        targets.update({'music:grammar_plan', 'mode:' + grammar['mode'], f'key_fifths:{fifths}', f'meter:{meter[0]}/{meter[1]}', 'meter_display:' + grammar['meter_display'], 'meter_group:' + '+'.join(map(str, grammar['beat_groups'])) + f'/{meter[1]}'})
        if phrase_piano:
            targets.update(grammar['rhythm_targets'])
        if grammar['pickup_duration'] is not None:
            targets.add('rhythm:pickup')
        if grammar['mode'] == 'minor':
            targets.add('minor_policy:' + grammar['minor_policy'])
        if grouped:
            targets.add('state:bar_meter_timeline')
        if 'state_context' in grammar:
            targets.add('state:pitched_context')
            if grammar['key_changes']:
                targets.add('state:key_change')
        if 'tonal_context' in grammar and grammar['key_changes']:
            targets.add('state:key_change')
    intent = {'schema_version': 'sdg_musical_intent', 'measure_count': measures, 'page_count': 1, 'meter_count': meter[0], 'meter_unit': meter[1], 'part_count': parts, 'texture': texture, 'concert_fifths': fifths, 'register_profile': 'normal', 'time_controls': deepcopy(music['time_controls']), 'navigation': deepcopy(music['navigation']) if navigation else 'none', 'rest_plan': 'none', 'harmony': harmony, 'targets': sorted(targets), 'page_layout': deepcopy(page), 'composition': selector}
    if 'measure_repeats' in music:
        from score_data_generator.notation.measure_repeats import normalize_policy, V2_POLICY
        require(music['measure_repeats'] == normalize_policy(music['measure_repeats'], measures) and music['measure_repeats']['policy_id'] == V2_POLICY, 'COMPOSITION_REQUEST_MEASURE_REPEATS')
        intent['measure_repeats'] = deepcopy(music['measure_repeats'])
    if beat_chain:
        from score_data_generator.notation.beat_repeats import normalize_policy
        require(music['beat_repeats'] == normalize_policy(music['beat_repeats'], measures), 'COMPOSITION_REQUEST_BEAT_REPEATS')
        intent['beat_repeats'] = deepcopy(music['beat_repeats'])
        intent['targets'] = sorted(set(intent['targets']) | {'repeat:previous_beat'})
    if 'rhythm_slash' in music:
        from score_data_generator.notation.rhythm_slash import normalize_policy
        require(music['rhythm_slash'] == normalize_policy(music['rhythm_slash'], measures), 'COMPOSITION_REQUEST_RHYTHM_SLASH')
        intent['rhythm_slash'] = deepcopy(music['rhythm_slash'])
    if instrumental:
        intent['instrumentation'] = deepcopy(music['instrumentation'])
        if 'techniques' in music:
            intent['techniques'] = deepcopy(music['techniques'])
        if fretted:
            intent['tablature'] = deepcopy(music['tablature'])
    if grammar is not None:
        intent['grammar'] = grammar
    if poly is not None:
        intent['polyphony'] = poly
    if notation is not None:
        intent['notation'] = notation
    if 'repedal' in music:
        from score_data_generator.notation.span_context import check_repedal
        from score_data_generator.notation.pedal_policy import POLICY_V2, normalize_repedal
        require(music['repedal'] == (normalize_repedal(music['repedal'], measures=min(music['measure_counts']), meter=meter) if music['repedal']['policy_id'] == POLICY_V2 else check_repedal(music['repedal'], notation, meter=meter)), 'COMPOSITION_REQUEST_REPEDAL_CANONICAL')
        intent['repedal'] = deepcopy(music['repedal'])
    if 'piano_layout' in music:
        from score_data_generator.notation.piano_layout import normalize_policy
        require(music['piano_layout'] == normalize_policy(music['piano_layout']), 'COMPOSITION_REQUEST_PIANO_LAYOUT_CANONICAL')
        intent['piano_layout'] = deepcopy(music['piano_layout'])
    if 'piano_hand_plan' in music:
        from score_data_generator.notation.piano_hand_plan import normalize
        require(music['piano_hand_plan'] == normalize(music['piano_hand_plan']), 'PIANO_HAND_ORIGIN_CANONICAL_SELECTION')
        intent['piano_hand_plan'] = deepcopy(music['piano_hand_plan'])
    if 'fingering_plan' in music:
        from score_data_generator.notation.fingering_plan import normalize
        require('piano_hand_plan' in music and music['fingering_plan'] == normalize(music['fingering_plan']), 'FINGERING_ORIGIN_CANONICAL_SELECTION')
        intent['fingering_plan'] = deepcopy(music['fingering_plan'])
    if 'ossia_plan' in music:
        from score_data_generator.notation.ossia import normalize
        require(music['ossia_plan'] == normalize(music['ossia_plan']), 'OSSIA_ORIGIN_SELECTION')
        intent['ossia_plan'] = deepcopy(music['ossia_plan'])
    if 'ensemble_context' in music:
        from score_data_generator.notation.ensemble_context import normalize
        require(music['ensemble_context'] == normalize(music['ensemble_context'], instrumentation=music.get('instrumentation')), 'ENSEMBLE_CONTEXT_ORIGIN_SELECTION')
        intent['ensemble_context'] = deepcopy(music['ensemble_context'])
    if 'harmony_response' in music:
        from score_data_generator.notation.harmony_response import normalize_policy
        require(music['harmony_response'] == normalize_policy(music['harmony_response']), 'COMPOSITION_REQUEST_HARMONY_RESPONSE_CANONICAL')
        intent['harmony_response'] = deepcopy(music['harmony_response'])
    if 'harmony_bass' in music:
        from score_data_generator.notation.harmony_bass import normalize_policy
        require(music['harmony_bass'] == normalize_policy(music['harmony_bass'], harmony), 'COMPOSITION_REQUEST_HARMONY_BASS_CANONICAL')
        intent['harmony_bass'] = deepcopy(music['harmony_bass'])
    if 'voicing' in music:
        from score_data_generator.notation.voicing import normalize_policy
        from score_data_generator.notation.constrained_voicing import selected as constrained
        require(music['voicing'] == normalize_policy(music['voicing'], harmony) and (constrained(music['voicing']) and family == 'ensemble_score_bounded' and (grammar.get('tonal_context', {}).get('policy_id') in ('tonal-sections-v2', 'tonal-sections-v3')) or (grouped and family == 'piano_grand_staff' and ('piano_layout' not in music) and (poly is not None) and (poly['policy_id'] in {'grouped-piano-accompaniment-v2', *({'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'} if 'score_variation' in music else set())}))), 'COMPOSITION_REQUEST_VOICING_CANONICAL')
        intent['voicing'] = deepcopy(music['voicing'])
    if 'register_plan' in music:
        from score_data_generator.notation.register_plan import normalize_policy
        require(music['register_plan'] == normalize_policy(music['register_plan']), 'REGISTER_PLAN_ORIGIN_SELECTION')
        intent['register_plan'] = deepcopy(music['register_plan'])
    if 'score_variation' in music:
        from score_data_generator.notation.score_variation import expand_music
        require(expand_music(music, family, canonical=True) == music, 'SCORE_VARIATION_ORIGIN_COMPONENTS')
        intent['score_variation'] = deepcopy(music['score_variation'])
    if 'pitch_motion' in music:
        from score_data_generator.notation.pitch_motion import normalize_policy
        require(music['pitch_motion'] == normalize_policy(music['pitch_motion']), 'COMPOSITION_REQUEST_PITCH_MOTION_CANONICAL')
        intent['pitch_motion'] = deepcopy(music['pitch_motion'])
    if 'phrase_distribution' in music:
        from score_data_generator.notation.phrase_distribution import normalize_policy
        require(music['phrase_distribution'] == normalize_policy(music['phrase_distribution']), 'COMPOSITION_REQUEST_PHRASE_DISTRIBUTION_CANONICAL')
        intent['phrase_distribution'] = deepcopy(music['phrase_distribution'])
    if 'tempo_timeline' in music:
        from score_data_generator.notation.tempo_timeline import normalize_policy, check_controls
        require(music['tempo_timeline'] == normalize_policy(music['tempo_timeline']), 'COMPOSITION_REQUEST_TEMPO_TIMELINE_CANONICAL')
        if not curve:
            check_controls(music['time_controls'], measures, music['tempo_timeline'])
        intent['tempo_timeline'] = deepcopy(music['tempo_timeline'])
    composition_binding(intent, family, 0, '0' * 64)
    return (intent, density)


def validate_run_owner(owner, result=None, journal=None):
    plan = owner.get("plan", {}) if type(owner) is dict else {}
    allocation = plan.get('print_allocation') if type(plan) is dict else None
    if allocation is not None:
        from .print_allocation import validate_run_allocation
        validate_run_allocation(plan)
        source_plan = allocation['predecessor_plan']
    else:
        source_plan = {k:v for k,v in plan.items() if k != 'execution_binding'} if type(plan) is dict else plan
    expected = _validate_source_plan(source_plan)
    if expected is None:
        return None
    require(type(owner) is dict and set(owner) == {'schema_version','plan'}
        and owner['schema_version'] == 'omr_active_run_owner_v1'
        and set(plan) == set(source_plan) | ({'print_allocation'} if allocation is not None else set()) | {'execution_binding'},
        'COMPOSITION_RUN_OWNER_SCHEMA')
    require(len(canonical_json_bytes(owner)) <= MAX_OWNER_BYTES, 'COMPOSITION_RUN_OWNER_BOUND')
    portable_text(owner)
    binding = plan['execution_binding']
    require(type(binding) is dict and set(binding) == {'algorithms','resource_binding','runtime_identity'}
        and binding['algorithms'] == plan['algorithms'] and binding['resource_binding'] == plan['resource_binding']
        and type(binding['runtime_identity']) is dict, 'COMPOSITION_RUN_EXECUTION_BINDING')
    for value in (result,journal):
        if value is not None:
            require(value.get('plan_id') == plan['plan_id'] and value.get('execution_binding') == binding,
                'COMPOSITION_RUN_RESULT_OWNER_BINDING')
    return {p['score_id']:p for p in plan['parents']} if allocation is not None else expected


def _validate_source_plan(plan):
    """Replay source intent without inventing a predecessor execution envelope."""
    request = plan.get("generation_request", {}) if type(plan) is dict else {}
    groups = request.get("families", ()) if type(request) is dict else ()
    parents = plan.get("parents", ()) if type(plan) is dict else ()
    active = any(type(g) is dict and type(g.get("music")) is dict and any(k in g['music']
        for k in ('composition', 'harmony_response', 'harmony_bass', 'tempo_timeline', 'voicing', 'pitch_motion'))
        for g in groups) if type(groups) in {list, tuple} else False
    active = active or (any(type(p) is dict and ("composition" in p
        or type(p.get("intent")) is dict and any(k in p['intent']
            for k in ('composition', 'harmony_response', 'harmony_bass', 'tempo_timeline', 'voicing', 'pitch_motion'))) for p in parents)
        if type(parents) in {list, tuple} else False)
    active = active or (type(plan.get("algorithms")) is dict
        and plan["algorithms"].get("dispatch") == COMPOSITION)
    if not active:
        return None
    markers = [g["music"]["composition"] for g in groups if type(g) is dict
        and type(g.get("music")) is dict and "composition" in g["music"]] if type(groups) in {list, tuple} else []
    if type(parents) in {list, tuple}:
        for parent in parents:
            if type(parent) is dict and "composition" in parent:
                markers.append(parent["composition"])
            if type(parent) is dict and type(parent.get("intent")) is dict and "composition" in parent["intent"]:
                markers.append(parent["intent"]["composition"])
    require(all(_selected(marker) for marker in markers), "COMPOSITION_RUN_MARKER_POLICY")
    require(type(groups) is list and groups and all(type(g) is dict and type(g.get("music")) is dict
        and "composition" in g["music"] for g in groups)
        and type(parents) is list and parents and all(type(p) is dict and "composition" in p
            and type(p.get("intent")) is dict and "composition" in p["intent"] for p in parents)
        and type(plan.get("algorithms")) is dict and plan["algorithms"].get("dispatch") == COMPOSITION,
        "COMPOSITION_RUN_MARKER_SELECTION_REQUIRED")
    fields = {"plan_id", "schema_version", "root_seed", "families", "requested_parents",
        "parents", "variants", "resource_binding", "algorithms", "budgets", "projected_counts", "font_mode",
        "target_quotas", "capture_quotas", "development_view", "generation_request", "generation_request_id", "repair_sources"}
    require(set(plan) == fields
        and plan["schema_version"] == "sdg_factory_plan", "COMPOSITION_RUN_OWNER_SCHEMA")
    require(len(canonical_json_bytes(plan)) <= MAX_OWNER_BYTES, 'COMPOSITION_RUN_OWNER_BOUND')
    portable_text(plan)
    require(plan["plan_id"] == "factory-plan-sha256-" + canonical_digest({k: v for k, v in plan.items()
        if k not in {"plan_id", "execution_binding"}}), "COMPOSITION_RUN_PLAN_CONTENT_ID")
    require(type(request) is dict and set(request) == {"schema_version", "root_seed", "families", "fonts",
        "capture", "split", "budgets", "product_profile"} and request["schema_version"] == "sdg_generation_request"
        and type(request["root_seed"]) is int and 0 <= request["root_seed"] < 2**63
        and request["product_profile"] == "generator_pretraining_full_v1"
        and plan["generation_request_id"] == "generation-request-sha256-" + canonical_digest(request)
        and plan["root_seed"] == request["root_seed"] and plan["budgets"] == request["budgets"]
        and plan["repair_sources"] == [], "COMPOSITION_RUN_REQUEST_BINDING")
    from score_data_generator.notation.score_formats import FIXED_SCORES
    require(type(groups) is list and groups and all(type(g) is dict and set(g) == {"family", "count", "music"}
        and type(g["family"]) is str and type(g["music"]) is dict
        and (g["family"] in _CONTEXTS
             or g["family"] in FIXED_SCORES and 'composition_strategy' in g['music']
             or g["family"] == "ensemble_score_bounded" and (
                 part_selected(g["music"]) or metric_selected(g["music"]) or 'composition_strategy' in g['music']))
        and _selected(g["music"].get("composition"))
        and type(g["count"]) is int and 1 <= g["count"] <= 1_000_000 for g in groups)
        and len({g["family"] for g in groups}) == len(groups), "COMPOSITION_RUN_REQUEST_FAMILIES")
    count, root = sum(g["count"] for g in groups), request["root_seed"]
    require(type(parents) is list and type(plan["requested_parents"]) is int and len(parents) == count
        == plan["requested_parents"] and all(type(p) is dict and set(p) == _PARENT_FIELDS for p in parents)
        and len({p["score_id"] for p in parents}) == count
        and count * 8192 + len(canonical_json_bytes(request)) <= request["budgets"].get("max_plan_metadata_bytes", 0)
        and count * 8192 <= MAX_OWNER_BYTES, "COMPOSITION_RUN_PARENT_MEMBERSHIP")
    algorithms = plan["algorithms"]
    bundled_parts = any((part_selected(g["music"]) or metric_selected(g["music"])
        or g['music'].get('composition_strategy',{}).get('policy_id')in ('instrumental-section-strategy-v1',))
        and 'bundle_policy' in g['music']['views'] for g in groups)
    require(algorithms.get("view_bundle") == PART_BUNDLE if bundled_parts else "view_bundle" not in algorithms, "COMPOSITION_RUN_PART_BUNDLE_ALGORITHM")
    document_selected=any(any(key in page for key in ('part_label_display','tempo_presentation'))
        for group in groups for page in (group['music'].get('page_layout',{}),group['music'].get('views',{}).get('page_layout',{})))
    require((algorithms.get('document_presentation')=='document-presentation-v1') if document_selected
        else 'document_presentation' not in algorithms,'DOCUMENT_PRESENTATION_RUN_ALGORITHM_BINDING')
    technique_selected=any('technique_text' in page for group in groups
        for page in (group['music'].get('page_layout',{}),group['music'].get('views',{}).get('page_layout',{})))
    from score_data_generator.notation.technique_presentation import POLICY as TECHNIQUE_TEXT_POLICY, CORRIDOR_POLICY
    technique_policies = {page['technique_text']['policy_id'] for group in groups
        for page in (group['music'].get('page_layout',{}),group['music'].get('views',{}).get('page_layout',{}))
        if 'technique_text' in page}
    technique_algorithm = CORRIDOR_POLICY if CORRIDOR_POLICY in technique_policies else TECHNIQUE_TEXT_POLICY
    require(algorithms.get('technique_text')==technique_algorithm if technique_selected else 'technique_text' not in algorithms,
        'TECHNIQUE_TEXT_RUN_ALGORITHM_BINDING')
    from score_data_generator.notation.measure_repeats import selected_v2, V2_ALGORITHM
    repeat_selected=any(selected_v2(group['music'].get('measure_repeats')) for group in groups)
    require(algorithms.get('measure_repeats')==V2_ALGORITHM if repeat_selected else 'measure_repeats' not in algorithms,
        'COMPOSITION_RUN_MEASURE_REPEAT_ALGORITHM')
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2, V2_ALGORITHM as BEAT_ALGORITHM
    beat_selected=any(beat_v2(group['music'].get('beat_repeats')) for group in groups)
    require(algorithms.get('beat_repeats')==BEAT_ALGORITHM if beat_selected else 'beat_repeats' not in algorithms,
        'COMPOSITION_RUN_BEAT_REPEAT_ALGORITHM')
    slash_selected = any('rhythm_slash' in group['music'] for group in groups)
    require(algorithms.get('rhythm_slash') == 'rhythm-slash-v1' if slash_selected else 'rhythm_slash' not in algorithms,
        'COMPOSITION_RUN_RHYTHM_SLASH_ALGORITHM')
    from score_data_generator.notation.final_slur import (
        REALIZED_GUITAR_SLUR_ALGORITHM, realized_guitar_slur_policy)
    guitar_slur_selected = any(realized_guitar_slur_policy(
        group["music"].get("tablature", {}).get("harmony_chart"),
        strategy=group["music"].get("composition_strategy") if "tablature" in group["music"] else None) is not None for group in groups)
    require(algorithms.get("guitar_slur_layout") == REALIZED_GUITAR_SLUR_ALGORITHM
        if guitar_slur_selected else "guitar_slur_layout" not in algorithms,
        "COMPOSITION_RUN_GUITAR_SLUR_ALGORITHM")
    from score_data_generator.notation.music_features import selected_layout_algorithms
    from score_data_generator.notation.guitar_surface import joint_selected, JOINT_POLICY
    selected_algorithms = {}
    for group in groups:
        music = group['music']
        selected_algorithms.update(selected_layout_algorithms(music, [music.get('views', {})]))
    if any(joint_selected(g['music'].get('tablature', {}).get('harmony_chart')) for g in groups):
        selected_algorithms['guitar_joint_selection'] = JOINT_POLICY
    require(('piano_inner_rests' in algorithms) == ('piano_inner_rests' in selected_algorithms)
        and all(algorithms.get(k) == v for k, v in selected_algorithms.items()),
        'COMPOSITION_RUN_SELECTED_LAYOUT_ALGORITHMS')
    from .state_display import algorithm_version
    algorithm_version(algorithms, require_current=True)
    require(type(algorithms) is dict and set(algorithms) == {"dispatch", "parent_bindings_sha256", "execution",
        "degradation", "mei", "render", "visual_truth", "staff", "planning", "composition", "score_contract"} | ({'document_presentation'} if document_selected else set()) | ({"view_bundle"} if bundled_parts else set()) | ({'technique_text'} if technique_selected else set()) | ({'measure_repeats'} if repeat_selected else set()) | ({'beat_repeats'} if beat_selected else set()) | ({'rhythm_slash'} if slash_selected else set()) | ({'guitar_slur_layout'} if guitar_slur_selected else set()) | set(selected_algorithms)
        and algorithms["dispatch"] == COMPOSITION and algorithms["composition"] == COMPOSITION
        and algorithms["parent_bindings_sha256"] == canonical_digest([p["composition"] for p in parents])
        and algorithms["execution"] == "ordered-transactional-run-v1"
        and algorithms["degradation"] in {"version-dispatched-injective-capture-v5", "single-page-optics-v1",
            "version-dispatched-paper-uv-capture-v1", "version-dispatched-dried-fiber-paper-v2",
            "version-dispatched-deep-residual-paper-v1"}
        and algorithms["staff"] == "mixed-typed-group-staff-coordinate-v5"
        and algorithms["planning"] == "current-generation-request"
        and algorithms["score_contract"] == "sdg-semantic-score-1", "COMPOSITION_RUN_ALGORITHM_BINDING")
    fonts, split = request["fonts"], request["split"]
    require(type(fonts) is dict and set(fonts) == {"ids", "mode", "paired_count"}
        and type(fonts["ids"]) is list and fonts["ids"] and all(type(f) is str for f in fonts["ids"])
        and len(fonts["ids"]) == len(set(fonts["ids"])) and type(fonts["mode"]) is str
        and fonts["mode"] in {"one", "explicit_list", "balanced_qualified", "paired_subset"}
        and type(fonts["paired_count"]) is int and 0 <= fonts["paired_count"] <= count
        and (fonts["mode"] != "one" or len(fonts["ids"]) == 1)
        and (fonts["mode"] == "paired_subset" or fonts["paired_count"] == 0)
        and type(split) is dict and set(split) == {"validation_per_thousand"}
        and type(split["validation_per_thousand"]) is int and 0 <= split["validation_per_thousand"] <= 1000,
        "COMPOSITION_RUN_ALLOCATION_REQUEST")
    require(plan["variants"] == ["clean"] and plan["families"] == [g["family"] for g in groups]
        and plan["font_mode"] == fonts["mode"]
        and plan["development_view"] == {"training_admitted": False, "image_only_model": "NOT_IMPLEMENTED"},
        "COMPOSITION_RUN_ALLOCATION")
    expected, index = {}, 0
    for group in groups:
        for local in range(group["count"]):
            parent = parents[index]
            intent, density = _intent(group["music"], group["family"], root, group["count"], local)
            score_id, seed, key = source_identity(root, group["family"], local, density, intent)
            composition = composition_binding(intent, group["family"], seed, key,
                principal_source_id=principal_source_identity(root, group["family"], local, density, intent),
                principal_music_content_key=principal_music_content_key(root, group["family"], local, density, intent))
            paired = fonts["mode"] == "explicit_list" or fonts["mode"] == "paired_subset" and (
                _rank(root, count, "paired", index) < fonts["paired_count"])
            selected_fonts = fonts["ids"] if paired else [fonts["ids"][_rank(root, count, "font", index) % len(fonts["ids"])]]
            validation_count = (count * split["validation_per_thousand"] + 500) // 1000
            selected_split = "validation" if _rank(root, count, "split", index) < validation_count else "train"
            from score_data_generator.notation.part_rhythm import source_views
            views = source_views(group["music"], group["family"]) if part_selected(intent) or metric_selected(intent) and group["family"] == "ensemble_score_bounded" else []
            if (intent.get('composition_strategy', {}).get('policy_id') in ('instrumental-section-strategy-v1',)
                    and 'tablature' in intent):
                # The strategy request already validates the single fretted part.
                # Replay its explicit TAB sibling independently of the composer.
                spec = group['music']['views']
                require(group['family'] == 'ensemble_score_bounded'
                    and {k:v for k,v in spec.items() if k!='page_components'} == dict(part_indices=[], tab_part_indices=[1], page_count=1,
                        compress_rests=False, written_policy='written', parent_count=None),
                    'COMPOSITION_STRATEGY_TAB_REQUEST')
                views = [dict(view_id='tab_001', part_index=1, page_count=1,
                    compress_rests=False, written_policy='written', notation_representation='tablature')]
                from score_data_generator.notation.view_page_components import apply_views
                views=apply_views(group['music'],views)
            if intent.get('composition_strategy',{}).get('policy_id')in ('instrumental-section-strategy-v1',) and 'bundle_policy' in group['music']['views']:
                from score_data_generator.notation.composition_strategy import validate_music_bundle
                spec=validate_music_bundle(group['music'],group['family'])
                views=[dict(view_id=f'part_{i:03d}',part_index=i,page_count=spec['page_count'],
                    compress_rests=False,written_policy='written',bundle_policy=deepcopy(spec['bundle_policy']))
                    for i in spec['part_indices']]
                from score_data_generator.notation.view_page_components import apply_views
                views=apply_views(group['music'],views)
            if group['music']['views'].get('compact_satb') is True:
                from score_data_generator.notation.view_page_components import apply_views
                spec = group['music']['views']
                require(group['family'] == 'choir_satb_open' and not views, 'COMPOSITION_REQUEST_COMPACT_SCORE')
                views = apply_views(group['music'], [dict(view_id='compact_satb', kind='compact_satb',
                    page_count=spec['page_count'], compress_rests=False, written_policy='written',
                    **({'page_layout': deepcopy(spec['page_layout'])} if 'page_layout' in spec else {}))])
            if 'ensemble_views' in group['music']['views']:
                from score_data_generator.notation.ensemble_display import normalize_views,view_id
                spec=group['music']['views']
                for row in normalize_views(spec['ensemble_views'],group['music'].get('ensemble_context')):
                    views.append({'view_id':view_id(row),'kind':'ensemble_display','page_count':spec['page_count'],
                        'compress_rests':False,'written_policy':'written','ensemble_display':row,
                        **{k:deepcopy(spec[k]) for k in ('page_layout',) if k in spec}})
            if 'ossia_views' in group['music']['views']:
                from score_data_generator.notation.ossia import normalize_views, view_id
                spec=group['music']['views']
                for row in normalize_views(spec['ossia_views'],group['music'].get('ossia_plan')):
                    views.append({'view_id':view_id(row['part_index'],row['display']),
                        'part_index':row['part_index'],'page_count':spec['page_count'],
                        'compress_rests':spec['compress_rests'],'written_policy':spec['written_policy'],
                        'ossia_display':row['display'],
                        **{k:deepcopy(spec[k]) for k in ('page_layout','harmony_policy') if k in spec}})
            require(type(parent["score_index"]) is int and parent["score_index"] == index
                and parent["family"] == group["family"] and parent["intent"] == intent and parent["score_views"] == views
                and parent["score_id"] == score_id and type(parent["seed"]) is int and parent["seed"] == seed
                and parent["composition"] == composition and type(parent["engraving_seed"]) is int
                and parent["engraving_seed"] == _seed(root, f"engraving/{group['family']}/{local}")
                and parent["engraving_key"] == engraving_key(parent, plan["resource_binding"], algorithms["render"])
                and type(parent["page_count"]) is int and parent["page_count"] == 1
                and parent["complexity"] == density and parent["fonts"] == selected_fonts
                and parent["paired_capture_seeds"] is (len(selected_fonts) > 1)
                and parent["split"] == selected_split and parent["scenario"] == "current_music_document"
                and parent["continuity"] is None,
                "COMPOSITION_RUN_COMPILED_PARENT_BINDING")
            expected[score_id] = parent
            index += 1
    return expected


def source_descriptor(owner_payload_utf8, selected_parent_ids):
    require(type(owner_payload_utf8) is str and len(owner_payload_utf8.encode("utf8")) <= MAX_OWNER_BYTES,
        "COMPOSITION_ORIGIN_OWNER_BOUND")
    value = {"policy_id": POLICY, "run_owner_payload_utf8": owner_payload_utf8,
        "selected_parent_ids": list(selected_parent_ids)}
    portable_text(value)
    return value


def _origin(identity, parents):
    new_dispatch = type(identity.get("algorithms")) is dict and identity["algorithms"].get("dispatch") == COMPOSITION
    if new_dispatch:
        require(parents and all("source_composition" in p for p in parents), "COMPOSITION_ORIGIN_MARKER_REQUIRED")
    active = [p for p in parents if any(k in p for k in
        ('source_composition', 'source_engraving_key', 'source_harmony_response', 'source_harmony_bass', 'source_tempo_timeline', 'source_voicing', 'source_pitch_motion', 'source_rhythm_slash'))]
    require(all("source_composition" in p and _selected(p["source_composition"]) for p in active),
        "COMPOSITION_ORIGIN_MARKER_POLICY")
    selected = [p["parent_id"] for p in active]
    value = identity.get("composition_source_authority")
    require(("composition_source_authority" in identity) == bool(selected), "COMPOSITION_ORIGIN_AUTHORITY_REQUIRED")
    if not selected:
        return None
    require(type(value) is dict and set(value) == {"policy_id", "run_owner_payload_utf8", "selected_parent_ids"}
        and value["policy_id"] == POLICY and value["selected_parent_ids"] == selected,
        "COMPOSITION_ORIGIN_AUTHORITY_SCHEMA")
    payload = value["run_owner_payload_utf8"]
    require(type(payload) is str and len(payload.encode("utf8")) <= MAX_OWNER_BYTES
        and digest(payload.encode("utf8")) == identity.get("run_owner_sha256"), "COMPOSITION_ORIGIN_OWNER_RAW_HASH")
    portable_text(payload)
    owner = parse_json_strict(payload.encode("utf8"))
    expected = validate_run_owner(owner)
    require(expected is not None and set(selected) <= set(expected), "COMPOSITION_ORIGIN_SELECTED_PARENT")
    plan = owner["plan"]
    require(identity.get("plan_id") == plan["plan_id"] and identity.get("algorithms") == plan["algorithms"]
        and identity.get("resource_binding") == plan["resource_binding"]
        and identity.get("execution_binding_sha256") == canonical_digest(plan["execution_binding"]),
        "COMPOSITION_ORIGIN_PLAN_RUNTIME_BINDING")
    return expected, plan


def validate_origin_authority(identity, parents):
    checked = _origin(identity, parents)
    if checked is None:
        return
    expected, plan = checked
    for parent in parents:
        if not _selected(parent.get("source_composition")):
            continue
        frozen = expected[parent["parent_id"]]
        intent = frozen["intent"]
        require(parent.get("family") == frozen["family"] and parent.get("split") == frozen["split"]
            and parent.get("source_composition") == frozen["composition"]
            and parent.get("source_engraving_key") == frozen["engraving_key"]
            and parent.get("source_page_policy") == frozen.get('print_page_layout', intent["page_layout"])
            and parent.get("source_structured_harmony") == (intent["harmony"] if intent['harmony'] is not None and "policy_id" in intent["harmony"] else None)
            and parent.get("source_polyphony_policy") == intent.get("polyphony")
            and ("source_piano_layout" in parent) == ("piano_layout" in intent)
            and parent.get("source_piano_layout") == intent.get("piano_layout")
            and ('source_piano_hand_plan' in parent) == ('piano_hand_plan' in intent)
            and parent.get('source_piano_hand_plan') == intent.get('piano_hand_plan')
            and ('source_fingering_plan' in parent) == ('fingering_plan' in intent)
            and parent.get('source_fingering_plan') == intent.get('fingering_plan')
            and ('source_ossia_plan' in parent) == ('ossia_plan' in intent)
            and parent.get('source_ossia_plan') == intent.get('ossia_plan')
            and ('source_harmony_response' in parent) == ('harmony_response' in intent)
            and parent.get('source_harmony_response') == intent.get('harmony_response')
            and ('source_harmony_bass' in parent)==('harmony_bass' in intent)
            and parent.get('source_harmony_bass')==intent.get('harmony_bass')
            and ('source_voicing' in parent)==('voicing' in intent)
            and parent.get('source_voicing')==intent.get('voicing')
            and ('source_pitch_motion' in parent)==('pitch_motion' in intent)
            and ('source_phrase_distribution' in parent)==('phrase_distribution' in intent)
            and parent.get('source_pitch_motion')==intent.get('pitch_motion')
            and parent.get('source_phrase_distribution')==intent.get('phrase_distribution')
            and ('source_rhythm_slash' in parent) == ('rhythm_slash' in intent)
            and parent.get('source_rhythm_slash') == intent.get('rhythm_slash')
            and ('source_register_plan' in parent) == ('register_plan' in intent)
            and parent.get('source_register_plan') == intent.get('register_plan')
            and parent.get('source_score_variation') == intent.get('score_variation')
            and ("source_tempo_timeline" in parent) == ("tempo_timeline" in intent)
            and parent.get("source_tempo_timeline") == intent.get("tempo_timeline"), "COMPOSITION_ORIGIN_PARENT_REQUEST_BINDING")
        if intent.get('repedal',{}).get('policy_id')=='piano-independent-pedals-v2':
            require(parent.get('source_pedal_request')==intent['repedal'],'PEDAL_AXES_IMMUTABLE_ORIGIN_REQUEST')
        strategy_tab = (intent.get('composition_strategy', {}).get('policy_id') in ('instrumental-section-strategy-v1',)
            and 'tablature' in intent)
        strategy_parts=(intent.get('composition_strategy',{}).get('policy_id')in ('instrumental-section-strategy-v1',)
            and any('bundle_policy' in v for v in frozen['score_views']))
        if part_selected(intent) or metric_selected(intent) and frozen['family'] == 'ensemble_score_bounded' or strategy_tab or strategy_parts or any(
                'ossia_display' in v or v.get('kind') == 'compact_satb' for v in frozen['score_views']):
            from .part_rhythm_authority import validate_origin_views
            validate_origin_views(parent, frozen)
        else:
            require(parent.get("score_views", []) == [] and "source_view_bundle_policy" not in parent,
                "COMPOSITION_ORIGIN_FULL_SCORE")
        require([r.get("font_id") for r in parent.get("renders", [])] == frozen["fonts"]
            and all(len(r.get("page_order", [])) == frozen['page_count'] for r in parent.get("renders", [])), "COMPOSITION_ORIGIN_RENDER_SELECTION")
        if 'print_allocation' in plan:
            marker = parent.get('source_print_allocation', {})
            original = next(p for p in plan['print_allocation']['predecessor_plan']['parents'] if p['score_id']==frozen['score_id'])
            require(marker.get('policy_id') == plan['print_allocation']['policy_id']
                and marker.get('predecessor_plan_id') == plan['print_allocation']['predecessor_plan']['plan_id']
                and marker.get('plan_id') == plan['plan_id'] and marker.get('source_page_count') == original['page_count']
                and marker.get('print_page_count') == frozen['page_count']
                and marker.get('view_page_counts') == {'full_score':frozen['page_count'],
                    **{v['view_id']:v['page_count'] for v in frozen['score_views']}},
                'DOCUMENT_ALLOCATION_ORIGIN_OWNER_BINDING')


def validate_sample_authority(identity, parent, source, selected=None):
    actual_sources = (source,) if selected is None or selected is source else (source, selected)
    active = any(('composition' in actual or 'harmony_response' in actual or 'harmony_bass' in actual or ('tempo_timeline' in actual) or ('voicing' in actual) or ('pitch_motion' in actual) or ('rhythm_slash' in actual) for actual in actual_sources)) or 'source_harmony_response' in parent or 'source_harmony_bass' in parent or ('source_tempo_timeline' in parent) or ('source_voicing' in parent) or ('source_pitch_motion' in parent) or ('source_rhythm_slash' in parent) or ('source_composition' in parent) or ('source_engraving_key' in parent) or ('composition_source_authority' in identity) or (type(identity.get('algorithms')) is dict and identity['algorithms'].get('dispatch') == COMPOSITION)
    if not active:
        return
    require(all((_selected(actual['composition']) for actual in actual_sources if 'composition' in actual)) and ('source_composition' not in parent or _selected(parent['source_composition'])), 'COMPOSITION_SAMPLE_MARKER_POLICY')
    require('source_composition' in parent, 'COMPOSITION_SAMPLE_PARENT_MARKER_REQUIRED')
    require(all(('composition' in actual for actual in actual_sources)), 'COMPOSITION_SAMPLE_SOURCE_MARKER_REQUIRED')
    value = identity.get('composition_source_authority', {})
    ids = value.get('selected_parent_ids', []) if type(value) is dict else []
    require(type(ids) is list and ids and all((type(i) is str for i in ids)) and (len(ids) == len(set(ids))), 'COMPOSITION_SAMPLE_PLAN_AUTHORITY')
    checked = _origin(identity, [{'parent_id': i, 'source_composition': {'policy_id': COMPOSITION}} for i in ids])
    require(checked is not None and parent['parent_id'] in checked[0], 'COMPOSITION_SAMPLE_PLAN_AUTHORITY')
    frozen, owner_plan = (checked[0][parent['parent_id']], checked[1])
    intent = frozen['intent']
    from .piano_display import music_source, validate_requested as validate_display
    validate_display(source, source if selected is None else selected, intent.get('page_layout', {}).get('piano_display'))
    if 'composition_strategy' in intent:
        from .composition_strategy import validate_requested
        require(parent.get('source_composition') == frozen['composition'] and parent.get('source_engraving_key') == frozen['engraving_key'], 'STRATEGY_PARENT_PRESENTATION_IDENTITY')
        for actual in actual_sources:
            validate_requested(actual, intent, frozen)
        return
    grouped = grouped_meter(intent)
    metric = metric_context_from_grammar(intent['grammar'], (intent['meter_count'], intent['meter_unit']), intent['grammar']['beat_groups'], intent['measure_count']) if grouped else None
    require(parent.get('source_composition') == frozen['composition'] and parent.get('source_engraving_key') == frozen['engraving_key'], 'COMPOSITION_SAMPLE_PRESENTATION_IDENTITY')
    require(('source_piano_layout' in parent) == ('piano_layout' in intent) and parent.get('source_piano_layout') == intent.get('piano_layout'), 'COMPOSITION_SAMPLE_PIANO_LAYOUT_SELECTION')
    require(('source_piano_hand_plan' in parent) == ('piano_hand_plan' in intent) and parent.get('source_piano_hand_plan') == intent.get('piano_hand_plan'), 'PIANO_HAND_PARENT_REQUEST')
    require(('source_fingering_plan' in parent) == ('fingering_plan' in intent) and parent.get('source_fingering_plan') == intent.get('fingering_plan'), 'FINGERING_PARENT_REQUEST')
    require(('source_ossia_plan' in parent) == ('ossia_plan' in intent) and parent.get('source_ossia_plan') == intent.get('ossia_plan'), 'OSSIA_PARENT_REQUEST')
    require(('source_harmony_response' in parent) == ('harmony_response' in intent) and parent.get('source_harmony_response') == intent.get('harmony_response'), 'COMPOSITION_SAMPLE_HARMONY_RESPONSE_SELECTION')
    require(('source_harmony_bass' in parent) == ('harmony_bass' in intent) and parent.get('source_harmony_bass') == intent.get('harmony_bass'), 'COMPOSITION_SAMPLE_HARMONY_BASS_SELECTION')
    require(('source_voicing' in parent) == ('voicing' in intent) and parent.get('source_voicing') == intent.get('voicing'), 'COMPOSITION_SAMPLE_VOICING_SELECTION')
    require(('source_register_plan' in parent) == ('register_plan' in intent) and parent.get('source_register_plan') == intent.get('register_plan'), 'REGISTER_PLAN_PARENT_REQUEST')
    require(('source_score_variation' in parent) == ('score_variation' in intent) and parent.get('source_score_variation') == intent.get('score_variation'), 'SCORE_VARIATION_PARENT_REQUEST')
    require(('source_pitch_motion' in parent) == ('pitch_motion' in intent) and parent.get('source_pitch_motion') == intent.get('pitch_motion'), 'COMPOSITION_SAMPLE_PITCH_MOTION_SELECTION')
    require(('source_phrase_distribution' in parent) == ('phrase_distribution' in intent) and parent.get('source_phrase_distribution') == intent.get('phrase_distribution'), 'COMPOSITION_SAMPLE_PHRASE_DISTRIBUTION_SELECTION')
    require(('source_rhythm_slash' in parent) == ('rhythm_slash' in intent) and parent.get('source_rhythm_slash') == intent.get('rhythm_slash'), 'COMPOSITION_SAMPLE_RHYTHM_SLASH_SELECTION')
    require(('source_tempo_timeline' in parent) == ('tempo_timeline' in intent) and parent.get('source_tempo_timeline') == intent.get('tempo_timeline'), 'COMPOSITION_SAMPLE_TEMPO_TIMELINE_SELECTION')
    part_rhythm = part_selected(intent)
    instrumental = part_rhythm or (metric_selected(intent) and frozen['family'] == 'ensemble_score_bounded')
    phrase_piano = phrase_piano_selected(intent)
    expected_grammar = deepcopy(intent.get('grammar'))
    from score_data_generator.notation.metric_rhythm import pickup_selected
    if pickup_selected(expected_grammar):
        from fractions import Fraction
        value = Fraction(*expected_grammar['pickup_duration'])
        expected_grammar['pickup_duration'] = {'numerator': value.numerator, 'denominator': value.denominator}
    if part_rhythm and expected_grammar['part_rhythm_plan'].get('policy_id') == 'part-rhythm-cells-v2':
        from score_data_generator.notation.part_rhythm import resolve_auto
        expected_grammar['part_rhythm_plan'] = resolve_auto(source_seed=frozen['seed'], phrase_variation=expected_grammar['phrase_variation'], part_ids=[p['part_id'] for p in intent['instrumentation']['parts']], meter=(intent['meter_count'], intent['meter_unit']), measure_count=intent['measure_count'], silence_windows=expected_grammar['part_rhythm_plan'].get('silence_windows'), phrase_distribution=intent.get('phrase_distribution'), repeat_policy=intent.get('measure_repeats'))
    if instrumental or 'ossia_plan' in intent:
        require(source.get('view_projection') is None, 'COMPOSITION_PART_FULL_SOURCE_REQUIRED')
        if selected is not None and selected is not source:
            from .views_graph import validate_source_projection
            validate_source_projection(source, selected)
            from .part_rhythm_authority import validate_view_selection
            validate_view_selection(selected, frozen)
    for displayed in actual_sources:
        actual = music_source(displayed)
        requested_bows = frozenset()
        if instrumental:
            from .instrument_techniques import validate_requested_techniques
            requested_bows = validate_requested_techniques(actual, intent.get('techniques'))
        if 'notation' in intent:
            from score_data_generator.notation.composable_expressions import check_source
            check_source(actual)
            declared = intent['notation']
            require(actual.get('musical_notation') == {'policy_id': declared['policy'], 'targets': declared['targets'], 'joints': declared['joints'], 'spans': declared['spans'], 'fingering': declared['fingering'], 'attachments': [list(item) for item in sorted(declared['attachments'].items())], **({'expression_plan': declared['expression_plan']} if 'expression_plan' in declared else {}), **({'combination_policy': declared['combination_policy']} if 'combination_policy' in declared else {}), **({'occurrence_plan': declared['occurrence_plan']} if 'occurrence_plan' in declared else {}), **({'grace_selection': declared['grace_selection']} if 'grace_selection' in declared else {})}, 'COMPOSITION_SAMPLE_NOTATION_REQUEST_BINDING')
        else:
            # The technique request may own a bow direction at the return to
            # arco even when no separate expression plan was requested.
            other_controls = [row for row in actual.get('notation_controls', [])
                              if row['control_id'] not in requested_bows]
            if 'fingering_plan' in intent:
                from .fingering import validate_requested
                fingers = validate_requested(source, actual, intent['fingering_plan'])
                finger_ids = {row['control_id'] for row in fingers['controls']}
                other_controls = [row for row in other_controls if row['control_id'] not in finger_ids]
            require('musical_notation' not in actual and (not other_controls), 'COMPOSITION_SAMPLE_UNREQUESTED_NOTATION')
        if 'combination_policy' in intent.get('notation', {}) or intent.get('repedal', {}).get('policy_id') == 'piano-independent-pedals-v2':
            from .pedal_timeline import validate_requested_pedal
            validate_requested_pedal(source, actual, intent.get('repedal'))
        require(('tempo_timeline' in actual) == ('tempo_timeline' in intent) and actual.get('tempo_timeline') == intent.get('tempo_timeline'), 'COMPOSITION_SAMPLE_TEMPO_TIMELINE_REQUEST_BINDING')
        if 'tempo_timeline' in intent:
            from .tempo_curve import selected as curve_selected, validate_curve_source
            if curve_selected(actual):
                validate_curve_source(actual)
            else:
                from score_data_generator.notation.tempo_timeline import validate_source
                validate_source(actual)
        tonal = 'tonal_context' in intent.get('grammar', {})
        from .tonal_context import validate_requested_tonal
        validate_requested_tonal(actual, intent)
        if not tonal and intent.get('grammar', {}).get('mode') == 'minor':
            from score_data_generator.notation.composable_minor import check_source
            check_source(actual)
            require(all((s.get('key_mode') == intent['grammar']['mode'] and s.get('minor_policy') == intent['grammar']['minor_policy'] and (s.get('concert_key_fifths') == intent['concert_fifths']) for s in actual.get('state_timeline', []))), 'COMPOSITION_SAMPLE_MINOR_STATE_BINDING')
        require(('harmony_bass' in actual) == ('harmony_bass' in intent) and (actual.get('harmony_bass', {}).get('policy') if 'harmony_bass' in actual else None) == intent.get('harmony_bass'), 'COMPOSITION_SAMPLE_HARMONY_BASS_REQUEST_BINDING')
        from .harmony_bass import validate_bass_plan
        validate_bass_plan(actual)
        require(('voicing' in actual) == ('voicing' in intent) and (actual.get('voicing', {}).get('policy') if 'voicing' in actual else None) == intent.get('voicing'), 'COMPOSITION_SAMPLE_VOICING_REQUEST_BINDING')
        from .voicing import validate_voicing_source
        validate_voicing_source(actual)
        require(('pitch_motion' in actual) == ('pitch_motion' in intent) and actual.get('pitch_motion') == intent.get('pitch_motion'), 'COMPOSITION_SAMPLE_PITCH_MOTION_REQUEST_BINDING')
        from .pitch_motion import validate_pitch_motion_source
        validate_pitch_motion_source(actual)
        from .phrase_distribution import validate_requested_phrase_distribution
        validate_requested_phrase_distribution(actual, actual, intent.get('phrase_distribution'))
        require(('harmony_response' in actual) == ('harmony_response' in intent) and actual.get('harmony_response') == intent.get('harmony_response'), 'COMPOSITION_SAMPLE_HARMONY_RESPONSE_REQUEST_BINDING')
        require(displayed.get('input_plan_id') == owner_plan['plan_id'] and displayed.get('score_id') == frozen['score_id'] and (displayed.get('document_id') == frozen['score_id']) and (type(displayed.get('seed')) is int) and (displayed['seed'] == frozen['seed']) and (displayed.get('family') == frozen['family']) and (displayed.get('split') == frozen['split']) and (instrumental or displayed.get('view_projection') is None or ('ossia_plan' in intent and complete_piano_view(displayed))) and (displayed.get('composition') == frozen['composition']), 'COMPOSITION_SAMPLE_SOURCE_IDENTITY')
        states = actual.get('state_timeline', [])
        meters_match = all(((s.get('meter_count'), s.get('meter_unit')) == (4, 4) for s in states))
        if part_rhythm or phrase_piano:
            meters_match = all(((s.get('meter_count'), s.get('meter_unit')) == (intent['meter_count'], intent['meter_unit']) for s in states))
        if grouped:
            meters_match = all((type(s.get('measure_index')) is int and 1 <= s['measure_index'] <= len(metric) and ((s.get('meter_count'), s.get('meter_unit')) == metric[s['measure_index'] - 1].meter) and (s.get('beat_groups') == list(metric[s['measure_index'] - 1].beat_groups)) for s in states))
        from score_data_generator.notation.metric_segments import selected as segmented_meter
        if segmented_meter(intent.get('grammar')):
            from .metric_rhythm import validate_states
            exact_metric = validate_states(actual)
            meters_match = exact_metric['initial_meter'] == [intent['meter_count'], intent['meter_unit']] and len(exact_metric['measure_starts']) == intent['measure_count']
        context = 'state_context' in intent.get('grammar', {})
        if context:
            from .state_context import validate_state_context_source
            validate_state_context_source(actual)
        if 'phrase_distribution' in intent:
            require(all((s['concert_key_fifths'] == intent['concert_fifths'] for s in states if s['measure_index'] == 1)), 'PHRASE_DISTRIBUTION_INITIAL_KEY_REQUEST')
        ensemble_view = (actual.get('view_projection') or {}).get('kind') == 'ensemble_display'
        if ensemble_view:
            from .ensemble_display import validate_projection
            validate_projection(actual)
        require(len(actual.get('parts', [])) == (1 if instrumental and actual.get('view_projection') is not None and (not ensemble_view) else intent['part_count']) and len(actual.get('measures', [])) == intent['measure_count'] and meters_match and (context or tonal or all((s.get('concert_key_fifths' if part_rhythm else 'key_fifths') == intent['concert_fifths'] for s in states))) and (actual.get('phrase_plan', {}).get('texture') == intent['texture']), 'COMPOSITION_SAMPLE_INTENT_BINDING')
        voices = [v.get('voice_id') for v in actual.get('voices', [])]
        expected_voices = ['voice_1_1'] if frozen['family'] == 'lead_sheet' else ['voice_1_1', 'voice_2_1', 'voice_3_1'] if frozen['family'] == 'piano_vocal' else ['voice_1_melody', 'voice_1_arpeggio', 'voice_1_bass']
        if frozen['family'] == 'piano_vocal' and frozen['complexity'] == 'dense':
            expected_voices.append('voice_2_2')
        phrase_texture_inner = intent.get('polyphony', {}).get('policy_id') == 'planned-piano-textures-v3' and intent['polyphony']['piano_voice_count'] == 4
        if phrase_texture_inner or (phrase_piano and intent['polyphony']['piano_voice_count'] == 4):
            expected_voices.append('voice_1_inner')
        if instrumental:
            from .part_rhythm_authority import validate_source_intent
            validate_source_intent(actual, intent)
        else:
            require(voices == expected_voices, 'COMPOSITION_SAMPLE_DENSITY_VOICES')
        require((actual.get('grammar_plan') or {}).get('policy') == expected_grammar and (actual.get('polyphony') or {}).get('policy') == intent.get('polyphony'), 'COMPOSITION_SAMPLE_COMPONENT_SELECTION')
        if phrase_piano:
            from score_data_generator.notation.phrase_variation import resolve
            from .polyphony import validate_polyphony_source
            require(actual['polyphony'].get('phrase_variation') == resolve(frozen['seed'], intent['grammar']['phrase_variation'], controlled=intent.get('score_variation')), 'COMPOSITION_SAMPLE_PHRASE_PLAN_REPLAY')
            validate_polyphony_source(actual)
        projected_hidden = intent['harmony'].get('policy_id') == 'structured-harmony-timeline-v1' and (actual.get('view_projection') or {}).get('harmony_policy') == 'concert_symbols_hidden_on_transposing_written_part' and (len(actual['parts']) == 1) and (actual['parts'][0]['transposition_semitones'] != 0)
        require(all((h.get('display') is (False if projected_hidden else intent['harmony']['display']) for h in actual.get('harmonies', []))), 'COMPOSITION_SAMPLE_HARMONY_DISPLAY')
        if 'policy_id' not in intent['harmony']:
            require(not actual.get('structured_harmony') and all((h.get('quality') in intent['harmony']['qualities'] and (intent['harmony']['slash_bass'] or h.get('bass_step') is None) for h in actual.get('harmonies', []))), 'COMPOSITION_SAMPLE_BASIC_HARMONY_SELECTION')
    source = music_source(source)
    selected = None if selected is None else music_source(selected)
    from score_data_generator.notation.guitar_chart import validate_requested as validate_guitar_chart
    validate_guitar_chart(source, source if selected is None else selected, intent.get('tablature', {}).get('harmony_chart'))
    if 'policy_id' in intent['harmony']:
        from .structured_harmony import validate_requested_harmony
        validate_requested_harmony(source, source if selected is None else selected, intent['harmony'])
    from .piano_layout import validate_requested_layout
    validate_requested_layout(source, source if selected is None else selected, intent.get('piano_layout'))
    from .piano_hand import validate_requested as validate_hands
    validate_hands(source, source if selected is None else selected, intent.get('piano_hand_plan'))
    from .fingering import validate_requested as validate_fingers
    validate_fingers(source, source if selected is None else selected, intent.get('fingering_plan'))
    from .ossia import validate_requested as validate_ossia
    validate_ossia(source, source if selected is None else selected, intent.get('ossia_plan'))
    from .ensemble_context import validate_requested as validate_ensemble
    validate_ensemble(source, source if selected is None else selected, intent.get('ensemble_context'))
    from .measure_repeats import validate_requested_repeats
    validate_requested_repeats(source, source if selected is None else selected, intent.get('measure_repeats'))
    from .beat_repeats import validate_requested_repeats as validate_beats
    validate_beats(source, source if selected is None else selected, intent.get('beat_repeats'))
    from .rhythm_slash import validate_requested as validate_rhythm_slash
    validate_rhythm_slash(source, source if selected is None else selected, intent.get('rhythm_slash'))
    from .register_plan import validate_requested as validate_register
    validate_register(source, source if selected is None else selected, intent.get('register_plan'))
    controls = source.get('time_controls', [])
    if intent.get('ensemble_context') is not None:
        from score_data_generator.notation.ensemble_context import context_labels
        derived_ids = {r['control_id'] for r in context_labels(source['ensemble_context'], source['staves'])}
        controls = [c for c in controls if c['control_id'] not in derived_ids]
    if 'techniques' in intent:
        technique_ids = {c['control_id'] for c in source['instrument_techniques']['states']}
        controls = [c for c in controls if c['control_id'] not in technique_ids]
    if source.get('pedal_timeline', {}).get('policy_id') == 'piano-independent-pedals-v2':
        from .pedal_timeline import validate_pedal_source
        validate_pedal_source(source)
        pedal_labels = {a['control_id'] + '_label' for a in source['pedal_timeline']['actions']}
        controls = [c for c in controls if c['control_id'] not in pedal_labels]
    require(len(controls) == len(intent['time_controls']), 'COMPOSITION_SAMPLE_TIME_CONTROLS')
    for actual, requested in zip(controls, intent['time_controls'], strict=True):
        require(all((actual.get(k) == requested[k] for k in ('kind', 'text', 'scope', 'placement', 'beat_unit', 'beat_dots'))) and actual.get('metronome_bpm') == requested['bpm'] and (actual.get('anchor', {}).get('measure_index') == requested['measure_index']) and (actual.get('anchor', {}).get('onset') == {'numerator': requested['onset'][0], 'denominator': requested['onset'][1]}) and (requested['part_id'] is None or actual.get('anchor', {}).get('part_id') == requested['part_id']), 'COMPOSITION_SAMPLE_TIME_CONTROLS')
        from .tempo_curve import selected as curve_selected
        if curve_selected(intent) and requested['kind'] == 'tempo':
            require(actual.get('control_id') == requested['control_id'] and actual.get('return_to_control_id') == requested['return_to_control_id'], 'COMPOSITION_SAMPLE_TEMPO_CURVE_CONTROL_BINDING')
