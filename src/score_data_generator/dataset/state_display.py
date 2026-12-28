"""Independent versioned state display, MEI and actual glyph geometry joins."""
from collections import Counter
from fractions import Fraction
from math import isfinite
from statistics import median
from xml.etree import ElementTree as ET

from .contract import require

POLICY = 'changed-axes-state-display-v1'
ALGORITHMS = {'mei': 'changed-axes-state-display-mei-v1',
    'render': 'changed-axes-smooth-fragment-render',
    'visual_truth': 'changed-axes-contour-print-truth'}
BASE_ALGORITHMS = {'mei': 'musical-score-view-mei-v6', 'render': 'bounded-smooth-source-fragment-render',
    'visual_truth': 'source-view-contour-print-truth'}
NS = 'http://www.music-encoding.org/ns/mei'
XML_ID = '{http://www.w3.org/XML/1998/namespace}id'
AXES = {'clef': 'clef', 'keySig': 'key', 'meterSig': 'meter'}
OWNER = ('state_id', 'display_staff_id', 'measure_id', 'measure_number',
    'page_id', 'page_no', 'system_id', 'engraving_system_id', 'native_system_number')


def algorithm_version(algorithms, *, require_current=False):
    require(type(algorithms) is dict, 'STATE_DISPLAY_ALGORITHMS')
    actual = {k: algorithms.get(k) for k in ALGORITHMS}
    changed = any(type(v) is str and v.startswith('changed-axes-') for v in actual.values())
    if changed:
        require(actual == ALGORITHMS, 'STATE_DISPLAY_ALGORITHM_VERSION')
    elif require_current:
        require(actual == BASE_ALGORITHMS, 'STATE_DISPLAY_ALGORITHM_VERSION')
    return changed


def selected(engraving, *, algorithms=None):
    marker = (engraving or {}).get('state_display')
    require(marker is None or type(marker) is dict and marker == {'policy_id': POLICY}, 'STATE_DISPLAY_POLICY')
    if algorithms is not None:
        require(algorithm_version(algorithms) == (marker is not None), 'STATE_DISPLAY_EFFECTIVE_BINDING')
    return marker is not None


def _position(state):
    onset = state.get('onset', {'numerator': 0, 'denominator': 1})
    return state['measure_index'], Fraction(onset['numerator'], onset['denominator'])


def _meter(state):
    display = state.get('meter_display', 'numeric')
    return (state['meter_count'], state['meter_unit'], display,
        tuple(state.get('beat_groups', ())) if display == 'additive' else ())


def _axes(before, after):
    if before is None:
        return {'clef', 'key', 'meter'}
    return {axis for axis, changed in (
        ('clef', (before['clef_shape'], before['clef_line']) != (after['clef_shape'], after['clef_line'])),
        ('key', before['key_fifths'] != after['key_fifths']), ('meter', _meter(before) != _meter(after))) if changed}


def _states(source):
    rows = source.get('state_timeline')
    require(type(rows) is list and rows and all(type(r) is dict for r in rows)
        and len({r.get('state_id') for r in rows}) == len(rows), 'STATE_DISPLAY_SOURCE_STATES')
    staves = {s['staff_id']: s for s in source['staves']}
    require(all(r.get('staff_id') in staves and type(r.get('state_id')) is str for r in rows),
        'STATE_DISPLAY_SOURCE_STAFF')
    if (source.get('view_projection') or {}).get('kind') == 'compact_satb':
        # Keep all four semantic owners; the explicit projection authorizes
        # only two printed state lanes, with their own local staff numbers.
        from .compact_satb import validate_compact_source
        from score_data_generator.notation.score_display import display_staves
        validate_compact_source(source)
        staves = {s['staff_id']: s for s in display_staves(source)}
    ordered, prior = {}, {}
    for identity in staves:
        local = sorted((r for r in rows if r['staff_id'] == identity), key=_position)
        require(local and _position(local[0]) == (1, 0)
            and len({_position(r) for r in local}) == len(local), 'STATE_DISPLAY_SOURCE_STATE_POSITIONS')
        ordered[identity] = local
        for index, state in enumerate(local):
            prior[state['state_id']] = local[index-1] if index else None
    return staves, ordered, prior


def _key(fifths):
    return str(abs(fifths)) + ('s' if fifths > 0 else 'f') if fifths else '0'


def _meter_attributes(state):
    count, unit, display, groups = _meter(state)
    result = {'meter.count': '+'.join(map(str, groups)) if display == 'additive' else str(count),
        'meter.unit': str(unit)}
    if display in {'common', 'cut'}:
        result['meter.sym'] = display
    return result


