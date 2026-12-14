"""Closed per-recipe chord-member bass selection and diatonic spelling."""
POLICY = 'chord-member-bass-v1'
V2_POLICY = 'explicit-harmony-bass-v2'
SUPPORTED_POLICIES = (POLICY, V2_POLICY)
DEGREES = frozenset((1, 2, 3, 4, 5, 7))
NATURAL = dict(zip('cdefgab', (0, 2, 4, 5, 7, 9, 11)))

def normalize_policy(value, harmony=None):
    if type(value) is dict and value.get('policy_id') == V2_POLICY:
        return _normalize_v2(value, harmony)
    if (type(value) is not dict or set(value) != {'policy_id', 'degrees'}
            or value['policy_id'] != POLICY or type(value['degrees']) is not list
            or not 1 <= len(value['degrees']) <= 8
            or any(d is not None and (type(d) is not int or d not in DEGREES)
                for d in value['degrees'])):
        raise ValueError('HARMONY_BASS_FIELDS_OR_DEGREES')
    result = {'policy_id': POLICY, 'degrees': list(value['degrees'])}
    if harmony is not None:
        from .structured_harmony import SUPPORTED_POLICIES, recipe_tones
        if (harmony.get('policy_id') not in SUPPORTED_POLICIES
                or harmony.get('slash_bass') is not False
                or len(harmony.get('symbols', ())) != len(result['degrees'])):
            raise ValueError('HARMONY_BASS_RECIPE_OR_DUPLICATE_AUTHORITY')
        for recipe, degree in zip(harmony['symbols'], result['degrees']):
            if recipe['kind'] == 'no_chord':
                if degree is not None:
                    raise ValueError('HARMONY_BASS_NC_REQUIRES_NULL')
            elif degree is None or degree not in dict(recipe_tones(recipe,
                    policy_id=harmony['policy_id'])):
                raise ValueError('HARMONY_BASS_DEGREE_NOT_SURVIVING')
    return result

