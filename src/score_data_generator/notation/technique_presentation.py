"""Explicit staff-relative technique clearance; no renderer or I/O dependency."""
from dataclasses import dataclass, asdict

POLICY = 'typed-technique-source-side-clearance-v2'
CORRIDOR_POLICY = 'typed-technique-source-side-clearance-v3'

@dataclass(frozen=True, slots=True)
class TechniqueText:
    policy_id: str = POLICY

    def validate(self):
        if self.policy_id not in {POLICY, CORRIDOR_POLICY}:
            raise ValueError('TECHNIQUE_TEXT_POLICY')

    def as_mapping(self):
        self.validate()
        return asdict(self)

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id'}:
            raise ValueError('TECHNIQUE_TEXT_FIELDS')
        result = cls(**value)
        result.validate()
        return result


def direction_controls(source):
    """Typed technique/ensemble labels eligible for the same bounded corridor.

    The selected source values and exact musical anchors own the label. This
    does not select arbitrary text or accept a saved layout receipt as truth.
    """
    controls = {c['control_id']: c for c in source.get('time_controls', ())}
    states = {s['control_id']: s for s in source.get('instrument_techniques', {}).get('states', ())}
    for identity, state in states.items():
        if identity not in controls or controls[identity]['anchor'] != state['anchor']:
            raise ValueError('TECHNIQUE_TEXT_SOURCE_CONTROL')
    from .ensemble_context import context_labels
    for row in context_labels(source.get('ensemble_context'), source['staves']):
        control = controls.get(row['control_id'])
        anchor = dict(kind='musical_time', part_id=row['part_id'], staff_id=row['staff_id'],
            measure_index=row['measure_index'], onset=dict(numerator=row['onset'][0], denominator=row['onset'][1]))
        if (control is None or control['kind'] != 'expression' or control['text'] != row['text']
                or control['scope'] != 'part' or control['anchor'] != anchor or control['metronome_bpm'] is not None):
            raise ValueError('ENSEMBLE_TEXT_SOURCE_CONTROL')
        if row['control_id'] in states:
            raise ValueError('DIRECTION_CONTROL_DUPLICATE_OWNER')
        states[row['control_id']] = control
    return {identity: controls[identity] for identity in states}
