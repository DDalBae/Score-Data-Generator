"""Replay source-owned sections against actual phrases and ordinary cells."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio
from score_data_generator.notation.guitar_chart import realization_selected


def validate_source(source):
    from score_data_generator.notation.sectional_form import normalize, descriptor, phrase_rows, ordinary_packet
    from score_data_generator.notation.metric_rhythm import metric_context_from_grammar
    policy = source['grammar_plan']['policy']
    form = normalize(policy['section_form'], len(source['measures']))
    v2 = form['policy_id'] == 'sectional-form-plan-v2'
    require('metric_rhythm' in policy and source.get('composition', {}).get('policy_id') == 'composable-music-v1',
        'SECTION_FORM_CONTEXT')
    first = next(s for s in source['state_timeline'] if s['measure_index'] == 1 and not _ratio(s['onset']))
    metrics = metric_context_from_grammar(policy, (first['meter_count'], first['meter_unit']),
        policy['beat_groups'], len(source['measures']))
    events = {e['event_id']: e for e in source['events']}
    piano = source['family'] == 'piano_grand_staff'
    from .accompaniment_patterns import ordinary_beam_ids
    display_beams = ordinary_beam_ids(source)
    motives = _v2_motives(form) if v2 else None
    passing_rhythm = {}
    if v2 and not piano:
        from .voicing import expected_passing_rhythm
        passing_rhythm = expected_passing_rhythm(source)
    if v2:
        validate_v2_voice_roles(source, form)
        validate_v2_cadences(source, form)
        validate_v2_silence(source, form)
    for voice in source['voices']:
        identity = voice['voice_id']
        actual = [{k:v for k,v in p.items() if k != 'cadence'} for p in source['grammar_plan']['phrases'] if p['voice_id'] == identity]
        expected = [{k:list(v) if k == 'motive_degrees' else v for k,v in p.items() if k != 'cadence'}
            for p in phrase_rows(source['seed'], form, identity, source['phrase_plan']['motive_degrees'])]
        require(actual == expected, 'SECTION_FORM_MOTIVE_REFERENCE_REPLAY')
        if v2:
            declared = [p for p in source['grammar_plan']['phrases'] if p['voice_id'] == identity]
            for phrase, section in zip(declared, form['sections'], strict=True):
                require(tuple(phrase['motive_degrees']) == motives[section['section_id'], identity]
                    and phrase['transform'] == ('ordered_operations' if voice['role'] == 'melody' else 'harmonic_owner')
                    and phrase['cadence'] == {'open':'continuation', 'half':'dominant', 'authentic':'tonic'}[section['cadence']['kind']],
                    'SECTION_FORM_V2_ACTUAL_PHRASE')
            if voice['role'] == 'melody':
                chart = source.get('tablature', {}).get('harmony_chart')
                if chart and realization_selected(chart['policy']):
                    # The selected chord realization owns pitches; the shared
                    # form still owns cells, rests, references and cadences.
                    from score_data_generator.notation.guitar_chart import validate_source as validate_chart
                    validate_chart(source)
                else:
                    validate_v2_melody(source, voice, form=form, motives=motives)
        if voice['role'] not in {'melody', 'support'} and not (v2 and not piano):
            continue
        if (piano and voice['role']=='support' and
                source.get('polyphony',{}).get('policy',{}).get('policy_id')=='planned-piano-textures-v3'):
            from .accompaniment_patterns import _validate_inner
            ordered=sorted(events.values(),key=lambda e:(e['measure_index'],_ratio(e['onset'])))
            _validate_inner(source,ordered,source['measures'],identity,display_beams)
            cells=[c for c in source['grammar_plan']['cells'] if c['voice_id']==identity]
            local=[e for e in ordered if e['voice_id']==identity]
            require(len(cells)==len(local),'SECTION_FORM_INNER_CELL_COUNT')
            for cell,event in zip(cells,local,strict=True):
                require(cell['event_ids']==[event['event_id']] and cell['onset']==event['onset']
                    and cell['measure_index']==event['measure_index']
                    and cell['durations']==[event['notated_duration']], 'SECTION_FORM_INNER_CELL_REPLAY')
            continue
        from score_data_generator.notation.developed_bass import selected as developed
        from score_data_generator.notation.role_motion import selected as role_selected
        if (not piano and voice['role'] == 'bass' and developed(source.get('score_variation'))
                and not role_selected(source.get('score_variation'))):
            from .harmony_timeline import validate_developed_rhythm
            validate_developed_rhythm(source, identity)
            continue
        for metric in metrics:
            cells = [c for c in source['grammar_plan']['cells']
                if c['voice_id'] == identity and c['measure_index'] == metric.measure_index]
            from .functional_dialogue import binding as dialogue_binding, expected as dialogue_cells
            owned = dialogue_binding(source, identity, metric.measure_index)
            if owned is not None:
                expected = dialogue_cells(owned, identity, metric.duration)
                require(len(cells) == len(expected), 'SECTION_FORM_DIALOGUE_CELL_COUNT')
                for cell, (base, dots, rest) in zip(cells, expected, strict=True):
                    require(len(cell['event_ids']) == 1, 'SECTION_FORM_DIALOGUE_EVENT_MEMBERSHIP')
                    event = events[cell['event_ids'][0]]
                    require(event['voice_id'] == identity and event['measure_index'] == metric.measure_index
                        and cell['onset'] == event['onset'] and cell['durations'] == [event['notated_duration']]
                        and event['notated_duration'] == dict(base=base, dots=dots, tuplet_ratio=None)
                        and (event['kind'] == 'rest') == rest
                        and (event['beam_group_id'] is None or event['beam_group_id'] in display_beams)
                        and not event['tuplet_group_id'], 'SECTION_FORM_DIALOGUE_CELL_BINDING')
                continue
            repeat=source.get('beat_repeats',{}).get('policy',{})
            if source.get('score_variation') and repeat.get('voice_id')==identity and any(t['measure_index']==metric.measure_index for t in repeat['targets']):
                from .beat_repeats import validate_repeat_source
                from score_data_generator.notation.beat_repeats import group_plan,metric_intervals
                intervals=metric_intervals(metric.meter,len(metrics),metric.measure_index,metric.beat_groups)
                require(set(group_plan(repeat,intervals,metric.measure_index))==set(range(1,len(intervals)+1)),
                    'SECTION_FORM_CONTROLLED_REPEAT_FULL_GROUP_COVERAGE')
                validate_repeat_source(source)
                continue
            replacement = passing_rhythm.get((identity, metric.measure_index))
            if replacement is not None:
                require(len(cells) == len(replacement), 'SECTION_FORM_PASSING_CELL_COUNT')
                for cell, (start, duration, wire) in zip(cells, replacement, strict=True):
                    require(_ratio(cell['onset']) == start and cell['durations'] == [wire]
                        and len(cell['event_ids']) == 1, 'SECTION_FORM_PASSING_CELL_REPLAY')
                    event = events[cell['event_ids'][0]]
                    require(event['kind'] == 'note' and len(event['notes']) == 1
                        and _ratio(event['onset']) == start and _ratio(event['duration']) == duration
                        and (event['beam_group_id'] is None or event['beam_group_id'] in display_beams)
                        and not event['tuplet_group_id'],
                        'SECTION_FORM_PASSING_EVENT_REPLAY')
                continue
            windows = [w for w in policy['metric_rhythm']['windows']
                if w['voice_id'] == identity and w['measure_index'] == metric.measure_index]
            cursor = Fraction(0)
            for cell in cells:
                require(_ratio(cell['onset']) == cursor, 'SECTION_FORM_CELL_PARTITION')
                rows = [events[i] for i in cell['event_ids']]
                span = sum((_ratio(e['duration']) for e in rows), Fraction(0))
                window = next((w for w in windows if Fraction(*w['onset']) == cursor), None)
                if window is not None:
                    require(span == Fraction(*window['span']), 'SECTION_FORM_WINDOW_PARTITION')
                else:
                    boundaries, q = [], Fraction(0)
                    for count in metric.beat_groups:
                        q += Fraction(count, metric.meter[1]); boundaries.append(q)
                    group = next(i for i,q in enumerate(boundaries) if q > cursor + metric.metric_phase)
                    end = min([metric.duration, boundaries[group] - metric.metric_phase,
                        *[Fraction(*w['onset']) for w in windows if Fraction(*w['onset']) > cursor]])
                    from score_data_generator.notation.advanced_tonality import held_measure
                    if held_measure(source.get('score_variation',{}).get('theory'),identity,metric.measure_index):
                        require(not windows and cursor==0,'TONAL_PEDAL_METRIC_OWNERSHIP')
                        end=metric.duration
                    from score_data_generator.notation.phrase_flow import sustained
                    from score_data_generator.notation.pulse_plan import span_tail
                    tail = span_tail(source.get('score_variation'), identity, metric.measure_index)
                    if tail is not None and group+1 == tail:
                        development = next(r['development'] for r in source['score_variation']['bars']
                            if r['voice_id']==identity and r['measure_index']==metric.measure_index)
                        expected = len(development['pulse_join']) if 'pulse_join' in development else 1
                        require(not windows and not metric.metric_phase and len(rows)==expected
                                and rows and all(e['notes'] for e in rows),
                                'SECTION_FORM_CONNECTED_HOLD')
                        end = boundaries[tail]
                    if sustained(source.get('score_variation'), identity, metric.measure_index):
                        require(not windows and not cursor and not metric.metric_phase and voice['role']=='support'
                                and len(rows)==1 and len(rows[0]['notes'])==1,
                                'PHRASE_SUPPORT_HOLD_OWNERSHIP')
                        end=metric.duration
                    require(cursor + span == end, 'SECTION_FORM_GROUP_BOUNDARY')
                    tied = any(t['voice_id'] == identity and metric.measure_index in {t['from_measure'],t['from_measure']+1}
                        for t in policy['state_context']['ties'])
                    from score_data_generator.notation.score_variation import rhythm_descriptor
                    slur=next((s for s in policy['metric_rhythm'].get('slurs',[])
                               if s['voice_id']==identity and s['measure_index']==metric.measure_index),None)
                    description = rhythm_descriptor(descriptor(source['seed'],form,identity,metric.measure_index),
                        source.get('score_variation'), identity, metric.measure_index)
                    if slur and 'group' in slur:
                        description['slur_group']=slur['group']
                    values, rests, beam = ordinary_packet(description,voice['role'], span, group, piano=piano,
                        force_attacks=tied or piano and metric.measure_index == len(metrics)
                            or slur is not None and 'group' not in slur)
                    expected_durations = [{'base':b,'dots':d,'tuplet_ratio':r} for b,d,r in values]
                    require(cell['durations'] == expected_durations, 'SECTION_FORM_RHYTHM_REPLAY')
                    chart=source.get('tablature',{}).get('harmony_chart')
                    if chart and realization_selected(chart['policy']):
                        silent=tuple(i for i,e in enumerate(rows) if any(h['harmony_kind']=='no_chord'
                            and h['anchor']['measure_index']==metric.measure_index
                            and _ratio(h['anchor']['onset'])<=_ratio(e['onset'])
                                <_ratio(h['anchor']['onset'])+_ratio(h['duration']) for h in source['harmonies']))
                        rests=tuple(sorted(set(rests)|set(silent)))
                        if silent:beam=False
                    require(tuple(i for i,e in enumerate(rows) if e['kind'] == 'rest') == rests,
                        'SECTION_FORM_REST_REENTRY_REPLAY')
                    require(all((e['beam_group_id'] is not None and e['beam_group_id'] not in display_beams)
                        == beam for e in rows), 'SECTION_FORM_BEAM_REPLAY')
                cursor += span
            require(cursor == metric.duration, 'SECTION_FORM_EXACT_CLOSURE')
    stages = source['composition']['resolved_music']['stages']
    require([r for r in stages if r['stage_id'] == 'section_form'] == [{
        'stage_id':'section_form','algorithm':form['policy_id'],
        'owner':'notation.sectional_form','requires':['frame','harmony_intervals'] + (['controlled_component_plan'] if 'score_variation' in source else []),
        'produces':['section_plan']}], 'SECTION_FORM_TYPED_STAGE')
    require(all('section_plan' in next(r for r in stages if r['stage_id'] == stage)['requires']
        for stage in ('rhythm','events')), 'SECTION_FORM_STAGE_DEPENDENCY')


def _v2_motives(form):
    """Resolve reference order and operations independently of the producer."""
    result = {}
    for section in form['sections']:
        for voice in section['voices']:
            ref = voice['motive_ref']
            if ref is None:
                require(not voice['operations'] and voice['repeat_policy'] is None,
                    'SECTION_FORM_HARMONIC_OWNER_SELECTION')
                result[section['section_id'], voice['voice_id']] = ()
                continue
            degrees = tuple(form['motives'][ref['ref']]) if ref['kind'] == 'motive' else result[ref['ref'], voice['voice_id']]
            for operation in voice['operations']:
                kind = operation['kind']
                if kind == 'diatonic_shift':
                    degrees = tuple(n + operation['steps'] for n in degrees)
                elif kind == 'inversion':
                    degrees = tuple(2 * operation['axis'] - n for n in degrees)
                elif kind == 'retrograde':
                    degrees = tuple(reversed(degrees))
                elif kind == 'rotate':
                    index = operation['index']
                    degrees = degrees[index:] + degrees[:index]
                else:
                    require(kind == 'identity', 'SECTION_FORM_OPERATION')
            result[section['section_id'], voice['voice_id']] = degrees
    return result


def validate_v2_voice_roles(source, form):
    """Independently reject any declared motif that its actual role cannot own."""
    roles = {v['voice_id']: v['role'] for v in source['voices']}
    require(bool(roles) and len(roles) == len(source['voices']), 'SECTION_FORM_ACTUAL_VOICES')
    for section in form['sections']:
        choices = {v['voice_id']: v for v in section['voices']}
        require(set(roles) <= set(choices) if source.get('view_projection') is not None
            else set(roles) == set(choices), 'SECTION_FORM_VOICE_MEMBERSHIP')
        for identity, role in roles.items():
            choice = choices[identity]
            if role == 'melody':
                require(choice['motive_ref'] is not None and choice['repeat_policy'] == 'repeat-and-cut',
                    'SECTION_FORM_MOTIVE_ROLE_AUTHORITY')
            else:
                require(choice['motive_ref'] is None and choice['operations'] == []
                    and choice['repeat_policy'] is None, 'SECTION_FORM_MOTIVE_ROLE_AUTHORITY')


def validate_v2_silence(source, form):
    """Declared voice silence consists of ordinary cells on the same time axis."""
    voices = {v['voice_id'] for v in source['voices']}
    durations = {m['number']: _ratio(m['duration']) for m in source['measures']}
    for section in form['sections']:
        for voice in section['voices']:
            if voice['voice_id'] not in voices:
                continue
            for number in voice['silent_measures']:
                rows = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id']
                    and e['measure_index'] == number), key=lambda e: _ratio(e['onset']))
                cursor = Fraction(0)
                require(bool(rows), 'SECTION_FORM_SILENCE_REQUIRED')
                for event in rows:
                    require(event['kind'] == 'rest' and not event['notes'] and _ratio(event['onset']) == cursor,
                        'SECTION_FORM_SILENCE_ACTUAL_REST')
                    cursor += _ratio(event['duration'])
                require(cursor == durations[number], 'SECTION_FORM_SILENCE_EXACT_CLOSURE')


def validate_v2_cadences(source, form):
    """Check declared references against actual harmonic time and active key."""
    from .grammar_plan import _active
    from .harmony_timeline import root_in
    from score_data_generator.notation.structured_harmony import recipe_tones
    selected = [s for s in form['sections'] if s['cadence']['kind'] != 'open']
    if not selected:
        return
    policy = source.get('structured_harmony', {}).get('policy', {})
    require(policy.get('policy_id') == 'structured-harmony-timeline-v1'
        and len(policy['events']) == len(source['harmonies']), 'SECTION_FORM_CADENCE_TIMELINE_REQUIRED')
    harmonies = {r['event_id']: h for r, h in zip(policy['events'], source['harmonies'], strict=True)}
    durations = {m['number']: _ratio(m['duration']) for m in source['measures']}
    for section in selected:
        refs = section['cadence']['harmony_refs']
        require(all(ref in harmonies for ref in refs), 'SECTION_FORM_CADENCE_REFERENCE')
        rows = [harmonies[ref] for ref in refs]
        end = section['start_measure'] + section['measure_count'] - 1
        positions = [(h['anchor']['measure_index'], _ratio(h['anchor']['onset'])) for h in rows]
        require(all(section['start_measure'] <= n <= end for n, _ in positions)
            and positions == sorted(set(positions)) and positions[-1][0] == end
            and positions[-1][1] + _ratio(rows[-1]['duration']) == durations[end]
            and all(h['harmony_kind'] == 'chord' for h in rows), 'SECTION_FORM_CADENCE_ENDPOINT')
        states = [_active(source['state_timeline'], h['anchor']['staff_id'],
            h['anchor']['measure_index'], _ratio(h['anchor']['onset'])) for h in rows]
        require(len({(s['concert_key_fifths'], s['key_mode'], s['minor_policy']) for s in states}) == 1,
            'SECTION_FORM_CADENCE_ACTIVE_KEY')
        def tones(h):
            return dict(recipe_tones({'kind':'chord', 'quality':h['quality'], 'degrees':h['degrees']},
                policy_id='structured-harmony-timeline-v1'))
        dominant = rows[0]
        degree = tones(dominant)
        require((dominant['root_step'], dominant['root_alter']) == root_in(states[0], 5)
            and all(degree.get(d) == interval for d, interval in ((1, 0), (3, 4), (5, 7)))
            and degree.get(7) in (None, 10), 'SECTION_FORM_CADENCE_DOMINANT')
        if section['cadence']['kind'] == 'authentic':
            tonic = rows[-1]
            degree = tones(tonic)
            require((tonic['root_step'], tonic['root_alter']) == root_in(states[-1], 1)
                and all(degree.get(d) == interval for d, interval in (
                    (1, 0), (3, 3 if states[-1]['key_mode'] == 'minor' else 4), (5, 7))),
                'SECTION_FORM_CADENCE_TONIC')


def _scale_pitch(degree, state, ascending):
    from .grammar_plan import _signature
    step = 'cdefgab'[degree % 7]
    alter = _signature(step, state['key_fifths'])
    local = (degree - 4 * state['key_fifths'] - (5 if state['key_mode'] == 'minor' else 0)) % 7
    if state['key_mode'] == 'minor' and (state['minor_policy'] == 'harmonic' and local == 6
            or state['minor_policy'] == 'melodic' and ascending and local in {5, 6}):
        alter += 1
    return (12 * (degree // 7 + 1) + (0, 2, 4, 5, 7, 9, 11)[degree % 7] + alter, degree, alter)


def _note_pitch(note):
    pitch = note['written_pitch']
    degree = pitch['octave'] * 7 + 'cdefgab'.index(pitch['step'])
    return (12 * (pitch['octave'] + 1) + (0, 2, 4, 5, 7, 9, 11)[degree % 7] + pitch['alter'], degree, pitch['alter'])


def validate_v2_melody(source, voice, *, form=None, motives=None):
    """Replay ordinary motif attacks, with explicit cadence and tie exceptions."""
    from score_data_generator.notation.tonal_grammar import selected as tonal_selected
    if tonal_selected(source.get('score_variation')):
        from .tonal_grammar import melody
        return melody(source,voice)
    from score_data_generator.notation.planned_ottava import undisplaced_source
    source = undisplaced_source(source)
    from .grammar_plan import _active
    from score_data_generator.notation.sectional_form import normalize
    from score_data_generator.notation.phrase_continuity import register_center, phrase_variant
    from .harmonics import validate_harmonics
    from score_data_generator.notation.harmonics import mapping_offset
    if source.get('instrument_techniques', {}).get('harmonics'):
        validate_harmonics(source)
    if form is None:
        form = normalize(source['grammar_plan']['policy']['section_form'], len(source['measures']))
    require(form['policy_id'] == 'sectional-form-plan-v2' and voice['role'] == 'melody',
        'SECTION_FORM_MELODY_SCOPE')
    validate_v2_voice_roles(source, form)
    if motives is None:
        motives = _v2_motives(form)
    part = next(p for p in source['parts'] if p['part_id'] == voice['part_id'])
    bounds, shift = part['declared_range'], part['transposition_semitones']
    events = {e['event_id']: e for e in source['events']}
    notes = {n['note_id']: n for e in source['events'] for n in e['notes']}
    local = sorted((e for e in events.values() if e['voice_id'] == voice['voice_id']),
        key=lambda e: (e['measure_index'], _ratio(e['onset'])))
    incoming, outgoing = {}, {}
    for relation in source['relations']:
        if relation['kind'] == 'tie' and relation['voice_id'] == voice['voice_id']:
            require(len(relation['event_ids']) == len(relation['note_ids']) == 2,
                'SECTION_FORM_TIE_MEMBERSHIP')
            require(all(identity in events for identity in relation['event_ids'])
                and all(identity in notes for identity in relation['note_ids'])
                and all(events[e]['voice_id'] == voice['voice_id']
                    and any(n['note_id'] == identity for n in events[e]['notes'])
                    for e, identity in zip(relation['event_ids'], relation['note_ids'], strict=True))
                and relation['event_ids'][-1] not in incoming and relation['event_ids'][0] not in outgoing,
                'SECTION_FORM_TIE_MEMBERSHIP')
            incoming[relation['event_ids'][-1]] = relation
            outgoing[relation['event_ids'][0]] = relation
    index_by_section = {s['section_id']: 0 for s in form['sections']}
    section_by_measure = {number: section for section in form['sections']
        for number in range(section['start_measure'], section['start_measure'] + section['measure_count'])}
    last_attacks = {}
    for event in local:
        if event['notes'] and event['event_id'] not in incoming:
            last_attacks[section_by_measure[event['measure_index']]['section_id']] = event['event_id']
    domains = {}
    previous, direction = None, True
    for event in local:
        if not event['notes']:
            continue
        require(event['kind'] == 'note' and len(event['notes']) == 1, 'SECTION_FORM_MONOPHONIC_MELODY')
        section = section_by_measure[event['measure_index']]
        identity = section['section_id']
        degrees = motives[identity, voice['voice_id']]
        state = _active(source['state_timeline'], event['semantic_staff_id'], event['measure_index'], _ratio(event['onset']))
        center = register_center(voice['role'], part['instrument_id'], bounds['written_min'], bounds['written_max'])
        lower = max(bounds['written_min'], bounds['sounding_min'] - shift)
        upper = min(bounds['written_max'], bounds['sounding_max'] - shift)
        if source['family'] == 'piano_grand_staff':
            ordinal = next(i for i, v in enumerate(source['voices']) if v['voice_id'] == voice['voice_id'])
            _, movement = phrase_variant(source['seed'], ordinal, section['start_measure'])
            center = max(bounds['written_min'], min(bounds['written_max'], center + movement))
            radius = source['grammar_plan']['policy']['continuity']['register_radius']
            lower, upper = max(lower, center - radius), min(upper, center + radius)
        if 'register_plan' in source:
            from score_data_generator.notation.register_plan import window_for
            window = window_for(source['register_plan'], voice['voice_id'], event['measure_index'])
            center = window['center_midi']
            lower, upper = window['written_min'], window['written_max']
        ending = section['start_measure'] + section['measure_count'] - 1
        cadence = section['cadence']['kind'] != 'open' and event['event_id'] == last_attacks.get(identity)
        if event['event_id'] in incoming:
            relation = incoming[event['event_id']]
            nominal = _note_pitch(notes[relation['note_ids'][0]])
        else:
            domain_key = (identity, state['key_fifths'], state['key_mode'], state['minor_policy'], lower, upper, center)
            if domain_key not in domains:
                pool = {d: _scale_pitch(d, state, False) for d in (range(0, 70) if lower < 24 or upper > 96 else range(7, 64))
                    if all(lower <= _scale_pitch(d, state, ascending)[0] <= upper for ascending in (False, True))}
                tonic = (4 * state['key_fifths'] + (5 if state['key_mode'] == 'minor' else 0)) % 7
                bases = [p for d, p in pool.items() if d % 7 == tonic and all(d + n in pool for n in degrees)]
                require(bool(bases), 'SECTION_FORM_MOTIVE_REGISTER_CAPACITY')
                base = min(bases, key=lambda p: (abs(p[0] - center), p[0], p[1]))
                domains[domain_key] = pool, base
            pool, base = domains[domain_key]
            degree = base[1] + degrees[index_by_section[identity] % len(degrees)]
            ascending = degree > previous if previous is not None and degree != previous else direction
            nominal = _scale_pitch(degree, state, ascending)
            index_by_section[identity] += 1
            if cadence:
                here = [h for h in source['harmonies'] if h['anchor']['measure_index'] == event['measure_index']
                    and _ratio(h['anchor']['onset']) <= _ratio(event['onset'])
                        < _ratio(h['anchor']['onset']) + _ratio(h['duration'])]
                require(event['measure_index'] == ending and len(here) == 1
                    and here[0]['harmony_kind'] == 'chord', 'SECTION_FORM_CADENCE_ATTACK')
                pc = ((0, 2, 4, 5, 7, 9, 11)['cdefgab'.index(here[0]['root_step'])] + here[0]['root_alter'] - shift) % 12
                roots = [_scale_pitch(d, state, d > previous if previous is not None and d != previous else direction)
                    for d in pool]
                roots = [p for p in roots if p[0] % 12 == pc]
                require(bool(roots), 'SECTION_FORM_CADENCE_REGISTER_CAPACITY')
                nominal = min(roots, key=lambda p: (abs(p[0] - nominal[0]), abs(p[1] - nominal[1]), p))
        if event['event_id'] in outgoing:
            relation = outgoing[event['event_id']]
            target = events[relation['event_ids'][-1]]
            after = _active(source['state_timeline'], target['semantic_staff_id'], target['measure_index'], _ratio(target['onset']))
            common = []
            for degree in range(7, 64):
                ascending = degree > previous if previous is not None and degree != previous else direction
                first, second = (_scale_pitch(degree, s, ascending) for s in (state, after))
                if (first == second and bounds['written_min'] <= first[0] <= bounds['written_max']
                        and bounds['sounding_min'] <= first[0] + shift <= bounds['sounding_max']
                        and (not cadence or first[0] % 12 == nominal[0] % 12)
                        and (event['event_id'] not in incoming or first == nominal)):
                    common.append(first)
            require(bool(common), 'SECTION_FORM_TIE_COMMON_SPELLING_CAPACITY')
            nominal = min(common, key=lambda p: (abs(p[0] - nominal[0]), abs(p[1] - nominal[1]), p))
        note = event['notes'][0]
        require(_note_pitch(note) == nominal and note['sounding_midi'] == nominal[0] + shift + mapping_offset(source, note['note_id']),
            'SECTION_FORM_ACTUAL_MOTIVE_PITCH')
        if previous is not None and nominal[1] != previous:
            direction = nominal[1] > previous
        previous = nominal[1]
