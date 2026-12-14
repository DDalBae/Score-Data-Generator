"""Fully realized compact liquid drops; no hidden random placement in explicit mode."""
import math

from .instance_ids import identity, ordered
from .validation import fields, number, vector, choice

POLICY = 'mixed-compact-splatter-v2'
SHAPES = ('single', 'doublet', 'irregular_rim')


def normalize_drop(value, *, minimum_radius=.002):
    if type(value) is not dict: raise ValueError('OPTICS_DROP_INSTANCE')
    shape = choice(value.get('shape', 'single'), SHAPES, 'DROP_SHAPE')
    extra = {'doublet': {'lobe_separation': 1.1},
             'irregular_rim': {'irregularity': .18, 'phase_degrees': 0.}}.get(shape, {})
    result = fields(value, {'drop_id': 'drop', 'cluster_id': 'isolated', 'shape': shape, 'kind': 'coffee',
        'center_uv': [.5, .5], 'radius_uv': [.012, .01], 'angle_degrees': 0.,
        'concentration': .65, 'drying_fraction': 1., 'moisture': 0., **extra}, 'DROP_INSTANCE')
    for key in ('drop_id', 'cluster_id'): result[key] = identity(result[key])
    result['kind'] = choice(result['kind'], {'coffee', 'water'}, 'DROP_KIND')
    result['center_uv'] = vector(result['center_uv'], 2, 0, 1, 'DROP_CENTER')
    result['radius_uv'] = vector(result['radius_uv'], 2, minimum_radius, .04, 'DROP_RADIUS')
    for name, lo, hi in [('angle_degrees', -180, 180), ('concentration', 0, 1), ('drying_fraction', 0, 1),
                         ('moisture', 0, 1), ('lobe_separation', .5, 1.8), ('irregularity', .01, .3),
                         ('phase_degrees', -180, 180)]:
        if name in result: result[name] = number(result[name], lo, hi, 'DROP_' + name.upper())
    return result


def normalize_splatter(value):
    result = fields(value, {'policy_id': POLICY, 'strength': 1., 'drops': []}, 'SPLATTER')
    if result['policy_id'] != POLICY: raise ValueError('OPTICS_SPLATTER_POLICY')
    result['strength'] = number(result['strength'], 0, 1, 'SPLATTER_STRENGTH')
    if type(result['drops']) is not list: raise ValueError('OPTICS_SPLATTER_DROPS')
    result['drops'] = ordered([normalize_drop(v) for v in result['drops']], key='drop_id', maximum=96)
    return result


def support_box(drop):
    """Conservative rotated lobe/rim extent, independent of the raster grid."""
    rx, ry = drop['radius_uv']
    if drop['shape'] == 'doublet': rx *= 1 + drop['lobe_separation'] / 2
    if drop['shape'] == 'irregular_rim':
        rx *= 1 + drop['irregularity']; ry *= 1 + drop['irregularity']
    angle = math.radians(drop['angle_degrees'])
    bx = abs(math.cos(angle)) * rx + abs(math.sin(angle)) * ry
    by = abs(math.sin(angle)) * rx + abs(math.cos(angle)) * ry
    cx, cy = drop['center_uv']
    return [max(0., cx-bx), max(0., cy-by), min(1., cx+bx), min(1., cy+by)]


AREA_POLICY = 'area-sampled-compact-splatter-v1'


def normalize_area_splatter(value):
    result = fields(value, {'policy_id': AREA_POLICY, 'strength': 1., 'drops': []}, 'AREA_SPLATTER')
    if result['policy_id'] != AREA_POLICY:
        raise ValueError('OPTICS_AREA_SPLATTER_POLICY')
    result['strength'] = number(result['strength'], 0, 1, 'SPLATTER_STRENGTH')
    if type(result['drops']) is not list:
        raise ValueError('OPTICS_SPLATTER_DROPS')
    result['drops'] = ordered([normalize_drop(v, minimum_radius=.0005) for v in result['drops']],
        key='drop_id', maximum=96)
    return result


def area_steps(drop, source_size):
    """Bound the actual rotated ellipse's minor radius in source pixels.

    UV rotation precedes the anisotropic pixel scaling. The singular radii of
    diag(width,height) R(angle) diag(rx,ry), not the unrotated axis products,
    therefore determine the square quadrature spacing. Compute the smaller
    singular value as determinant / sqrt(lambda_max) to avoid cancellation.
    """
    width, height = source_size
    rx, ry = drop['radius_uv']
    angle = math.radians(drop['angle_degrees'])
    cosine, sine = math.cos(angle), math.sin(angle)
    a, b = width*cosine*rx, -width*sine*ry
    c, d = height*sine*rx, height*cosine*ry
    first, second, cross = a*a+c*c, b*b+d*d, a*b+c*d
    maximum = (first+second+math.hypot(first-second, 2*cross))/2
    radius = width*height*rx*ry/math.sqrt(maximum)
    count = max(2, math.ceil(2/radius))
    if count > 16:
        raise ValueError('OPTICS_SPLATTER_RESOLUTION_BOUND')
    return count