def _cancellation_pair(semantic, measures, staff, state, before, *, courtesy=False, printed_numbers=None):
    """Inspect two actual MEI carriers at one boundary, without a producer."""
    tag = lambda name: '{'+NS+'}'+name
    number = state['measure_index'] - int(courtesy)
    if printed_numbers is not None:
        number = printed_numbers[number]
    projection = semantic.get('view_projection') or {}
    bindings = projection.get('voice_bindings') if projection.get('kind') == 'compact_satb' else [
        {'voice_id':v['voice_id'],'display_staff_id':v['semantic_staff_id'],'layer_number':v['number']}
        for v in semantic['voices']]
    voices = sorted((v for v in bindings if v['display_staff_id'] == staff['staff_id']),key=lambda v:v['layer_number'])
    require(voices and number in measures, 'STATE_DISPLAY_MEI_PAIR_VOICE')
    staff_nodes = [n for n in measures[number] if n.tag == tag('staff') and n.get('n') == str(staff['number'])]
    require(len(staff_nodes) == 1, 'STATE_DISPLAY_MEI_PAIR_STAFF')
    layer_id = f"layer_{semantic['score_id']}_m{number:03d}_{voices[0]['voice_id']}"
    layers = [n for n in staff_nodes[0] if n.tag == tag('layer')
        and n.get('n') == str(voices[0]['layer_number']) and n.get(XML_ID) == layer_id]
    require(len(layers) == 1, 'STATE_DISPLAY_MEI_PAIR_LAYER')
    pair = list(layers[0])[-2:] if courtesy else list(layers[0])[:2]
    identity = state['state_id'] + ('_courtesy_cancellation' if courtesy else '_cancellation')
    if (courtesy and semantic.get('navigation', {}).get('policy_id') == 'bounded-score-navigation-v3'
            and 'clef' in _axes(before, state)):
        carrier = list(layers[0])[-3] if len(list(layers[0])) >= 3 else None
        require(carrier is not None and carrier.tag == tag('clef') and carrier.attrib == {
            XML_ID: state['state_id'] + '_courtesy_key_clef', 'shape': state['clef_shape'],
            'line': str(state['clef_line']), 'visible': 'false', 'type': 'courtesy-key-context',
            'corresp': '#' + state['state_id']} and not list(carrier), 'STATE_DISPLAY_COURTESY_CLEF_CONTEXT')
    require(len(pair) == 2 and all(n.tag == tag('keySig') for n in pair)
        and pair[0].attrib == {XML_ID:identity}
        and pair[1].attrib == {XML_ID:identity+'_restore','sig':_key(state['key_fifths']),
            'mode':state['key_mode'],'visible':'true' if state['key_fifths'] else 'false'}
        and not list(pair[1]), 'STATE_DISPLAY_MEI_PAIR_ORDER')
    windows = {('G',1):(31,33),('G',2):(31,33),('G',3):(28,28),('G',4):(26,28),('G',5):(24,26),
        ('C',1):(28,28),('C',2):(26,28),('C',3):(24,26),('C',4):(24,24),('C',5):(21,21),
        ('F',1):(19,19),('F',2):(19,19),('F',3):(21,21),('F',4):(17,19),('F',5):(19,19)}
    key = (state['clef_shape'],state['clef_line'])
    require(key in windows, 'STATE_DISPLAY_MEI_PAIR_CLEF')
    lower = windows[key][int(before['key_fifths'] > 0)]
    steps = _cancellations(before['key_fifths'],state['key_fifths'])
    accidentals = list(pair[0])
    require(len(accidentals) == len(steps) and steps, 'STATE_DISPLAY_MEI_PAIR_COUNT')
    for node,step in zip(accidentals,steps,strict=True):
        octave = (lower + ('cdefgab'.index(step)-lower)%7)//7
        require(node.tag == tag('keyAccid') and node.attrib == {XML_ID:identity+'_'+step,
            'pname':step,'oct':str(octave),'accid':'n'} and not list(node), 'STATE_DISPLAY_MEI_PAIR_PITCH')
    return pair, accidentals


