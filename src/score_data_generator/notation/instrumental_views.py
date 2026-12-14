"""Closed instrumental document selection and portable music identity.

No event generation, rendering or resource access. Views are projections of the
one existing declarative source; this owner validates only the opt-in contract.
"""
from copy import deepcopy
import re
from score_data_generator.contracts import canonical_sha256
from .instrument_registry import INSTRUMENTS
from .quartet_source_identity import component_seed, rank
from .register_plan import INSTRUMENTATION as REGISTER_POLICY, bounds as register_bounds

POLICY = 'instrumental-all-parts-v1'
IDENTITY_POLICY = 'instrumental-source-music-identity-v1'
INSTRUMENT_IDS = frozenset(('flute','oboe','clarinet_bb','alto_sax_eb','trumpet_bb','horn_f','violin','viola','cello'))

def require(ok, reason):
    if not ok: raise ValueError('INSTRUMENTAL_BUNDLE_' + reason)

def selected(music):
    return music.get('views',{}).get('bundle_policy',{}).get('policy_id') == POLICY

def instrumentation(value, *, ensemble_context=None, rule_selection=None, guitar_chart=None):
    from .guitar_realization import selected as event_guitar_selected
    if event_guitar_selected(guitar_chart):
        from .instrumentation import STRING_VOICES_POLICY, normalize_declaration
        from .rule_music import instrumental_route
        route = instrumental_route({'score_variation': rule_selection, 'instrumentation': value}, 'ensemble_score_bounded')
        require(route is not None and route.logical_family == 'fretted_guitar'
            and ensemble_context is None and type(value) is dict
            and value.get('policy_id') == STRING_VOICES_POLICY, 'GUITAR_EVENT_CONTEXT')
        canonical = normalize_declaration(value)
        require(canonical == value and len(canonical['parts']) == 1
            and canonical['parts'][0]['voice_count'] == 2
            and guitar_chart['part_id'] == canonical['parts'][0]['part_id'], 'GUITAR_EVENT_TOPOLOGY')
        return canonical['parts']
    from .capability_routing import mixed_selected
    mixed = mixed_selected(rule_selection)
    require(type(value) is dict and set(value)-{'range_profile'}=={'policy_id','preset','parts'}
        and value['policy_id'] in ('declarative-instruments-v1', REGISTER_POLICY)
        and (value['preset']=='custom' or mixed and value['preset']=='chamber_orchestra'), 'INSTRUMENTATION')
    from .instrument_profiles import selected_resource_profile, resource_bounds
    resource_profile = selected_resource_profile(value)
    rows=value['parts']
    from .rule_sampling import selected as rule_selected
    routed = rule_selected(rule_selection)
    require(type(rows) is list and (1 if routed else 2)<=len(rows)<=(8 if mixed else 4) and all(type(r) is dict for r in rows), 'PART_COUNT')
    if routed:
        from .rule_music import instrumental_route
        instrumental_route({'score_variation': rule_selection, 'instrumentation': value}, 'ensemble_score_bounded')
    require((routed or ensemble_context is not None or len({r.get('instrument_id') for r in rows})==len(rows))
        and len({r.get('part_id') for r in rows})==len(rows), 'DUPLICATE_PART_OR_INSTRUMENT')
    if ensemble_context is not None:
        from .ensemble_context import normalize
        normalize(ensemble_context, instrumentation=value)
    fields={'part_id','instrument_id','role','written_range','sounding_range','chromatic_transposition',
        'diatonic_transposition','octave_transposition','staff_type','line_count','voice_count','section'}
    for r in rows:
        require(set(r)==fields and r['instrument_id'] in (INSTRUMENTS if routed else INSTRUMENT_IDS) and type(r['part_id']) is str
            and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,39}',r['part_id'])
            and r['role'] in ({'melody','support','bass','rhythm'} if mixed else {'melody','support','bass'}), 'STATIC_PART')
        _,_,section,bounds,ch,di,octave,_=INSTRUMENTS[r['instrument_id']]
        if value['policy_id'] == REGISTER_POLICY:
            bounds = register_bounds(r['instrument_id'])[:2]
        elif resource_profile:
            resource = resource_bounds(r['instrument_id'], instrumental=True)
            bounds = resource[:2] if resource else None
        unpitched = mixed and r['instrument_id'] == 'snare'
        require(all(type(r[k]) is int for k in ('line_count','voice_count','chromatic_transposition','diatonic_transposition','octave_transposition'))
            and (r['chromatic_transposition'],r['diatonic_transposition'],r['octave_transposition'])==(ch,di,octave)
            and r['section']==section and r['staff_type']==('unpitched' if unpitched else 'standard')
            and (r['line_count'],r['voice_count'])==((1,1) if unpitched else (5,1)), 'STATIC_TOPOLOGY')
        w,s=r['written_range'],r['sounding_range']
        if unpitched:
            require(w is None and s is None and r['role']=='rhythm', 'UNPITCHED_RANGE_OR_ROLE')
            continue
        require(type(w) is list and type(s) is list and len(w)==len(s)==2
            and all(type(n) is int for n in w+s) and bounds[0]<=w[0]<=w[1]<=bounds[1]
            and s==[n+ch+12*octave for n in w], 'STATIC_RANGE')
    return rows

