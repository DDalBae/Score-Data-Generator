"""Closed physical-mm liquid episodes; legacy list-index seed policy stays intact."""
import math
import re
from hashlib import sha256

from .policy import HISTORIES, LIQUID_KINDS

POLICY = 'paper-liquid-episodes-v1'
POLICY_V2 = 'paper-liquid-episodes-v2'
POLICY_RUNOFF = 'paper-liquid-runoff-v1'
PAPER_MM = (210., 297.)
ROLES = {
    'liquid_union_support': 'source_uv_max_geometric_liquid_support_not_sum_or_visible_ink',
    'liquid_pigment_amount': 'source_uv_one_minus_product_of_instance_pigment_transmittances',
    'liquid_drying_shore': 'source_uv_max_dry_deposition_shore_not_geometry',
    **{f'liquid_{c}_loss': f'source_uv_ordered_linear_{c}_absorption_product_loss'
       for c in ('red', 'green', 'blue')},
}


def number(value, low, high, name):
    # Compare the bound before conversion/isfinite, including enormous integers.
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError('LIQUID_EPISODE_' + name)
    return float(value)


def identity(value):
    if type(value) is not str or re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{0,31}', value) is None:
        raise ValueError('LIQUID_EPISODE_ID')
    return value


def vector(value, limits, name, nonzero=False):
    if type(value) not in (list, tuple) or len(value) != len(limits):
        raise ValueError('LIQUID_EPISODE_' + name)
    result = [number(x, lo, hi, name) for x, (lo, hi) in zip(value, limits)]
    if nonzero and not any(result):
        raise ValueError('LIQUID_EPISODE_' + name)
    return result


def radius(value):
    value = number(value, 0., 200., 'RADIUS_MM')
    coverage = math.pi * value**2 / math.prod(PAPER_MM)
    if not .005 <= coverage <= .7:
        raise ValueError('LIQUID_EPISODE_NOMINAL_COVERAGE_BOUND')
    return value


def _common(value):
    history = value.get('history', HISTORIES[0])
    if type(history) is not str or history not in HISTORIES:
        raise ValueError('LIQUID_EPISODE_HISTORY')
    result = {'center_mm': vector(value['center_mm'], ((0,210),(0,297)), 'CENTER_MM'),
        'concentration': number(value.get('concentration', .45), 0, 1, 'CONCENTRATION'),
        'moisture': number(value.get('moisture', 0.), 0, 0, 'DRY_ONLY'),
        'drying_fraction': number(value.get('drying_fraction', 1.), 1, 1, 'DRY_ONLY'), 'history': history}
    if 'seed' in value:
        seed = value['seed']
        if type(seed) is not int or not 0 <= seed < 2**64:
            raise ValueError('LIQUID_EPISODE_SEED')
        result['seed'] = seed
    return result


def _instance(value):
    required = {'instance_id','kind','center_mm','nominal_radius_mm'}
    optional = {'concentration','moisture','drying_fraction','history','seed','flow_length_mm','direction_uv','color_rgb'}
    if type(value) is not dict or not required <= value.keys() or value.keys() - required - optional:
        raise ValueError('LIQUID_EPISODE_INSTANCE_FIELDS')
    kind = value['kind']
    if type(kind) is not str or kind not in LIQUID_KINDS:
        raise ValueError('LIQUID_EPISODE_KIND')
    result = {'instance_id':identity(value['instance_id']), 'kind':kind,
        **_common(value), 'nominal_radius_mm':radius(value['nominal_radius_mm']),
        'flow_length_mm':number(value.get('flow_length_mm', 147.), 6.3, 420., 'FLOW_MM'),
        'direction_uv':vector(value.get('direction_uv', [.15,1.]), ((-10000,10000),)*2, 'DIRECTION', True)}
    color = value.get('color_rgb', [211,220,221] if kind == 'water_tide' else [147,100,55])
    if type(color) not in (list, tuple) or len(color) != 3 or any(type(x) is not int or not 35 <= x <= 245 for x in color):
        raise ValueError('LIQUID_EPISODE_COLOR')
    result['color_rgb'] = list(color)
    return result


def _cup(value):
    required = {'episode_id','center_mm','ring_radius_mm','runoff_radius_mm','runoff_length_mm','runoff_direction_uv'}
    optional = {'concentration','moisture','drying_fraction','history','seed'}
    if type(value) is not dict or not required <= value.keys() or value.keys() - required - optional:
        raise ValueError('LIQUID_EPISODE_CUP_FIELDS')
    return {'episode_id':identity(value['episode_id']), **_common(value),
        'ring_radius_mm':radius(value['ring_radius_mm']), 'runoff_radius_mm':radius(value['runoff_radius_mm']),
        'runoff_length_mm':number(value['runoff_length_mm'], 6.3, 420., 'FLOW_MM'),
        'runoff_direction_uv':vector(value['runoff_direction_uv'], ((-10000,10000),)*2, 'DIRECTION', True)}


