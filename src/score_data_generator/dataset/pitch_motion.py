"""Independent selected pitch-motion authority over actual source events.

No producer, renderer or persisted success claim is imported. The public finite
objective is shared; candidate spelling, topology, time and event ownership are
reconstructed from the source graph and immutable request selector.
"""
from fractions import Fraction

from .contract import canonical_digest, require
from .grouped_graph import _ratio


def _selection(source):
    from score_data_generator.notation.pitch_motion import normalize_policy
    value = source.get('pitch_motion')
    if 'pitch_motion' not in source:
        return None
    require(value == normalize_policy(value), 'PITCH_MOTION_SOURCE_POLICY_CANONICAL')
    return value


def _stage(source, policy):
    composition = source.get('composition')
    if composition is None:
        require(policy is None, 'PITCH_MOTION_COMPOSITION_REQUIRED')
        return
    stages = composition.get('resolved_music', {}).get('stages', [])
    require(type(stages) is list and all(type(row) is dict for row in stages),
        'PITCH_MOTION_STAGE_FIELDS')
    rows = [row for row in stages if row.get('stage_id') == 'pitch_motion']
    require(len(rows) == int(policy is not None), 'PITCH_MOTION_STAGE_SELECTION_REQUIRED')
    if policy is None:
        require(not any('pitch_motion_targets' in row.get('requires', [])
            or 'pitch_motion_targets' in row.get('produces', []) for row in stages),
            'PITCH_MOTION_UNSELECTED_DEPENDENCY')
        return
    require(composition.get('policy_id') == 'composable-music-v1'
        and composition['resolved_music'].get('binding_sha256') == canonical_digest(stages),
        'PITCH_MOTION_STAGE_CONTENT_BINDING')
    expected = {'stage_id': 'pitch_motion', 'algorithm': policy['policy_id'],
        'owner': 'notation.pitch_motion', 'requires': ['rhythm_cells', 'harmony_intervals'],
        'produces': ['pitch_motion_targets']}
    require(rows == [expected], 'PITCH_MOTION_STAGE_BINDING')
    position = stages.index(rows[0])
    consumers = [row for row in stages if row.get('stage_id') in {'continuity', 'voicing', 'events'}]
    require(any(row.get('stage_id') == 'events' for row in consumers)
        and all(stages.index(row) > position and row.get('requires', []).count('pitch_motion_targets') == 1
            for row in consumers), 'PITCH_MOTION_STAGE_DEPENDENCY')


def _topology(source, policy):
    """Bind the complete declaration even when the current view omits its part."""
    family = source.get('family')
    voices = {v['voice_id']: v for v in source.get('voices', [])}
    require(len(voices) == len(source.get('voices', [])), 'PITCH_MOTION_VOICE_IDENTITY')
    if family == 'piano_grand_staff':
        require(source.get('view_projection') is None and 'voicing' in source
            and 'piano_layout' not in source and len(source.get('parts', [])) == 1
            and source['parts'][0]['instrument_id'] == 'piano'
            and source.get('grammar_plan', {}).get('policy', {}).get('continuity', {}).get('policy_id')
                == 'role-aware-phrase-continuity-v3', 'PITCH_MOTION_PIANO_CONTEXT')
        expected = {v['voice_id']: (v['part_id'], v['role']) for v in voices.values()}
        supported = {'motivic_melody': 'melody', 'phrase_voicing': 'broken_chord'}
    else:
        from score_data_generator.notation.part_rhythm import validate_topology
        require(family == 'ensemble_score_bounded', 'PITCH_MOTION_SOURCE_FAMILY')
        validate_topology(source)
        declarations = source['instrumentation']['parts']
        expected = {f'voice_{index}_1': (part['part_id'], part['role'])
            for index, part in enumerate(declarations, 1)}
        supported = {'chordal_bass': 'bass'}
        require('harmony_bass' not in source and not any(h.get('bass_step') is not None
            for h in source.get('harmonies', [])), 'PITCH_MOTION_FIXED_BASS_CONFLICT')
    for row in policy['voices']:
        require(row['behavior'] in supported and expected.get(row['voice_id']) ==
            (row['part_id'], supported.get(row['behavior'])), 'PITCH_MOTION_TARGET_ROLE_OR_OWNER')
        if row['voice_id'] in voices:
            voice = voices[row['voice_id']]
            require((voice['part_id'], voice['role']) == expected[row['voice_id']],
                'PITCH_MOTION_PRESENT_TARGET_TOPOLOGY')


