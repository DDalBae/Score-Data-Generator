"""Independent request and physical-allocation bindings for bounded documents.

Composable predecessors use their existing portable replay. The two historical
noncomposable document families have a closed, single-source request replay;
this module never calls a planner, composer, renderer or native engine.
"""
from copy import deepcopy
from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.contracts.component_seeds import ComponentSeedTree
from .contract import require, canonical_digest, digest, portable_text

POLICY='bounded-document-context-v1'
AUTHORITY='bounded-document-source-authority-v1'
MAX_BYTES=64*1024*1024

def selected(plan):
    from score_data_generator.notation.document_context import POLICIES
    return plan.get('algorithms',{}).get('planning') in POLICIES

def _seed(root,name):
    return ComponentSeedTree.derive(root,(name,)).seed_for(name)


def _repeat_lead_intent(music, common):
    """Replay the closed one-voice major grammar request without a producer."""
    require(set(music) == set(common) | {'page_layout', 'part_counts', 'textures', 'time_controls', 'rest_plan', 'harmony', 'views', 'grammar', 'measure_repeats'} and music['part_counts'] == [1] and (music['textures'] == ['melody_harmony']) and (music['rest_plan'] == 'none'), 'DOCUMENT_REPEAT_LEAD_REQUEST')
    views = music['views']
    require(type(views) is dict and set(views) == {'part_indices', 'page_count', 'compress_rests', 'written_policy', 'parent_count'} and (views['part_indices'] == []) and (views['page_count'] == 1) and (type(views['compress_rests']) is bool) and (views['written_policy'] == 'written') and (views['parent_count'] is None), 'DOCUMENT_REPEAT_LEAD_VIEWS')
    harmony = music['harmony']
    require(type(harmony) is dict and set(harmony) == {'qualities', 'slash_bass', 'display'} and (type(harmony['slash_bass']) is bool) and (type(harmony['display']) is bool) and (type(harmony['qualities']) is list) and harmony['qualities'] and all((type(q) is str for q in harmony['qualities'])) and (len(set(harmony['qualities'])) == len(harmony['qualities'])) and (set(harmony['qualities']) <= {'major', 'minor', 'dominant7', 'major7', 'minor7', 'diminished', 'sus4'}), 'DOCUMENT_REPEAT_LEAD_HARMONY')
    from .harmony_source_authority import _controls
    _controls(music['time_controls'], 8, 1)
    meter = music['meters'][0]
    groups = [3, 3] if meter == [6, 8] else [1, 1, 1, 1]
    grammar = deepcopy(music['grammar'])
    defaults = {'policy_id': 'planned-tonal-rhythm-v1', 'style': 'naturalistic', 'mode': 'major', 'minor_policy': 'natural', 'meter_display': 'numeric', 'rhythm_targets': [], 'pickup_duration': None, 'midbar_clef': False}
    require(type(grammar) is dict and set(grammar) == set(defaults) | {'beat_groups', 'key_changes'} and all((grammar[k] == v for k, v in defaults.items())) and (grammar['beat_groups'] in (None, groups)), 'DOCUMENT_REPEAT_LEAD_GRAMMAR')
    changes = grammar['key_changes']
    require(type(changes) is list and len(changes) <= 3 and all((type(c) is dict and set(c) == {'measure_index', 'concert_fifths', 'mode', 'minor_policy'} and (type(c['measure_index']) is int) and (2 <= c['measure_index'] <= 8) and (type(c['concert_fifths']) is int) and (-7 <= c['concert_fifths'] <= 7) and (c['mode'] == 'major') and (c['minor_policy'] == 'natural') for c in changes)) and ([c['measure_index'] for c in changes] == sorted({c['measure_index'] for c in changes})), 'DOCUMENT_REPEAT_LEAD_KEY_CHANGES')
    grammar['beat_groups'] = groups
    targets = ['music:phrase_plan', 'topology:staff_groups', 'music:grammar_plan', 'mode:major', 'key_fifths:0', f'meter:{meter[0]}/{meter[1]}', 'meter_display:numeric', 'meter_group:' + '+'.join(map(str, groups)) + f'/{meter[1]}']
    if changes:
        targets.append('state:key_change')
    if harmony['display']:
        targets.append('harmony:timed_symbols')
    targets.extend(('time:' + c['kind'] for c in music['time_controls']))
    if any((c['bpm'] for c in music['time_controls'])):
        targets.append('time:metronome_glyph')
    intent = {'schema_version': 'sdg_musical_intent', 'measure_count': 8, 'page_count': 1, 'meter_count': meter[0], 'meter_unit': meter[1], 'part_count': 1, 'texture': 'melody_harmony', 'concert_fifths': 0, 'register_profile': 'normal', 'navigation': 'none', 'rest_plan': 'none', 'targets': sorted(set(targets)), 'grammar': grammar, **{k: deepcopy(music[k]) for k in ('time_controls', 'harmony', 'page_layout', 'measure_repeats')}}
    from score_data_generator.notation.measure_repeats import check_context
    check_context('lead_sheet', intent)
    return intent


