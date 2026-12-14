"""Explicit two-hand parameters; historical single-hand wire stays unchanged."""
from .validation import fields, number, choice

TWO_HAND_POLICY = 'connected-phone-two-hand-v1'
HAND_FIELDS = {'handedness', 'hand_scale', 'grip_height_fraction', 'wrist_angle_degrees'}


def default_hands():
    return [{'handedness': side, 'hand_scale': 1., 'grip_height_fraction': .22,
             'wrist_angle_degrees': 30.} for side in ('left', 'right')]


def normalize_hands(value):
    if type(value) is not list or len(value) != 2:
        raise ValueError('OPTICS_GRIP_TWO_HAND_COUNT')
    result = []
    for raw in value:
        row = fields(raw, {'handedness': None, 'hand_scale': 1.,
            'grip_height_fraction': .22, 'wrist_angle_degrees': 30.}, 'GRIP_HAND')
        row['handedness'] = choice(row['handedness'], {'left', 'right'}, 'GRIP_HAND_SIDE')
        for key, lo, hi in [('hand_scale', .8, 1.2), ('grip_height_fraction', .1, .32),
                            ('wrist_angle_degrees', -60., 60.)]:
            row[key] = number(row[key], lo, hi, 'GRIP_HAND_' + key.upper())
        result.append(row)
    if {row['handedness'] for row in result} != {'left', 'right'}:
        raise ValueError('OPTICS_GRIP_TWO_HAND_SIDES')
    return sorted(result, key=lambda row: row['handedness'])
