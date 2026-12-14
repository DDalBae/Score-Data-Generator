"""Capabilities of closed, versioned pre-event variation selections.

Consumers ask for an owned capability instead of extending independent policy
whitelists. Selection normalization remains the public authority boundary.
"""
from score_data_generator.notation.rule_sampling import POLICIES as RULE_SAMPLING_POLICIES


def form_graph(value):
    if not isinstance(value, dict):
        return False
    selection = value.get('policy', value)
    return (selection.get('policy_id') == 'controlled-score-variation-v2'
        or selection.get('policy_id') in RULE_SAMPLING_POLICIES
        and selection.get('sampling', {}).get('logical_family') not in ('sustained_piano', 'two_voice_drum_kit')
        or selection.get('policy_id') == 'difficulty-conditioned-variation-v2'
        and selection.get('form') is not None)


def part_complexity(value):
    if not isinstance(value, dict):
        return False
    return value.get('policy', value).get('policy_id') == 'difficulty-conditioned-variation-v2'
