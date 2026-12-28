"""Position existing native point carriers by explicit source priority."""
from statistics import median
from xml.etree import ElementTree as ET

from score_data_generator.geometry.staff import extract_staff_surfaces
from score_data_generator.notation.occurrences import priority_groups, priority_shifts
from .page_centering import _index
from .text_lane_layout import _box, _translation, _transform
from score_data_generator.geometry.beam_marks import intersects
from score_data_generator.visual.geometry import geometry_for_shape


def _outward_shift(box, placement, space, beams, obstacles, limits):
    """Move only an intersecting point. Do not jump over a neighbouring mark."""
    if not any(intersects(box, b) for b in beams):
        return 0.
    if placement not in ('above', 'below') or space <= 0:
        raise ValueError('PERCUSSION_POINT_SIDE_AND_STAFF_REQUIRED')
    sign = -1 if placement == 'above' else 1
    left, top, right, bottom = box
    for step in range(1, 25):
        dy = sign * step * space / 8
        proposal = left, top+dy, right, bottom+dy
        if top+dy < limits[0] or bottom+dy > limits[1]:
            break
        if any(intersects(proposal, b, padding=space/5) for b in beams):
            continue
        # Other primitives include stems, labels, staff lines and accents.
        # Consider only motion out of the old envelope, plus the new envelope.
        lo, hi = (top+dy, max(top,bottom+dy)) if dy < 0 else (min(bottom,top+dy), bottom+dy)
        if not any(l < right and left < r and t < hi and lo < b for l,t,r,b in obstacles):
            return dy
    raise ValueError('PERCUSSION_MARK_HAS_NO_CLEAR_LANE')


def finalize_beamed_marks(payload, score, engraving, raster_size):
    """Clear a native kit accent/hi-hat on a beam without changing its carrier."""
    from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID
    if getattr(score, 'kit_map_id', None) != METERED_KIT_MAP_ID:
        return payload
    controls = [c for c in score.notation_controls if c.kind == 'articulation'
                and c.value in ('accent', 'percussion_open', 'percussion_closed')]
    if not controls:
        return payload
    index = _index(payload, raster_size)
    visible = {s.element:geometry_for_shape(index, s) for s in index.shapes
               if s.visible and s.bbox is not None}
    polygons = {e:g for e,g in visible.items()
                if e.tag.endswith('}polygon') and index.parents[e].get('class') == 'beam'}
    if not polygons:
        return payload
    rows = []
    for control in controls:
        for node in index.source_instances(control.control_id):
            if 'artic' not in node.get('class', '').split():
                continue
            box = _box(index, node)
            if any(intersects(box, b) for b in polygons.values()):
                rows.append((control, node, box))
    if not rows:
        return payload
    surfaces = extract_staff_surfaces(index, 'kit_beam_points', sample_step_staff_spaces=8, native_unit=9.)
    layout = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    margin = layout['page_layout']['margin_mm'] * index.raster_size[0] / 210
    limits = margin, index.raster_size[1]-margin
    others = {e:g['bbox_xyxy'] for e,g in visible.items() if e not in polygons}
    for control, node, box in rows:
        measure = index.ancestor(node, 'measure')
        staff = [s for s in surfaces if measure is not None
                 and measure.get('data-id') in s.source_measure_ids and s.display_staff_id == control.staff_id]
        if len(staff) != 1 or not staff[0].local_spacing_px:
            raise ValueError('PERCUSSION_MARK_STAFF_REQUIRED')
        space = median(step for x,step in staff[0].local_spacing_px)
        for shape in index.descendant_shapes(node):
            others.pop(shape.element, None)
        dy = _outward_shift(box, control.placement, space, polygons.values(), others.values(), limits)
        node.set('transform', _transform(_translation(index, node, 0., dy)))
        others[node] = box[0], box[1]+dy, box[2], box[3]+dy
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True)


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
