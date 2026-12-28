"""Independent portable source ownership for the optional piano texture plan."""
from fractions import Fraction
from .contract import require


def validate_polyphony_source(semantic):
    from .piano_display import music_source
    semantic = music_source(semantic)
    plan = semantic.get("polyphony")
    if plan is None:
        return None
    from .accompaniment_patterns import is_accompaniment, validate_accompaniment_source
    if is_accompaniment(plan):
        return validate_accompaniment_source(semantic)
    varied = (type(plan) is dict and type(plan.get("policy")) is dict
        and plan["policy"].get("policy_id") == "sustained-piano-polyphony-v3")
    require(type(plan) is dict and set(plan) == {"policy", "part_id", "voice_roles", "windows"}
        | ({"phrase_variation"} if varied else set()),
        "POLYPHONY_PLAN_FIELDS")
    policy = plan["policy"]
    require(type(policy) is dict and set(policy) == {"policy_id", "texture", "piano_voice_count", "fast_base",
        "climax_64", "partial_ties", "chord_size", "min_fast_per_mille", "min_overlap_per_mille"}
        and policy["policy_id"] in {"sustained-piano-polyphony-v1", "sustained-piano-polyphony-v2", "sustained-piano-polyphony-v3"}
        and policy["texture"] in {"melody_arpeggio_bass", "chordal_melody", "cross_staff_run"}
        and type(policy["piano_voice_count"]) is int and policy["piano_voice_count"] in {3, 4}
        and type(policy["fast_base"]) is int and policy["fast_base"] in {16, 32}
        and type(policy["chord_size"]) is int and 2 <= policy["chord_size"] <= 5
        and all(type(policy[k]) is bool for k in ("climax_64", "partial_ties"))
        and all(type(policy[k]) is int and policy[k] == 750 for k in ("min_fast_per_mille", "min_overlap_per_mille")),
        "POLYPHONY_POLICY")
    require(semantic["family"] in {"piano_grand_staff", "piano_vocal"}
        and semantic.get("grammar_plan") is not None, "POLYPHONY_COMMON_PIANO_GRAMMAR")
    parts = {p["part_id"]: p for p in semantic["parts"]}
    if plan["part_id"] not in parts:
        projection = semantic.get("view_projection")
        require(projection is not None and plan["part_id"] not in projection["selected_part_ids"],
            "POLYPHONY_MISSING_SOURCE_PART")
        return None
    part = parts[plan["part_id"]]
    staves = {s["staff_id"] for s in semantic["staves"] if s["part_id"] == plan["part_id"]}
    voices = {v["voice_id"]: v for v in semantic["voices"] if v["part_id"] == plan["part_id"]}
    require(part["instrument_id"] == "piano" and len(staves) == 2
        and len(voices) == policy["piano_voice_count"], "POLYPHONY_PIANO_STREAM_TOPOLOGY")
    bindings = plan["voice_roles"]
    require(type(bindings) is list and len(bindings) == len(voices)
        and all(type(r) is dict and set(r) == {"voice_id", "role"} for r in bindings)
        and {r["voice_id"] for r in bindings} == set(voices)
        and {r["role"] for r in bindings} == ({"melody", "arpeggio", "bass", "inner"} if len(voices) == 4 else {"melody", "arpeggio", "bass"}),
        "POLYPHONY_VOICE_ROLE_BINDING")
    expected = {"melody": "melody", "arpeggio": "broken_chord", "bass": "bass", "inner": "support"}
    require(all(voices[r["voice_id"]]["role"] == expected[r["role"]] for r in bindings), "POLYPHONY_SEMANTIC_ROLE")
    events = [e for e in semantic["events"] if e["voice_id"] in voices]
    require(all(e["semantic_staff_id"] in staves and e["display_staff_id"] in staves for e in events),
        "POLYPHONY_DISPLAY_MUST_REMAIN_IN_PIANO_PART")
    if varied:
        _validate_phrase_realization(semantic, plan, events, voices)
    elif policy["policy_id"] == "sustained-piano-polyphony-v2":
        _validate_meter_realization(semantic,plan,events,voices)
    else:
        require(all((s["meter_count"],s["meter_unit"])==(4,4) for s in semantic["state_timeline"]),
            "POLYPHONY_V1_COMMON_TIME")
    if policy["climax_64"]:
        require(any(e["notes"] and e["notated_duration"]["base"] == 64 for e in events), "POLYPHONY_CLIMAX_SOURCE_MISSING")
    if policy["partial_ties"]:
        by_event = {e["event_id"]: e for e in events}
        tied = [r for r in semantic["relations"] if r["kind"] == "tie" and all(i in by_event for i in r["event_ids"])]
        require(any(all(by_event[i]["kind"] == "chord" and len(by_event[i]["notes"]) >= 2
            for i in r["event_ids"]) and len(r["note_ids"]) == 2 for r in tied), "POLYPHONY_PARTIAL_CHORD_TIE_MISSING")
    from .music_density import validate_polyphony_density
    observed = validate_polyphony_density(semantic)
    _validate_texture_realization(semantic, plan, events)
    return observed


