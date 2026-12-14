"""Explicit finite procedural shadow instances grouped by their light owner."""
from .instance_ids import identity, ordered
from .validation import fields, number, integer, vector, choice

POLICY = 'procedural-shadow-instances-v2'
SHAPES = ('soft_patch', 'curved_edge', 'band_array', 'irregular_patch')


def normalize_shadow(value):
    if type(value) is not dict:
        raise ValueError('OPTICS_SHADOW_INSTANCE')
    shape = choice(value.get('shape'), SHAPES, 'SHADOW_SHAPE')
    additions = {
        'soft_patch': {}, 'curved_edge': {'curvature': .35, 'phase_degrees': 0.},
        'band_array': {'band_count': 3, 'fill_fraction': .4},
        'irregular_patch': {'irregularity': .2, 'phase_degrees': 0.}}[shape]
    result = fields(value, {'shadow_id': 'shadow', 'shape': shape, 'center_uv': [.5, .5],
        'size_uv': [.35, .6], 'angle_degrees': 0., 'softness_uv': .035,
        'strength': .55, 'light_ids': ['key'], **additions}, 'SHADOW_INSTANCE')
    result['shadow_id'] = identity(result['shadow_id'])
    result['center_uv'] = vector(result['center_uv'], 2, 0, 1, 'SHADOW_CENTER')
    result['size_uv'] = vector(result['size_uv'], 2, .02, 2, 'SHADOW_SIZE')
    for name, lo, hi in [('angle_degrees', -180, 180), ('softness_uv', .001, .3), ('strength', 0, 1),
                         ('curvature', 0, .8), ('phase_degrees', -180, 180),
                         ('fill_fraction', .1, .85), ('irregularity', 0, .35)]:
        if name in result: result[name] = number(result[name], lo, hi, 'SHADOW_' + name.upper())
    if 'band_count' in result: result['band_count'] = integer(result['band_count'], 2, 6, 'SHADOW_BAND_COUNT')
    ids = result['light_ids']
    if type(ids) is not list or not 1 <= len(ids) <= 4 or any(type(v) is not str for v in ids) or len(set(ids)) != len(ids):
        raise ValueError('OPTICS_SHADOW_LIGHT_IDS')
    result['light_ids'] = sorted(identity(v) for v in ids)
    return result


def normalize_illumination_v2(value):
    result = fields(value, {'policy_id': POLICY, 'strength': 1., 'ambient': .6,
        'lights': [{'light_id': 'key', 'direction_world': [-.3, -.2, 1.], 'weight': .4}],
        'shadows': [], 'reflection_link': 'independent'}, 'ILLUMINATION_V2')
    if result['policy_id'] != POLICY: raise ValueError('OPTICS_ILLUMINATION_POLICY')
    for name in ('strength', 'ambient'): result[name] = number(result[name], 0, 1, 'ILLUMINATION_' + name.upper())
    lights = []
    if type(result['lights']) is not list: raise ValueError('OPTICS_ILLUMINATION_LIGHTS')
    for value in result['lights']:
        light = fields(value, {'light_id': 'key', 'direction_world': [0., 0., 1.], 'weight': .4}, 'ILLUMINATION_LIGHT')
        light['light_id'] = identity(light['light_id'])
        light['direction_world'] = vector(light['direction_world'], 3, -10000, 10000, 'LIGHT_DIRECTION', unit=True)
        light['weight'] = number(light['weight'], 0, 1, 'LIGHT_WEIGHT')
        lights.append(light)
    result['lights'] = ordered(lights, key='light_id', minimum=1)
    if sum(v['weight'] for v in lights) > 1: raise ValueError('OPTICS_ILLUMINATION_DIRECT_BOUND')
    if type(result['shadows']) is not list: raise ValueError('OPTICS_SHADOW_INSTANCES')
    result['shadows'] = ordered([normalize_shadow(v) for v in result['shadows']], key='shadow_id')
    light_ids = {v['light_id'] for v in lights}
    if any(not set(v['light_ids']) <= light_ids for v in result['shadows']):
        raise ValueError('OPTICS_SHADOW_UNKNOWN_LIGHT')
    result['reflection_link'] = choice(result['reflection_link'], {'independent', 'shared_ids'}, 'ILLUMINATION_REFLECTION_LINK')
    return result