def validate_pitch_motion_source(source):
    from .piano_display import music_source
    source = music_source(source)
    require(type(source) is dict, 'PITCH_MOTION_SOURCE_FIELDS')
    policy = _selection(source)
    _stage(source, policy)
    if policy is None:
        return None
    _topology(source, policy)
    if source['family'] == 'piano_grand_staff':
        from .continuity import validate_continuity_source
        validate_continuity_source(source)
    else:
        _replay_bass(source, policy)
    return {'policy_id': policy['policy_id'], 'selected_voice_count': len(policy['voices'])}


def validate_requested_pitch_motion(source, selected, request):
    require(('pitch_motion' in source) == (request is not None)
        and ('pitch_motion' in selected) == (request is not None), 'PITCH_MOTION_REQUEST_REQUIRED')
    for actual in (source,) if selected is source else (source, selected):
        if request is not None:
            require(actual['pitch_motion'] == request, 'PITCH_MOTION_REQUEST_POLICY_BINDING')
        validate_pitch_motion_source(actual)


def _replay_bass(source, policy):
    """Replay structural roots and internal members from actual source slots."""
    from score_data_generator.notation.pitch_motion import behavior_for, bass_descriptor, bass_selection_key
    from .grammar_plan import _pitch_class
    parts = {p['part_id']: p for p in source['parts']}
    measures = {m['number']: _ratio(m['duration']) for m in source['measures']}
    harmonies = source['harmonies']
    require(len({h['harmony_id'] for h in harmonies}) == len(harmonies),
        'PITCH_MOTION_HARMONY_IDENTITY')
    for voice in source['voices']:
        if behavior_for(policy, voice['part_id'], voice['voice_id']) != 'chordal_bass':
            continue
        part = parts[voice['part_id']]
        bounds = part['declared_range']
        center = (bounds['written_min'] + bounds['written_max']) // 2
        transposition = part['transposition_semitones']
        previous, attacks = None, {}
        events = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id']),
            key=lambda e: (e['measure_index'], _ratio(e['onset'])))
        for event in events:
            if not event['notes']:
                continue
            require(event['kind'] == 'note' and len(event['notes']) == 1
                and event['semantic_staff_id'] == voice['semantic_staff_id']
                and event['display_staff_id'] == voice['semantic_staff_id'],
                'PITCH_MOTION_BASS_MONOPHONIC_EVENT')
            measure, onset, duration = event['measure_index'], _ratio(event['onset']), _ratio(event['duration'])
            matches = [(index, h) for index, h in enumerate(harmonies)
                if h['anchor']['measure_index'] == measure and _ratio(h['anchor']['onset']) <= onset
                and onset + duration <= _ratio(h['anchor']['onset']) + _ratio(h['duration'])]
            require(len(matches) == 1 and duration > 0, 'PITCH_MOTION_BASS_HARMONY_INTERVAL')
            index, harmony = matches[0]
            require(harmony.get('bass_step') is None and harmony.get('harmony_kind') != 'no_chord',
                'PITCH_MOTION_BASS_FIXED_OR_NC_CONFLICT')
            phrases = [p for p in source['grammar_plan']['phrases'] if p['voice_id'] == voice['voice_id']
                and p['start_measure'] <= measure <= p['end_measure']]
            require(len(phrases) == 1, 'PITCH_MOTION_BASS_PHRASE_INTERVAL')
            phrase = phrases[0]
            pool = _bass_pool(part, harmony)
            pool.sort(key=lambda p: (abs(p[0] - center), p[0]))
            root = _pitch_class(harmony['root_step'], harmony['root_alter'])
            roots = [p for p in pool if (p[0] + transposition) % 12 == root]
            attack = attacks.get(harmony['harmony_id'], 0)
            cadence = (phrase['cadence'] != 'continuation' and measure == phrase['end_measure']
                and onset + duration == measures[measure])
            if attack == 0 or cadence:
                require(bool(roots), 'PITCH_MOTION_BASS_STRUCTURAL_ROOT_CAPACITY')
                expected = roots[0]
            else:
                legal = [p for p in pool if bounds['sounding_min'] <= p[0] + transposition <= bounds['sounding_max']]
                members = sorted({p[0] % 12 for p in legal},
                    key=lambda pc: ((pc + transposition - root) % 12, pc))
                require(bool(members), 'PITCH_MOTION_BASS_REGISTER_CAPACITY')
                descriptor = bass_descriptor(source['seed'], policy, voice['voice_id'],
                    phrase['start_measure'], index, attack, len(members))
                target = members[descriptor['member_index']]
                expected = min(legal, key=lambda p: bass_selection_key(p, target, previous, center))
            note = event['notes'][0]
            pitch = note['written_pitch']
            require(type(pitch) is dict and set(pitch) == {'step', 'octave', 'alter'}
                and type(pitch['step']) is str and pitch['step'] in tuple('cdefgab')
                and type(pitch['octave']) is int and type(pitch['alter']) is int
                and type(note['sounding_midi']) is int, 'PITCH_MOTION_BASS_NOTE_FIELDS')
            diatonic = pitch['octave'] * 7 + 'cdefgab'.index(pitch['step'])
            midi = 12 * (pitch['octave'] + 1) + (0, 2, 4, 5, 7, 9, 11)[diatonic % 7] + pitch['alter']
            require((midi, diatonic, pitch['alter']) == expected
                and note['sounding_midi'] == midi + transposition
                and bounds['sounding_min'] <= note['sounding_midi'] <= bounds['sounding_max'],
                'PITCH_MOTION_BASS_REALIZED_SELECTION')
            previous = midi
            attacks[harmony['harmony_id']] = attack + 1


