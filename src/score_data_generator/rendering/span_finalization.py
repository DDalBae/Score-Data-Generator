"""Correct pinned native middle-gliss staff origin without replacing its ink.

Verovio 6.2.1 DrawGliss uses the terminal note's absolute Y for a middle
system. Translate that existing fragment to the source pitch in its own
printed staff; preserve the native contour, scale, angle and both endpoints.
"""
from dataclasses import asdict, dataclass
import json
import math
from xml.etree import ElementTree as ET

from score_data_generator.core.notation import notation_context
from score_data_generator.geometry.affine import numbers
from score_data_generator.geometry.pitch_alignment import expected_staff_step
from score_data_generator.rendering.svg_index import SvgIndex


@dataclass(frozen=True, slots=True)
class GlissMiddlePolicy:
    policy_id: str = "native-gliss-middle-source-staff-v1"
    correction: str = "vertical_translation_of_existing_native_contour"
    tolerance_staff_spaces: float = 0.15


POLICY = GlissMiddlePolicy()


def span_baseline(index, node, control):
    """Actual centerline, independent of conservative glyph envelopes."""
    if control.value == "straight":
        paths = [s for s in index.descendant_shapes(node) if s.element.tag.endswith("path")]
        if len(paths) != 1 or len(set(paths[0].points)) != 2:
            raise ValueError("SPAN_NATIVE_STRAIGHT_BASELINE")
        a, b = paths[0].points[0], paths[0].points[-1]
        slope = (b[1] - a[1]) / (b[0] - a[0])
        return a, b, slope
    transform = node.get("data-omr-span-native-transform", node.get("transform", ""))
    if not transform.startswith("rotate(") or not transform.endswith(")"):
        raise ValueError("SPAN_NATIVE_WAVE_ROTATION_REQUIRED")
    angle, x, y = numbers(transform[7:-1])
    # The native rotate pivot is the true line start. The glyph baseline
    # includes a font-specific offset and is deliberately not used instead.
    matrix = index.matrices[node]
    start = matrix.apply(x, y)
    uses = [s for s in index.descendant_shapes(node) if s.element.tag.endswith("use")]
    if not uses:
        raise ValueError("SPAN_NATIVE_WAVE_BASELINE_MISSING")
    right = max(max(p[0] for p in s.points) for s in uses)
    end = (right, start[1] + (right - start[0]) * math.tan(math.radians(angle)))
    # The visible SVG rotation uses tan for its line. Pinned DrawGliss
    # recovers non-start origins with sin, which is a distinct native rule.
    return start, end, math.sin(math.radians(angle))


def middle_reference(index, node, score, control):
    system = index.ancestor(node, "system")
    measure_nodes = [n for n in system.iter() if n.get("class") == "measure" and not index.hidden[n]]
    numbers_in_system = [int(n.get("data-n")) for n in measure_nodes]
    events = {e.event_id: e for e in score.events}
    first, last = (events[e] for e in control.event_ids)
    if first.measure_index in numbers_in_system or last.measure_index in numbers_in_system:
        return None
    if not all(first.measure_index < m < last.measure_index for m in numbers_in_system):
        raise ValueError("SPAN_NATIVE_MIDDLE_SYSTEM_INTERVAL")
    staff_number = next(s.number for s in score.staves if s.staff_id == control.staff_id)
    staff_nodes = [n for m in measure_nodes for n in m if n.get("class") == "staff" and n.get("data-n") == str(staff_number)]
    lines = [[s for s in index.descendant_shapes(n) if index.parents.get(s.element) is n
        and s.points and len(set(s.points)) == 2 and max(p[1] for p in s.points) - min(p[1] for p in s.points) < 1e-6] for n in staff_nodes]
    if len(lines) != len(measure_nodes) or any(len(row) != 5 for row in lines):
        raise ValueError("SPAN_ACTUAL_LOCAL_STAFF_LINES_REQUIRED")
    ys = sorted(s.points[0][1] for s in lines[0])
    space = (ys[-1] - ys[0]) / 4
    if space <= 0 or any(abs((b - a) - space) > 1e-5 for a, b in zip(ys, ys[1:])):
        raise ValueError("SPAN_ACTUAL_LOCAL_STAFF_SPACING")
    endpoint = next(n for n in last.notes if n.note_id == control.note_ids[-1])
    step = expected_staff_step(asdict(endpoint.written_pitch), notation_context(score, last))
    start_note = next(n for n in first.notes if n.note_id == control.note_ids[0])
    start_step = expected_staff_step(asdict(start_note.written_pitch), notation_context(score, first))
    target_note_y = ys[2] - step * space / 2
    a, b, slope = span_baseline(index, node, control)
    right_barline_x = max(p[0] for s in lines[-1] for p in s.points)
    target_y = target_note_y - (right_barline_x - a[0]) * slope
    return dict(measure_numbers=numbers_in_system, display_staff_id=control.staff_id,
        source_end_note_id=control.note_ids[-1], source_end_staff_step=step, source_start_staff_step=start_step,
        staff_center_y=ys[2], staff_space=space, right_barline_x=right_barline_x,
        baseline_start=list(a), baseline_end=list(b), native_slope_factor=slope,
        target_start_y=target_y, delta_y=target_y - a[1],
        staff_line_shape_numbers=[s.shape_number for row in lines for s in row],
        staff_left_x=min(p[0] for s in lines[0] for p in s.points), staff_top_y=ys[0], staff_bottom_y=ys[-1])


