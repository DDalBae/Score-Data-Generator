"""Explicit digit printing, separate from source hand and finger assignments."""
from dataclasses import asdict, dataclass

POLICY = 'hand-fingering-display-v1'


@dataclass(frozen=True, slots=True)
class FingeringDisplay:
    policy_id: str = POLICY
    show: bool = True
    density: str = 'detailed'

    def validate(self):
        if (self.policy_id != POLICY or type(self.show) is not bool
                or type(self.density) is not str or self.density not in {'sparse', 'detailed'}):
            raise ValueError('FINGERING_PRINT_SELECTION')

    def as_mapping(self):
        self.validate()
        return asdict(self)

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id', 'show', 'density'}:
            raise ValueError('FINGERING_PRINT_FIELDS')
        result = cls(**value)
        result.validate()
        return result
