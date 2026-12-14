"""Optional source-owned vertical placement of complete harmony and tempo carriers.

All measurements are conservative envelopes of actually rendered primitives in
the clean raster frame.  They are not a claim about exact visible ink.
"""
from __future__ import annotations

import json
import hashlib
import math
from statistics import median
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.affine import numbers
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.notation.text_lanes import (
    ACTUAL_INPUT_CAPACITY, COMPACT_V2_POLICY, CompactTextLanes, source_control)
from score_data_generator.visual.geometry import geometry_for_shape

from .page_centering import _index

RECEIPT = "data-omr-compact-text-lanes"
OLD_RECEIPT = "data-omr-text-lanes"
EPS = 1e-6


def _classes(node):
    return set(node.get("class", "").split())


def _visible(index, node):
    return not index.hidden[node] and not index.in_defs[node] and not _classes(node).intersection(
        {"bounding-box", "content-bounding-box"})


def _box(index, node):
    shapes = index.descendant_shapes(node)
    if 'system' in _classes(node):shapes=[s for s in shapes if not _curve_shape(index,s)]
    if not shapes:
        raise ValueError("COMPACT_TEXT_ACTUAL_OUTLINE_REQUIRED")
    boxes = [geometry_for_shape(index, shape)["bbox_xyxy"] for shape in shapes]
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _shape_rows(index, node):
    return [{"shape_number": shape.shape_number, "node_number": shape.node_number,
             "bbox_px": geometry_for_shape(index, shape)["bbox_xyxy"],
             "primitive_sha256": hashlib.sha256(ET.tostring(shape.element, encoding="utf-8")).hexdigest()}
            for shape in index.descendant_shapes(node)]


def _baselines(index, node):
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    rows = []
    for child in node.iter():
        if "omr-text-outline" not in _classes(child):
            continue
        points = numbers(child.get("data-baseline", ""))
        if len(points) != 4:
            raise ValueError("COMPACT_TEXT_OUTLINED_BASELINE_REQUIRED")
        matrix = frame @ index.matrices[child]
        rows.append({"node_number": index.node_numbers[child],
                     "line_px": [*matrix.apply(*points[:2]), *matrix.apply(*points[2:])]})
    if not rows:
        raise ValueError("COMPACT_TEXT_OUTLINED_BASELINE_REQUIRED")
    return rows


def _translate(index, node, dx, dy):
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
    if (abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.a <= 0 or matrix.d <= 0
            or not all(math.isfinite(v) for v in (dx, dy))):
        raise ValueError("COMPACT_TEXT_AXIS_ALIGNED_CARRIER_REQUIRED")
    return {"original_transform": node.get("transform"), "dx_px": dx, "dy_px": dy,
            "local_dx": dx / matrix.a, "local_dy": dy / matrix.d}


def _transform(row):
    original = row["original_transform"]
    return (original + " " if original else "") + (
        f"translate({row['local_dx']:.12g},{row['local_dy']:.12g})")


def _layouts(index, engraving, *, source=None):
    if 'document_context' in engraving.get('page_layout',{}):
        from .page_centering import _page
        page = _page(index,engraving,source=source)
        return [s for s in engraving['systems'] if s['page_number']==page]
    return engraving['systems']


def _controls(index, source, engraving, **kwargs):
    from score_data_generator.notation.text_lanes import source_controls
    controls=source_controls(source,**kwargs)
    if 'document_context' in engraving.get('page_layout',{}):
        measures={n for s in _layouts(index,engraving,source=source) for n in s['measure_numbers']}
        controls=[c for c in controls if c['anchor']['measure_index'] in measures]
    return controls


def _systems(index, engraving, *, source=None):
    systems = [node for node in index.elements if "system" in _classes(node) and _visible(index, node)]
    expected = _layouts(index,engraving,source=source)
    if (len(systems) != len(expected) or not systems
            or 'document_context' not in engraving.get('page_layout',{}) and any(row["page_number"] != 1 for row in expected)):
        raise ValueError("COMPACT_TEXT_SINGLE_PAGE_SYSTEM_OWNERSHIP")
    for node, row in zip(systems, expected):
        measures = [int(n.get("data-n", "0")) for n in node.iter()
                    if "measure" in _classes(n) and _visible(index, n)]
        from score_data_generator.notation.document_context import printed_measure_starts
        numbers=printed_measure_starts(source,row['measure_numbers'],engraving)
        if measures != numbers:
            raise ValueError("COMPACT_TEXT_SYSTEM_MEASURES")
    return systems


