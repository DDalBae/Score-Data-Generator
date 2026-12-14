"""Versioned addressed music streams, independent of order and presentation."""
from hashlib import sha256
import json

POLICY = 'coverage-balanced-music-v1'
V2_POLICY = 'coverage-balanced-music-v2'
AXES = ('structure','motive','rhythm','activity','harmony','register','texture','expression','layout','capture')
KINDS = ('grouped','wind','kit','sustained')
FORMS = ('statement_contrast_return','build_release')


def forms_for(policy, kind):
    if policy == V2_POLICY and kind in ('grouped', 'wind'):
        from .form_variation import FORMS as FORM_GRAPH_KINDS
        return FORM_GRAPH_KINDS
    return FORMS


def hashed(value):
    return int(sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:16], 16) % 2**63


def normalize(value):
    if (type(value) is not dict or set(value) != {'policy_id','root_seed','slot','ordinal','candidate','kind','form','offsets'}
            or value['policy_id'] not in (POLICY, V2_POLICY) or value['kind'] not in KINDS
            or value['form'] not in forms_for(value['policy_id'], value['kind'])
            or any(type(value[k]) is not int or not 0 <= value[k] < 2**63 for k in ('root_seed','slot','ordinal','candidate'))
            or not 0 <= value['candidate'] < 4 or type(value['offsets']) is not dict or set(value['offsets']) != set(AXES)
            or any(type(v) is not int or not 0 <= v < 2**63 for v in value['offsets'].values())):
        raise ValueError('VARIATION_BATCH_ADDRESS')
    return value


def stream(value, axis, *address):
    v = normalize(value)
    if axis not in AXES: raise ValueError('VARIATION_BATCH_AXIS')
    return hashed([v['policy_id'], v['root_seed'], v['kind'], v['ordinal'], v['candidate'], axis, v['offsets'][axis], *address])


def lineage(value):
    v = normalize(value)
    key = sha256(json.dumps([v['policy_id'], v['root_seed'], v['kind'], v['ordinal']], separators=(',', ':')).encode()).hexdigest()
    return {'policy_id': 'addressed-music-origin-v1', 'origin_group': 'music-origin-'+key,
        'split_group': 'music-origin-'+key, 'candidate': v['candidate'],
        'training_admitted': False, 'scope': 'starting-family; difficulty/presentation/view/child are derivatives'}
