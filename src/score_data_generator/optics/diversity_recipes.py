"""Explicit distribution strata with a seed namespace independent of old recipes."""
import math
from itertools import combinations
from .validation import fields, choice, integer, seed as validate_seed
from .instance_ids import instance_rng, instance_seed
from .recipes import COMPONENTS, STUDIES
from .metric_shadow_policy import POLICY as SHADOW_POLICY, SHAPES, normalize_metric_illumination
from .deposition_plan import normalize_deposition, realize_deposition

POLICY = 'capture-diversity-recipes-v1'


def _rng(seed, component, variant, name):
    return instance_rng(instance_seed(seed, 'capture-diversity', component), component, f'v{variant:03d}-{name}')


def normalize_diversity_recipe(value):
    result = fields(value, {'policy_id': POLICY, 'name': None, 'seed': None, 'variant': 0,
        'components': None, 'shadow': None, 'deposition': None, 'reflection': None}, 'DIVERSITY_RECIPE')
    if result['policy_id'] != POLICY: raise ValueError('OPTICS_DIVERSITY_RECIPE_POLICY')
    result['seed'] = validate_seed(result['seed']); v = result['variant'] = integer(result['variant'], 0, 255, 'RECIPE_VARIANT')
    result['name'] = choice(result['name'], {*STUDIES, 'balanced-pairwise'}, 'RECIPE_NAME')
    if result['components'] is None:
        result['components'] = list(tuple(combinations(COMPONENTS, 2))[v % 10]) if result['name'] == 'balanced-pairwise' else [STUDIES[result['name']]]
    components = result['components']
    if type(components) is not list or not components or any(type(n) is not str or n not in COMPONENTS for n in components) or len(set(components)) != len(components):
        raise ValueError('OPTICS_RECIPE_COMPONENTS')
    result['components'] = sorted(components)
    shadow = fields({} if result['shadow'] is None else result['shadow'], {'count': v//6 % 5, 'shape': SHAPES[v % 6],
        'orientation': ('horizontal', 'vertical', 'diagonal', 'full')[v//3 % 4],
        'position': ('center', 'left', 'right', 'top', 'bottom', 'corner')[v//4 % 6],
        'extent': ('small', 'medium', 'large')[v//2 % 3]}, 'SHADOW_STRATA')
    shadow['count'] = integer(shadow['count'], 0, 4, 'SHADOW_COUNT')
    for name, options in [('shape', SHAPES), ('orientation', ('horizontal', 'vertical', 'diagonal', 'full')),
            ('position', ('center', 'left', 'right', 'top', 'bottom', 'corner')), ('extent', ('small', 'medium', 'large'))]:
        shadow[name] = choice(shadow[name], options, 'SHADOW_' + name.upper())
    result['shadow'] = shadow
    if result['deposition'] is None:
        rng = _rng(result['seed'], 'droplets', v, 'count'); mode = ('brush-fan', 'sparse', 'few-clusters')[v % 3]
        groups = rng.randint(2, 4)
        result['deposition'] = {'mode': mode, 'count': rng.randint(18, 48) if mode == 'brush-fan' else rng.randint(2, 7) if mode == 'sparse' else groups*rng.randint(2, 5),
            'cluster_count': groups, 'angle_degrees': (v//3 % 4)*90-180,
            'origin_uv': ([.85, .5], [.5, .85], [.15, .5], [.5, .15])[v//3 % 4]}
    result['deposition'] = normalize_deposition(result['deposition'])
    reflection = fields({} if result['reflection'] is None else result['reflection'], {'count': 1+v//9 % 4,
        'azimuth_stratum': v % 8, 'elevation_stratum': v//8 % 3,
        'orientation': ('horizontal', 'vertical', 'diagonal', 'full')[v//3 % 4]}, 'REFLECTION_STRATA')
    for name, lo, hi in [('count', 1, 4), ('azimuth_stratum', 0, 7), ('elevation_stratum', 0, 2)]:
        reflection[name] = integer(reflection[name], lo, hi, 'REFLECTION_' + name.upper())
    reflection['orientation'] = choice(reflection['orientation'], ('horizontal', 'vertical', 'diagonal', 'full'), 'LIGHT_ORIENTATION')
    result['reflection'] = reflection
    return result


def _angle(rng, stratum):
    return rng.uniform(-8, 8) if stratum == 'horizontal' else rng.uniform(82, 98) if stratum == 'vertical' else rng.choice((-45, 45))+rng.uniform(-8, 8) if stratum == 'diagonal' else rng.uniform(-180, 180)


def _illumination(recipe):
    strata = recipe['shadow']; shadows = []
    for i in range(strata['count']):
        name = f'shadow-{i+1:02d}'; rng = _rng(recipe['seed'], 'illumination', recipe['variant'], name)
        center = {'center': [.5, .5], 'left': [0., .5], 'right': [1., .5], 'top': [.5, 0.], 'bottom': [.5, 1.], 'corner': [0., 0.]}[strata['position']]
        center = [n+rng.uniform(-.09, .09) for n in center]
        if i:
            center = [rng.uniform(.1, .9), rng.uniform(.1, .9)]
        scale = {'small': .65, 'medium': 1., 'large': 1.5}[strata['extent']]
        size = [50., 60.] if strata['shape'] == 'hand' else [65., 125.]
        shadow = {'shadow_id': name, 'shape': strata['shape'], 'center_uv': center,
            'size_mm': [n*scale*rng.uniform(.9, 1.1) for n in size],
            'angle_degrees': (_angle(rng, strata['orientation'])-90+180)%360-180,
            'softness_mm': rng.uniform(*( (1.5, 3.) if strata['shape']=='hand' else (2., 5.) if strata['shape']=='phone' else (3., 8.) )),
            'strength': rng.uniform(.72, .82), 'light_ids': ['key']}
        if strata['shape'] == 'hand':
            shadow.update(mirror=bool(recipe['variant'] % 2), finger_gap_mm=rng.uniform(1., 3.),
                finger_lengths=[rng.uniform(.55, 1.) for _ in range(4)],
                finger_splay_degrees=[rng.uniform(-30, 30) for _ in range(4)],
                finger_bend_degrees=[rng.uniform(-15, 35) for _ in range(4)])
        shadows.append(shadow)
    return normalize_metric_illumination({'policy_id': SHADOW_POLICY, 'ambient': .42,
        'lights': [{'light_id': 'key', 'direction_world': [-.3, -.2, 1.], 'weight': .58}], 'shadows': shadows})


def _sleeve(recipe):
    from .sleeve_policy import normalize_sleeve_v2
    strata = recipe['reflection']; lights = []
    for i in range(strata['count']):
        name = f'light-{i+1:02d}'; rng = _rng(recipe['seed'], 'sleeve', recipe['variant'], name)
        azimuth = math.radians(strata['azimuth_stratum']*45-180+rng.uniform(-20, 20)+i*25)
        elevation = math.radians((20, 45, 75)[strata['elevation_stratum']]+rng.uniform(-8, 8))
        direction = [math.cos(elevation)*math.cos(azimuth), math.cos(elevation)*math.sin(azimuth), math.sin(elevation)]
        # Azimuth tangent is an explicit nondegenerate up chart for this draw.
        up = [-math.sin(azimuth), math.cos(azimuth), 0.]
        shape = (recipe['variant']+i) % 3
        lights.append({'light_id': name, 'direction_world': direction, 'up_world': up,
            'shape': 'rectangle' if shape == 0 else 'ellipse',
            'angular_size_degrees': [8., 38.] if shape == 0 else [14., 14.] if shape == 1 else [10., 30.],
            'roll_degrees': _angle(rng, strata['orientation']), 'radiance': 8./strata['count']})
    return normalize_sleeve_v2({'policy_id': 'thin-sleeve-pose-v2', 'strength': .65,
        'surface': {'kind': ('flat', 'bow', 'wrinkle')[recipe['variant']//3 % 3]}, 'lights': lights})


def realize_diversity_recipe(value):
    from . import recipe_components
    from .lens_policy import normalize_lens_v2
    from .camera_policy import normalize_sensor
    recipe = normalize_diversity_recipe(value); values = {name: None for name in COMPONENTS}
    for name in recipe['components']:
        seed = instance_seed(recipe['seed'], 'capture-diversity', name)
        if name == 'illumination': values[name] = _illumination(recipe)
        elif name == 'droplets': values[name] = realize_deposition(recipe['deposition'], seed)
        elif name == 'sleeve': values[name] = _sleeve(recipe)
        elif name == 'lens': values[name] = normalize_lens_v2(recipe_components.lens(seed, recipe['variant']))
        else: values[name] = normalize_sensor(recipe_components.sensor(seed, recipe['variant']))
    return {'appearance': {name: values[name] for name in ('droplets', 'illumination', 'sleeve')},
        'lens': values['lens'], 'sensor': values['sensor']}
