"""Independent donor and target joins for non-performing part cue references.

The full source remains the sole musical event inventory.  This reader rebuilds
the printed references from that source, without composing or projecting it.
"""
from fractions import Fraction
import re

from .contract import canonical_digest, require

POLICY = 'part-cue-overlay-v1'
_STEPS = 'cdefgab'
_TONES = (0, 2, 4, 5, 7, 9, 11)
_ACCIDENTALS = {-2: 'ff', -1: 'f', 0: 'n', 1: 's', 2: 'ss'}


def selected(source):
    projection = source.get('view_projection') or {}
    if 'cue_overlay' not in projection:
        return None
    plan = projection['cue_overlay']
    require(type(plan) is dict and plan.get('policy_id') == POLICY, 'CUE_POLICY')
    return plan


def normalize_selection(value):
    require(type(value) is dict and set(value) == {'policy_id', 'target_part_index', 'cue_scale', 'windows'}
        and value['policy_id'] == POLICY and type(value['target_part_index']) is int
        and 1 <= value['target_part_index'] <= 4
        and type(value['cue_scale']) is float and value['cue_scale'] == .7,
        'CUE_REQUEST_FIELDS')
    rows = value['windows']
    require(type(rows) is list and 1 <= len(rows) <= 2, 'CUE_REQUEST_WINDOWS')
    ids, occupied = set(), set()
    for row in rows:
        require(type(row) is dict and set(row) == {'id', 'donor_part_index', 'donor_voice_index',
            'start_measure', 'end_measure'} and type(row['id']) is str
            and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,31}', row['id']) is not None
            and row['id'] not in ids
            and all(type(row[k]) is int for k in ('donor_part_index', 'donor_voice_index', 'start_measure', 'end_measure'))
            and 1 <= row['donor_part_index'] <= 4 and row['donor_part_index'] != value['target_part_index']
            and 1 <= row['donor_voice_index'] <= 4
            and 1 <= row['start_measure'] <= row['end_measure'] <= 16
            and row['end_measure'] - row['start_measure'] < 4, 'CUE_REQUEST_WINDOW')
        numbers = set(range(row['start_measure'], row['end_measure'] + 1))
        require(not occupied.intersection(numbers), 'CUE_REQUEST_OVERLAP')
        ids.add(row['id']); occupied.update(numbers)
    return {**value, 'windows': sorted(rows, key=lambda r: (r['start_measure'], r['end_measure'], r['id']))}


def _q(value):
    if type(value) is list:
        require(len(value) == 2, 'CUE_SOURCE_RATIONAL')
        value = dict(zip(('numerator', 'denominator'), value, strict=True))
    require(type(value) is dict and set(value) == {'numerator', 'denominator'}
        and all(type(n) is int for n in value.values()) and value['denominator'] > 0,
        'CUE_SOURCE_RATIONAL')
    result = Fraction(value['numerator'], value['denominator'])
    require((result.numerator, result.denominator) == (value['numerator'], value['denominator']),
        'CUE_SOURCE_RATIONAL')
    return result


def _position(row):
    return row['measure_index'], _q(row['onset'])


def _index(rows, key):
    require(type(rows) is list and all(type(r) is dict and type(r.get(key)) is str and r[key] for r in rows),
        'CUE_SOURCE_IDENTITIES')
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), 'CUE_SOURCE_IDENTITIES')
    return result


def _active(source, staff_id, event):
    states = [s for s in source['state_timeline'] if s['staff_id'] == staff_id and _position(s) <= _position(event)]
    require(bool(states), 'CUE_ACTIVE_STATE')
    state = max(states, key=_position)
    require(all(type(state[k]) is int for k in ('transposition_semitones', 'transposition_diatonic', 'key_fifths'))
        and -7 <= state['key_fifths'] <= 7, 'CUE_ACTIVE_STATE')
    return state


