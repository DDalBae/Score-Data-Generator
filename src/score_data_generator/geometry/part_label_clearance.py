"""Bounded actual-geometry clearance for opt-in instrument part labels.

Inputs are clean-page primitive records, not raster guesses or semantic names.
The same finite arithmetic can be replayed by a portable package consumer.
"""
from math import isfinite
from statistics import median

MIN_GAP_STAFF_SPACES = 0.25


def _box(row):
    geometry = row.get("geometry", {})
    if type(geometry) is not dict:
        raise ValueError("PART_LABEL_ACTUAL_GEOMETRY_REQUIRED")
    box = geometry.get("bbox_xyxy")
    if (geometry.get("frame") != "CLEAN_PX"
            or geometry.get("kind") not in {"conservative_envelope", "polyline", "polygon", "tight_bbox"}
            or type(box) is not list or len(box) != 4
            or any(type(value) not in (int, float) or not isfinite(value) for value in box)
            or box[0] >= box[2] or box[1] >= box[3]):
        raise ValueError("PART_LABEL_ACTUAL_GEOMETRY_REQUIRED")
    return box


def _y_overlap(a, b):
    return max(a[1], b[1]) < min(a[3], b[3])


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and _y_overlap(a, b)



SINGLE_LINE_UNIT_POLICY = "single-line-native-unit-with-measured-reference-v1"


def _require(condition, reason):
    if not condition:
        raise ValueError("PART_LABEL_" + reason)


def _points(value):
    _require(type(value) in (list, tuple) and len(value) >= 2
        and all(type(p) in (list, tuple) and len(p) == 2
            and all(type(v) in (int, float) and isfinite(v) for v in p) for p in value),
        "SINGLE_LINE_ACTUAL_CURVE")
    # Linear SVG extraction can retain the shared endpoint of consecutive
    # commands (M A L B produces A, A, B). Remove exact adjacent repeats only;
    # nonconsecutive repeats, reversals and nonhorizontal paths remain invalid.
    distinct = []
    for point in value:
        if not distinct or tuple(point) != tuple(distinct[-1]):
            distinct.append(point)
    value = distinct
    _require(len(value) >= 2, "SINGLE_LINE_ACTUAL_CURVE")
    _require(all(b[0] > a[0] for a, b in zip(value, value[1:]))
        and max(p[1] for p in value) - min(p[1] for p in value) <= 1e-7,
        "SINGLE_LINE_HORIZONTAL_CURVE")
    return value


def _surface_lines(surface, label, staff_id, count, objects):
    _require(type(surface) is dict and surface.get("page_id") == label.get("page_id")
        and surface.get("system_id") == label["system_id"]
        and surface.get("display_staff_id") == staff_id
        and type(surface.get("line_count")) is int and surface["line_count"] == count,
        "SINGLE_LINE_SURFACE_OWNER")
    curves = surface.get("ordered_line_curves_px")
    _require(type(curves) in (list, tuple) and len(curves) == count, "SINGLE_LINE_SURFACE_LINES")
    curves = sorted((_points(c) for c in curves), key=lambda c: c[0][1])
    owners, measures = surface.get("source_staff_group_ids"), surface.get("source_measure_ids")
    _require(type(owners) in (list, tuple) and type(measures) in (list, tuple)
        and len(owners) == len(measures) > 0
        and all(type(v) is str and v for v in (*owners, *measures))
        and len(set(owners)) == len(owners) and len(set(measures)) == len(measures),
        "SINGLE_LINE_SURFACE_INSTANCES")
    rows = [r for r in objects if r.get("class_key") == "staff_line"
        and r.get("system_id") == label["system_id"] and r.get("display_staff_id") == staff_id]
    _require(len(rows) == count * len(measures)
        and len({r.get("source_shape_number") for r in rows}) == len(rows),
        "SINGLE_LINE_PRIMITIVE_COUNT")
    for instance, measure in zip(owners, measures):
        members = [r for r in rows if r.get("measure_id") == measure]
        _require(len(members) == count and all(r.get("page_id") == label.get("page_id")
            and r.get("source_svg_id") == instance
            and r.get("native_obstacle_owner_id", instance) == instance for r in members),
            "SINGLE_LINE_PRIMITIVE_OWNER")
        actual = []
        for row in members:
            geometry = row.get("geometry", {})
            _require(geometry.get("kind") == "polyline" and geometry.get("frame") == "CLEAN_PX",
                "SINGLE_LINE_PRIMITIVE_FRAME")
            points = _points(geometry.get("points"))
            _box(row)
            actual.append(points)
        actual.sort(key=lambda p: p[0][1])
        _require(all(abs(points[0][1] - curve[0][1]) <= 1e-7
            and points[0][0] >= curve[0][0] - 1e-7
            and points[-1][0] <= curve[-1][0] + 1e-7
            for points, curve in zip(actual, curves)), "SINGLE_LINE_SURFACE_PRIMITIVE_BINDING")
    _require(all(abs(min(r["geometry"]["points"][0][0] for r in rows) - c[0][0]) <= 1e-7
        and abs(max(r["geometry"]["points"][-1][0] for r in rows) - c[-1][0]) <= 1e-7
        for c in curves), "SINGLE_LINE_SURFACE_EXTENT")
    return rows, curves


