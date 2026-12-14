"""Independent source and request replay for a same-measure beat repeat.

Only the serialized score and request are read here. In particular this module
does not import the composer, typed Score, MEI writer, or native renderer.
"""
from fractions import Fraction

from score_data_generator.notation.beat_repeats import (
    ALGORITHM, POLICY, PRINT, V2_ALGORITHM, V2_POLICY, normalize_policy,
    selected_v2, metric_intervals, group_plan)

from .contract import canonical_digest, require
from .grouped_graph import _index, _ratio


_QUARTER = Fraction(1, 4)
_EIGHTH = Fraction(1, 8)


def repeat_policy(source):
    if "beat_repeats" not in source:
        return None
    value = source["beat_repeats"]
    require(type(value) is dict and set(value) == {"policy", "repeats"}, "BEAT_REPEAT_SOURCE_FIELDS")
    return normalize_policy(value["policy"], len(source.get("measures", [])))


def _event_music(event):
    value = {k: v for k, v in event.items()
        if k not in {"event_id", "source_event_id", "measure_index", "onset", "notes"}}
    value["notes"] = [{k: v for k, v in note.items() if k != "note_id"}
        for note in event["notes"]]
    return value


def _cell(bar, start):
    end = start + _QUARTER
    return [event for event in bar if start <= _ratio(event["onset"]) < end]


def _shape(cell, start, kind):
    actual = [(event["kind"], _ratio(event["onset"]) - start,
        _ratio(event["duration"]), len(event["notes"])) for event in cell]
    expected = ([('note', Fraction(0), _QUARTER, 1)] if kind == "quarter_note" else
        [('rest', Fraction(0), _EIGHTH, 0), ('note', _EIGHTH, _EIGHTH, 1)])
    return actual == expected


def _harmony_cover(harmonies, measure, start, end):
    candidates = [h for h in harmonies if h["anchor"]["measure_index"] == measure
        and _ratio(h["anchor"]["onset"]) <= start
        and end <= _ratio(h["anchor"]["onset"]) + _ratio(h["duration"])]
    require(len(candidates) == 1, "BEAT_REPEAT_HARMONY_PARTITION")
    return candidates[0]["harmony_id"]


