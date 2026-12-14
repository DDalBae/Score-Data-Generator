"""Independent exact-time and requested provenance checks for bar meter changes."""
from fractions import Fraction

from score_data_generator.notation.meter_timeline import POLICY, GROUPED_POLICY, CONTEXT_POLICY, GROUPED_METERS, normalize_timeline
from score_data_generator.notation.sectional_form import selected_v2, normalize as normalize_form
from score_data_generator.notation.metric_segments import POLICY as SEGMENTED_POLICY
from .contract import canonical_digest, require
from .grouped_graph import _index, _ratio as _source_ratio


def _ratio(value):
    result = _source_ratio(value)
    require(value == {"numerator": result.numerator, "denominator": result.denominator},
        "METER_TIMELINE_CANONICAL_RATIONAL")
    return result


def _wire(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def timeline_policy(source):
    """Omission requires no extra legacy source structure; explicit null rejects."""
    plan = source.get("grammar_plan")
    policy = plan.get("policy") if type(plan) is dict else None
    if type(policy) is not dict or "meter_timeline" not in policy:
        return None
    value = policy["meter_timeline"]
    require(value == normalize_timeline(value,
        **({'section_form': policy['section_form'], 'measure_count': len(source['measures'])}
            if selected_v2(policy) else {})), "METER_TIMELINE_POLICY_CANONICAL")
    return value


def validate_request_envelope(request):
    metric = type(request) is dict and type(request.get("policy")) is dict and request["policy"].get("policy_id") in {CONTEXT_POLICY, SEGMENTED_POLICY}
    segmented = metric and request['policy']['policy_id'] == SEGMENTED_POLICY
    grouped = metric or type(request) is dict and type(request.get("policy")) is dict and request["policy"].get("policy_id") == GROUPED_POLICY
    long_form = selected_v2(request)
    require(type(request) is dict and set(request) == {"policy", "initial_meter", "measure_count"}
        | ({"initial_groups"} if grouped else set()) | ({'section_form'} if long_form else set()),
        "METER_TIMELINE_REQUEST_FIELDS")
    if long_form:
        require(metric and request['section_form'] == normalize_form(request['section_form'], request['measure_count']),
            'METER_TIMELINE_REQUEST_SECTION_FORM')
    require(type(request["initial_meter"]) is list and len(request["initial_meter"]) == 2
        and all(type(n) is int for n in request["initial_meter"])
        and tuple(request["initial_meter"]) in (GROUPED_METERS if grouped else ((3, 4), (4, 4)))
        and type(request["measure_count"]) is int and (4 <= request['measure_count'] <= 128 if long_form else
            4 <= request['measure_count'] <= 32 if segmented else
            request["measure_count"] in {8, 16, 32} if metric else 4 <= request["measure_count"] <= (8 if grouped else 16)),
        "METER_TIMELINE_REQUEST_SCOPE")
    require(request["policy"] == normalize_timeline(request["policy"],
        initial_meter=request["initial_meter"], measure_count=request["measure_count"],
        **({"initial_groups": request["initial_groups"]} if grouped else {}),
        **({'section_form': request['section_form']} if long_form else {})),
        "METER_TIMELINE_REQUEST_CANONICAL")
    return request


def validate_origin_meter_timeline(identity, parents):
    selected = [p["source_meter_timeline"] for p in parents if "source_meter_timeline" in p]
    if not selected:
        return  # A mixed run may export only legacy parents.
    for request in selected:
        validate_request_envelope(request)
    algorithms = identity.get("algorithms")
    if type(algorithms) is dict and algorithms.get("dispatch") == "composable-music-v1":
        for parent in parents:
            request = parent.get("source_meter_timeline")
            if request is None:
                continue
            stages = parent.get("source_composition", {}).get("resolved_music", {}).get("stages", [])
            rows = [s for s in stages if s.get("stage_id") == "meter"]
            require(request["policy"]["policy_id"] in {GROUPED_POLICY, CONTEXT_POLICY, SEGMENTED_POLICY} and rows == [{
                "stage_id": "meter", "algorithm": request["policy"]["policy_id"], "owner": "notation.meter_timeline",
                "requires": ["frame"], "produces": ["metric_context"]}], "METER_TIMELINE_SOURCE_ALGORITHM_BINDING")
        return
    require(type(algorithms) is dict and algorithms.get("meter_timeline") == POLICY,
        "METER_TIMELINE_SOURCE_ALGORITHM_BINDING")


def validate_requested_meter_timeline(source, selected, request):
    actual, projected = timeline_policy(source), timeline_policy(selected)
    require((actual is not None) == (request is not None), "METER_TIMELINE_REQUEST_REQUIRED")
    if request is None:
        require(projected is None, "METER_TIMELINE_UNREQUESTED_VIEW")
        return
    validate_request_envelope(request)
    require(actual == request["policy"] and projected == actual, "METER_TIMELINE_REQUEST_BINDING")
    for score in (source,) if selected is source else (source, selected):
        grammar = score['grammar_plan']['policy']
        require(selected_v2(grammar) == selected_v2(request)
            and (not selected_v2(request) or grammar['section_form'] == request['section_form']),
            'METER_TIMELINE_REQUEST_SECTION_FORM_BINDING')
        result = validate_meter_timeline_source(score)
        require(result["initial_meter"] == request["initial_meter"]
            and (request["policy"]["policy_id"] not in {GROUPED_POLICY, CONTEXT_POLICY, SEGMENTED_POLICY} or
                 score["grammar_plan"]["policy"]["beat_groups"] == request["initial_groups"])
            and len(result["measure_starts"]) == request["measure_count"],
            "METER_TIMELINE_REQUEST_INITIAL_OR_LENGTH")


def validate_meter_timeline_source(source):
    """Reconstruct state changes, complete bars and their exact prefix sums."""
    from .piano_display import music_source
    source = music_source(source)
    from score_data_generator.notation.metric_rhythm import selected
    if selected(source):
        from .metric_rhythm import validate_states
        return validate_states(source)
    timeline = timeline_policy(source)
    if timeline is None:
        return None
    from .rhythm_slash import selected_event_ids, validate_source as validate_rhythm_slash
    slash_ids = selected_event_ids(source)
    if slash_ids:
        validate_rhythm_slash(source)
    grammar = source['grammar_plan']['policy']
    from .tonal_context import selected as tonal_selected, validate_tonal_source
    tonal = tonal_selected(source)
    if tonal:
        validate_tonal_source(source)
    minor = not tonal and grammar.get('mode') == 'minor' and (source.get('composition', {}).get('policy_id') == 'composable-music-v1')
    if minor:
        from score_data_generator.notation.composable_minor import check_source
        check_source(source)
    grouped = timeline['policy_id'] == GROUPED_POLICY
    from score_data_generator.notation.accompaniment_patterns import METERED_POLICY
    from score_data_generator.notation.phrase_continuity import METERED_POLICY as CONTINUITY_V2
    polyphony = source.get('polyphony')
    if 'voicing' in source:
        from score_data_generator.notation.voicing import normalize_policy as normalize_voicing
        normalize_voicing(source['voicing']['policy'], source['structured_harmony']['policy'])
    metered = type(polyphony) is dict and type(polyphony.get('policy')) is dict and (polyphony['policy'].get('policy_id') == (('grouped-piano-accompaniment-v2' if 'voicing' in source else 'grouped-piano-accompaniment-v1') if grouped else METERED_POLICY))
    continuity = grammar.get('continuity')
    require(not metered or (type(continuity) is dict and continuity.get('policy_id') == ('role-aware-phrase-continuity-v3' if grouped else CONTINUITY_V2)), 'METER_TIMELINE_COMBINED_CONTINUITY')
    require(not grouped or (metered and source.get('composition', {}).get('policy_id') == 'composable-music-v1'), 'GROUPED_METER_COMPOSITION_REQUIRED')
    selected_points = grouped and bool(source.get('musical_notation'))
    if selected_points:
        from score_data_generator.notation.composable_expressions import check_source
        check_source(source)
    excluded = ('tablature', 'rhythm_section', 'pedal_timeline', 'instrument_techniques', 'instrumentation') + (() if selected_points else ('musical_notation',)) + (() if metered else ('polyphony', 'structured_harmony'))
    projection = source.get('view_projection')
    from .ossia import complete_piano_view
    ossia_piano_view = metered and complete_piano_view(source)
    require(source.get('family') == ('piano_grand_staff' if metered else 'lead_sheet') and (projection is None or ossia_piano_view) and all((source.get(name) is None for name in excluded)), 'METER_TIMELINE_SOURCE_SCOPE')
    require(grammar.get('policy_id') == 'planned-tonal-rhythm-v1' and (grammar.get('mode') == 'major' and grammar.get('minor_policy') == 'natural' or minor or tonal) and (grammar.get('meter_display') == 'numeric') and (grammar.get('pickup_duration') is None) and (tonal or grammar.get('key_changes') == []) and (grammar.get('midbar_clef') is False) and (not set(grammar) & ({'mixed_tuplet', 'nested_tuplet', 'tuplet_presentation'} | (set() if metered else {'continuity'}))), 'METER_TIMELINE_GRAMMAR_SCOPE')
    targets = grammar.get('rhythm_targets')
    require(type(targets) is list and all((type(t) is str and (not t.startswith('rhythm:tuplet_')) and (t != 'relation:tie') for t in targets)) and (not metered or targets == []), 'METER_TIMELINE_RHYTHM_SCOPE')
    require(not source.get('grace_groups') and type(source.get('navigation')) is dict and all((not source['navigation'].get(k) for k in ('repeats', 'endings', 'marks'))), 'METER_TIMELINE_NAVIGATION_SCOPE')
    parts = _index(source.get('parts'), 'part_id', 'METER_TIMELINE_PART_IDS')
    staves = _index(source.get('staves'), 'staff_id', 'METER_TIMELINE_STAFF_IDS')
    voices = _index(source.get('voices'), 'voice_id', 'METER_TIMELINE_VOICE_IDS')
    require(len(parts) == 1 and (len(staves), len(voices)) == ((2, 3) if metered else (1, 1)), 'METER_TIMELINE_PIANO_SCOPE' if metered else 'METER_TIMELINE_MONOPHONIC_SCOPE')
    part, staff, voice = (next(iter(parts.values())), next(iter(staves.values())), next(iter(voices.values())))
    require(part.get('sound_kind') == 'pitched' and all((type(part.get(k)) is int and part[k] == 0 for k in ('transposition_semitones', 'transposition_diatonic'))) and all((s.get('part_id') == part['part_id'] and s.get('sound_kind') == 'pitched' and (type(s.get('number')) is int) for s in staves.values())) and ([s['number'] for s in staves.values()] == list(range(1, len(staves) + 1))) and all((v.get('part_id') == part['part_id'] and v.get('semantic_staff_id') in staves and (type(v.get('number')) is int) for v in voices.values())), 'METER_TIMELINE_OWNER_SCOPE')
    if metered:
        upper, lower = staves
        require(part.get('instrument_id') == 'piano' and [(v['semantic_staff_id'], v['number'], v.get('role')) for v in voices.values()] == [(upper, 1, 'melody'), (lower if 'piano_layout' in source else upper, 2, 'broken_chord'), (lower, 1, 'bass')], 'METER_TIMELINE_PIANO_VOICE_TOPOLOGY')
    else:
        require(voice['semantic_staff_id'] == staff['staff_id'] and voice['number'] == 1 and (voice.get('role') == 'melody'), 'METER_TIMELINE_OWNER_SCOPE')
    phrase_plan = source.get('phrase_plan')
    require(type(phrase_plan) is dict, 'METER_TIMELINE_PHRASE_PLAN')
    phrase_voices = phrase_plan.get('voices')
    require(type(phrase_voices) is list and len(phrase_voices) == len(voices) and all((type(v) is dict and v.get('register_direction') == 'none' for v in phrase_voices)) and ([v.get('voice_id') for v in phrase_voices] == list(voices)), 'METER_TIMELINE_NORMAL_REGISTER')
    measures = source.get('measures')
    require(type(measures) is list and 4 <= len(measures) <= (8 if grouped else 16) and all((type(m) is dict and type(m.get('number')) is int for m in measures)) and ([m['number'] for m in measures] == list(range(1, len(measures) + 1))), 'METER_TIMELINE_MEASURE_NUMBERS')
    _index(measures, 'measure_id', 'METER_TIMELINE_MEASURE_IDS')
    states = source.get('state_timeline')
    state_map = _index(states, 'state_id', 'METER_TIMELINE_STATE_IDS')
    positions = [1, *(c['measure_index'] for c in timeline['changes'])]
    require(tonal or (len(states) == (len(timeline['changes']) + 1) * len(staves) and all((type(s.get('measure_index')) is int and _ratio(s.get('onset')) == 0 for s in states)) and ([(s.get('staff_id'), s['measure_index']) for s in states] == [(identity, number) for number in positions for identity in staves])), 'METER_TIMELINE_STATE_POSITIONS')
    initial_states = {s['staff_id']: s for s in states if s['measure_index'] == 1}
    first = initial_states[staff['staff_id']]
    state_fields = {'state_id', 'measure_index', 'onset', 'staff_id', 'clef_shape', 'clef_line', 'key_fifths', 'meter_count', 'meter_unit', 'transposition_semitones', 'transposition_diatonic', 'key_mode', 'minor_policy', 'concert_key_fifths', 'beat_groups', 'meter_display'}
    for identity, start in initial_states.items():
        clef = ('F', 4) if metered and staves[identity]['number'] == 2 else ('G', 2)
        require(set(start) == state_fields and all((type(start.get(k)) is int for k in ('meter_count', 'meter_unit', 'key_fifths', 'concert_key_fifths', 'clef_line', 'transposition_semitones', 'transposition_diatonic'))) and (start.get('key_mode') == grammar['mode'] and start.get('minor_policy') == grammar['minor_policy'] if minor or tonal else start.get('key_mode') == 'major' and start.get('minor_policy') == 'natural') and (start.get('meter_display') == 'numeric') and ((start.get('clef_shape'), start['clef_line']) == clef) and (start['key_fifths'] == start['concert_key_fifths'] == first['key_fifths']) and (start['transposition_semitones'] == start['transposition_diatonic'] == 0) and ((start['meter_count'], start['meter_unit']) == (first['meter_count'], first['meter_unit'])), 'METER_TIMELINE_INITIAL_STATE')
    initial = [first['meter_count'], first['meter_unit']]
    require(timeline == normalize_timeline(timeline, initial_meter=initial, measure_count=len(measures), **{'initial_groups': grammar.get('beat_groups')} if grouped else {}), 'METER_TIMELINE_ACTIVE_POLICY')
    groups = grammar.get('beat_groups')
    require(type(groups) is list and groups and all((type(g) is int and g > 0 for g in groups)) and (sum(groups) == initial[0]) and (not metered or grouped or groups == [1] * initial[0]) and all((type(s.get('beat_groups')) is list and all((type(g) is int for g in s['beat_groups'])) and (s['beat_groups'] == groups) for s in initial_states.values())), 'METER_TIMELINE_INITIAL_GROUPS')
    change_fields = {'state_id', 'measure_index', 'meter_count', 'meter_unit', 'beat_groups'}
    changes = {c['measure_index']: c for c in timeline['changes']}
    for state in [] if tonal else states[len(staves):]:
        change = changes[state['measure_index']]
        preserved = {k: v for k, v in initial_states[state['staff_id']].items() if k not in change_fields}
        require(set(state) == state_fields and canonical_digest({k: v for k, v in state.items() if k not in change_fields}) == canonical_digest(preserved) and (type(state.get('meter_count')) is int) and (type(state.get('meter_unit')) is int) and ([state['meter_count'], state['meter_unit']] == change['meter']) and (state.get('beat_groups') == (change['beat_groups'] if grouped else [1] * change['meter'][0])) and all((type(g) is int for g in state['beat_groups'])), 'METER_TIMELINE_CHANGED_STATE')
    starts, lengths, boundaries = ([], {}, {})
    cursor = Fraction(0)
    for measure in measures:
        number = measure['number']
        state = max((s for s in states if s['staff_id'] == staff['staff_id'] and s['measure_index'] <= number), key=lambda s: s['measure_index'])
        duration = Fraction(state['meter_count'], state['meter_unit'])
        require(measure.get('kind') == 'complete' and measure.get('display_number') == str(number) and (_ratio(measure.get('duration')) == _ratio(measure.get('nominal_duration')) == duration), 'METER_TIMELINE_COMPLETE_DURATION')
        lengths[number] = duration
        points, beat = ({Fraction(0)}, Fraction(0))
        for group in state['beat_groups']:
            beat += Fraction(group, state['meter_unit'])
            points.add(beat)
        boundaries[number] = points
        starts.append({'measure_index': number, 'meter': [state['meter_count'], state['meter_unit']], 'start': _wire(cursor), 'duration': _wire(duration), 'state_id': state['state_id']})
        cursor += duration
    events = _index(source.get('events'), 'event_id', 'METER_TIMELINE_EVENT_IDS')
    for event in events.values():
        rhythm_only = event['event_id'] in slash_ids and event.get('kind') == 'rhythm'
        chord_size = 4 if 'voicing' in source else 3
        if event.get('kind') == 'chord' and source.get('voicing', {}).get('policy', {}).get('policy_id') == 'constrained-spelled-voicing-v2':
            from score_data_generator.notation.constrained_voicing import slot_for
            rows = [h for h in source['structured_harmony']['policy']['events'] if h['measure_index'] == event['measure_index'] and Fraction(*h['onset']) <= _ratio(event['onset']) < Fraction(*h['onset']) + Fraction(*h['duration'])]
            require(len(rows) == 1, 'METER_CONSTRAINED_HARMONY_SLOT')
            chord_size = len(slot_for(source['voicing']['policy'], event['voice_id'], rows[0]['event_id'])['occurrences'])
        require(type(event.get('measure_index')) is int and event['measure_index'] in lengths and (event.get('voice_id') in voices) and (event.get('semantic_staff_id') == event.get('display_staff_id') == voices[event['voice_id']]['semantic_staff_id']) and (event.get('sound_kind') == ('unspecified' if rhythm_only else 'pitched')) and (event.get('tuplet_group_id') is None) and (rhythm_only or event.get('kind') in ({'note', 'rest', 'chord'} if metered else {'note', 'rest', 'mrest'})) and (type(event.get('notes')) is list) and (len(event['notes']) == (chord_size if event['kind'] == 'chord' else 1 if event['kind'] == 'note' else 0)), 'METER_TIMELINE_EVENT_SCOPE')
        require(_ratio(event.get('onset')) >= 0 and _ratio(event.get('duration')) > 0, 'METER_TIMELINE_EVENT_TIME')
    for identity in voices:
        for number in lengths:
            local = sorted((e for e in events.values() if e['measure_index'] == number and e['voice_id'] == identity), key=lambda e: _ratio(e['onset']))
            end = Fraction(0)
            for event in local:
                require(_ratio(event['onset']) == end, 'METER_TIMELINE_VOICE_PARTITION')
                end += _ratio(event['duration'])
            require(end == lengths[number], 'METER_TIMELINE_VOICE_PARTITION')
    harmonies = _index(source.get('harmonies'), 'harmony_id', 'METER_TIMELINE_HARMONY_IDS')
    from .harmony_response import response_selection
    response = response_selection(source)
    for harmony in harmonies.values():
        anchor = harmony.get('anchor')
        require(type(anchor) is dict and type(anchor.get('measure_index')) is int and (anchor['measure_index'] in lengths) and (anchor.get('staff_id') == staff['staff_id']) and (anchor.get('part_id') == part['part_id']) and (harmony.get('semantic_policy') in ((None, 'structured-harmony-v1', 'structured-harmony-extensions-v1', *(['structured-harmony-timeline-v1'] if grammar.get('tonal_context', {}).get('policy_id') in ('tonal-sections-v2', 'tonal-sections-v3') else [])) if grouped else (None, 'structured-harmony-v1') if metered else (None,))) and (not metered or response or harmony.get('harmony_kind') != 'no_chord'), 'METER_TIMELINE_HARMONY_OWNER')
        start, duration = (_ratio(anchor.get('onset')), _ratio(harmony.get('duration')))
        require(duration > 0 and (not grouped or duration >= Fraction(1, 4)) and (start in boundaries[anchor['measure_index']]) and (start + duration in boundaries[anchor['measure_index']]), 'METER_TIMELINE_HARMONY_BEAT_BOUNDARY')
    for number in lengths:
        end = Fraction(0)
        local = sorted((h for h in harmonies.values() if h['anchor']['measure_index'] == number), key=lambda h: _ratio(h['anchor']['onset']))
        require(not grouped or 1 <= len(local) <= 3, 'GROUPED_HARMONY_INTERVAL_COUNT')
        for harmony in local:
            require(_ratio(harmony['anchor']['onset']) == end, 'METER_TIMELINE_HARMONY_PARTITION')
            end += _ratio(harmony['duration'])
        require(end == lengths[number], 'METER_TIMELINE_HARMONY_PARTITION')
    for relation in source.get('relations', []):
        require(relation.get('kind') not in ({'tuplet', 'tie'} if metered else {'tuplet'}), 'METER_TIMELINE_TUPLET_SCOPE')
        if relation.get('kind') != 'beam':
            continue
        ids = relation.get('event_ids')
        require(type(ids) is list and len(ids) >= 2 and (len(ids) == len(set(ids))) and all((i in events for i in ids)), 'METER_TIMELINE_BEAM_MEMBERS')
        members = [events[i] for i in ids]
        number = members[0]['measure_index']
        start, end = (_ratio(members[0]['onset']), _ratio(members[-1]['onset']) + _ratio(members[-1]['duration']))
        member_voice = members[0]['voice_id']
        require(all((e['measure_index'] == number and e['voice_id'] == member_voice and (e.get('beam_group_id') == relation.get('relation_id')) for e in members)) and relation.get('staff_id') == voices[member_voice]['semantic_staff_id'] and (relation.get('voice_id') == member_voice) and all((_ratio(a['onset']) + _ratio(a['duration']) == _ratio(b['onset']) for a, b in zip(members, members[1:]))) and (not any((start < beat < end for beat in boundaries[number]))), 'METER_TIMELINE_BEAM_BOUNDARY')
    controls = source.get('time_controls', [])
    require(type(controls) is list and all((type(c) is dict for c in controls)), 'METER_TIMELINE_TIME_CONTROLS')
    tempos = [c for c in controls if c.get('kind') == 'tempo']
    if 'tempo_timeline' in source:
        from .tempo_curve import selected as curve_selected, validate_curve_source
        if curve_selected(source):
            validate_curve_source(source)
        else:
            from score_data_generator.notation.tempo_timeline import validate_source
            validate_source(source)
    else:
        require(len(tempos) <= 1 and all((type(c.get('beat_unit')) is int and type(c.get('beat_dots')) is int and ((c['beat_unit'], c['beat_dots']) in ({(4, 0), (8, 0), (4, 1)} if grouped else {(4, 0)})) and (type(c.get('anchor')) is dict) and (type(c['anchor'].get('measure_index')) is int) and (c['anchor']['measure_index'] == 1) and (_ratio(c['anchor'].get('onset')) == 0) for c in tempos)), 'METER_TIMELINE_FIXED_QUARTER_TEMPO')
    for control in controls:
        anchor = control.get('anchor')
        require(type(anchor) is dict and type(anchor.get('measure_index')) is int and (anchor['measure_index'] in lengths) and (anchor.get('staff_id') == staff['staff_id']) and (anchor.get('part_id') == part['part_id']) and (0 <= _ratio(anchor.get('onset')) < lengths[anchor['measure_index']]), 'METER_TIMELINE_TIME_CONTROL_BOUNDARY')
    result = {'status': 'PASSED', 'policy_id': timeline['policy_id'], 'initial_meter': initial, 'measure_starts': starts, 'total_duration': _wire(cursor), 'quarter_beats': _wire(cursor * 4), 'state_ids': list(state_map), 'midi_meta_events': 'NOT_COMPUTED'}
    if 'tempo_timeline' in source:
        from .tempo_curve import selected as curve_selected
        if curve_selected(source):
            from .tempo_curve import timing_projection
        else:
            from score_data_generator.notation.tempo_timeline import timing_projection
        result['tempo_timeline'] = timing_projection(source)
    if metered:
        result.update({'source_profile': polyphony['policy']['policy_id'], 'staff_state_bindings': [{'staff_id': s['staff_id'], 'measure_index': s['measure_index'], 'state_id': s['state_id']} for s in states]})
    return result