def validate_state_display_mei(semantic, mei_bytes, engraving, *, algorithms=None):
    if not selected(engraving, algorithms=algorithms):
        return None
    require(type(mei_bytes) is bytes and 0 < len(mei_bytes) <= 32*1024*1024
        and b'<!DOCTYPE' not in mei_bytes.upper() and b'<!ENTITY' not in mei_bytes.upper()
        and b'\x00' not in mei_bytes, 'STATE_DISPLAY_MEI_BYTES')
    try:
        mei_bytes.decode('utf8')
        root = ET.fromstring(mei_bytes)
    except (ValueError, UnicodeError, ET.ParseError) as exc:
        raise ValueError('DATASET_STATE_DISPLAY_MEI_XML') from exc
    tag = lambda name: '{' + NS + '}' + name
    nodes = list(root.iter())
    require(root.tag == tag('mei') and root.get('meiversion') == '5.0'
        and all(type(n.tag) is str and n.tag.startswith('{'+NS+'}') for n in nodes), 'STATE_DISPLAY_MEI_NAMESPACE')
    ids = [n.get(XML_ID) for n in nodes if n.get(XML_ID) is not None]
    require(len(ids) == len(set(ids)) and all(ids), 'STATE_DISPLAY_MEI_IDS')
    scores = list(root.iter(tag('score')))
    require(len(scores) == 1 and scores[0].get(XML_ID) == 'score_'+semantic['score_id'], 'STATE_DISPLAY_MEI_SOURCE')
    if (semantic.get('tablature') or {}).get('view_kind') == 'tablature':
        # Existing independent TAB authority owns its separate staff definition.
        return {'policy_id': POLICY, 'status': 'TAB_EXISTING_DISPLAY_AUTHORITY', 'native_render_status': 'NOT_COMPUTED'}
    score = scores[0]
    staves, ordered, prior = _states(semantic)
    displayed_states = [s for s in semantic['state_timeline'] if s['staff_id'] in staves]
    by_number, numeric = {}, []
    for state in displayed_states:
        if _position(state)[1]:
            continue  # Existing typed in-layer clef authority owns mid-bar clefs.
        changed = _axes(prior[state['state_id']], state)
        before=prior[state['state_id']]
        if semantic.get('ensemble_context') is not None and before is not None and any(
                before[k]!=state[k] for k in ('transposition_semitones','transposition_diatonic')):
            changed=(*changed,'instrument_transposition')
        if changed:
            by_number.setdefault(state['measure_index'], []).append(state)
    numbers = sorted(by_number)
    definitions = list(score.iter(tag('scoreDef')))
    surface_definitions=[n for n in definitions if n.get('type')=='ensemble-display-surface']
    definitions=[n for n in definitions if n not in surface_definitions]
    require(len(definitions) == len(numbers), 'STATE_DISPLAY_MEI_DEFINITION_MEMBERSHIP')
    parents = {child: parent for parent in score.iter() for child in parent}
    measures = {int(m.get('n', '0')): m for m in score.iter(tag('measure'))}
    from score_data_generator.notation.repeat_display import printed_tokens
    tokens = printed_tokens(semantic, engraving)
    printed_numbers={n:t['source_measure_numbers'][0] for t in tokens for n in t['source_measure_numbers']}
    require([(m.get(XML_ID), int(m.get('n', '0'))) for m in score.iter(tag('measure'))]
        == [(t['source_measure_ids'][0], t['source_measure_numbers'][0]) for t in tokens], 'STATE_DISPLAY_MEI_MEASURES')
    ensemble=(semantic.get('view_projection') or {}).get('ensemble_display') is not None
    surface_staff=[];visible={}
    if ensemble:
        from score_data_generator.notation.ensemble_display import system_topology
        visible={m:set(system_topology(semantic,s['measure_numbers'])['staff_ids'])
            for s in engraving['systems'] for m in s['measure_numbers']}
        prior_visible=visible[1];expected_surface=[]
        for system in engraving['systems'][1:]:
            start=system['measure_numbers'][0];current=visible[start]
            changed=[s for s in semantic['staves'] if (s['staff_id'] in prior_visible)!=(s['staff_id'] in current)]
            if changed:expected_surface.append((start,changed,current))
            prior_visible=current
        require(len(surface_definitions)==len(expected_surface),'ENSEMBLE_MEI_SURFACE_DEFINITIONS')
        for definition,(start,changed,current) in zip(surface_definitions,expected_surface,strict=True):
            require(definition.attrib=={XML_ID:f"ensemble_surface_{semantic['score_id']}_{start}",
                'type':'ensemble-display-surface'},'ENSEMBLE_MEI_SURFACE_DEFINITION_AUTHORITY')
            parent=parents.get(definition);siblings=list(parent)
            require(parent is parents.get(measures[start]) and siblings[siblings.index(definition)+1] is measures[start],
                'ENSEMBLE_MEI_SURFACE_DEFINITION_POSITION')
            groups=list(definition)
            require(len(groups)==1 and groups[0].tag==tag('staffGrp') and not groups[0].attrib,
                'ENSEMBLE_MEI_SURFACE_DEFINITION_GROUP')
            actual=list(groups[0]);surface_staff.extend(actual)
            require(len(actual)==len(changed),'ENSEMBLE_MEI_SURFACE_DEFINITION_STAVES')
            for node,staff in zip(actual,changed,strict=True):
                attrs={'n':str(staff['number']),
                    'visible':'true' if staff['staff_id'] in current else 'false'}
                if staff['staff_id'] in current:
                    active=max((s for s in ordered[staff['staff_id']] if _position(s)<=(start,0)),key=_position)
                    attrs.update({'clef.shape':active['clef_shape'],'clef.line':str(active['clef_line'])})
                    if active['clef_shape']!='perc':attrs['key.sig']=_key(active['key_fifths'])
                require(node.tag==tag('staffDef') and node.attrib==attrs and not list(node),
                    'ENSEMBLE_MEI_SURFACE_DEFINITION_VISIBILITY')
    else:require(not surface_definitions,'ENSEMBLE_MEI_UNSELECTED_SURFACE_DEFINITIONS')
    expected_staff, expected_keys, expected_accidentals = [], [], []
    auxiliary_staff=[]
    if semantic.get('ossia_plan') is not None:
        from .ossia_geometry import auxiliary_state_nodes
        auxiliary_staff, auxiliary_keys, _ = auxiliary_state_nodes(semantic,root)
        expected_keys.extend(auxiliary_keys)
    starts = {s['measure_numbers'][0] for s in engraving['systems']}
    for number, definition in zip(numbers, definitions, strict=True):
        rows = by_number[number]
        identity = 'scoredef_'+semantic['score_id'] if number == 1 else f"change_{semantic['score_id']}_{number}"
        attrs = {XML_ID: identity}
        meter_rows = [s for s in rows if 'meter' in _axes(prior[s['state_id']], s)]
        if meter_rows:
            require(len({_meter(s) for s in meter_rows}) == 1, 'STATE_DISPLAY_MEI_METER_AGREEMENT')
            attrs.update(_meter_attributes(meter_rows[0])); numeric.append(number)
        require(definition.attrib == attrs, 'STATE_DISPLAY_MEI_CHANGED_AXES')
        if number == 1:
            require(parents.get(definition) is score, 'STATE_DISPLAY_MEI_POSITION')
        else:
            parent = parents.get(definition)
            require(parent is parents.get(measures[number]), 'STATE_DISPLAY_MEI_POSITION')
            siblings = list(parent)
            following = [n for n in siblings[siblings.index(definition)+1:] if n.tag == tag('measure')]
            require(following and following[0] is measures[number], 'STATE_DISPLAY_MEI_POSITION')
        actual = list(definition.iter(tag('staffDef')))
        expected_staff.extend(actual)
        actual = [n for n in actual if n not in auxiliary_staff]
        require(len(actual) == len(rows), 'STATE_DISPLAY_MEI_STAFF_MEMBERSHIP')
        for node, state in zip(actual, rows, strict=True):
            staff = staves[state['staff_id']]; axes = _axes(prior[state['state_id']], state)
            expected = {XML_ID: state['state_id'], 'n': str(staff['number'])}
            if number == 1:
                expected.update({'lines': str(staff['line_count']), 'clef.shape': state['clef_shape'],
                    'clef.line': str(state['clef_line'])})
                if state['clef_shape'] != 'perc':
                    expected.update({'key.sig': _key(state['key_fifths']),
                        'trans.semi': str(state['transposition_semitones']), 'trans.diat': str(state['transposition_diatonic'])})
                elif staff['line_count'] == 1:
                    expected['ontheline'] = 'true'
                if 'key_mode' in state:
                    expected['key.mode'] = state['key_mode']
            elif 'clef' in axes:
                expected.update({'clef.shape': state['clef_shape'], 'clef.line': str(state['clef_line'])})
            before=prior[state['state_id']]
            if number!=1 and semantic.get('ensemble_context') is not None and before is not None and any(
                    before[k]!=state[k] for k in ('transposition_semitones','transposition_diatonic')):
                expected.update({'trans.semi':str(state['transposition_semitones']),
                    'trans.diat':str(state['transposition_diatonic'])})
            if (semantic.get('view_projection') or {}).get('ensemble_display') is not None:
                expected['optimize']='true'
                expected['visible']='true' if state['staff_id'] in visible[number] else 'false'
            require(node.attrib == expected, 'STATE_DISPLAY_MEI_STAFF_AXES')
            children = list(node)
            if number != 1 and 'key' in axes and state['clef_shape'] != 'perc':
                before = prior[state['state_id']]
                cancelled = _cancellations(before['key_fifths'],state['key_fifths'])
                key_attrs = ({XML_ID:state['state_id']+'_automatic_key_suppressed',
                    'sig':_key(state['key_fifths']),'mode':state['key_mode'],'visible':'false'} if cancelled else
                    {XML_ID:state['state_id']+'_key','sig':_key(state['key_fifths']),
                        'mode':state['key_mode'],'cancelaccid':'before'})
                require(len(children) == 1 and children[0].tag == tag('keySig')
                    and children[0].attrib == key_attrs and not list(children[0]),
                    'STATE_DISPLAY_MEI_KEY_CANCELLATION')
                expected_keys.extend(children)
                if cancelled:
                    for courtesy in ((False,True) if number in starts else (False,)):
                        pair,accidentals = _cancellation_pair(semantic,measures,staff,state,before,
                            courtesy=courtesy,printed_numbers=printed_numbers)
                        expected_keys.extend(pair);expected_accidentals.extend(accidentals)
            else:
                require(not children, 'STATE_DISPLAY_MEI_UNREQUESTED_KEY')
    require([n for n in score.iter(tag('staffDef')) if n not in surface_staff] == expected_staff
        and set(score.iter(tag('keySig'))) == set(expected_keys)
        and set(score.iter(tag('keyAccid'))) == set(expected_accidentals),
        'STATE_DISPLAY_MEI_CARRIER_MEMBERSHIP')
    contexts = [n for n in nodes if n.get('type') == 'courtesy-key-context'
        or n.get(XML_ID, '').endswith('_courtesy_key_clef')]
    expected_contexts = {s['state_id'] + '_courtesy_key_clef' for s in displayed_states
        if semantic.get('navigation', {}).get('policy_id') == 'bounded-score-navigation-v3'
        and s['measure_index'] in starts and prior[s['state_id']] is not None
        and not _position(s)[1] and 'clef' in _axes(prior[s['state_id']], s)
        and _cancellations(prior[s['state_id']]['key_fifths'], s['key_fifths'])}
    require({n.get(XML_ID) for n in contexts} == expected_contexts,
        'STATE_DISPLAY_COURTESY_CLEF_MEMBERSHIP')
    from score_data_generator.notation.metric_segments import selected as segmented
    if segmented(semantic):
        expected_inline=[]
        for state in displayed_states:
            if not _position(state)[1]:continue
            axes=_axes(prior[state['state_id']],state)
            voices=[v['voice_id'] for v in semantic['voices'] if v['semantic_staff_id']==state['staff_id']]
            for voice in voices:
                for axis in ('clef','meter'):
                    if axis not in axes:continue
                    kind='meterSig' if axis=='meter' else 'clef'
                    identity=state['state_id']+'_'+axis+'_'+voice
                    actual=[n for n in nodes if n.get(XML_ID)==identity]
                    attrs=({XML_ID:identity,'count':str(state['meter_count']),'unit':str(state['meter_unit'])}
                        if axis=='meter' else {XML_ID:identity,'shape':state['clef_shape'],'line':str(state['clef_line'])})
                    if voice!=voices[0]:attrs['visible']='false'
                    require(len(actual)==1 and actual[0].tag==tag(kind) and actual[0].attrib==attrs,
                        'METRIC_SEGMENT_MEI_CARRIER')
                    event=next((e for e in semantic['events'] if e['voice_id']==voice and
                        (e['measure_index'],Fraction(**e['onset']))==_position(state)),None)
                    require(event is not None,'METRIC_SEGMENT_MEI_ATTACK')
                    anchor=event['notes'][0]['note_id'] if event['kind']=='note' else event['event_id']
                    event_node=next((n for n in nodes if n.get(XML_ID)==anchor),None)
                    require(event_node is not None and nodes.index(actual[0])<nodes.index(event_node),
                        'METRIC_SEGMENT_MEI_ORDER')
                    container=parents[actual[0]]
                    while container.tag!=tag('layer') and container in parents:container=parents[container]
                    carrier=parents[event_node]
                    while carrier.tag!=tag('layer') and carrier in parents:carrier=parents[carrier]
                    require(container is carrier,'METRIC_SEGMENT_MEI_LAYER')
                    expected_inline.append(actual[0])
        require(set(score.iter(tag('meterSig'))) == {n for n in expected_inline if n.tag==tag('meterSig')},
            'METRIC_SEGMENT_MEI_METER_MEMBERSHIP')
    if (semantic.get('view_projection') or {}).get('ensemble_display') is not None:
        from score_data_generator.notation.ensemble_display import system_topology
        visible = {m: set(system_topology(semantic, system['measure_numbers'])['staff_ids'])
            for system in engraving['systems'] for m in system['measure_numbers']}
        for number, measure in measures.items():
            actual = list(measure.findall(tag('staff')))
            require([n.get('n') for n in actual] == [str(s['number']) for s in semantic['staves']],
                'ENSEMBLE_MEI_STAFF_SURFACE_MEMBERSHIP')
            for node, staff in zip(actual, semantic['staves'], strict=True):
                require(node.get('visible') == (None if staff['staff_id'] in visible[number] else 'false'),
                    'ENSEMBLE_MEI_EXACT_SURFACE_VISIBILITY')
    return {'policy_id': POLICY, 'status': 'STATE_DISPLAY_MEI_VALIDATED',
        'definition_measure_indices': numbers, 'actual_numeric_measure_indices': numeric,
        'native_render_status': 'NOT_COMPUTED'}