def validate_repeat_source(source):
    policy = repeat_policy(source)
    if policy is None:
        return None
    if selected_v2(policy):
        return _validate_v2_source(source, policy)
    require(source.get('family') == 'lead_sheet' and source.get('view_projection') is None and all((source.get(k) is None for k in ('measure_repeats', 'grammar_plan', 'musical_notation', 'instrumentation', 'tablature', 'instrument_techniques', 'polyphony', 'rhythm_section', 'pedal_timeline', 'structured_harmony', 'piano_layout'))), 'BEAT_REPEAT_SOURCE_SCOPE')
    require(not source.get('grace_groups') and (not source.get('relations')) and (not source.get('notation_controls')) and (type(source.get('navigation')) is dict) and all((not source['navigation'].get(k) for k in ('repeats', 'endings', 'marks'))), 'BEAT_REPEAT_NOTATION_SCOPE')
    parts = _index(source.get('parts'), 'part_id', 'BEAT_REPEAT_PARTS')
    staves = _index(source.get('staves'), 'staff_id', 'BEAT_REPEAT_STAVES')
    voices = _index(source.get('voices'), 'voice_id', 'BEAT_REPEAT_VOICES')
    require(len(parts) == len(staves) == len(voices) == 1, 'BEAT_REPEAT_SINGLE_VOICE')
    part, staff, voice = (next(iter(parts.values())), next(iter(staves.values())), next(iter(voices.values())))
    require(part.get('sound_kind') == staff.get('sound_kind') == 'pitched' and part.get('transposition_semitones') == part.get('transposition_diatonic') == 0 and (staff.get('part_id') == voice.get('part_id') == part['part_id']) and (voice.get('semantic_staff_id') == staff['staff_id']) and (voice.get('number') == 1) and True, 'BEAT_REPEAT_OWNER_SCOPE')
    phrase = source.get('phrase_plan')
    require(type(phrase) is dict and type(phrase.get('voices')) is list and (len(phrase['voices']) == 1) and (phrase['voices'][0].get('register_direction') == 'none'), 'BEAT_REPEAT_REGISTER')
    measures = source.get('measures')
    require(type(measures) is list and 4 <= len(measures) <= 8, 'BEAT_REPEAT_LENGTH')
    _index(measures, 'measure_id', 'BEAT_REPEAT_MEASURE_IDS')
    require([m.get('number') for m in measures] == list(range(1, len(measures) + 1)) and all((type(m['number']) is int and m.get('kind') == 'complete' and (_ratio(m.get('duration')) == _ratio(m.get('nominal_duration')) == 1) for m in measures)), 'BEAT_REPEAT_COMPLETE_BARS')
    states = source.get('state_timeline')
    require(type(states) is list and len(states) == 1 and (states[0].get('staff_id') == staff['staff_id']) and (states[0].get('measure_index') == 1) and (_ratio(states[0].get('onset')) == 0) and (states[0].get('key_mode') == 'major') and (states[0].get('meter_display') == 'numeric') and (states[0].get('meter_count') == states[0].get('meter_unit') == 4), 'BEAT_REPEAT_FIXED_MAJOR_4_4')
    events = _index(source.get('events'), 'event_id', 'BEAT_REPEAT_EVENT_IDS')
    _index(source['events'], 'source_event_id', 'BEAT_REPEAT_SOURCE_EVENT_IDS')
    notes = _index([n for e in events.values() for n in e.get('notes', [])], 'note_id', 'BEAT_REPEAT_NOTE_IDS')
    bars = {}
    for number in range(1, len(measures) + 1):
        bar = sorted((e for e in events.values() if e.get('measure_index') == number), key=lambda e: _ratio(e.get('onset')))
        cursor = Fraction(0)
        for event in bar:
            require(event.get('kind') in {'note', 'rest', 'mrest'} and type(event.get('notes')) is list and (len(event['notes']) == int(event['kind'] == 'note')) and (event.get('semantic_staff_id') == event.get('display_staff_id') == staff['staff_id']) and (event.get('voice_id') == voice['voice_id']) and (event.get('sound_kind') == 'pitched') and (not event.get('beam_group_id')) and (not event.get('tuplet_group_id')) and (_ratio(event.get('onset')) == cursor) and (_ratio(event.get('duration')) > 0), 'BEAT_REPEAT_EVENT_PARTITION')
            cursor += _ratio(event['duration'])
        require(cursor == 1, 'BEAT_REPEAT_COMPLETE_VOICE')
        bars[number] = bar
    require(sum((len(bar) for bar in bars.values())) == len(events), 'BEAT_REPEAT_EVENT_MEASURES')
    harmonies = _index(source.get('harmonies'), 'harmony_id', 'BEAT_REPEAT_HARMONY_IDS')
    controls = source.get('time_controls')
    require(type(controls) is list and len(controls) <= 1, 'BEAT_REPEAT_INITIAL_TEMPO')
    for control in controls:
        require(control.get('kind') == 'tempo' and control.get('anchor', {}).get('measure_index') == 1 and (_ratio(control['anchor'].get('onset')) == 0) and (control.get('beat_unit') == 4) and (control.get('beat_dots') == 0), 'BEAT_REPEAT_INITIAL_TEMPO')
    rows = source['beat_repeats']['repeats']
    _index(rows, 'repeat_id', 'BEAT_REPEAT_RELATION_IDS')
    require(len(rows) == len(policy['targets']), 'BEAT_REPEAT_RELATION_COUNT')
    represented, antecedents = (set(), set())
    for row, target in zip(rows, policy['targets']):
        measure_number, beat = (target['measure_index'], target['beat_index'])
        before_at, after_at = (Fraction(beat - 2, 4), Fraction(beat - 1, 4))
        before, after = (_cell(bars[measure_number], before_at), _cell(bars[measure_number], after_at))
        require(_shape(before, before_at, target['source_cell']) and _shape(after, after_at, target['source_cell']), 'BEAT_REPEAT_CELL_SHAPE')
        left, right = ([e['event_id'] for e in before], [e['event_id'] for e in after])
        expected = {'repeat_id': f"brpt_{source['score_id']}_m{measure_number:03d}_b{beat}", 'part_id': part['part_id'], 'semantic_staff_id': staff['staff_id'], 'display_staff_id': staff['staff_id'], 'voice_id': voice['voice_id'], 'antecedent_measure_id': measures[measure_number - 1]['measure_id'], 'target_measure_id': measures[measure_number - 1]['measure_id'], 'antecedent_measure_number': measure_number, 'target_measure_number': measure_number, 'antecedent_onset': {'numerator': before_at.numerator, 'denominator': before_at.denominator}, 'target_onset': {'numerator': after_at.numerator, 'denominator': after_at.denominator}, 'effective_duration': {'numerator': 1, 'denominator': 4}, 'antecedent_event_ids': left, 'target_event_ids': right, 'event_correspondence': [{'antecedent_event_id': a, 'target_event_id': b} for a, b in zip(left, right)], 'source_cell': target['source_cell'], 'print_representation': PRINT}
        require(canonical_digest(row) == canonical_digest(expected), 'BEAT_REPEAT_ORDERED_RELATION')
        require(not set(left) & set(right) and (not set(left) & represented) and (not set(right) & (represented | antecedents)) and (row['repeat_id'] not in {*events, *notes}), 'BEAT_REPEAT_FRESH_IDS_OR_CHAIN')
        antecedents.update(left)
        represented.update(right)
        require(canonical_digest([_event_music(e) for e in before]) == canonical_digest([_event_music(e) for e in after]), 'BEAT_REPEAT_MUSICAL_EQUALITY')
        _harmony_cover(harmonies.values(), measure_number, before_at, after_at + _QUARTER)
    return {'status': 'PASSED', 'policy_id': POLICY, 'repeat_count': len(rows), 'quarter_beats': 4 * len(measures), 'represented_event_ids': sorted(represented), 'printed_playback': 'NOT_COMPUTED'}


