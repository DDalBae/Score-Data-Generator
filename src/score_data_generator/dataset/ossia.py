"""Portable independent replay of alternatives, without the composer or binder."""
from fractions import Fraction

from score_data_generator.contracts import canonical_sha256
from .contract import require
from score_data_generator.notation.ossia import complete_piano_view


def _q(row):
    if type(row) is dict:
        require(set(row) == {'numerator', 'denominator'}, 'OSSIA_READER_FRACTION')
        row = [row['numerator'], row['denominator']]
    require(type(row) is list and len(row) == 2 and all(type(x) is int for x in row)
        and row[1] > 0, 'OSSIA_READER_FRACTION')
    q = Fraction(*row)
    require([q.numerator, q.denominator] == row, 'OSSIA_READER_CANONICAL_FRACTION')
    return q


def validate_projection(source,projected):
    from copy import deepcopy
    original=validate_source(source)
    projection=projected['view_projection']
    part_id=projection['selected_part_ids'][0]
    index=next(i for i,p in enumerate(source['parts'],1) if p['part_id']==part_id)
    if original is None:
        require(projected.get('ossia_plan') is None and 'ossia_display' not in projection,'OSSIA_UNREQUESTED_PROJECTION')
        return
    selected=[{**deepcopy(w),'host_part_index':1} for w in original['selection']['windows'] if w['host_part_index']==index]
    if not selected:
        require(projected.get('ossia_plan') is None and 'ossia_display' not in projection,'OSSIA_PROJECTION_WITHOUT_HOST')
        return
    ids={w['id'] for w in selected}
    expected={**deepcopy(original),'selection':{**deepcopy(original['selection']),'windows':selected},
        'windows':[deepcopy(w) for w in original['windows'] if w['window_id'] in ids],
        'body_music_sha256':canonical_sha256({k:projected[k] for k in
            ('parts','staves','voices','measures','events','state_timeline','relations')})}
    expected['display']=projection.get('ossia_display',{**original['display'],
        'choices':[c for c in original['display']['choices'] if c['window_id'] in ids]})
    require(projected.get('ossia_plan')==expected,'OSSIA_PROJECTED_ORIGINAL_MUSIC')
    validate_source(projected)


