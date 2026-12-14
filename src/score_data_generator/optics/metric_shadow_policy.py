"""Metric silhouettes for procedural attenuation, never opaque page content."""
from .validation import fields, number, vector, choice
from .instance_ids import identity, ordered
from .phone_grip_policy import TWO_HAND_POLICY, HAND_FIELDS, default_hands, normalize_hands
from .shadow_policy import SHAPES as LEGACY_SHAPES, normalize_illumination_v2

POLICY = 'metric-shadow-instances-v1'
SHAPES = (*LEGACY_SHAPES, 'phone', 'hand', 'phone_grip')


def normalize_metric_shadow(value):
    if type(value) is not dict:
        raise ValueError('OPTICS_METRIC_SHADOW_INSTANCE')
    shape = choice(value.get('shape'), SHAPES, 'METRIC_SHADOW_SHAPE')
    additions = {'soft_patch': {}, 'curved_edge': {'curvature': .35, 'phase_degrees': 0.},
        'band_array': {'band_count': 3, 'fill_fraction': .4},
        'irregular_patch': {'irregularity': .2, 'phase_degrees': 0.},
        'phone': {'corner_radius_mm': 8.},
        'phone_grip': {'rig_policy': 'connected-phone-hand-v1',
            'corner_radius_mm': 8., 'handedness': 'right', 'hand_scale': 1.,
            'grip_height_fraction': .22, 'wrist_angle_degrees': 30.,
            'projection': 'paper_mm', 'caster_height_mm': 0.},
        'hand': {'finger_lengths': [.65, .85, .9, .7],
            'finger_splay_degrees': [-14., -5., 4., 16.],
            'finger_bend_degrees': [0., 12., 8., 20.], 'finger_width_fraction': .17,
            'finger_gap_mm': 3., 'thumb_angle_degrees': -55.,
            'thumb_length_fraction': .7, 'wrist_width_fraction': .6, 'mirror': False}}[shape]
    if shape == 'phone_grip' and value.get('rig_policy') == TWO_HAND_POLICY:
        additions = {k: v for k, v in additions.items() if k not in HAND_FIELDS}
        additions.update(rig_policy=TWO_HAND_POLICY, hands=default_hands())
    result = fields(value, {'shadow_id': 'shadow', 'shape': shape,
        'center_uv': [.5, .5], 'size_mm': [50., 60.] if shape == 'hand' else [65., 125.],
        'angle_degrees': 0., 'softness_mm': 6., 'strength': .55,
        'light_ids': ['key'], **additions}, 'METRIC_SHADOW')
    result['shadow_id'] = identity(result['shadow_id'])
    result['center_uv'] = vector(result['center_uv'], 2, -.5, 1.5, 'METRIC_SHADOW_CENTER')
    result['size_mm'] = vector(result['size_mm'], 2, 5., 600., 'METRIC_SHADOW_SIZE')
    for name, lo, hi in [('angle_degrees', -180, 180), ('softness_mm', .25, 80.),
            ('strength', 0, 1), ('curvature', 0, .8), ('phase_degrees', -180, 180),
            ('fill_fraction', .1, .85), ('irregularity', 0, .35),
            ('corner_radius_mm', .1, min(result['size_mm'])/2),
            ('finger_width_fraction', .1, .23), ('finger_gap_mm', 0, 12),
            ('thumb_angle_degrees', -85, -20), ('thumb_length_fraction', .35, 1.),
            ('wrist_width_fraction', .35, .9)]:
        if name in result:
            result[name] = number(result[name], lo, hi, 'METRIC_SHADOW_' + name.upper())
    if shape == 'phone_grip':
        result['rig_policy'] = choice(result['rig_policy'], {'connected-phone-hand-v1', TWO_HAND_POLICY}, 'GRIP_RIG')
        if result['rig_policy'] == TWO_HAND_POLICY:
            result['hands'] = normalize_hands(result['hands'])
        else:
            result['handedness'] = choice(result['handedness'], {'left', 'right'}, 'GRIP_HANDEDNESS')
        result['projection'] = choice(result['projection'],
            {'paper_mm', 'source_plane_directional_proxy'}, 'GRIP_PROJECTION')
        for name, lo, hi in [('hand_scale', .8, 1.2), ('grip_height_fraction', .1, .32),
                ('wrist_angle_degrees', -60., 60.), ('caster_height_mm', 0., 250.)]:
            if name in result:
                result[name] = number(result[name], lo, hi, 'GRIP_' + name.upper())
        if result['projection'] == 'paper_mm' and result['caster_height_mm'] != 0:
            raise ValueError('OPTICS_GRIP_HEIGHT_WITHOUT_PROJECTION')
    if shape == 'hand':
        for name, lo, hi in [('finger_lengths', .25, 1.2),
                ('finger_splay_degrees', -45, 45), ('finger_bend_degrees', -65, 65)]:
            result[name] = vector(result[name], 4, lo, hi, 'HAND_' + name.upper())
        if type(result['mirror']) is not bool:
            raise ValueError('OPTICS_HAND_MIRROR')
        if result['finger_gap_mm'] * 3 + result['finger_width_fraction'] * result['size_mm'][0] * 4 > result['size_mm'][0] * 1.4:
            raise ValueError('OPTICS_HAND_FINGER_SPAN')
    if 'band_count' in result:
        from .validation import integer
        result['band_count'] = integer(result['band_count'], 2, 6, 'SHADOW_BAND_COUNT')
    ids = result['light_ids']
    if type(ids) is not list or not 1 <= len(ids) <= 4 or any(type(v) is not str for v in ids) or len(set(ids)) != len(ids):
        raise ValueError('OPTICS_SHADOW_LIGHT_IDS')
    result['light_ids'] = sorted(identity(v) for v in ids)
    return result


def normalize_metric_illumination(value):
    result = fields(value, {'policy_id': POLICY, 'strength': 1., 'ambient': .6,
        'lights': [{'light_id': 'key', 'direction_world': [-.3, -.2, 1.], 'weight': .4}],
        'shadows': [], 'reflection_link': 'independent'}, 'METRIC_ILLUMINATION')
    if result['policy_id'] != POLICY:
        raise ValueError('OPTICS_METRIC_ILLUMINATION_POLICY')
    if type(result['shadows']) is not list:
        raise ValueError('OPTICS_SHADOW_INSTANCES')
    shadows = ordered([normalize_metric_shadow(v) for v in result['shadows']], key='shadow_id')
    base = normalize_illumination_v2({**result, 'policy_id': 'procedural-shadow-instances-v2', 'shadows': []})
    if any(not set(s['light_ids']) <= {l['light_id'] for l in base['lights']} for s in shadows):
        raise ValueError('OPTICS_SHADOW_UNKNOWN_LIGHT')
    lights = {row['light_id']: row for row in base['lights']}
    if any(s['shape'] == 'phone_grip' and s['projection'] == 'source_plane_directional_proxy'
            and any(lights[name]['direction_world'][2] <= .15 for name in s['light_ids']) for s in shadows):
        raise ValueError('OPTICS_GRIP_GRAZING_SOURCE_PLANE_LIGHT')
    return {**base, 'policy_id': POLICY, 'shadows': shadows}