def _ratio(value):
    return Fraction(value["numerator"], value["denominator"])


def _bar_domain(semantic, number, voice):
    from score_data_generator.notation.register_plan import window_for

    active = [h for h in semantic['harmonies'] if h['anchor']['measure_index'] == number]
    require(len(active) == 1 and not _ratio(active[0]['anchor']['onset'])
            and _ratio(active[0]['duration']) == _ratio(semantic['measures'][number-1]['duration']),
            'SUSTAINED_HARMONIC_CLOCK')
    window = window_for(semantic.get('register_plan'), voice, number)
    require(window is not None, 'SUSTAINED_MISSING_REGISTER')
    return active[0], window


def _check_held_chords(semantic, selection, rows, number, voice):
    """Rebuild the diatonic candidate set, tie owner and fresh chord at each attack."""
    from .grammar_plan import _active, _pitch_class, _signature
    from score_data_generator.notation.phrase_variation import held_chord
    from score_data_generator.notation.structured_harmony import BASE_DEGREES

    phrase = next(p for p in semantic['grammar_plan']['phrases']
                  if p['voice_id'] == voice and p['start_measure'] <= number <= p['end_measure'])
    harmony, window = _bar_domain(semantic, number, voice)
    root = _pitch_class(harmony['root_step'], harmony['root_alter'])
    lo, hi = window['written_min'], window['written_max']
    staff = rows[0]['semantic_staff_id']
    fifths = _active(semantic['state_timeline'], staff, number, Fraction(0))['key_fifths']
    letters = 'cdefgab'
    domain = set()
    for degree, interval in BASE_DEGREES[harmony['quality']]:
        step = letters[(letters.index(harmony['root_step']) + degree - 1) % 7]
        pitch_class = _pitch_class(step, _signature(step, fifths))
        for midi in range(lo + (root + interval - lo) % 12, hi+1, 12):
            spelled = midi + (pitch_class - midi + 6) % 12 - 6
            if lo <= spelled <= hi:
                domain.add(spelled)
    ties = {tuple(r['event_ids']): r['note_ids'] for r in semantic['relations']
            if r['kind'] == 'tie' and r['voice_id'] == voice}
    prior = held = None
    history = ()
    for event in rows:
        if not event['notes']:
            prior = None
            continue
        onset = _ratio(event['onset'])
        leaves = {n['sounding_midi']: n['note_id'] for n in event['notes']}
        actual = tuple(sorted(leaves))
        if held is None:
            held = actual[0]
            domain.add(held)
        require(held in leaves and len(leaves) == len(event['notes']), 'SUSTAINED_HELD_CHORD_LEAF')
        if prior is not None:
            require(ties.get((prior_id, event['event_id'])) == [previous_leaf, leaves[held]],
                    'SUSTAINED_HELD_CHORD_TIE')
            cadence = (phrase['cadence'] != 'continuation' and number == phrase['end_measure']
                       and onset + _ratio(event['duration']) == _ratio(harmony['duration']))
            if not cadence:
                direction = phrase['motive_degrees'][int(onset * 4) % 4]
                require(held_chord(selection, number, onset, domain, held, prior, direction,
                                   preceding=history[:-1]) == actual,
                        'SUSTAINED_HELD_CHORD_PATH')
        history = (*history[-2:], actual)
        prior, prior_id, previous_leaf = actual, event['event_id'], leaves[held]