def _staff_metrics(index, system, first_measure, *, source=None, measure_numbers=None):
    measures = [n for n in system.iter() if "measure" in _classes(n) and _visible(index, n)
                and n.get("data-n") == str(first_measure)]
    if len(measures) != 1:
        raise ValueError("COMPACT_TEXT_FIRST_MEASURE")
    number = 1
    if source is not None:
        from score_data_generator.notation.ensemble_display import selected, system_topology
        if selected(source) is not None:
            if not measure_numbers or measure_numbers[0] != first_measure:
                raise ValueError("COMPACT_TEXT_ENSEMBLE_SYSTEM_CONTEXT")
            upper = system_topology(source, measure_numbers)['staff_ids'][0]
            number = next(s['number'] for s in source['staves'] if s['staff_id'] == upper)
    staves = [n for n in measures[0] if "staff" in _classes(n) and _visible(index, n)
              and n.get("data-n") == str(number)]
    if len(staves) != 1:
        raise ValueError("COMPACT_TEXT_UPPER_STAFF")
    staff = staves[0]
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    centers = []
    for child in staff:
        if not _visible(index, child):
            continue
        shape = index.shape_by_element.get(child)
        if shape is None:
            continue
        if not shape.visible or len(shape.points) < 2:
            raise ValueError("COMPACT_TEXT_STAFF_LINE_GEOMETRY")
        points = [frame.apply(*point) for point in shape.points]
        if max(point[1] for point in points) - min(point[1] for point in points) > EPS:
            raise ValueError("COMPACT_TEXT_NON_HORIZONTAL_STAFF")
        centers.append((points[0][1] + points[1][1]) / 2)
    centers.sort()
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    staff_id = next(s['staff_id'] for s in source['staves'] if s['number'] == number) if source else None
    count = presentation_staff_lines(source, staff_id)
    if count != 5:
        axes = []
        for y in centers:
            if not axes or abs(y-axes[-1]) > EPS: axes.append(y)
        centers = axes
    if len(centers) != count:
        raise ValueError("COMPACT_TEXT_FIVE_STAFF_LINES")
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    if count == 1:
        from score_data_generator.geometry.staff import declared_native_staff_space
        spacing = declared_native_staff_space(index, staff, 9.0)
    else:
        spacing = median(gaps)
    if spacing <= 0 or any(abs(g - spacing) > max(EPS, spacing * .01) for g in gaps):
        raise ValueError("COMPACT_TEXT_STAFF_SPACING")
    return staff, centers[0], spacing


def _harmony_nodes(index, system, source, layout, *, require_row=True):
    expected = [h for h in source["harmonies"] if h["display"]
                and h["anchor"]["measure_index"] in layout["measure_numbers"]]
    expected.sort(key=lambda h: (h["anchor"]["measure_index"],
                  h["anchor"]["onset"]["numerator"] / h["anchor"]["onset"]["denominator"],
                  h["harmony_id"]))
    result = []
    for harmony in expected:
        if (harmony["anchor"]["part_id"] != source["parts"][0]["part_id"]
                or harmony["anchor"]["staff_id"] != source["staves"][0]["staff_id"]):
            raise ValueError("COMPACT_TEXT_HARMONY_SOURCE_STAFF")
        nodes = [n for n in index.source_instances(harmony["harmony_id"])
                 if "harm" in _classes(n) and _visible(index, n)]
        if (len(nodes) != 1 or index.ancestor(nodes[0], "system") is not system
                or nodes[0].get("data-staff") != "1"):
            raise ValueError("COMPACT_TEXT_HARMONY_OWNER")
        measure = index.ancestor(nodes[0], "measure")
        if measure is None or measure.get("data-n") != str(harmony["anchor"]["measure_index"]):
            raise ValueError("COMPACT_TEXT_HARMONY_MEASURE")
        result.append((harmony, nodes[0]))
    native = [n for n in system.iter() if "harm" in _classes(n) and _visible(index, n)]
    if (require_row and not result) or set(native) != {n for _, n in result}:
        raise ValueError("COMPACT_TEXT_COMPLETE_HARMONY_ROW")
    return result


def _source_id(index, element):
    cursor = element
    while cursor is not None:
        identity = cursor.get("data-id") or cursor.get("id")
        if identity:
            return identity
        cursor = index.parents.get(cursor)
    return None


def _obstacles(index, system, moving):
    """Mirror public visual ownership: objects plus union text regions.

    Staff lines and direct vertical system connectors are excluded because the
    former have a separate staff-top bound and the latter are structural.
    """
    outlined = {}
    result = []
    for shape in index.descendant_shapes(system):
        if _curve_shape(index,shape):continue
        element = shape.element
        if any(node in moving for node in _ancestors(index, element)):
            continue
        parent = index.parents[element]
        if parent is not None and "staff" in _classes(parent):
            continue
        if (parent is system and shape.points
                and len({point[0] for point in shape.points}) == 1):
            continue
        text = index.ancestor(element, "omr-text-outline")
        if text is not None:
            outlined.setdefault(text, []).append(shape)
            continue
        result.append({"owner_id": _source_id(index, element),
                       "owner_class": parent.get("class", "") if parent is not None else "",
                       "shape_numbers": [shape.shape_number],
                       "bbox_px": geometry_for_shape(index, shape)["bbox_xyxy"]})
    for node, shapes in outlined.items():
        boxes = [geometry_for_shape(index, shape)["bbox_xyxy"] for shape in shapes]
        result.append({"owner_id": _source_id(index, node), "owner_class": "omr-text-outline",
                       "shape_numbers": [shape.shape_number for shape in shapes],
                       "bbox_px": [min(b[0] for b in boxes), min(b[1] for b in boxes),
                                   max(b[2] for b in boxes), max(b[3] for b in boxes)]})
    return result


def _ancestors(index, node):
    while node is not None:
        yield node
        node = index.parents.get(node)

def _curve_shape(index,shape):
    return any(node.get('data-type')=='tempo-curve' or 'omr-tempo-curve-fragment' in _classes(node)
        for node in _ancestors(index,shape.element))


def _limiting_obstacle(box, obstacles, padding):
    hits = [row for row in obstacles if row["bbox_px"][0] < box[2] + padding
            and row["bbox_px"][2] > box[0] - padding]
    return min(hits, key=lambda row: (row["bbox_px"][1], row["shape_numbers"])) if hits else None