SINGLE_STAFF_PAGE_UNIT_POLICY = "single-line-native-unit-from-page-definition"


def _page_scale_context(page_size, raster_size):
    """The provider's definition coordinates are ten per declared page unit."""
    _require(type(page_size) in (tuple, list) and len(page_size) == 2
        and all(type(v) is int and v > 0 for v in page_size), "SINGLE_LINE_PAGE_DIMENSIONS")
    _require(type(raster_size) in (tuple, list) and len(raster_size) == 2
        and all(type(v) is int and v > 0 for v in raster_size), "SINGLE_LINE_PAGE_RASTER")
    width, height = (10 * n for n in page_size)
    sx, sy = raster_size[0] / width, raster_size[1] / height
    _require(abs(sx-sy) <= 1e-10, "SINGLE_LINE_ANISOTROPIC_PAGE")
    return [0, 0, width, height], [sx, 0., 0., sy]


def _isolated_staff_space(context, label, staff_id, objects):
    target = context["surface"]
    rows, _ = _surface_lines(target, label, staff_id, 1, objects)
    viewport, expected = _page_scale_context(context["page_size"], context["raster_size"])
    linear = context.get("native_to_clean_linear")
    _require(context.get("definition_viewbox") == viewport and type(linear) in (tuple, list)
        and len(linear) == 4 and all(type(v) in (int, float) and isfinite(v) for v in linear)
        and all(abs(a-b) <= 1e-10 for a,b in zip(linear,expected)),
        "SINGLE_LINE_PAGE_SCALE_BINDING")
    unit = 180 * expected[3]
    spacing = target.get("local_spacing_px")
    _require(target.get("spacing_status") == "NATIVE_DECLARED_UNIT"
        and type(spacing) in (list, tuple) and len(spacing) >= 2
        and all(type(p) in (list, tuple) and len(p) == 2
            and all(type(v) in (int,float) and isfinite(v) for v in p)
            and abs(p[1]-unit) <= 1e-7 for p in spacing), "SINGLE_LINE_DECLARED_SPACING_BINDING")
    return unit, {"policy_id": SINGLE_STAFF_PAGE_UNIT_POLICY, "frame": "CLEAN_PX",
        "target_surface_id": target["surface_id"],
        "target_source_staff_group_ids": list(target["source_staff_group_ids"]),
        "target_staff_line_shape_numbers": sorted(r["source_shape_number"] for r in rows),
        "definition_viewbox": viewport, "native_to_clean_linear": list(linear),
        "declared_native_unit": 9.0, "svg_user_units_per_staff_space": 180,
        "one_line_interline_spacing": "NOT_MEASURABLE_SINGLE_LINE",
        "unit_basis": "NATIVE_DECLARED_UNIT_WITH_VERIFIED_PAGE_DEFINITION"}