def sustained_bass_notes(source):
    """Reconstruct a precise exception to root-only accompaniment per event.

    Use the actual scale, phrase boundaries and instrument windows on the
    wire. Ordinary basses, written inversions and the first structural
    member in each harmony keep their existing pitch and time rules.
    """
    from .grammar_plan import _pitch_class
    from score_data_generator.notation.phrase_variation import low_figure, moving_pedal
    from score_data_generator.notation.structured_harmony import BASE_DEGREES
    selection = source.get('score_variation')
    if not moving_pedal(selection):
        return {}
    require('polyphony' in source and source['family']=='piano_grand_staff'
            and 'pitch_motion' not in source, 'SUSTAINED_BASS_AUTHORITY')
    tracks = [v['voice_id'] for v in source['voices'] if v['role']=='bass']
    require(len(tracks)==1,'SUSTAINED_BASS_COUNT')
    voice, = tracks
    cadences = {p['end_measure'] for p in source['grammar_plan']['phrases']
                if p['voice_id']==voice and p['cadence']!='continuation'}
    roots = {h['anchor']['measure_index']: _pitch_class(h['bass_step'] or h['root_step'],
        h['bass_alter'] if h['bass_step'] else h['root_alter']) for h in source['harmonies']}
    expected = {}
    for number, root in roots.items():
        harmony, window = _bar_domain(source, number, voice)
        if harmony['bass_step'] is not None:
            continue
        members = {(root + value) % 12 for _,value in BASE_DEGREES[harmony['quality']]}
        pitches = [p for p in range(window['written_min'],window['written_max']+1) if p%12 in members]
        local = sorted((e for e in source['events'] if e['voice_id']==voice
                       and e['measure_index']==number and e['notes']),key=lambda e:_ratio(e['onset']))
        times = tuple(_ratio(e['onset']) for e in local)
        require(times and len(set(times))==len(times), 'SUSTAINED_BASS_CLOCK')
        path = low_figure(selection,number,times,pitches,window['center_midi'],root,
                          None if number in cadences else roots.get(number+1))
        for e, at in zip(local,times,strict=True):
            pitch = path[at]
            require([n['sounding_midi'] for n in e['notes']]==[pitch] and pitch%12 in members
                    and (at!=times[0] and (at!=times[-1] or number not in cadences)
                         or pitch%12==root), 'SUSTAINED_BASS_PATH')
            expected[e['event_id']] = pitch
    return expected


def _check_broken_line(semantic, selection, phrase, cells, rows, number, voice, melody_voice):
    """Derive every legal pitch from the wire, never from a chosen path."""
    from .grammar_plan import _pitch_class
    from score_data_generator.notation.phrase_variation import arpeggio_motion
    from score_data_generator.notation.structured_harmony import BASE_DEGREES
    harmony, window = _bar_domain(semantic, number, voice)
    root = _pitch_class(harmony['root_step'], harmony['root_alter'])
    allowed = {(root + interval) % 12 for _, interval in BASE_DEGREES[harmony['quality']]}
    domain = [midi for midi in range(window['written_min'], window['written_max']+1)
              if midi % 12 in allowed]
    from score_data_generator.notation.phrase_texture import automatic_sustained_register
    melody = []
    if automatic_sustained_register(selection):
        for upper in semantic['events']:
            if upper['voice_id'] != melody_voice or upper['measure_index'] != number or not upper['notes']:
                continue
            at = _ratio(upper['onset'])
            melody.append((at, at + _ratio(upper['duration']),
                           min(n['sounding_midi'] for n in upper['notes'])))
        # Read actual events for an independent temporal order check before
        # reconstructing the chosen path. A tie does not free a pitch.
        for row in rows:
            start = _ratio(row['onset'])
            end = start + _ratio(row['duration'])
            require(all(upper - note['sounding_midi'] >= 3
                        for a,b,upper in melody if not (b <= start or end <= a)
                        for note in row['notes']), 'SUSTAINED_TIMED_ORDER')
    path = arpeggio_motion(selection, phrase, number, cells, domain, window['center_midi'],
                           melody=melody)
    actual = [(_ratio(e['onset']), tuple(n['sounding_midi'] for n in e['notes']))
              for e in rows if e['notes']]
    require(actual == [(t, (midi,)) for t, midi in path.items()], 'SUSTAINED_ARPEGGIO_PATH')


