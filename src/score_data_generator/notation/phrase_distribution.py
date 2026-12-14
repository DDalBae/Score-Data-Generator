"""Explicit role/section choices compiled into existing musical components.

This portable owner selects values before events. It does not render, synthesize
evidence, or import a composer. The independent reader replays these choices.
"""
from copy import deepcopy
from hashlib import sha256

POLICY = 'role-aware-phrase-distribution-v1'


def require(ok, reason):
    if not ok:
        raise ValueError('PHRASE_DISTRIBUTION_' + reason)


def normalize_policy(value):
    require(type(value) is dict and set(value) == {'policy_id', 'level', 'variation_seed'}, 'FIELDS')
    require(value['policy_id'] == POLICY and type(value['level']) is str
        and value['level'] in {'balanced', 'detailed'} and type(value['variation_seed']) is int
        and 0 <= value['variation_seed'] <= 15, 'VALUES')
    return dict(value)


def stream(seed, selection, part, voice, phase):
    selection = normalize_policy(selection)
    require(type(seed) is int and 0 <= seed < 2**64, 'SOURCE_SEED')
    return sha256(':'.join(map(str, (seed, POLICY, selection['variation_seed'], part, voice, phase))).encode()).digest()


def components(selection, declarations):
    """Compile the bounded winds selection; no presentation enters this plan."""
    selection = normalize_policy(selection)
    require([(p['instrument_id'], p['role']) for p in declarations] ==
        [('flute', 'melody'), ('clarinet_bb', 'support'), ('cello', 'bass')], 'WIND_TOPOLOGY')
    from .part_rhythm import AUTO_POLICY
    from .expression_plan import PART_POLICY
    from .pitch_motion import POLICY as MOTION
    points, hairpins = [], []
    for index, part in enumerate(declarations[:2], 1):
        def anchor(bar, last=False):
            return {'part_id': part['part_id'], 'voice_role': part['role'],
                'measure_index': bar, 'event_selector': 'last_pitched' if last else 'first_pitched'}
        for suffix, target, bar, last in (('p', 'dynamic:p', 5, False),
                ('f', 'dynamic:f', 6, True), ('tenuto', 'articulation:tenuto', 8, False)):
            points.append({'id': f'distribution_{index}_{suffix}', 'target': target, 'anchor': anchor(bar, last)})
        hairpins.append({'id': f'distribution_{index}_cres', 'target': 'hairpin:cres',
            'start': anchor(5), 'end': anchor(6, True)})
    return {
        'grammar': {'part_rhythm_plan': {'policy_id': AUTO_POLICY},
            'phrase_variation': {'policy_id': 'phrase-variation-v1',
                'form': 'statement_contrast_return', 'variation_seed': selection['variation_seed']},
            'state_context': {'policy_id': 'pitched-state-context-v1', 'clef_changes': [],
                'ties': [{'voice_id': f'voice_{i}_1', 'from_measure': 6, 'leaf_index': 0} for i in (1, 2)]}},
        'pitch_motion': {'policy_id': MOTION, 'variation_seed': selection['variation_seed'],
            'voices': [{'part_id': declarations[2]['part_id'], 'voice_id': 'voice_3_1', 'behavior': 'chordal_bass'}]},
        'notation': {'policy': 'common-pitched-notation-v1',
            'targets': sorted({r['target'] for r in points + hairpins}),
            'expression_plan': {'policy_id': PART_POLICY, 'points': points, 'hairpins': hairpins}}}


def expand_music(music, *, canonical=False):
    """The public selector has one authority; explicit overlapping plans reject."""
    value = deepcopy(music)
    selection = normalize_policy(value['phrase_distribution'])
    declared = value.get('instrumentation', {}).get('parts', [])
    compiled = components(selection, declared)
    grammar = value.setdefault('grammar', {})
    require(type(grammar) is dict, 'GRAMMAR_OBJECT')
    from .expression_plan import normalize_plan
    for key, expected in compiled['grammar'].items():
        if key in grammar:
            require(canonical and grammar[key] == expected, 'EXPLICIT_GRAMMAR_AUTHORITY_CONFLICT')
        grammar[key] = expected
    for key in ('pitch_motion', 'notation'):
        expected = compiled[key]
        if key in value:
            actual = value[key]
            if canonical and key == 'notation':
                require(actual.get('policy') == expected['policy']
                    and actual.get('targets') == expected['targets']
                    and normalize_plan(actual.get('expression_plan')) == normalize_plan(expected['expression_plan']),
                    'EXPLICIT_NOTATION_AUTHORITY_CONFLICT')
                continue
            require(canonical and actual == expected, 'EXPLICIT_COMPONENT_AUTHORITY_CONFLICT')
        value[key] = expected
    value['phrase_distribution'] = selection
    return value


