"""Position existing native point carriers by explicit source priority."""
from statistics import median
from xml.etree import ElementTree as ET

from score_data_generator.geometry.staff import extract_staff_surfaces
from score_data_generator.notation.occurrences import priority_groups, priority_shifts
from .page_centering import _index
from .text_lane_layout import _box, _translation, _transform


def finalize_occurrence_priority(payload, score, raster_size):
    source = score.as_mapping()
    groups = priority_groups(source.get('notation_controls', ()))
    if not groups:
        return payload
    index = _index(payload, raster_size)
    surfaces = extract_staff_surfaces(index, 'occurrence_priority', sample_step_staff_spaces=8, native_unit=9.)
    events = {e['event_id']: e for e in source['events']}
    measures = {m['number']: m['measure_id'] for m in source['measures']}
    staves = {s['staff_id']: s for s in source['staves']}
    changed = False
    for group in groups:
        nodes = [[n for n in index.source_instances(c['control_id']) if not index.hidden[n]] for c in group]
        if not any(nodes):
            continue  # A different page.
        if any(len(rows) != 1 for rows in nodes):
            raise ValueError('OCCURRENCE_PRIORITY_NATIVE_CARRIER_REQUIRED')
        nodes = [rows[0] for rows in nodes]
        first = events[group[0]['event_ids'][0]]
        staff = staves[group[0]['staff_id']]
        actual = [s for s in surfaces if s.display_staff_id == 'staff_' + str(staff['number'])
            and measures[first['measure_index']] in s.source_measure_ids]
        if len(actual) != 1:
            raise ValueError('OCCURRENCE_PRIORITY_ACTUAL_STAFF_REQUIRED')
        space = median(value for _, value in actual[0].local_spacing_px)
        shifts = priority_shifts([_box(index, n) for n in nodes],
            [c['occurrence']['priority'] for c in group], group[0]['placement'], .25 * space)
        for node, dy in zip(nodes, shifts):
            if abs(dy) > 1e-7:
                node.set('transform', _transform(_translation(index, node, 0., dy)))
                changed = True
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True) if changed else payload