def _pitch(value):
    require(type(value) is dict and set(value) == {'step', 'octave', 'alter'}
        and type(value['step']) is str and value['step'] in tuple(_STEPS)
        and type(value['octave']) is int and -1 <= value['octave'] <= 9
        and type(value['alter']) is int and -2 <= value['alter'] <= 2, 'CUE_WRITTEN_PITCH')
    step = _STEPS.index(value['step'])
    midi = 12 * (value['octave'] + 1) + _TONES[step] + value['alter']
    require(0 <= midi <= 127, 'CUE_SOUNDING_RANGE')
    return midi, 7 * value['octave'] + step


def _spell(midi, diatonic):
    octave, index = divmod(diatonic, 7)
    value = {'step': _STEPS[index], 'octave': octave,
        'alter': midi - 12 * (octave + 1) - _TONES[index]}
    _pitch(value)
    require(type(midi) is int and 0 <= midi <= 127, 'CUE_SOUNDING_RANGE')
    return value


def _signature(step, fifths):
    return (1 if step in 'fcgdaeb'[:fifths] else 0) if fifths >= 0 else (-1 if step in 'beadgcf'[:-fifths] else 0)


def expected_overlay(full, selection, view_id):
    """Literal source reconstruction used by the independent portable reader."""
    selection = normalize_selection(selection)
    require(full.get('view_projection') is None and full.get('family') == 'ensemble_score_bounded'
        and 'temporal_domain' not in full and not full.get('grace_groups'), 'CUE_FULL_METRICAL_SOURCE')
    parts = _index(full['parts'], 'part_id'); staves = _index(full['staves'], 'staff_id')
    voices = _index(full['voices'], 'voice_id'); events = _index(full['events'], 'event_id')
    notes = _index([n for e in full['events'] for n in e['notes']], 'note_id')
    relations = _index(full['relations'], 'relation_id')
    measures = full['measures']
    require(2 <= len(parts) <= 4 and not any(full.get(k) for k in ('rhythm_slash', 'measure_repeats', 'beat_repeats'))
        and not any(full.get('navigation', {}).get(k) for k in ('repeats', 'endings', 'marks')),
        'CUE_FULL_METRICAL_SOURCE')
    require(8 <= len(measures) <= 16 and [m['number'] for m in measures] == list(range(1, len(measures) + 1))
        and all(m.get('kind') == 'complete' and _q(m['duration']) > 0 for m in measures), 'CUE_COMPLETE_MEASURES')
    for measure in measures:
        for staff in staves.values():
            state = _active(full, staff['staff_id'], {'measure_index': measure['number'], 'onset': [0, 1]})
            require(type(state['meter_count']) is int and type(state['meter_unit']) is int
                and state['meter_unit'] > 0 and Fraction(state['meter_count'], state['meter_unit']) == _q(measure['duration']),
                'CUE_SHARED_METER')
    target_index = selection['target_part_index']
    require(target_index <= len(parts) and view_id == f'part_{target_index:03d}_cue', 'CUE_VIEW_IDENTITY')
    target = full['parts'][target_index - 1]
    target_staves = [s for s in staves.values() if s['part_id'] == target['part_id']]
    target_voices = [v for v in voices.values() if v['part_id'] == target['part_id']]
    require(len(target_staves) == len(target_voices) == 1 and target_staves[0]['line_count'] == 5,
        'CUE_TARGET_TOPOLOGY')
    target_staff, target_voice = target_staves[0], target_voices[0]
    require(target_voice['semantic_staff_id'] == target_staff['staff_id'], 'CUE_TARGET_TOPOLOGY')
    result = {'policy_id': POLICY, 'role': 'printed_reference', 'cue_scale': selection['cue_scale'],
        'source_score_id': full['score_id'], 'source_semantic_sha256': canonical_digest(full),
        'view_id': view_id, 'selection': selection, 'target_part_id': target['part_id'],
        'target_staff_id': target_staff['staff_id'], 'target_voice_id': target_voice['voice_id'],
        'cue_layer_number': max(v['number'] for v in target_voices) + 1, 'windows': []}
    original_ids = set(events) | set(notes) | set(relations)
    cue_ids = set()
    for request in selection['windows']:
        require(request['donor_part_index'] <= len(parts) and request['end_measure'] <= len(measures),
            'CUE_SOURCE_WINDOW')
        donor = full['parts'][request['donor_part_index'] - 1]
        donor_voices = sorted((v for v in voices.values() if v['part_id'] == donor['part_id']), key=lambda v: (v['number'], v['voice_id']))
        require(request['donor_voice_index'] <= len(donor_voices) and type(donor.get('abbreviation')) is str and donor['abbreviation'].strip(),
            'CUE_DONOR_IDENTITY')
        voice = donor_voices[request['donor_voice_index'] - 1]; donor_staff = staves[voice['semantic_staff_id']]
        require(donor_staff['part_id'] == donor['part_id'] and donor_staff['line_count'] == 5, 'CUE_DONOR_TOPOLOGY')
        numbers = set(range(request['start_measure'], request['end_measure'] + 1))
        local = sorted((e for e in events.values() if e['voice_id'] == voice['voice_id']
            and e['measure_index'] in numbers), key=lambda e: (*_position(e), e['event_id']))
        require(bool(local), 'CUE_DONOR_EVENTS')
        rests = sorted((e for e in full['events'] if e['voice_id'] == target_voice['voice_id'] and e['measure_index'] in numbers),
            key=lambda e: (*_position(e), e['event_id']))
        for number in sorted(numbers):
            cursor = Fraction(0)
            for rest in (e for e in rests if e['measure_index'] == number):
                require(rest['kind'] in {'rest', 'mrest'} and rest['notes'] == [] and _q(rest['onset']) == cursor
                    and _q(rest['duration']) > 0 and rest['display_staff_id'] == target_staff['staff_id'], 'CUE_TARGET_SILENCE')
                cursor += _q(rest['duration'])
            require(cursor == _q(measures[number - 1]['duration']), 'CUE_TARGET_SILENCE')
        local_ids = {e['event_id'] for e in local}
        local_notes = {n['note_id'] for e in local for n in e['notes']}
        owned = []
        for relation in relations.values():
            touched = set(relation['event_ids']) & local_ids
            if relation['kind'] in {'beam', 'tie', 'tuplet'} and touched:
                require(relation['kind'] != 'tuplet' and set(relation['event_ids']) <= local_ids
                    and set(relation['note_ids']) <= local_notes, 'CUE_BOUNDARY_RELATION')
                owned.append(relation)
            if relation['kind'] == 'ottava' and relation.get('staff_id') in {donor_staff['staff_id'], target_staff['staff_id']}:
                involved = [events[i]['measure_index'] for i in relation['event_ids']]
                require(involved and (max(involved) < min(numbers) or min(involved) > max(numbers)), 'CUE_OTTAVA_UNSUPPORTED')
        identity = 'cue_' + full['score_id'] + '_' + request['id']
        event_ids = {e['event_id']: f'{identity}_event_{i:03d}' for i, e in enumerate(local, 1)}
        note_ids = {n['note_id']: event_ids[e['event_id']] for e in local for n in e['notes']}
        relation_ids = {r['relation_id']: f'{identity}_relation_{i:03d}' for i, r in enumerate(owned, 1)}
        fresh_ids = {identity, *event_ids.values(), *relation_ids.values()}
        require(not fresh_ids.intersection(original_ids | cue_ids), 'CUE_PRINTED_IDENTITY_COLLISION')
        cue_ids.update(fresh_ids)
        tied = {r['note_ids'][-1] for r in owned if r['kind'] == 'tie'}
        cache, printed = {}, []
        for number in sorted(numbers):
            cursor = Fraction(0)
            for event in (e for e in local if e['measure_index'] == number):
                duration = event['notated_duration']; kind = event['kind']
                require(kind in {'note', 'rest', 'mrest'} and len(event['notes']) == (1 if kind == 'note' else 0)
                    and event.get('sound_kind', 'pitched') == 'pitched' and not event.get('tuplet_group_id')
                    and event['semantic_staff_id'] == event['display_staff_id'] == donor_staff['staff_id']
                    and type(duration) is dict and set(duration) == {'base', 'dots', 'tuplet_ratio'}
                    and type(duration['base']) is int and duration['base'] in {1, 2, 4, 8, 16, 32, 64}
                    and type(duration['dots']) is int and 0 <= duration['dots'] <= 3 and duration['tuplet_ratio'] is None
                    and _q(event['onset']) == cursor and _q(event['duration']) > 0, 'CUE_MONOPHONIC_DONOR_TIME')
                duration_value = Fraction(2 ** (duration['dots'] + 1) - 1, duration['base'] * 2 ** duration['dots'])
                require(kind == 'mrest' or _q(event['duration']) == duration_value, 'CUE_NOTATED_DURATION')
                cursor += _q(event['duration'])
                donor_state = _active(full, donor_staff['staff_id'], event)
                target_state = _active(full, target_staff['staff_id'], event)
                expected_notes = []
                for note in event['notes']:
                    written_midi, written_diatonic = _pitch(note['written_pitch'])
                    sounding_midi = written_midi + donor_state['transposition_semitones']
                    require(type(note['sounding_midi']) is int and note['sounding_midi'] == sounding_midi,
                        'CUE_DONOR_SOUNDING_PITCH')
                    sounding_diatonic = written_diatonic + donor_state['transposition_diatonic']
                    sounding = _spell(sounding_midi, sounding_diatonic)
                    pitch = _spell(sounding_midi - target_state['transposition_semitones'],
                        sounding_diatonic - target_state['transposition_diatonic'])
                    memory = (number, target_state['key_fifths'], pitch['step'], pitch['octave'])
                    previous = cache.get(memory, _signature(pitch['step'], target_state['key_fifths']))
                    visible = _ACCIDENTALS[pitch['alter']] if note['note_id'] not in tied and previous != pitch['alter'] else None
                    if note['note_id'] not in tied:
                        cache[memory] = pitch['alter']
                    expected_notes.append({'cue_note_id': note_ids[note['note_id']], 'donor_note_id': note['note_id'],
                        'donor_written_pitch': note['written_pitch'], 'sounding_pitch': sounding, 'sounding_midi': sounding_midi,
                        'written_pitch': pitch, 'visible_accidental': visible})
                beam = event.get('beam_group_id')
                require(beam is None or beam in relation_ids, 'CUE_DONOR_BEAM')
                printed.append({'cue_event_id': event_ids[event['event_id']], 'donor_event_id': event['event_id'],
                    'measure_id': measures[number - 1]['measure_id'], 'measure_index': number,
                    'onset': [_q(event['onset']).numerator, _q(event['onset']).denominator],
                    'duration': [_q(event['duration']).numerator, _q(event['duration']).denominator],
                    'notated_duration': duration, 'kind': kind,
                    'donor_state_id': donor_state['state_id'], 'target_state_id': target_state['state_id'],
                    **{'donor_' + k: donor_state[k] for k in ('transposition_semitones', 'transposition_diatonic')},
                    **{'target_' + k: target_state[k] for k in ('transposition_semitones', 'transposition_diatonic')},
                    'cue_beam_id': relation_ids.get(beam), 'notes': expected_notes})
            require(cursor == _q(measures[number - 1]['duration']), 'CUE_DONOR_MEASURE_COVERAGE')
        result['windows'].append({'id': request['id'], 'cue_id': identity, 'donor_part_id': donor['part_id'],
            'donor_staff_id': donor_staff['staff_id'], 'donor_voice_id': voice['voice_id'], 'label': donor['abbreviation'],
            'start_measure': request['start_measure'], 'end_measure': request['end_measure'],
            'target_rest_event_ids': [e['event_id'] for e in rests], 'events': printed,
            'relations': [{'cue_relation_id': relation_ids[r['relation_id']], 'donor_relation_id': r['relation_id'],
                'kind': r['kind'], 'event_ids': [event_ids[i] for i in r['event_ids']],
                'note_ids': [note_ids[i] for i in r['note_ids']], 'beam_levels': r['beam_levels'],
                'breaks': [{'after_event_id': event_ids[b['after_event_id']], 'remaining_levels': b['remaining_levels']}
                    for b in r['breaks']]} for r in owned]})
    return result