def _box(value):
    require(type(value) in (list, tuple) and len(value) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in value)
        and value[0] < value[2] and value[1] < value[3], 'STATE_DISPLAY_ENVELOPE')
    return value


def _union(objects):
    boxes = [_box(o['geometry']['bbox_xyxy']) for o in objects]
    require(boxes, 'STATE_DISPLAY_EMPTY_GLYPH_BLOCK')
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _cancellations(old, new):
    if not old or old * new > 0 and abs(new) >= abs(old):
        return ''
    return ('fcgdaeb' if old > 0 else 'beadgcf')[abs(new) if old*new > 0 else 0:abs(old)]


def _reason(axis, state, before, number, onset, cautionary, system_start, page_start):
    changed = before is not None and _position(state) == (number, onset) and axis in _axes(before, state)
    if cautionary:
        require(changed, 'STATE_DISPLAY_UNCHANGED_COURTESY')
        return 'COURTESY_CHANGE'
    if before is None and number == 1 and onset == 0:
        return 'INITIAL'
    if changed:
        return 'CHANGE'
    require(axis in {'clef', 'key'} and system_start and onset == 0, 'STATE_DISPLAY_EXTRA_AXIS')
    return 'PAGE_RESTATEMENT' if page_start else 'SYSTEM_RESTATEMENT'