def normalize_episodes(value):
    if type(value) is dict and value.get('policy_id') == POLICY_V2:
        return _normalize_v2(value)
    if type(value) is dict and value.get('policy_id') == POLICY_RUNOFF:
        return _normalize_runoff(value)
    if type(value) is not dict or value.get('policy_id') != POLICY or 'root_seed' not in value or value.keys() - {'policy_id','root_seed','instances','cup_episodes'}:
        raise ValueError('LIQUID_EPISODE_POLICY')
    root_seed=value['root_seed']
    if type(root_seed) is not int or not 0<=root_seed<2**64:
        raise ValueError('LIQUID_EPISODE_SEED')
    instances, cups = value.get('instances', []), value.get('cup_episodes', [])
    if type(instances) not in (list, tuple) or type(cups) not in (list, tuple) or len(instances)+2*len(cups) > 8:
        raise ValueError('LIQUID_EPISODE_INSTANCE_BOUND')
    instances, cups = [_instance(x) for x in instances], [_cup(x) for x in cups]
    ids = [r['instance_id'] for r in instances] + [r['episode_id'] for r in cups]
    if len(set(ids)) != len(ids):
        raise ValueError('LIQUID_EPISODE_DUPLICATE_ID')
    return {'policy_id':POLICY,'root_seed':root_seed, 'instances':sorted(instances,key=lambda r:r['instance_id']),
        'cup_episodes':sorted(cups,key=lambda r:r['episode_id'])}


def _normalize_v2(value):
    from score_data_generator.optics.instance_ids import material_stream_seed
    required = {'policy_id', 'master_seed', 'realization_key'}
    if not required <= value.keys() or value.keys() - required - {'instances', 'cup_episodes'}:
        raise ValueError('LIQUID_EPISODE_V2_FIELDS')
    material_stream_seed(value['master_seed'], value['realization_key'], 'validation', 'shape')
    instances, cups = value.get('instances', []), value.get('cup_episodes', [])
    if type(instances) not in (list, tuple) or type(cups) not in (list, tuple) or len(instances)+2*len(cups)>8:
        raise ValueError('LIQUID_EPISODE_INSTANCE_BOUND')
    def row(item, normalizer):
        if type(item) is not dict or 'seed' in item:
            raise ValueError('LIQUID_EPISODE_V2_INSTANCE')
        result = normalizer({k:v for k,v in item.items() if k not in ('shape_variant', 'texture_variant')})
        for name in ('shape_variant', 'texture_variant'):
            n = item.get(name, 0)
            if type(n) is not int or not 0 <= n <= 65535:
                raise ValueError('LIQUID_EPISODE_VARIANT')
            result[name] = n
        return result
    instances, cups = [row(x, _instance) for x in instances], [row(x, _cup) for x in cups]
    ids = [r['instance_id'] for r in instances]+[r['episode_id'] for r in cups]
    if len(set(ids)) != len(ids):
        raise ValueError('LIQUID_EPISODE_DUPLICATE_ID')
    return {k:value[k] for k in ('policy_id', 'master_seed', 'realization_key')} | {
        'instances':sorted(instances, key=lambda r:r['instance_id']),
        'cup_episodes':sorted(cups, key=lambda r:r['episode_id'])}


def _runoff(value):
    if type(value) is not dict or set(value) != {'profile', 'path_variant', 'max_turn_degrees'}:
        raise ValueError('LIQUID_RUNOFF_FIELDS')
    profile = value['profile']
    if type(profile) is not str or profile not in ('single_bend', 'meander'):
        raise ValueError('LIQUID_RUNOFF_PROFILE')
    variant = value['path_variant']
    if type(variant) is not int or not 0 <= variant <= 65535:
        raise ValueError('LIQUID_RUNOFF_VARIANT')
    return {'profile':profile, 'path_variant':variant,
        'max_turn_degrees':number(value['max_turn_degrees'], 0., 30., 'RUNOFF_TURN_DEGREES')}


def _normalize_runoff(value):
    from score_data_generator.optics.instance_ids import material_stream_seed
    required = {'policy_id', 'master_seed', 'realization_key'}
    if not required <= value.keys() or value.keys() - required - {'instances', 'cup_episodes'}:
        raise ValueError('LIQUID_RUNOFF_POLICY_FIELDS')
    material_stream_seed(value['master_seed'], value['realization_key'], 'validation', 'shape')
    instances, cups = value.get('instances', []), value.get('cup_episodes', [])
    if type(instances) not in (list, tuple) or type(cups) not in (list, tuple) or len(instances)+2*len(cups)>8:
        raise ValueError('LIQUID_EPISODE_INSTANCE_BOUND')
    def row(item, normalizer, *, cup):
        if type(item) is not dict or 'seed' in item:
            raise ValueError('LIQUID_RUNOFF_INSTANCE')
        result = normalizer({k:v for k,v in item.items() if k not in ('shape_variant', 'texture_variant', 'runoff')})
        for name in ('shape_variant', 'texture_variant'):
            n = item.get(name, 0)
            if type(n) is not int or not 0 <= n <= 65535:
                raise ValueError('LIQUID_EPISODE_VARIANT')
            result[name] = n
        if 'runoff' in item:
            if not cup and (result['kind'] != 'coffee_spill' or 'flow_length_mm' not in item):
                raise ValueError('LIQUID_RUNOFF_POOL_SCOPE')
            result['runoff'] = _runoff(item['runoff'])
        return result
    instances = [row(x, _instance, cup=False) for x in instances]
    cups = [row(x, _cup, cup=True) for x in cups]
    ids = [r['instance_id'] for r in instances]+[r['episode_id'] for r in cups]
    if len(set(ids)) != len(ids):
        raise ValueError('LIQUID_EPISODE_DUPLICATE_ID')
    return {k:value[k] for k in ('policy_id', 'master_seed', 'realization_key')} | {
        'instances':sorted(instances, key=lambda r:r['instance_id']),
        'cup_episodes':sorted(cups, key=lambda r:r['episode_id'])}


def instance_seed(root_seed, instance_id):
    if type(root_seed) is not int or not 0 <= root_seed < 2**64:
        raise ValueError('LIQUID_EPISODE_SEED')
    return int.from_bytes(sha256(f'{POLICY}:{root_seed}:{instance_id}'.encode()).digest()[:8], 'big')