def _row_proposal(index, system, layout, source, policy):
    staff, staff_top, space = _staff_metrics(index, system, layout["measure_numbers"][0],
        source=source, measure_numbers=layout["measure_numbers"])
    nodes = _harmony_nodes(index, system, source, layout)
    row = []
    for harmony, node in nodes:
        baseline = _baselines(index, node)
        if len(baseline) != 1:
            raise ValueError("COMPACT_TEXT_SINGLE_HARMONY_BASELINE")
        row.append({"harmony_id": harmony["harmony_id"], "measure_index": harmony["anchor"]["measure_index"],
                    "onset": harmony["anchor"]["onset"], "part_id": harmony["anchor"]["part_id"],
                    "display_staff_id": harmony["anchor"]["staff_id"],
                    "native_svg_id": node.get("data-id"), "original_bbox_px": _box(index, node),
                    "original_carrier_sha256": hashlib.sha256(ET.tostring(node, encoding="utf-8")).hexdigest(),
                    "original_baselines_px": baseline, "ordered_shapes": _shape_rows(index, node),
                    "original_transform": node.get("transform")})
    values = [r["original_baselines_px"][0]["line_px"][1] for r in row]
    if max(values) - min(values) > max(EPS, space * .01):
        raise ValueError("COMPACT_TEXT_SINGLE_ROW_BASELINE")
    moving = {n for _, n in nodes}
    if layout["measure_numbers"][0] == 1 or source.get('tempo_timeline') is not None:
        moving.update(n for n in system.iter() if "tempo" in _classes(n) and _visible(index, n))
    obstacles = _obstacles(index, system, moving)
    staff_limit = staff_top - policy.nominal_staff_gap_per_mille * space / 1000 - max(
        r["original_bbox_px"][3] for r in row)
    limit = staff_limit
    limiting = None
    for r in row:
        obstacle = _limiting_obstacle(r["original_bbox_px"], obstacles,
                                       policy.obstacle_horizontal_padding_per_mille * space / 1000)
        if obstacle is None:
            continue
        candidate = obstacle["bbox_px"][1] - policy.minimum_music_gap_per_mille * space / 1000 - r["original_bbox_px"][3]
        if candidate < limit:
            limit = candidate
            limiting = obstacle
    dy = min(policy.max_harmony_shift_spaces * space, limit)
    if dy < -policy.max_harmony_shift_spaces * space - EPS:
        raise ValueError("COMPACT_TEXT_HARMONY_SHIFT_CAPACITY")
    return {"engraving_system_id": layout["system_id"], "native_system_id": system.get("data-id"),
            "native_system_number": layout["native_system_number"],
            "display_staff_id": source["staves"][0]["staff_id"], "staff_number": 1,
            "measure_numbers": layout["measure_numbers"], "staff_top_px": staff_top,
            "staff_space_px": space, "original_baseline_px": values[0], "dy_px": dy,
            "harmonies": row,
            "constraints": {"staff_limit_dy_px": staff_limit, "music_limit_dy_px": limit,
                            "limiting_obstacle": limiting,
                            "nominal_gap_px": policy.nominal_staff_gap_per_mille * space / 1000,
                            "music_gap_px": policy.minimum_music_gap_per_mille * space / 1000}}


def _staff_start(index, staff, line_count=5):
    frame=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster
    shapes=[shape for shape in index.descendant_shapes(staff) if index.parents[shape.element] is staff]
    if not shapes or any(len(shape.points)<2 for shape in shapes):
        raise ValueError("DOCUMENT_PRESENTATION_ACTUAL_STAFF_LINES")
    points=[[frame.apply(*point) for point in shape.points] for shape in shapes]
    if any(max(p[1] for p in row)-min(p[1] for p in row)>EPS for row in points):
        raise ValueError("DOCUMENT_PRESENTATION_HORIZONTAL_STAFF")
    if line_count != 5:
        # TAB strings are interrupted by fret digits. Join only collinear
        # segments of this exact native staff, never its text envelope.
        axes={}
        for row in points:axes.setdefault(row[0][1],[]).extend(row)
        points=list(axes.values())
    if len(points)!=line_count:
        raise ValueError("DOCUMENT_PRESENTATION_ACTUAL_STAFF_LINES")
    starts=[min(point[0] for point in row) for row in points]
    if max(starts)-min(starts)>EPS:raise ValueError("DOCUMENT_PRESENTATION_STAFF_START_MISMATCH")
    return starts[0]


def _bar_tempo_selected(engraving):
    from score_data_generator.notation.document_presentation import BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY
    return (engraving or {}).get("page_layout", {}).get("tempo_presentation", {}).get("policy_id") in {BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY}

def _anchored_tempo_selected(engraving):
    return (engraving or {}).get('page_layout',{}).get('tempo_presentation',{}).get('policy_id')=='anchored-tempo-presentation-v1'


def _bar_tempo_anchor(index, system, layout, measure_number, line_count=5):
    """The destination measure's actual five upper-staff line endpoints.

    Adjacent staff segments establish the internal boundary without using a
    content envelope, whose text and slurs may extend beyond the measure.
    """
    numbers = layout["measure_numbers"]
    if numbers.count(measure_number) != 1:
        raise ValueError("BAR_TEMPO_ACTUAL_MEASURE_MEMBERSHIP")

    def upper(number):
        measures = [n for n in system.iter() if "measure" in _classes(n)
            and _visible(index, n) and n.get("data-n") == str(number)]
        if len(measures) != 1:
            raise ValueError("BAR_TEMPO_ACTUAL_MEASURE_OWNER")
        staves = [n for n in measures[0] if "staff" in _classes(n)
            and _visible(index, n) and n.get("data-n") == "1"]
        if len(staves) != 1:
            raise ValueError("BAR_TEMPO_ACTUAL_UPPER_STAFF")
        return staves[0]

    staff = upper(measure_number)
    target = _staff_start(index, staff, line_count)
    position = numbers.index(measure_number)
    if position:
        previous = upper(numbers[position - 1])
        _staff_start(index, previous, line_count)
        frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
        shapes = [shape for shape in index.descendant_shapes(previous)
            if index.parents[shape.element] is previous]
        axes={}
        for shape in shapes:
            points=[frame.apply(*point) for point in shape.points]
            axes.setdefault(points[0][1],[]).extend(points)
        ends = [max(point[0] for point in row) for row in axes.values()]
        if any(abs(value - target) > EPS for value in ends):
            raise ValueError("BAR_TEMPO_NONCONTIGUOUS_STAFF_BOUNDARY")
    return target, "bar_start" if position else "staff_start", staff


