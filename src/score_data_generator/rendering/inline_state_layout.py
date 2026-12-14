"""Place actual inline meter/clef glyphs between their source-adjacent events.

The new segmented metric context owns these carriers. Only glyph translation
is allowed; event, beam and staff geometry and all source times stay fixed.
"""
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.notation.metric_segments import selected
from score_data_generator.notation.state_display import bounded_positions, changed_axes, previous_state
from score_data_generator.visual.geometry import envelope_for_shapes
from score_data_generator.visual.semantic_join import source_id


def _event_box(index, events, measure):
    shapes = {}
    for event in events:
        for carrier in index.source_instances(event.event_id):
            if index.ancestor(carrier, 'measure') is measure and not index.hidden[carrier]:
                shapes.update((s.shape_number, s) for s in index.descendant_shapes(carrier))
    if not shapes:
        raise ValueError('INLINE_STATE_NEIGHBOR_INK_REQUIRED')
    return envelope_for_shapes(index, list(shapes.values()))['bbox_xyxy']


def inline_corridors(index, score):
    from score_data_generator.visual.state import _staff_metrics
    policy = getattr(getattr(getattr(score, 'musical', None), 'grammar_plan', None), 'policy', None)
    if not selected(policy):
        return []
    staves = {str(s.number): s.staff_id for s in score.staves}
    result = []
    for staff in index.elements:
        if staff.get('class') != 'staff' or index.hidden[staff]:
            continue
        measure = index.ancestor(staff, 'measure')
        if measure is None:
            raise ValueError('INLINE_STATE_MEASURE')
        number = int(measure.get('data-n', '0'))
        identity = staves[staff.get('data-n')]
        events = [e for e in score.events if e.measure_index == number and e.display_staff_id == identity]
        for state in score.state_timeline:
            if not (state.staff_id == identity and state.measure_index == number and state.onset):
                continue
            axes = changed_axes(previous_state(score, state), state)
            nodes = []
            for axis, kind in (('clef', 'clef'), ('meter', 'meterSig')):
                if axis not in axes:
                    continue
                found = [n for n in staff.iter() if n.get('class') == kind and not index.hidden[n]
                    and (source_id(n) or '').startswith(state.state_id + '_' + axis + '_')]
                if len(found) != 1:
                    raise ValueError('INLINE_STATE_CARRIER_MEMBERSHIP')
                nodes.append(found[0])
            if not nodes:
                continue
            before = [e for e in events if e.onset < state.onset]
            after = [e for e in events if e.onset >= state.onset]
            if not before or not after or min(e.onset for e in after) != state.onset:
                raise ValueError('INLINE_STATE_SOURCE_BOUNDARY')
            left_at, right_at = max(e.onset for e in before), min(e.onset for e in after)
            left = _event_box(index, [e for e in before if e.onset == left_at], measure)
            right = _event_box(index, [e for e in after if e.onset == right_at], measure)
            space, boundary, _ = _staff_metrics(index, staff)
            result.append({'state': state, 'nodes': nodes, 'staff_id': identity, 'number': number,
                'space': space, 'left': left, 'right': right, 'boundary': boundary})
    return result


def inline_movements(index, score, engraving):
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    rows = []
    for item in inline_corridors(index, score):
        space = item['space']
        left, right = item['left'][2] + .5*space, min(item['right'][0], item['boundary']) - .5*space
        shapes = [list(index.descendant_shapes(node)) for node in item['nodes']]
        boxes = [envelope_for_shapes(index, group)['bbox_xyxy'] for group in shapes]
        positions = bounded_positions(boxes, space, left, right)
        for node, glyphs, box, x in zip(item['nodes'], shapes, boxes, positions):
            shift = x - box[0]
            # An already adequate native corridor keeps its exact historical
            # bytes and receipt; validation below still checks its clearance.
            if abs(shift) <= 1e-8:
                continue
            matrix = frame @ index.matrices[node]
            if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.a <= 0:
                raise ValueError('INLINE_STATE_HORIZONTAL_AXIS')
            original = node.get('transform')
            final = (original + ' ' if original else '') + f'translate({shift / matrix.a:.12g},0)'
            rows.append({'state_id': item['state'].state_id, 'source_carrier_id': source_id(node),
                'display_staff_id': item['staff_id'], 'physical_measure_number': item['number'],
                'notation_measure_number': item['number'], 'cautionary': False, 'inline': True,
                'original_transform': original, 'final_transform': final,
                'source_shape_numbers': [s.shape_number for s in glyphs],
                'original_bbox_clean_px': box, 'final_bbox_clean_px': [x, box[1], box[2]+shift, box[3]],
                'local_staff_space_px': space, 'corridor_clean_px': [left, right],
                'shift_x_px': shift, 'node': node})
    return rows


def validate_inline_spacing(index, score):
    from score_data_generator.notation.state_display import ordered_clearance
    for row in inline_corridors(index, score):
        blocks = [('previous_event', row['left'])]
        blocks.extend((n.get('class'), envelope_for_shapes(index, index.descendant_shapes(n))['bbox_xyxy'])
            for n in row['nodes'])
        blocks.append(('next_event', row['right']))
        ordered_clearance(blocks, row['space'], right_boundary=row['boundary'])
