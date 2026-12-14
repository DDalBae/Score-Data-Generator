"""Independent request, packet, motive and relation joins for wind phrases."""
from .contract import require
from .grouped_graph import _ratio


def validate_phrase_distribution_source(source):
    from .piano_display import music_source
    source = music_source(source)
    from score_data_generator.notation.phrase_distribution import normalize_policy, components
    choice = source.get('phrase_distribution')
    stages = source.get('composition', {}).get('resolved_music', {}).get('stages', [])
    selected = [r for r in stages if r.get('stage_id') == 'phrase_distribution']
    if choice is None:
        require('phrase_distribution' not in source and not selected, 'PHRASE_DISTRIBUTION_SELECTOR_REQUIRED')
        return
    require(choice == normalize_policy(choice), 'PHRASE_DISTRIBUTION_CANONICAL')
    require(source.get('family') == 'ensemble_score_bounded' and len(source['measures']) == 8,
        'PHRASE_DISTRIBUTION_FRAME')
    require(selected == [{'stage_id': 'phrase_distribution', 'algorithm': choice['policy_id'],
        'owner': 'notation.phrase_distribution', 'requires': ['frame', 'harmony_intervals'],
        'produces': ['role_section_plan']}], 'PHRASE_DISTRIBUTION_STAGE')
    require(all(len([r for r in stages if r.get('stage_id') == name
        and r.get('requires', []).count('role_section_plan') == 1]) == 1 for name in ('rhythm', 'events')),
        'PHRASE_DISTRIBUTION_STAGE_CONSUMERS')
    compiled = components(choice, source['instrumentation']['parts'])
    grammar = source['grammar_plan']['policy']
    require(grammar['phrase_variation'] == compiled['grammar']['phrase_variation']
        and grammar['state_context'] == compiled['grammar']['state_context']
        and source.get('pitch_motion') == compiled['pitch_motion'], 'PHRASE_DISTRIBUTION_DERIVED_COMPONENTS')
    from score_data_generator.notation.expression_plan import normalize_plan
    notation = source.get('musical_notation', {})
    require(notation.get('targets') == compiled['notation']['targets']
        and normalize_plan(notation.get('expression_plan')) == normalize_plan(compiled['notation']['expression_plan']),
        'PHRASE_DISTRIBUTION_EXPRESSION_SELECTION')
    from .part_rhythm import validate_part_rhythm_source
    validate_part_rhythm_source(source)
    from .state_context import validate_state_context_source
    validate_state_context_source(source)
    _wind_pitches(source, choice)
    for voice in source['voices']:
        if voice['role'] not in {'melody', 'support'}:
            continue
        members = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id']
            and e['measure_index'] == 5 and e['notes']), key=lambda e: _ratio(e['onset']))
        require(len(members) >= 2, 'PHRASE_DISTRIBUTION_SLUR_CAPACITY')
        actual = [r for r in source['relations'] if r['relation_id'] ==
            f"slur_{source['score_id']}_distribution_{voice['voice_id']}"]
        require(len(actual) == 1 and actual[0]['kind'] == 'slur'
            and actual[0]['event_ids'] == [members[0]['event_id'], members[-1]['event_id']]
            and actual[0]['note_ids'] == [members[0]['notes'][0]['note_id'], members[-1]['notes'][0]['note_id']]
            and actual[0]['voice_id'] == voice['voice_id'] and actual[0]['staff_id'] == voice['semantic_staff_id'],
            'PHRASE_DISTRIBUTION_SLUR_OWNER_ENDPOINTS')


def validate_requested_phrase_distribution(source, selected, request):
    for actual in (source,) if source is selected else (source, selected):
        require(('phrase_distribution' in actual) == (request is not None)
            and actual.get('phrase_distribution') == request, 'PHRASE_DISTRIBUTION_REQUEST_BINDING')
        validate_phrase_distribution_source(actual)


