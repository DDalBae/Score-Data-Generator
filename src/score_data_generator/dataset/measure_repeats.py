"""Independent source and request joins for previous-measure repeats.

This reader imports no composer, typed Score, native or image dependency.
It reconstructs equality from actual musical payloads, never a saved pass flag.
"""
from score_data_generator.contracts.score_schema import score_profile
from fractions import Fraction
from score_data_generator.notation.measure_repeats import (
    POLICY, ALGORITHM, PRINT, V2_POLICY, V2_ALGORITHM, V3_POLICY, V3_ALGORITHM, PRINT_TWO, normalize_policy)
from .contract import require, canonical_digest
from .grouped_graph import _index, _ratio


def repeat_policy(source):
    if "measure_repeats" not in source:
        return None
    value = source["measure_repeats"]
    require(type(value) is dict and set(value) == {"policy", "repeats"}, "MEASURE_REPEAT_SOURCE_FIELDS")
    return normalize_policy(value["policy"], len(source.get("measures", [])))


def _event_music(event):
    value = {k: v for k, v in event.items() if k not in {"event_id", "source_event_id", "measure_index", "notes"}}
    value["notes"] = [{k: v for k, v in note.items() if k != "note_id"} for note in event["notes"]]
    return value


def _harmony_music(harmony):
    return {**{k: v for k, v in harmony.items() if k not in {"harmony_id", "anchor"}},
        "anchor": {k: v for k, v in harmony["anchor"].items() if k != "measure_index"}}