def spelled_degree(step, alter, recipe, policy_id, degree):
    from .structured_harmony import recipe_tones
    if recipe['kind'] == 'no_chord':
        if degree is not None:
            raise ValueError('HARMONY_BASS_NC_REQUIRES_NULL')
        return None, 0
    tones = dict(recipe_tones(recipe, policy_id=policy_id))
    if type(degree) is not int or degree not in DEGREES or degree not in tones:
        raise ValueError('HARMONY_BASS_DEGREE_NOT_SURVIVING')
    extended = policy_id == 'structured-harmony-timeline-v1'
    if step not in NATURAL or type(alter) is not int or alter not in ((-2,-1,0,1,2) if extended else (-1, 0, 1)):
        raise ValueError('BASS_SPELLING_UNSUPPORTED')
    target = 28 + 'cdefgab'.index(step) + degree - 1
    selected_step = 'cdefgab'[target % 7]
    natural = 12 * (target // 7 + 1) + NATURAL[selected_step]
    selected_alter = 60 + NATURAL[step] + alter + tones[degree] - natural
    if selected_alter not in ((-2,-1,0,1,2) if extended else (-1, 0, 1)):
        raise ValueError('BASS_SPELLING_UNSUPPORTED')
    return selected_step, selected_alter

def selection_rows(policy, harmonies, harmony_policy):
    policy = normalize_policy(policy, harmony_policy)
    if policy['policy_id'] == V2_POLICY:
        return _selection_rows_v2(policy, harmonies, harmony_policy)
    rows = []
    for index, harmony in enumerate(harmonies):
        recipe_index = index % len(policy['degrees'])
        degree = policy['degrees'][recipe_index]
        recipe = harmony_policy['symbols'][recipe_index]
        step, alter = spelled_degree(harmony['root_step'], harmony['root_alter'],
            recipe, harmony_policy['policy_id'], degree)
        rows.append({'harmony_id': harmony['harmony_id'], 'recipe_index': recipe_index,
            'degree': degree, 'selected_step': step, 'selected_alter': alter})
    return rows


def normalize_selection(value):
    """The explicit v2 choice has one spelling authority; N.C. uses null."""
    if value is None:
        return None
    if type(value) is not dict:
        raise ValueError('HARMONY_BASS_V2_SELECTION_FIELDS_OR_VALUE')
    kind = value.get('kind')
    if (kind == 'member_degree' and set(value) == {'kind', 'degree'}
            and type(value['degree']) is int and value['degree'] in DEGREES):
        return {'kind': kind, 'degree': value['degree']}
    if (kind == 'nonmember_interval'
            and set(value) == {'kind', 'diatonic_degree', 'semitones'}
            and type(value['diatonic_degree']) is int and value['diatonic_degree'] == 4
            and type(value['semitones']) is int and value['semitones'] == 6):
        return {'kind': kind, 'diatonic_degree': 4, 'semitones': 6}
    raise ValueError('HARMONY_BASS_V2_SELECTION_FIELDS_OR_VALUE')


def _check_selection(value, recipe, policy_id):
    from .structured_harmony import recipe_tones
    selected = normalize_selection(value)
    if recipe['kind'] == 'no_chord':
        if selected is not None:
            raise ValueError('HARMONY_BASS_NC_REQUIRES_NULL')
        return selected
    if selected is None:
        raise ValueError('HARMONY_BASS_CHORD_REQUIRES_SELECTION')
    tones = dict(recipe_tones(recipe, policy_id=policy_id))
    if selected['kind'] == 'member_degree':
        if selected['degree'] not in tones:
            raise ValueError('HARMONY_BASS_DEGREE_NOT_SURVIVING')
    elif selected['semitones'] % 12 in {interval % 12 for interval in tones.values()}:
        raise ValueError('HARMONY_BASS_NONMEMBER_IS_RECIPE_MEMBER')
    return selected


def _normalize_v2(value, harmony):
    if (set(value) != {'policy_id', 'selections'}
            or type(value['selections']) is not list
            or not 1 <= len(value['selections']) <= 8):
        raise ValueError('HARMONY_BASS_V2_FIELDS_OR_SELECTIONS')
    result = {'policy_id': V2_POLICY,
        'selections': [normalize_selection(s) for s in value['selections']]}
    if harmony is not None:
        from .structured_harmony import SUPPORTED_POLICIES as HARMONY_POLICIES
        if (type(harmony) is not dict or harmony.get('policy_id') not in HARMONY_POLICIES
                or harmony.get('slash_bass') is not False
                or len(harmony.get('symbols', ())) != len(result['selections'])):
            raise ValueError('HARMONY_BASS_RECIPE_OR_DUPLICATE_AUTHORITY')
        for recipe, selected in zip(harmony['symbols'], result['selections'], strict=True):
            _check_selection(selected, recipe, harmony['policy_id'])
    return result


def selection_at(policy, recipe_index):
    """Return the version's declared choice without changing historical v1."""
    policy = normalize_policy(policy)
    if type(recipe_index) is not int or recipe_index < 0:
        raise ValueError('HARMONY_BASS_RECIPE_INDEX')
    values = policy['selections'] if policy['policy_id'] == V2_POLICY else policy['degrees']
    return values[recipe_index % len(values)]


def spelled_selection(step, alter, recipe, policy_id, selection):
    selected = _check_selection(selection, recipe, policy_id)
    if selected is None:
        return None, 0
    if selected['kind'] == 'member_degree':
        return spelled_degree(step, alter, recipe, policy_id, selected['degree'])
    if step not in NATURAL or type(alter) is not int or alter not in (-1, 0, 1):
        raise ValueError('BASS_SPELLING_UNSUPPORTED')
    target = 28 + 'cdefgab'.index(step) + selected['diatonic_degree'] - 1
    selected_step = 'cdefgab'[target % 7]
    natural = 12 * (target // 7 + 1) + NATURAL[selected_step]
    selected_alter = 60 + NATURAL[step] + alter + selected['semitones'] - natural
    if selected_alter not in (-1, 0, 1):
        raise ValueError('BASS_SPELLING_UNSUPPORTED')
    return selected_step, selected_alter


def target_for_selection(step, alter, recipe, policy_id, selection):
    """Root choice prints no slash; the actual bass still uses the root."""
    selected = _check_selection(selection, recipe, policy_id)
    target = spelled_selection(step, alter, recipe, policy_id, selected)
    return (None, 0) if selected is None or selected == {'kind': 'member_degree', 'degree': 1} else target


def _selection_rows_v2(policy, harmonies, harmony_policy):
    rows = []
    for index, harmony in enumerate(harmonies):
        recipe_index = index % len(policy['selections'])
        selected = selection_at(policy, recipe_index)
        recipe = harmony_policy['symbols'][recipe_index]
        step, alter = spelled_selection(harmony['root_step'], harmony['root_alter'],
            recipe, harmony_policy['policy_id'], selected)
        rows.append({'harmony_id': harmony['harmony_id'], 'recipe_index': recipe_index,
            'selection': selected, 'selected_step': step, 'selected_alter': alter})
    return rows