def _guitar_selection(tab,part_id,*,modern=False):
    """Canonical guitar request; actual tuning/pitches are checked by _source."""
    v2 = modern and type(tab) is dict and tab.get('policy_id')=='modern-string-tab-v2'
    require(type(tab) is dict and set(tab)=={'policy_id','parts','chord_diagrams'}|({'techniques'} if 'techniques' in tab else set())|({'bends'} if 'bends' in tab else set())|({'instructions'} if v2 and 'instructions' in tab else set())|({'harmony_chart'} if v2 and 'harmony_chart' in tab else set())
        and tab['policy_id'] in ({'modern-string-tab-v1','modern-string-tab-v2'} if modern else {'modern-string-tab-v1'}) and type(tab['chord_diagrams']) is bool
        and type(tab['parts']) is list and len(tab['parts'])==1,'DOCUMENT_TAB_SELECTION')
    row=tab['parts'][0]
    require(type(row) is dict and set(row)=={'part_id','open_midi','capo_fret','max_fret'} and row['part_id']==part_id
        and type(row['open_midi']) is list and len(row['open_midi'])==6
        and all(type(v) is int and abs(v-default)<=2 for v,default in zip(row['open_midi'],(64,59,55,50,45,40)))
        and all(a>b for a,b in zip(row['open_midi'],row['open_midi'][1:]))
        and type(row['capo_fret']) is int and 0<=row['capo_fret']<=5
        and type(row['max_fret']) is int and 5<=row['max_fret']<=12,'DOCUMENT_TAB_TUNING_SELECTION')
    if 'instructions' in tab:
        from score_data_generator.notation.guitar_instructions import normalize
        require(v2 and tab['instructions']==normalize(tab['instructions']), 'DOCUMENT_TAB_INSTRUCTIONS_SELECTION')
    if 'harmony_chart' in tab:
        from score_data_generator.notation.guitar_chart import normalize
        require(v2 and tab['chord_diagrams'] is False and tab['harmony_chart']==normalize(tab['harmony_chart'])
            and tab['harmony_chart']['part_id']==part_id,'DOCUMENT_GUITAR_CHART_SELECTION')
    selected=tab.get('techniques');adjacent=selected is not None and selected.get('policy_id')=='same-string-legato-v2'
    if selected is not None:
        require(type(selected) is dict and set(selected)==({'policy_id','kinds','from_measures','bend_measures'} if adjacent else {'policy_id','kinds'})
            and selected['policy_id'] in {'same-string-legato-v1','same-string-legato-v2'}
            and type(selected['kinds']) is list and 1<=len(selected['kinds'])<=3
            and all(type(k) is str and k in {'slide','hammer_on','pull_off'} for k in selected['kinds'])
            and len(set(selected['kinds']))==len(selected['kinds']),'DOCUMENT_TAB_TECHNIQUE_SELECTION')
        if adjacent:
            bars=selected['from_measures'];bends=selected['bend_measures']
            require(type(bars) is list and len(bars)==len(selected['kinds'])
                and all(type(m) is int and 1<=m<=7 for m in bars) and bars==sorted(set(bars))
                and all(b>a+1 for a,b in zip(bars,bars[1:]))
                and type(bends) is list and len(bends)<=4 and bends==sorted(set(bends))
                and all(type(m) is int and 1<=m<=8 and all(m not in (a,a+1) for a in bars) for m in bends)
                and bool(bends)==('bends' in tab),'DOCUMENT_TAB_DISJOINT_SELECTION')
    if 'bends' in tab:
        bend=tab['bends']
        if v2 and type(bend) is dict and bend.get('policy_id')=='fretted-tie-chain-bend-v2':
            from score_data_generator.notation.fretted_bends import normalize
            require((selected is None or adjacent) and bend==normalize(bend), 'DOCUMENT_TAB_CHAIN_BEND_SELECTION')
            return
        require((selected is None or adjacent) and type(bend) is dict
            and set(bend)=={'policy_id','kinds','amounts','strings','frets'}
            and bend['policy_id']=='fretted-single-note-bend-v1','DOCUMENT_TAB_BEND_SELECTION')
        for key,choices,kind in [('kinds',{'bend','bend_release'},str),('amounts',{1,2},int),('strings',range(1,7),int),('frets',range(1,13),int)]:
            values=bend[key]
            require(type(values) is list and 1<=len(values)<=6 and all(type(v) is kind and v in choices for v in values)
                and len(set(values))==len(values),'DOCUMENT_TAB_BEND_CHOICES')