def _validate_phrase_realization(semantic, plan, events, voices):
    """Reconstruct selected cells and check actual source independently of events' producer."""
    from score_data_generator.notation.phrase_variation import resolve, planned_cells, cell_duration, rapid, pulse_rows
    from score_data_generator.contracts.json_codec import canonical_json_bytes
    grammar = semantic["grammar_plan"]["policy"]
    realized = resolve(semantic["seed"], grammar.get("phrase_variation"), controlled=semantic.get('score_variation',{}).get('policy'))
    require(canonical_json_bytes(plan["phrase_variation"]) == canonical_json_bytes(realized),
        "POLYPHONY_V3_REALIZED_SELECTION")
    meters = {(s["meter_count"], s["meter_unit"]) for s in semantic["state_timeline"]}
    require(len(meters) == 1 and next(iter(meters)) in {(3, 4), (4, 4), (6, 8)}
        and semantic["family"] == "piano_grand_staff" and len(semantic["parts"]) == 1
        and all(s["key_mode"] == "major" and ("state_context" in grammar or s["key_fifths"] == 0
            and s["concert_key_fifths"] == 0) for s in semantic["state_timeline"]), "POLYPHONY_V3_CLOSED_FRAME")
    if "state_context" in grammar:
        from .state_context import validate_state_context_source
        validate_state_context_source(semantic)
    meter = next(iter(meters))
    groups = [3, 3] if meter == (6, 8) else [1] * meter[0]
    require(grammar["beat_groups"] == groups and all(s["beat_groups"] == groups
        for s in semantic["state_timeline"]), "POLYPHONY_V3_METRIC_GROUPS")
    measures = {m["number"]: m for m in semantic["measures"]}
    require(list(measures) == list(range(1, 9)) and all(m["kind"] == "complete"
        and _ratio(m["duration"]) == Fraction(*meter) and _ratio(m["nominal_duration"]) == Fraction(*meter)
        for m in measures.values()), "POLYPHONY_V3_COMPLETE_DURATION")
    roles = {row["role"]: row["voice_id"] for row in plan["voice_roles"]}
    expected_windows = [{**w, "fast_voice_id": roles["arpeggio"],
        "support_voice_ids": [row["voice_id"] for row in plan["voice_roles"] if row["role"] != "arpeggio"]}
        for w in realized["rapid_windows"]]
    require(plan["windows"] == expected_windows, "POLYPHONY_V3_WINDOW_PLACEMENT")
    relations = semantic["relations"]
    expected_beams, expected_tuplets = [], []
    controlled = semantic.get('score_variation', {}).get('policy')
    from score_data_generator.notation.phrase_variation import sustained_clock
    follow_line = sustained_clock(controlled)
    pulses = pulse_rows(controlled, meter, roles)
    for role, voice in roles.items():
        for number in measures:
            target = "rhythm:tuplet_3_2" if role == "melody" and number == 1 and "rhythm:tuplet_3_2" in grammar["rhythm_targets"] else None
            cells = planned_cells(role, number, meter, plan["policy"], realized, target=target,
                controlled=controlled, rows=pulses)
            local = sorted((e for e in events if e["voice_id"] == voice and e["measure_index"] == number),
                key=lambda e: _ratio(e["onset"]))
            expected_count = sum(len(cell[0]) for cell in cells)
            require(len(local) == expected_count, "POLYPHONY_V3_PLANNED_EVENT_COUNT")
            ordinal, cursor = 0, Fraction(0)
            for cell in cells:
                durations, rests, beam = cell
                members = []
                for index, (base, dots, ratio) in enumerate(durations):
                    event = local[ordinal]; ordinal += 1
                    duration = cell_duration((((base, dots, ratio),), (), False))
                    require(_ratio(event["onset"]) == cursor and _ratio(event["duration"]) == duration
                        and event["notated_duration"] == {"base": base, "dots": dots,
                            "tuplet_ratio": list(ratio) if ratio else None}
                        and (event["kind"] == "rest" and event["notes"] == [] if index in rests else
                            event["kind"] in {"note", "chord"} and bool(event["notes"])), "POLYPHONY_V3_PLANNED_CELL_REALIZATION")
                    members.append(event["event_id"]); cursor += duration
                if beam and len(members) > 1:
                    expected_beams.append(members)
                if durations[0][2] is not None:
                    expected_tuplets.append((members, list(durations[0][2])))
            require(cursor == Fraction(*meter), "POLYPHONY_V3_VOICE_CLOSURE")
            if follow_line and role == 'arpeggio':
                _check_broken_line(semantic, controlled, realized, cells, local, number, voice, roles['melody'])
            if (follow_line and role == 'melody' and plan['policy']['partial_ties']
                    and 'state_context' not in grammar):
                _check_held_chords(semantic, controlled, local, number, voice)
    # Reconstruct supplementary runs from the actual time line first. Only
    # those proven IDs are outside the exact cell-allocated beam contract.
    from .accompaniment_patterns import ordinary_beam_ids
    supplemental = ordinary_beam_ids(semantic)
    actual_beams = [r["event_ids"] for r in relations if r["kind"] == "beam"
                    and r["voice_id"] in voices and r["relation_id"] not in supplemental]
    actual_tuplets = [(r["event_ids"], r["ratio"]) for r in relations if r["kind"] == "tuplet" and r["voice_id"] in voices]
    require(sorted(actual_beams) == sorted(expected_beams) and sorted(actual_tuplets) == sorted(expected_tuplets),
        "POLYPHONY_V3_PLANNED_RELATION_MEMBERSHIP")
    _, lower = sorted(semantic["staves"], key=lambda s: s["number"])
    for event in events:
        home = voices[event["voice_id"]]["semantic_staff_id"]
        expected_display = lower["staff_id"] if event["voice_id"] == roles["arpeggio"] and (
            plan["policy"]["texture"] == "cross_staff_run" and rapid(realized, event["measure_index"])
            and int(_ratio(event["onset"]) * 8) % 2 == 0) else home
        require(event["display_staff_id"] == expected_display, "POLYPHONY_V3_MOTION_DISPLAY_SCOPE")
    grace_measure = realized["grace_measure"]
    declaration = semantic.get("musical_notation") or {}
    explicit_grace = "grace_selection" in declaration
    if explicit_grace:
        from score_data_generator.notation.span_context import check_selection, normalize_grace_selection
        check_selection(declaration)
        selected = normalize_grace_selection(declaration["grace_selection"])
        require(grace_measure is None, "PHRASE_GRACE_DUAL_AUTHORITY")
        grace_measure = selected["measure_index"]
    graces = semantic["grace_groups"]
    require(len(graces) == int(grace_measure is not None), "POLYPHONY_V3_PLANNED_GRACE_COUNT")
    if graces:
        grace = graces[0]
        anchor = next(e for e in events if e["voice_id"] == roles["melody"]
            and e["measure_index"] == grace_measure and _ratio(e["onset"]) == 0)
        require(grace["anchor_event_id"] == anchor["event_id"] and grace["placement"] == "before"
            and grace["slashed"] is True and grace["performance_policy"] == "NOT_COMPUTED_PERFORMANCE"
            and len(grace["notes"]) == 2 and all(n["notated_duration"] == {
                "base": 16, "dots": 0, "tuplet_ratio": None} for n in grace["notes"]), "POLYPHONY_V3_NONMETRICAL_GRACE")
        a, b = (n["written_pitch"] for n in grace["notes"])
        index = lambda p: p["octave"] * 7 + "cdefgab".index(p["step"])
        require(b == anchor["notes"][0]["written_pitch"] and index(a) + 1 == index(b), "POLYPHONY_V3_GRACE_APPROACH")
        if explicit_grace:
            incoming = {r["note_ids"][-1] for r in relations if r["kind"] == "tie"}
            require(anchor["notes"] and anchor["notes"][0]["note_id"] not in incoming
                and anchor["semantic_staff_id"] == anchor["display_staff_id"], "PHRASE_GRACE_FRESH_HOME_STAFF_ANCHOR")
            from .grammar_plan import _active, _signature
            state = _active(semantic["state_timeline"], anchor["display_staff_id"], grace_measure, Fraction(0))
            require(a["alter"] == _signature(a["step"], state["key_fifths"]), "PHRASE_GRACE_STATE_SPELLING")
            part = next(p for p in semantic["parts"] if p["part_id"] == plan["part_id"])
            for note in grace["notes"]:
                pitch = note["written_pitch"]
                midi = 12 * (pitch["octave"] + 1) + {"c":0,"d":2,"e":4,"f":5,"g":7,"a":9,"b":11}[pitch["step"]] + pitch["alter"]
                require(note["sounding_midi"] == midi + part["transposition_semitones"], "PHRASE_GRACE_SOUNDING_PITCH")
    burst = [e for e in events if e["notated_duration"]["base"] == 64]
    if plan["policy"]["climax_64"]:
        require(burst and {e["measure_index"] for e in burst} == {realized["burst_measure"]}
            and all(e["voice_id"] == roles["arpeggio"] and e["notes"] for e in burst)
            and sum((_ratio(e["duration"]) for e in burst), Fraction(0)) <= Fraction(1, 4), "POLYPHONY_V3_ONE_BOUNDED_BURST")
    else:
        require(not burst, "POLYPHONY_V3_UNREQUESTED_BURST")


