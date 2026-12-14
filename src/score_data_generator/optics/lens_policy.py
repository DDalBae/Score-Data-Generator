"""Explicit camera-frame regions and finite PSF instances, distinct from v1."""
from .instance_ids import identity, ordered
from .validation import fields, number, vector, choice

POLICY = 'spatial-psf-lens-v2'


def normalize_region(value):
    result = fields(value, {'region_id': 'region', 'center_uv': [.5, .5], 'size_uv': [.35, .2],
        'angle_degrees': 0., 'shape': 'ellipse', 'weight': 1., 'bank_id': 'defocus'}, 'LENS_REGION')
    for key in ('region_id', 'bank_id'): result[key] = identity(result[key])
    result['shape'] = choice(result['shape'], {'ellipse', 'continuous_film'}, 'LENS_REGION_SHAPE')
    result['center_uv'] = vector(result['center_uv'], 2, 0, 1, 'LENS_REGION_CENTER')
    result['size_uv'] = vector(result['size_uv'], 2, .02, 2, 'LENS_REGION_SIZE')
    result['angle_degrees'] = number(result['angle_degrees'], -180, 180, 'LENS_REGION_ANGLE')
    result['weight'] = number(result['weight'], 0, 1, 'LENS_REGION_WEIGHT')
    return result


def normalize_bank(value):
    result = fields(value, {'bank_id': 'defocus', 'sigma_stored_px': 1.8,
        'smear_stored_px': 0., 'smear_angle_degrees': 0.}, 'LENS_BANK')
    result['bank_id'] = identity(result['bank_id'])
    for name, lo, hi in [('sigma_stored_px', 0, 8), ('smear_stored_px', 0, 20), ('smear_angle_degrees', -180, 180)]:
        result[name] = number(result[name], lo, hi, 'LENS_BANK_' + name.upper())
    return result


def normalize_lens_v2(value):
    result = fields(value, {'policy_id': POLICY, 'strength': .6, 'veil': .18, 'veil_radiance': 1.,
        'banks': [{'bank_id': 'defocus'}], 'regions': [{'region_id': 'region'}]}, 'LENS_V2')
    if result['policy_id'] != POLICY: raise ValueError('OPTICS_LENS_POLICY')
    for name, hi in [('strength', 1), ('veil', 1), ('veil_radiance', 4)]:
        result[name] = number(result[name], 0, hi, 'LENS_' + name.upper())
    if type(result['banks']) is not list or type(result['regions']) is not list: raise ValueError('OPTICS_LENS_INSTANCES')
    result['banks'] = ordered([normalize_bank(v) for v in result['banks']], key='bank_id', minimum=1)
    result['regions'] = ordered([normalize_region(v) for v in result['regions']], key='region_id', minimum=1, maximum=12)
    used = {v['bank_id'] for v in result['regions']}
    if used != {v['bank_id'] for v in result['banks']}: raise ValueError('OPTICS_LENS_BANK_BINDING')
    return result
