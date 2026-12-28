"""Bounded musical request surface; common immutable compiler owns allocation."""
from copy import deepcopy
from score_data_generator.composition.intent import METERS

MUSICAL_FAMILIES = ("piano_vocal", "choir_satb_open", "ensemble_score_bounded", "lead_sheet")
TEXTURES = {"piano_vocal": ("block_chord", "broken_chord_bass"),
    "piano_grand_staff": ("block_chord", "broken_chord_bass"),
    "choir_satb_open": ("homophonic", "imitative"),
    "ensemble_score_bounded": ("roles", "independent"), "lead_sheet": ("melody_harmony",)}


def uses_musical_engine(family, music):
    return family in MUSICAL_FAMILIES or family == "piano_grand_staff" and ("polyphony" in music or "composition" in music)


def musical_defaults(family):
    vocal = family in {'piano_vocal', 'choir_satb_open'}
    return {'densities': ['medium'], 'register_profiles': ['normal'], 'concert_fifths': [0], 'meters': [[4, 4]], 'measure_counts': [8], 'page_counts': [1], 'part_counts': [{'piano_grand_staff': 1, 'piano_vocal': 2, 'choir_satb_open': 4, 'ensemble_score_bounded': 6, 'lead_sheet': 1}[family]], 'textures': [TEXTURES[family][0]], 'time_controls': [], 'navigation': 'none', 'rest_plan': 'planned', 'harmony': {'qualities': ['major', 'minor', 'dominant7'], 'slash_bass': True, 'display': family == 'lead_sheet'}, 'views': {'part_indices': [], 'page_count': 1, 'compress_rests': True, 'written_policy': 'written', 'parent_count': None}, 'continuity_spans': [], 'tie_at_page_boundary': False, 'continuity_policy': 'all_selected_pages'}