def finalize_span_fragments(payload, score):
    controls = {c.control_id: c for c in score.notation_controls if c.span is not None and c.kind == "glissando"}
    if not controls:
        return payload
    tree = ET.fromstring(payload)
    viewbox = numbers(tree.get("viewBox", ""))
    index = SvgIndex(payload, (max(1, round(viewbox[2])), max(1, round(viewbox[3]))))
    changed = False
    graph = score.as_mapping()
    for identity, control in controls.items():
        for node in index.source_instances(identity):
            if "gliss" not in node.get("class", "").split():
                continue
            if node.get("data-omr-span-layout") is not None or node.get("data-omr-voice-clearance") is not None:
                raise ValueError("SPAN_FINALIZATION_REQUIRES_NATIVE_INPUT")
            if control.value == "straight":
                changed = _trim_before_grace(index, node, graph, control) or changed
                changed = _clear_inner_attacks(index, node, graph, control) or changed
            reference = middle_reference(index, node, score, control)
            if reference is None:
                continue
            parent = index.parents[node]
            inverse = index.matrices[parent].inverse()
            origin, shifted = inverse.apply(0, 0), inverse.apply(0, reference["delta_y"])
            dx, dy = shifted[0] - origin[0], shifted[1] - origin[1]
            if abs(dx) > 1e-7:
                raise ValueError("SPAN_FINALIZATION_NONVERTICAL_PARENT_TRANSFORM")
            native = node.get("transform", "")
            node.set("data-omr-span-native-transform", native)
            node.set("transform", f"translate(0 {dy:.12g})" + (" " + native if native else ""))
            receipt = {"policy": asdict(POLICY), "source_control_id": identity,
                "source_start_note_id": control.note_ids[0], "source_end_note_id": control.note_ids[-1],
                "display_staff_id": control.staff_id, "voice_id": control.voice_id,
                "measure_numbers": reference["measure_numbers"], "delta_svg_y": reference["delta_y"],
                "source_end_staff_step": reference["source_end_staff_step"], "native_contour": "PRESERVED"}
            node.set("data-omr-span-layout", json.dumps(receipt, sort_keys=True, separators=(",", ":")))
            changed = True
    return ET.tostring(index.root, encoding="utf-8", xml_declaration=True) if changed else payload


def _clear_inner_attacks(index, node, graph, control):
    """Move just the original stroke within both endpoint head bands."""
    from score_data_generator.contracts.visual_ontology import GLYPHS
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.geometry.span_clearance import shared_staff_crossing, segment_shift
    from score_data_generator.visual.geometry import geometry_for_shape
    from score_data_generator.visual.semantic_join import codepoint, source_id

    if not shared_staff_crossing(graph, control.event_ids):
        return False
    lines = index.descendant_shapes(node)
    if (len(lines) != 1 or not lines[0].element.tag.endswith('path')
            or lines[0].element.get('stroke-linecap') not in (None, 'round', 'butt')):
        raise ValueError("STRAIGHT_SPAN_NATIVE_SEGMENT")
    system = index.ancestor(node, "system")
    if system is None:
        raise ValueError("STRAIGHT_SPAN_NATIVE_SYSTEM")
    endpoints, obstacles = {}, []
    for shape in index.descendant_shapes(system):
        glyph = GLYPHS.get(codepoint(shape.element), "")
        if not glyph.startswith(("notehead_", "rhythm_slash_", "rest_")):
            continue
        note_id = source_id(index.ancestor(shape.element, "note"))
        box = geometry_for_shape(index, shape)["bbox_xyxy"]
        if glyph.startswith("notehead_") and note_id in control.note_ids:
            if note_id in endpoints:
                raise ValueError("STRAIGHT_SPAN_DUPLICATE_HEAD")
            endpoints[note_id] = box
        else:
            obstacles.append(box)
    if set(endpoints) != set(control.note_ids):
        raise ValueError("STRAIGHT_SPAN_TARGET_HEADS")
    line = geometry_for_shape(index, lines[0])
    dy = segment_shift(line, [endpoints[i] for i in control.note_ids], obstacles)
    if not dy:
        return False
    parent = index.parents[node]
    frame = PageFrames(index.root_viewbox, index.raster_size)
    back = (frame.svg_to_raster @ index.matrices[parent]).inverse()
    start, end = back.apply(0, 0), back.apply(0, dy)
    dx, offset = end[0]-start[0], end[1]-start[1]
    original = node.get("transform", "")
    node.set("transform", f"translate({dx:.12g} {offset:.12g})" + (" " + original if original else ""))
    node.set("data-omr-voice-clearance", json.dumps(dict(
        note_ids=list(control.note_ids), native_transform=original, translation=[dx, offset],
        source_control_id=control.control_id), sort_keys=True, separators=(",", ":")))
    return True


