"""Independent register request, topology, region and actual-note verification.

No composer, native provider or task execution module is imported here.
"""
from score_data_generator.notation.variation_context import form_graph
from copy import deepcopy
from .contract import require
from .grouped_graph import _ratio
from score_data_generator.notation.register_plan import normalize_policy, resolve, window_for, INSTRUMENTATION


def validate_source(source):
    from .piano_display import music_source
    source = music_source(source)
    selected = source.get('register_plan')
    stages = source.get('composition', {}).get('resolved_music', {}).get('stages', [])
    declared = source.get('instrumentation', {}).get('policy_id') == INSTRUMENTATION
    if selected is None:
        require(not declared and not any(s['stage_id'] == 'register_plan' for s in stages), 'REGISTER_PLAN_MISSING')
        return
    v2 = form_graph(source.get('score_variation'))
    from score_data_generator.notation.register_feasibility import selected as joint_selected
    joint = joint_selected(source.get('instrumentation'), source.get('voicing', {}).get('policy'),
        source.get('grammar_plan', {}).get('policy'), source.get('structured_harmony', {}).get('policy'))
    require(type(selected) is dict and set(selected) == {'policy', 'windows'}
        | ({'candidate_selection'} if v2 else set()) | ({'joint_context'} if joint else set())
        and type(selected['windows']) is list and 'grammar_plan' in source
        and 'composition' in source and source.get('temporal_domain') is None, 'REGISTER_PLAN_SCHEMA')
    if v2:
        receipt = selected['candidate_selection']
        require(type(receipt) is dict and set(receipt) ==
            {'algorithm', 'candidate_count', 'selected_index'}
            and type(receipt['algorithm']) is str
            and type(receipt['candidate_count']) is int
            and type(receipt['selected_index']) is int, 'REGISTER_PLAN_CANDIDATE_TYPES')
    policy = normalize_policy(selected['policy'])
    from score_data_generator.notation.register_plan import CAPABILITY_PROFILE
    from score_data_generator.notation.instrument_profiles import RESOURCE_PROFILE, selected_resource_profile
    resource_profile = selected_resource_profile(source.get('instrumentation', {}))
    require((policy['range_profile'] == RESOURCE_PROFILE) == resource_profile,
        'REGISTER_PLAN_RESOURCE_SELECTION_BINDING')
    route = None
    if policy['range_profile'] in (CAPABILITY_PROFILE, RESOURCE_PROFILE):
        from score_data_generator.notation.rule_music import instrumental_route
        route = instrumental_route({**source, 'score_variation': source.get('score_variation', {}).get('policy')}, source['family'])
        require(route is not None, 'CAPABILITY_SELECTION_REQUIRED')
    require(policy == selected['policy'], 'REGISTER_PLAN_CANONICAL')
    integer_fields = {'start_measure', 'end_measure', 'written_min', 'written_max',
        'sounding_min', 'sounding_max', 'center_midi'}
    require(all(type(w) is dict and set(w) == integer_fields | {'part_id', 'voice_id'}
        and all(type(w[k]) is int for k in integer_fields)
        and all(type(w[k]) is str for k in ('part_id', 'voice_id'))
        for w in selected['windows']), 'REGISTER_PLAN_WINDOW_TYPES')
    voices = {v['voice_id'] for v in source['voices']}
    actual = [w for w in selected['windows'] if w.get('voice_id') in voices]
    local = deepcopy(policy)
    local['voices'] = [r for r in local['voices'] if r['voice_id'] in voices]
    joint_context = None
    full_parts, full_voices = source['parts'], source['voices']
    if joint:
        from score_data_generator.notation.register_feasibility import topology
        full_parts, full_voices = topology(selected['joint_context'], source['instrumentation'],
            policy, source['measures'])
        _validate_joint_material(source, selected['joint_context'], full_parts, full_voices)
        joint_context = dict(context=selected['joint_context'], instrumentation=source['instrumentation'],
            selection=source['score_variation'], harmony_policy=source['structured_harmony']['policy'],
            harmonies=source['harmonies'], voicing=source['voicing']['policy'], measures=source['measures'],
            grammar=source['grammar_plan']['policy'])
    obligations = None
    if v2:
        from score_data_generator.notation.register_plan import fixed_obligations
        obligations = fixed_obligations(source['structured_harmony']['policy'], source['harmonies'], full_voices, full_parts)
    from score_data_generator.notation.capability_routing import MIXED_POLICY
    mixed = route is not None and route.policy_id == MIXED_POLICY
    if not local['voices']:
        require(mixed and source.get('view_projection') is not None
            and all(p['sound_kind']=='unpitched' for p in source['parts']), 'REGISTER_PLAN_EMPTY_PITCHED_PROJECTION')
    if not local['voices'] and not joint:
        from score_data_generator.notation.register_plan import OBLIGATION_ALGORITHM
        expected = {'windows': [], **({'candidate_selection': {'algorithm': OBLIGATION_ALGORITHM,
            'candidate_count': 1, 'selected_index': 0}} if v2 else {})}
    else:
        from score_data_generator.notation.guitar_chart import register_context
        tab=source.get('tablature') or {};chart=tab.get('harmony_chart')
        chart_context=(register_context(chart['policy'],tab['setups'][0],source['harmonies'])
            if chart is not None else None)
        expected = resolve(policy if joint else local, full_parts, full_voices,
            source['grammar_plan']['phrases'], len(source['measures']),
            obligations=obligations,guitar_chart=chart_context,joint_context=joint_context)
    require(selected.get('candidate_selection') == expected.get('candidate_selection'), 'REGISTER_PLAN_CANDIDATE_RECONSTRUCTION')
    require((selected['windows'] == expected['windows'] if joint else
        actual == expected['windows'] and (source.get('view_projection') is not None
            or local == policy and actual == selected['windows'])), 'REGISTER_PLAN_RECONSTRUCTION')
    require(sum(s['stage_id'] == 'register_plan' for s in stages) == 1, 'REGISTER_PLAN_STAGE')
    parts = {p['part_id']: p for p in source['parts']}
    from .harmonics import validate_harmonics
    validate_harmonics(source)
    from score_data_generator.notation.harmonics import mapping_offset
    voice_map = {v['voice_id']: v for v in source['voices']}
    positions = {e['event_id']: (e['measure_index'], _ratio(e['onset'])) for e in source['events']}
    for event in source['events']:
        part = parts[voice_map[event['voice_id']]['part_id']]
        if part['sound_kind'] == 'unpitched':
            require(mixed and event['sound_kind']=='unpitched' and all(n.get('sound_kind')=='unpitched'
                and 'written_pitch' not in n and 'sounding_midi' not in n for n in event['notes']), 'REGISTER_PLAN_UNPITCHED_BOUNDARY')
            continue
        window = window_for(selected, event['voice_id'], event['measure_index'])
        for note in event['notes']:
            pitch = note.get('written_pitch')
            require(type(pitch) is dict and set(pitch) == {'step', 'octave', 'alter'}
                and type(pitch['step']) is str and pitch['step'] in tuple('cdefgab')
                and type(pitch['octave']) is int and type(pitch['alter']) is int
                and type(note.get('sounding_midi')) is int, 'REGISTER_PLAN_PITCH_FIELDS')
            midi = 12 * (pitch['octave'] + 1) + dict(zip('cdefgab', (0, 2, 4, 5, 7, 9, 11)))[pitch['step']] + pitch['alter']
            # Existing ottava is an explicit sounding displacement, not a silent repair.
            displacement = 12 * sum(int(r['value']) for r in source['relations'] if r['kind'] == 'ottava'
                and r['staff_id'] == event['display_staff_id']
                and positions[r['event_ids'][0]] <= positions[event['event_id']] <= positions[r['event_ids'][-1]])
            from score_data_generator.notation.planned_ottava import selected as planned_ottava
            written = midi + displacement if planned_ottava(source.get('musical_notation')) else midi
            require(window['written_min'] <= written <= window['written_max'], 'REGISTER_PLAN_WRITTEN_EVENT')
            partial = mapping_offset(source, note['note_id'])
            require(note['sounding_midi'] == midi + part['transposition_semitones'] + displacement + partial
                and window['sounding_min'] <= note['sounding_midi'] - partial <= window['sounding_max'], 'REGISTER_PLAN_SOUNDING_EVENT')
    # All sounding segments of the selected three-voice piano must preserve order.
    # Ties keep their leaf pitch; the common tie validator also checks spelling.
    if source['family'] == 'piano_grand_staff' and len(source['voices']) == 3:
        role_order = {'bass': 0, 'broken_chord': 1, 'melody': 2}
        for measure in source['measures']:
            events = [e for e in source['events'] if e['measure_index'] == measure['number'] and e['notes']]
            points = sorted({_ratio(e['onset']) for e in events} |
                {_ratio(e['onset']) + _ratio(e['duration']) for e in events})
            for point in points:
                active = [e for e in events if _ratio(e['onset']) <= point < _ratio(e['onset']) + _ratio(e['duration'])]
                for a in active:
                    for b in active:
                        if role_order[voice_map[a['voice_id']]['role']] < role_order[voice_map[b['voice_id']]['role']]:
                            require(max(n['sounding_midi'] for n in a['notes']) < min(n['sounding_midi'] for n in b['notes']),
                                'REGISTER_PLAN_SUSTAIN_ORDER')