def validate_source(source):
    plan = source.get('ossia_plan')
    if plan is None:
        return None
    from score_data_generator.notation.ossia import normalize, display_policy
    # The schema is shared; the body/alternative derivation is independent.
    selection = normalize(plan['selection'])
    display_policy(plan['display'], selection)
    require(plan['policy_id'] == 'ossia-alternatives-v1'
        and set(plan) == {'policy_id', 'selection', 'display', 'body_music_sha256', 'windows'}, 'OSSIA_READER_PLAN')
    require(plan['body_music_sha256'] == canonical_sha256({k: source[k] for k in (
        'parts', 'staves', 'voices', 'measures', 'events', 'state_timeline', 'relations')}), 'OSSIA_READER_BODY_BINDING')
    starts = [Fraction(0)]
    for m in source['measures']:
        starts.append(starts[-1] + _q(m['duration']))
    def time(anchor):
        m, q = anchor['measure'], _q(anchor['onset'])
        require(1 <= m <= len(starts) and (q == 0 if m == len(starts)
            else 0 <= q < starts[m] - starts[m-1]), 'OSSIA_READER_ANCHOR')
        return starts[m-1] + q
    def interval(e):
        t = starts[e['measure_index']-1] + _q(e['onset'])
        return t, t + _q(e['duration'])
    def coverage(events, voices, start, end):
        for voice in voices:
            cursor = start
            for e in sorted((e for e in events if e['voice_id'] == voice), key=interval):
                a, b = interval(e)
                require(a == cursor and a < b <= end, 'OSSIA_READER_INTERVAL_COVERAGE')
                cursor = b
            require(cursor == end, 'OSSIA_READER_INTERVAL_COVERAGE')
    voices = {v['voice_id']: v for v in source['voices']}
    namespace = source.get('piano_hand_plan', {}).get('origin_score_id',
        source.get('piano_display_plan', {}).get('origin_score_id', source['score_id']))
    source_ids = {e['event_id'] for e in source['events']} | {n['note_id'] for e in source['events'] for n in e['notes']}
    occupied = set(source_ids)
    intervals = []
    require(len(plan['windows']) == len(selection['windows']), 'OSSIA_READER_WINDOW_COUNT')
    for w, s in zip(plan['windows'], selection['windows'], strict=True):
        part = source['parts'][s['host_part_index']-1]
        require(w['window_id'] == s['id'] and w['host_part_id'] == part['part_id']
            and w['host_voice_ids'] == s['voice_ids'] and all(v in voices
            and voices[v]['part_id'] == part['part_id'] for v in s['voice_ids']), 'OSSIA_READER_HOST')
        staff_ids = list(dict.fromkeys(voices[v]['semantic_staff_id'] for v in s['voice_ids']))
        require(w['host_staff_ids'] == staff_ids and 1 <= len(staff_ids) <= 2
            and (len(staff_ids) == 1 or part['instrument_id'] == 'piano'), 'OSSIA_READER_STAFF_OWNER')
        a, b = time(s['start']), time(s['end'])
        axes=('clef_shape','clef_line','key_fifths','transposition_semitones','transposition_diatonic')
        for staff_id in staff_ids:
            states=[row for row in source['state_timeline'] if row['staff_id']==staff_id]
            position=lambda row: time({'measure':row['measure_index'],'onset':[_q(row['onset']).numerator,_q(row['onset']).denominator]})
            initial=max((row for row in states if position(row)<=a),key=position)
            require(all(tuple(row.get(k) for k in axes)==tuple(initial.get(k) for k in axes)
                for row in states if a<position(row)<b),'OSSIA_READER_WINDOW_NOTATION_STATE_CHANGE')
        require(w['start'] == s['start'] and w['end'] == s['end']
            and _q(w['start_time']) == a < b == _q(w['end_time'])
            and all(not(a < y and x < b) for x, y in intervals), 'OSSIA_READER_WINDOW_TIME')
        intervals.append((a, b))
        body = [e for e in source['events'] if e['voice_id'] in s['voice_ids']
            and interval(e)[0] < b and interval(e)[1] > a]
        require(w['body_event_ids'] == [e['event_id'] for e in body], 'OSSIA_READER_BODY_REFERENCES')
        coverage(body, s['voice_ids'], a, b)
        body_ids = set(w['body_event_ids'])
        crossing = [r for r in (*source['relations'], *source.get('notation_controls', []))
            if body_ids.intersection(r['event_ids']) and not set(r['event_ids']) <= body_ids]
        require(all(r['kind'] == 'tie' for r in crossing)
            and w['crossing_relation_ids'] == [r['relation_id'] for r in crossing], 'OSSIA_READER_CROSSING')
        require(len(w['alternatives']) == len(s['alternatives']) and w['performance_choice'] in
            {'body', *(d['id'] for d in s['alternatives'])}, 'OSSIA_READER_ALTERNATIVES')
        for alt, selected in zip(w['alternatives'], s['alternatives'], strict=True):
            require(alt['alternative_id'] == selected['id'] and alt['label'] == selected['label']
                and len(alt['events']) == len(selected['events']), 'OSSIA_READER_ALTERNATIVE')
            prefix = 'ossia_' + namespace.replace('composition-', '') + '_' + s['id'] + '_' + selected['id']
            for e, d in zip(alt['events'], selected['events'], strict=True):
                eid = prefix + '_' + d['id']
                require(eid not in occupied and e['event_id'] == e['source_event_id'] == eid,
                    'OSSIA_READER_EVENT_ID')
                occupied.add(eid)
                staff = voices[d['voice_id']]['semantic_staff_id']
                duration = sum((Fraction(1, d['base'] * 2**n) for n in range(d['dots']+1)), Fraction(0))
                require(e['voice_id'] == d['voice_id'] and e['semantic_staff_id'] == e['display_staff_id'] == staff
                    and e['measure_index'] == d['measure'] and _q(e['onset']) == _q(d['onset'])
                    and _q(e['duration']) == duration and _q(e['onset']) + duration <= _q(source['measures'][d['measure']-1]['duration'])
                    and e['notated_duration'] == {'base': d['base'], 'dots': d['dots'], 'tuplet_ratio': None}
                    and e['kind'] == ('chord' if len(d['pitches']) > 1 else 'note' if d['pitches'] else 'rest')
                    and len(e['notes']) == len(d['pitches']) and e['sound_kind'] == 'pitched'
                    and not e['articulations'] and e['tuplet_group_id'] is None, 'OSSIA_READER_EVENT_TIME_OWNER')
                state = max((st for st in source['state_timeline'] if st['staff_id'] == staff and
                    (st['measure_index'], _q(st['onset'])) <= (d['measure'], _q(d['onset']))),
                    key=lambda st: (st['measure_index'], _q(st['onset'])))
                bounds = part['declared_range']
                mids = []
                for i, (n, p) in enumerate(zip(e['notes'], d['pitches'], strict=True)):
                    midi = 12*(p['octave']+1) + {'c':0,'d':2,'e':4,'f':5,'g':7,'a':9,'b':11}[p['step']] + p['alter']
                    sounding = midi + state['transposition_semitones']
                    nid = eid if len(d['pitches']) == 1 else eid + '_n' + str(i+1)
                    require(n['note_id'] == nid and n['written_pitch'] == p and n['sounding_midi'] == sounding
                        and n['accidental_display'] == 'auto' and bounds['written_min'] <= midi <= bounds['written_max']
                        and bounds['sounding_min'] <= sounding <= bounds['sounding_max'], 'OSSIA_READER_PITCH_TRANSPOSITION')
                    require(nid not in occupied or nid == eid, 'OSSIA_READER_NOTE_ID')
                    occupied.add(nid); mids.append(sounding)
                require(len(set(mids)) == len(mids) and (part['instrument_id'] == 'piano' or len(mids) <= 1), 'OSSIA_READER_CHORD')
            coverage(alt['events'], s['voice_ids'], a, b)
            by_id = dict(zip((d['id'] for d in selected['events']), alt['events']))
            require(len(alt['relations']) == len(selected['relations']), 'OSSIA_READER_RELATION_COUNT')
            beam_members = {}
            for r, d in zip(alt['relations'], selected['relations'], strict=True):
                es = [by_id[x] for x in d['event_ids']]
                rid = prefix + '_rel_' + d['id']
                require(r['relation_id'] == rid and r['kind'] == d['kind'] and r['value'] == d['value']
                    and r['event_ids'] == [e['event_id'] for e in es] and r['voice_id'] == es[0]['voice_id']
                    and r['staff_id'] == es[0]['semantic_staff_id'] and not r['breaks'] and r['ratio'] is None
                    and len({e['voice_id'] for e in es}) == 1 and all(e['notes'] for e in es)
                    and es == sorted(es, key=interval), 'OSSIA_READER_RELATION')
                if r['kind'] == 'tie':
                    require(len(es) == 2 and all(len(e['notes']) == 1 for e in es)
                        and es[0]['notes'][0]['written_pitch'] == es[1]['notes'][0]['written_pitch']
                        and interval(es[0])[1] == interval(es[1])[0]
                        and r['note_ids'] == [e['notes'][0]['note_id'] for e in es]
                        and not r['beam_levels'], 'OSSIA_READER_TIE')
                else:
                    require(not r['note_ids'], 'OSSIA_READER_NON_TIE_LEAVES')
                    if r['kind'] == 'beam':
                        require(len({e['measure_index'] for e in es}) == 1 and all(e['notated_duration']['base'] >= 8 for e in es)
                            and all(interval(x)[1] == interval(y)[0] for x,y in zip(es,es[1:]))
                            and r['beam_levels'] == [e['notated_duration']['base'].bit_length()-3 for e in es], 'OSSIA_READER_BEAM')
                        for e in es:
                            require(e['event_id'] not in beam_members, 'OSSIA_READER_BEAM_DUPLICATE')
                            beam_members[e['event_id']] = rid
                    else:
                        require(not r['beam_levels'], 'OSSIA_READER_SLUR')
            require(all(e['beam_group_id'] == beam_members.get(e['event_id']) for e in alt['events']), 'OSSIA_READER_BEAM_MEMBERSHIP')
            declared_maps = [m for m in s['endpoint_mappings'] if m['alternative_id'] == selected['id']]
            expected_maps = [{'body_note_id': m['body_note_id'], 'alternative_note_id':
                by_id[m['alternative_event_id']]['notes'][m['note_index']]['note_id']} for m in declared_maps]
            require(alt['endpoint_mappings'] == expected_maps, 'OSSIA_READER_ENDPOINT_MAPPING')
            body_leaves = {n['note_id']: (e,n) for e in body for n in e['notes']}
            alt_leaves = {n['note_id']: (e,n) for e in alt['events'] for n in e['notes']}
            required = {n for r in crossing for n in r['note_ids'] if n in body_leaves}
            require({m['body_note_id'] for m in expected_maps} == required and len(expected_maps) == len(required), 'OSSIA_READER_ENDPOINT_COVERAGE')
            for m in expected_maps:
                be, bn = body_leaves[m['body_note_id']]; ae, an = alt_leaves[m['alternative_note_id']]
                require(be['voice_id'] == ae['voice_id'] and bn['written_pitch'] == an['written_pitch']
                    and bn['sounding_midi'] == an['sounding_midi'], 'OSSIA_READER_ENDPOINT_PITCH')
                for r in crossing:
                    if m['body_note_id'] in r['note_ids']:
                        edge = 1 - r['note_ids'].index(m['body_note_id'])
                        require(interval(be)[edge] == interval(ae)[edge], 'OSSIA_READER_ENDPOINT_TIME')
    return plan