def validate_state_display_clean(source, engraving, visual, alignment, staff):
    if not selected(engraving):
        require(not any('display_policy' in r for r in visual.get('notation_states', [])),
            'STATE_DISPLAY_UNSELECTED_RECEIPT')
        return None
    if (source.get('tablature') or {}).get('view_kind') == 'tablature':
        return {'policy_id': POLICY, 'status': 'TAB_EXISTING_DISPLAY_AUTHORITY'}
    require(visual.get('coordinate_space') == 'CLEAN_PX' and visual.get('source') == 'actual_final_svg',
        'STATE_DISPLAY_CLEAN_FRAME')
    staves, ordered, prior = _states(source)
    state_ids = {s['state_id']: s for rows in ordered.values() for s in rows}
    systems = [s for s in engraving['systems'] if s['page_number'] == visual['page_no']]
    require(systems and engraving['score_id'] == source['score_id'] == visual['score_id']
        and visual['page_id'] == f"{source['score_id']}_p{visual['page_no']:03d}", 'STATE_DISPLAY_PAGE_BINDING')
    local = {n for s in systems for n in s['measure_numbers']}
    from score_data_generator.notation.ensemble_display import system_topology,bindings_at
    visible={n:set(system_topology(source,s['measure_numbers'])['staff_ids']) for s in systems for n in s['measure_numbers']}
    measures = {m['number']: m['measure_id'] for m in source['measures']}
    objects = {o['source_shape_number']: o for o in visual['objects']}
    require(len(objects) == len(visual['objects']), 'STATE_DISPLAY_SHAPE_IDENTITIES')
    links = {r['visual_id']: r for r in alignment['links']}
    rows = visual.get('notation_states')
    require(type(rows) is list and all(type(r) is dict for r in rows)
        and len({(r.get('source_svg_id'), r.get('system_id'), r.get('measure_number'),
            r.get('display_staff_id')) for r in rows}) == len(rows), 'STATE_DISPLAY_CARRIER_IDS')
    claimed, actual, gaps = set(), Counter(), []
    cp_class = {'E260': 'accidental_flat', 'E261': 'accidental_natural', 'E262': 'accidental_sharp',
        'E050': 'clef_g', 'E07A': 'clef_g_change', 'E062': 'clef_f', 'E07C': 'clef_f_change',
        'E05C': 'clef_c', 'E07B': 'clef_c_change', 'E069': 'clef_percussion',
        'E08A': 'meter_common', 'E08B': 'meter_cut', 'E08D': 'meter_plus_small',
        **{f'E08{n:X}': 'meter_digit_'+str(n) for n in range(10)}}
    for row in rows:
        require(row.get('display_policy') == POLICY and row.get('kind') in AXES,
            'STATE_DISPLAY_CARRIER_POLICY_AXIS')
        axis = AXES[row['kind']]
        require(row.get('changed_axis') == axis and row.get('state_id') in state_ids,
            'STATE_DISPLAY_CARRIER_STATE')
        state = state_ids[row['state_id']]; before = prior[state['state_id']]
        identity = state['staff_id']; number = row.get('notation_measure_number'); physical = row.get('measure_number')
        require(physical in visible and identity in visible[physical],'STATE_DISPLAY_HIDDEN_STAFF_HAS_INK')
        require(type(row.get('cautionary')) is bool and type(number) is int and physical in local
            and row.get('display_staff_id') == identity and row.get('prior_state_id') == (before['state_id'] if before else None),
            'STATE_DISPLAY_STATE_OWNER')
        cautionary = row['cautionary']
        onset = row.get('onset', {'numerator': 0, 'denominator': 1})
        onset = Fraction(onset['numerator'], onset['denominator'])
        active = max((s for s in ordered[identity] if _position(s) <= (number, onset)), key=_position)
        from score_data_generator.notation.repeat_display import printed_tokens
        printed = printed_tokens(source, engraving)
        next_source = {t['source_measure_numbers'][0]: t['source_measure_numbers'][-1]+1 for t in printed}
        require(active is state and (next_source.get(physical,physical+1) == number if cautionary else physical == number),
            'STATE_DISPLAY_ACTIVE_SOURCE')
        system = next(s for s in systems if physical in s['measure_numbers'])
        ordinal = systems.index(system)+1
        at_start = physical == system['measure_numbers'][0]
        expected_reason = _reason(axis, state, before, number, onset, cautionary, at_start, at_start and ordinal == 1)
        require(row.get('display_reason') == expected_reason and row.get('validation') == 'PASSED'
            and row.get('measure_id') == measures[physical] and row.get('page_id') == visual['page_id']
            and row.get('page_no') == visual['page_no'] and row.get('engraving_system_id') == system['system_id']
            and row.get('native_system_number') == ordinal
            and row.get('system_id') == visual['page_id']+f'.system_{ordinal:03d}', 'STATE_DISPLAY_REASON_OWNER')
        shape_ids = row.get('source_shape_numbers')
        require(type(shape_ids) is list and shape_ids and all(type(n) is int and n in objects for n in shape_ids)
            and shape_ids == sorted(set(shape_ids)) and not claimed.intersection(shape_ids), 'STATE_DISPLAY_GLYPH_MEMBERSHIP')
        owned = [objects[n] for n in shape_ids]
        glyphs = row.get('observed_glyphs')
        require(type(glyphs) is list and len(glyphs) == len(owned) and all(cp in cp_class for cp in glyphs)
            and [o['class_key'] for o in owned] == [cp_class[cp] for cp in glyphs], 'STATE_DISPLAY_ACTUAL_GLYPHS')
        for obj in owned:
            link = links.get(obj['visual_id'])
            require(link is not None and all(obj.get(k) == link.get(k) == row.get(k) for k in OWNER)
                and not obj.get('semantic_event_ids') and not obj.get('tone_ids')
                and link.get('ownership_validation') == 'PASSED' and obj['geometry']['frame'] == 'CLEAN_PX',
                'STATE_DISPLAY_GLYPH_OWNER')
            require(obj.get('state_display_source_carrier_id') == link.get('state_display_source_carrier_id')
                and type(obj.get('state_display_source_carrier_id')) is str,
                'STATE_DISPLAY_NATIVE_CARRIER_OWNER')
        recorded = row.get('source_geometry')
        require(type(recorded) is dict and recorded.get('frame') == 'CLEAN_PX'
            and all(abs(a-b) <= 1e-6 for a,b in zip(_box(recorded.get('bbox_xyxy')), _union(owned))),
            'STATE_DISPLAY_SOURCE_ENVELOPE')
        if axis == 'clef':
            require(all(o['state_display_source_carrier_id'] == row['source_svg_id'] for o in owned),
                'STATE_DISPLAY_NATIVE_CARRIER_MEMBERSHIP')
            require(len(glyphs) == 1 and glyphs[0] in {'G': {'E050','E07A'}, 'F': {'E062','E07C'},
                'C': {'E05C','E07B'}, 'perc': {'E069'}}[state['clef_shape']], 'STATE_DISPLAY_CLEF_GLYPH')
        elif axis == 'meter':
            require(all(o['state_display_source_carrier_id'] == row['source_svg_id'] for o in owned),
                'STATE_DISPLAY_NATIVE_CARRIER_MEMBERSHIP')
            count, unit, display, groups = _meter(state)
            digits = '+'.join(map(str, groups)) if display == 'additive' else str(count)
            expected = ['E08A' if display == 'common' else 'E08B'] if display in {'common','cut'} else [
                'E08D' if c == '+' else f'E08{int(c):X}' for c in digits+str(unit)]
            require(glyphs == expected, 'STATE_DISPLAY_METER_GLYPHS')
        else:
            cancelled = _cancellations(before['key_fifths'], state['key_fifths']) if before and expected_reason in {'CHANGE','COURTESY_CHANGE'} else ''
            expected = ['E261']*len(cancelled) + ['E262' if state['key_fifths'] > 0 else 'E260']*abs(state['key_fifths'])
            require(glyphs == expected and row.get('cancellation_shape_numbers') == shape_ids[:len(cancelled)]
                and row.get('destination_shape_numbers') == shape_ids[len(cancelled):], 'STATE_DISPLAY_KEY_GLYPHS')
            if cancelled:
                base = state['state_id'] + ('_courtesy_cancellation' if cautionary else '_cancellation')
                carriers = [base] + ([base+'_restore'] if state['key_fifths'] else [])
                require(row.get('source_svg_id') == base and row.get('source_svg_ids') == carriers,
                    'STATE_DISPLAY_KEY_NATIVE_CARRIERS')
                for obj,step in zip(owned[:len(cancelled)],cancelled,strict=True):
                    require(obj['state_display_source_carrier_id'] == base
                        and obj.get('source_svg_id') == base+'_'+step, 'STATE_DISPLAY_CANCEL_NATIVE_OWNER')
                require(all(o['state_display_source_carrier_id'] == base+'_restore' for o in owned[len(cancelled):]),
                    'STATE_DISPLAY_RESTORE_NATIVE_OWNER')
            else:
                require(row.get('source_svg_ids', [row['source_svg_id']]) == [row['source_svg_id']]
                    and all(o['state_display_source_carrier_id'] == row['source_svg_id'] for o in owned),
                    'STATE_DISPLAY_KEY_NATIVE_CARRIERS')
            surfaces = [s for s in staff['surfaces'] if s['display_staff_id'] == identity and s['system_id'] == row['system_id']]
            require(len(surfaces) == 1, 'STATE_DISPLAY_STAFF_SURFACE')
            space = median(v for _,v in surfaces[0]['local_spacing_px'])
            require(type(space) in (int,float) and isfinite(space) and space > 0
                and type(row.get('local_staff_space_px')) in (int,float)
                and abs(row['local_staff_space_px']-space) <= 1e-6, 'STATE_DISPLAY_STAFF_SPACE')
            blocks = []
            for name, ids in (('cancellation', shape_ids[:len(cancelled)]), ('destination_key', shape_ids[len(cancelled):])):
                if ids:
                    blocks.append((name, _union([objects[n] for n in ids])))
            meter = [r for r in rows if r.get('kind') == 'meterSig' and r.get('display_staff_id') == identity
                and r.get('measure_number') == physical and r.get('cautionary') == cautionary
                and r.get('onset') == row.get('onset')]
            if meter:
                require(len(meter) == 1, 'STATE_DISPLAY_DUPLICATE_METER')
                blocks.append(('meter', _union([objects[n] for n in meter[0]['source_shape_numbers']])))
            if not cautionary:
                dynamic=bindings_at(source,physical)
                attacks = [e for e in source['events'] if e['measure_index'] == physical and (
                    dynamic[e['voice_id']]['display_staff_id'] if dynamic else e['display_staff_id']) == identity]
                require(attacks, 'STATE_DISPLAY_FOLLOWING_EVENT')
                first_onset = min(Fraction(e['onset']['numerator'],e['onset']['denominator']) for e in attacks)
                event_ids = {e['event_id'] for e in attacks if Fraction(e['onset']['numerator'],e['onset']['denominator']) == first_onset}
                following = [o for o in visual['objects'] if event_ids.intersection(o.get('semantic_event_ids', []))
                    and o.get('display_staff_id') == identity and o.get('measure_number') == physical
                    and (o['class_key'].startswith(('notehead_', 'rest_', 'accidental_'))
                        or o.get('owner_kind') in {'printed_multi_rest','printed_measure_repeat','printed_beat_repeat'})]
                require(following, 'STATE_DISPLAY_FOLLOWING_EVENT_INK')
                blocks.append(('first_event', _union(following)))
            for (left_kind,left),(right_kind,right) in zip(blocks,blocks[1:]):
                gap = right[0]-left[2]
                require(gap+1e-8 >= .5*space, 'STATE_DISPLAY_BLOCK_CLEARANCE')
                gaps.append({'state_id':state['state_id'],'source_svg_id':row['source_svg_id'],
                    'left':left_kind,'right':right_kind,'gap_staff_spaces':gap/space})
        claimed.update(shape_ids)
        actual[identity,number,onset,axis,cautionary] += 1
    require(all(n == 1 for n in actual.values()), 'STATE_DISPLAY_DUPLICATE_AXIS')
    for identity, states in ordered.items():
        for state in states:
            number,onset = _position(state)
            before = prior[state['state_id']]
            if (not onset and before is not None and number-1 in local and identity in visible[number-1]
                    and number in {s['measure_numbers'][0] for s in engraving['systems']}
                    and _cancellations(before['key_fifths'],state['key_fifths'])):
                require(actual[identity,number,onset,'key',True] == 1, 'STATE_DISPLAY_REQUIRED_COURTESY')
            if number not in local or identity not in visible[number]:
                continue
            for axis in _axes(prior[state['state_id']],state):
                if axis == 'key' and state['key_fifths'] == 0 and (prior[state['state_id']] is None or prior[state['state_id']]['key_fifths'] == 0):
                    continue
                require(actual[identity,number,onset,axis,False] == 1, 'STATE_DISPLAY_REQUIRED_AXIS')
        for system in systems:
            number=system['measure_numbers'][0]
            if identity not in visible[number]:continue
            state=max((s for s in states if _position(s) <= (number,0)),key=_position)
            for axis in ('clef', 'key'):
                if axis == 'key' and state['key_fifths'] == 0:
                    continue
                require(actual[identity,number,Fraction(0),axis,False] == 1,'STATE_DISPLAY_REQUIRED_HEADER')
    require({n for n,o in objects.items() if o.get('state_id') is not None} == claimed, 'STATE_DISPLAY_UNCLAIMED_GLYPH')
    from .inline_state import validate_inline_states
    gaps.extend(validate_inline_states(source, visual, staff))
    return {'policy_id': POLICY, 'status': 'STATE_DISPLAY_ACTUAL_GLYPHS_VALIDATED', 'carrier_count':len(rows),
        'shape_count':len(claimed),'clearance':gaps,'geometry_scope':'ACTUAL_CONSERVATIVE_ENVELOPES',
        'exact_ink':'NOT_COMPUTED'}


