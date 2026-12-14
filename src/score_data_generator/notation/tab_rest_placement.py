"""Explicit native rest lanes for a two-voice guitar TAB view.

This is display authority only. Locations are staff-relative half spaces;
native layout and the ordinary final collision gates still decide acceptance.
"""
from dataclasses import dataclass

POLICY = 'source-owned-tab-rest-lanes-v1'
ALGORITHM = 'native-tab-rest-lanes-v1'


@dataclass(frozen=True, slots=True)
class TabRestPlacement:
    policy_id: str = POLICY

    def validate(self):
        if self.policy_id != POLICY:
            raise ValueError('TAB_REST_PLACEMENT_POLICY')

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id'}:
            raise ValueError('TAB_REST_PLACEMENT_FIELDS')
        result = cls(value['policy_id'])
        result.validate()
        return result


def native_hints(source, engraving):
    layout = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    selected = (layout or {}).get('page_layout', {}).get('tab_rest_placement')
    if selected is None:
        return {}
    TabRestPlacement.from_mapping(selected)
    graph = source.as_mapping() if hasattr(source, 'as_mapping') else source
    parts, staves, voices = (graph.get(k, []) for k in ('parts', 'staves', 'voices'))
    tab = graph.get('tablature') or {}
    if (len(parts) != 1 or parts[0].get('instrument_id') != 'guitar'
            or len(staves) != 1 or staves[0].get('line_count') != 6
            or staves[0].get('coordinate_policy') != 'tablature_string_lines'
            or tab.get('view_kind') != 'tablature'
            or len(voices) != 2 or {v.get('stem_direction') for v in voices} != {'up', 'down'}
            or any(v.get('part_id') != parts[0]['part_id']
                or v.get('semantic_staff_id') != staves[0]['staff_id'] for v in voices)):
        raise ValueError('TAB_REST_PLACEMENT_SOURCE_SCOPE')
    lanes = {v['voice_id']: 18 if v['stem_direction'] == 'up' else -8 for v in voices}
    result = {}
    for event in graph['events']:
        if event['kind'] != 'rest':
            continue
        if event['voice_id'] not in lanes or event['display_staff_id'] != staves[0]['staff_id']:
            raise ValueError('TAB_REST_PLACEMENT_EVENT_OWNER')
        result[event['event_id']] = lanes[event['voice_id']]
    return result