def resolve_band_request(value, seed, receipts, pick):
    """Resolve the locked full-kit roster through its pitched and percussion owners."""
    from .automatic_music import CURRENT_POLICY, ResolvedMusicRequest
    from .strategy_request import PROCEDURAL_DENSITIES
    from score_data_generator.notation.composition_strategy import FORMS
    from score_data_generator.notation.rhythm_section import PHRASE_POLICY
    from score_data_generator.notation.rule_sampling import integer
    supported = {'policy_id', 'family', 'preset', 'root_seed', 'difficulty', 'meter',
        'body_measures', 'primary_pages', 'concert_fifths', 'quarter_bpm', 'tempo_word',
        'phrase_form', 'all_parts', 'composition_strategy', 'expression', 'beat_groups', 'meter_timeline',
        'tempo_change', 'tuplet', 'presentation', 'presentation_seed', 'capture', 'budgets',
        'selection_mode'}
    if set(value) - supported:
        raise ValueError('BAND_UNSUPPORTED_LOCK:' + ','.join(sorted(set(value) - supported)))
    if value.get('family', 'mixed_ensemble') != 'mixed_ensemble' or value['preset'] != 'rock_pop_fullkit':
        raise ValueError('BAND_ROSTER')
    count = pick('body_measures', range(8, 33), 'structure')
    grade = pick('difficulty', PROCEDURAL_DENSITIES, 'challenge')
    meter = pick('meter', ([4, 4], [6, 8]), 'metric')
    groups = [1, 1, 1, 1] if meter == [4, 4] else [3, 3]
    if ('beat_groups' in value and value['beat_groups'] != groups
        or value.get('meter_timeline') is not None or value.get('tuplet', 'none') != 'none'
        or value.get('tempo_change', 'none') != 'none'):
        raise ValueError('BAND_METRIC_OR_TEMPO_LOCK')
    if type(value.get('expression', False)) is not bool:
        raise ValueError('BAND_EXPRESSION_LOCK')
    fifths = pick('concert_fifths', range(-2, 3), 'signature')
    bpm = pick('quarter_bpm', (72, 84, 96, 108, 120), 'tempo')
    form = value.get('phrase_form', 'auto')
    if form not in FORMS:
        raise ValueError('PROCEDURAL_FORM')
    pages = value.get('primary_pages', min(8, (count + 3) // 4))
    if type(pages) is not int or not 1 <= pages <= 8:
        raise ValueError('PROCEDURAL_PRIMARY_PAGES')
    if type(value.get('all_parts', False)) is not bool:
        raise ValueError('PROCEDURAL_ALL_PARTS_BOOL')
    if 'composition_strategy' in value and value['composition_strategy'] != 'line_first':
        raise ValueError('BAND_MELODY_STRATEGY')
    from score_data_generator.notation.selection_law import MODES
    receipts.append(dict(field='composition_strategy', selected='line_first',
                         origin='explicit' if 'composition_strategy' in value else 'band_default'))
    mode = pick('selection_mode', MODES, 'selection_law')
    ps = value.get('presentation_seed', integer([CURRENT_POLICY, seed, 'presentation'], 2 ** 63))
    if type(ps) is not int or not 0 <= ps < 2 ** 63:
        raise ValueError('PROCEDURAL_PRESENTATION_SEED')
    word = value.get('tempo_word', {72:'Andante', 84:'Andante', 96:'Moderato',
                                     108:'Moderato', 120:'Allegro'}[bpm])
    if type(word) is not str or not word.strip():
        raise ValueError('PROCEDURAL_TEMPO_WORD')
    parts = [1, 2, 3, 4, 5] if value.get('all_parts') else []
    music = dict(measure_counts=[count], part_counts=[5], meters=[meter],
        page_counts=[1], densities=[PROCEDURAL_DENSITIES[grade]], textures=['roles'],
        concert_fifths=[fifths], rest_plan='none',
        instrumentation=dict(policy_id='declarative-instruments-v2', preset='rock_pop_fullkit'),
        rhythm_section=dict(policy_id=PHRASE_POLICY, groove='straight_backbeat'
            if meter == [4, 4] else 'compound_backbeat', form=form, form_seed=seed, form_measures=count),
        page_layout=dict(policy_id='printable-score-page-v1', profile='standard', length_mode='fixed',
            page_format='A4_portrait', raster_scale=40, exact_breaks=[]),
        views=dict(part_indices=parts, page_count=1, compress_rests=False,
            written_policy='written', parent_count=None),
        time_controls=[dict(kind='tempo', text=word, measure_index=1, bpm=bpm)])
    music['rhythm_section'].update(melody_strategy='line_first', selection_mode=mode)
    # Grades sharing an eighth or sixteenth grid still differ in the
    # number of attacks available to the line and its answering players.
    # Keep the named form, seed, register, beat grouping and roster fixed.
    if grade in ('D2', 'D4'):
        band = music['rhythm_section']
        band['bass_connecting_notes'] = False
        band['fill_every_measures'] = 8 if grade == 'D2' else 4
        band['phrase_activity'] = 'reduced'
    if pick('expression', (True, False), 'expression'):
        from fractions import Fraction
        from score_data_generator.core.instrumentation import normalize_instrumentation
        from score_data_generator.notation.band_development import lead_marks
        from score_data_generator.notation.rhythm_section import (RhythmSectionPolicy, normalize_rhythm_section,
            band_line_materials)
        roster = normalize_instrumentation(music['instrumentation'])
        ids = {p['instrument_id']: p['part_id'] for p in roster['parts']}
        selection = RhythmSectionPolicy(**normalize_rhythm_section(music['rhythm_section']))
        marked = set()
        statements = band_line_materials(selection, music['densities'][0])
        for bar, (speaker, atoms) in enumerate(statements, 1):
            if speaker in marked:
                continue
            onset = Fraction()
            for atom in atoms:
                if atom.rank_offset is not None:
                    break
                onset += atom.duration
            music['time_controls'].append(dict(kind='expression', text='espressivo' if speaker == 'voice_soprano'
                else 'cantabile', measure_index=bar, onset=list(onset.as_integer_ratio()),
                scope='part', part_id=ids[speaker]))
            marked.add(speaker)
        if marked != {'voice_soprano', 'piano'}:
            raise ValueError('BAND_PHRASE_RESPONSE_REQUIRED')
        music['notation'] = lead_marks(selection, music['densities'][0], ids, statements)
    raw = dict(schema_version='sdg_generation_request', root_seed=seed,
        families=[dict(family='ensemble_score_bounded', count=1, music=music)])
    for key in ('capture', 'budgets'):
        if key in value:
            if type(value[key]) is not dict:
                raise ValueError('PROCEDURAL_OPERATIONAL_OBJECT:' + key)
            raw[key] = deepcopy(value[key])
    receipts.append(dict(field='rhythm_section', origin='resolved_from_locked_preset',
        selected=deepcopy(music['rhythm_section']), authority='common section graph and typed band beat cells'))
    return ResolvedMusicRequest(raw, tuple(receipts), deepcopy(value.get('presentation', 'auto')), ps, pages)


def musical_music(value, family, *, canonical=False):
    if type(value) is dict and 'composition_strategy' in value:
        from .strategy_request import musical_music as strategy_music
        return strategy_music(value, family, canonical=canonical)
    from .generation_request import _object, _choices
    from .factory import _integer
    from score_data_generator.composition.musical import build_musical_intent
    defaults = musical_defaults(family)
    _object(value, {*defaults, 'notation', 'grammar', 'instrumentation', 'tablature', 'page_layout', 'techniques', 'polyphony', 'rhythm_section', 'repedal', 'measure_repeats', 'beat_repeats', 'piano_layout', 'ensemble_interaction', 'composition', 'harmony_response', 'harmony_bass', 'tempo_timeline', 'voicing', 'pitch_motion', 'phrase_distribution', 'rhythm_slash', 'register_plan', 'score_variation', 'piano_hand_plan', 'fingering_plan', 'ossia_plan', 'ensemble_context'}, 'musical music')
    result = {**defaults, **deepcopy(value)}
    if 'ossia_plan' in result:
        from score_data_generator.notation.ossia import normalize
        result['ossia_plan'] = normalize(result['ossia_plan'])
    if 'ensemble_context' in result:
        from score_data_generator.notation.ensemble_context import normalize
        result['ensemble_context'] = normalize(result['ensemble_context'])
    if 'score_variation' in result:
        from score_data_generator.notation.score_variation import expand_music
        result = expand_music(result, family, canonical=canonical)
    if 'register_plan' in result:
        from score_data_generator.notation.register_plan import normalize_policy
        result['register_plan'] = normalize_policy(result['register_plan'])
    if 'piano_hand_plan' in result:
        from score_data_generator.notation.piano_hand_plan import normalize
        result['piano_hand_plan'] = normalize(result['piano_hand_plan'])
    if 'fingering_plan' in result:
        from score_data_generator.notation.fingering_plan import normalize
        result['fingering_plan'] = normalize(result['fingering_plan'])
    if 'phrase_distribution' in result:
        from score_data_generator.notation.phrase_distribution import expand_music
        result = expand_music(result, canonical=canonical)
    if 'pitch_motion' in result:
        from score_data_generator.notation.pitch_motion import normalize_policy
        result['pitch_motion'] = normalize_policy(result['pitch_motion'])
    if 'tempo_timeline' in result:
        from score_data_generator.notation.tempo_timeline import normalize_policy
        result['tempo_timeline'] = normalize_policy(result['tempo_timeline'])
    if 'harmony_bass' in result:
        from score_data_generator.notation.harmony_bass import normalize_policy
        result['harmony_bass'] = normalize_policy(result['harmony_bass'])
    if 'voicing' in result:
        from score_data_generator.notation.voicing import normalize_policy
        result['voicing'] = normalize_policy(result['voicing'])
    if 'harmony_response' in result:
        from score_data_generator.notation.harmony_response import normalize_policy
        result['harmony_response'] = normalize_policy(result['harmony_response'])
    if 'composition' in result:
        from score_data_generator.notation.music_features import normalize_selector
        result['composition'] = normalize_selector(result['composition'], canonical=canonical, display_explicit=type(value.get('harmony')) is dict and 'display' in value['harmony'])
        result['harmony'] = {**result['harmony'], 'display': result['harmony'].get('display', True)}
        if result['composition']['harmony_display_selection'] == 'default':
            result['harmony']['display'] = True
    if 'ensemble_interaction' in result:
        from score_data_generator.notation.ensemble_interaction import normalize_policy
        result['ensemble_interaction'] = normalize_policy(result['ensemble_interaction'])
    if 'piano_layout' in result:
        from score_data_generator.notation.piano_layout import normalize_policy
        result['piano_layout'] = normalize_policy(result['piano_layout'])
        if result['register_profiles'] != ['normal'] or result['page_counts'] != [1] or result['continuity_spans'] or result['tie_at_page_boundary'] or result['views'].get('part_indices'):
            raise ValueError('PIANO_LAYOUT_REQUEST_SCOPE_NOT_IMPLEMENTED')
    if 'measure_repeats' in result:
        from score_data_generator.notation.measure_repeats import normalize_policy
        result['measure_repeats'] = normalize_policy(result['measure_repeats'])
    if 'beat_repeats' in result:
        from score_data_generator.notation.beat_repeats import normalize_policy
        result['beat_repeats'] = normalize_policy(result['beat_repeats'])
    if 'rhythm_slash' in result:
        from score_data_generator.notation.rhythm_slash import normalize_policy
        result['rhythm_slash'] = normalize_policy(result['rhythm_slash'])
    if 'polyphony' in result:
        from score_data_generator.core.polyphony import normalize_polyphony
        result['polyphony'] = normalize_polyphony(result['polyphony'], family=family)
        result.setdefault('grammar', {})
        if 'textures' not in value:
            result['textures'] = ['broken_chord_bass']
    if 'page_layout' in result:
        from .page_request import page_policy
        result['page_layout'] = page_policy(result['page_layout'])
    if 'instrumentation' in result:
        from score_data_generator.core.instrumentation import normalize_instrumentation
        if family != 'ensemble_score_bounded':
            raise ValueError('INSTRUMENTATION_REQUIRES_ENSEMBLE_FAMILY')
        result['instrumentation'] = normalize_instrumentation(result['instrumentation'])
        if 'part_counts' not in value:
            result['part_counts'] = [len(result['instrumentation']['parts'])]
    if 'part_labels' in result.get('page_layout', {}):
        from score_data_generator.notation.part_labels import normalize_for_instrumentation
        if 'instrumentation' not in result:
            raise ValueError('PART_LABELS_INSTRUMENTATION_REQUIRED')
        result['page_layout']['part_labels'] = normalize_for_instrumentation(result['page_layout']['part_labels'], result['instrumentation']).as_mapping()
    if 'tablature' in result:
        from score_data_generator.core.tablature import normalize_tablature
        if 'instrumentation' not in result:
            raise ValueError('TAB_REQUIRES_DECLARED_INSTRUMENTATION')
        result['tablature'] = normalize_tablature(result['tablature'], result['instrumentation'])
    if 'grammar' in result:
        from .grammar_request import normalize_grammar
        from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
        result['grammar'] = normalize_grammar(result['grammar'], family=family, **{'music_context': result} if 'composition' in result and type(result['grammar']) is dict and (result['grammar'].get('mode') == 'minor' or 'phrase_distribution' in result or beat_v2(result.get('beat_repeats'))) else {})
    if 'notation' in result:
        from .notation_request import normalize_notation
        from score_data_generator.notation.sectional_form import selected_v2 as form_v2
        from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
        from score_data_generator.notation.rhythm_section import timed_band
        long_form = (form_v2(result) or beat_v2(result.get('beat_repeats'))
                     or timed_band(result.get('rhythm_section')))
        notation_bars = max(result['measure_counts']) if long_form else 8
        result['notation'] = normalize_notation(result['notation'], family, measure_count=notation_bars)
        if 'expression_plan' in result['notation'] and 'composition' not in result:
            raise ValueError('EXPRESSION_PLAN_REQUIRES_COMPOSABLE_MUSIC')
    axes = {'densities': ('sparse', 'medium', 'dense'), 'register_profiles': ('normal', 'low', 'high'), 'concert_fifths': range(-7, 8) if 'grammar' in result else range(-2, 3), 'measure_counts': range(4, 129) if 'page_layout' in result else range(4, 17), 'page_counts': range(1, 5), 'part_counts': (len(result['instrumentation']['parts']),) if 'instrumentation' in result else (6, 7, 8) if family == 'ensemble_score_bounded' else tuple(defaults['part_counts']), 'textures': TEXTURES[family]}
    for key, choices in axes.items():
        _choices(result[key], choices, key)
    meters = result['meters']
    if type(meters) is not list or not meters or any((type(m) is not list or len(m) != 2 or any((type(n) is not int for n in m)) or (tuple(m) not in (METERS if 'grammar' in result else {(4, 4), (3, 4), (6, 8)})) for m in meters)) or (len({tuple(m) for m in meters}) != len(meters)):
        raise ValueError('INVALID_MUSICAL_REQUEST_METERS')
    spans = result['continuity_spans']
    if type(spans) is not list or any((type(x) is not str for x in spans)) or len(set(spans)) != len(spans) or (not set(spans) <= ({'slur', 'hairpin', 'ottava', 'pedal'} if 'notation' in result else {'slur', 'hairpin'})):
        raise ValueError('INVALID_MUSICAL_CONTINUITY_SPANS')
    if family not in {'piano_vocal', 'piano_grand_staff'} and set(spans) & {'ottava', 'pedal'}:
        raise ValueError('GROUPED_OTTAVA_PEDAL_REQUIRES_PIANO_PROFILE')
    if type(result['tie_at_page_boundary']) is not bool:
        raise ValueError('INVALID_MUSICAL_CONTINUITY_BOOLEAN')
    if 'tablature' in result and (spans or result['tie_at_page_boundary']):
        raise ValueError('TAB_DOCUMENT_CONTINUITY_NOT_IMPLEMENTED')
    if 'notation' in result:
        targets = set(result['notation']['targets'])
        if 'ottava' in spans and (not targets & {'ottava:up', 'ottava:down'}):
            targets.add('ottava:up')
        if 'pedal' in spans:
            targets.add('pedal:span')
        if result['tie_at_page_boundary']:
            targets.add('relation:tie')
        if sorted(targets) != result['notation']['targets']:
            result['notation'] = normalize_notation({**result['notation'], 'targets': sorted(targets)},
                                                    family, measure_count=notation_bars)
    if result['continuity_policy'] not in {'all_selected_pages', 'multi_page_only'}:
        raise ValueError('INVALID_CONTINUITY_ALLOCATION_POLICY')
    boundary = max if result['continuity_policy'] == 'multi_page_only' else min
    if boundary(result['page_counts']) == 1 and (spans or result['tie_at_page_boundary']):
        raise ValueError('DOCUMENT_CONTINUITY_REQUIRES_MULTIPLE_PAGES')
    _object(result['views'], {*defaults['views'], 'compact_satb', 'page_layout', 'page_components', 'bundle_policy', 'uncompressed_control_part', 'repeat_expanded_control_part', 'cue_overlay', 'ossia_views', 'ensemble_views', *(('harmony_policy',) if 'notation' in result else ()), *(('tab_part_indices',) if 'tablature' in result else ())}, 'score views')
    views = result['views'] = {**defaults['views'], **result['views']}
    if 'page_components' in views:
        from score_data_generator.notation.view_page_components import ViewPageComponents
        views['page_components'] = ViewPageComponents.from_mapping(views['page_components']).as_mapping()
    if 'ensemble_views' in views:
        from score_data_generator.notation.ensemble_display import normalize_views
        views['ensemble_views'] = normalize_views(views['ensemble_views'], result.get('ensemble_context'))
    if 'ossia_views' in views:
        from score_data_generator.notation.ossia import normalize_views
        views['ossia_views'] = normalize_views(views['ossia_views'], result.get('ossia_plan'))
    if 'cue_overlay' in views:
        from score_data_generator.notation.part_cue_overlay import validate_music_selection
        views['cue_overlay'] = validate_music_selection(result, family)
    from score_data_generator.notation.meter_timeline import selected as grouped_meter, GROUPED_METERS
    grouped = grouped_meter(result)
    from score_data_generator.notation.metric_rhythm import selected as metric_selected, validate_music_selection as validate_metric_selection
    metric_rhythm = metric_selected(result)
    if metric_rhythm:
        validate_metric_selection(result, family)
    from score_data_generator.notation.phrase_piano import selected as phrase_piano_selected
    phrase_piano = phrase_piano_selected(result)
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    beat_chain = beat_v2(result.get('beat_repeats'))
    composition_views = views
    if 'ossia_views' in views:
        composition_views = {k: v for k, v in views.items() if k != 'ossia_views'}
    if 'composition' in result and 'notation' in result:
        from score_data_generator.notation.composable_expressions import check_selection
        check_selection(result['notation'], phrase_piano=phrase_piano, measure_count=notation_bars)
        if 'harmony_policy' in views:
            if views['harmony_policy'] != 'written':
                raise ValueError('COMPOSITION_REQUEST_AXES_OR_VIEWS_SCOPE')
            composition_views = {k: v for k, v in composition_views.items() if k != 'harmony_policy'}
    from score_data_generator.notation.part_rhythm import selected as part_rhythm_selected, validate_music_selection as validate_part_selection
    part_rhythm = 'composition' in result and part_rhythm_selected(result)
    if part_rhythm:
        validate_part_selection(result, family)
    elif 'uncompressed_control_part' in views:
        raise ValueError('UNCOMPRESSED_CONTROL_REQUIRES_PART_SILENCE')
    elif 'repeat_expanded_control_part' in views:
        raise ValueError('REPEAT_CONTROL_REQUIRES_PART_RHYTHM')
    if 'composition' in result and (not part_rhythm) and (not metric_rhythm) and (result['register_profiles'] != ['normal'] or result['page_counts'] != [1] or (any((tuple(m) not in {(2, 4), (3, 4), (4, 4), (6, 8)} for m in meters)) if beat_chain else any((tuple(m) not in {(3, 4), (4, 4), (6, 8)} for m in meters)) if phrase_piano else any((tuple(m) not in GROUPED_METERS for m in meters)) if grouped else meters != [[4, 4]]) or any((not 4 <= n <= (32 if beat_chain else 8) for n in result['measure_counts'])) or (composition_views != {'part_indices': [], 'page_count': 1, 'compress_rests': False, 'written_policy': 'written', 'parent_count': None}) or result['continuity_spans'] or result['tie_at_page_boundary']):
        raise ValueError('COMPOSITION_REQUEST_AXES_OR_VIEWS_SCOPE')
    if 'page_layout' in views:
        if 'page_layout' not in result:
            raise ValueError('VIEW_PAGE_LAYOUT_REQUIRES_SOURCE_PAGE_POLICY')
        from .page_request import page_policy
        views['page_layout'] = page_policy(views['page_layout'])
    if 'part_labels' in result.get('page_layout', {}):
        if family != 'ensemble_score_bounded' or result['page_counts'] != [1] or views['page_count'] != 1 or (views['compress_rests'] is not False) or (views['written_policy'] != 'written') or views.get('compact_satb') or views.get('tab_part_indices') or ('tablature' in result):
            raise ValueError('PART_LABELS_REQUEST_SCOPE')
        if 'page_layout' in views:
            if 'part_labels' not in views['page_layout']:
                raise ValueError('PART_LABELS_VIEW_POLICY_REQUIRED')
            from score_data_generator.notation.part_labels import normalize_for_instrumentation
            views['page_layout']['part_labels'] = normalize_for_instrumentation(views['page_layout']['part_labels'], result['instrumentation']).as_mapping()
            if views['page_layout'] != result['page_layout']:
                raise ValueError('PART_LABELS_VIEW_POLICY_MISMATCH')
    if 'notation' in result:
        views.setdefault('harmony_policy', 'written')
        if views['harmony_policy'] not in {'written', 'concert', 'none'}:
            raise ValueError('UNSUPPORTED_VIEW_HARMONY_POLICY')
    if 'compact_satb' in views:
        if type(views['compact_satb']) is not bool or family != 'choir_satb_open':
            raise ValueError('COMPACT_SATB_VIEW_REQUIRES_CHOIR')
        if views['compact_satb'] and len(views['part_indices']) > 1:
            raise ValueError('COMPACT_AND_PART_VIEW_BUDGET')
    indices = views['part_indices']
    bundle_selected = 'bundle_policy' in views
    if bundle_selected:
        from score_data_generator.notation.view_bundles import validate_music_selection
        views['bundle_policy'] = validate_music_selection(result, family)
    from score_data_generator.notation.measure_repeats import selected_v2
    if 'measure_repeats' in result and (not selected_v2(result['measure_repeats'])) and (indices or spans or result['tie_at_page_boundary'] or (result['register_profiles'] != ['normal']) or (result['page_counts'] != [1])):
        raise ValueError('MEASURE_REPEAT_REQUEST_SCOPE_NOT_IMPLEMENTED')
    if selected_v2(result.get('measure_repeats')) and (spans or result['tie_at_page_boundary'] or result['register_profiles'] != ['normal'] or (result['page_counts'] != [1]) or (result['measure_counts'] != [8]) or (indices and (not bundle_selected))):
        raise ValueError('MEASURE_REPEAT_V2_REQUEST_SCOPE')
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    if 'beat_repeats' in result and (not beat_v2(result['beat_repeats'])) and (indices or spans or result['tie_at_page_boundary'] or (result['register_profiles'] != ['normal']) or (result['page_counts'] != [1])):
        raise ValueError('BEAT_REPEAT_REQUEST_SCOPE_NOT_IMPLEMENTED')
    if 'continuity' in result.get('grammar', {}) and (indices or spans or result['tie_at_page_boundary']):
        raise ValueError('CONTINUITY_PART_VIEW_OR_EXTRA_SPAN_NOT_IMPLEMENTED')
    if 'tablature' in result:
        available = {r['part_id'] for r in result['tablature']['parts']}
        selected = views.setdefault('tab_part_indices', [i for i, p in enumerate(result['instrumentation']['parts'], 1) if p['part_id'] in available])
        if type(selected) is not list or len(selected) > 2 or len(set(selected)) != len(selected) or any((type(i) is not int or not 1 <= i <= len(result['instrumentation']['parts']) or result['instrumentation']['parts'][i - 1]['part_id'] not in available for i in selected)):
            raise ValueError('TAB_SELECTED_VIEW_PARTS')
        if len(selected) + len(indices) > 2:
            raise ValueError('TAB_AND_STANDARD_VIEW_BUDGET')
    from score_data_generator.notation.capability_routing import mixed_selected
    mixed_bundle = bundle_selected and mixed_selected(result.get('score_variation'))
    band_all_parts = (result.get('instrumentation', {}).get('preset') == 'rock_pop_fullkit'
        and result.get('rhythm_section', {}).get('melody_strategy') == 'line_first'
        and indices == list(range(1, len(result['instrumentation']['parts']) + 1)))
    if type(indices) is not list or len(indices) > (len(indices) if band_all_parts else 8 if mixed_bundle else 4 if bundle_selected else 2) or any((type(i) is not int or not 1 <= i <= min(result['part_counts']) for i in indices)) or (len(set(indices)) != len(indices)):
        raise ValueError('INVALID_SELECTED_PART_VIEWS')
    _integer(views['page_count'], 1, 4, 'part view pages')
    if type(views['compress_rests']) is not bool or views['written_policy'] != 'written':
        raise ValueError('UNSUPPORTED_SCORE_VIEW_POLICY')
    if 'meter_timeline' in result.get('grammar', {}) and (not metric_rhythm):
        from score_data_generator.notation.accompaniment_patterns import METERED_POLICY
        metered = result.get('polyphony', {}).get('policy_id') == METERED_POLICY or grouped
        selected_points = grouped and 'composition' in result and ('notation' in result)
        if selected_points:
            from score_data_generator.notation.composable_expressions import check_selection
            check_selection(result['notation'], phrase_piano=phrase_piano, measure_count=notation_bars)
        if type(result['time_controls']) is not list:
            raise ValueError('METER_TIMELINE_TIME_CONTROLS_LIST')
        if family != ('piano_grand_staff' if metered else 'lead_sheet') or any((x != 'normal' for x in result['register_profiles'])) or result['page_counts'] != [1] or (result['part_counts'] != [1]) or any((not 4 <= x <= 16 for x in result['measure_counts'])) or indices or spans or result['tie_at_page_boundary'] or ('polyphony' in result and (not metered)) or ('notation' in result and (not selected_points)) or any((k in result for k in ('instrumentation', 'tablature', 'rhythm_section', 'repedal', 'techniques'))):
            raise ValueError('METER_TIMELINE_REQUEST_SCOPE_NOT_IMPLEMENTED')
    if views['parent_count'] is not None:
        _integer(views['parent_count'], 0, 1000000, 'view parent count')
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
    if 'composition' not in result and type(result['harmony']) is dict and (result['harmony'].get('policy_id') == EXTENSIONS_POLICY):
        expected = {'lead_sheet': (1, 0, 'melody_harmony'), 'piano_vocal': (2, 1, 'broken_chord_bass')}.get(family)
        if expected is None or result['part_counts'] != [expected[0]] or [0] not in ([[0], [1]] if canonical and family == 'piano_vocal' else [[0]]) or (result['textures'] != [expected[2]]) or (result['register_profiles'] != ['normal']) or (result['page_counts'] != [1]) or (meters != [[4, 4]]) or any((not 4 <= n <= 8 for n in result['measure_counts'])) or (result['rest_plan'] != 'none') or (result['navigation'] != 'none') or spans or result['tie_at_page_boundary'] or indices or (views['page_count'] != 1) or (views['compress_rests'] is not False) or (views['written_policy'] != 'written') or (views['parent_count'] is not None) or (set(views) != set(defaults['views'])) or any((k in result for k in ('notation', 'grammar', 'instrumentation', 'tablature', 'techniques', 'polyphony', 'rhythm_section', 'repedal', 'measure_repeats', 'beat_repeats', 'piano_layout', 'ensemble_interaction'))):
            raise ValueError('HARMONY_EXTENSIONS_REQUEST_SCOPE_NOT_IMPLEMENTED')
    for pages in result['page_counts']:
        for measures in result['measure_counts']:
            for density in result['densities']:
                for meter in meters:
                    from .page_request import planned_length
                    actual_measures = planned_length(family, result, pages, density, measures)
                    intent = build_musical_intent(family, measure_count=actual_measures, page_count=pages, meter=tuple(meter), part_count=result['part_counts'][0], texture=result['textures'][0], concert_fifths=result['concert_fifths'][0], register_profile=result['register_profiles'][0], time_controls=result['time_controls'], navigation=result['navigation'], rest_plan=result['rest_plan'], harmony=result['harmony'], **{'composition': result['composition']} if 'composition' in result else {}, **{'harmony_response': result['harmony_response']} if 'harmony_response' in result else {}, **{'harmony_bass': result['harmony_bass']} if 'harmony_bass' in result else {}, **{'voicing': result['voicing']} if 'voicing' in result else {}, **{'pitch_motion': result['pitch_motion']} if 'pitch_motion' in result else {}, **{'register_plan': result['register_plan']} if 'register_plan' in result else {}, **{'score_variation': result['score_variation']} if 'score_variation' in result else {}, **{'piano_hand_plan': result['piano_hand_plan']} if 'piano_hand_plan' in result else {}, **{'fingering_plan': result['fingering_plan']} if 'fingering_plan' in result else {}, **{'ossia_plan': result['ossia_plan']} if 'ossia_plan' in result else {}, **{'ensemble_context': result['ensemble_context']} if 'ensemble_context' in result else {}, **{'phrase_distribution': result['phrase_distribution']} if 'phrase_distribution' in result else {}, **{'tempo_timeline': result['tempo_timeline']} if 'tempo_timeline' in result else {}, **{'notation': result['notation']} if 'notation' in result else {}, **{'grammar': result['grammar']} if 'grammar' in result else {}, **{'instrumentation': result['instrumentation']} if 'instrumentation' in result else {}, **{'ensemble_interaction': result['ensemble_interaction']} if 'ensemble_interaction' in result else {}, **{'rhythm_section': result['rhythm_section']} if 'rhythm_section' in result else {}, **{}, **{'repedal': result['repedal']} if 'repedal' in result else {}, **{'measure_repeats': result['measure_repeats']} if 'measure_repeats' in result else {}, **{'beat_repeats': result['beat_repeats']} if 'beat_repeats' in result else {}, **{'rhythm_slash': result['rhythm_slash']} if 'rhythm_slash' in result else {}, **{'piano_layout': result['piano_layout']} if 'piano_layout' in result else {}, **{'tablature': result['tablature']} if 'tablature' in result else {}, **{'techniques': result['techniques']} if 'techniques' in result else {}, **{'polyphony': result['polyphony']} if 'polyphony' in result else {}, **{'page_layout': result['page_layout']} if 'page_layout' in result else {})
                    if 'grammar' in result:
                        for fifths in result['concert_fifths']:
                            normalize_grammar(result['grammar'], meter=meter, measure_count=actual_measures, family=family, fifths=fifths, **{'music_context': result} if 'composition' in result and (result['grammar'].get('mode') == 'minor' or 'phrase_distribution' in result or beat_chain) else {})
    result['time_controls'] = intent['time_controls']
    if type(result['harmony']) is dict and result['harmony'].get('policy_id') == EXTENSIONS_POLICY:
        result['harmony'] = deepcopy(intent['harmony'])
    if 'rhythm_section' in result:
        result['rhythm_section'] = intent['rhythm_section']
    if 'repedal' in result:
        result['repedal'] = intent['repedal']
    if 'techniques' in result:
        result['techniques'] = intent['techniques']
    return result


def selected_views(music, local):
    spec = music["views"]
    if spec["parent_count"] is not None and local >= spec["parent_count"]:
        return []
    if 'ensemble_views' in spec:
        from score_data_generator.notation.ensemble_display import normalize_views,view_id
        base=selected_views({**music,'views':{k:v for k,v in spec.items() if k!='ensemble_views'}},local)
        for row in normalize_views(spec['ensemble_views'],music.get('ensemble_context')):
            base.append({'view_id':view_id(row),'kind':'ensemble_display','page_count':spec['page_count'],
                'compress_rests':False,'written_policy':'written','ensemble_display':row,
                **{k:deepcopy(spec[k]) for k in ('page_layout',) if k in spec}})
        return base
    if 'ossia_views' in spec:
        from score_data_generator.notation.ossia import normalize_views,view_id
        base=selected_views({**music,'views':{k:v for k,v in spec.items() if k!='ossia_views'}},local)
        for row in normalize_views(spec['ossia_views'],music.get('ossia_plan')):
            view={'view_id':view_id(row['part_index'],row['display']),'part_index':row['part_index'],
                'page_count':spec['page_count'],'compress_rests':spec['compress_rests'],
                'written_policy':spec['written_policy'],'ossia_display':row['display']}
            for key in ('page_layout','harmony_policy'):
                if key in spec:view[key]=deepcopy(spec[key])
            base.append(view)
        return base
    if 'uncompressed_control_part' in spec or 'repeat_expanded_control_part' in spec or 'cue_overlay' in spec:
        from score_data_generator.notation.part_rhythm import source_views
        return source_views(music,'ensemble_score_bounded')
    selected = [{"view_id": f"part_{index:03d}", "part_index": index,
             "page_count": spec["page_count"], "compress_rests": spec["compress_rests"],
             "written_policy": spec["written_policy"],
             **({"harmony_policy": spec["harmony_policy"]} if "harmony_policy" in spec else {})} for index in spec["part_indices"]] + [
        {"view_id": f"tab_{index:03d}", "part_index": index, "page_count": spec["page_count"], "compress_rests": False,
            "written_policy": "written", "notation_representation": "tablature"} for index in spec.get("tab_part_indices", [])] + ([
        {"view_id": "compact_satb", "kind": "compact_satb", "page_count": spec["page_count"],
        "compress_rests": False, "written_policy": "written"}] if spec.get("compact_satb") else [])
    if "page_layout" in spec:
        for view in selected:
            view["page_layout"] = deepcopy(spec["page_layout"])
    if "bundle_policy" in spec:
        for view in selected:
            view["bundle_policy"] = deepcopy(spec["bundle_policy"])
    from score_data_generator.notation.view_page_components import apply_views
    return apply_views(music, selected)