def _one_line_staff_space(context, label, staff_id, objects):
    _require(type(context) is dict, "SINGLE_LINE_UNIT_CONTEXT_REQUIRED")
    if context.get("policy_id") == SINGLE_STAFF_PAGE_UNIT_POLICY:
        return _isolated_staff_space(context, label, staff_id, objects)
    reference_id = context.get("reference_staff_id")
    _require(type(reference_id) is str and reference_id != staff_id, "SINGLE_LINE_REFERENCE_REQUIRED")
    target, reference = context.get("surface"), context.get("reference_surface")
    target_rows, _ = _surface_lines(target, label, staff_id, 1, objects)
    reference_rows, reference_curves = _surface_lines(reference, label, reference_id, 5, objects)
    _require(target.get("spacing_status") == "NATIVE_DECLARED_UNIT"
        and reference.get("spacing_status") == "MEASURED", "SINGLE_LINE_SPACING_PROVENANCE")
    linear = context.get("native_to_clean_linear")
    reference_linear = context.get("reference_native_to_clean_linear")
    _require(type(linear) in (list, tuple) and len(linear) == 4
        and type(reference_linear) in (list, tuple) and len(reference_linear) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in (*linear, *reference_linear))
        and all(abs(a-b) <= 1e-10 for a, b in zip(linear, reference_linear))
        and linear[0] > 0 and abs(linear[0]-linear[3]) <= 1e-10
        and abs(linear[1]) <= 1e-10 and abs(linear[2]) <= 1e-10,
        "SINGLE_LINE_NATIVE_SCALE_BINDING")
    gaps = [b[0][1] - a[0][1] for a, b in zip(reference_curves, reference_curves[1:])]
    _require(min(gaps) > 0 and max(gaps)-min(gaps) <= 1e-7, "SINGLE_LINE_REFERENCE_SPACING")
    staff_space = median(gaps)
    _require(abs(staff_space - 9.0 * 20 * linear[3]) <= 1e-7,
        "SINGLE_LINE_NATIVE_SCALE_BINDING")
    for surface in (target, reference):
        spacing = surface.get("local_spacing_px")
        _require(type(spacing) in (list, tuple) and len(spacing) >= 2
            and all(type(p) in (list, tuple) and len(p) == 2
                and all(type(v) in (int, float) and isfinite(v) for v in p)
                and abs(p[1]-staff_space) <= 1e-7 for p in spacing),
            "SINGLE_LINE_DECLARED_SPACING_BINDING")
    basis = {"policy_id": SINGLE_LINE_UNIT_POLICY, "frame": "CLEAN_PX",
        "target_surface_id": target["surface_id"], "reference_surface_id": reference["surface_id"],
        "reference_staff_id": reference_id,
        "target_source_staff_group_ids": list(target["source_staff_group_ids"]),
        "reference_source_staff_group_ids": list(reference["source_staff_group_ids"]),
        "reference_staff_line_shape_numbers": sorted(r["source_shape_number"] for r in reference_rows),
        "declared_native_unit": 9.0, "svg_user_units_per_staff_space": 180,
        "native_to_clean_linear": list(linear), "reference_native_to_clean_linear": list(reference_linear),
        "one_line_interline_spacing": "NOT_MEASURABLE_SINGLE_LINE",
        "unit_basis": "NATIVE_DECLARED_UNIT_WITH_SAME_TRANSFORM_MEASURED_REFERENCE"}
    return staff_space, basis


def single_line_native_context(index, label, staff_id, displayed_staves, *, page_size=None):
    """Actual native evidence only; no five-line gap borrowed across transforms."""
    from dataclasses import replace
    from .frames import PageFrames
    from .staff import extract_staff_surfaces
    staves = {s.number: s for s in displayed_staves}
    surfaces = []
    for row in extract_staff_surfaces(index, label["page_id"], native_unit=9.0,
            sample_step_staff_spaces=8, valid_tube_staff_spaces=8, visible_staves_only=True):
        number = int(row.display_staff_id.removeprefix("staff_"))
        if number in staves and row.system_id == label["system_id"]:
            _require(row.line_count == staves[number].line_count, "SINGLE_LINE_TYPED_STAFF")
            surfaces.append(replace(row, display_staff_id=staves[number].staff_id).as_mapping())
    targets = [s for s in surfaces if s["display_staff_id"] == staff_id and s["line_count"] == 1]
    _require(len(targets) == 1, "SINGLE_LINE_SURFACE_OWNER")
    nodes = {n.get("data-id", n.get("id", "")): n for n in index.elements
        if n.get("class") == "staff" and not index.hidden[n]}
    page = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    def linear(surface):
        matrices = []
        for identity in surface["source_staff_group_ids"]:
            _require(identity in nodes, "SINGLE_LINE_NATIVE_STAFF_INSTANCE")
            m = page @ index.matrices[nodes[identity]]
            matrices.append([m.a, m.b, m.c, m.d])
        _require(bool(matrices) and all(all(abs(a-b) <= 1e-10 for a,b in zip(m,matrices[0]))
            for m in matrices), "SINGLE_LINE_NATIVE_SCALE_BINDING")
        return matrices[0]
    target = targets[0]
    target_linear = linear(target)
    for reference in surfaces:
        if reference["line_count"] != 5:
            continue
        reference_linear = linear(reference)
        if all(abs(a-b) <= 1e-10 for a,b in zip(target_linear,reference_linear)):
            return {"surface": target, "reference_surface": reference,
                "reference_staff_id": reference["display_staff_id"],
                "native_to_clean_linear": target_linear,
                "reference_native_to_clean_linear": reference_linear}
    if len(staves) == len(surfaces) == 1 and page_size is not None:
        from .affine import numbers
        viewport, expected = _page_scale_context(page_size, index.raster_size)
        definitions = {index.ancestor(nodes[k], "definition-scale") for k in target["source_staff_group_ids"]}
        _require(len(definitions) == 1 and None not in definitions, "SINGLE_LINE_PAGE_DEFINITION")
        definition = next(iter(definitions))
        actual = list(numbers(definition.get("viewBox", "")))
        matrix = page @ index.matrices[definition]
        _require(actual == viewport and all(abs(a-b) <= 1e-10 for a,b in
            zip([matrix.a,matrix.b,matrix.c,matrix.d],expected))
            and all(abs(a-b) <= 1e-10 for a,b in zip(target_linear,expected)),
            "SINGLE_LINE_PAGE_SCALE_BINDING")
        return {"policy_id": SINGLE_STAFF_PAGE_UNIT_POLICY, "surface": target,
            "page_size": list(page_size), "raster_size": list(index.raster_size),
            "definition_viewbox": actual, "native_to_clean_linear": target_linear}
    raise ValueError("PART_LABEL_SINGLE_LINE_SAME_TRANSFORM_REFERENCE_REQUIRED")

