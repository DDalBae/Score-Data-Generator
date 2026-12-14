"""Optional actual-outline placement of existing TAB harmonic references."""
from dataclasses import dataclass

POLICY = 'actual-outline-tab-harmonic-v1'
ALGORITHM = 'source-owned-tab-harmonic-clearance-v1'


@dataclass(frozen=True, slots=True)
class TabHarmonicPlacement:
    policy_id: str = POLICY

    def validate(self):
        if self.policy_id != POLICY:
            raise ValueError('TAB_HARMONIC_PLACEMENT_POLICY')

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id'}:
            raise ValueError('TAB_HARMONIC_PLACEMENT_FIELDS')
        result = cls(value['policy_id'])
        result.validate()
        return result

    def validate_source(self, source):
        self.validate()
        graph = source.as_mapping() if hasattr(source, 'as_mapping') else source
        parts = graph.get('parts', [])
        if (len(parts) != 1 or parts[0].get('instrument_id') != 'guitar'
                or not graph.get('tablature') or len(graph.get('staves', [])) != 1):
            raise ValueError('TAB_HARMONIC_PLACEMENT_SOURCE_SCOPE')
        # A common full-score/TAB plan may carry this selection in both views.
        # The renderer only moves references on the actual TAB projection.


def selection(engraving):
    value = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    raw = (value or {}).get('page_layout', {}).get('tab_harmonic_placement')
    return None if raw is None else TabHarmonicPlacement.from_mapping(raw)
