"""Portable rhythm-only meaning, lineage and explicit pitch assignment checks.

No composer, native/image code, Data runner or prior PASS is authority here.
"""
from score_data_generator.contracts.score_schema import score_profile
from fractions import Fraction
from .contract import require, canonical_digest
from .grouped_graph import _ratio


def selected_event_ids(source):
    return {b['event_id'] for b in source.get('rhythm_slash', {}).get('bindings', [])}


def active_harmony(source, event):
    part = next(s['part_id'] for s in source['staves'] if s['staff_id'] == event['semantic_staff_id'])
    onset, end = _ratio(event['onset']), _ratio(event['onset']) + _ratio(event['duration'])
    rows = [h for h in source['harmonies'] if h['anchor']['measure_index'] == event['measure_index']
        and (h['scope'] == 'global' or h['anchor']['part_id'] == part)
        and _ratio(h['anchor']['onset']) <= onset
        and end <= _ratio(h['anchor']['onset']) + _ratio(h['duration'])]
    require(len(rows) == 1 and rows[0].get('harmony_kind', 'chord') != 'no_chord',
        'RHYTHM_SLASH_UNIQUE_ACTIVE_HARMONY')
    return rows[0]


def validate_source(source):
    plan = source.get('rhythm_slash')
    rhythm = [e for e in source['events'] if e.get('kind') == 'rhythm' or e.get('sound_kind') == 'unspecified']
    if plan is None:
        require(not rhythm, 'RHYTHM_SLASH_SELECTION_REQUIRED')
        return
    from score_data_generator.notation.rhythm_slash import normalize_policy, normalize_realization, derived_music_key, preserved_projection, selected_ids, UNSPECIFIED, REALIZED
    require(type(plan) is dict and set(plan) == {'policy', 'status', 'origin_score_id', 'origin_music_key', 'origin_music_sha256', 'chart_score_id', 'bindings', 'realization', 'preserved_music_sha256'}, 'RHYTHM_SLASH_PLAN_FIELDS')
    policy = normalize_policy(plan['policy'], len(source['measures']))
    require('realization' not in policy and policy == plan['policy'], 'RHYTHM_SLASH_CANONICAL_SELECTION')
    require(score_profile(source) == 'musical' and source['family'] in {'lead_sheet', 'piano_grand_staff'} and (4 <= len(source['measures']) <= 32) and all((m['kind'] == 'complete' for m in source['measures'])) and all(((s['meter_count'], s['meter_unit']) in {(4, 4), (6, 8)} for s in source['state_timeline'])) and (source.get('view_projection') is None) and (source.get('composition', {}).get('policy_id') == 'composable-music-v1') and (not any((source.get(k) for k in ('temporal_domain', 'tablature', 'voicing', 'piano_layout', 'pitch_motion', 'instrumentation')))), 'RHYTHM_SLASH_EXPLICIT_BOUNDED_CONTEXT')
    require(source.get('structured_harmony', {}).get('policy', {}).get('policy_id') != 'structured-harmony-extensions-v1', 'RHYTHM_SLASH_EXTENSION_OBLIGATION_NOT_SELECTED')
    voices = {v['voice_id']: v for v in source['voices']}
    parts = {p['part_id']: p for p in source['parts']}
    staves = {s['staff_id']: s for s in source['staves']}
    require(policy['voice_id'] in voices and policy['part_id'] in parts and (voices[policy['voice_id']]['part_id'] == policy['part_id']) and (parts[policy['part_id']]['sound_kind'] == 'pitched'), 'RHYTHM_SLASH_SELECTED_OWNER')
    require(type(plan['origin_music_key']) is str and len(plan['origin_music_key']) == 64 and (plan['origin_score_id'] == 'composition-' + plan['origin_music_key'][:24]) and (plan['origin_music_sha256'] == policy['origin_music_sha256']), 'RHYTHM_SLASH_ORIGIN_IDENTITY')
    chart_key = derived_music_key(plan['origin_music_key'], policy)
    require(plan['chart_score_id'] == 'composition-' + chart_key[:24], 'RHYTHM_SLASH_CHART_IDENTITY')
    require(plan['status'] in {UNSPECIFIED, REALIZED}, 'RHYTHM_SLASH_PITCH_STATUS')
    if plan['status'] == UNSPECIFIED:
        require(plan['realization'] is None, 'RHYTHM_SLASH_CHART_HAS_CONCRETE_ASSIGNMENT')
        expected_key = chart_key
    else:
        realization = normalize_realization(plan['realization'])
        require(realization == plan['realization'], 'RHYTHM_REALIZATION_CANONICAL')
        expected_key = derived_music_key(plan['origin_music_key'], {**policy, 'realization': realization})
    require(source['score_id'] == source['document_id'] == 'composition-' + expected_key[:24] and source['composition']['music_content_key'] == expected_key and (source['composition'].get('principal_music_content_key') == plan['origin_music_key']) and (source['composition'].get('principal_source_id') == plan['origin_score_id']) and (plan['preserved_music_sha256'] == policy['origin_preserved_music_sha256'] == canonical_digest(preserved_projection(source, policy))), 'RHYTHM_SLASH_PRESERVED_MUSIC_BINDING')
    require(type(plan['bindings']) is list and 1 <= len(plan['bindings']) <= 2048, 'RHYTHM_SLASH_BINDINGS')
    bindings = {}
    for row in plan['bindings']:
        require(type(row) is dict and set(row) == {'event_id', 'original_kind', 'original_note_ids', 'harmony_id'} and (row['original_kind'] in {'note', 'chord'}) and (type(row['event_id']) is str) and (row['event_id'] not in bindings) and (type(row['original_note_ids']) is list) and (1 <= len(row['original_note_ids']) <= 4) and (len(set(row['original_note_ids'])) == len(row['original_note_ids'])) and all((type(n) is str and n for n in row['original_note_ids'])) and ((row['original_kind'] == 'note') == (len(row['original_note_ids']) == 1)) and (row['original_kind'] != 'note' or row['original_note_ids'] == [row['event_id']]), 'RHYTHM_SLASH_BINDING_IDENTITY')
        bindings[row['event_id']] = row
    ids = set(bindings)
    require(ids == selected_ids(source, policy) and all((any((e['event_id'] in ids and e['measure_index'] == m for e in source['events'])) for m in policy['measures'])), 'RHYTHM_SLASH_COMPLETE_TARGET_MEMBERSHIP')
    require(any((e['notes'] and e['event_id'] not in ids for e in source['events'])), 'RHYTHM_SLASH_CONCRETE_CONTEXT_REQUIRED')
    require({e['event_id'] for e in rhythm} == (ids if plan['status'] == UNSPECIFIED else set()), 'RHYTHM_SLASH_EXACT_RHYTHM_EVENT_SET')
    require(all((not ids & set(r['event_ids']) or r['kind'] == 'beam' for r in source['relations'])) and all((g['anchor_event_id'] not in ids for g in source.get('grace_groups', []))) and all((c.get('start_event_id') not in ids and c.get('end_event_id') not in ids for c in source.get('notation_controls', []))), 'RHYTHM_SLASH_PITCHED_RELATION_OR_GRACE')
    for repeat_key in ('beat_repeats', 'measure_repeats'):

        def referenced(value):
            if type(value) is dict:
                return any((referenced(v) for v in value.values()))
            if type(value) is list:
                return any((referenced(v) for v in value))
            return type(value) is str and value in ids
        require(not referenced(source.get(repeat_key)), 'RHYTHM_SLASH_REPEAT_DOUBLE_OWNERSHIP')
    assignment = {r['event_id']: r['notes'] for r in (plan['realization'] or {}).get('pitches', [])}
    require(set(assignment) == (ids if plan['status'] == REALIZED else set()), 'RHYTHM_REALIZATION_EXACT_MEMBERSHIP')
    for event in source['events']:
        if event['event_id'] not in ids:
            continue
        binding = bindings[event['event_id']]
        require(event['semantic_staff_id'] == event['display_staff_id'] == voices[policy['voice_id']]['semantic_staff_id'] and staves[event['semantic_staff_id']]['part_id'] == policy['part_id'], 'RHYTHM_SLASH_EVENT_OWNER')
        duration = event['notated_duration']
        require(duration['base'] in {1, 2, 4, 8, 16} and duration['dots'] in {0, 1, 2} and (duration['tuplet_ratio'] is None) and (event['tuplet_group_id'] is None) and (_ratio(event['duration']) == Fraction(1, duration['base']) * sum((Fraction(1, 2 ** d) for d in range(duration['dots'] + 1)), Fraction(0))), 'RHYTHM_SLASH_EXACT_RHYTHM')
        harmony = active_harmony(source, event)
        require(binding['harmony_id'] == harmony['harmony_id'], 'RHYTHM_SLASH_HARMONY_AUTHORITY')
        if plan['status'] == UNSPECIFIED:
            require(event['kind'] == 'rhythm' and (not event['notes']) and (event['sound_kind'] == 'unspecified') and (event.get('pitch_status') == UNSPECIFIED) and (event.get('harmony_id') == binding['harmony_id']) and (event.get('display_staff_step') == policy['display_staff_step']) and (not {'written_pitch', 'sounding_midi', 'playback_midi_key', 'instrument_id'} & set(event)), 'RHYTHM_SLASH_UNSPECIFIED_NOT_PITCH_REST_OR_HIT')
        else:
            require(event['kind'] == binding['original_kind'] and event['sound_kind'] == 'pitched' and ([n['note_id'] for n in event['notes']] == binding['original_note_ids']) and ([n['written_pitch'] for n in event['notes']] == assignment[event['event_id']]), 'RHYTHM_REALIZATION_ASSIGNMENT_BINDING')
            part = parts[policy['part_id']]
            bounds = part['declared_range']
            pitches = []
            for note in event['notes']:
                p = note['written_pitch']
                midi = 12 * (p['octave'] + 1) + {'c': 0, 'd': 2, 'e': 4, 'f': 5, 'g': 7, 'a': 9, 'b': 11}[p['step']] + p['alter']
                require(note['sounding_midi'] == midi + part['transposition_semitones'] and bounds['written_min'] <= midi <= bounds['written_max'] and (bounds['sounding_min'] <= note['sounding_midi'] <= bounds['sounding_max']), 'RHYTHM_REALIZATION_PITCH_RANGE')
                pitches.append(midi)
            require(len(set(pitches)) == len(pitches), 'RHYTHM_REALIZATION_DISTINCT_LEAVES')
            if voices[policy['voice_id']]['role'] == 'broken_chord':
                from .continuity import _harmony_pool, _source_pitch
                grammar = source.get('grammar_plan', {})
                continuity = grammar.get('policy', {}).get('continuity', {})
                windows = [w for w in grammar.get('continuity_phrases', []) if w['voice_id'] == policy['voice_id'] and w['start_measure'] <= event['measure_index'] <= w['end_measure']]
                require(len(windows) == 1 and type(continuity.get('register_radius')) is int, 'RHYTHM_REALIZATION_CONTINUITY_WINDOW')
                center, radius = (windows[0]['center_midi'], continuity['register_radius'])
                lower = max(bounds['written_min'], center - radius)
                upper = min(bounds['written_max'], center + radius)
                pool = sorted(set(_harmony_pool(harmony, lower, upper)))
                size = len(binding['original_note_ids'])
                choices = [tuple(pool[i:i + size]) for i in range(len(pool) - size + 1)]
                choices = [choice for choice in choices if len({p[0] % 12 for p in choice}) == size]
                require(tuple((_source_pitch(n) for n in event['notes'])) in choices and max(pitches) - min(pitches) <= 12, 'RHYTHM_REALIZATION_LEGAL_CHORD')
    return {'status': plan['status'], 'target_count': len(ids), 'chart_score_id': plan['chart_score_id']}


def validate_requested(source, selected, request):
    from score_data_generator.notation.rhythm_slash import normalize_policy
    for actual in (source,) if selected is source else (source, selected):
        require(('rhythm_slash' in actual) == (request is not None), 'RHYTHM_SLASH_REQUEST_SELECTION')
        if request is None:
            continue
        validate_source(actual)
        selection = normalize_policy(request, len(actual['measures']))
        plan = actual['rhythm_slash']
        require(plan['policy'] == {k: v for k, v in selection.items() if k != 'realization'}
            and plan['realization'] == selection.get('realization'), 'RHYTHM_SLASH_REQUEST_BINDING')
