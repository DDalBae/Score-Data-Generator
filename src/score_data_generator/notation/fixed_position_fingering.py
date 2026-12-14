"""Bounded monotone piano finger maps and exact symbolic key occupancy."""
from itertools import combinations

from score_data_generator.contracts import canonical_sha256

POLICY = 'hand-aware-fingering-plan-v1'


def choose_map(keys, hand, locks, *, window_id, finger_seed):
    """Enumerate at most ten maps; a seed only chooses among legal survivors."""
    if (type(keys) is not list or any(type(k) is not int for k in keys)
            or keys != sorted(set(keys)) or not 2 <= len(keys) <= 5
            or keys[-1] - keys[0] > 12 or hand not in ('left', 'right')):
        raise ValueError('UNRESOLVED_FINGERING_FIXED_POSITION_DOMAIN')
    if (type(finger_seed) is not int or not 0 <= finger_seed < 2 ** 63
            or type(locks) is not dict or any(k not in keys or type(d) is not int or not 1 <= d <= 5
                for k, d in locks.items())):
        raise ValueError('UNRESOLVED_FINGERING_FIXED_POSITION_LOCK')
    candidates = []
    for digits in combinations(range(1, 6), len(keys)):
        candidate = dict(zip(keys, digits if hand == 'right' else reversed(digits), strict=True))
        if all(candidate[k] == digit for k, digit in locks.items()):
            candidates.append(candidate)
    if not candidates:
        raise ValueError('UNRESOLVED_FINGERING_NO_LEGAL_MAP')
    index = int(canonical_sha256({'policy_id': POLICY, 'window_id': window_id,
        'hand': hand, 'finger_seed': finger_seed}), 16) % len(candidates)
    return [{'midi': key, 'digit': candidates[index][key]} for key in keys], len(candidates), index


def validate_occupancy(holds):
    """Every tuple is (hand, digit, MIDI key, rational start, rational end)."""
    boundaries = []
    for ordinal, (hand, digit, key, start, end) in enumerate(holds):
        if start >= end:
            raise ValueError('FINGERING_HOLD_INTERVAL')
        boundaries.extend(((start, 1, ordinal, hand, digit, key), (end, 0, ordinal, hand, digit, key)))
    active = {}
    for _, attack, ordinal, hand, digit, key in sorted(boundaries):
        owner = (hand, digit)
        if not attack:
            active[owner].pop(ordinal)
            continue
        sounding = active.setdefault(owner, {})
        if any(other != key for other in sounding.values()):
            raise ValueError('FINGERING_HAND_DIGIT_OVERLAP')
        sounding[ordinal] = key
