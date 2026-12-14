"""Source-owned directional curves attached to actual native note geometry.

The pinned provider emits no carrier for these MEI articulations. This explicit
adapter supplies the printed curve, not a sounding trajectory or native claim.
"""
from xml.etree import ElementTree as ET

from .svg_index import SvgIndex

SVG = '{http://www.w3.org/2000/svg}'
BACKEND = 'source-owned-directional-gesture-v1'
VALUES = frozenset({'fall', 'doit', 'scoop', 'plop'})


def add_directional_gestures(root, score):
    from score_data_generator.notation.spans import encode_control
    controls = [encode_control(c) for c in score.notation_controls
        if c.kind == 'articulation' and c.value in VALUES]
    if not controls:
        return
    from score_data_generator.notation.occurrences import native_attributes
    from score_data_generator.geometry.directional_gesture import validate_native

    index = SvgIndex(ET.tostring(root), (840, 1188))
    original = tuple(root.iter())
    events = {e.event_id: e for e in score.events}
    for control in controls:
        event = events[control['event_ids'][0]]
        if len(event.notes) != 1 or len(control['event_ids']) != 1:
            raise ValueError('DIRECTIONAL_GESTURE_SINGLE_NATIVE_NOTE_REQUIRED')
        nodes = [n for n in index.source_instances(event.notes[0].note_id)
            if n.get('class') == 'note' and not index.hidden[n] and not index.in_defs[n]]
        if not nodes:
            continue  # The source spans pages; only actual page members attach.
        if len(nodes) != 1:
            raise ValueError('DIRECTIONAL_GESTURE_AMBIGUOUS_NATIVE_NOTE')
        note = nodes[0]
        carriers = [n for n in index.source_instances(control['control_id'])
            if n.get('class') == 'artic' and not index.hidden[n] and not index.in_defs[n]]
        if carriers:
            if len(carriers) != 1:
                raise ValueError('DIRECTIONAL_GESTURE_DUPLICATE_CARRIER')
            validate_native(index, carriers[0], index.descendant_shapes(carriers[0]), control)
            continue
        heads = [s for s in index.descendant_shapes(note) if s.visible
            and index.ancestor(s.element, 'notehead') is not None]
        staff = index.ancestor(note, 'staff')
        lines = [s for s in index.shapes if s.visible and index.parents.get(s.element) is staff
            and s.points and len({round(p[1], 6) for p in s.points}) == 1]
        ys = sorted({s.points[0][1] for s in lines})
        if len(heads) != 1 or len(ys) != 5 or ys[1] <= ys[0]:
            raise ValueError('DIRECTIONAL_GESTURE_NATIVE_HEAD_STAFF')
        space = ys[1] - ys[0]
        x0, y0, x1, y1 = heads[0].bbox
        before = control['value'] in {'scoop', 'plop'}
        direction = 1 if control['value'] in {'fall', 'scoop'} else -1
        near = (x0 - .35 * space if before else x1 + .35 * space,
            (y0 + y1) / 2 + direction * .15 * space)
        far = (near[0] + (-1 if before else 1) * 1.1 * space,
            near[1] + direction * .9 * space)
        start, end = (far, near) if before else (near, far)
        # Tangent is horizontal at the note, steeper away from it.
        bend = (near[0] + (-1 if before else 1) * .8 * space, near[1])
        attributes = {'class': 'artic', 'data-id': control['control_id'],
            'data-artic': control['value'], 'data-place': control['placement'],
            'data-gesture-backend': BACKEND,
            'transform': 'matrix(' + ' '.join(f'{v:.15g}' for v in index.matrices[note].inverse().as_tuple()) + ')',
            **{'data-' + k: v for k, v in native_attributes(control).items()}}
        group = ET.SubElement(original[index.node_numbers[note] - 1], SVG + 'g', attributes)
        ET.SubElement(group, SVG + 'path', {'d':
            f'M{start[0]:.15g} {start[1]:.15g} Q{bend[0]:.15g} {bend[1]:.15g} {end[0]:.15g} {end[1]:.15g}',
            'stroke': 'black', 'fill': 'none', 'stroke-width': f'{.12 * space:.15g}',
            'stroke-linecap': 'round'})
