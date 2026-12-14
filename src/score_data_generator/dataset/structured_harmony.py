"""Independent portable bindings for structured harmony source and requests."""
from score_data_generator.contracts.score_schema import score_profile
from score_data_generator.notation.variation_context import form_graph
from fractions import Fraction
import hashlib
import random
from score_data_generator.notation.structured_harmony import (
    POLICY, EXTENSIONS_POLICY, TIMELINE_POLICY, normalize_policy, normalize_recipe, recipe_tones, extension)
from .contract import require
from .grouped_graph import _ratio

BASE_FIELDS = {"harmony_id", "anchor", "duration", "root_step", "root_alter", "quality", "extension",
    "bass_step", "bass_alter", "scope", "display", "spelling_policy"}
FIELDS = BASE_FIELDS | {"semantic_policy", "harmony_kind", "degrees", "suffix_convention"}
NATURAL = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}


def _pitch(step, alter, *, policy_id=POLICY):
    limit = 2 if policy_id == TIMELINE_POLICY else 1
    require(type(step) is str and step in NATURAL and type(alter) is int and -limit <= alter <= limit,
            "STRUCTURED_HARMONY_ROOT_OR_BASS")
    return (NATURAL[step] + alter) % 12


def validate_harmony(row, *, bass_authority=None):
    require(type(row) is dict and set(row) == FIELDS and row["semantic_policy"] in (POLICY, EXTENSIONS_POLICY, TIMELINE_POLICY),
            "STRUCTURED_HARMONY_FIELDS")
    policy_id = row["semantic_policy"]
    recipe = {"kind": row["harmony_kind"], "quality": row["quality"], "degrees": row["degrees"]}
    require(normalize_recipe(recipe, policy_id=policy_id) == recipe, "STRUCTURED_HARMONY_RECIPE_CANONICAL")
    require((row["extension"] is None or type(row["extension"]) is int)
        and row["extension"] == extension(recipe, policy_id=policy_id) and type(row["display"]) is bool
        and row["scope"] == "global" and row["spelling_policy"] == "concert_basic_latin_v1",
        "STRUCTURED_HARMONY_QUALIFIER")
    if bass_authority is not None:
        from .harmony_bass import validate_nonmember_target
        require(recipe['kind'] == 'chord', 'HARMONY_BASS_NONMEMBER_AUTHORITY_BINDING')
        validate_nonmember_target(row, bass_authority)
    if recipe["kind"] == "no_chord":
        require(row["root_step"] is row["bass_step"] is None and type(row["root_alter"]) is int
            and type(row["bass_alter"]) is int and row["root_alter"] == row["bass_alter"] == 0,
            "NO_CHORD_ROOT_BASS_ABSENT")
    else:
        root = _pitch(row["root_step"], row["root_alter"], policy_id=policy_id)
        if row["bass_step"] is None:
            require(type(row["bass_alter"]) is int and row["bass_alter"] == 0, "HARMONY_ABSENT_BASS")
        else:
            bass = _pitch(row["bass_step"], row["bass_alter"], policy_id=policy_id)
            members = {(root + interval) % 12 for _, interval in recipe_tones(recipe, policy_id=policy_id)}
            if bass_authority is None:
                require(bass in members, "HARMONY_SLASH_CHORD_MEMBER")
            else:
                require(bass not in members, 'HARMONY_BASS_NONMEMBER_IS_RECIPE_MEMBER')
    return recipe