def check_context(family, intent):
    choice = normalize_policy(intent['phrase_distribution'])
    from .beat_repeats import selected_v2 as beat_v2
    require(family == 'ensemble_score_bounded' and intent.get('composition', {}).get('policy_id') == 'composable-music-v1' and (intent['measure_count'] == 8) and ((intent['meter_count'], intent['meter_unit']) in {(4, 4), (6, 8)}) and (intent['texture'] == 'roles') and (intent['register_profile'] == 'normal') and (intent['navigation'] == 'none') and (intent['rest_plan'] == 'none') and (intent['harmony']['display'] is False) and (intent['harmony']['slash_bass'] is False), 'WIND_FRAME')
    require(not set(intent) & {'polyphony', 'piano_layout', 'tablature', 'rhythm_section', 'repedal', 'ensemble_interaction', *([] if beat_v2(intent.get('beat_repeats')) else ['beat_repeats']), 'voicing', 'harmony_bass', 'harmony_response', 'tempo_timeline'}, 'UNSUPPORTED_COMPONENT')
    compiled = components(choice, intent['instrumentation']['parts'])
    require(all((intent['grammar'].get(k) == v for k, v in compiled['grammar'].items())) and intent.get('pitch_motion') == compiled['pitch_motion'], 'COMPILED_COMPONENT_BINDING')
    from .expression_plan import normalize_plan
    require(normalize_plan(intent['notation']['expression_plan']) == normalize_plan(compiled['notation']['expression_plan']), 'COMPILED_EXPRESSION_BINDING')
    if 'measure_repeats' in intent:
        from .measure_repeats import normalize_policy as normalize_repeat, selected_v2
        repeat = normalize_repeat(intent['measure_repeats'], 8)
        require(selected_v2(repeat) and len(repeat['blocks']) == 1 and (repeat['blocks'][0]['part_id'] == intent['instrumentation']['parts'][1]['part_id']) and (repeat['blocks'][0]['voice_id'] == 'voice_2_1') and (repeat['blocks'][0]['source_start_measure'] == 1) and (repeat['blocks'][0]['unit_measures'] == 1) and (repeat['blocks'][0]['repeat_count'] == 3), 'WIND_REPEAT_SCOPE')


def resolve_rhythm(*, source_seed, selection, part_ids, meter, repeat_policy=None):
    """Complete exact packets: statement, answer, development, release.

    The owner streams decide motif orientation within functional sections.
    Repeat targets are deliberately copied, never counted as varied material.
    """
    from .part_rhythm import AUTO_POLICY, normalize_plan
    selection = normalize_policy(selection)
    require(tuple(meter) in {(4, 4), (6, 8)} and len(part_ids) == 3, 'RHYTHM_FRAME')
    compound = tuple(meter) == (6, 8)
    groups = 2 if compound else 4
    detailed = selection['level'] == 'detailed'
    tables = []
    for i, part in enumerate(part_ids, 1):
        bits = stream(source_seed, selection, part, f'voice_{i}_1', 'cells')
        def row(*names):
            values = list(names)
            return (values * groups)[:groups]
        if i < 3:
            theme = row('eighths', 'pulse')
            if bits[0] % 2: theme.reverse()
            bars = [theme, row('offbeat_eighths', 'eighths'),
                row('sixteenths' if detailed else 'eighths', 'pulse'),
                row('group_rest', 'pulse'),
                row('burst32' if detailed else 'sixteenths', 'eighths'),
                row('triplet_then_tail' if detailed else 'eighths', 'pulse'),
                row('pulse', 'eighths'), row('offbeat_eighths', 'pulse')]
            # An ordinary 6/8 antecedent has 8 fresh attacks and one real rest.
            if repeat_policy is not None and i == 2:
                bars[:4] = [row('offbeat_eighths', 'sixteenths') for _ in range(4)]
        else:
            bars = [row('pulse', 'eighths'), row('offbeat_eighths', 'pulse'),
                row('eighths', 'pulse'), row('pulse', 'group_rest'),
                row('eighths', 'pulse'), row('pulse', 'eighths'), row('pulse'), row('pulse')]
        tables.append({'part_id': part, 'bars': [{'measure_index': n, 'cells': cells}
            for n, cells in enumerate(bars, 1)]})
    return normalize_plan({'policy_id': AUTO_POLICY, 'selection_seed': source_seed, 'parts': tables},
        part_ids=part_ids, measure_count=8, group_count=groups, canonical=True)


def melody_choice(seed, selection, part, voice, phrase_start, ordinal, center, candidates,
                  previous, previous_motion, chord_pcs, strong, history):
    """Reuse the finite motive/ranking owner with an independent wind stream."""
    from .pitch_motion import melody_descriptor, melody_selection_key
    local_seed = int.from_bytes(stream(seed, selection, part, voice, 'pitch')[:8], 'big')
    descriptor = melody_descriptor(local_seed, selection, voice, phrase_start, ordinal, center)
    require(bool(candidates), 'PITCH_CAPACITY')
    return min(candidates, key=lambda p: melody_selection_key((p[0],), descriptor['target_midi'],
        previous, previous_motion, chord_pcs, strong, history) + (p[1], p[2]))