def initial_control(values):
    require(type(values) is list and len(values)==1 and type(values[0]) is dict, 'INITIAL_GLOBAL_TEMPO')
    defaults={'onset':[0,1],'scope':'global','part_id':None,'placement':'above','bpm':None,'beat_unit':4,'beat_dots':0}
    value=values[0]
    require({'kind','text','measure_index'}<=set(value) and set(value)<=set(defaults)|{'kind','text','measure_index'}, 'TIME_FIELDS')
    row={**defaults,**value}
    require(row['kind']=='tempo' and row['scope']=='global' and row['part_id'] is None
        and type(row['measure_index']) is int and row['measure_index']==1
        and row['onset']==[0,1] and all(type(n) is int for n in row['onset'])
        and type(row['text']) is str and re.fullmatch(r'[A-Za-z0-9 .-]{1,40}',row['text'])
        and row['placement']=='above' and type(row['bpm']) is int and 40<=row['bpm']<=200
        and type(row['beat_unit']) is int and row['beat_unit']==4
        and type(row['beat_dots']) is int and row['beat_dots']==0, 'INITIAL_GLOBAL_TEMPO')
    return [row]

def validate_music_selection(music, family):
    rows = instrumentation(music.get('instrumentation'), rule_selection=music.get('score_variation'), guitar_chart=music.get('tablature', {}).get('harmony_chart'))
    n = len(rows)
    views = music['views']
    page = music.get('page_layout', {})
    fields = {'densities', 'register_profiles', 'concert_fifths', 'meters', 'measure_counts', 'page_counts', 'part_counts', 'textures', 'time_controls', 'navigation', 'rest_plan', 'harmony', 'views', 'continuity_spans', 'tie_at_page_boundary', 'continuity_policy', 'instrumentation', 'page_layout'}
    require(set(music) == fields and family == 'ensemble_score_bounded' and selected(music), 'MUSIC_FIELDS')
    require(views['bundle_policy'] == {'policy_id': POLICY} and set(views) - {'page_layout'} == {'bundle_policy', 'part_indices', 'page_count', 'compress_rests', 'written_policy', 'parent_count'} and (type(views['part_indices']) is list) and (views['part_indices'] == list(range(1, n + 1))) and all((type(i) is int for i in views['part_indices'])) and (type(views['page_count']) is int) and (views['page_count'] == 1) and (views['compress_rests'] is False) and (views['written_policy'] == 'written') and (views['parent_count'] is None), 'ALL_ORIGINAL_PARTS')
    closed = {'page_counts': [1], 'part_counts': [n], 'meters': [[4, 4]], 'register_profiles': ['normal'], 'textures': ['roles']}
    require(all((music[k] == v for k, v in closed.items())) and music['navigation'] == 'none' and (music['rest_plan'] in {'none', 'planned'}) and (music['continuity_spans'] == []) and (music['tie_at_page_boundary'] is False) and (music['continuity_policy'] in {'all_selected_pages', 'multi_page_only'}), 'MUSIC_SCOPE')
    for key, allowed in (('measure_counts', set(range(4, 9))), ('concert_fifths', set(range(-2, 3))), ('densities', {'sparse', 'medium', 'dense'})):
        choices = music[key]
        require(type(choices) is list and choices and (len(set(choices)) == len(choices)) and all((type(x) is (str if key == 'densities' else int) and x in allowed for x in choices)), 'MUSIC_AXES')
    require(all((type(x) is int for k in ('page_counts', 'part_counts') for x in music[k])) and all((type(x) is int for x in music['meters'][0])), 'INTEGER_AXES')
    harmony = music['harmony']
    require(type(harmony) is dict and set(harmony) == {'qualities', 'slash_bass', 'display'} and (harmony['display'] is False) and (type(harmony['slash_bass']) is bool) and (type(harmony['qualities']) is list) and harmony['qualities'] and (len(set(harmony['qualities'])) == len(harmony['qualities'])) and all((x in {'major', 'minor', 'dominant7', 'major7', 'minor7', 'diminished', 'sus4'} for x in harmony['qualities'])), 'HARMONY')
    initial_control(music['time_controls'])
    require(page.get('profile') == 'standard' and page.get('length_mode') == 'fixed' and (page.get('page_format') == 'A4_portrait') and ('text_lanes' not in page) and ('page_layout' not in views or views['page_layout'] == page), 'PAGE_SCOPE')
    return {'policy_id': POLICY}

def source_identity(root_seed, family, local_index, density, intent):
    require(type(root_seed) is int and 0<=root_seed<2**63 and family=='ensemble_score_bounded'
        and type(local_index) is int and 0<=local_index<1_000_000 and density in {'sparse','medium','dense'}, 'IDENTITY_INPUT')
    musical=deepcopy(intent)
    for key in ('part_labels','text_lanes','part_label_display','tempo_presentation'):
        musical.get('page_layout',{}).pop(key,None)
    value={'policy_id':IDENTITY_POLICY,'root_seed':root_seed,'family':family,'local_index':local_index,'density':density,'intent':musical}
    key=canonical_sha256(value)
    return 'composition-'+key[:24],component_seed(root_seed,'music/'+key)