def validate_capture_carriers(visual, clean, *, engraving=None, transform=None, capture_map=None,
                              prefix='STATE_DISPLAY_CAPTURE'):
    """Exact state identity plus independent transport of selected actual envelopes."""
    before, after = clean.get('notation_states'), visual.get('notation_states')
    if not selected(engraving) or not any('display_policy' in r for r in (before or [])):
        require(before == after, prefix + '_CARRIERS')
        return
    require(type(before) is list and type(after) is list and len(before) == len(after)
        and clean.get('coordinate_space') == 'CLEAN_PX'
        and visual.get('coordinate_space') == 'DEGRADED_PX'
        and type(transform) is dict and type(transform.get('transform')) is dict, prefix + '_FRAME')
    from .primitive_transport import PrimitiveTransport
    replay = PrimitiveTransport(transform['transform'], page_map=capture_map)
    for original, captured in zip(before, after):
        require(type(original) is dict and type(captured) is dict
            and original.get('display_policy') == POLICY
            and {k:v for k,v in original.items() if k != 'source_geometry'}
                == {k:v for k,v in captured.items() if k != 'source_geometry'}, prefix + '_CARRIERS')
        replay.validate(original.get('source_geometry'), captured.get('source_geometry'), prefix=prefix + '_ENVELOPE')


