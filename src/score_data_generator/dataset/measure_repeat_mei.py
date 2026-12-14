"""Independent repeat display binding to the actual saved renderer input."""
import xml.etree.ElementTree as ET
from fractions import Fraction
from .contract import require
from .measure_repeats import validate_repeat_source, represented_control_ids


def _tag(node):
    return node.tag.rsplit('}', 1)[-1]


def _two_bar_ordinary_source(source, row, token, measure, by_id, parents, ancestor, staff_map, voices):
    """Replay the ordinary voices inside a collapsed native measure container."""
    attr = '{http://www.w3.org/XML/1998/namespace}id'
    numbers = row['target_measure_numbers']
    bars = [next(m for m in source['measures'] if m['number'] == number) for number in numbers]
    events = {e['event_id']: e for e in source['events']}
    local = [e for number in numbers for e in source['events'] if e['measure_index'] == number]
    durations = [m['duration'] for m in bars]
    duration = sum((Fraction(**value) for value in durations), Fraction())
    require(token == {'token_id':row['repeat_id'], 'kind':'measure_repeat',
        'source_measure_ids':[m['measure_id'] for m in bars], 'source_measure_numbers':numbers,
        'source_measure_durations':durations, 'source_event_ids':[e['event_id'] for e in local],
        'staff_ids':[s['staff_id'] for s in source['staves']],
        'duration':{'numerator':duration.numerator,'denominator':duration.denominator}},
        'MEASURE_REPEAT_MEI_TOKEN_SOURCE')
    require([e['event_id'] for e in local if e['voice_id'] in row.get('voice_ids',[row['voice_id']])] == row['target_event_ids'],
        'MEASURE_REPEAT_MEI_TOKEN_SELECTED_EVENTS')
    layers = {}
    for staff in measure:
        if _tag(staff) != 'staff':continue
        for layer in staff:
            if _tag(layer) != 'layer':continue
            key = (staff.get('n'), layer.get('n'))
            require(key not in layers, 'MEASURE_REPEAT_MEI_ORDINARY_LAYER_OWNER')
            layers[key] = layer
    expected_layers = {(str(staff_map[b['display_staff_id']]), str(b['layer_number'])) for b in voices.values()}
    require(set(layers) == expected_layers, 'MEASURE_REPEAT_MEI_ORDINARY_LAYER_OWNER')
    ordinary = set()
    for identity, binding in voices.items():
        layer = layers[str(staff_map[binding['display_staff_id']]), str(binding['layer_number'])]
        require(layer.get(attr) == f"layer_{source['score_id']}_m{numbers[0]:03d}_{identity}",
            'MEASURE_REPEAT_MEI_ORDINARY_LAYER_OWNER')
        if identity == row['voice_id']:
            require(len(layer) in {1,3} and _tag(layer[0]) == 'mRpt2' and layer[0].get(attr) == row['repeat_id'],
                'MEASURE_REPEAT_MEI_SELECTED_LAYER')
            if len(layer) == 3:
                state = next((s for s in source['state_timeline'] if s['staff_id'] == row['staff_id']
                    and s['measure_index'] == numbers[1] + 1 and not Fraction(**s['onset'])),None)
                require(state is not None, 'MEASURE_REPEAT_MEI_SELECTED_COURTESY')
                copied = state['state_id'] + '_courtesy_cancellation'; original = state['state_id'] + '_cancellation'
                def copied_value(node):
                    return (_tag(node),sorted((key,value.replace(copied,original) if key == attr else value)
                        for key,value in node.attrib.items()),(node.text or '').strip(),[copied_value(c) for c in node])
                for suffix, child in zip(('', '_restore'),list(layer)[1:],strict=True):
                    actual = by_id.get(original + suffix)
                    require(_tag(child) == 'keySig' and child.get(attr) == copied + suffix
                        and actual is not None and copied_value(child) == copied_value(actual),
                        'MEASURE_REPEAT_MEI_SELECTED_COURTESY')
            continue
        if identity in row.get('voice_ids',[]):
            require(not len(layer), 'MEASURE_REPEAT_V3_SECONDARY_INK')
            continue
        ordered = []
        for number, bar in zip(numbers, bars, strict=True):
            group = sorted((e for e in local if e['voice_id'] == identity and e['measure_index'] == number),
                key=lambda e:Fraction(**e['onset']))
            cursor = Fraction()
            for event in group:
                require(Fraction(**event['onset']) == cursor, 'MEASURE_REPEAT_MEI_ORDINARY_SOURCE_TIME')
                cursor += Fraction(**event['duration'])
            require(cursor == Fraction(**bar['duration']), 'MEASURE_REPEAT_MEI_ORDINARY_SOURCE_TIME')
            ordered.extend(group)
        ordinary.update(e['event_id'] for e in ordered)
        sequence = [node for node in layer.iter() if _tag(node) in {'note','chord','rest','mRest','space','mSpace','mRpt','mRpt2'}
            and ancestor(node,'chord') is None and ancestor(node,'graceGrp') is None]
        require([node.get(attr) for node in sequence] == [e['event_id'] for e in ordered],
            'MEASURE_REPEAT_MEI_ORDINARY_EVENT_ORDER')
        boundaries = [node for node in layer.iter() if _tag(node) == 'barLine']
        boundary_id = row['repeat_id'] + '_boundary_' + identity
        require(len(boundaries) == 1 and boundaries[0] in list(layer)
            and boundaries[0].attrib == {attr:boundary_id,'form':'single'} and not list(boundaries[0]),
            'MEASURE_REPEAT_MEI_ORDINARY_BOUNDARY')
        traversal = list(layer.iter()); boundary_position = traversal.index(boundaries[0])
        for event, node in zip(ordered, sequence, strict=True):
            require((traversal.index(node) < boundary_position) == (event['measure_index'] == numbers[0])
                and ancestor(node,'measure') is measure
                and node.get('staff', str(staff_map[binding['display_staff_id']])) == str(staff_map[event['display_staff_id']]),
                'MEASURE_REPEAT_MEI_ORDINARY_EVENT_OWNER')
            require(_tag(node) == ('rest' if event['kind'] == 'mrest' else event['kind']),
                'MEASURE_REPEAT_MEI_ORDINARY_EVENT_KIND')
            base, dots = node.get('dur',''), node.get('dots','0')
            require(base in {'1','2','4','8','16','32','64'} and dots in {'0','1','2'},
                'MEASURE_REPEAT_MEI_ORDINARY_DURATION')
            effective = sum((Fraction(1,int(base)*2**n) for n in range(int(dots)+1)),Fraction())
            parent = parents[node]
            while parent is not layer:
                if _tag(parent) == 'tuplet':
                    require(parent.get('num','').isdigit() and parent.get('numbase','').isdigit()
                        and int(parent.get('num')) > 0 and int(parent.get('numbase')) > 0,
                        'MEASURE_REPEAT_MEI_ORDINARY_DURATION')
                    effective *= Fraction(int(parent.get('numbase')),int(parent.get('num')))
                parent = parents[parent]
            require(effective == Fraction(**event['duration']) and (event['kind'] == 'mrest'
                or (int(base),int(dots)) == (event['notated_duration']['base'],event['notated_duration']['dots'])),
                'MEASURE_REPEAT_MEI_ORDINARY_DURATION')
            notes = [leaf for leaf in node.iter() if _tag(leaf) == 'note']
            require([leaf.get(attr) for leaf in notes] == [n['note_id'] for n in event['notes']],
                'MEASURE_REPEAT_MEI_ORDINARY_NOTES')
            for leaf, note in zip(notes,event['notes'],strict=True):
                if note.get('sound_kind') == 'unpitched':
                    staff = next(s for s in source['staves'] if s['staff_id'] == event['display_staff_id'])
                    require(leaf.get('loc') == str(note['display_staff_step'] + staff['line_count'] - 1)
                        and leaf.get('head.shape') == ('x' if note['notehead_kind'] == 'x' else None)
                        and not {'pname','oct','accid.ges'}.intersection(leaf.attrib),
                        'MEASURE_REPEAT_MEI_ORDINARY_NOTE_SOUND')
                else:
                    pitch = note['written_pitch']; alter = leaf.get('accid.ges')
                    if alter is None:
                        alter = next((child.get('accid.ges') for child in leaf if _tag(child) == 'accid'),None)
                    require(leaf.get('pname') == pitch['step'] and leaf.get('oct') == str(pitch['octave'])
                        and alter == {-2:'ff',-1:'f',0:'n',1:'s',2:'ss'}[pitch['alter']],
                        'MEASURE_REPEAT_MEI_ORDINARY_NOTE_SOUND')
    for relation in [*source.get('relations',[]),*source.get('notation_controls',[])]:
        members = relation.get('event_ids',[])
        if not members or members[0] not in ordinary:continue
        identity = relation.get('relation_id',relation.get('control_id')); node = by_id.get(identity)
        require(node is not None and ancestor(node,'measure') is measure,
            'MEASURE_REPEAT_MEI_ORDINARY_RELATION')
        if relation['kind'] not in {'beam','tuplet','articulation','tremolo_single','tremolo_pair'}:
            endpoints = relation.get('note_ids') or members
            require(node.get('startid') == '#' + endpoints[0]
                and (len(members) == 1 or node.get('endid') == '#' + endpoints[-1]),
                'MEASURE_REPEAT_MEI_ORDINARY_RELATION')
    displays = {h['harmony_id']:h for h in source.get('harmony_displays',[])}
    for harmony in source.get('harmonies',[]):
        anchor = harmony['anchor']
        if anchor['measure_index'] not in numbers or not displays.get(harmony['harmony_id'],harmony)['display']:continue
        node = by_id.get(harmony['harmony_id'])
        state = max((s for s in source['state_timeline'] if s['staff_id'] == anchor['staff_id']
            and (s['measure_index'],Fraction(**s['onset'])) <= (anchor['measure_index'],Fraction(**anchor['onset']))),
            key=lambda s:(s['measure_index'],Fraction(**s['onset'])))
        offset = Fraction(**durations[0]) if anchor['measure_index'] == numbers[1] else Fraction()
        require(node is not None and _tag(node) == 'harm' and ancestor(node,'measure') is measure
            and node.get('staff') == str(staff_map[anchor['staff_id']]) and 'tstamp2' not in node.attrib
            and Fraction(node.get('tstamp','0')) == 1 + (offset + Fraction(**anchor['onset'])) * state['meter_unit'],
            'MEASURE_REPEAT_MEI_HARMONY_TIME')