def _validate_v1_source(source):
    policy = repeat_policy(source)
    if policy is None:
        return None
    require(source.get('family') == 'lead_sheet' and source.get('view_projection') is None and all((source.get(k) is None for k in ('beat_repeats', 'grammar_plan', 'musical_notation', 'instrumentation', 'tablature', 'instrument_techniques', 'polyphony', 'rhythm_section', 'pedal_timeline', 'structured_harmony'))), 'MEASURE_REPEAT_SOURCE_SCOPE')
    require(not source.get('grace_groups') and (not source.get('notation_controls')) and (not source.get('relations')) and (type(source.get('navigation')) is dict) and all((not source['navigation'].get(k) for k in ('repeats', 'endings', 'marks'))), 'MEASURE_REPEAT_NOTATION_SCOPE')
    parts = _index(source.get('parts'), 'part_id', 'MEASURE_REPEAT_PARTS')
    staves = _index(source.get('staves'), 'staff_id', 'MEASURE_REPEAT_STAVES')
    voices = _index(source.get('voices'), 'voice_id', 'MEASURE_REPEAT_VOICES')
    require(len(parts) == len(staves) == len(voices) == 1, 'MEASURE_REPEAT_SINGLE_VOICE')
    part, staff, voice = (next(iter(parts.values())), next(iter(staves.values())), next(iter(voices.values())))
    require(part.get('sound_kind') == staff.get('sound_kind') == 'pitched' and part.get('transposition_semitones') == part.get('transposition_diatonic') == 0 and (staff.get('part_id') == voice.get('part_id') == part['part_id']) and (voice.get('semantic_staff_id') == staff['staff_id']) and (voice.get('number') == 1) and True, 'MEASURE_REPEAT_OWNER_SCOPE')
    phrase = source.get('phrase_plan')
    require(type(phrase) is dict and type(phrase.get('voices')) is list and (len(phrase['voices']) == 1) and (phrase['voices'][0].get('register_direction') == 'none'), 'MEASURE_REPEAT_REGISTER')
    measures = source.get('measures')
    require(type(measures) is list and 4 <= len(measures) <= 12, 'MEASURE_REPEAT_LENGTH')
    _index(measures, 'measure_id', 'MEASURE_REPEAT_MEASURE_IDS')
    require([m.get('number') for m in measures] == list(range(1, len(measures) + 1)) and all((type(m['number']) is int and m.get('kind') == 'complete' and (_ratio(m.get('duration')) == _ratio(m.get('nominal_duration')) == 1) for m in measures)), 'MEASURE_REPEAT_COMPLETE_BARS')
    states = source.get('state_timeline')
    require(type(states) is list and len(states) == 1 and (states[0].get('staff_id') == staff['staff_id']) and (states[0].get('measure_index') == 1) and (_ratio(states[0].get('onset')) == 0) and (states[0].get('key_mode') == 'major') and (states[0].get('meter_display') == 'numeric') and (states[0].get('meter_count') == states[0].get('meter_unit') == 4), 'MEASURE_REPEAT_FIXED_MAJOR_4_4')
    events = _index(source.get('events'), 'event_id', 'MEASURE_REPEAT_EVENT_IDS')
    _index(source['events'], 'source_event_id', 'MEASURE_REPEAT_SOURCE_EVENT_IDS')
    notes = _index([n for e in events.values() for n in e.get('notes', [])], 'note_id', 'MEASURE_REPEAT_NOTE_IDS')
    bars = {}
    for number in range(1, len(measures) + 1):
        bar = sorted((e for e in events.values() if e.get('measure_index') == number), key=lambda e: _ratio(e.get('onset')))
        end = Fraction(0)
        for event in bar:
            require(event.get('kind') in {'note', 'rest', 'mrest'} and type(event.get('notes')) is list and (len(event['notes']) == int(event['kind'] == 'note')) and (event.get('semantic_staff_id') == event.get('display_staff_id') == staff['staff_id']) and (event.get('voice_id') == voice['voice_id']) and (event.get('sound_kind') == 'pitched') and (not event.get('beam_group_id')) and (not event.get('tuplet_group_id')) and (_ratio(event.get('onset')) == end) and (_ratio(event.get('duration')) > 0), 'MEASURE_REPEAT_EVENT_PARTITION')
            end += _ratio(event['duration'])
        require(end == 1, 'MEASURE_REPEAT_COMPLETE_VOICE')
        bars[number] = bar
    require(sum((len(b) for b in bars.values())) == len(events), 'MEASURE_REPEAT_EVENT_MEASURES')
    harmonies = _index(source.get('harmonies'), 'harmony_id', 'MEASURE_REPEAT_HARMONY_IDS')
    rows = source['measure_repeats']['repeats']
    _index(rows, 'repeat_id', 'MEASURE_REPEAT_RELATION_IDS')
    require(len(rows) == len(policy['measures']), 'MEASURE_REPEAT_RELATION_COUNT')
    for row, target in zip(rows, policy['measures']):
        before, after = (bars[target - 1], bars[target])
        require(any((e['notes'] for e in before)) and len(before) == len(after), 'MEASURE_REPEAT_ALL_REST_OR_COUNT')
        left, right = ([e['event_id'] for e in before], [e['event_id'] for e in after])
        expected = {'repeat_id': f"mrpt_{source['score_id']}_m{target:03d}", 'antecedent_measure_id': measures[target - 2]['measure_id'], 'target_measure_id': measures[target - 1]['measure_id'], 'antecedent_measure_number': target - 1, 'target_measure_number': target, 'staff_id': staff['staff_id'], 'voice_id': voice['voice_id'], 'antecedent_event_ids': left, 'target_event_ids': right, 'event_correspondence': [{'antecedent_event_id': a, 'target_event_id': b} for a, b in zip(left, right)], 'effective_duration': {'numerator': 1, 'denominator': 1}, 'print_representation': PRINT}
        require(canonical_digest(row) == canonical_digest(expected), 'MEASURE_REPEAT_ORDERED_RELATION')
        require(not set(left) & set(right) and row['repeat_id'] not in {*events, *notes}, 'MEASURE_REPEAT_FRESH_IDS')
        require(canonical_digest([_event_music(e) for e in before]) == canonical_digest([_event_music(e) for e in after]), 'MEASURE_REPEAT_MUSICAL_EQUALITY')
        local = [[h for h in harmonies.values() if h['anchor']['measure_index'] == n] for n in (target - 1, target)]
        require(local[0] and canonical_digest([_harmony_music(h) for h in local[0]]) == canonical_digest([_harmony_music(h) for h in local[1]]), 'MEASURE_REPEAT_HARMONY_EQUALITY')
    pairs = {m for n in policy['measures'] for m in (n - 1, n)}
    for control in source.get('time_controls', []):
        anchor = control.get('anchor', {})
        require(anchor.get('measure_index') not in pairs or (anchor['measure_index'] == 1 and _ratio(anchor.get('onset')) == 0 and (control.get('kind') == 'tempo')), 'MEASURE_REPEAT_LOCAL_TIME_CONTROL_SCOPE')
    return {'status': 'PASSED', 'policy_id': POLICY, 'repeat_count': len(rows), 'quarter_beats': 4 * len(measures)}