def validate_structured_source(source):
    from .piano_display import music_source
    source = music_source(source)
    plan = source.get('structured_harmony')
    harmonies = source.get('harmonies', [])
    require(type(harmonies) is list, 'STRUCTURED_HARMONY_LIST')
    tagged = [r for r in harmonies if type(r) is dict and set(r) & FIELDS - BASE_FIELDS]
    if plan is None:
        require('structured_harmony' not in source and (not tagged), 'STRUCTURED_HARMONY_PLAN_REQUIRED')
        return None
    planned = source.get('grammar_plan') is not None
    require(type(plan) is dict and set(plan) == ({'policy', 'harmony_ids', 'schedule_policy'} if planned else {'policy', 'harmony_ids'}), 'STRUCTURED_HARMONY_PLAN_FIELDS')
    policy = normalize_policy(plan['policy'])
    from .harmony_bass import validate_bass_plan, expected_bass
    explicit_bass = validate_bass_plan(source)
    require(policy == plan['policy'], 'STRUCTURED_HARMONY_POLICY_CANONICAL')
    require(score_profile(source) == 'musical', 'STRUCTURED_HARMONY_SCHEMA')
    from .planned_extensions import planned_extensions
    new_planned = planned_extensions(source)
    extension_owners = _extension_owners(source, policy) if policy['policy_id'] == EXTENSIONS_POLICY and (not new_planned) else None
    if planned:
        from .planned_harmony import validate_planned_scope
        validate_planned_scope(source, plan, policy)
    else:
        require(source.get('family') in {'lead_sheet', 'piano_vocal', 'ensemble_score_bounded'} and (not any((source.get(k) for k in ('polyphony', 'tablature', 'rhythm_section', 'pedal_timeline', 'instrument_techniques')))), 'STRUCTURED_HARMONY_SOURCE_SCOPE')
    notation = source.get('musical_notation')
    selected_points = notation is not None and source.get('composition', {}).get('policy_id') == 'composable-music-v1'
    if selected_points:
        from score_data_generator.notation.composable_expressions import check_source
        check_source(source)
    require(selected_points or notation is None or (type(notation) is dict and (not notation.get('targets')) and (not notation.get('joints'))), 'STRUCTURED_HARMONY_NOTATION_SCOPE')
    from score_data_generator.notation.accompaniment_patterns import METERED_POLICY, VOICED_POLICY
    polyphony = source.get('polyphony')
    metered = type(polyphony) is dict and type(polyphony.get('policy')) is dict and (polyphony['policy'].get('policy_id') in {METERED_POLICY, 'grouped-piano-accompaniment-v1'})
    if type(polyphony) is dict and type(polyphony.get('policy')) is dict and (polyphony['policy'].get('policy_id') == VOICED_POLICY):
        from score_data_generator.notation.voicing import normalize_policy as normalize_voicing
        voicing = source.get('voicing')
        require(type(voicing) is dict and type(voicing.get('policy')) is dict and (normalize_voicing(voicing['policy'], policy) == voicing['policy']), 'VOICING_HARMONY_COMPONENT_SCOPE')
        metered = True
    from score_data_generator.notation.sectional_form import selected_v2 as form_v2
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    metric_form = form_v2(source) and metric_selected(source) and (policy['policy_id'] == 'structured-harmony-timeline-v1')
    if metered or metric_form:
        from .meter_timeline import validate_meter_timeline_source
        require(validate_meter_timeline_source(source) is not None, 'STRUCTURED_METERED_HARMONY_TIMELINE')
    else:
        require(all(((s['meter_count'], s['meter_unit']) == (4, 4) for s in source['state_timeline'])), 'STRUCTURED_HARMONY_METER')
    require(type(harmonies) is list and harmonies and (len(tagged) == len(harmonies)) and (type(plan['harmony_ids']) is list) and (plan['harmony_ids'] == [h['harmony_id'] for h in harmonies]) and (len(set(plan['harmony_ids'])) == len(harmonies)) and (len(harmonies) >= len(policy['symbols'])), 'STRUCTURED_HARMONY_MEMBERSHIP')
    parts = {p['part_id']: p for p in source['parts']}
    staves = {s['staff_id']: s for s in source['staves']}
    voices = {v['voice_id']: v for v in source['voices']}
    measures = {m['number']: m for m in source['measures']}
    projected = source.get('view_projection')
    for index, row in enumerate(harmonies):
        from score_data_generator.notation.harmony_timeline import recipe_index as recipe_at
        from .harmony_bass import validated_nonmember_target
        recipe = validate_harmony(row, bass_authority=validated_nonmember_target(explicit_bass, row))
        require(row['semantic_policy'] == policy['policy_id'] and recipe == policy['symbols'][recipe_at(policy, index)] and (row['suffix_convention'] == policy['suffix_convention']), 'STRUCTURED_HARMONY_RECIPE_SEQUENCE')
        expected_display = policy['display']
        if projected and (not notation) and any((p['transposition_semitones'] for p in parts.values())):
            expected_display = False
        require(row['display'] == expected_display, 'STRUCTURED_HARMONY_DISPLAY_POLICY')
        anchor = row['anchor']
        require(type(anchor) is dict and set(anchor) == {'kind', 'staff_id', 'part_id', 'measure_index', 'onset'} and (anchor['kind'] == 'musical_time') and (anchor['part_id'] in parts) and (anchor['staff_id'] in staves) and (staves[anchor['staff_id']]['part_id'] == anchor['part_id']) and (type(anchor['measure_index']) is int) and (anchor['measure_index'] in measures), 'STRUCTURED_HARMONY_TIME_OWNER')
        start, duration = (_ratio(anchor['onset']), _ratio(row['duration']))
        require(0 <= start < _ratio(measures[anchor['measure_index']]['duration']) and duration > 0 and (start + duration <= _ratio(measures[anchor['measure_index']]['duration'])), 'STRUCTURED_HARMONY_INTERVAL')
        if row['harmony_kind'] == 'no_chord':
            from .harmony_response import response_selection
            chart = source.get('tablature', {}).get('harmony_chart')
            chart_scope = chart is not None and len(parts) == len(staves) == len(voices) == 1 and (next(iter(parts.values()))['instrument_id'] == 'guitar')
            if chart_scope:
                from score_data_generator.notation.guitar_chart import validate_source
                validate_source(source)
            require(source['family'] == 'lead_sheet' and len(parts) == len(staves) == len(voices) == 1 or response_selection(source) or chart_scope, 'NO_CHORD_SINGLE_LEAD_SCOPE')
        elif explicit_bass is not None:
            require((row['bass_step'], row['bass_alter']) == expected_bass(row, explicit_bass['policy'], index), 'HARMONY_BASS_ACTUAL_TARGET_SPELLING')
        elif policy['slash_bass'] and index % 3 == 1:
            require(row['bass_step'] is not None, 'STRUCTURED_SLASH_REQUIRED')
        elif policy['policy_id'] != TIMELINE_POLICY:
            require(row['bass_step'] is None, 'STRUCTURED_SLASH_NOT_REQUESTED')
    if policy['policy_id'] == TIMELINE_POLICY:
        from .harmony_timeline import validate_timeline
        validate_timeline(source, policy)
    order = [(h['anchor']['measure_index'], _ratio(h['anchor']['onset'])) for h in harmonies]
    require(order == sorted(order), 'STRUCTURED_HARMONY_SCORE_ORDER')
    for number, measure in measures.items():
        cursor = Fraction(0)
        for h in (r for r in harmonies if r['anchor']['measure_index'] == number):
            require(_ratio(h['anchor']['onset']) == cursor, 'STRUCTURED_HARMONY_TIME_PARTITION')
            cursor += _ratio(h['duration'])
        require(cursor == _ratio(measure['duration']), 'STRUCTURED_HARMONY_MEASURE_CLOSURE')
    if extension_owners is not None:
        _extension_events(source, *extension_owners)
    from .constrained_voicing import expected_passings
    passings, _ = expected_passings(source)
    for event in source['events']:
        role = voices[event['voice_id']]['role']
        if not event['notes'] or role not in {'bass', 'support', 'block_chord', 'broken_chord'}:
            continue
        h = next((r for r in harmonies if r['anchor']['measure_index'] == event['measure_index'] and _ratio(r['anchor']['onset']) <= _ratio(event['onset']) < _ratio(r['anchor']['onset']) + _ratio(r['duration'])))
        require(h['harmony_kind'] != 'no_chord', 'HARMONY_RESPONSE_NC_SOUNDING_ACCOMPANIMENT')
        root = _pitch(h['root_step'], h['root_alter'], policy_id=policy['policy_id'])
        recipe = {'kind': h['harmony_kind'], 'quality': h['quality'], 'degrees': h['degrees']}
        allowed = {(root + interval) % 12 for _, interval in recipe_tones(recipe, policy_id=policy['policy_id'])}
        if role == 'bass':
            passing = passings.get((event['voice_id'], event['measure_index'], _ratio(event['onset'])))
            if passing is not None:
                require(len(event['notes']) == 1 and event['notes'][0]['sounding_midi'] == passing[0], 'STRUCTURED_PASSING_EXACT_PITCH')
                allowed = {passing[0] % 12}
            elif not (form_graph(source.get('score_variation')) and source['score_variation']['policy']['bass_style'] == 'developed' and (policy['policy_id'] == TIMELINE_POLICY) and any((r['measure_index'] == event['measure_index'] and 'octave_policy' in (r['bass'] or {}) and (Fraction(*r['onset']) <= _ratio(event['onset']) < Fraction(*r['onset']) + Fraction(*r['duration'])) for r in policy['events']))):
                allowed = {_pitch(h['bass_step'] or h['root_step'], h['bass_alter'] if h['bass_step'] else h['root_alter'], policy_id=policy['policy_id'])}
        require(all((n['sounding_midi'] % 12 in allowed for n in event['notes'])) and _ratio(event['onset']) + _ratio(event['duration']) <= _ratio(h['anchor']['onset']) + _ratio(h['duration']), 'STRUCTURED_ACCOMPANIMENT_TONE_TIME')
    if policy['policy_id'] == EXTENSIONS_POLICY:
        _extension_coverage(source, policy)
    from .harmony_response import validate_response_source
    validate_response_source(source)
    return policy