def intent_and_views(music, root_seed, count, local):
    validate_music_selection(music, 'ensemble_score_bounded')
    choose = lambda key: music[key][rank(root_seed, count, 'ensemble_score_bounded/' + key, local) % len(music[key])]
    controls = initial_control(music['time_controls'])
    targets = {'topology:staff_groups', 'music:phrase_plan', 'time:tempo', 'time:metronome_glyph'}
    if music['rest_plan'] == 'planned':
        targets.update(('rest:full_measure', 'rest:planned_reentry'))
    intent = {'schema_version': 'sdg_musical_intent', 'measure_count': choose('measure_counts'), 'page_count': 1, 'meter_count': 4, 'meter_unit': 4, 'part_count': len(music['instrumentation']['parts']), 'texture': 'roles', 'concert_fifths': choose('concert_fifths'), 'register_profile': 'normal', 'time_controls': controls, 'navigation': 'none', 'rest_plan': music['rest_plan'], 'harmony': deepcopy(music['harmony']), 'targets': sorted(targets), 'instrumentation': deepcopy(music['instrumentation']), 'page_layout': deepcopy(music['page_layout'])}
    spec = music['views']
    views = [{'view_id': f'part_{i:03d}', 'part_index': i, 'page_count': 1, 'compress_rests': False, 'written_policy': 'written', 'bundle_policy': {'policy_id': POLICY}, **({'page_layout': deepcopy(spec['page_layout'])} if 'page_layout' in spec else {})} for i in spec['part_indices']]
    return (intent, views, choose('densities'))

def validate_manifest_selection(parent, source):
    from .instrument_resources import selected as shared_selected, validate_parts
    if shared_selected(source.get('composition_strategy', {}).get('selection')):
        from .instrumentation import normalize_declaration
        declaration = normalize_declaration(source.get('instrumentation'))
        require(declaration == source['instrumentation'], 'SHARED_DECLARATION')
        rows = declaration['parts']
        validate_parts(rows)
    else:
        rows=instrumentation(source.get('instrumentation'),ensemble_context=source.get('ensemble_context',{}).get('selection'),rule_selection=source.get('score_variation'), guitar_chart=source.get('tablature',{}).get('harmony_chart',{}).get('policy'))
    ids=[p['part_id'] for p in rows];views=parent.get('score_views');page=parent.get('source_page_policy',{})
    from .ensemble_display import is_view
    require(type(views) is list and all(type(v) is dict for v in views), 'MANIFEST_VIEWS')
    displays=[v for v in views if is_view(v.get('view_id'))]
    originals=[v for v in views if not is_view(v.get('view_id'))]
    strategy=source.get('composition_strategy',{}).get('selection',{})
    current=parent.get('source_view_bundle_policy')=={'policy_id':'instrumental-all-parts-v2'}
    if current:
        from .composition_strategy import INSTRUMENTAL_POLICY
        require(strategy.get('policy_id')==INSTRUMENTAL_POLICY, 'MANIFEST_STRATEGY_POLICY')
    if displays:
        require(current and shared_selected(strategy) and source.get('ensemble_context')
            and 1<=len(displays)<=2 and len({v['view_id'] for v in displays})==len(displays)
            and all(v.get('part_order')==ids for v in displays), 'MANIFEST_ENSEMBLE_VIEWS')
    require((current or parent.get('source_view_bundle_policy')=={'policy_id':POLICY}) and source.get('family')=='ensemble_score_bounded'
        and source.get('view_projection') is None and [p.get('part_id') for p in source.get('parts',())]==ids
        and parent.get('part_order')==ids and type(views) is list and all(type(v) is dict for v in views)
        and views==originals+displays
        and [v.get('view_id') for v in originals]==[f'part_{i:03d}' for i in range(1,len(ids)+1)]
        and [v.get('part_order') for v in originals]==[[p] for p in ids]
        and 'source_ensemble_interaction_request' not in parent and 'ensemble_interaction' not in source
        and page.get('profile')=='standard' and page.get('length_mode')=='fixed' and page.get('page_format')=='A4_portrait', 'MANIFEST_MEMBERSHIP')
    allocation = parent.get('source_print_allocation', {})
    from .document_context import POLICIES as DOCUMENT_POLICIES
    document = allocation.get('policy_id') in DOCUMENT_POLICIES
    for v in (parent, *views):
        expected = 1
        if document:
            from .document_context import DocumentContext
            expected = DocumentContext.from_mapping(v.get('source_page_policy', {}).get('document_context')).page_count
            require(expected == allocation['view_page_counts'][v.get('view_id', 'full_score')], 'DOCUMENT_VIEW_PAGE_COUNT')
        require(v.get('renders') and all(len(r.get('page_order',())) == expected for r in v['renders']), 'SINGLE_PAGE_VIEWS')