def _tempo_collision_limits(placements, staff_spaces, *, max_shift_spaces):
    """Place later source controls above earlier nearby carriers, once.

    Static constraints have already excluded every moving tempo.  This pure
    bounded pass never changes x and gives each pair a 0.75-space clearance.
    The independent reader derives the same constraints from actual shapes.
    """
    completed, limits = [], []
    for placement in placements:
        ordinal = placement["native_system_number"]
        space = staff_spaces[ordinal - 1]
        gap = .75 * space
        box = placement["original_bbox_px"]
        dx, static = placement["dx_px"], placement["dy_px"]
        own = [box[0] + dx, box[1], box[2] + dx, box[3]]
        best, limiting = None, None
        for previous, moved in completed:
            if previous["native_system_number"] != ordinal:
                continue
            if moved[0] < own[2] + gap and moved[2] > own[0] - gap:
                candidate = moved[1] - gap - box[3]
                if best is None or candidate < best:
                    best, limiting = candidate, previous["control_id"]
        dy = min(static, best) if best is not None else static
        if not math.isfinite(dy) or abs(dy) > max_shift_spaces * space + EPS:
            raise ValueError("BAR_TEMPO_COLLISION_SHIFT_CAPACITY")
        limits.append({"static_limit_dy_px": static,
            "tempo_limit_dy_px": best, "limiting_tempo_control_id": limiting,
            "dy_px": dy})
        completed.append((placement, [own[0], own[1] + dy, own[2], own[3] + dy]))
    return limits


def _assert_tempo_pair_clearance(boxes, space):
    gap = .75 * space
    for position, later in enumerate(boxes):
        for earlier in boxes[:position]:
            if earlier[0] < later[2] + gap and earlier[2] > later[0] - gap:
                if later[3] > earlier[1] - gap + EPS:
                    raise ValueError("BAR_TEMPO_FINAL_CARRIER_CLEARANCE")


def _tempo_proposal(index, source, system, first_row, policy, engraving=None, control=None):
    control = source_control(source) if control is None else control
    nodes = [n for n in index.source_instances(control["control_id"])
             if "tempo" in _classes(n) and _visible(index, n)]
    if len(nodes) != 1 or index.ancestor(nodes[0], "system") is not system:
        raise ValueError("COMPACT_TEXT_SINGLE_INITIAL_TEMPO")
    tempo = nodes[0]
    measure = index.ancestor(tempo, "measure")
    measure_number=control['anchor']['measure_index']
    bar_selected = _bar_tempo_selected(engraving)
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    line_count = presentation_staff_lines(source, source['staves'][0]['staff_id'])
    if (measure is None or measure.get("data-n") != str(measure_number)
            or (measure_number not in first_row['measure_numbers'] if bar_selected
                else first_row['measure_numbers'][0] != measure_number)):
        raise ValueError("COMPACT_TEXT_INITIAL_TEMPO_MEASURE")
    first_staff = [n for n in measure if "staff" in _classes(n) and _visible(index, n)
                   and n.get("data-n") == "1"]
    if len(first_staff) != 1:
        raise ValueError("COMPACT_TEXT_INITIAL_STAFF")
    meters = [n for n in first_staff[0].iter() if "meterSig" in _classes(n) and _visible(index, n)]
    if len(meters) > 1:
        raise ValueError("COMPACT_TEXT_AMBIGUOUS_METER")
    native=None
    if _anchored_tempo_selected(engraving):
        from .tempo_curve import native_anchor
        native=native_anchor(index,control,source)
        anchor,kind=tempo,'native_time_anchor';target=_box(index,tempo)[0]
    elif bar_selected:
        target, kind, anchor = _bar_tempo_anchor(index, system, first_row, measure_number, line_count)
    elif meters:
        anchor, kind = meters[0], "initial_meter"
    else:
        events = [e for e in source["events"] if e["measure_index"] == measure_number
                  and e["display_staff_id"] == source["staves"][0]["staff_id"]
                  and e["onset"] == {"numerator": 0, "denominator": 1}]
        candidates = [n for e in events for n in index.source_instances(e["event_id"])
                      if _classes(n).intersection({"note", "chord", "rest", "mRest"}) and _visible(index, n)]
        if not candidates:
            raise ValueError("COMPACT_TEXT_INITIAL_MUSIC_ANCHOR")
        anchor, kind = min(candidates, key=lambda n: _box(index, n)[0]), "initial_music"
    box = _box(index, tempo)
    selector=(engraving or {}).get("page_layout",{}).get("tempo_presentation")
    if bar_selected:
        pass  # The complete visible carrier starts at the actual native boundary.
    elif selector is not None and selector["horizontal_anchor"]=="staff_start":
        target=_staff_start(index,first_staff[0],line_count);kind="staff_start";anchor=first_staff[0]
    else:target=_box(index,anchor)[0]
    dx = target - box[0]
    shifted = [box[0] + dx, box[1], box[2] + dx, box[3]]
    moving = {tempo} | {n for n in system.iter() if "harm" in _classes(n) and _visible(index, n)}
    if bar_selected:
        moving.update(n for n in system.iter() if "tempo" in _classes(n) and _visible(index, n))
    obstacles = _obstacles(index, system, moving)
    space = first_row["staff_space_px"]
    gap = policy.minimum_tempo_gap_per_mille * space / 1000
    harmony_limit = min(r["original_bbox_px"][1] + first_row["dy_px"] for r in first_row["harmonies"]) - gap - box[3]
    obstacle = _limiting_obstacle(shifted, obstacles,
                                  policy.obstacle_horizontal_padding_per_mille * space / 1000)
    music_limit = (obstacle["bbox_px"][1] - gap - box[3]) if obstacle else math.inf
    dy = min(harmony_limit, music_limit, policy.max_tempo_shift_spaces * space)
    if dy < -policy.max_tempo_shift_spaces * space - EPS:
        raise ValueError("COMPACT_TEXT_TEMPO_SHIFT_CAPACITY")
    transform = _translate(index, tempo, dx, dy)
    return {"control_id": control["control_id"], "native_svg_id": tempo.get("data-id"),
            **({'native_time_anchor':native} if native is not None else {}),
            "anchor_kind": kind, "anchor_svg_id": anchor.get("data-id") or anchor.get("id"),
            "original_bbox_px": box, "original_baselines_px": _baselines(index, tempo),
            "original_carrier_sha256": hashlib.sha256(ET.tostring(tempo, encoding="utf-8")).hexdigest(),
            "ordered_shapes": _shape_rows(index, tempo), **transform,
            "constraints": {"harmony_limit_dy_px": harmony_limit, "music_limit_dy_px": music_limit if math.isfinite(music_limit) else None,
                            "limiting_obstacle": obstacle, "gap_px": gap}}