def validate_requested_harmony(source, selected, request):
    actual = source.get("structured_harmony")
    require((actual is not None) == (request is not None), "STRUCTURED_HARMONY_REQUEST_REQUIRED")
    if request is None:
        require(selected.get("structured_harmony") is None, "STRUCTURED_HARMONY_UNREQUESTED_VIEW")
        return
    validate_structured_source(source)
    validate_structured_source(selected)
    require(normalize_policy(request) == request and actual["policy"] == request
        and selected.get("structured_harmony") == actual, "STRUCTURED_HARMONY_REQUEST_BINDING")
    if request["policy_id"] == EXTENSIONS_POLICY:
        require(selected == source, "HARMONY_EXTENSION_FULL_SOURCE_ONLY")
        return _extension_coverage(source, request)


def _extension_owners(source, policy):
    from .grouped_graph import _index
    from .planned_extensions import composable
    explicit_hidden = composable(source) and policy['display'] is False and (source['composition'].get('resolved_presentation', {}).get('harmony_display') is False) and (source['composition'].get('resolved_presentation', {}).get('harmony_display_selection') == 'explicit')
    require((policy['display'] is True or explicit_hidden) and policy['slash_bass'] is False and (source.get('family') in {'lead_sheet', 'piano_vocal'}) and (source.get('view_projection') is None), 'HARMONY_EXTENSION_SOURCE_SCOPE')
    excluded = ('grammar_plan', 'polyphony', 'tablature', 'rhythm_section', 'pedal_timeline', 'instrument_techniques', 'ensemble_interaction', 'instrumentation', 'measure_repeats', 'beat_repeats', 'piano_layout', 'musical_notation', 'harmony_displays')
    require(not any((key in source for key in excluded)), 'HARMONY_EXTENSION_OPTIONAL_SCOPE')
    navigation = source.get('navigation', {})
    require(type(navigation) is dict and (not any((navigation.get(key) for key in ('repeats', 'endings', 'marks')))), 'HARMONY_EXTENSION_NAVIGATION_SCOPE')
    require(type(source.get('seed')) is int and 0 <= source['seed'] < 1 << 63, 'HARMONY_EXTENSION_SOURCE_SEED')
    parts = _index(source.get('parts'), 'part_id', 'HARMONY_EXTENSION_PART_IDS')
    staves = _index(source.get('staves'), 'staff_id', 'HARMONY_EXTENSION_STAFF_IDS')
    voices = _index(source.get('voices'), 'voice_id', 'HARMONY_EXTENSION_VOICE_IDS')
    piano = source['family'] == 'piano_vocal'
    expected_parts = [('part_1', 'voice_soprano', 60, 81), ('part_2', 'piano', 36, 84)] if piano else [('part_1', 'oboe', 58, 86)]
    voice_owners = [('voice_1_1', 'staff_1', 'part_1', 'vocal_melody'), ('voice_2_1', 'staff_2', 'part_2', 'broken_chord'), ('voice_3_1', 'staff_3', 'part_2', 'bass')] if piano else [('voice_1_1', 'staff_1', 'part_1', 'melody')]
    if piano and 'voice_2_2' in voices:
        voice_owners.append(('voice_2_2', 'staff_2', 'part_2', 'support'))
    require(list(parts) == [p[0] for p in expected_parts] and list(staves) == (['staff_1', 'staff_2', 'staff_3'] if piano else ['staff_1']) and (list(voices) == [owner[0] for owner in voice_owners]), 'HARMONY_EXTENSION_TOPOLOGY')
    for identity, instrument, low, high in expected_parts:
        part = parts[identity]
        require(part.get('instrument_id') == instrument and part.get('sound_kind') == 'pitched' and (type(part.get('transposition_semitones')) is int) and (part['transposition_semitones'] == 0) and (type(part.get('transposition_diatonic')) is int) and (part['transposition_diatonic'] == 0) and (part.get('declared_range') == {'written_min': low, 'written_max': high, 'sounding_min': low, 'sounding_max': high, 'policy': 'conservative_synthetic_profile_not_universal_instrument_range'}) and all((type(part['declared_range'][key]) is int for key in ('written_min', 'written_max', 'sounding_min', 'sounding_max'))), 'HARMONY_EXTENSION_PART_RANGE')
    for identity, staff_id, part_id, role in voice_owners:
        voice = voices[identity]
        require(voice.get('semantic_staff_id') == staff_id and voice.get('part_id') == part_id and (staves[staff_id].get('part_id') == part_id) and (voice.get('role') == role), 'HARMONY_EXTENSION_VOICE_OWNER')
    measures = source.get('measures')
    require(type(measures) is list and 4 <= len(measures) <= 8 and ([m.get('number') for m in measures] == list(range(1, len(measures) + 1))) and all((type(m.get('number')) is int and _ratio(m['duration']) == 1 for m in measures)), 'HARMONY_EXTENSION_MEASURES')
    states = source.get('state_timeline')
    require(type(states) is list and len(states) == len(staves) and ({s.get('staff_id') for s in states} == set(staves)) and all((type(s.get('meter_count')) is type(s.get('meter_unit')) is int and (s['meter_count'], s['meter_unit']) == (4, 4) and (type(s.get('measure_index')) is int) and (s['measure_index'] == 1) and (_ratio(s['onset']) == 0) and (s.get('key_mode', 'major') == 'major') for s in states)), 'HARMONY_EXTENSION_FIXED_STATE')
    for measure in measures:
        require(all((type(h) is dict and type(h.get('anchor')) is dict and (set(h['anchor']) == {'kind', 'staff_id', 'part_id', 'measure_index', 'onset'}) and (type(h['anchor'].get('measure_index')) is int) and ('duration' in h) for h in source['harmonies'])), 'HARMONY_EXTENSION_INTERVAL_PATTERN')
        rows = [h for h in source['harmonies'] if h['anchor']['measure_index'] == measure['number']]
        expected = [(Fraction(0), Fraction(1))] if measure['number'] % 2 else [(Fraction(0), Fraction(1, 2)), (Fraction(1, 2), Fraction(1, 2))]
        require([(_ratio(h['anchor']['onset']), _ratio(h['duration'])) for h in rows] == expected and all((h['anchor']['staff_id'] == 'staff_1' and h['anchor']['part_id'] == 'part_1' for h in rows)), 'HARMONY_EXTENSION_INTERVAL_PATTERN')
    phrase = source.get('phrase_plan')
    require(type(phrase) is dict and type(phrase.get('component_seed')) is int and (phrase['component_seed'] == source['seed']) and (phrase.get('texture') == ('broken_chord_bass' if piano else 'melody_harmony')) and (type(phrase.get('voices')) is list) and (len(phrase['voices']) == len(voices)) and ({r.get('voice_id') for r in phrase['voices']} == set(voices)) and all((r.get('register_direction') == 'none' and r.get('rest_measures') == [] and (r.get('reentry_measures') == []) and (type(r.get('entry_measure')) is int) and (r['entry_measure'] == 1) and (_ratio(r['entry_onset']) == 0) and (r.get('rhythm_transform') == 'original') for r in phrase['voices'])), 'HARMONY_EXTENSION_PHRASE_SCOPE')
    return (parts, staves, voices, measures)