def projected_repeat_component(source, part_ids):
    """The declared owner survives projection; its rows do not cross parts."""
    feature = source["beat_repeats"]
    return {"policy": feature["policy"], "repeats": [row for row in feature["repeats"]
        if row["part_id"] in part_ids]}


def _wire(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def _metric_cell(bar, start, end, prototype):
    rows = [event for event in bar if start <= _ratio(event["onset"]) < end]
    require(len(rows) == len(prototype), "BEAT_REPEAT_V2_PROTOTYPE_COUNT")
    cursor = start
    for event, item in zip(rows, prototype, strict=True):
        duration = sum((Fraction(1, item["base"] * 2**n)
            for n in range(item["dots"] + 1)), Fraction())
        require(event["kind"] == item["kind"] and _ratio(event["onset"]) == cursor
            and _ratio(event["duration"]) == duration
            and event.get("notated_duration") == {"base": item["base"], "dots": item["dots"], "tuplet_ratio": None}
            and not event.get("tuplet_group_id") and not event.get("simultaneous_hit_group_id")
            and not event.get("articulations"), "BEAT_REPEAT_V2_PROTOTYPE_MUSIC")
        cursor += duration
    require(cursor == end, "BEAT_REPEAT_V2_METRIC_DURATION")
    return rows


def _unit_music(rows, start, source):
    """Compare relative music and beam topology, not fresh group identifiers."""
    positions = {row["event_id"]: index for index, row in enumerate(rows)}
    tones = {note["note_id"]: [index, ordinal] for index, row in enumerate(rows)
        for ordinal, note in enumerate(row["notes"])}
    beams = {}
    for row in rows:
        identity = row.get("beam_group_id")
        if identity is None:
            continue
        members = [e["event_id"] for e in source["events"] if e.get("beam_group_id") == identity]
        require(set(members) <= set(positions), "BEAT_REPEAT_V2_BEAM_BOUNDARY")
        beams[identity] = [positions[member] for member in members]
    music = []
    for row in rows:
        value = _event_music(row)
        value["relative_onset"] = _wire(_ratio(row["onset"]) - start)
        if "beam_group_id" in value:
            value["beam_group_id"] = beams.get(row["beam_group_id"])
        music.append(value)
    relations = []
    actual_beams = set()
    for relation in source.get("relations", []):
        if not set(relation.get("event_ids", [])) & set(positions):
            continue
        require(relation.get("kind") == "beam" and relation.get("relation_id") in beams
            and set(relation["event_ids"]) <= set(positions)
            and set(relation.get("note_ids", [])) <= set(tones), "BEAT_REPEAT_V2_RELATION_WINDOW")
        require([positions[i] for i in relation["event_ids"]] == beams[relation["relation_id"]],
            "BEAT_REPEAT_V2_BEAM_MEMBERSHIP")
        value = {key: item for key, item in relation.items()
            if key not in {"relation_id", "event_ids", "note_ids", "breaks"}}
        value["event_ids"] = [positions[i] for i in relation["event_ids"]]
        value["note_ids"] = [tones[i] for i in relation.get("note_ids", [])]
        value["breaks"] = []
        for boundary in relation.get("breaks", []):
            require(boundary.get("after_event_id") in positions, "BEAT_REPEAT_V2_BEAM_BREAK_OWNER")
            value["breaks"].append({**boundary, "after_event_id": positions[boundary["after_event_id"]]})
        relations.append(value)
        actual_beams.add(relation["relation_id"])
    require(actual_beams == set(beams), "BEAT_REPEAT_V2_BEAM_RELATION_REQUIRED")
    return {"events": music, "relations": relations}


def _validate_windows(source, policy, staff_id, windows, events, offsets):
    """A relation crossing a window is protected even with both ends outside."""

    def absolute(number, onset):
        require(type(number) is int and number in offsets, 'BEAT_REPEAT_V2_ANCHOR_MEASURE')
        return offsets[number] + onset
    protected = [(absolute(number, start), absolute(number, end)) for number, start, end in windows]

    def intersects(start, end):
        return any((start < right and end > left for left, right in protected))

    def point_inside(number, onset, *, allow_start=False):
        at = absolute(number, onset)
        return any(((left < at if allow_start else left <= at) and at < right for left, right in protected))
    for state in source.get('state_timeline', []):
        if state.get('staff_id') == staff_id:
            require(not point_inside(state['measure_index'], _ratio(state['onset']), allow_start=True), 'BEAT_REPEAT_V2_STATE_WINDOW')
    for control in source.get('time_controls', []):
        anchor = control.get('anchor', {})
        if control.get('scope') == 'global' or anchor.get('part_id') == policy['part_id']:
            at = absolute(anchor.get('measure_index'), _ratio(anchor.get('onset')))
            require(not any((left <= at < right for left, right in protected)) or (at == 0 and control.get('kind') == 'tempo'), 'BEAT_REPEAT_V2_TIME_WINDOW')
    for technique in (source.get('instrument_techniques') or {}).get('states', []):
        anchor = technique.get('anchor', {})
        if anchor.get('part_id') == policy['part_id']:
            require(not point_inside(anchor['measure_index'], _ratio(anchor['onset']), allow_start=True), 'BEAT_REPEAT_V2_TECHNIQUE_WINDOW')
    for relation in [*source.get('relations', []), *source.get('notation_controls', [])]:
        ids = relation.get('event_ids', [])
        require(type(ids) is list and all((identity in events for identity in ids)), 'BEAT_REPEAT_V2_RELATION_EVENTS')
        local = [events[identity] for identity in ids if events[identity]['voice_id'] == policy['voice_id']]
        if not local or relation.get('kind') == 'beam':
            continue
        start = min((absolute(e['measure_index'], _ratio(e['onset'])) for e in local))
        end = max((absolute(e['measure_index'], _ratio(e['onset']) + _ratio(e['duration'])) for e in local))
        require(not intersects(start, end), 'BEAT_REPEAT_V2_RELATION_WINDOW')
    for group in source.get('grace_groups', []):
        event = events.get(group.get('anchor_event_id'))
        require(event is not None, 'BEAT_REPEAT_V2_GRACE_OWNER')
        if event['voice_id'] == policy['voice_id']:
            require(not point_inside(event['measure_index'], _ratio(event['onset'])), 'BEAT_REPEAT_V2_GRACE_WINDOW')


def _validate_v2_source(source, policy):
    rhythm_ids = set()
    repeat_source_id = source['score_id']
    if 'rhythm_slash' in source:
        from .rhythm_slash import validate_source, selected_event_ids
        validate_source(source)
        rhythm_ids = selected_event_ids(source)
        repeat_source_id = source['rhythm_slash']['origin_score_id']
    require(source.get('family') in {'lead_sheet', 'ensemble_score_bounded'} and all((source.get(key) is None for key in ('measure_repeats', 'tablature', 'polyphony', 'rhythm_section', 'pedal_timeline', 'piano_layout', 'temporal_domain'))) and True, 'BEAT_REPEAT_V2_SOURCE_SCOPE')
    navigation = source.get('navigation')
    require(type(navigation) is dict and all((not navigation.get(key) for key in ('repeats', 'endings', 'marks'))), 'BEAT_REPEAT_V2_NAVIGATION_CONFLICT')
    parts = _index(source.get('parts'), 'part_id', 'BEAT_REPEAT_PARTS')
    staves = _index(source.get('staves'), 'staff_id', 'BEAT_REPEAT_STAVES')
    voices = _index(source.get('voices'), 'voice_id', 'BEAT_REPEAT_VOICES')
    measures = source.get('measures')
    require(type(measures) is list and 4 <= len(measures) <= 32, 'BEAT_REPEAT_V2_LENGTH')
    _index(measures, 'measure_id', 'BEAT_REPEAT_MEASURE_IDS')
    require([m.get('number') for m in measures] == list(range(1, len(measures) + 1)) and all((type(m['number']) is int and m.get('kind') == 'complete' and (_ratio(m.get('duration')) == _ratio(m.get('nominal_duration')) > 0) for m in measures)), 'BEAT_REPEAT_COMPLETE_BARS')
    rows = source['beat_repeats']['repeats']
    _index(rows, 'repeat_id', 'BEAT_REPEAT_RELATION_IDS')
    if policy['part_id'] not in parts:
        projection = source.get('view_projection')
        require(type(projection) is dict and len(parts) == 1 and (projection.get('selected_part_ids') == list(parts)) and (policy['part_id'] in projection.get('source_part_ids', [])) and (policy['part_id'] not in projection['selected_part_ids']) and (rows == []), 'BEAT_REPEAT_PROJECTED_ABSENT_OWNER')
        return {'status': 'PASSED', 'policy_id': V2_POLICY, 'repeat_count': 0, 'quarter_beats': int(4 * sum((_ratio(m['duration']) for m in measures), Fraction())), 'represented_event_ids': [], 'printed_playback': 'NOT_COMPUTED'}
    part = parts[policy['part_id']]
    voice = voices.get(policy['voice_id'], {})
    staff = staves.get(voice.get('semantic_staff_id'), {})
    require(part.get('sound_kind') == staff.get('sound_kind') == 'pitched' and staff.get('part_id') == voice.get('part_id') == policy['part_id'] and (len([s for s in staves.values() if s.get('part_id') == policy['part_id']]) == 1) and (len([v for v in voices.values() if v.get('part_id') == policy['part_id']]) == 1) and True, 'BEAT_REPEAT_V2_SELECTED_OWNER')
    events = _index(source.get('events'), 'event_id', 'BEAT_REPEAT_EVENT_IDS')
    _index(source['events'], 'source_event_id', 'BEAT_REPEAT_SOURCE_EVENT_IDS')
    notes = _index([n for e in events.values() for n in e.get('notes', [])], 'note_id', 'BEAT_REPEAT_NOTE_IDS')
    states = [s for s in source.get('state_timeline', []) if s.get('staff_id') == staff['staff_id']]
    bars, intervals, offsets = ({}, {}, {})
    offset = Fraction()
    for measure in measures:
        number = measure['number']
        offsets[number] = offset
        offset += _ratio(measure['duration'])
        earlier = [s for s in states if (s['measure_index'], _ratio(s['onset'])) <= (number, Fraction())]
        require(earlier, 'BEAT_REPEAT_V2_METRIC_STATE')
        state = max(earlier, key=lambda s: (s['measure_index'], _ratio(s['onset'])))
        intervals[number] = metric_intervals((state['meter_count'], state['meter_unit']), len(measures), number, state.get('beat_groups'))
        require(intervals[number][-1][1] == _ratio(measure['duration']), 'BEAT_REPEAT_V2_METRIC_DURATION')
        bar = sorted((e for e in events.values() if e['voice_id'] == policy['voice_id'] and e['measure_index'] == number), key=lambda e: _ratio(e['onset']))
        cursor = Fraction()
        for event in bar:
            rhythm = event['event_id'] in rhythm_ids and event.get('kind') == 'rhythm'
            require(event.get('kind') in ({'rhythm'} if rhythm else {'note', 'rest', 'mrest'}) and type(event.get('notes')) is list and (len(event['notes']) == int(event['kind'] == 'note')) and (event.get('sound_kind') == ('unspecified' if rhythm else 'pitched')) and (event.get('semantic_staff_id') == event.get('display_staff_id') == staff['staff_id']) and all((n.get('sound_kind', 'pitched') == 'pitched' for n in event['notes'])) and (_ratio(event['onset']) == cursor) and (_ratio(event['duration']) > 0), 'BEAT_REPEAT_EVENT_PARTITION')
            cursor += _ratio(event['duration'])
        require(cursor == _ratio(measure['duration']), 'BEAT_REPEAT_COMPLETE_VOICE')
        bars[number] = bar
    require(sum(map(len, bars.values())) == sum((e['voice_id'] == policy['voice_id'] for e in events.values())), 'BEAT_REPEAT_EVENT_MEASURES')
    harmonies = [h for h in source.get('harmonies', []) if h.get('scope') == 'global' or h.get('anchor', {}).get('part_id') == policy['part_id']]
    expected, represented, windows = ([], set(), set())
    for target in policy['targets']:
        number, beat = (target['measure_index'], target['beat_index'])
        plan = group_plan(policy, intervals[number], number)
        root = plan[beat]['root']
        require(1 <= beat - root <= 3, 'BEAT_REPEAT_V2_CHAIN_LENGTH')
        before_at, before_end = intervals[number][beat - 2]
        after_at, after_end = intervals[number][beat - 1]
        prototype_at, prototype_end = intervals[number][root - 1]
        before = _metric_cell(bars[number], before_at, before_end, target['prototype'])
        after = _metric_cell(bars[number], after_at, after_end, target['prototype'])
        prototype = _metric_cell(bars[number], prototype_at, prototype_end, target['prototype'])
        left, right = ([e['event_id'] for e in before], [e['event_id'] for e in after])
        require(not set(left) & set(right) and (not set(right) & represented), 'BEAT_REPEAT_V2_FRESH_IDS')
        require(canonical_digest(_unit_music(before, before_at, source)) == canonical_digest(_unit_music(after, after_at, source)) == canonical_digest(_unit_music(prototype, prototype_at, source)), 'BEAT_REPEAT_MUSICAL_EQUALITY')
        require(not {e['beam_group_id'] for e in before if e.get('beam_group_id')} & {e['beam_group_id'] for e in after if e.get('beam_group_id')}, 'BEAT_REPEAT_V2_FRESH_BEAM_IDS')
        expected.append({'repeat_id': f'brpt_{repeat_source_id}_m{number:03d}_b{beat}', 'part_id': part['part_id'], 'semantic_staff_id': staff['staff_id'], 'display_staff_id': staff['staff_id'], 'voice_id': voice['voice_id'], 'antecedent_measure_id': measures[number - 1]['measure_id'], 'target_measure_id': measures[number - 1]['measure_id'], 'antecedent_measure_number': number, 'target_measure_number': number, 'antecedent_onset': _wire(before_at), 'target_onset': _wire(after_at), 'effective_duration': _wire(after_end - after_at), 'antecedent_event_ids': left, 'target_event_ids': right, 'event_correspondence': [{'antecedent_event_id': a, 'target_event_id': b} for a, b in zip(left, right, strict=True)], 'source_cell': 'metric_group', 'print_representation': PRINT, 'prototype_onset': _wire(prototype_at), 'prototype_event_ids': [e['event_id'] for e in prototype]})
        represented.update(right)
        windows.add((number, prototype_at, after_end))
        if harmonies:
            _harmony_cover(harmonies, number, prototype_at, after_end)
    require(canonical_digest(rows) == canonical_digest(expected), 'BEAT_REPEAT_ORDERED_RELATION')
    require(not {r['repeat_id'] for r in rows} & (set(events) | set(notes)), 'BEAT_REPEAT_V2_FRESH_IDS')
    _validate_windows(source, policy, staff['staff_id'], windows, events, offsets)
    return {'status': 'PASSED', 'policy_id': V2_POLICY, 'repeat_count': len(rows), 'quarter_beats': int(4 * offset), 'represented_event_ids': sorted(represented), 'printed_playback': 'NOT_COMPUTED'}


def validate_requested_repeats(source, selected, request):
    actual, projected = repeat_policy(source), repeat_policy(selected)
    require((actual is not None) == (request is not None), "BEAT_REPEAT_REQUEST_REQUIRED")
    if request is None:
        require(projected is None, "BEAT_REPEAT_UNREQUESTED_VIEW")
        return
    require(actual == normalize_policy(request, len(source["measures"])) == projected,
        "BEAT_REPEAT_REQUEST_BINDING")
    validate_repeat_source(source)
    if source is not selected:
        validate_repeat_source(selected)
        expected = source["beat_repeats"]
        if selected_v2(actual) and selected.get("view_projection") is not None:
            from .views_graph import validate_source_projection
            projection = validate_source_projection(source, selected)
            expected = projected_repeat_component(source, projection["selected_part_ids"])
        require(expected == selected["beat_repeats"], "BEAT_REPEAT_VIEW_BINDING")


def validate_origin_repeats(identity, parents):
    selected = [p["source_beat_repeats"] for p in parents if "source_beat_repeats" in p]
    if not selected:
        return
    for policy in selected:
        normalize_policy(policy)
    versions = {policy["policy_id"] for policy in selected}
    require(len(versions) == 1, "BEAT_REPEAT_MIXED_POLICY_ALGORITHM")
    expected = V2_ALGORITHM if versions == {V2_POLICY} else ALGORITHM
    require(type(identity.get("algorithms")) is dict
        and identity["algorithms"].get("beat_repeats") == expected,
        "BEAT_REPEAT_SOURCE_ALGORITHM_BINDING")