def measure_part_label_clearance(label, first_staff_id, objects, text_regions, *, line_count=5, single_line_context=None):
    """Measure one outlined label against its actual first staff and neighbors."""
    label_box = _box(label)
    system = label["system_id"]
    staff_lines = [row for row in objects if row.get("system_id") == system
        and row.get("display_staff_id") == first_staff_id and row.get("class_key") == "staff_line"]
    measure_numbers = [row["measure_number"] for row in staff_lines if type(row.get("measure_number")) is int]
    if not measure_numbers:
        raise ValueError("PART_LABEL_FIRST_STAFF_LINES_REQUIRED")
    first_measure = min(measure_numbers)
    lines = [row for row in staff_lines if row.get("measure_number") == first_measure]
    if (line_count not in (1, 5, 6) or type(line_count) is not int
            or len({row["source_shape_number"] for row in lines}) != len(lines)
            or (line_count in (1, 5) and len(lines) != line_count)):
        raise ValueError("PART_LABEL_FIRST_STAFF_LINES_REQUIRED")
    line_boxes = [_box(row) for row in lines]
    centers = sorted((box[1] + box[3]) / 2 for box in line_boxes)
    if line_count == 6:
        # TAB strings are split around fret digits. Keep every primitive in
        # the barrier and receipt, but measure spacing between string axes.
        centers = sorted({round(center, 6) for center in centers})
    if line_count == 1:
        staff_space, staff_space_basis = _one_line_staff_space(
            single_line_context, label, first_staff_id, objects)
    else:
        gaps = [b - a for a, b in zip(centers, centers[1:])]
        if len(gaps) != line_count - 1 or min(gaps) <= 0:
            raise ValueError("PART_LABEL_LOCAL_STAFF_SPACE_REQUIRED")
        staff_space = median(gaps)
    first_staff_box = [min(box[0] for box in line_boxes), min(box[1] for box in line_boxes),
        max(box[2] for box in line_boxes), max(box[3] for box in line_boxes)]
    barriers = [{"kind": "first_staff_start", "source_shape_numbers": sorted(row["source_shape_number"] for row in lines),
        "bbox_xyxy": first_staff_box}]
    barriers.extend({"kind": "group_symbol", "source_shape_numbers": [row["source_shape_number"]],
        "bbox_xyxy": _box(row)} for row in objects if row.get("system_id") == system
        and row.get("class_key") in {"system_bracket", "system_brace"})
    overlapping_barriers = [row for row in barriers if _y_overlap(label_box, row["bbox_xyxy"])]
    if not overlapping_barriers:
        raise ValueError("PART_LABEL_Y_OVERLAPPING_ANCHOR_REQUIRED")
    nearest = min(overlapping_barriers, key=lambda row: row["bbox_xyxy"][0] - label_box[2])
    measured_gap = nearest["bbox_xyxy"][0] - label_box[2]
    collisions = sorted(row["source_shape_number"] for row in objects
        if row.get("system_id") == system
        and row.get("class_key") not in {"staff_line", "system_bracket", "system_brace", "system_connector", "barline"}
        and _overlap(label_box, _box(row)))
    text_collisions = sorted(row["region_id"] for row in text_regions
        if row.get("system_id") == system and row.get("region_id") != label.get("text_region_id")
        and _overlap(label_box, _box(row)))
    threshold = MIN_GAP_STAFF_SPACES * staff_space
    return {"schema_version": "omr_part_label_clearance_v1", "frame": "CLEAN_PX",
        "scope": "conservative_actual_primitive_envelopes",
        "label_bbox_xyxy": label_box, "first_staff_id": first_staff_id,
        "first_measure_number": first_measure, "staff_line_shape_numbers": sorted(row["source_shape_number"] for row in lines),
        "local_staff_space_px": staff_space, "required_gap_staff_spaces": MIN_GAP_STAFF_SPACES,
        "required_gap_px": threshold, "measured_gap_px": measured_gap,
        "nearest_obstacle": nearest, "colliding_shape_numbers": collisions,
        "colliding_text_region_ids": text_collisions,
        **({"staff_space_basis": staff_space_basis} if line_count == 1 else {}),
        "status": "PASSED" if measured_gap >= threshold and not collisions and not text_collisions else "REJECTED"}