def _trim_before_grace(index, node, graph, control):
    """Stop the native straight segment before the end anchor's grace ink.

    Source endpoints and the native line's slope/start stay unchanged. Only
    the obstructed tail is shortened; the group is neither moved nor hidden.
    """
    from score_data_generator.visual.geometry import geometry_for_shape, envelope_for_shapes
    from score_data_generator.geometry.frames import PageFrames
    groups = [g for g in graph.get('grace_groups', ())
        if g['placement'] == 'before' and g['anchor_event_id'] == control.event_ids[-1]]
    if not groups:
        return False
    if node.get('data-omr-grace-approach') is not None:
        raise ValueError('SPAN_GRACE_APPROACH_REQUIRES_NATIVE_INPUT')
    visible = [(g, n) for g in groups for n in index.source_instances(g['group_id'])
        if 'graceGrp' in n.get('class', '').split() and not index.hidden[n]
        and index.ancestor(n, 'system') is index.ancestor(node, 'system')]
    if not visible:
        return False  # The end and its grace are on another system/page.
    if len(visible) != 1:
        raise ValueError('SPAN_GRACE_APPROACH_GROUP_MEMBERSHIP')
    group, grace = visible[0]
    shapes = index.descendant_shapes(node)
    if len(shapes) != 1 or len(set(shapes[0].points)) != 2:
        raise ValueError('SPAN_GRACE_APPROACH_STRAIGHT_GEOMETRY')
    heads = [s for s in index.descendant_shapes(grace)
        if index.ancestor(s.element, 'notehead') is not None]
    if len(heads) != len(group['notes']):
        raise ValueError('SPAN_GRACE_APPROACH_NOTEHEAD_MEMBERSHIP')
    head_boxes = [geometry_for_shape(index, s)['bbox_xyxy'] for s in heads]
    margin = min(b[3] - b[1] for b in head_boxes) / 2
    box = envelope_for_shapes(index, index.descendant_shapes(grace))['bbox_xyxy']
    shape = shapes[0];line = geometry_for_shape(index, shape)
    a, b = line['points'][0], line['points'][-1]
    stroke = line['stroke_width_upper_bound_px'] * line['stroke_join_cap_extent_factor'] / 2
    right = box[0] - margin - stroke
    if b[0] <= right:
        return False
    if not margin > 0 or not a[0] + margin < right < b[0]:
        raise ValueError('SPAN_GRACE_APPROACH_INSUFFICIENT_EXTENT')
    fraction = (right - a[0]) / (b[0] - a[0])
    end = (right, a[1] + fraction * (b[1] - a[1]))
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster.inverse()
    local = index.matrices[shape.element].inverse()
    start_local, end_local = (local.apply(*frame.apply(*p)) for p in (a, end))
    path = shape.element
    receipt = dict(policy_id='native-gliss-before-grace', grace_group_id=group['group_id'],
        note_ids=list(control.note_ids), original_d=path.get('d'), retained_fraction=fraction,
        margin_grace_head_heights=0.5, music='UNCHANGED')
    path.set('d', f'M {start_local[0]:.12g},{start_local[1]:.12g} L {end_local[0]:.12g},{end_local[1]:.12g}')
    node.set('data-omr-grace-approach', json.dumps(receipt, sort_keys=True, separators=(',', ':')))
    return True