def validate_view(source, full_source):
    plan = selected(source)
    if plan is None:
        require(not (source.get('view_projection') or {}).get('view_id', '').endswith('_cue'), 'CUE_MISSING_PLAN')
        return None
    projection = source['view_projection']
    require(plan == expected_overlay(full_source, plan.get('selection'), projection['view_id']),
        'CUE_DONOR_REFERENCE_BINDING')
    require(projection['source_score_id'] == plan['source_score_id'] == source['score_id']
        and projection['source_semantic_sha256'] == plan['source_semantic_sha256']
        and projection['selected_part_ids'] == [plan['target_part_id']]
        and [s['staff_id'] for s in source['staves']] == [plan['target_staff_id']]
        and [v['voice_id'] for v in source['voices']] == [plan['target_voice_id']], 'CUE_TARGET_VIEW_BINDING')
    require(source['measures'] == full_source['measures']
        and source['events'] == [e for e in full_source['events'] if e['voice_id'] == plan['target_voice_id']]
        and source['state_timeline'] == [s for s in full_source['state_timeline'] if s['staff_id'] == plan['target_staff_id']],
        'CUE_ORIGINAL_TARGET_MUSIC_UNCHANGED')
    return plan


def validate_requested(full_source, source, selection):
    plan = validate_view(source, full_source)
    require((selection is not None) == (plan is not None), 'CUE_REQUEST_BINDING')
    if plan is not None:
        require(normalize_selection(selection) == plan['selection'], 'CUE_REQUEST_BINDING')
    return plan