def _eng_t1_system_positions(index, systems, rows, tempo, engraving, margin):
    """Preserve established ENG-T1 system positions, without applying its policy.

    This is a source/primitive-only position constraint calculated on the same
    prelayout SVG.  No old carrier transform or receipt is created or trusted.
    """
    nodes = [n for n in index.source_instances(tempo["control_id"])
             if "tempo" in _classes(n) and _visible(index, n)]
    if len(nodes) != 1:
        raise ValueError("COMPACT_TEXT_REFERENCE_TEMPO")
    box = _box(index, nodes[0])
    moved = [box[0] + tempo["dx_px"], box[1], box[2] + tempo["dx_px"], box[3]]
    own = {shape.shape_number for shape in index.descendant_shapes(nodes[0])}
    obstacles = [geometry_for_shape(index, shape)["bbox_xyxy"]
                 for shape in index.descendant_shapes(systems[0]) if shape.shape_number not in own]
    overlapping = [b for b in obstacles if b[0] < moved[2] and b[2] > moved[0]]
    if not overlapping:
        raise ValueError("COMPACT_TEXT_REFERENCE_OBSTACLE")
    old_dy = min(0., min(b[1] for b in overlapping)
                 - rows[0]["staff_space_px"] * .75 - box[3])
    bands = [_box(index, node) for node in systems]
    shifts = [max(0., margin - (box[1] + old_dy))]
    for ordinal in range(1, len(systems)):
        previous_gap = bands[ordinal][1] - bands[ordinal - 1][3]
        minimum = min(previous_gap, engraving["page_layout"]["system_gap_spaces"][0]
                      * rows[0]["staff_space_px"])
        shifts.append(max(0., bands[ordinal - 1][3] + shifts[-1] + minimum - bands[ordinal][1]))
    return shifts