def _extension_events(source, parts, staves, voices, measures):
    from .grouped_graph import _index
    events = _index(source.get('events'), 'event_id', 'HARMONY_EXTENSION_EVENT_IDS')
    note_ids = set()
    foreign = set(parts) | set(staves) | set(voices) | {h['harmony_id'] for h in source['harmonies']}
    require(not set(events) & foreign, 'HARMONY_EXTENSION_EVENT_NAMESPACE')
    for event in events.values():
        require(event.get('source_event_id') == event['event_id'] and event.get('voice_id') in voices and (event.get('semantic_staff_id') == voices[event['voice_id']]['semantic_staff_id']) and (event.get('display_staff_id') == event['semantic_staff_id']) and (type(event.get('measure_index')) is int) and (1 <= event['measure_index'] <= len(measures)), 'HARMONY_EXTENSION_EVENT_OWNER')
        require(event.get('kind') == 'note' and type(event.get('notes')) is list and (len(event['notes']) == 1), 'HARMONY_EXTENSION_PITCHED_ATTACK_REQUIRED')
        note = event['notes'][0]
        nid, pitch, sounding = (note.get('note_id'), note.get('written_pitch'), note.get('sounding_midi'))
        require(type(nid) is str and nid and (nid not in note_ids) and (nid not in foreign) and (nid not in events or nid == event['event_id']), 'HARMONY_EXTENSION_NOTE_NAMESPACE')
        note_ids.add(nid)
        require(type(pitch) is dict and set(pitch) == {'step', 'octave', 'alter'} and (type(pitch['step']) is str) and (pitch['step'] in NATURAL) and (type(pitch['octave']) is int) and (0 <= pitch['octave'] <= 9) and (type(pitch['alter']) is int) and (-2 <= pitch['alter'] <= 2) and (type(sounding) is int), 'HARMONY_EXTENSION_PITCH_TYPE')
        written = 12 * (pitch['octave'] + 1) + NATURAL[pitch['step']] + pitch['alter']
        part = parts[voices[event['voice_id']]['part_id']]
        bounds = part['declared_range']
        require(sounding == written + part['transposition_semitones'] and bounds['written_min'] <= written <= bounds['written_max'] and (bounds['sounding_min'] <= sounding <= bounds['sounding_max']), 'HARMONY_EXTENSION_WRITTEN_SOUNDING_RANGE')
    for voice in voices:
        for measure in measures:
            rows = sorted((e for e in events.values() if e['voice_id'] == voice and e['measure_index'] == measure['number']), key=lambda e: _ratio(e['onset']))
            cursor = Fraction(0)
            for event in rows:
                duration = _ratio(event['duration'])
                require(_ratio(event['onset']) == cursor and duration > 0, 'HARMONY_EXTENSION_VOICE_TIME_PARTITION')
                if voices[voice]['role'] == 'broken_chord':
                    notation = event.get('notated_duration')
                    require(duration == Fraction(1, 8) and notation == {'base': 8, 'dots': 0, 'tuplet_ratio': None} and (type(notation['base']) is type(notation['dots']) is int), 'HARMONY_EXTENSION_EIGHTH_ATTACK_GRID')
                cursor += duration
            require(cursor == 1, 'HARMONY_EXTENSION_VOICE_TIME_PARTITION')
    return events


