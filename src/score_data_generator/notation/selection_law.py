"""Current musical choice laws; no producer, task files or rendering state.

Complexity and musical obligations define the domain before this law is used.
Mixed selection draws one law per declared episode, never silently per note.
"""
MODES = ('context_weighted', 'free', 'mixed')
REVISION = 'conditional-musical-paths-1'


def normalize_mode(value):
    if type(value) is not str or value not in MODES:
        raise ValueError('MUSIC_SELECTION_MODE')
    return value


def mode_for(value):
    if not isinstance(value, dict):
        return None
    policy = value.get('policy', value)
    selection = policy.get('sampling', policy)
    mode = selection.get('variety', selection).get('selection_mode')
    return None if mode is None else normalize_mode(mode)


def laws_for(mode, seed, scope, episodes):
    from .rule_sampling import choose
    mode = normalize_mode(mode)
    if type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError('MUSIC_SELECTION_SEED')
    return tuple(mode if mode != 'mixed' else choose(
        [REVISION, seed, 'episode_law', scope, episode],
        ('context_weighted', 'free')) for episode in episodes)


def episode(selection, scope, identity):
    """Resolve one stable law for a whole, typed musical decision group."""
    policy = selection.get('policy', selection)
    mode = mode_for(policy)
    return (laws_for(mode, policy['root_seed'], scope, (identity,))[0]
            if mode is not None else 'context_weighted')


def draw(mode, address, candidates, *, costs=None, weights=None):
    """A conditional local draw, not a whole-path uniformity claim."""
    from .rule_sampling import choose
    mode = normalize_mode(mode)
    if mode == 'mixed':
        raise ValueError('MUSIC_EPISODE_LAW_MUST_BE_RESOLVED')
    return choose(address, candidates, law=mode, costs=costs if mode == 'context_weighted' else None,
                  weights=weights if mode == 'context_weighted' else None)
