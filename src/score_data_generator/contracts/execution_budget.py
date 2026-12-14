"""Explicit run admission for storage, independent of musical plan identity.

The original request budget remains recorded. This opt-in changes only the
global stored-payload allowance; image, memory, attempts and quality do not
inherit it. Omission preserves the historical plan limit.
"""
from .json_codec import canonical_sha256

POLICY = 'explicit-run-payload-admission-v1'


def payload_admission(plan, limit):
    value = plan.as_mapping() if hasattr(plan, 'as_mapping') else plan
    old = value['budgets']['max_payload_bytes']
    if type(limit) is not int or not old <= limit <= 2**63 - 1:
        raise ValueError('EXECUTION_PAYLOAD_ADMISSION_BOUND')
    return {'policy_id': POLICY, 'plan_id': value['plan_id'],
        'planned_payload_bytes': old, 'admitted_payload_bytes': limit,
        'unchanged_budgets_sha256': canonical_sha256({k:v for k,v in value['budgets'].items()
            if k != 'max_payload_bytes'})}


def payload_limit(plan, admission=None):
    value = plan.as_mapping() if hasattr(plan, 'as_mapping') else plan
    if admission is None:
        return value['budgets']['max_payload_bytes']
    if (type(admission) is not dict or admission != payload_admission(value,
            admission.get('admitted_payload_bytes'))):
        raise ValueError('EXECUTION_PAYLOAD_ADMISSION_BINDING')
    return admission['admitted_payload_bytes']
