"""Public opt-in family adapter into the unchanged GenerationRequest compiler."""
from copy import deepcopy
from score_data_generator.notation.capability_routing import family_request


def build_request(selection, *, root_seed, music, fonts=None, capture=None, budgets=None):
    """Return ordinary public JSON; defaults never select a musical schedule."""
    if type(root_seed) is not int or not 0 <= root_seed < 2**63:
        raise ValueError('CAPABILITY_ROOT_SEED')
    value = {'schema_version': 'sdg_generation_request', 'root_seed': root_seed,
        'families': [family_request(selection, music)]}
    for key, item in (('fonts', fonts), ('capture', capture), ('budgets', budgets)):
        if item is not None:
            value[key] = deepcopy(item)
    return value
