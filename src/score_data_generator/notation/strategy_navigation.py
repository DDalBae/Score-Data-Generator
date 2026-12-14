"""Current shared-plan selection of the existing bounded navigation owner."""
from copy import deepcopy
from .navigation_policy import POLICY, from_request
from .rule_sampling import choose


def normalize(value, count):
    if value == 'none': return value
    if type(value) is not dict: raise ValueError('STRATEGY_NAVIGATION_SELECTION')
    from_request(value, 'navigation_validation', count)
    return deepcopy(value)


def select(value, count, seed):
    if value == 'auto':
        value = choose(['current-navigation', seed, count], ('none','whole_repeat'))
    if value == 'whole_repeat':
        value = dict(policy_id=POLICY,repeats=[dict(id='whole',start_measure=1,end_measure=count,times=2)],
            endings=[],marks=[],after_jump_repeats='skip',max_steps=256,max_visits_per_measure=8)
    return normalize(value,count)


def targets(value):
    if value == 'none': return []
    return sorted((['navigation:repeat'] if value['repeats'] else [])
        + (['navigation:ending'] if value['endings'] else [])
        + ['navigation:'+row['kind'] for row in value['marks']])
