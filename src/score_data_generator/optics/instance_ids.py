"""Stable portable identities for finite optical instances and recipe draws."""
from hashlib import sha256
import random
import re

from score_data_generator.contracts import canonical_json_bytes
from .validation import seed as validate_seed


def identity(value):
    if type(value) is not str or re.fullmatch(r'[a-z][a-z0-9_-]{0,47}', value) is None:
        raise ValueError('OPTICS_INSTANCE_ID')
    return value


def ordered(values, *, key, minimum=0, maximum=4):
    if type(values) is not list or not minimum <= len(values) <= maximum:
        raise ValueError('OPTICS_INSTANCE_COUNT')
    ids = [identity(v[key]) for v in values]
    if len(set(ids)) != len(ids):
        raise ValueError('OPTICS_DUPLICATE_INSTANCE_ID')
    return sorted(values, key=lambda v: v[key])


def instance_seed(seed, component, name):
    validate_seed(seed)
    return int.from_bytes(sha256(canonical_json_bytes({
        'policy': 'optical-instance-seeds-v1', 'seed': seed,
        'component': identity(component), 'instance': identity(name)})).digest()[:8], 'big') % 2**63


def instance_rng(seed, component, name):
    return random.Random(instance_seed(seed, component, name))


def material_stream_seed(master_seed, realization_key, instance_id, stream, variant=0):
    """New material namespace; none of the historical optical draws change.

    Canonical UTF-8 JSON, SHA256 first eight bytes, unsigned big endian.
    Explicit physical values, geometry, music, order and paths are not inputs.
    """
    validate_seed(master_seed)
    for value in (realization_key, instance_id):
        if type(value) is not str or re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,63}', value) is None:
            raise ValueError('MATERIAL_STREAM_ID')
    if stream not in ('shape', 'texture', 'size', 'position', 'concentration', 'color',
                      'count', 'kind', 'aging-amount', 'aging-width'):
        raise ValueError('MATERIAL_STREAM_NAME')
    if type(variant) is not int or not 0 <= variant <= 65535:
        raise ValueError('MATERIAL_STREAM_VARIANT')
    return int.from_bytes(sha256(canonical_json_bytes({
        'policy': 'paper-material-streams-v1', 'master_seed': master_seed,
        'realization_key': realization_key, 'instance_id': instance_id,
        'stream': stream, 'variant': variant})).digest()[:8], 'big')
