"""Typed print-only state policy; absent fields retain historical engraving."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StateDisplayPolicy:
    policy_id: str = 'changed-axes-state-display-v1'

    def validate(self):
        from score_data_generator.notation.state_display import normalize_policy
        normalize_policy({'policy_id': self.policy_id})

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id}

    @classmethod
    def from_mapping(cls, value):
        from score_data_generator.notation.state_display import normalize_policy
        return cls(**normalize_policy(value))


ALGORITHMS = {
    'mei': 'changed-axes-state-display-mei-v1',
    'render': 'changed-axes-smooth-fragment-render',
    'visual_truth': 'changed-axes-contour-print-truth',
}


def algorithms_selected(algorithms):
    """The whole print identity is selected together, never a partial upgrade."""
    matches = [algorithms.get(name) == value for name, value in ALGORITHMS.items()]
    if any(matches) and not all(matches):
        raise ValueError('STATE_DISPLAY_ALGORITHM_BINDING')
    return all(matches)