def reference_ids(source):
    plan = selected(source)
    return [] if plan is None else [r['cue_relation_id'] for w in plan['windows'] for r in w['relations']]


def blocked_measures(source):
    plan = selected(source)
    return set() if plan is None else {n for w in plan['windows'] for n in range(w['start_measure'], w['end_measure'] + 1)}


def validate_mei(source, payload):
    """Join literal native reference layers and untouched target chronology."""
    from score_data_generator.notation.page_fit_policy import parse_mei
    tree = parse_mei(payload)
    ns = '{http://www.music-encoding.org/ns/mei}'
    xid = '{http://www.w3.org/XML/1998/namespace}id'
    parents = {child: node for node in tree.iter() for child in node}
    nodes = [node for node in tree.iter() if node.get(xid)]
    by_id = {node.get(xid): node for node in nodes}
    require(len(nodes) == len(by_id), 'CUE_MEI_DUPLICATE_ID')
    marked = {node.get(xid) for node in tree.iter() if node.get('cue') == 'true'
        or node.get('type', '').startswith('part-cue')}
    plan = selected(source)
    if plan is None:
        require(not marked, 'CUE_MEI_UNREQUESTED_REFERENCE')
        return None
    number = str(next(s['number'] for s in source['staves'] if s['staff_id'] == plan['target_staff_id']))
    layer_number = str(plan['cue_layer_number'])
    measures = {m['number']: m for m in source['measures']}

    def ancestor(node, tag):
        while node in parents:
            node = parents[node]
            if node.tag == ns + tag:
                return node
        return None

    def at(node, event, layer):
        measure, staff, actual_layer = (ancestor(node, tag) for tag in ('measure', 'staff', 'layer'))
        require(measure is not None and measure.get(xid) == measures[event['measure_index']]['measure_id']
            and measure.get('n') == str(event['measure_index']) and staff is not None and staff.get('n') == number
            and actual_layer is not None and actual_layer.get('n') == str(layer), 'CUE_MEI_MEASURE_STAFF_LAYER')

    expected_marked = set()
    for window in plan['windows']:
        beam_groups = {r['cue_relation_id']: r for r in window['relations'] if r['kind'] == 'beam'}
        breaks = {b['after_event_id']: b['remaining_levels'] for r in beam_groups.values() for b in r['breaks']}
        for measure_number in range(window['start_measure'], window['end_measure'] + 1):
            identity = f"{window['cue_id']}_m{measure_number:03d}_layer"
            layer = by_id.get(identity)
            require(layer is not None and layer.tag == ns + 'layer'
                and layer.attrib == {xid: identity, 'n': layer_number, 'type': 'part-cue', 'corresp': '#' + window['cue_id']},
                'CUE_MEI_LAYER')
            expected_marked.add(identity)
            events = [e for e in window['events'] if e['measure_index'] == measure_number]
            actual = [node for node in layer.iter() if node.tag in {ns + 'note', ns + 'rest', ns + 'mRest'}]
            require([node.get(xid) for node in actual] == [e['cue_event_id'] for e in events], 'CUE_MEI_EVENT_ORDER')
            cursor = Fraction(0)
            for event, node in zip(events, actual, strict=True):
                identity = event['cue_event_id']; expected_marked.add(identity)
                at(node, event, plan['cue_layer_number'])
                require(_q(event['onset']) == cursor, 'CUE_MEI_EXACT_TIME')
                cursor += _q(event['duration'])
                notation = event['notated_duration']
                attrs = {xid: identity, 'cue': 'true', 'type': 'part-cue', 'corresp': '#' + event['donor_event_id']}
                if event['kind'] != 'mrest':
                    attrs['dur'] = str(notation['base'])
                    if notation['dots']:
                        attrs['dots'] = str(notation['dots'])
                if event['kind'] == 'note':
                    note = event['notes'][0]; pitch = note['written_pitch']
                    attrs.update(pname=pitch['step'], oct=str(pitch['octave']),
                        **{'accid.ges': _ACCIDENTALS[pitch['alter']], 'stem.dir': 'up'})
                    if note['visible_accidental'] is not None:
                        attrs['accid'] = note['visible_accidental']
                    if identity in breaks:
                        attrs['breaksec'] = str(breaks[identity])
                else:
                    attrs['loc'] = '8'
                require(node.tag == ns + ('mRest' if event['kind'] == 'mrest' else event['kind'])
                    and node.attrib == attrs and not list(node) and not (node.text or '').strip(), 'CUE_MEI_EVENT_PITCH_DURATION')
                actual_beam = ancestor(node, 'beam')
                require((actual_beam.get(xid) if actual_beam is not None else None) == event['cue_beam_id'], 'CUE_MEI_BEAM_OWNER')
            require(cursor == _q(measures[measure_number]['duration']), 'CUE_MEI_MEASURE_TIME')
        for relation in window['relations']:
            identity = relation['cue_relation_id']; node = by_id.get(identity); expected_marked.add(identity)
            require(node is not None and node.tag == ns + relation['kind'], 'CUE_MEI_RELATION')
            attrs = {xid: identity, 'type': 'part-cue', 'corresp': '#' + relation['donor_relation_id']}
            if relation['kind'] == 'beam':
                require([n.get(xid) for n in node if n.tag in {ns + 'note', ns + 'rest', ns + 'mRest'}]
                    == relation['event_ids'], 'CUE_MEI_BEAM_MEMBERSHIP')
            else:
                attrs.update(startid='#' + relation['note_ids'][0], endid='#' + relation['note_ids'][-1],
                    staff=number, layer=layer_number)
            require(node.attrib == attrs, 'CUE_MEI_RELATION_ATTRIBUTES')
        identity = window['cue_id'] + '_label'; node = by_id.get(identity); expected_marked.add(identity)
        require(node is not None and node.tag == ns + 'dir'
            and node.attrib == {xid: identity, 'startid': '#' + window['events'][0]['cue_event_id'],
                'staff': number, 'layer': layer_number, 'place': 'above', 'type': 'part-cue-label',
                'corresp': '#' + window['donor_part_id']} and node.text == window['label'] and not list(node),
            'CUE_MEI_DONOR_LABEL')
        measure = ancestor(node, 'measure')
        require(measure is not None and measure.get(xid) == window['events'][0]['measure_id'], 'CUE_MEI_LABEL_MEASURE')
    require(marked == expected_marked, 'CUE_MEI_REFERENCE_CARDINALITY')
    # The target rhythm stays in its original layer with its original rests and
    # reentry. Reference pitches must never appear among these performed IDs.
    rest_ids = {i for w in plan['windows'] for i in w['target_rest_event_ids']}
    voice_number = next(v['number'] for v in source['voices'] if v['voice_id'] == plan['target_voice_id'])
    for measure_number in measures:
        events = sorted((e for e in source['events'] if e['measure_index'] == measure_number),
            key=lambda e: (_q(e['onset']), e['event_id']))
        original_ids = [e['notes'][0]['note_id'] if e['kind'] == 'note' else e['event_id'] for e in events]
        measure = by_id.get(measures[measure_number]['measure_id'])
        layers = [] if measure is None else [n for n in measure.iter(ns + 'layer')
            if n.get('n') == str(voice_number) and ancestor(n, 'staff').get('n') == number]
        require(len(layers) == 1 and [n.get(xid) for n in layers[0].iter()
            if n.tag in {ns + 'note', ns + 'rest', ns + 'mRest'}] == original_ids,
            'CUE_MEI_ORIGINAL_EVENT_ORDER')
    for event in source['events']:
        identity = event['notes'][0]['note_id'] if event['kind'] == 'note' else event['event_id']
        node = by_id.get(identity)
        require(node is not None, 'CUE_MEI_ORIGINAL_EVENT_REQUIRED')
        at(node, event, voice_number)
        require(node.get('cue') is None and not node.get('type', '').startswith('part-cue')
            and node.tag == ns + ('mRest' if event['kind'] == 'mrest' else event['kind']), 'CUE_MEI_ORIGINAL_ROLE')
        if event['kind'] == 'mrest':
            require(node.attrib == {xid: identity, **({'loc': '0'} if event['event_id'] in rest_ids else {})},
                'CUE_MEI_ORIGINAL_MREST')
        else:
            duration = event['notated_duration']
            require(node.get('dur') == str(duration['base']) and int(node.get('dots', '0')) == duration['dots'],
                'CUE_MEI_ORIGINAL_DURATION')
            from score_data_generator.notation.part_cue_overlay import multi_page_context
            if event['kind'] == 'rest' and event['event_id'] in rest_ids and multi_page_context(source):
                require(node.get('loc') == '0', 'CUE_MEI_ORIGINAL_METRIC_REST_LANE')
            if event['kind'] == 'note':
                pitch = event['notes'][0]['written_pitch']
                require((node.get('pname'), node.get('oct'), node.get('accid.ges'))
                    == (pitch['step'], str(pitch['octave']), _ACCIDENTALS[pitch['alter']]), 'CUE_MEI_ORIGINAL_PITCH')
    return {'cue_windows': len(plan['windows']), 'cue_added_attacks': 0,
        'reference_events': sum(len(w['events']) for w in plan['windows'])}