def _fraction_wire(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def _state_music(state):
    return {key: value for key, value in state.items()
        if key not in {"state_id", "measure_index", "onset"}}


def _bar_sound(rows):
    return [{key: value for key, value in _event_music(row).items()
        if key not in {"beam_group_id", "tuplet_group_id", "simultaneous_hit_group_id", "articulations"}}
        for row in rows]


def _block_music(rows, all_events, relations, controls=()):
    """Compare values and group membership while keeping identities independent."""
    first = rows[0]["measure_index"]
    event_positions = {row["event_id"]: index for index, row in enumerate(rows)}
    note_positions = {note["note_id"]: [index, ordinal] for index, row in enumerate(rows)
        for ordinal, note in enumerate(row["notes"])}
    group_fields = ("beam_group_id", "tuplet_group_id", "simultaneous_hit_group_id")
    groups = {field: {} for field in group_fields}
    for field in group_fields:
        for row in rows:
            identity = row.get(field)
            if identity is None:
                continue
            members = [event["event_id"] for event in all_events if event.get(field) == identity]
            require(set(members) <= set(event_positions), "MEASURE_REPEAT_GROUP_BLOCK_BOUNDARY")
            groups[field][identity] = [event_positions[member] for member in members]
    values = []
    for row in rows:
        value = _event_music(row)
        value["measure_offset"] = row["measure_index"] - first
        for field in group_fields:
            if field in row:
                value[field] = None if row[field] is None else groups[field][row[field]]
        values.append(value)
    local_relations = []
    for relation in relations:
        if not set(relation.get("event_ids", [])) & set(event_positions):
            continue
        require(relation.get("kind") in {"beam", "tuplet"}
            and set(relation["event_ids"]) <= set(event_positions)
            and set(relation.get("note_ids", [])) <= set(note_positions),
            "MEASURE_REPEAT_RELATION_BLOCK_CONFLICT")
        value = {key: item for key, item in relation.items()
            if key not in {"relation_id", "event_ids", "note_ids", "breaks"}}
        value["event_ids"] = [event_positions[identity] for identity in relation["event_ids"]]
        value["note_ids"] = [note_positions[identity] for identity in relation.get("note_ids", [])]
        value["breaks"] = []
        for boundary in relation.get("breaks", []):
            require(boundary.get("after_event_id") in event_positions, "MEASURE_REPEAT_BEAM_BREAK_OWNER")
            value["breaks"].append({**boundary, "after_event_id": event_positions[boundary["after_event_id"]]})
        local_relations.append(value)
    local_controls = []
    for control in controls:
        if not set(control.get("event_ids", [])) & set(event_positions):
            continue
        require(control.get("kind") == "articulation"
            and control.get("value") in {"accent", "percussion_open", "percussion_closed"}
            and len(control.get("event_ids", [])) == 1 and not control.get("span")
            and set(control["event_ids"]) <= set(event_positions)
            and set(control.get("note_ids", [])) <= set(note_positions), "MEASURE_REPEAT_NOTATION_BLOCK_CONFLICT")
        value = {key: item for key, item in control.items() if key not in {"control_id", "event_ids", "note_ids"}}
        value["event_ids"] = [event_positions[identity] for identity in control["event_ids"]]
        value["note_ids"] = [note_positions[identity] for identity in control.get("note_ids", [])]
        local_controls.append(value)
    return {"events": values, "relations": local_relations, "controls": local_controls}


def represented_control_ids(source, declaration):
    """Source-only correspondence is checked before these IDs can own ink."""
    events = set(declaration["target_event_ids"])
    return [control["control_id"] for control in source.get("notation_controls", [])
        if control.get("event_ids") and set(control["event_ids"]) <= events]


def projected_repeat_component(source, part_ids):
    """Independent projection rule: preserve intent and retain selected owners only."""
    value = source["measure_repeats"]
    return {"policy": value["policy"], "repeats": [row for row in value["repeats"]
        if row["part_id"] in part_ids]}


def _validate_v2_source(source, policy):
    part_scope = policy['policy_id'] == V3_POLICY
    require(score_profile(source) in {'unpitched', 'musical'} and source.get('family') in {'lead_sheet', 'ensemble_score_bounded', 'drumset'} and all((source.get(key) is None for key in ('beat_repeats', 'tablature', 'polyphony', 'rhythm_section', 'pedal_timeline'))), 'MEASURE_REPEAT_V2_SOURCE_SCOPE')
    navigation = source.get('navigation', {})
    require(type(navigation) is dict and all((not navigation.get(key) for key in ('repeats', 'endings', 'marks'))), 'MEASURE_REPEAT_NAVIGATION_CONFLICT')
    parts = _index(source.get('parts'), 'part_id', 'MEASURE_REPEAT_PARTS')
    staves = _index(source.get('staves'), 'staff_id', 'MEASURE_REPEAT_STAVES')
    voices = _index(source.get('voices'), 'voice_id', 'MEASURE_REPEAT_VOICES')
    measures = source.get('measures')
    require(type(measures) is list and len(measures) == 8, 'MEASURE_REPEAT_V2_LENGTH')
    _index(measures, 'measure_id', 'MEASURE_REPEAT_MEASURE_IDS')
    require([row.get('number') for row in measures] == list(range(1, 9)) and all((type(row['number']) is int and row.get('kind') == 'complete' and (_ratio(row['duration']) in {Fraction(1), Fraction(3, 4)}) and (_ratio(row.get('nominal_duration', row['duration'])) == _ratio(row['duration'])) for row in measures)), 'MEASURE_REPEAT_COMPLETE_BARS')
    rows = source['measure_repeats']['repeats']
    _index(rows, 'repeat_id', 'MEASURE_REPEAT_RELATION_IDS')
    part_id = policy['blocks'][0]['part_id']
    voice_id = policy['blocks'][0].get('voice_id', 'voice_1_1')
    projection = source.get('view_projection')
    if part_id not in parts:
        require(type(projection) is dict and score_profile(source) == 'musical' and (len(parts) == 1) and (projection.get('selected_part_ids') == list(parts)) and (part_id in projection.get('source_part_ids', [])) and (part_id not in projection['selected_part_ids']) and (rows == []), 'MEASURE_REPEAT_PROJECTED_ABSENT_OWNER')
        return {'status': 'PASSED', 'policy_id': V2_POLICY, 'repeat_count': 0, 'quarter_beats': int(4 * sum((_ratio(m['duration']) for m in measures), Fraction()))}
    selected_staves = [staff for staff in staves.values() if staff.get('part_id') == part_id]
    require(len(selected_staves) == 1 and voice_id in voices, 'MEASURE_REPEAT_SELECTED_SINGLE_STAFF')
    staff = selected_staves[0]
    selected_voices = [voice for voice in voices.values() if voice.get('semantic_staff_id') == staff['staff_id']]
    if part_scope:
        require(source['family'] == 'drumset' and score_profile(source) == 'unpitched' and (len(parts) == len(staves) == 1) and (len(voices) == len(selected_voices) == 2) and (source.get('percussion_groove', {}).get('policy_id') == 'phrase-aware-drum-grooves-v1'), 'MEASURE_REPEAT_V3_COMPLETE_PART_TOPOLOGY')
        selected_voices.sort(key=lambda v: v['number'])
    require(len(selected_voices) == (2 if part_scope else 1) and selected_voices[0]['voice_id'] == voice_id and (selected_voices[0].get('part_id', part_id) == part_id) and True, 'MEASURE_REPEAT_SELECTED_SINGLE_VOICE')
    sound = 'unpitched' if score_profile(source) == 'unpitched' else staff.get('sound_kind')
    require(sound in {'pitched', 'unpitched'} and (sound != 'unpitched' or source['family'] == 'drumset'), 'MEASURE_REPEAT_SELECTED_SOUND_KIND')
    events = _index(source.get('events'), 'event_id', 'MEASURE_REPEAT_EVENT_IDS')
    _index(source['events'], 'source_event_id', 'MEASURE_REPEAT_SOURCE_EVENT_IDS')
    notes = _index([note for event in events.values() for note in event.get('notes', [])], 'note_id', 'MEASURE_REPEAT_NOTE_IDS')
    selected_ids = [v['voice_id'] for v in selected_voices]
    selected_events = [event for event in events.values() if event.get('voice_id') in selected_ids]
    bars = {}
    for measure in measures:
        number = measure['number']
        bar = sorted((event for event in selected_events if event.get('measure_index') == number), key=lambda event: (selected_ids.index(event['voice_id']), _ratio(event.get('onset'))))
        cursor = Fraction()
        active_voice = selected_ids[0]
        for event in bar:
            if event['voice_id'] != active_voice:
                require(cursor == _ratio(measure['duration']), 'MEASURE_REPEAT_COMPLETE_VOICE')
                cursor = Fraction()
                active_voice = event['voice_id']
            require(event.get('kind') in ({'note', 'rest', 'mrest'} if sound == 'pitched' else {'rest', 'mrest', 'note', 'chord'}) and type(event.get('notes')) is list and (bool(event['notes']) == (event['kind'] not in {'rest', 'mrest'})) and (sound != 'pitched' or len(event['notes']) <= 1) and (event.get('semantic_staff_id') == event.get('display_staff_id') == staff['staff_id']) and (event.get('sound_kind', sound) == sound) and (_ratio(event.get('onset')) == cursor) and (_ratio(event.get('duration')) > 0), 'MEASURE_REPEAT_EVENT_PARTITION')
            cursor += _ratio(event['duration'])
        require(cursor == _ratio(measure['duration']), 'MEASURE_REPEAT_COMPLETE_VOICE')
        require({e['voice_id'] for e in bar} == set(selected_ids), 'MEASURE_REPEAT_COMPLETE_PART_VOICES')
        bars[number] = bar
    require(sum((len(bar) for bar in bars.values())) == len(selected_events), 'MEASURE_REPEAT_EVENT_MEASURES')
    states = [state for state in source.get('state_timeline', []) if state.get('staff_id') == staff['staff_id']]
    require(states and all((type(state.get('measure_index')) is int and 1 <= state['measure_index'] <= 8 and (_ratio(state.get('onset')) == 0) for state in states)), 'MEASURE_REPEAT_STATE_TIMELINE')
    active = {}
    for number in range(1, 9):
        earlier = [state for state in states if state['measure_index'] <= number]
        require(earlier, 'MEASURE_REPEAT_STATE_REQUIRED')
        state = max(earlier, key=lambda value: value['measure_index'])
        require((state.get('meter_count'), state.get('meter_unit')) in {(4, 4), (6, 8)} and Fraction(state['meter_count'], state['meter_unit']) == _ratio(measures[number - 1]['duration']), 'MEASURE_REPEAT_METRIC_CONTEXT')
        active[number] = _state_music(state)
    relations = source.get('relations', [])
    controls = source.get('notation_controls', [])
    _index(controls, 'control_id', 'MEASURE_REPEAT_CONTROL_IDS')
    harmonies = source.get('harmonies', [])
    _index(harmonies, 'harmony_id', 'MEASURE_REPEAT_HARMONY_IDS')
    local_harmony = {number: [_harmony_music(harmony) for harmony in harmonies if harmony.get('anchor', {}).get('measure_index') == number and (harmony.get('scope') == 'global' or harmony['anchor'].get('part_id') == part_id)] for number in range(1, 9)}
    expected = []
    protected = set()
    reference_starts = set()
    for block in policy['blocks']:
        start, unit = (block['source_start_measure'], block['unit_measures'])
        antecedents = list(range(start, start + unit))
        before = [event for number in antecedents for event in bars[number]]
        require(any((event['notes'] for event in before)), 'MEASURE_REPEAT_ALL_REST_OR_COUNT')
        if unit == 2:
            require(canonical_digest(_bar_sound(bars[start])) != canonical_digest(_bar_sound(bars[start + 1])), 'MEASURE_REPEAT_TWO_BAR_DEGENERATE')
        reference_starts.add(start)
        protected.update(antecedents)
        for ordinal in range(1, block['repeat_count'] + 1):
            targets = list(range(start + unit * ordinal, start + unit * (ordinal + 1)))
            protected.update(targets)
            after = [event for number in targets for event in bars[number]]
            left, right = ([event['event_id'] for event in before], [event['event_id'] for event in after])
            require(len(left) == len(right) and (not set(left) & set(right)), 'MEASURE_REPEAT_FRESH_IDS')
            require(canonical_digest(_block_music(before, source['events'], relations, controls)) == canonical_digest(_block_music(after, source['events'], relations, controls)), 'MEASURE_REPEAT_MUSICAL_EQUALITY')
            for field in ('beam_group_id', 'tuplet_group_id', 'simultaneous_hit_group_id'):
                require(not {event[field] for event in before if event.get(field)} & {event[field] for event in after if event.get(field)}, 'MEASURE_REPEAT_FRESH_GROUP_IDS')
            for antecedent, target in zip(antecedents, targets, strict=True):
                require(active[antecedent] == active[target], 'MEASURE_REPEAT_STATE_CONTEXT_EQUALITY')
                require((sound == 'unpitched' or local_harmony[antecedent]) and local_harmony[antecedent] == local_harmony[target], 'MEASURE_REPEAT_HARMONY_EQUALITY')
            repeat_id = f"mrpt_{source['score_id']}_{block['id']}_m{targets[0]:03d}"
            expected.append({'repeat_id': repeat_id, 'antecedent_measure_id': measures[start - 1]['measure_id'], 'target_measure_id': measures[targets[0] - 1]['measure_id'], 'antecedent_measure_number': start, 'target_measure_number': targets[0], 'staff_id': staff['staff_id'], 'voice_id': voice_id, 'antecedent_event_ids': left, 'target_event_ids': right, 'event_correspondence': [{'antecedent_event_id': a, 'target_event_id': b} for a, b in zip(left, right, strict=True)], 'effective_duration': _fraction_wire(sum((_ratio(measures[n - 1]['duration']) for n in targets), Fraction())), 'print_representation': PRINT if unit == 1 else PRINT_TWO, 'part_id': part_id, 'block_id': block['id'], 'unit_measures': unit, 'antecedent_measure_ids': [measures[n - 1]['measure_id'] for n in antecedents], 'antecedent_measure_numbers': antecedents, 'target_measure_ids': [measures[n - 1]['measure_id'] for n in targets], 'target_measure_numbers': targets, **({'scope': 'part', 'voice_ids': selected_ids} if part_scope else {})})
    require(canonical_digest(rows) == canonical_digest(expected), 'MEASURE_REPEAT_ORDERED_RELATION')
    require(not {row['repeat_id'] for row in rows} & (set(events) | set(notes)), 'MEASURE_REPEAT_FRESH_IDS')
    protected_ids = {event['event_id'] for number in protected for event in bars[number]}
    require(all((state['measure_index'] not in protected or state['measure_index'] in reference_starts for state in states)), 'MEASURE_REPEAT_STATE_CHANGE_BARRIER')
    for relation in relations:
        members = [events[identity] for identity in relation.get('event_ids', []) if identity in events]
        relevant = [event for event in members if event.get('voice_id') in selected_ids]
        if relevant and relation.get('kind') not in {'beam', 'tuplet'}:
            require(not protected.intersection(range(min((event['measure_index'] for event in relevant)), max((event['measure_index'] for event in relevant)) + 1)), 'MEASURE_REPEAT_RELATION_BLOCK_CONFLICT')
    require(not any((group.get('anchor_event_id') in protected_ids for group in source.get('grace_groups', []))), 'MEASURE_REPEAT_GRACE_BLOCK_CONFLICT')
    for control in source.get('time_controls', []):
        anchor = control.get('anchor', {})
        if control.get('scope') == 'global' or anchor.get('part_id') == part_id:
            require(anchor.get('measure_index') not in protected or (anchor.get('measure_index') == 1 and _ratio(anchor.get('onset')) == 0 and (control.get('kind') == 'tempo')), 'MEASURE_REPEAT_LOCAL_TIME_CONTROL_SCOPE')
    for technique in (source.get('instrument_techniques') or {}).get('states', []):
        anchor = technique.get('anchor', {})
        require(anchor.get('part_id') != part_id or anchor.get('measure_index') not in protected, 'MEASURE_REPEAT_TECHNIQUE_CHANGE_BARRIER')
    return {'status': 'PASSED', 'policy_id': policy['policy_id'], 'repeat_count': len(rows), 'quarter_beats': int(4 * sum((_ratio(measure['duration']) for measure in measures), Fraction()))}


def validate_repeat_source(source):
    policy = repeat_policy(source)
    if policy is not None and policy["policy_id"] in {V2_POLICY,V3_POLICY}:
        return _validate_v2_source(source, policy)
    return _validate_v1_source(source)


def validate_requested_repeats(source, selected, request):
    actual, projected = repeat_policy(source), repeat_policy(selected)
    require((actual is not None) == (request is not None), "MEASURE_REPEAT_REQUEST_REQUIRED")
    if request is None:
        require(projected is None, "MEASURE_REPEAT_UNREQUESTED_VIEW")
        return
    require(actual == normalize_policy(request, len(source["measures"])) == projected,
        "MEASURE_REPEAT_REQUEST_BINDING")
    validate_repeat_source(source)
    if source is not selected:
        validate_repeat_source(selected)
        expected = source["measure_repeats"]
        if actual["policy_id"] == V2_POLICY:
            from .views_graph import validate_source_projection
            projection = validate_source_projection(source, selected)
            expected = projected_repeat_component(source, projection["selected_part_ids"])
        require(expected == selected["measure_repeats"], "MEASURE_REPEAT_VIEW_BINDING")


def validate_origin_repeats(identity, parents):
    selected = [p["source_measure_repeats"] for p in parents if "source_measure_repeats" in p]
    if not selected:
        return
    for policy in selected:
        normalize_policy(policy)
    versions = {policy["policy_id"] for policy in selected}
    require(len(versions) == 1, "MEASURE_REPEAT_MIXED_POLICY_ALGORITHM")
    expected = V3_ALGORITHM if versions == {V3_POLICY} else V2_ALGORITHM if versions == {V2_POLICY} else ALGORITHM
    require(type(identity.get("algorithms")) is dict and identity["algorithms"].get("measure_repeats") == expected,
        "MEASURE_REPEAT_SOURCE_ALGORITHM_BINDING")