def _wind_pitches(source, choice):
    from .continuity import _scale_pool
    from .pitch_motion import _bass_pool
    from .grammar_plan import _pitch_class
    from score_data_generator.notation.phrase_distribution import melody_choice
    parts = {p['part_id']: p for p in source['parts']}
    repeated = {i for r in source.get('measure_repeats', {}).get('repeats', []) for i in r['target_event_ids']}
    if source.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2':
        from .beat_repeats import validate_repeat_source
        validate_repeat_source(source)
        repeated.update(i for r in source['beat_repeats']['repeats'] for i in r['target_event_ids'])
    ties = {r['event_ids'][-1]: r for r in source['relations'] if r['kind'] == 'tie'}
    for voice in source['voices']:
        if voice['role'] not in {'melody', 'support'}:
            continue
        part = parts[voice['part_id']]; bounds = part['declared_range']
        history = []; events = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id']),
            key=lambda e: (e['measure_index'], _ratio(e['onset'])))
        for ordinal, event in enumerate(events):
            if not event['notes'] or event['event_id'] in repeated:
                continue
            require(event['kind'] == 'note' and len(event['notes']) == 1, 'PHRASE_DISTRIBUTION_WIND_MONOPHONY')
            number, onset, duration = event['measure_index'], _ratio(event['onset']), _ratio(event['duration'])
            state = max((s for s in source['state_timeline'] if s['staff_id'] == voice['semantic_staff_id']
                and (s['measure_index'], _ratio(s['onset'])) <= (number, onset)),
                key=lambda s: (s['measure_index'], _ratio(s['onset'])))
            harmonies = [h for h in source['harmonies'] if h['anchor']['measure_index'] == number]
            harmony = max((h for h in harmonies if _ratio(h['anchor']['onset']) <= onset), key=lambda h: _ratio(h['anchor']['onset']))
            phrase = next(p for p in source['grammar_plan']['phrases'] if p['voice_id'] == voice['voice_id']
                and p['start_measure'] <= number <= p['end_measure'])
            end = _ratio(source['measures'][number-1]['duration'])
            cadence = voice['role'] == 'melody' and phrase['cadence'] != 'continuation' and number == phrase['end_measure'] and onset+duration == end
            active_harmony = harmonies[-1] if cadence else harmony
            harmonic = _bass_pool(part, active_harmony)
            pool = _scale_pool(state, bounds['written_min'], bounds['written_max'], None, False) if voice['role'] == 'melody' else harmonic
            pool = [p for p in pool if bounds['sounding_min'] <= p[0]+part['transposition_semitones'] <= bounds['sounding_max']]
            if cadence:
                root = _pitch_class(active_harmony['root_step'], active_harmony['root_alter'])
                pool = [p for p in pool if (p[0]+part['transposition_semitones'])%12 == root]
            if voice['role'] == 'support' and number == 6 and onset+duration == end:
                following = next(h for h in source['harmonies'] if h['anchor']['measure_index'] == 7 and not _ratio(h['anchor']['onset']))
                pool = [p for p in pool if p in _bass_pool(part, following)]
            previous = history[-1] if history else ()
            motion = previous[0]-history[-2][0] if len(history)>1 else 0
            expected = melody_choice(source['seed'], choice, part['part_id'], voice['voice_id'],
                phrase['start_measure'], ordinal, (bounds['written_min']+bounds['written_max'])//2,
                pool, previous, motion, {p[0]%12 for p in harmonic}, onset.denominator<=4, history)
            note = event['notes'][0]; pitch = note['written_pitch']; degree = pitch['octave']*7+'cdefgab'.index(pitch['step'])
            midi = 12*(pitch['octave']+1)+(0,2,4,5,7,9,11)[degree%7]+pitch['alter']
            require((event['event_id'] in ties or (midi, degree, pitch['alter']) == expected)
                and note['sounding_midi'] == midi+part['transposition_semitones'], 'PHRASE_DISTRIBUTION_REALIZED_MOTIVE')
            history.append((midi,))