def validate_requested(source, selected, request):
    require(('ossia_plan' in source) == (request is not None), 'OSSIA_REQUEST_SELECTION')
    if request is None:
        require('ossia_plan' not in selected, 'OSSIA_REQUEST_ORPHAN')
        return None
    require(source['ossia_plan']['selection'] == request, 'OSSIA_REQUEST_BINDING')
    validate_source(source)
    if selected is not source:
        if selected.get('view_projection') is None:
            # Independently decoded full-score records are not object aliases.
            # Their complete source must still be identical, not a part view.
            require(selected == source, 'OSSIA_FULL_SCORE_SOURCE_BINDING')
        else:
            validate_projection(source, selected)
    return source['ossia_plan']


def performed_source(source, choices):
    """Independent leaf inventory for the explicitly selected playback alternative."""
    from copy import deepcopy
    plan = validate_source(source)
    require(plan is not None and type(choices) is dict and set(choices) ==
        {w['window_id'] for w in plan['windows']}, 'OSSIA_READER_PERFORMANCE_WINDOWS')
    removed, additions, rels, endpoints = set(), [], [], {}
    for w in plan['windows']:
        choice = choices[w['window_id']]
        require(choice in {'body', *(a['alternative_id'] for a in w['alternatives'])}, 'OSSIA_READER_PERFORMANCE_CHOICE')
        if choice == 'body':
            continue
        a = next(a for a in w['alternatives'] if a['alternative_id'] == choice)
        removed.update(w['body_event_ids']); additions.extend(a['events']); rels.extend(a['relations'])
        endpoints.update((m['body_note_id'],m['alternative_note_id']) for m in a['endpoint_mappings'])
    leaf_event = {n['note_id']:e['event_id'] for e in additions for n in e['notes']}
    result = deepcopy(source)
    result['events'] = [e for e in result['events'] if e['event_id'] not in removed] + deepcopy(additions)
    retained = []
    for relation in result['relations']:
        if relation['event_ids'] and set(relation['event_ids']) <= removed:
            continue
        if set(relation['event_ids']) & removed:
            require(relation['kind'] == 'tie', 'OSSIA_READER_PERFORMANCE_CROSSING')
            relation['note_ids'] = [endpoints.get(n,n) for n in relation['note_ids']]
            relation['event_ids'] = [leaf_event.get(n,e) for n,e in zip(relation['note_ids'],relation['event_ids'],strict=True)]
        retained.append(relation)
    result['relations'] = retained + deepcopy(rels)
    return result