def _capacity(index, systems, rows, tempo, engraving, *, preserve_actual_input=False, source=None,
              original_system_bounds=None, final_system_bounds=None):
    tempos=tempo if isinstance(tempo,list) else [tempo]
    tempo_by_id={r['control_id']:r for r in tempos}
    width, height = index.raster_size
    page = engraving["page_layout"]
    margin = page["margin_mm"] * height / (297 if page["page_format"] == "A4_portrait" else 420)
    for supplied_bounds in (original_system_bounds, final_system_bounds):
        if supplied_bounds is None:
            continue
        expected_ids = {system.get('data-id') for system in systems}
        if (type(supplied_bounds) is not dict or set(supplied_bounds) != expected_ids
                or any(type(box) is not list or len(box) != 4
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in box)
                    or box[0] > box[2] or box[1] > box[3] for box in supplied_bounds.values())):
            raise ValueError('COMPACT_TEXT_ORIGINAL_SYSTEM_BOUNDS')
    curve_bounds={}
    if source is not None and final_system_bounds is None:
        from .tempo_curve import capacity_bounds
        curve_bounds=capacity_bounds(index,source,engraving,rows,tempos)
    bounds = []
    for ordinal, system in enumerate(systems):
        if final_system_bounds is not None:
            bounds.append(final_system_bounds[system.get('data-id')])
            continue
        harmony_ids = {h["harmony_id"] for h in rows[ordinal]["harmonies"]}
        shifted = []
        for shape in index.descendant_shapes(system):
            if _curve_shape(index,shape):continue
            box = geometry_for_shape(index, shape)["bbox_xyxy"]
            cursor = shape.element
            dy = 0.
            while cursor is not None:
                if cursor.get("data-id") in harmony_ids and "harm" in _classes(cursor):
                    dy = rows[ordinal]["dy_px"]
                    break
                if cursor.get("data-id") in tempo_by_id and "tempo" in _classes(cursor):
                    placement=tempo_by_id[cursor.get('data-id')]
                    dy = placement["dy_px"]
                    box = [box[0] + placement["dx_px"], box[1], box[2] + placement["dx_px"], box[3]]
                    break
                cursor = index.parents.get(cursor)
            shifted.append([box[0], box[1] + dy, box[2], box[3] + dy])
        if not shifted:
            raise ValueError("COMPACT_TEXT_EMPTY_SYSTEM")
        shifted.extend(curve_bounds.get(system.get('data-id'),[]))
        bounds.append([min(b[0] for b in shifted), min(b[1] for b in shifted),
                       max(b[2] for b in shifted), max(b[3] for b in shifted)])
    # v1 retains its historical ENG-T1 floor. v2 preserves the actual input
    # positions until the final compact bounds require extra page capacity.
    preservation = ([0.] * len(systems) if preserve_actual_input or not tempos or page["text_lanes"]["policy_id"] == COMPACT_V2_POLICY
        else _eng_t1_system_positions(index, systems, rows, tempo, engraving, margin))
    from score_data_generator.notation.tab_presentation import compact_system_gap
    tab_gap = compact_system_gap(engraving, width)
    if tab_gap is not None:
        # Compact only the selected TAB policy. Every complete carrier has
        # already contributed to bounds; strings and glyph sizes stay fixed.
        preservation = [0.] * len(systems)
    capacity = [margin - bounds[0][1] if tab_gap is not None else max(0., margin - bounds[0][1])]
    shifts = [capacity[0] if tab_gap is not None else max(preservation[0], capacity[0])]
    for ordinal in range(1, len(systems)):
        # A selected earlier annotation stage can add real system ink before
        # reservation. Preserve its measured input gap, not a gap narrowed by
        # the newly added ink. Historical callers retain the same calculation.
        original = [(_box(index, system) if original_system_bounds is None
            else original_system_bounds[system.get('data-id')])
            for system in systems[ordinal - 1:ordinal + 1]]
        previous_gap = original[1][1] - original[0][3]
        minimum = min(previous_gap, page["system_gap_spaces"][0] * rows[ordinal]["staff_space_px"])
        if source is not None and source.get('tablature',{}).get('harmony_chart') is not None:
            # The selected chart adds real ink to each system before this
            # shared reservation. Never preserve a now-negative input gap.
            minimum = page['system_gap_spaces'][0] * rows[ordinal]['staff_space_px']
        if tab_gap is not None:
            minimum = tab_gap
        needed = bounds[ordinal - 1][3] + shifts[-1] + minimum - bounds[ordinal][1]
        capacity.append(needed if tab_gap is not None else max(0., needed))
        shifts.append(capacity[-1] if tab_gap is not None else max(preservation[ordinal], capacity[-1]))
    if any(b[0] < -EPS or b[2] > width + EPS or b[3] + shift > height - margin + EPS
           for b, shift in zip(bounds, shifts)):
        if 'fit_policy' in page or 'document_context' in page:
            from .layout_capacity import PageCapacityRejected
            raise PageCapacityRejected()
        raise ValueError("COMPACT_TEXT_PAGE_CAPACITY")
    return [_translate(index, node, 0., shift) |
            {"native_system_id": node.get("data-id"),
             "compact_capacity_min_dy_px": needed,
             "system_position_preservation_dy_px": baseline,
             "system_shift_reason": ("COMPACT_TAB_ACTUAL_ENVELOPES" if tab_gap is not None
                                     else "PRESERVE_ENG_T1_SYSTEM_POSITION" if baseline > needed + EPS
                                     else "COMPACT_PAGE_CAPACITY_REQUIRED" if needed > EPS else "NO_SHIFT")}
            for node, shift, baseline, needed in zip(systems, shifts, preservation, capacity)]


def _curve_serialization_namespace(source):
    # The selected curve's temporary SVG indexing can load svgpathtools, whose
    # import registers an SVG prefix globally. Retain the native finalizer's
    # existing default-namespace byte meaning for these historical hash fields.
    # All unselected/v1 paths keep their current serialization behavior.
    policy=source.get('tempo_timeline')
    if type(policy) is dict and policy.get('policy_id') in {'anchored-tempo-curve-v1','anchored-tempo-curve-v2'}:
        ET.register_namespace('', 'http://www.w3.org/2000/svg')
        ET.register_namespace('xlink', 'http://www.w3.org/1999/xlink')