def _validate_meter_realization(semantic,plan,events,voices):
    """Independently bind v2's metric cells to actual source time and beams."""
    states=semantic["state_timeline"]
    meters={(s["meter_count"],s["meter_unit"]) for s in states}
    require(len(meters)==1 and next(iter(meters)) in {(3,4),(6,8)},"POLYPHONY_V2_METER")
    meter=next(iter(meters)); groups=[1,1,1] if meter==(3,4) else [3,3]
    require(all(s["beat_groups"]==groups for s in states)
        and semantic["grammar_plan"]["policy"]["beat_groups"]==groups,"POLYPHONY_V2_METRIC_GROUPS")
    measures={m["number"]:m for m in semantic["measures"]}
    require(all(m["kind"]=="complete" and _ratio(m["duration"])==Fraction(*meter)
        and _ratio(m["nominal_duration"])==Fraction(*meter) for m in measures.values()),"POLYPHONY_V2_COMPLETE_DURATION")
    expected=[(start,start+3) for start in range(1,len(measures)-2,6)]
    require([(w["start_measure"],w["end_measure"]) for w in plan["windows"]]==expected,"POLYPHONY_V2_WINDOW_PLACEMENT")
    for voice in voices:
        for number,measure in measures.items():
            rows=sorted((e for e in events if e["voice_id"]==voice and e["measure_index"]==number),key=lambda e:_ratio(e["onset"]))
            cursor=Fraction(0)
            for event in rows:
                require(_ratio(event["onset"])==cursor,"POLYPHONY_V2_VOICE_CLOSURE")
                cursor+=_ratio(event["duration"])
            require(cursor==_ratio(measure["duration"]),"POLYPHONY_V2_VOICE_CLOSURE")
    boundaries=[]; cursor=Fraction(0)
    for group in groups[:-1]:
        cursor+=Fraction(group,meter[1]); boundaries.append(cursor)
    fast=next(row["voice_id"] for row in plan["voice_roles"] if row["role"]=="arpeggio")
    by_id={e["event_id"]:e for e in semantic["events"]}
    melody=next(row["voice_id"] for row in plan["voice_roles"] if row["role"]=="melody")
    anchors=[next(e for e in events if e["voice_id"]==melody and e["measure_index"]==start and _ratio(e["onset"])==0)
        for start,_ in expected]
    graces=semantic["grace_groups"]
    require(len(graces)==len(anchors) and {g["anchor_event_id"] for g in graces}=={e["event_id"] for e in anchors},
        "POLYPHONY_V2_PHRASE_GRACE_ANCHORS")
    for grace in graces:
        anchor=by_id[grace["anchor_event_id"]]
        require(grace["placement"]=="before" and grace["slashed"] is True
            and grace["performance_policy"]=="NOT_COMPUTED_PERFORMANCE" and len(grace["notes"])==2
            and all(n["notated_duration"]=={"base":16,"dots":0,"tuplet_ratio":None} for n in grace["notes"]),
            "POLYPHONY_V2_NONMETRICAL_GRACE_GROUP")
        pitches=[n["written_pitch"] for n in grace["notes"]]
        def diatonic(p): return p["octave"]*7+"cdefgab".index(p["step"])
        require(pitches[1]==anchor["notes"][0]["written_pitch"] and diatonic(pitches[0])+1==diatonic(pitches[1]),
            "POLYPHONY_V2_GRACE_APPROACH")
    for relation in semantic["relations"]:
        if relation["kind"] not in {"beam","tuplet"}: continue
        members=[by_id[i] for i in relation["event_ids"]]
        # All tuplets, plus the actual fast-role beams, retain one metric group.
        if relation["kind"]=="beam" and relation["voice_id"]!=fast: continue
        require(members and len({e["measure_index"] for e in members})==1,"POLYPHONY_V2_METRIC_RELATION_BAR")
        start=min(_ratio(e["onset"]) for e in members)
        end=max(_ratio(e["onset"])+_ratio(e["duration"]) for e in members)
        require(not any(start<b<end for b in boundaries),"POLYPHONY_V2_METRIC_RELATION_BOUNDARY")


