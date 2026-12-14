"""Bounded difficulty choices for the common pre-event variation compiler."""
from copy import deepcopy

POLICY = 'difficulty-conditioned-variation-v1'
V2_POLICY = 'difficulty-conditioned-variation-v2'
TEXTURE_POLICY = 'difficulty-planned-piano-textures-v1'
GRADES = ('D1', 'D2', 'D3', 'D4', 'D5')
BASES = (8, 16, 16, 32, 64)
DEPTHS = (0, 0, 1, 1, 2)


def selected(value):
    return isinstance(value, dict) and value.get('policy_id') in (POLICY, V2_POLICY)


def normalize(value, *, root_seed=None, canonical=True):
    fields = {'policy_id', 'difficulty', 'variation_seed', 'register_seed'}
    v2 = isinstance(value, dict) and value.get('policy_id') == V2_POLICY
    if v2:
        fields |= {'register_style', 'bass_style'}
        if not canonical or 'form' in value:
            fields.add('form')
    if type(value) is dict and 'batch' in value:
        from .variation_streams import normalize as batch_address
        batch_address(value['batch'])
        fields.add('batch')
    if canonical:
        fields |= {'root_seed', 'level'}
    if (type(value) is not dict or set(value) != fields or not selected(value)
            or type(value['difficulty']) is not str or value['difficulty'] not in GRADES
            or any(type(value[k]) is not int or not 0 <= value[k] <= 65535
                for k in ('variation_seed', 'register_seed'))):
        raise ValueError('DIFFICULTY_SELECTION')
    if v2:
        from .form_variation import normalize_form
        if value.get('form') is not None:
            normalize_form(value['form'])
        if (value['register_style'] not in ('balanced', 'wide_contrast')
                or value['bass_style'] not in ('preserve', 'developed')):
            raise ValueError('DIFFICULTY_STYLE')
    if 'batch' in value:
        from .variation_streams import POLICY as BATCH_V1, V2_POLICY as BATCH_V2
        if value['batch']['policy_id'] != (BATCH_V2 if v2 else BATCH_V1):
            raise ValueError('DIFFICULTY_BATCH_VERSION_BINDING')
    level = 'balanced' if value['difficulty'] in ('D1', 'D2') else 'detailed'
    seed = value['root_seed'] if canonical else root_seed
    if (type(seed) is not int or not 0 <= seed < 2**63
            or root_seed is not None and root_seed != seed
            or canonical and value['level'] != level):
        raise ValueError('DIFFICULTY_SEED_OR_DERIVED_LEVEL')
    result = {**value, 'root_seed': seed, 'level': level}
    if v2 and result.get('form') is None:
        result.pop('form', None)
    return result


def grade(selection):
    return GRADES.index(normalize(selection)['difficulty']) + 1


def context(selection, kind, count, meter):
    g = grade(selection)
    if (kind not in ('grouped', 'wind', 'kit', 'sustained')
            or tuple(meter) not in ((4, 4), (6, 8))
            or count not in ((8,) if kind in ('kit', 'sustained') else (8, 16, 24))
            or kind == 'sustained' and g < 4):
        raise ValueError('DIFFICULTY_FAMILY_SCOPE')
    if selection['policy_id'] == V2_POLICY and ((selection.get('form') is not None) != (kind in ('grouped', 'wind'))):
        raise ValueError('DIFFICULTY_FORM_OWNER')
    return g


def condition_rows(selection, kind, count, meter, rows):
    """Finite activity/palette decisions made before cells and pitches exist."""
    g = context(selection, kind, count, meter)
    result = []
    for b in rows:
        row = dict(b)
        if g == 1:
            row['activity'] = 'release' if b['activity'] in ('sparse', 'release') else 'response'
            row['rhythm_variant'] %= 2
            if row['texture'] != 'NOT_APPLICABLE':
                row['texture'] = 'sustained_chords'
            row['register_band'] = 'middle'
        elif g == 2:
            row['activity'] = 'response' if b['activity'] == 'dense' else b['activity']
            if row['texture'] != 'NOT_APPLICABLE':
                row['texture'] = 'offbeat_chords' if b['measure_index'] % 2 else 'sustained_chords'
            row['register_band'] = 'middle'
        result.append(row)
    if selection['policy_id'] == V2_POLICY and kind == 'wind' and g >= 4:
        from .score_variation import stream
        # Two nonadjacent development windows per permanent voice. The second
        # is a response at a different time; endpoints are planned before cells.
        for vi, voice in enumerate(dict.fromkeys(b['voice_id'] for b in result)):
            first = 2 + vi % 2
            last = count // 2 + 2 + vi % 2
            targets = (first, min(count - 2, last))
            silence = min(count - 1, targets[0] + 2)
            for row in result:
                if row['voice_id'] != voice:
                    continue
                row['part_development'] = row['measure_index'] in targets
                row['motion_window'] = bool(vi == 2 and row['part_development'])
                if row['part_development']:
                    row['activity'] = 'dense'
                    row['rhythm_variant'] = 3 + 4 * (stream(selection, kind, count,
                        'rhythm', voice, row['measure_index'], 'development') % 3)
                    if vi == 2:
                        row['bass_pattern'] = 'chord_member'
                elif row['measure_index'] == silence:
                    row['activity'] = 'silence'
    return result