def _proposal(index, source, engraving):
    _curve_serialization_namespace(source)
    policy = CompactTextLanes.from_mapping(engraving["page_layout"]["text_lanes"])
    source_control(source, policy_id=policy.policy_id)
    if index.root.get(OLD_RECEIPT) is not None:
        raise ValueError("COMPACT_TEXT_OLD_RECEIPT_CONFLICT")
    systems = _systems(index, engraving, source=source)
    rows = []
    for ordinal, (system, layout) in enumerate(zip(systems, _layouts(index,engraving,source=source)), 1):
        row = _row_proposal(index, system, layout | {"native_system_number": ordinal}, source, policy)
        rows.append(row)
    from score_data_generator.notation.text_lanes import source_controls
    from score_data_generator.notation.document_presentation import binding
    controls=_controls(index,source,engraving,policy_id=policy.policy_id)
    if len(controls)>1:binding(source,engraving)
    tempos=[]
    bar_selected = _bar_tempo_selected(engraving)
    for control in controls:
        positions=[i for i,row in enumerate(rows) if (control['anchor']['measure_index'] in row['measure_numbers']
            if bar_selected else row['measure_numbers'][0]==control['anchor']['measure_index'])]
        if len(positions)!=1:raise ValueError('TEMPO_PRESENTATION_ACTUAL_SYSTEM_START_REQUIRED')
        i=positions[0]
        row=_tempo_proposal(index,source,systems[i],rows[i],policy,engraving=engraving,control=control)
        if len(controls)>1 or 'document_context' in engraving['page_layout']:
            row.update(measure_index=control['anchor']['measure_index'],native_system_number=i+1)
        tempos.append(row)
    if bar_selected:
        limits = _tempo_collision_limits(tempos, [r['staff_space_px'] for r in rows],
            max_shift_spaces=policy.max_tempo_shift_spaces)
        for placement, limit in zip(tempos, limits, strict=True):
            node = next(n for n in index.source_instances(placement['control_id']) if "tempo" in _classes(n))
            placement.update(_translate(index, node, placement['dx_px'], limit['dy_px']))
            placement['constraints'].update({key: value for key, value in limit.items() if key != 'dy_px'})
    tempo=tempos[0] if tempos else None
    shifts = _capacity(index, systems, rows, tempos if len(tempos)!=1 else tempo, engraving,source=source)
    return {"policy": policy.as_mapping(), "source_sha256": canonical_sha256(source),
            "engraving_sha256": canonical_sha256(engraving), "rows": rows,
            "tempo": tempo, "systems": shifts,
            **({'tempos':tempos} if len(tempos)!=1 else {}),
            "geometry_scope": "ACTUAL_PRIMITIVE_CONSERVATIVE_ENVELOPES_NOT_VISIBLE_INK",
            **({"system_position_policy": ACTUAL_INPUT_CAPACITY}
               if policy.policy_id == COMPACT_V2_POLICY else {})}


def _apply(index, receipt):
    for row in receipt["rows"]:
        for harmony in row["harmonies"]:
            nodes = [n for n in index.source_instances(harmony["harmony_id"]) if "harm" in _classes(n)]
            if len(nodes) != 1:
                raise ValueError("COMPACT_TEXT_APPLY_HARMONY")
            node = nodes[0]
            node.set("transform", _transform(_translate(index, node, 0., row["dy_px"])))
    for placement in receipt.get('tempos',[receipt['tempo']]):
        tempo = [n for n in index.source_instances(placement["control_id"]) if "tempo" in _classes(n)]
        if len(tempo) != 1:
            raise ValueError("COMPACT_TEXT_APPLY_TEMPO")
        tempo[0].set("transform", _transform(placement))
    systems = [n for n in index.elements if "system" in _classes(n) and _visible(index, n)]
    for node, row in zip(systems, receipt["systems"]):
        if row["dy_px"]:
            node.set("transform", _transform(row))
    index.root.set(RECEIPT, json.dumps(receipt, sort_keys=True, separators=(",", ":")))


def _assert_final_safety(index, receipt, engraving, source):
    policy = CompactTextLanes.from_mapping(receipt["policy"])
    systems = _systems(index, engraving, source=source)
    margin = engraving["page_layout"]["margin_mm"] * index.raster_size[1] / (
        297 if engraving["page_layout"]["page_format"] == "A4_portrait" else 420)
    width, height = index.raster_size
    for system, row in zip(systems, receipt["rows"]):
        _, staff_top, space = _staff_metrics(index, system, row["measure_numbers"][0],
            source=source, measure_numbers=row["measure_numbers"])
        if abs(space - row["staff_space_px"]) > 1e-5:
            raise ValueError("COMPACT_TEXT_FINAL_STAFF_SPACING")
        harmonies = []
        moving = set()
        for harmony in row["harmonies"]:
            nodes = [n for n in index.source_instances(harmony["harmony_id"])
                     if "harm" in _classes(n) and _visible(index, n)]
            if len(nodes) != 1 or index.ancestor(nodes[0], "system") is not system:
                raise ValueError("COMPACT_TEXT_FINAL_HARMONY_OWNER")
            harmonies.append(_box(index, nodes[0]))
            moving.add(nodes[0])
        placements=[t for t in receipt.get('tempos',[receipt['tempo']])
            if t.get('native_system_number',1)==row['native_system_number']]
        bar_selected = _bar_tempo_selected(engraving)
        if len(placements)>1 and not bar_selected:raise ValueError('COMPACT_TEXT_FINAL_TEMPO_OWNER')
        tempo_nodes = []
        for placement in placements:
            matches = [n for n in index.source_instances(placement["control_id"])
                if "tempo" in _classes(n) and _visible(index, n)]
            if len(matches) != 1 or index.ancestor(matches[0],'system') is not system:
                raise ValueError("COMPACT_TEXT_FINAL_TEMPO_OWNER")
            tempo_nodes.extend(matches)
            moving.add(matches[0])
        obstacles = _obstacles(index, system, moving)
        for box in harmonies:
            if box[3] > staff_top - policy.nominal_staff_gap_per_mille * space / 1000 + 1e-5:
                raise ValueError("COMPACT_TEXT_FINAL_STAFF_CLEARANCE")
            nearest = _limiting_obstacle(box, obstacles,
                policy.obstacle_horizontal_padding_per_mille * space / 1000)
            if (nearest is not None and box[3] > nearest["bbox_px"][1]
                    - policy.minimum_music_gap_per_mille * space / 1000 + 1e-5):
                raise ValueError("COMPACT_TEXT_FINAL_MUSIC_CLEARANCE")
        for tempo_node in tempo_nodes:
            tempo_box = _box(index, tempo_node)
            if tempo_box[3] > min(box[1] for box in harmonies) - policy.minimum_tempo_gap_per_mille * space / 1000 + 1e-5:
                raise ValueError("COMPACT_TEXT_FINAL_TEMPO_HARMONY_CLEARANCE")
            nearest = _limiting_obstacle(tempo_box, obstacles,
                policy.obstacle_horizontal_padding_per_mille * space / 1000)
            if (nearest is not None and tempo_box[3] > nearest["bbox_px"][1]
                    - policy.minimum_tempo_gap_per_mille * space / 1000 + 1e-5):
                raise ValueError("COMPACT_TEXT_FINAL_TEMPO_MUSIC_CLEARANCE")
        if bar_selected:
            _assert_tempo_pair_clearance([_box(index, node) for node in tempo_nodes], space)
        box = _box(index, system)
        if box[0] < -1e-5 or box[2] > width + 1e-5 or box[1] < margin - 1e-5 or box[3] > height - margin + 1e-5:
            raise ValueError("COMPACT_TEXT_FINAL_PAGE_CAPACITY")


