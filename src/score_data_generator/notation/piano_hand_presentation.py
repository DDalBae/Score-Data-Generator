"""Explicit printing of assigned piano hands, independent of musical meaning."""
from dataclasses import asdict, dataclass

POLICY = 'piano-hand-labels-v1'


@dataclass(frozen=True, slots=True)
class PianoHandLabels:
    policy_id: str = POLICY
    show: bool = True
    style: str = 'abbreviated'

    def validate(self):
        if (self.policy_id != POLICY or type(self.show) is not bool
                or type(self.style) is not str or self.style not in {'abbreviated', 'full'}):
            raise ValueError('PIANO_HAND_PRINT_SELECTION')

    def as_mapping(self):
        self.validate()
        return asdict(self)

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id', 'show', 'style'}:
            raise ValueError('PIANO_HAND_PRINT_FIELDS')
        result = cls(**value)
        result.validate()
        return result