def load_state_display(dataset, row, render, semantic, visual, alignment, transform, read_json, *, capture_map=None, engraving=None):
    from .harmony_source_authority import identity_for_parent
    parent=dataset.parents[row['parent_id']]
    algorithms=identity_for_parent(dataset.manifest['source'],parent).get('algorithms',{})
    enabled=selected(engraving,algorithms=algorithms)
    if not enabled:
        require(not any('display_policy' in r for r in visual.get('notation_states',[])), 'STATE_DISPLAY_UNSELECTED_RECEIPT')
        return None
    validate_state_display_mei(semantic,dataset.payload(render['mei']),engraving,algorithms=algorithms)
    clean=dataset.by_id[row['clean_parent_id']]
    cv=read_json(clean['roles']['visual']);cv=cv.get('visual_truth',cv)
    cs=read_json(clean['roles']['staff_truth']);cs=cs.get('staff_truth',cs)
    result=validate_state_display_clean(semantic,engraving,cv,alignment,cs)
    if 'staff_clefs' in engraving.get('page_layout', {}):
        from .register_alignment import validate_clean, validate_capture
        selected_staves = validate_clean(semantic, engraving, cv, cs)
        if transform is not None and selected_staves:
            child = read_json(row['roles']['staff_truth'])
            validate_capture(selected_staves, cs, cv, child.get('staff_truth', child), visual, transform, capture_map)
    if transform is None:
        require(visual.get('notation_states') == cv.get('notation_states'), 'STATE_DISPLAY_CAPTURE_RECEIPTS')
    else:
        validate_capture_carriers(visual, cv, engraving=engraving, transform=transform, capture_map=capture_map)
    if transform is not None and result['status'] != 'TAB_EXISTING_DISPLAY_AUTHORITY':
        from .primitive_transport import PrimitiveTransport
        replay=PrimitiveTransport(transform['transform'],page_map=capture_map)
        claimed={n for r in cv['notation_states'] for n in r['source_shape_numbers']}
        before={o['visual_id']:o for o in cv['objects'] if o.get('source_shape_number') in claimed}
        after={o['visual_id']:o for o in visual['objects'] if o.get('source_shape_number') in claimed}
        require(before.keys() == after.keys(), 'STATE_DISPLAY_CAPTURE_MEMBERSHIP')
        for identity,original in before.items():
            captured=after[identity]
            require(all(captured.get(k) == original.get(k) for k in (*OWNER,'class_key','source_svg_id',
                'source_shape_number','state_display_source_carrier_id','semantic_event_ids','tone_ids','relation_ids')),
                'STATE_DISPLAY_CAPTURE_OWNER')
            replay.validate(original['geometry'],captured['geometry'],prefix='STATE_DISPLAY_CAPTURE')
    return {**result,'clean_parent_id':row['clean_parent_id'],'capture_replay':transform is not None}