def validate_compact_text_lanes(index, score, engraving):
    source = score.as_mapping() if hasattr(score, "as_mapping") else score
    if index.root.get('data-omr-tempo-curve') is not None:
        from .tempo_curve import stripped_curve_index
        index=stripped_curve_index(index)
    raw = index.root.get(RECEIPT)
    if raw is None or index.root.get(OLD_RECEIPT) is not None:
        raise ValueError("COMPACT_TEXT_RECEIPT_REQUIRED")
    try:
        receipt = json.loads(raw)
        restored = _index(ET.tostring(index.root), index.raster_size)
        restored.root.attrib.pop(RECEIPT)
        changes = []
        for row in receipt["rows"]:
            for harmony in row["harmonies"]:
                nodes = [n for n in restored.source_instances(harmony["harmony_id"])
                         if "harm" in _classes(n) and _visible(restored, n)]
                if len(nodes) != 1:
                    raise ValueError("COMPACT_TEXT_RECEIPT_HARMONY_MEMBERSHIP")
                matrix = PageFrames(restored.root_viewbox, restored.raster_size).svg_to_raster @ restored.matrices[nodes[0]]
                if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.d <= 0:
                    raise ValueError("COMPACT_TEXT_RECEIPT_HARMONY_AXIS")
                transform = {"original_transform": harmony["original_transform"], "local_dx": 0.,
                             "local_dy": row["dy_px"] / matrix.d}
                changes.append((nodes[0], harmony["original_transform"], _transform(transform)))
        for tempo_row in receipt.get('tempos',[receipt['tempo']]):
            tempo = [n for n in restored.source_instances(tempo_row["control_id"])
                     if "tempo" in _classes(n) and _visible(restored, n)]
            if len(tempo) != 1:
                raise ValueError("COMPACT_TEXT_RECEIPT_TEMPO")
            changes.append((tempo[0], tempo_row["original_transform"], _transform(tempo_row)))
        systems = [n for n in restored.elements if "system" in _classes(n) and _visible(restored, n)]
        if len(systems) != len(receipt["systems"]):
            raise ValueError("COMPACT_TEXT_RECEIPT_SYSTEMS")
        for node, row in zip(systems, receipt["systems"]):
            changes.append((node, row["original_transform"],
                            _transform(row) if row["dy_px"] else row["original_transform"]))
        for node, original, applied in changes:
            if node.get("transform") != applied:
                raise ValueError("COMPACT_TEXT_CARRIER_TRANSFORM")
            if original is None:
                node.attrib.pop("transform", None)
            else:
                node.set("transform", original)
        restored = _index(ET.tostring(restored.root), index.raster_size)
        actual = _proposal(restored, source, engraving)
        if canonical_sha256(receipt) != canonical_sha256(actual):
            # Historical primitive/carrier hashes bind ElementTree bytes. A
            # lazy SVG import can switch its global namespace spelling between
            # pages, although every expanded SVG name and primitive is intact.
            # Replay only the two known spellings, requiring the complete exact
            # receipt each time. Geometry, source, transforms and safety are
            # still checked below; no field is normalized away or ignored.
            for prefix in ("", "svg"):
                ET.register_namespace(prefix, "http://www.w3.org/2000/svg")
                ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
                actual = _proposal(restored, source, engraving)
                if canonical_sha256(receipt) == canonical_sha256(actual):
                    break
            else:
                raise ValueError("COMPACT_TEXT_RECEIPT_RECOMPUTATION")
        _apply(restored, actual)
        replayed = _index(ET.tostring(restored.root), index.raster_size)
        if len(replayed.shapes) != len(index.shapes):
            raise ValueError("COMPACT_TEXT_REPLAY_SHAPES")
        for a, b in zip(replayed.shapes, index.shapes):
            if (a.visible != b.visible or a.node_number != b.node_number or
                    (a.bbox is None) != (b.bbox is None) or
                    (a.bbox is not None and any(abs(x - y) > 1e-7 for x, y in zip(a.bbox, b.bbox))) or
                    ET.tostring(a.element, encoding="utf-8") != ET.tostring(b.element, encoding="utf-8")):
                raise ValueError("COMPACT_TEXT_REPLAY_GEOMETRY")
        _assert_final_safety(index, receipt, engraving, source)
        return receipt
    except (KeyError, TypeError, StopIteration, ValueError, OverflowError) as exc:
        raise ValueError("COMPACT_TEXT_INVALID_RECEIPT") from exc


def finalize_compact_text_lanes(payload, score, engraving, raster_size=None):
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        validate_compact_text_lanes(index, score, engraving)
        return payload
    source = score.as_mapping() if hasattr(score, "as_mapping") else score
    receipt = _proposal(index, source, engraving)
    _apply(index, receipt)
    final = ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
    validate_compact_text_lanes(_index(final, index.raster_size), score, engraving)
    return final