def _legacy(plan):
    request = plan.get('generation_request', {})
    require(set(request) == {'schema_version', 'root_seed', 'families', 'fonts', 'capture', 'split', 'budgets', 'product_profile'} and request['schema_version'] == 'sdg_generation_request' and (request['product_profile'] == 'generator_pretraining_full_v1') and (type(request['root_seed']) is int) and (0 <= request['root_seed'] < 2 ** 63) and (plan.get('generation_request_id') == 'generation-request-sha256-' + canonical_digest(request)) and (plan.get('root_seed') == request['root_seed']) and (plan.get('budgets') == request['budgets']) and (plan.get('requested_parents') == 1) and (plan.get('variants') == ['clean']) and (plan.get('repair_sources') == []), 'DOCUMENT_SOURCE_REQUEST')
    groups = request['families']
    require(type(groups) is list and len(groups) == 1 and (set(groups[0]) == {'family', 'count', 'music'}) and (type(groups[0]['count']) is int) and (groups[0]['count'] == 1), 'DOCUMENT_SOURCE_SINGLE_PREDECESSOR')
    family = groups[0]['family']
    music = groups[0]['music']
    root = request['root_seed']
    from score_data_generator.notation.measure_repeats import selected_v2, selected_v3, selected_blocks, normalize_policy, selected_owner
    from score_data_generator.notation.percussion_groove import selected as groove_selected, normalize as normalize_groove
    groove = groove_selected(music.get('percussion'))
    repeated = selected_blocks(music.get('measure_repeats'))
    band = 'rhythm_section' in music
    if band:
        from .band_document import request_frame
        font = request_frame(plan, request, family)
    else:
        require(family in ({'drumset', 'lead_sheet'} if repeated else {'drumset', 'ensemble_score_bounded'})
                and plan.get('families') == [family]
                and request['fonts'] == {'ids': ['bravura'], 'mode': 'one', 'paired_count': 0}
                and plan.get('font_mode') == 'one', 'DOCUMENT_SOURCE_FRAME')
        font = 'bravura'
    common = {'densities': ['medium'], 'register_profiles': ['normal'], 'concert_fifths': [0], 'meters': [[4, 4]], 'measure_counts': [8], 'page_counts': [1], 'navigation': 'none', 'continuity_policy': 'all_selected_pages', 'continuity_spans': [], 'tie_at_page_boundary': False}
    if band:
        from .band_document import request_axes
        common.update(request_axes(music, root))
    if repeated:
        require(music.get('meters') in ([[4, 4]], [[6, 8]]) and music['measure_repeats'] == normalize_policy(music['measure_repeats'], 8) and (groove and selected_v3(music['measure_repeats']) or (not groove and selected_owner(music['measure_repeats']) == ('part_1', 'voice_1_1'))), 'DOCUMENT_REPEAT_SELECTION')
        common['meters'] = music['meters']
    require(all((music.get(k) == v for k, v in common.items())), 'DOCUMENT_SOURCE_AXES')
    from .page_policy import validate_page_policy
    validate_page_policy(music['page_layout'])
    if family == 'drumset':
        require(set(music) == set(common) | {'page_layout', 'percussion', 'targets', 'texture', 'measures_per_system'} | ({'measure_repeats'} if repeated else set()) | ({'time_controls'} if groove else set()) | ({'score_variation'} if 'score_variation' in music else set()) and music['targets'] == [] and music['texture'] == 'mixed', 'DOCUMENT_DRUM_REQUEST')
        pattern = music['percussion']
        require(groove and normalize_groove(pattern) == pattern or (not groove and type(pattern) is dict and (set(pattern) == {'policy_id', 'sticking', 'measured_roll', 'toms'} | ({'grace_plan'} if 'grace_plan' in pattern else set()) | ({'technique_plan'} if 'technique_plan' in pattern else set())) and (pattern['policy_id'] == 'metered-drum-patterns-v1') and all((type(pattern[k]) is bool for k in ('sticking', 'measured_roll', 'toms')))), 'DOCUMENT_DRUM_PATTERN')
        if repeated and (not groove):
            require(not pattern['sticking'] and (not pattern['measured_roll']) and ('grace_plan' not in pattern), 'DOCUMENT_REPEAT_DRUM_PATTERN')
        if 'grace_plan' in pattern:
            from score_data_generator.notation.percussion_grace import normalize
            require(normalize(pattern['grace_plan']) == pattern['grace_plan'], 'DOCUMENT_DRUM_GRACE')
        if 'technique_plan' in pattern:
            from score_data_generator.notation.percussion_techniques import normalize
            require(normalize(pattern['technique_plan']) == pattern['technique_plan'], 'DOCUMENT_DRUM_TECHNIQUE')
        from score_data_generator.notation.percussion_registry import KIT, METERED_KIT_MAP_ID
        targets = ['sound:unpitched', 'clef:percussion', 'relation:beam', 'articulation:accent', 'staff:five_line', 'rhythm:simultaneous_hits', 'notehead:x', 'notehead:normal', 'articulation:percussion_open', 'articulation:percussion_closed', *('hit:' + k for k in KIT)]
        if pattern['toms']:
            targets.append('hit:tom')
        if pattern['sticking']:
            targets.extend(['sticking:R', 'sticking:L'])
        if pattern['measured_roll']:
            targets.append('tremolo_single:measured')
        intent = {'schema_version': 'omr-percussion-intent-v2', 'kit_map_id': METERED_KIT_MAP_ID, 'measure_count': 8, 'meter_count': 4, 'meter_unit': 4, 'targets': sorted(set(targets)), 'pattern_policy': deepcopy(pattern), 'page_layout': deepcopy(music['page_layout'])}
        views = []
        if repeated:
            intent.update(meter_count=music['meters'][0][0], meter_unit=music['meters'][0][1], measure_repeats=deepcopy(music['measure_repeats']))
        if groove:
            require((repeated or 'score_variation' in music) and len(music['time_controls']) == 1, 'DOCUMENT_GROOVE_TIME')
            intent['time_controls'] = deepcopy(music['time_controls'])
        if 'score_variation' in music:
            from score_data_generator.notation.score_variation import expand_music
            require(groove and expand_music(music, family, canonical=True) == music, 'SCORE_VARIATION_KIT_REQUEST_COMPONENTS')
            intent['score_variation'] = deepcopy(music['score_variation'])
    elif band:
        from .band_document import request_intent
        intent, views = request_intent(music, common)
    elif repeated:
        intent = _repeat_lead_intent(music, common)
        views = []
    else:
        require(set(music) == set(common) | {'page_layout', 'part_counts', 'textures', 'time_controls', 'rest_plan', 'harmony', 'instrumentation', 'tablature', 'views'} and music['part_counts'] == [1] and (music['textures'] == ['roles']) and (music['time_controls'] == []) and (music['rest_plan'] == 'none'), 'DOCUMENT_GUITAR_REQUEST')
        from .instrumentation import validate_declaration
        instruments = music['instrumentation']
        validate_declaration(instruments)
        require(len(instruments['parts']) == 1 and instruments['parts'][0]['instrument_id'] == 'guitar', 'DOCUMENT_GUITAR_COMPONENTS')
        _guitar_selection(music['tablature'], instruments['parts'][0]['part_id'])
        harmony = music['harmony']
        require(set(harmony) == {'qualities', 'slash_bass', 'display'} and harmony['display'] is False and (type(harmony['slash_bass']) is bool) and (type(harmony['qualities']) is list) and harmony['qualities'] and (len(set(harmony['qualities'])) == len(harmony['qualities'])) and (set(harmony['qualities']) <= {'major', 'minor', 'dominant7', 'major7', 'minor7', 'diminished', 'sus4'}), 'DOCUMENT_GUITAR_HARMONY')
        choice = music['views']
        validate_page_policy(choice['page_layout'])
        require(choice == {'part_indices': [], 'tab_part_indices': [1], 'page_count': 1, 'compress_rests': False, 'written_policy': 'written', 'parent_count': None, 'page_layout': choice['page_layout']}, 'DOCUMENT_GUITAR_VIEW_SELECTION')
        targets = ['music:phrase_plan', 'topology:staff_groups']
        for key, prefix in (('techniques', 'tablature_technique:'), ('bends', 'tablature_bend:')):
            targets.extend((prefix + k for k in music['tablature'].get(key, {}).get('kinds', [])))
        intent = {'schema_version': 'sdg_musical_intent', 'measure_count': 8, 'page_count': 1, 'meter_count': 4, 'meter_unit': 4, 'part_count': 1, 'texture': 'roles', 'concert_fifths': 0, 'register_profile': 'normal', 'time_controls': [], 'navigation': 'none', 'rest_plan': 'none', 'targets': sorted(set(targets)), **{k: deepcopy(music[k]) for k in ('harmony', 'instrumentation', 'tablature', 'page_layout')}}
        views = [{'view_id': 'tab_001', 'part_index': 1, 'page_count': 1, 'compress_rests': False, 'written_policy': 'written', 'notation_representation': 'tablature', 'page_layout': deepcopy(choice['page_layout'])}]
    style_free = deepcopy(request)
    for group in style_free['families']:
        page = group['music']['page_layout']
        view = group['music'].get('views', {}).get('page_layout', {})
        for key in ('text_lanes', 'part_labels'):
            page.pop(key, None)
        view.pop('part_labels', None)
        for key in ('part_label_display', 'tempo_presentation', 'technique_text'):
            page.pop(key, None)
            view.pop(key, None)
        if repeated:
            page.pop('repeat_display', None)
            view.pop('repeat_display', None)
    rid = 'generation-request-sha256-' + canonical_digest(style_free)
    identity = 'composition-' + canonical_digest({'request_id': rid, 'family': family, 'local_index': 0})[:24]
    seed = _seed(root, f'music/{family}/0')
    capture = request['capture']
    split = request['split']
    clean_first = band or (family == 'drumset' and groove)
    if (clean_first and type(capture) is dict
            and capture == {'mode': 'none', 'specs': [], 'children_per_clean': 0, 'matched_ladder_parents': 0}
            and type(capture['children_per_clean']) is int and type(capture['matched_ladder_parents']) is int):
        capture_specs = []
    else:
        require(type(capture) is dict and set(capture) == {'mode', 'profile', 'specs', 'children_per_clean', 'matched_ladder_parents'} and (capture['mode'] == 'explicit_list') and (capture['profile'] == 'single-page-optics-v1') and (capture['children_per_clean'] == 1) and (capture['matched_ladder_parents'] == 0) and (len(capture['specs']) == 1) and (capture['specs'][0]['preset'] == 'flat_page'), 'DOCUMENT_SOURCE_NEUTRAL_CAPTURE')
        capture_specs = [{**capture['specs'][0], 'seed': _seed(root, 'capture/0/flat_page')}]
    require(set(split) == {'validation_per_thousand'} and type(split['validation_per_thousand']) is int and (0 <= split['validation_per_thousand'] <= 1000), 'DOCUMENT_SOURCE_SPLIT')
    expected = {'score_id': identity, 'score_index': 0, 'seed': seed, 'engraving_seed': _seed(root, f'engraving/{family}/0'), 'split': 'validation' if (split['validation_per_thousand'] + 500) // 1000 else 'train', 'family': family, 'complexity': common['densities'][0], 'scenario': 'current_music_document', 'page_count': 1, 'fonts': [font], 'variant_seeds': {k: _seed(seed, k) for k in ('mild_scan', 'smooth_page_warp')}, 'intent': intent, 'continuity': None, 'capture_specs': capture_specs, 'paired_capture_seeds': False, 'score_views': views, 'layout_candidates': [{'candidate_id': c, 'native_options': {}, 'policy_id': 'bounded-final-slur-layout-v3'} for c in ('baseline', 'source_side', 'opposite_side', 'nearest_space')[:request['budgets']['max_layout_attempts']]]}
    require(plan.get('parents') == [expected], 'DOCUMENT_SOURCE_COMPILED_PARENT')
    algorithms = {'planning': 'current-generation-request', 'composition': 'planned-source-owned-phrases', 'continuity': 'actual-printed-document-intervals-v1', 'degradation': 'single-page-optics-v1', 'engraving': 'printable-score-page-v1', 'execution': 'ordered-transactional-run-v1', 'mei': 'musical-score-view-mei-v6', 'notation': 'source-owned-contextual-phrasing-notation', 'readability': 'native-owned-ink-clearance-v2', 'render': 'bounded-smooth-source-fragment-render', 'staff': 'mixed-typed-group-staff-coordinate-v5', 'views': 'bounded-part-projection-v1', 'visual_truth': 'source-view-contour-print-truth'}
    if family == 'drumset' and 'grace_plan' in pattern:
        algorithms['percussion_grace'] = 'unpitched-grace-plan-v1'
    if family == 'drumset' and 'technique_plan' in pattern:
        algorithms['percussion_techniques'] = 'unpitched-technique-plan-v1'
    if repeated:
        from score_data_generator.notation.measure_repeats import V2_ALGORITHM, V3_ALGORITHM
        algorithms['measure_repeats'] = V3_ALGORITHM if groove else V2_ALGORITHM
        if family == 'lead_sheet':
            algorithms['musical_grammar'] = 'planned-tonal-rhythm-v1'
    if groove:
        from score_data_generator.notation.percussion_groove import algorithm_for
        algorithms['percussion_groove'] = algorithm_for((expected['intent'],))
    if clean_first:
        algorithms['score_contract'] = 'sdg-semantic-score-1'
        if not capture_specs:
            algorithms['degradation'] = 'version-dispatched-injective-capture-v5'
        if any(k in music['page_layout'] for k in ('part_label_display', 'tempo_presentation')):
            algorithms['document_presentation'] = 'document-presentation-v1'
    if band:
        algorithms.update(composition='band-rhythm-section-v2', percussion='part-scoped-metered-kit-v1',
            engraving='source-cost-packed-musical-combinations-v1')
        if 'notation' in music:
            algorithms.update(mei='notation-occurrences-mei-v1',render='notation-occurrences-layout-v1',
                visual_truth='notation-occurrences-truth-v1')
    elif family == 'ensemble_score_bounded':
        tab = music['tablature']
        algorithms.update(mei='source-string-fret-modern-tab-mei-v1', render='qualified-native-modern-tab-v1', visual_truth='source-string-fret-tab-truth-v1')
        if tab.get('techniques'):
            adjacent = tab['techniques']['policy_id'] == 'same-string-legato-v2'
            algorithms.update(composition='planned-adjacent-bar-string-phrases-v2' if adjacent else 'planned-full-page-same-string-phrases-v1', render='qualified-native-tab-techniques-v1', visual_truth='source-string-technique-truth-v1', tablature_techniques=tab['techniques']['policy_id'])
        if tab.get('bends'):
            algorithms.update(tablature_bends='fretted-single-note-bend-v1', bend_adapter='source-owned-tab-bend-svg-v1')
    from .state_display import algorithm_version, ALGORITHMS as STATE_ALGORITHMS
    if algorithm_version(plan.get('algorithms')):
        algorithms.update(STATE_ALGORITHMS)
    require(plan.get('algorithms') == algorithms, 'DOCUMENT_SOURCE_ALGORITHMS')

def validate_run_owner(owner,result=None,journal=None):
    plan=owner.get('plan',{}) if type(owner) is dict else {}
    if not selected(plan):return None
    require(set(owner)=={'schema_version','plan'} and owner['schema_version']=='omr_active_run_owner_v1'
        and len(canonical_json_bytes(owner))<=MAX_BYTES,'DOCUMENT_RUN_OWNER')
    portable_text(owner)
    from .print_allocation import validate_run_allocation
    validate_run_allocation(plan)
    predecessor=plan['print_allocation']['predecessor_plan']
    if all('composition' in p for p in predecessor['parents']):
        from .composition_source_authority import _validate_source_plan
        _validate_source_plan(predecessor)
    else:_legacy(predecessor)
    binding=plan.get('execution_binding')
    require(type(binding) is dict and set(binding)=={'algorithms','resource_binding','runtime_identity'}
        and binding['algorithms']==plan['algorithms'] and binding['resource_binding']==plan['resource_binding']
        and type(binding['runtime_identity']) is dict,'DOCUMENT_RUN_BINDING')
    for row in (result,journal):
        if row is not None:require(row.get('plan_id')==plan['plan_id'] and row.get('execution_binding')==binding,'DOCUMENT_RUN_RESULT_BINDING')
    return {p['score_id']:p for p in plan['parents']}

def source_descriptor(raw,ids):
    require(type(raw) is str and len(raw.encode('utf8'))<=MAX_BYTES,'DOCUMENT_OWNER_SIZE')
    return {'policy_id':AUTHORITY,'run_owner_payload_utf8':raw,'selected_parent_ids':list(ids)}

def _origin(identity,ids):
    value=identity.get('document_source_authority')
    require(type(value) is dict and set(value)=={'policy_id','run_owner_payload_utf8','selected_parent_ids'}
        and value['policy_id']==AUTHORITY and value['selected_parent_ids']==ids,'DOCUMENT_ORIGIN_AUTHORITY')
    raw=value['run_owner_payload_utf8']
    require(type(raw) is str and len(raw.encode('utf8'))<=MAX_BYTES
        and digest(raw.encode('utf8'))==identity.get('run_owner_sha256'),'DOCUMENT_ORIGIN_RAW')
    owner=parse_json_strict(raw.encode('utf8'));parents=validate_run_owner(owner);plan=owner['plan']
    require(parents is not None and set(ids)<=parents.keys() and identity.get('plan_id')==plan['plan_id']
        and identity.get('algorithms')==plan['algorithms'] and identity.get('resource_binding')==plan['resource_binding']
        and identity.get('execution_binding_sha256')==canonical_digest(plan['execution_binding']),'DOCUMENT_ORIGIN_BINDING')
    return parents,plan

def validate_origin(identity,parents):
    require(('document_source_authority' in identity)==selected(identity),'DOCUMENT_ORIGIN_PRESENCE')
    if not selected(identity):return
    expected,plan=_origin(identity,[p['parent_id'] for p in parents])
    for p in parents:
        parent=expected[p['parent_id']]
        require(p.get('family')==parent['family'] and p.get('split')==parent['split']
            and p.get('source_page_policy')==parent['print_page_layout']
            and p['source_print_allocation']['predecessor_plan_id']==plan['print_allocation']['predecessor_plan']['plan_id']
            and [v['view_id'] for v in p.get('score_views',[])]==[v['view_id'] for v in parent['score_views']], 'DOCUMENT_ORIGIN_PARENT')
        for actual,planned in zip([p,*p.get('score_views',[])],[parent,*parent['score_views']],strict=True):
            policy=planned.get('print_page_layout',planned.get('page_layout'))
            require(actual.get('source_page_policy')==policy
                and [r['font_id'] for r in actual['renders']]==parent['fonts']
                and all(len(r['page_order'])==planned['page_count'] for r in actual['renders']),'DOCUMENT_ORIGIN_VIEWS')

def validate_sample(identity,parent,source):
    if not selected(identity):return
    descriptor=identity['document_source_authority']
    parents,plan=_origin(identity,descriptor['selected_parent_ids']);p=parents[parent['parent_id']]
    require(source.get('score_id')==source.get('document_id')==p['score_id']
        and source.get('input_plan_id')==plan['plan_id'] and source.get('seed')==p['seed']
        and source.get('family')==p['family'] and source.get('split')==p['split']
        and len(source.get('measures',[]))==p['intent']['measure_count'],'DOCUMENT_SAMPLE_IDENTITY')
    if p['family']=='drumset':
        require(source.get('percussion_grace_plan')==p['intent']['pattern_policy'].get('grace_plan'), 'DOCUMENT_SAMPLE_DRUM_GRACE')
        from .percussion_techniques import validate_requested
        validate_requested(source,p['intent']['pattern_policy'].get('technique_plan'))
    if 'rhythm_section' in p['intent']:
        from .band_document import validate_source
        validate_source(p['intent'], source, p['complexity'])
    elif 'composition' not in p:
        _legacy_source(p['intent'],source)


def _repeat_source(intent,source):
    """Bind actual repeated music, grammar, controls and the declared state order."""
    from fractions import Fraction
    from .measure_repeats import validate_requested_repeats
    from .grammar_plan import validate_grammar_source
    require(source.get('family') in {'lead_sheet','drumset'} and source.get('view_projection') is None,
        'DOCUMENT_REPEAT_SOURCE_SCOPE')
    validate_requested_repeats(source,source,intent['measure_repeats'])
    kit='pattern_policy' in intent
    grammar=intent.get('grammar')
    require((source.get('grammar_plan') is not None)==(grammar is not None), 'DOCUMENT_REPEAT_SOURCE_GRAMMAR')
    if grammar is not None:
        require(source['grammar_plan']['policy']==grammar, 'DOCUMENT_REPEAT_SOURCE_GRAMMAR')
        validate_grammar_source(source)
    require(source['family']==('drumset' if kit else 'lead_sheet')
        and len(source['parts'])==len(source['staves'])==len(source['voices'])==1
        and source['parts'][0]['part_id']=='part_1' and source['staves'][0]['staff_id']=='staff_1'
        and source['voices'][0]['voice_id']=='voice_1_1', 'DOCUMENT_REPEAT_SOURCE_TOPOLOGY')
    meter=(intent['meter_count'],intent['meter_unit'])
    require(all(Fraction(**m['duration'])==Fraction(*meter) and m['kind']=='complete'
        for m in source['measures']), 'DOCUMENT_REPEAT_SOURCE_METER')
    changes=[] if kit else grammar['key_changes']
    expected=[(1,intent.get('concert_fifths',0),'major','natural'),
        *((c['measure_index'],c['concert_fifths'],c['mode'],c['minor_policy']) for c in changes)]
    states=source['state_timeline'];groups=[3,3] if meter==(6,8) else [1,1,1,1]
    require([(s['measure_index'],s['concert_key_fifths'],s['key_mode'],s['minor_policy']) for s in states]==expected
        and all(s['staff_id']=='staff_1' and Fraction(**s['onset'])==0
            and (s['meter_count'],s['meter_unit'])==meter
            and s['beat_groups']==groups and s['meter_display']=='numeric'
            and s['key_fifths']==s['concert_key_fifths']
            and (s['clef_shape'],s['clef_line'])==(('perc',3) if kit else ('G',2))
            and s['transposition_semitones']==s['transposition_diatonic']==0 for s in states),
        'DOCUMENT_REPEAT_SOURCE_STATE_TIMELINE')
    if kit:
        require(source.get('time_controls',[])==[] and source.get('harmonies',[])==[],
            'DOCUMENT_REPEAT_KIT_UNREQUESTED_MUSIC')
        return
    expected_controls=[]
    for number,row in enumerate(intent['time_controls'],1):
        expected_controls.append({'control_id':f"time_{source['score_id']}_{number:03d}",
            **{k:row[k] for k in ('kind','text','placement','scope','beat_unit','beat_dots')},
            'anchor':{'measure_index':row['measure_index'],
                'onset':{'numerator':row['onset'][0],'denominator':row['onset'][1]},
                'part_id':'part_1','staff_id':'staff_1','kind':'musical_time'},
            'metronome_quarter_bpm':row['bpm'],'metronome_bpm':row['bpm'],
            'performance_policy':'NOT_COMPUTED_EXPRESSIVE_TIMING',
            'display_policy':'native_metrend_quarter_glyph_v1'})
    require(source.get('time_controls')==expected_controls, 'DOCUMENT_REPEAT_SOURCE_TIME_CONTROLS')
    require(all(h['display']==intent['harmony']['display'] and h['quality'] in intent['harmony']['qualities']
        and (intent['harmony']['slash_bass'] or h['bass_step'] is None) for h in source['harmonies']),
        'DOCUMENT_REPEAT_SOURCE_HARMONY')


def _legacy_source(intent,source):
    """Bind historical source choices, then reuse their independent validators."""
    from fractions import Fraction
    if intent.get('pattern_policy',{}).get('policy_id')=='phrase-aware-drum-grooves-v1':
        from .percussion_groove import validate_source
        from .measure_repeats import validate_requested_repeats
        from .percussion_graph import validate_grace_source
        validate_source(source,intent['pattern_policy'],intent['time_controls'])
        from .score_variation import validate_requested
        validate_requested(source,source,intent.get('score_variation'))
        validate_requested_repeats(source,source,intent.get('measure_repeats'))
        validate_grace_source(source)
        return
    from score_data_generator.notation.measure_repeats import selected_v2
    if selected_v2(intent.get('measure_repeats')):
        _repeat_source(intent,source)
        if 'pattern_policy' not in intent:
            return
    require(all(Fraction(**m['duration'])==Fraction(intent['meter_count'],intent['meter_unit'])
        for m in source['measures']) and source['state_timeline']
        and all((s['meter_count'],s['meter_unit'])==(intent['meter_count'],intent['meter_unit'])
            and s['concert_key_fifths']==intent.get('concert_fifths',0)
            for s in source['state_timeline']), 'DOCUMENT_SOURCE_METER_KEY')
    if 'pattern_policy' in intent:
        from .percussion_graph import validate_grace_source
        require(source.get('kit_map_id')==intent['kit_map_id'] and source.get('sound_kind')=='unpitched',
            'DOCUMENT_SOURCE_KIT')
        validate_grace_source(source)
        controls=source['notation_controls'];pattern=intent['pattern_policy']
        for key,kind in (('sticking','sticking'),('measured_roll','tremolo_single')):
            require(any(c['kind']==kind for c in controls)==pattern[key],'DOCUMENT_SOURCE_DRUM_SELECTION')
        require(any(n['instrument_id']=='tom' for e in source['events'] for n in e['notes'])==pattern['toms'],
            'DOCUMENT_SOURCE_TOMS')
        return
    require(source.get('instrumentation')==intent['instrumentation']
        and source.get('time_controls')==intent['time_controls'],'DOCUMENT_SOURCE_INSTRUMENTATION')
    from .instrumentation import validate_instrumentation
    validate_instrumentation(source)
    from .tablature_graph import _source
    from .tablature_techniques import validate_source_techniques
    from .tab_bends import validate_source_bends
    _source(source);techniques=validate_source_techniques(source);bends=list(validate_source_bends(source).values())
    tab=source['tablature'];selection=intent['tablature']
    require(tab['policy_id']==selection['policy_id']
        and [{k:s[k] for k in ('part_id','open_midi','capo_fret','max_fret')} for s in tab['setups']]==selection['parts'],
        'DOCUMENT_SOURCE_TUNING')
    events={e['event_id']:e for e in source['events']}
    selected=selection.get('techniques')
    require(bool(techniques)==bool(selected),'DOCUMENT_SOURCE_TECHNIQUES')
    if selected:
        require(all(r['kind'] in selected['kinds'] and r['policy_id']==selected['policy_id'] for r in techniques),
            'DOCUMENT_SOURCE_TECHNIQUE_KIND')
        if selected['policy_id']=='same-string-legato-v2':
            require([events[r['event_ids'][0]]['measure_index'] for r in techniques]==selected['from_measures'],
                'DOCUMENT_SOURCE_TECHNIQUE_BARS')
    chosen=selection.get('bends')
    require(bool(bends)==bool(chosen),'DOCUMENT_SOURCE_BENDS')
    if chosen:
        require(all(r['kind'] in chosen['kinds'] and r['amount_semitones'] in chosen['amounts']
            and r['fret'] in chosen['frets'] and r['string_number'] in chosen['strings'] for r in bends),
            'DOCUMENT_SOURCE_BEND_SELECTION')
        if selected and selected['policy_id']=='same-string-legato-v2':
            require([events[r['event_id']]['measure_index'] for r in bends]==selected['bend_measures'],
                'DOCUMENT_SOURCE_BEND_BARS')
    require(all(h['display']==intent['harmony']['display'] and h['quality'] in intent['harmony']['qualities']
        for h in source['harmonies']),'DOCUMENT_SOURCE_HARMONY')