def condition_components(music, family, resolved, components):
    """Select existing component palettes; never edit completed musical events."""
    from .score_variation import voice_rows, stream
    s, kind, n = resolved['policy'], resolved['kind'], resolved['measure_count']
    pickup = resolved['sections'][0]['section_id'] == 'pickup_intro'
    g = context(s, kind, n - int(pickup), resolved['meter'])
    result = deepcopy(components)
    if kind in ('grouped', 'wind'):
        windows = []
        if g >= 3:
            for voice, role in voice_rows(family, music):
                v2_wind = s['policy_id'] == V2_POLICY and kind == 'wind' and g >= 4
                if role != 'melody' and not (v2_wind and role == 'support'):
                    continue
                bars = ([b['measure_index'] for b in resolved['bars']
                    if b['voice_id'] == voice and b.get('part_development')] if v2_wind else
                    [sec['start_measure'] + min(1, sec['measure_count'] - 1)
                        for sec in resolved['sections'][int(pickup):-1]])
                silent = {b['measure_index'] for b in resolved['bars']
                    if b['voice_id'] == voice and b['activity'] == 'silence'}
                for i, bar in enumerate(bars):
                    if bar in silent:
                        continue
                    row = {'voice_id': voice, 'measure_index': bar, 'onset': [0, 1],
                        'kind': 'nested' if g == 5 and i == 0 and role == 'melody' else 'mixed' if g >= 4 and i % 2 else 'flat',
                        'ratio': [3, 2], 'span': [1, 4], 'pattern': 'notes'}
                    if row['kind'] == 'nested':
                        row.update(inner_ratio=[3, 2], inner_slot=1)
                    elif row['kind'] == 'mixed':
                        row['pattern'] = 'long_short'
                    elif g == 3 and stream(s, kind, n, 'rhythm', voice, bar) % 2:
                        row['ratio'] = [5, 4]
                    windows.append(row)
        result['grammar.metric_rhythm']['windows'] = windows
        if kind == 'grouped':
            # Explicit voicing occurrences remain the pitch owner's authority.
            # The reader checks actual cardinality, including partial ties.
            if s['policy_id'] == POLICY:
                result['polyphony']['policy_id'] = TEXTURE_POLICY
            result['polyphony']['chord_size'] = 3 if g <= 2 else 4
        for v in result['register_plan']['voices']:
            if s['policy_id'] == POLICY and kind == 'grouped' and v['voice_id'] == 'voice_1_melody':
                v['written_range'] = [66, 90]
            for region in v['regions']:
                if g <= 2:
                    region['band'] = 'middle'
        if s['policy_id'] == V2_POLICY and kind == 'wind' and g >= 4:
            from .expression_plan import normalize_plan
            points = []; hairpins = []
            for part, (voice, role) in enumerate(voice_rows(family, music), 1):
                bars = [b['measure_index'] for b in resolved['bars']
                    if b['voice_id'] == voice and b.get('part_development')]
                def anchor(bar, position):
                    return {'part_id': 'part_'+str(part), 'voice_role': role,
                        'measure_index': bar, 'event_selector': position}
                prefix = 'part_'+str(part)
                points.extend([{'id': prefix+'_p', 'target': 'dynamic:p',
                    'anchor': anchor(bars[0], 'first_pitched')},
                    {'id': prefix+'_f', 'target': 'dynamic:f',
                    'anchor': anchor(bars[1], 'last_pitched')},
                    {'id': prefix+'_tenuto', 'target': 'articulation:tenuto',
                    'anchor': anchor(bars[1], 'first_pitched')}])
                hairpins.append({'id': prefix+'_cres', 'target': 'hairpin:cres',
                    'start': anchor(bars[0], 'first_pitched'),
                    'end': anchor(bars[0], 'last_pitched')})
            result['notation']['expression_plan'] = normalize_plan({
                'policy_id': 'anchored-expression-plan-v2', 'points': points,
                'hairpins': hairpins}, measure_count=n)
    return result


def rhythm_descriptor(selection, descriptor):
    g = grade(selection)
    result = {**descriptor, 'difficulty_grade': g, 'max_notated_base': BASES[g - 1]}
    if selection['policy_id'] == V2_POLICY:
        result['part_complexity_v2'] = True
    return result