def _validate_texture_realization(semantic, plan, events):
    """Bind each requested axis to real events in every sustained phrase."""
    policy = plan["policy"]
    roles = {r["role"]: r["voice_id"] for r in plan["voice_roles"]}
    by_id = {e["event_id"]: e for e in events}
    measures = {m["number"]: m for m in semantic["measures"]}
    beams = [r for r in semantic["relations"] if r["kind"] == "beam"]
    ties = [r for r in semantic["relations"] if r["kind"] == "tie"]
    incoming_ties = {r["note_ids"][-1] for r in ties}
    chordal = policy["texture"] == "chordal_melody" or policy["partial_ties"]
    for window in plan["windows"]:
        require(window["fast_voice_id"] == roles["arpeggio"], "POLYPHONY_FAST_ROLE_REALIZATION")
        numbers = set(range(window["start_measure"], window["end_measure"] + 1))
        fast = [e for e in events if e["voice_id"] == roles["arpeggio"] and e["measure_index"] in numbers]
        melody = [e for e in events if e["voice_id"] == roles["melody"] and e["measure_index"] in numbers and e["notes"]]
        require(melody and all(len(e["notes"]) == (policy["chord_size"] if chordal else 1)
            and e["kind"] == ("chord" if chordal else "note") for e in melody), "POLYPHONY_MELODY_CHORD_CARDINALITY")
        for number in sorted(numbers):
            local = [e for e in fast if e["measure_index"] == number and e["notes"]]
            base_time = sum((_ratio(e["duration"]) for e in local
                if e["notated_duration"]["base"] == policy["fast_base"]), Fraction(0))
            require(base_time * 4 >= _ratio(measures[number]["duration"]) * 3,
                "POLYPHONY_REQUESTED_FAST_BASE_REALIZATION")
            if policy["texture"] == "cross_staff_run":
                ids = {e["event_id"] for e in local}
                mixed = [r for r in beams if r["voice_id"] == roles["arpeggio"]
                    and len(r["event_ids"]) >= 2 and set(r["event_ids"]) <= ids
                    and all(by_id[i]["beam_group_id"] == r["relation_id"] for i in r["event_ids"])
                    and len({by_id[i]["display_staff_id"] for i in r["event_ids"]}) == 2
                    and len({by_id[i]["semantic_staff_id"] for i in r["event_ids"]}) == 1]
                require(mixed, "POLYPHONY_CROSS_STAFF_PHRASE_REALIZATION")
            else:
                require(all(e["display_staff_id"] == e["semantic_staff_id"] for e in local),
                    "POLYPHONY_UNREQUESTED_CROSS_STAFF_PHRASE")
        if policy["climax_64"] and (policy["policy_id"] != "sustained-piano-polyphony-v3"
                or plan["phrase_variation"]["burst_measure"] in numbers):
            climax = sum((_ratio(e["duration"]) for e in fast if e["notes"]
                and e["notated_duration"]["base"] == 64), Fraction(0))
            limit=Fraction(1,8) if policy["policy_id"]=="sustained-piano-polyphony-v2" else Fraction(1,4)
            require(0 < climax <= limit, "POLYPHONY_SHORT_CLIMAX_PER_PHRASE")
        if policy["partial_ties"]:
            ids = {e["event_id"] for e in melody}
            partial = [r for r in ties if len(r["event_ids"]) == 2 and set(r["event_ids"]) <= ids
                and len(r["note_ids"]) == 2
                and any(n["note_id"] not in incoming_ties for n in by_id[r["event_ids"][-1]]["notes"])]
            require(partial, "POLYPHONY_FRESH_LEAVES_WITH_PARTIAL_TIE_PER_PHRASE")
