"""Explicit TAB tie contour selection; no musical or native endpoint changes."""
from dataclasses import dataclass

POLICY = 'source-owned-tab-tie-contour-v1'
ALGORITHM = 'source-owned-tab-tie-clearance-v1'


@dataclass(frozen=True, slots=True)
class TabTiePlacement:
    policy_id: str = POLICY

    def validate(self):
        if self.policy_id != POLICY:
            raise ValueError('TAB_TIE_PLACEMENT_POLICY')

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id'}:
            raise ValueError('TAB_TIE_PLACEMENT_FIELDS')
        result = cls(value['policy_id'])
        result.validate()
        return result

    def validate_source(self, source):
        self.validate()
        graph = source.as_mapping() if hasattr(source, 'as_mapping') else source
        parts, staves, voices = (graph.get(k, []) for k in ('parts', 'staves', 'voices'))
        tab = graph.get('tablature') or {}
        chart = (tab.get('harmony_chart') or {}).get('policy') or {}
        projection = graph.get('view_projection') or {}
        chart_scope = (chart.get('policy_id') == 'guitar-harmony-chart-v4'
            and chart.get('kind') == 'guitar_phrase_realization'
            and chart.get('event_realization') in ('phrase-guitar-realization-v1', 'phrase-guitar-realization-v2')
            and len(parts) == 1 and chart.get('part_id') == parts[0].get('part_id'))
        if (len(parts) != 1 or parts[0].get('instrument_id') != 'guitar'
                or len(staves) != 1 or len(voices) != 2
                or staves[0].get('coordinate_policy') != 'tablature_string_lines'
                or staves[0].get('line_count') != 6
                or tab.get('policy_id') != 'modern-string-tab-v2'
                or tab.get('view_kind') != 'tablature'
                or not (chart_scope or shared_two_voice_tab(graph))
                or projection.get('kind') != 'part_view'
                or projection.get('selected_part_ids') != [parts[0].get('part_id')]
                or projection.get('source_part_ids') != [parts[0].get('part_id')]):
            raise ValueError('TAB_TIE_PLACEMENT_SOURCE_SCOPE')


def shared_two_voice_tab(graph):
    from .instrument_resources import ALGORITHM as RESOURCE_ALGORITHM, selected as shared_resources
    from .instrumental_strategy import POLICY as STRATEGY
    tab = graph.get('tablature') or {}
    if tab.get('view_kind') != 'tablature' or tab.get('harmony_chart') is not None:
        return False
    strategy = graph.get('composition_strategy') or {}
    choice = strategy.get('selection') or {}
    parts, staves, voices = (graph.get(key, ()) for key in ('parts', 'staves', 'voices'))
    setups = tab.get('setups', ())
    if (strategy.get('algorithm') != RESOURCE_ALGORITHM or not shared_resources(choice)
            or choice.get('policy_id') != STRATEGY or choice.get('instrumental_polyphony') is not True
            or len(parts) != 1 or parts[0].get('instrument_id') != 'guitar'
            or len(staves) != 1 or len(voices) != 2 or len(setups) != 1):
        return False
    part, staff = parts[0]['part_id'], staves[0]
    return (tab.get('policy_id') == 'modern-string-tab-v2'
        and staff.get('part_id') == part and staff.get('line_count') == 6
        and staff.get('coordinate_policy') == 'tablature_string_lines'
        and setups[0].get('part_id') == part and setups[0].get('instrument_id') == 'guitar'
        and len(setups[0].get('open_midi', ())) == 6
        and {v.get('stem_direction') for v in voices} == {'up', 'down'}
        and all(v.get('part_id') == part and v.get('semantic_staff_id') == staff['staff_id']
                for v in voices))


def contour_selection(graph, engraving):
    explicit = selection(engraving)
    if explicit is not None:
        return explicit
    layout = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    page = (layout or {}).get('page_layout') or {}
    from .tab_presentation import FINAL_COMPACT_POLICY
    from .tab_rest_placement import POLICY as REST
    from .sustain_carriers import POLICY as SUSTAIN
    if ((page.get('tab_presentation') or {}).get('policy_id') != FINAL_COMPACT_POLICY
            or (page.get('tab_rest_placement') or {}).get('policy_id') != REST
            or (page.get('sustain_notation') or {}).get('policy_id') != SUSTAIN):
        return None
    graph = graph.as_mapping() if hasattr(graph, 'as_mapping') else graph
    if graph is None or not shared_two_voice_tab(graph):
        return None
    return TabTiePlacement()


def selection(engraving):
    value = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    raw = (value or {}).get('page_layout', {}).get('tab_tie_placement')
    return None if raw is None else TabTiePlacement.from_mapping(raw)


def native_hints(source, engraving):
    """One finite arrival margin for an adjacent-course cross-bar chord tie.

    The native engine chooses the new geometry from the same source anchors.
    This is a display choice, not a proof that the resulting ink is clear.
    All source time/string checks precede native; no sample/seed names occur.
    """
    selected = selection(engraving)
    if selected is None:
        return {}
    graph = source.as_mapping() if hasattr(source, 'as_mapping') else source
    selected.validate_source(graph)
    from fractions import Fraction
    def ratio(value):
        return Fraction(value['numerator'], value['denominator'])
    events = {e['event_id']: e for e in graph['events']}
    measures = {m['number']: ratio(m['duration']) for m in graph['measures']}
    assignments = {a['note_id']: a for a in graph['tablature']['assignments']}
    result = {}
    for relation in graph['relations']:
        if relation['kind'] != 'tie' or relation.get('value') is not None:
            continue
        if len(relation['event_ids']) != 2 or len(relation['note_ids']) != 2:
            raise ValueError('TAB_TIE_NATIVE_SOURCE_ANCHOR')
        first, last = (events.get(key) for key in relation['event_ids'])
        anchors = relation['note_ids']
        if (first is None or last is None or any(n not in assignments for n in anchors)
                or any(n not in {leaf['note_id'] for leaf in e['notes']}
                    for n, e in zip(anchors, (first, last)))):
            raise ValueError('TAB_TIE_NATIVE_SOURCE_ANCHOR')
        if (last['measure_index'] != first['measure_index'] + 1 or ratio(last['onset']) != 0
                or ratio(first['onset']) + ratio(first['duration']) != measures[first['measure_index']]
                or first['voice_id'] != last['voice_id'] or first['voice_id'] != relation['voice_id']
                or first['display_staff_id'] != last['display_staff_id']
                or len(last['notes']) < 2 or last.get('kind') != 'chord'):
            continue
        left, right = (assignments[n] for n in anchors)
        if (left['string_number'], left['fret']) != (right['string_number'], right['fret']):
            continue
        neighbours = []
        for note in last['notes']:
            key = note['note_id']
            if key not in assignments:
                raise ValueError('TAB_TIE_NATIVE_SOURCE_ASSIGNMENT')
            if key != anchors[-1] and abs(assignments[key]['string_number'] - right['string_number']) == 1:
                neighbours.append(key)
        if neighbours:
            result[relation['relation_id']] = {'end_ho_vu': -4,
                'obstacle_note_ids': sorted(neighbours),
                'reason': 'cross_bar_chord_arrival_adjacent_course'}
    return result


def native_attributes(hint):
    if hint is None:
        return {}
    if hint.get('end_ho_vu') != -4 or not hint.get('obstacle_note_ids'):
        raise ValueError('TAB_TIE_NATIVE_HINT_BOUND')
    return {'endho': '-4vu', 'type': POLICY,
        'corresp': ' '.join('#' + key for key in hint['obstacle_note_ids'])}