def _validate_joint_material(source, context, full_parts, full_voices):
    """Bind full preserved material and independently check the visible events.

    A part keeps the whole declaration, grammar and register plan. Hidden rest
    flags are additionally checked against actual events by the complete-parent
    validation; views_graph binds this unchanged context to that exact parent.
    """
    from fractions import Fraction
    from score_data_generator.notation.register_feasibility import ratio
    parts = {p['part_id']: p for p in full_parts}
    owners = {v['voice_id']: v for v in full_voices}
    visible = {v['voice_id']: v for v in source['voices'] if v['voice_id'] in owners}
    require(all(all(v[k] == owners[identity][k] for k in ('voice_id', 'part_id', 'role'))
        for identity, v in visible.items()), 'REGISTER_JOINT_VISIBLE_OWNERS')
    for part in source['parts']:
        if part['part_id'] in parts:
            expected = parts[part['part_id']]
            require(all(part[k] == expected[k] for k in
                ('instrument_id', 'declared_range', 'transposition_semitones')), 'REGISTER_JOINT_VISIBLE_PARTS')
    require({b['voice_id'] for b in source['score_variation']['bars']
        if b['voice_id'] in owners} == set(owners), 'REGISTER_JOINT_WHOLE_VARIATION')
    cells = {(c['voice_id'], c['measure_index'], ratio(c['onset'])):
        (ratio(c['duration']), c['rest']) for c in context['cells']}
    # Full grammar Cells survive projection. Their durations bind all hidden
    # and visible temporal positions without importing the producer schedule.
    grammar = {}
    for cell in source['grammar_plan']['cells']:
        if cell['voice_id'] not in owners:
            continue
        onset = _ratio(cell['onset'])
        for duration in cell['durations']:
            base, dots = duration['base'], duration['dots']
            require(type(base) is int and base > 0 and type(dots) is int and 0 <= dots <= 3,
                'REGISTER_JOINT_NOTATED_DURATION')
            value = Fraction(2 ** (dots + 1) - 1, base * 2 ** dots)
            ratio_ = duration['tuplet_ratio']
            if ratio_ is not None:
                require(type(ratio_) is list and len(ratio_) == 2
                    and all(type(n) is int and n > 0 for n in ratio_), 'REGISTER_JOINT_TUPLET')
                value *= Fraction(ratio_[1], ratio_[0])
            key = cell['voice_id'], cell['measure_index'], onset
            require(key not in grammar, 'REGISTER_JOINT_GRAMMAR_DUPLICATE')
            grammar[key] = value
            onset += value
    lengths = {m['number']: _ratio(m['duration']) for m in source['measures']}
    require(all(key in cells and cells[key][0] == duration for key, duration in grammar.items()),
        'REGISTER_JOINT_GRAMMAR_TIMING')
    require(all(key in grammar or onset == 0 and duration == lengths[number] and rest
        for key, (duration, rest) in cells.items() for _, number, onset in (key,)),
        'REGISTER_JOINT_COMPLETE_GRAMMAR')
    actual = {}
    for event in source['events']:
        if event['voice_id'] not in owners:
            continue
        key = event['voice_id'], event['measure_index'], _ratio(event['onset'])
        require(key not in actual, 'REGISTER_JOINT_EVENT_DUPLICATE')
        actual[key] = (_ratio(event['duration']), not bool(event['notes']))
    require(actual == {key: value for key, value in cells.items() if key[0] in visible},
        'REGISTER_JOINT_ACTUAL_EVENT_TIMING')


def validate_requested(source, selected, request):
    require(('register_plan' in source) == (request is not None)
        and ('register_plan' in selected) == (request is not None), 'REGISTER_PLAN_REQUEST_PRESENCE')
    if request is None:
        validate_source(source)
        return
    require(source['register_plan']['policy'] == normalize_policy(request)
        and selected['register_plan'] == source['register_plan'], 'REGISTER_PLAN_REQUEST_BINDING')
    validate_source(source)
    if selected is not source:
        validate_source(selected)