def validate_repeat_mei(source, payload, engraving):
    if source.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2':
        return _validate_beat_repeat_mei(source, payload, engraving)
    feature = source.get('measure_repeats', {})
    if feature.get('policy', {}).get('policy_id') not in {'previous-measure-repeat-v2','previous-measure-repeat-v3'}:
        return None
    validate_repeat_source(source)
    from score_data_generator.notation.repeat_display import displayed_repeats, validate_layout, printed_tokens
    validate_layout(source, engraving)
    require(type(payload) is bytes and 0 < len(payload) <= 8 * 1024**2
        and b'<!DOCTYPE' not in payload.upper() and b'<!ENTITY' not in payload.upper()
        and b'\x00' not in payload, 'MEASURE_REPEAT_MEI_BYTES')
    try:
        root = ET.fromstring(payload.decode('utf8'))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError('MEASURE_REPEAT_MEI_XML') from exc
    attr = '{http://www.w3.org/XML/1998/namespace}id'
    ids = [node.get(attr) for node in root.iter() if node.get(attr)]
    require(len(ids) == len(set(ids)), 'MEASURE_REPEAT_MEI_DUPLICATE_ID')
    by_id = {node.get(attr): node for node in root.iter() if node.get(attr)}
    parents = {child: node for node in root.iter() for child in node}
    def ancestor(node, tag):
        while node in parents:
            node = parents[node]
            if node.tag.rsplit('}', 1)[-1] == tag:return node
        return None
    actual = [node for node in root.iter() if node.tag.rsplit('}', 1)[-1] in {'mRpt', 'mRpt2'}]
    expected = displayed_repeats(source, engraving)
    require([node.get(attr) for node in actual] == [r['repeat_id'] for r in expected], 'MEASURE_REPEAT_MEI_MEMBERSHIP')
    tokens = printed_tokens(source, engraving)
    measures = [node for node in root.iter() if node.tag.rsplit('}', 1)[-1] == 'measure']
    require([(node.get(attr), node.get('n')) for node in measures]
        == [(token['source_measure_ids'][0], str(token['source_measure_numbers'][0])) for token in tokens],
        'MEASURE_REPEAT_MEI_PRINTED_MEASURES')
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    staff_map, voices = staff_numbers(source), voice_bindings(source)
    events = {e['event_id']: e for e in source['events']}
    for row, node in zip(expected, actual, strict=True):
        measure, staff, layer = (ancestor(node, tag) for tag in ('measure', 'staff', 'layer'))
        require(node.tag.rsplit('}', 1)[-1] == ('mRpt2' if row['unit_measures'] == 2 else 'mRpt')
            and measure is not None and measure.get(attr) == row['target_measure_id']
            and staff is not None and staff.get('n') == str(staff_map[row['staff_id']])
            and layer is not None and layer.get('n') == str(voices[row['voice_id']]['layer_number'])
            and set(node.attrib) == {attr} and not list(node), 'MEASURE_REPEAT_MEI_OWNER_OR_UNIT')
        latent = set(row['target_event_ids']) | {n['note_id'] for i in row['target_event_ids'] for n in events[i]['notes']}
        latent.update(represented_control_ids(source, row))
        require(not latent & by_id.keys(), 'MEASURE_REPEAT_MEI_LATENT_INDIVIDUAL')
        if row.get('scope') == 'part' and row['unit_measures'] == 1:
            staff = ancestor(node, 'staff')
            layers = [child for child in staff if _tag(child) == 'layer']
            selected = {str(voices[v]['layer_number']): v for v in row['voice_ids']}
            require(len(layers) == len(selected) and {layer.get('n') for layer in layers} == set(selected),
                'MEASURE_REPEAT_V3_LAYER_MEMBERSHIP')
            for layer in layers:
                identity = selected[layer.get('n')]
                require(layer.get(attr) == f"layer_{source['score_id']}_m{row['target_measure_number']:03d}_{identity}",
                    'MEASURE_REPEAT_V3_LAYER_OWNER')
                if identity != row['voice_id']:
                    require(not len(layer), 'MEASURE_REPEAT_V3_SECONDARY_INK')
        if row['unit_measures'] == 2:
            require(row['target_measure_ids'][1] not in by_id
                and row['repeat_id'] + '_continuation' not in by_id,
                'MEASURE_REPEAT_MEI_TWO_BAR_PRINT_TOKEN')
            token = next(t for t in tokens if t['token_id'] == row['repeat_id'])
            _two_bar_ordinary_source(source,row,token,measure,by_id,parents,ancestor,staff_map,voices)
    suppressed = {i for row in expected for i in row['target_event_ids']}
    for row in feature['repeats']:
        for identity in row['target_event_ids']:
            if identity not in suppressed:
                event = events[identity]
                require(identity in by_id and all(n['note_id'] in by_id for n in event['notes']),
                    'MEASURE_REPEAT_MEI_EXPANDED_EVENT')
    return {'status':'PASSED', 'printed_repeat_ids':[row['repeat_id'] for row in expected],
        'native_glyph_status':'NOT_OBSERVED_BY_MEI_CHECK'}