def _bass_pool(part, harmony):
    """Spell surviving concert degrees in the declared instrument's written frame."""
    from .continuity import INTERVALS, NATURALS
    structured = harmony.get('semantic_policy') in {'structured-harmony-v1', 'structured-harmony-extensions-v1'}
    if structured:
        from score_data_generator.notation.structured_harmony import recipe_tones
        tones = [(degree - 1, semitones) for degree, semitones in recipe_tones(
            {'kind': harmony['harmony_kind'], 'quality': harmony['quality'], 'degrees': harmony['degrees']},
            policy_id=harmony['semantic_policy'])]
    else:
        offsets = (0, 3, 4) if harmony['quality'] == 'sus4' else (0, 2, 4, 6)
        tones = list(zip(offsets, INTERVALS[harmony['quality']]))
    values, by_midi = set(), {}
    bounds = part['declared_range']
    for octave in range(1, 8):
        root_degree = octave * 7 + 'cdefgab'.index(harmony['root_step'])
        root_midi = 12 * (octave + 1) + NATURALS[root_degree % 7] + harmony['root_alter']
        for offset, semitones in tones:
            degree = root_degree + offset - part['transposition_diatonic']
            midi = root_midi + semitones - part['transposition_semitones']
            alter = midi - (12 * (degree // 7 + 1) + NATURALS[degree % 7])
            if -2 <= alter <= 2 and bounds['written_min'] <= midi <= bounds['written_max']:
                value = (midi, degree, alter)
                values.add(value)
                by_midi.setdefault(midi, value)
    pool = [by_midi[midi] for midi in sorted(by_midi)] if structured else sorted(values)
    require(bool(pool), 'PITCH_MOTION_BASS_HARMONIC_CAPACITY')
    return pool