def _extension_spellings(harmony, degree, interval, bounds, center):
    result = []
    for octave in range(1, 8):
        root = 12*(octave+1) + NATURAL[harmony["root_step"]] + harmony["root_alter"]
        target = root + interval
        diatonic = 7*octave + "cdefgab".index(harmony["root_step"]) + degree-1
        actual_octave, step_index = divmod(diatonic, 7)
        step = "cdefgab"[step_index]
        alter = target - (12*(actual_octave+1)+NATURAL[step])
        if (-2 <= alter <= 2 and abs(target-center) <= 9
                and bounds["written_min"] <= target <= bounds["written_max"]
                and bounds["sounding_min"] <= target <= bounds["sounding_max"]):
            result.append(({"step": step, "octave": actual_octave, "alter": alter}, target))
    return sorted(result, key=lambda p: (abs(p[1]-center), p[1]))


def _extension_coverage(source, policy):
    from .planned_extensions import planned_extensions, validate_planned_extensions
    if planned_extensions(source):
        return validate_planned_extensions(source)
    parts, staves, voices, measures = _extension_owners(source, policy)
    events = _extension_events(source, parts, staves, voices, measures)
    from .harmony_display import display_text
    metrics = {'policy_id': EXTENSIONS_POLICY, 'source_seed': source['seed'], 'actual_harmony_count': len(source['harmonies']), 'display_labels': [display_text(h) for h in source['harmonies'] if h['display']], 'required_extension_attack_count': 0, 'actual_extension_attack_count': 0, 'extension_attack_witnesses': [], 'event_count': len(events), 'note_count': sum((len(e['notes']) for e in events.values())), 'voice_count': len(voices), 'accompaniment_status': 'NOT_APPLICABLE_INDEPENDENT_LEAD_MELODY'}
    if source['family'] == 'lead_sheet':
        return metrics
    require(all((h['harmony_kind'] != 'no_chord' for h in source['harmonies'])), 'HARMONY_EXTENSION_NO_CHORD_PIANO')
    upper = 'voice_2_1'
    payload = ':'.join(map(str, (source['seed'], 'musical-register-center-v1', upper))).encode()
    center = 67 + random.Random(int.from_bytes(hashlib.sha256(payload).digest()[:8], 'big')).randrange(-2, 3)
    bounds = parts['part_2']['declared_range']
    for harmony in source['harmonies']:
        required = [(d, i) for d, i in recipe_tones({'kind': harmony['harmony_kind'], 'quality': harmony['quality'], 'degrees': harmony['degrees']}, policy_id=EXTENSIONS_POLICY) if d >= 11]
        require(len(required) <= 2, 'HARMONY_EXTENSION_REQUIRED_CAPACITY')
        start = _ratio(harmony['anchor']['onset'])
        end = start + _ratio(harmony['duration'])
        attacks = sorted((e for e in events.values() if e['voice_id'] == upper and e['measure_index'] == harmony['anchor']['measure_index'] and (start <= _ratio(e['onset']) < end)), key=lambda e: _ratio(e['onset']))
        require(len(attacks) >= len(required) and all((_ratio(e['duration']) + _ratio(e['onset']) <= end for e in attacks)), 'HARMONY_EXTENSION_ELIGIBLE_ATTACK_CAPACITY')
        metrics['required_extension_attack_count'] += len(required)
        for index, (degree, interval) in enumerate(required):
            event, note = (attacks[index], attacks[index]['notes'][0])
            require(_ratio(event['onset']) == start + Fraction(index, 8), 'HARMONY_EXTENSION_FIRST_ELIGIBLE_ATTACK')
            candidates = _extension_spellings(harmony, degree, interval, bounds, center)
            require(candidates, 'HARMONY_EXTENSION_REGISTER_CANDIDATE_REQUIRED')
            require(any((note['written_pitch'] == p and note['sounding_midi'] == midi for p, midi in candidates)), 'HARMONY_EXTENSION_COMPOUND_SPELLING_ATTACK')
            metrics['extension_attack_witnesses'].append({'harmony_id': harmony['harmony_id'], 'degree': degree, 'compound_interval_semitones': interval, 'root_step': harmony['root_step'], 'root_alter': harmony['root_alter'], 'part_id': 'part_2', 'staff_id': 'staff_2', 'voice_id': upper, 'event_id': event['event_id'], 'note_id': note['note_id'], 'measure_index': event['measure_index'], 'onset': dict(event['onset']), 'duration': dict(event['duration']), 'written_pitch': dict(note['written_pitch']), 'written_midi': note['sounding_midi'], 'sounding_midi': note['sounding_midi'], 'register_center': center, 'register_radius': 9, 'declared_range': dict(bounds)})
    metrics['actual_extension_attack_count'] = len(metrics['extension_attack_witnesses'])
    metrics['accompaniment_status'] = 'ACTUAL_FIRST_ELIGIBLE_COMPOUND_EXTENSION_ATTACKS_RECONSTRUCTED'
    return metrics


def validate_extension_coverage(source):
    """Portable actual-event witnesses; stored producer coverage is not read."""
    policy = validate_structured_source(source)
    return _extension_coverage(source, policy) if policy is not None and policy["policy_id"] == EXTENSIONS_POLICY else None