def _validate_beat_repeat_mei(source, payload, engraving):
    """Read actual beat carriers and ordinary layer time without native imports."""
    from .beat_repeats import validate_repeat_source as validate_beats
    from score_data_generator.notation.beat_repeats import displayed_repeats
    from score_data_generator.notation.repeat_display import validate_layout, printed_tokens
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    validate_beats(source)
    validate_layout(source, engraving)
    require(type(payload) is bytes and 0 < len(payload) <= 8 * 1024**2
        and b'<!DOCTYPE' not in payload.upper() and b'<!ENTITY' not in payload.upper()
        and b'\x00' not in payload, 'BEAT_REPEAT_MEI_BYTES')
    try:
        root = ET.fromstring(payload.decode('utf8'))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError('BEAT_REPEAT_MEI_XML') from exc
    attr = '{http://www.w3.org/XML/1998/namespace}id'
    ids = [node.get(attr) for node in root.iter() if node.get(attr)]
    require(len(ids) == len(set(ids)), 'BEAT_REPEAT_MEI_DUPLICATE_ID')
    by_id = {node.get(attr): node for node in root.iter() if node.get(attr)}
    parents = {child: node for node in root.iter() for child in node}
    def ancestor(node, tag):
        while node in parents:
            node = parents[node]
            if _tag(node) == tag:
                return node
        return None
    expected = list(displayed_repeats(source, engraving))
    actual = [node for node in root.iter() if _tag(node) == 'beatRpt']
    require([node.get(attr) for node in actual] == [row['repeat_id'] for row in expected],
        'BEAT_REPEAT_MEI_MEMBERSHIP')
    measures = [node for node in root.iter() if _tag(node) == 'measure']
    tokens = printed_tokens(source, engraving)
    require([(node.get(attr), node.get('n')) for node in measures]
        == [(token['source_measure_ids'][0], str(token['source_measure_numbers'][0])) for token in tokens],
        'BEAT_REPEAT_MEI_PRINTED_MEASURES')
    staff_map, voices = staff_numbers(source), voice_bindings(source)
    events = {event['event_id']: event for event in source['events']}
    for row, node in zip(expected, actual, strict=True):
        measure, staff, layer = (ancestor(node, tag) for tag in ('measure', 'staff', 'layer'))
        at = row['target_measure_number'], Fraction(**row['target_onset'])
        state = max((state for state in source['state_timeline'] if state['staff_id'] == row['semantic_staff_id']
            and (state['measure_index'], Fraction(**state['onset'])) <= at),
            key=lambda state: (state['measure_index'], Fraction(**state['onset'])))
        beatdef = Fraction(**row['effective_duration']) * state['meter_unit']
        require(measure is not None and measure.get(attr) == row['target_measure_id']
            and staff is not None and staff.get('n') == str(staff_map[row['display_staff_id']])
            and layer is not None and layer.get('n') == str(voices[row['voice_id']]['layer_number'])
            and parents.get(node) is layer and beatdef.denominator == 1 and beatdef > 0
            and node.attrib == {attr:row['repeat_id'], 'beatdef':str(beatdef.numerator), 'slash':'1'}
            and not list(node), 'BEAT_REPEAT_MEI_OWNER_OR_UNIT')
        latent = set(row['target_event_ids']) | {note['note_id'] for identity in row['target_event_ids']
            for note in events[identity]['notes']}
        require(not latent & by_id.keys(), 'BEAT_REPEAT_MEI_LATENT_INDIVIDUAL')
    represented = {identity for row in expected for identity in row['target_event_ids']}
    target_measures = {row['target_measure_number'] for row in source['beat_repeats']['repeats']}
    for number in sorted(target_measures):
        bar = source['measures'][number - 1]
        measure = by_id.get(bar['measure_id'])
        require(measure is not None and _tag(measure) == 'measure', 'BEAT_REPEAT_MEI_TARGET_MEASURE')
        layers = {}
        for staff in measure:
            if _tag(staff) != 'staff':
                continue
            for layer in staff:
                if _tag(layer) != 'layer':
                    continue
                key = staff.get('n'), layer.get('n')
                require(key not in layers, 'BEAT_REPEAT_MEI_LAYER_OWNER')
                layers[key] = layer
        expected_layers = {(str(staff_map[binding['display_staff_id']]), str(binding['layer_number']))
            for binding in voices.values()}
        require(set(layers) == expected_layers, 'BEAT_REPEAT_MEI_LAYER_OWNER')
        for voice_id, binding in voices.items():
            layer = layers[str(staff_map[binding['display_staff_id']]), str(binding['layer_number'])]
            require(layer.get(attr) == f"layer_{source['score_id']}_m{number:03d}_{voice_id}",
                'BEAT_REPEAT_MEI_LAYER_OWNER')
            ordinary = sorted((event for event in source['events'] if event['voice_id'] == voice_id
                and event['measure_index'] == number and event['event_id'] not in represented),
                key=lambda event: Fraction(**event['onset']))
            selected = [row for row in expected if row['voice_id'] == voice_id and row['target_measure_number'] == number]
            entries = [(Fraction(**event['onset']), event['notes'][0]['note_id'] if event['kind'] == 'note'
                else event['event_id'], event) for event in ordinary]
            entries += [(Fraction(**row['target_onset']), row['repeat_id'], row) for row in selected]
            entries.sort(key=lambda entry: entry[0])
            sequence = [node for node in layer.iter() if _tag(node) in {'note','chord','rest','mRest','space','mSpace','beatRpt','mRpt','mRpt2'}
                and ancestor(node, 'chord') is None and ancestor(node, 'graceGrp') is None]
            require([node.get(attr) for node in sequence] == [identity for _, identity, _ in entries],
                'BEAT_REPEAT_MEI_LAYER_ORDER')
            cursor = Fraction()
            for (onset, _, declaration), node in zip(entries, sequence, strict=True):
                require(onset == cursor and ancestor(node, 'measure') is measure
                    and ancestor(node, 'layer') is layer, 'BEAT_REPEAT_MEI_SOURCE_TIME')
                if 'repeat_id' in declaration:
                    cursor += Fraction(**declaration['effective_duration'])
                    continue
                event = declaration
                require(_tag(node) == ('mRest' if event['kind'] == 'mrest' else event['kind']),
                    'BEAT_REPEAT_MEI_ORDINARY_KIND')
                if event['kind'] == 'mrest':
                    require(_tag(node) == 'mRest', 'BEAT_REPEAT_MEI_ORDINARY_KIND')
                    duration = Fraction(**bar['duration'])
                else:
                    base, dots = node.get('dur', ''), node.get('dots', '0')
                    require(base in {'1','2','4','8','16','32','64'} and dots in {'0','1','2'},
                        'BEAT_REPEAT_MEI_ORDINARY_DURATION')
                    duration = sum((Fraction(1, int(base) * 2**n) for n in range(int(dots)+1)), Fraction())
                    parent = parents[node]
                    while parent is not layer:
                        if _tag(parent) == 'tuplet':
                            require(parent.get('num', '').isdigit() and parent.get('numbase', '').isdigit()
                                and int(parent.get('num')) > 0 and int(parent.get('numbase')) > 0,
                                'BEAT_REPEAT_MEI_ORDINARY_DURATION')
                            duration *= Fraction(int(parent.get('numbase')), int(parent.get('num')))
                        parent = parents[parent]
                    require((int(base), int(dots)) == (event['notated_duration']['base'], event['notated_duration']['dots']),
                        'BEAT_REPEAT_MEI_ORDINARY_DURATION')
                require(duration == Fraction(**event['duration'])
                    and node.get('staff', str(staff_map[binding['display_staff_id']])) == str(staff_map[event['display_staff_id']]),
                    'BEAT_REPEAT_MEI_ORDINARY_DURATION_OR_STAFF')
                cursor += duration
                leaves = [leaf for leaf in node.iter() if _tag(leaf) == 'note']
                require([leaf.get(attr) for leaf in leaves] == [note['note_id'] for note in event['notes']],
                    'BEAT_REPEAT_MEI_ORDINARY_NOTES')
                for leaf, note in zip(leaves, event['notes'], strict=True):
                    pitch = note['written_pitch']
                    accidental = leaf.get('accid.ges')
                    if accidental is None:
                        accidental = next((child.get('accid.ges') for child in leaf if _tag(child) == 'accid'), None)
                    require(leaf.get('pname') == pitch['step'] and leaf.get('oct') == str(pitch['octave'])
                        and accidental == {-2:'ff', -1:'f', 0:'n', 1:'s', 2:'ss'}[pitch['alter']],
                        'BEAT_REPEAT_MEI_ORDINARY_PITCH')
            require(cursor == Fraction(**bar['duration']), 'BEAT_REPEAT_MEI_BAR_CLOSURE')
    return {'status':'PASSED', 'printed_repeat_ids':[row['repeat_id'] for row in expected],
        'native_glyph_status':'NOT_OBSERVED_BY_MEI_CHECK'}
