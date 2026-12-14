"""Package-only replay of the opt-in compact tempo and harmony layout.

The SVG receipt describes a proposed placement.  Acceptance is calculated
from independently extracted final primitive inventory, staff truth and
source ownership.  Primitive boxes are conservative, not exact visible ink.
"""
from __future__ import annotations

from math import isfinite
from statistics import median
import re

from score_data_generator.notation.text_lanes import (
    ACTUAL_INPUT_CAPACITY, COMPACT_V2_POLICY, CompactTextLanes, source_control)

from .contract import canonical_digest, require

EPS = 1e-5
SCOPE = "ACTUAL_PRIMITIVE_CONSERVATIVE_ENVELOPES_NOT_VISIBLE_INK"


def _number(value):
    require(type(value) in (int, float) and isfinite(value), "COMPACT_TEXT_FINITE_NUMBER")
    return value


def _box(value):
    require(type(value) in (list, tuple) and len(value) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in value)
        and value[0] <= value[2] and value[1] <= value[3], "COMPACT_TEXT_FINITE_BOX")
    return list(value)


def _same(a, b, tolerance=EPS):
    require(type(a) in (list, tuple) and type(b) in (list, tuple)
        and len(a) == len(b) and all(type(v) in (int, float) and isfinite(v)
        for v in (*a, *b)), "COMPACT_TEXT_COMPARABLE_NUMBERS")
    return all(abs(x-y) <= tolerance for x, y in zip(a, b))


def _near(a, b):
    require(abs(_number(a)-_number(b)) <= EPS, "COMPACT_TEXT_RECOMPUTED_VALUE")


def _union(boxes):
    rows = [_box(value) for value in boxes]
    require(bool(rows), "COMPACT_TEXT_EMPTY_ACTUAL_SHAPES")
    return [min(b[0] for b in rows), min(b[1] for b in rows),
            max(b[2] for b in rows), max(b[3] for b in rows)]


def _translate(box, dx, dy):
    a = _box(box)
    return [a[0]+dx, a[1]+dy, a[2]+dx, a[3]+dy]


def _geometry(row):
    geometry = row["geometry"]
    require(geometry["frame"] == "CLEAN_PX", "COMPACT_TEXT_CLEAN_FRAME")
    return _box(geometry["bbox_xyxy"])


def _shape_inventory(visual,source=None):
    """Bind every outlined glyph to exactly one actual text region."""
    regions = {r["region_id"]: r for r in visual["text_regions"]}
    require(len(regions) == len(visual["text_regions"]), "COMPACT_TEXT_REGION_IDS")
    curve_ids={r['transition_id'] for r in source['tempo_timeline']['ramps']} if source is not None and source.get('tempo_timeline',{}).get('policy_id') in {'anchored-tempo-curve-v1','anchored-tempo-curve-v2'} else set()
    curve_regions={key for key,row in regions.items() if row.get('source_svg_id') in curve_ids}
    regions={key:row for key,row in regions.items() if key not in curve_regions}
    expected = {}
    for region in regions.values():
        if region["font_source"] != "verified_bundle_Liberation_css":
            continue
        for number in region["source_shape_numbers"]:
            require(number not in expected, "COMPACT_TEXT_OUTLINE_DUPLICATE")
            expected[number] = region
    outlined = visual.get("compact_text_lane_shapes")
    if type(outlined) is list:outlined=[row for row in outlined if row.get('region_id') not in curve_regions]
    require(type(outlined) is list and len(outlined) == len(expected), "COMPACT_TEXT_OUTLINE_COMPLETENESS")
    found = {}
    for row in outlined:
        require(type(row) is dict and set(row) == {"source_shape_number", "source_node_number",
            "region_id", "role", "source_svg_id", "native_obstacle_owner_id",
            "system_id", "display_staff_id", "primitive_sha256", "geometry"}, "COMPACT_TEXT_OUTLINE_FIELDS")
        number = row["source_shape_number"]
        require(type(number) is int and number in expected and number not in found
            and type(row["source_node_number"]) is int, "COMPACT_TEXT_OUTLINE_NUMBERS")
        region = expected[number]
        require(row["region_id"] == region["region_id"] and row["role"] == region["role"]
            and row["source_svg_id"] == region.get("source_svg_id")
            and row["system_id"] == region["system_id"]
            and row["display_staff_id"] == region["display_staff_id"]
            and row["native_obstacle_owner_id"] is not None, "COMPACT_TEXT_OUTLINE_OWNER")
        if region["role"] in {"harmony_symbol", "tempo_instruction"}:
            require(type(region.get("source_svg_id")) is str and region["source_svg_id"]
                and row["native_obstacle_owner_id"] == region["source_svg_id"],
                "COMPACT_TEXT_MOVING_OUTLINE_OWNER")
        match = re.fullmatch(r"text_(\d+)", region["region_id"])
        require(match is not None and int(match.group(1)) < row["source_node_number"],
            "COMPACT_TEXT_OUTLINE_NODE_ORDER")
        require(type(row["primitive_sha256"]) is str
            and re.fullmatch("[a-f0-9]{64}", row["primitive_sha256"]), "COMPACT_TEXT_PRIMITIVE_DIGEST")
        _geometry(row)
        found[number] = row
    require(set(found) == set(expected), "COMPACT_TEXT_OUTLINE_COMPLETENESS")
    for region in regions.values():
        if region["font_source"] != "verified_bundle_Liberation_css":
            continue
        members = [found[number] for number in region["source_shape_numbers"]]
        require(_same(_union(_geometry(member) for member in members), _geometry(region))
            and len({member["native_obstacle_owner_id"] for member in members}) == 1,
            "COMPACT_TEXT_OUTLINE_REGION_GEOMETRY")
    objects = {}
    for row in visual["objects"]:
        number = row["source_shape_number"]
        require(number not in objects and number not in found
            and type(row.get("source_node_number")) is int
            and type(row.get("source_parent_class")) is str
            and type(row.get("native_obstacle_owner_id")) is str
            and type(row.get("primitive_sha256")) is str
            and re.fullmatch("[a-f0-9]{64}", row["primitive_sha256"]),
            "COMPACT_TEXT_OBJECT_INVENTORY")
        _geometry(row)
        objects[number] = row
    return {**objects, **found}, objects, found, regions


def _staff_metrics(staff, row, system_id, system_dy, source=None):
    surfaces = [s for s in staff["surfaces"] if s["system_id"] == system_id
                and s["display_staff_id"] == row["display_staff_id"]]
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    count = presentation_staff_lines(source, row['display_staff_id'])
    require(len(surfaces) == 1 and surfaces[0]["line_count"] == count,
        "COMPACT_TEXT_ACTUAL_STAFF")
    surface = surfaces[0]
    curves = surface["ordered_line_curves_px"]
    require(len(curves) == count and all(len(line) >= 2 for line in curves), "COMPACT_TEXT_STAFF_LINES")
    first = [_number(p[1]) for p in curves[0]]
    require(max(first)-min(first) <= EPS, "COMPACT_TEXT_HORIZONTAL_STAFF")
    spacing = median(_number(pair[1]) for pair in surface["local_spacing_px"])
    require(spacing > 0, "COMPACT_TEXT_STAFF_SPACING")
    _near(row["staff_top_px"], first[0]-system_dy)
    _near(row["staff_space_px"], spacing)
    return spacing, first[0]


def _tempo_rows(receipt):
    return receipt.get("tempos", [receipt["tempo"]])


def _carriers(visual, receipt, systems, source, shapes, *, local=None):
    actual = visual.get("compact_text_lane_carriers")
    require(type(actual) is list, "COMPACT_TEXT_ACTUAL_CARRIERS")
    by_key = {}
    for carrier in actual:
        require(type(carrier) is dict and set(carrier) == {"kind", "source_svg_id",
            "system_id", "source_node_number", "final_transform"}, "COMPACT_TEXT_CARRIER_FIELDS")
        key = (carrier["kind"], carrier["source_svg_id"])
        require(key not in by_key and type(carrier["source_node_number"]) is int,
            "COMPACT_TEXT_CARRIER_DUPLICATE")
        by_key[key] = carrier
    nodes = [carrier["source_node_number"] for carrier in actual]
    require(all(number > 0 for number in nodes) and len(set(nodes)) == len(nodes),
        "COMPACT_TEXT_CARRIER_NODE_UNIQUENESS")
    shape_nodes = {shape["source_node_number"] for shape in shapes.values()}
    require(not set(nodes).intersection(shape_nodes), "COMPACT_TEXT_CARRIER_SHAPE_NODE_DISJOINT")
    expected = {("system", system["native_system_id"]) for system in systems}
    expected |= {("harmony", h["harmony_id"]) for h in source["harmonies"] if h["display"]
        and (local is None or h['anchor']['measure_index'] in local)}
    expected.update(("tempo", tempo["control_id"]) for tempo in _tempo_rows(receipt))
    require(set(by_key) == expected, "COMPACT_TEXT_CARRIER_MEMBERSHIP")
    system_nodes = [by_key[("system", system["native_system_id"])]["source_node_number"]
        for system in systems]
    require(system_nodes == sorted(system_nodes), "COMPACT_TEXT_SYSTEM_NODE_ORDER")
    for ordinal, system in enumerate(systems):
        lower = system_nodes[ordinal]
        upper = system_nodes[ordinal+1] if ordinal+1 < len(system_nodes) else None
        descendants = [shape["source_node_number"] for shape in shapes.values()
            if shape["system_id"] == system["system_id"]]
        require(bool(descendants) and lower < min(descendants)
            and (upper is None or max(descendants) < upper),
            "COMPACT_TEXT_SYSTEM_DESCENDANT_NODE_ORDER")
    for row, system in zip(receipt["rows"], systems):
        lower = by_key[("system", system["native_system_id"])]["source_node_number"]
        for harmony in row["harmonies"]:
            node = by_key[("harmony", harmony["harmony_id"])]["source_node_number"]
            descendants = [r["node_number"] for r in harmony["ordered_shapes"]]
            descendants.extend(r["node_number"] for r in harmony["original_baselines_px"])
            require(lower < node < min(descendants), "COMPACT_TEXT_HARMONY_DESCENDANT_NODE_ORDER")
    for tempo in _tempo_rows(receipt):
        ordinal = tempo.get("native_system_number", 1) - 1
        tempo_node = by_key[("tempo", tempo["control_id"])]["source_node_number"]
        tempo_descendants = [r["node_number"] for r in tempo["ordered_shapes"]]
        tempo_descendants.extend(r["node_number"] for r in tempo["original_baselines_px"])
        require(system_nodes[ordinal] < tempo_node < min(tempo_descendants),
            "COMPACT_TEXT_TEMPO_DESCENDANT_NODE_ORDER")
    def transform(original, dx, dy, local_dx, local_dy):
        return (original + " " if original else "") + f"translate({local_dx:.12g},{local_dy:.12g})"
    for system, shift in zip(systems, receipt["systems"]):
        carrier = by_key[("system", system["native_system_id"])]
        final = transform(shift["original_transform"], shift["dx_px"], shift["dy_px"],
            shift["local_dx"], shift["local_dy"]) if shift["dy_px"] else shift["original_transform"]
        require(carrier["system_id"] == system["system_id"] and carrier["final_transform"] == final,
            "COMPACT_TEXT_SYSTEM_TRANSFORM")
    for row, system in zip(receipt["rows"], systems):
        for harmony in row["harmonies"]:
            carrier = by_key[("harmony", harmony["harmony_id"])]
            original = harmony["original_transform"]
            prefix = original + " " if original else ""
            final = carrier["final_transform"]
            require(carrier["system_id"] == system["system_id"]
                and type(final) is str and final.startswith(prefix), "COMPACT_TEXT_HARMONY_TRANSFORM")
            suffix = final[len(prefix):]
            match = re.fullmatch(r"translate\(0,([-+0-9.eE]+)\)", suffix)
            require(match is not None and isfinite(float(match.group(1)))
                and (abs(row["dy_px"]) <= EPS or float(match.group(1))*row["dy_px"] > 0),
                "COMPACT_TEXT_HARMONY_TRANSFORM")
    for tempo in _tempo_rows(receipt):
        ordinal = tempo.get("native_system_number", 1) - 1
        require(type(ordinal) is int and 0 <= ordinal < len(systems), "COMPACT_TEXT_TEMPO_SYSTEM")
        carrier = by_key[("tempo", tempo["control_id"])]
        require(carrier["system_id"] == systems[ordinal]["system_id"] and carrier["final_transform"] ==
            transform(tempo["original_transform"], tempo["dx_px"], tempo["dy_px"],
                tempo["local_dx"], tempo["local_dy"]), "COMPACT_TEXT_TEMPO_TRANSFORM")
    return by_key


def _obstacles(objects, outlined, regions, system_id, moving_numbers, system_dy):
    rows = []
    for number, row in objects.items():
        if (row["system_id"] != system_id or number in moving_numbers
                or row["class_key"] in {"staff_line", "system_connector"}):
            continue
        rows.append({"owner_id": row["native_obstacle_owner_id"],
            "owner_class": row["source_parent_class"], "shape_numbers": [number],
            "bbox_px": _translate(_geometry(row), 0, -system_dy)})
    for region in regions.values():
        if region["system_id"] != system_id or region["font_source"] != "verified_bundle_Liberation_css":
            continue
        members = [outlined[n] for n in region["source_shape_numbers"]]
        if any(member["source_shape_number"] in moving_numbers for member in members):
            require(all(member["source_shape_number"] in moving_numbers for member in members),
                "COMPACT_TEXT_PARTIAL_MOVING_REGION")
            continue
        rows.append({"owner_id": members[0]["native_obstacle_owner_id"],
            "owner_class": "omr-text-outline", "shape_numbers": [m["source_shape_number"] for m in members],
            "bbox_px": _translate(_geometry(region), 0, -system_dy)})
    return rows


def _limiter(box, obstacles, padding):
    hits = [row for row in obstacles if row["bbox_px"][0] < box[2] + padding
        and row["bbox_px"][2] > box[0] - padding]
    return min(hits, key=lambda row: (row["bbox_px"][1], row["shape_numbers"])) if hits else None


def _same_obstacle(claim, observed):
    if claim is None or observed is None:
        return claim is observed
    return (type(claim) is dict and set(claim) == {"owner_id", "owner_class", "shape_numbers", "bbox_px"}
        and all(claim[key] == observed[key] for key in ("owner_id", "owner_class", "shape_numbers"))
        and _same(_box(claim["bbox_px"]), observed["bbox_px"]))


def _ordered_shapes(carrier, shapes, dx, dy):
    listed = carrier["ordered_shapes"]
    require(type(listed) is list and listed and len({r["shape_number"] for r in listed}) == len(listed),
        "COMPACT_TEXT_CARRIER_SHAPES")
    for row in listed:
        number = row["shape_number"]
        require(number in shapes and row["node_number"] == shapes[number]["source_node_number"]
            and row["primitive_sha256"] == shapes[number]["primitive_sha256"]
            and _same(_translate(row["bbox_px"], dx, dy), _geometry(shapes[number])),
            "COMPACT_TEXT_RIGID_SHAPE")
    require(_same(_union(r["bbox_px"] for r in listed), carrier["original_bbox_px"]),
        "COMPACT_TEXT_ORIGINAL_ENVELOPE")
    return [r["shape_number"] for r in listed]


def _baseline(carrier, regions, dx, dy):
    originals = carrier["original_baselines_px"]
    matches = [r for r in regions.values() if r["region_id"] in {
        f"text_{original['node_number']:05d}" for original in originals}]
    require(len(matches) == len(originals), "COMPACT_TEXT_BASELINE_MEMBERSHIP")
    for original in originals:
        lines = [r for r in matches if r["region_id"] == f"text_{original['node_number']:05d}"]
        require(len(lines) == 1 and lines[0]["baseline"]["kind"] == "polyline",
            "COMPACT_TEXT_BASELINE_OWNER")
        baseline = lines[0]["baseline"]
        require(baseline.get("frame") == "CLEAN_PX", "COMPACT_TEXT_BASELINE_FRAME")
        points = baseline["points"]
        line = original["line_px"]
        require(type(points) is list and len(points) == 2
            and all(type(point) is list and len(point) == 2
                and all(type(value) in (int, float) and isfinite(value) for value in point)
                for point in points), "COMPACT_TEXT_BASELINE_POINTS")
        require(type(line) is list and len(line) == 4
            and all(type(value) in (int, float) and isfinite(value) for value in line)
            and _same(points[0], [line[0]+dx, line[1]+dy])
            and _same(points[1], [line[2]+dx, line[3]+dy]),
            "COMPACT_TEXT_RIGID_BASELINE")
        require(_same(_box(baseline["bbox_xyxy"]), [min(p[0] for p in points),
            min(p[1] for p in points), max(p[0] for p in points),
            max(p[1] for p in points)]), "COMPACT_TEXT_BASELINE_BBOX")
    return matches


def _system_capacity(visual, engraving, receipt, shapes):
    """Rebuild both capacity floors from every packaged final primitive.

    The producer calculates its ENG-T1 position floor on the prelayout SVG.
    Reverse the declared rigid displacements per primitive and recompute it
    here, together with the new compact page-capacity floor.  The receipt's
    convenience reason cannot substitute for this calculation.
    """
    systems, rows, shifts = (visual["compact_text_lane_systems"], receipt["rows"], receipt["systems"])
    harmony_dy = {r["shape_number"]: row["dy_px"] for row in rows
        for harmony in row["harmonies"] for r in harmony["ordered_shapes"]}
    tempo = receipt["tempo"]
    tempo_by_shape = {r["shape_number"]: carrier for carrier in _tempo_rows(receipt)
        for r in carrier["ordered_shapes"]}
    tempo_numbers = set(tempo_by_shape)
    width, height = visual["raster_size"]
    page = engraving["page_layout"]
    margin = page["margin_mm"]*height / (297 if page["page_format"] == "A4_portrait" else 420)
    originals, compact = [], []
    for system, shift in zip(systems, shifts):
        rows_original, rows_compact = [], []
        for number, shape in shapes.items():
            if shape["system_id"] != system["system_id"]:
                continue
            final = _geometry(shape)
            before_system = _translate(final, 0, -shift["dy_px"])
            rows_compact.append(before_system)
            if number in tempo_numbers:
                carrier = tempo_by_shape[number]
                original = _translate(before_system, -carrier["dx_px"], -carrier["dy_px"])
            else:
                original = _translate(before_system, 0, -harmony_dy.get(number, 0))
            rows_original.append(original)
        originals.append(_union(rows_original))
        # The selected curve stage is validated independently. Its actual final
        # primitives/labels also reserve common page capacity before this shift.
        for curve in visual.get('tempo_curves',[]):
            for fragment in curve['fragments']:
                if fragment['system_id']!=system['system_id']:continue
                for item in [*fragment['primitives'],*fragment['labels']]:
                    rows_compact.append(_translate(item['geometry']['bbox_xyxy'],0,-shift['dy_px']))
        compact.append(_union(rows_compact))
    from score_data_generator.notation.tab_presentation import compact_system_gap
    tab_gap = compact_system_gap(engraving, width)
    actual_input = tab_gap is not None or page["text_lanes"]["policy_id"] == COMPACT_V2_POLICY or not _tempo_rows(receipt)
    if actual_input:
        preserved = [0.]
    else:
        moved_tempo = _translate(tempo["original_bbox_px"], tempo["dx_px"], 0)
        first_numbers = {n for n, shape in shapes.items() if shape["system_id"] == systems[0]["system_id"]}
        old_obstacles = []
        for number in first_numbers - tempo_numbers:
            shape = shapes[number]
            before_system = _translate(_geometry(shape), 0, -shifts[0]["dy_px"])
            old_obstacles.append(_translate(before_system, 0, -harmony_dy.get(number, 0)))
        overlapping = [b for b in old_obstacles if b[0] < moved_tempo[2] and b[2] > moved_tempo[0]]
        require(bool(overlapping), "COMPACT_TEXT_REFERENCE_OBSTACLE")
        old_dy = min(0., min(b[1] for b in overlapping)
            - rows[0]["staff_space_px"]*.75 - tempo["original_bbox_px"][3])
        preserved = [max(0., margin - (tempo["original_bbox_px"][1]+old_dy))]
    capacity = [margin-compact[0][1] if tab_gap is not None else max(0., margin-compact[0][1])]
    expected = [capacity[0] if tab_gap is not None else max(preserved[0], capacity[0])]
    for ordinal in range(1, len(systems)):
        original_gap = originals[ordinal][1]-originals[ordinal-1][3]
        preservation_gap = min(original_gap, page["system_gap_spaces"][0]*rows[0]["staff_space_px"])
        preserved.append(0. if actual_input else max(0., originals[ordinal-1][3]+preserved[-1]
            +preservation_gap-originals[ordinal][1]))
        compact_gap = min(original_gap, page["system_gap_spaces"][0]*rows[ordinal]["staff_space_px"])
        if tab_gap is not None:
            compact_gap = tab_gap
        needed = compact[ordinal-1][3]+expected[-1]+compact_gap-compact[ordinal][1]
        capacity.append(needed if tab_gap is not None else max(0., needed))
        expected.append(capacity[-1] if tab_gap is not None else max(preserved[-1], capacity[-1]))
    for ordinal, shift in enumerate(shifts):
        _near(shift["system_position_preservation_dy_px"], preserved[ordinal])
        _near(shift["compact_capacity_min_dy_px"], capacity[ordinal])
        _near(shift["dy_px"], expected[ordinal])
        reason = ("COMPACT_TAB_ACTUAL_ENVELOPES" if tab_gap is not None
            else "PRESERVE_ENG_T1_SYSTEM_POSITION" if preserved[ordinal] > capacity[ordinal]+1e-6
            else "COMPACT_PAGE_CAPACITY_REQUIRED" if capacity[ordinal] > 1e-6 else "NO_SHIFT")
        require(shift["system_shift_reason"] == reason, "COMPACT_TEXT_SYSTEM_REASON")
        require(compact[ordinal][0] >= -EPS and compact[ordinal][2] <= width+EPS
            and compact[ordinal][3]+expected[ordinal] <= height-margin+EPS,
            "COMPACT_TEXT_PAGE_CAPACITY")


def validate_compact_clean(source, engraving, visual, alignment, staff):
    policy = CompactTextLanes.from_mapping(engraving["page_layout"]["text_lanes"])
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    layouts = [s for s in engraving['systems'] if s['page_number']==visual['page_no']] if local is not None else engraving['systems']
    receipt = visual.get("text_lanes")
    require(type(receipt) is dict and receipt == alignment.get("text_lanes")
        and receipt.get("geometry_scope") == SCOPE
        and receipt.get("policy") == policy.as_mapping()
        and receipt.get("source_sha256") == canonical_digest(source)
        and receipt.get("engraving_sha256") == canonical_digest(engraving)
        and visual["coordinate_space"] == "CLEAN_PX" and (local is not None or visual["page_no"] == 1),
        "COMPACT_TEXT_RECEIPT_SOURCE_BINDING")
    tempo_policy = engraving["page_layout"].get("tempo_presentation", {}).get("policy_id")
    anchored=tempo_policy=='anchored-tempo-presentation-v1'
    bar = tempo_policy in {"bar-anchored-tempo-presentation-v1",'anchored-tempo-presentation-v1'}
    multi = tempo_policy in {"system-start-tempo-presentation-v1", "bar-anchored-tempo-presentation-v1",'anchored-tempo-presentation-v1'}
    if local is not None:
        from score_data_generator.notation.text_lanes import source_controls
        controls = [c for c in source_controls(source, policy_id=policy.policy_id) if c['anchor']['measure_index'] in local]
        require(len(_tempo_rows(receipt)) == len(controls)
            and receipt.get('tempo') == (_tempo_rows(receipt)[0] if controls else None), 'COMPACT_TEXT_TEMPO_LIST_BINDING')
        starts = {m: ordinal for ordinal, row in enumerate(layouts, 1)
            for m in (row['measure_numbers'] if bar else row['measure_numbers'][:1])}
        for control, tempo in zip(controls, _tempo_rows(receipt), strict=True):
            measure = control['anchor']['measure_index']
            require(measure in starts and tempo.get('measure_index') == measure
                and type(tempo.get('native_system_number')) is int
                and tempo['native_system_number'] == starts[measure]
                and tempo.get('control_id') == control['control_id'], 'COMPACT_TEXT_TEMPO_SYSTEM_START')
    elif multi:
        from score_data_generator.notation.tempo_timeline import validate_source
        require("tempo_timeline" in source, "COMPACT_TEXT_TEMPO_TIMELINE_SELECTION_REQUIRED")
        validate_source(source)
        controls = [c for c in source['time_controls'] if c['kind']=='tempo'] if anchored else source["time_controls"]
        require(type(receipt.get("tempos")) is list and len(receipt["tempos"]) == len(controls)
            and (1<=len(controls)<=8 if anchored else 2 <= len(controls) <= 3 if bar else len(controls) == 2)
            and receipt["tempo"] == receipt["tempos"][0], "COMPACT_TEXT_TEMPO_LIST_BINDING")
        starts = {m: ordinal for ordinal, row in enumerate(engraving["systems"], 1)
            for m in (row["measure_numbers"] if bar else row["measure_numbers"][:1])}
        for control, tempo in zip(controls, receipt["tempos"], strict=True):
            measure = control["anchor"]["measure_index"]
            require(measure in starts and tempo.get("measure_index") == measure
                and type(tempo.get("native_system_number")) is int
                and tempo["native_system_number"] == starts[measure]
                and tempo.get("control_id") == control["control_id"], "COMPACT_TEXT_TEMPO_SYSTEM_START")
    else:
        require("tempos" not in receipt, "COMPACT_TEXT_UNREQUESTED_TEMPO_LIST")
        controls = [source_control(source, policy_id=policy.policy_id)]
    if policy.policy_id == COMPACT_V2_POLICY:
        require(receipt.get("system_position_policy") == ACTUAL_INPUT_CAPACITY,
            "COMPACT_TEXT_SYSTEM_POSITION_POLICY")
    shapes, objects, outlined, regions = _shape_inventory(visual,source)
    systems = visual.get("compact_text_lane_systems")
    require(type(systems) is list and len(systems) == len(receipt["rows"])
        == len(receipt["systems"]) == len(layouts), "COMPACT_TEXT_SYSTEM_COUNT")
    for ordinal, (actual, planned, row, shift) in enumerate(zip(
            systems, layouts, receipt["rows"], receipt["systems"]), 1):
        require(actual == {"native_system_id": shift["native_system_id"],
            "native_system_number": ordinal,
            "system_id": f"{visual['page_id']}.system_{ordinal:03d}",
            "engraving_system_id": planned["system_id"]}
            and row["engraving_system_id"] == planned["system_id"]
            and row["native_system_id"] == actual["native_system_id"]
            and row["native_system_number"] == ordinal
            and row["measure_numbers"] == planned["measure_numbers"]
            and row["display_staff_id"] == source["staves"][0]["staff_id"]
            and row["staff_number"] == 1 and shift["dx_px"] == 0,
            "COMPACT_TEXT_SOURCE_SYSTEM")
        _number(shift["dy_px"])
        from score_data_generator.notation.tab_presentation import compact_system_gap
        if compact_system_gap(engraving, visual['raster_size'][0]) is not None:
            require(shift['system_shift_reason'] == 'COMPACT_TAB_ACTUAL_ENVELOPES',
                'COMPACT_TEXT_SYSTEM_CAPACITY')
        else:
            require(shift["dy_px"] >= max(shift["compact_capacity_min_dy_px"],
                shift["system_position_preservation_dy_px"])-EPS
                and shift["system_shift_reason"] in {"PRESERVE_ENG_T1_SYSTEM_POSITION",
                    "COMPACT_PAGE_CAPACITY_REQUIRED", "NO_SHIFT"},
                "COMPACT_TEXT_SYSTEM_CAPACITY")
    by_carrier = _carriers(visual, receipt, systems, source, shapes, local=local)
    moving = {r["shape_number"] for row in receipt["rows"] for h in row["harmonies"]
        for r in h["ordered_shapes"]}
    moving.update(r["shape_number"] for tempo in _tempo_rows(receipt) for r in tempo["ordered_shapes"])
    require(len(moving) == sum(len(h["ordered_shapes"]) for row in receipt["rows"]
        for h in row["harmonies"]) + sum(len(tempo["ordered_shapes"]) for tempo in _tempo_rows(receipt)),
        "COMPACT_TEXT_MOVING_SHAPE_UNIQUENESS")
    harmonic = {h["harmony_id"]: h for h in source["harmonies"] if h["display"]
        and (local is None or h['anchor']['measure_index'] in local)}
    actual_harmonies = {h["harmony_id"]: h for h in visual["harmonies"]}
    require(set(actual_harmonies) == set(harmonic), "COMPACT_TEXT_SOURCE_HARMONY_MEMBERSHIP")
    rows_out = []
    for row, system, shift in zip(receipt["rows"], systems, receipt["systems"]):
        system_id, system_dy = system["system_id"], shift["dy_px"]
        space, staff_top = _staff_metrics(staff, row, system_id, system_dy, source)
        targets = [h for h in harmonic.values() if h["anchor"]["measure_index"] in row["measure_numbers"]]
        targets.sort(key=lambda h: (h["anchor"]["measure_index"],
            h["anchor"]["onset"]["numerator"] / h["anchor"]["onset"]["denominator"], h["harmony_id"]))
        require([h["harmony_id"] for h in row["harmonies"]] == [h["harmony_id"] for h in targets]
            and bool(targets), "COMPACT_TEXT_SOURCE_HARMONY_ROW")
        baseline_y = []
        for h, expected in zip(row["harmonies"], targets):
            require(h["measure_index"] == expected["anchor"]["measure_index"]
                and h["onset"] == expected["anchor"]["onset"]
                and h["part_id"] == expected["anchor"]["part_id"]
                and h["display_staff_id"] == expected["anchor"]["staff_id"]
                and h["native_svg_id"] == h["harmony_id"], "COMPACT_TEXT_HARMONY_SOURCE_OWNER")
            numbers = _ordered_shapes(h, shapes, 0, row["dy_px"]+system_dy)
            fragment = actual_harmonies[h["harmony_id"]]["fragments"]
            require(len(fragment) == 1 and fragment[0]["system_id"] == system_id
                and fragment[0]["source_svg_id"] == h["harmony_id"]
                and fragment[0]["shape_numbers"] == numbers
                and _same(_geometry(fragment[0]), _union(_geometry(shapes[n]) for n in numbers)),
                "COMPACT_TEXT_HARMONY_FRAGMENT")
            baselines = _baseline(h, regions, 0, row["dy_px"]+system_dy)
            require(len(baselines) == 1 and baselines[0]["source_svg_id"] == h["harmony_id"]
                and baselines[0]["role"] == "harmony_symbol"
                and baselines[0]["source_shape_numbers"] == numbers,
                "COMPACT_TEXT_HARMONY_TEXT")
            baseline_y.append(h["original_baselines_px"][0]["line_px"][1])
        require(max(baseline_y)-min(baseline_y) <= max(EPS, space*.01),
            "COMPACT_TEXT_ONE_HARMONY_ROW")
        _near(row["original_baseline_px"], baseline_y[0])
        obstacles = _obstacles(objects, outlined, regions, system_id, moving, system_dy)
        staff_limit = row["staff_top_px"] - policy.nominal_staff_gap_per_mille*space/1000 - max(
            h["original_bbox_px"][3] for h in row["harmonies"])
        limit, limiting = staff_limit, None
        for h in row["harmonies"]:
            obstacle = _limiter(_box(h["original_bbox_px"]), obstacles,
                policy.obstacle_horizontal_padding_per_mille*space/1000)
            if obstacle is not None:
                candidate = obstacle["bbox_px"][1] - policy.minimum_music_gap_per_mille*space/1000 - h["original_bbox_px"][3]
                if candidate < limit:
                    limit, limiting = candidate, obstacle
        expected_dy = min(policy.max_harmony_shift_spaces*space, limit)
        require(expected_dy >= -policy.max_harmony_shift_spaces*space-EPS,
            "COMPACT_TEXT_HARMONY_SHIFT_CAPACITY")
        _near(row["dy_px"], expected_dy)
        constraints = row["constraints"]
        _near(constraints["staff_limit_dy_px"], staff_limit)
        _near(constraints["music_limit_dy_px"], limit)
        _near(constraints["nominal_gap_px"], policy.nominal_staff_gap_per_mille*space/1000)
        _near(constraints["music_gap_px"], policy.minimum_music_gap_per_mille*space/1000)
        require(_same_obstacle(constraints["limiting_obstacle"], limiting),
            "COMPACT_TEXT_HARMONY_LIMITER")
        rows_out.append((space, staff_top, obstacles))
    verified_tempos = []
    for control, tempo in zip(controls, _tempo_rows(receipt), strict=True):
        ordinal = tempo.get("native_system_number", 1) - 1
        measure_number = control["anchor"]["measure_index"]
        first, first_sys = receipt["rows"][ordinal], systems[ordinal]
        first_space, _, obstacles = rows_out[ordinal]
        require(tempo["control_id"] == control["control_id"]
            and tempo["native_svg_id"] == control["control_id"], "COMPACT_TEXT_TEMPO_SOURCE")
        numbers = _ordered_shapes(tempo, shapes, tempo["dx_px"], tempo["dy_px"]+receipt["systems"][ordinal]["dy_px"])
        actual_tempo = [t for t in visual["time_controls"] if t["control_id"] == control["control_id"]]
        require(len(actual_tempo) == 1 and len(actual_tempo[0]["fragments"]) == 1,
            "COMPACT_TEXT_TEMPO_FRAGMENT")
        fragment = actual_tempo[0]["fragments"][0]
        require(fragment["system_id"] == first_sys["system_id"]
            and fragment["shape_numbers"] == numbers
            and fragment["source_svg_id"] == control["control_id"]
            and _same(_geometry(fragment), _union(_geometry(shapes[n]) for n in numbers)),
            "COMPACT_TEXT_TEMPO_FRAGMENT")
        texts = _baseline(tempo, regions, tempo["dx_px"], tempo["dy_px"]+receipt["systems"][ordinal]["dy_px"])
        from score_data_generator.notation.document_presentation import tempo_projection
        projection=tempo_projection(control,engraving.get("page_layout",{}))
        expected_texts=projection["expected_texts"] if projection is not None else [control["text"],"= "+str(control["metronome_bpm"])]
        require(len(texts) == len(expected_texts) and all(t["source_svg_id"] == control["control_id"]
            and t["role"] == "tempo_instruction" for t in texts), "COMPACT_TEXT_TEMPO_TEXT")
        require([text["text"].strip() for text in texts] ==
            expected_texts,
            "COMPACT_TEXT_COMPLETE_TEMPO_TEXT")
        glyphs = [objects[n] for n in numbers if n in objects]
        expected_classes=([{2:"metronome_half_note",4:"metronome_quarter_note",8:"metronome_eighth_note"}[control["beat_unit"]]]
            + ["metronome_augmentation_dot"]*control["beat_dots"]) if projection is None or projection["metronome_printed"] else []
        if control.get("metric_relation") and (projection is None or projection["metronome_printed"]):
            from score_data_generator.notation.metronome import all_glyphs_for,GLYPH_CLASSES
            expected_classes=[GLYPH_CLASSES[cp] for cp in all_glyphs_for(control)]
        require([glyph["class_key"] for glyph in glyphs] == expected_classes
            and all(glyph["source_svg_id"] == glyph["native_obstacle_owner_id"]
                == control["control_id"] for glyph in glyphs),
            "COMPACT_TEXT_METRONOME_GLYPH")
        meter = [r for r in visual["notation_states"] if r["kind"] == "meterSig"
            and r["display_staff_id"] == control["anchor"]["staff_id"]
            and r["measure_number"] == measure_number and r["notation_measure_number"] == measure_number
            and not r["cautionary"] and r["system_id"] == first_sys["system_id"]]
        if anchored:
            from .tempo_curve_geometry import validate_point_anchor
            validate_point_anchor(source,control,actual_tempo[0],fragment)
            require(tempo['anchor_kind']=='native_time_anchor' and tempo['anchor_svg_id']==control['control_id']
                and tempo['dx_px']==0,'COMPACT_TEXT_NATIVE_TIME_ANCHOR')
            target=tempo['original_bbox_px'][0];anchors=None
        elif bar:
            from .document_presentation import bar_start
            target, owner = bar_start(visual,staff,control['anchor']['staff_id'],first_sys['system_id'],
                fragment['measure_id'],measure_number,source=source)
            require(tempo['anchor_svg_id']==owner and tempo['anchor_kind']==
                ('staff_start' if measure_number==first['measure_numbers'][0] else 'bar_start'),
                'COMPACT_TEXT_BAR_START_ANCHOR')
            anchors=None
        elif projection is not None and projection["policy"]["horizontal_anchor"]=="staff_start":
            from .document_presentation import staff_start,staff_anchor_id
            require(tempo["anchor_kind"]=="staff_start" and tempo["anchor_svg_id"]==staff_anchor_id(
                staff,control["anchor"]["staff_id"],first_sys["system_id"],fragment["measure_id"]),"COMPACT_TEXT_STAFF_START_ANCHOR")
            target=staff_start(staff,control["anchor"]["staff_id"],first_sys["system_id"],source=source)
            anchors=None
        elif meter:
            require(len(meter) == 1 and tempo["anchor_kind"] == "initial_meter"
                and tempo["anchor_svg_id"] == meter[0]["source_svg_id"],
                "COMPACT_TEXT_METER_ANCHOR")
            anchors = [o for o in objects.values() if o["source_svg_id"] == tempo["anchor_svg_id"]]
        else:
            ids = {e["event_id"] for e in source["events"] if e["measure_index"] == measure_number
                and e["display_staff_id"] == control["anchor"]["staff_id"]
                and e["onset"] == {"numerator": 0, "denominator": 1}}
            require(tempo["anchor_kind"] == "initial_music" and tempo["anchor_svg_id"] in ids,
                "COMPACT_TEXT_MUSIC_ANCHOR")
            anchors = [o for o in objects.values() if tempo["anchor_svg_id"] in o["semantic_event_ids"]]
        if anchors is not None:
            require(bool(anchors), "COMPACT_TEXT_ANCHOR_SHAPES")
            target=_union(_geometry(o) for o in anchors)[0]
        _near(tempo["original_bbox_px"][0]+tempo["dx_px"],target)
        shifted = _translate(tempo["original_bbox_px"], tempo["dx_px"], 0)
        gap = policy.minimum_tempo_gap_per_mille*first_space/1000
        harmony_limit = min(h["original_bbox_px"][1]+first["dy_px"] for h in first["harmonies"]) - gap - tempo["original_bbox_px"][3]
        obstacle = _limiter(shifted, obstacles, policy.obstacle_horizontal_padding_per_mille*first_space/1000)
        music_limit = obstacle["bbox_px"][1]-gap-tempo["original_bbox_px"][3] if obstacle else None
        limit = min(harmony_limit, music_limit if music_limit is not None else float("inf"),
            policy.max_tempo_shift_spaces*first_space)
        require(limit >= -policy.max_tempo_shift_spaces*first_space-EPS, "COMPACT_TEXT_TEMPO_SHIFT_CAPACITY")
        if bar:
            static_limit=limit;tempo_limit=None;limiting_tempo=None
            for previous,previous_ordinal in verified_tempos:
                if previous_ordinal != ordinal:
                    continue
                prior=_translate(previous['original_bbox_px'],previous['dx_px'],previous['dy_px'])
                if shifted[0] < prior[2]+gap and shifted[2] > prior[0]-gap:
                    candidate=prior[1]-gap-tempo['original_bbox_px'][3]
                    if tempo_limit is None or candidate < tempo_limit:
                        tempo_limit=candidate;limiting_tempo=previous['control_id']
            limit=min(static_limit,tempo_limit if tempo_limit is not None else float('inf'))
            _near(tempo['constraints']['static_limit_dy_px'],static_limit)
            claim=tempo['constraints']['tempo_limit_dy_px']
            require(claim is None if tempo_limit is None else type(claim) in (int,float)
                and abs(claim-tempo_limit)<=EPS,'COMPACT_TEXT_TEMPO_PAIR_LIMIT')
            require(tempo['constraints']['limiting_tempo_control_id']==limiting_tempo,
                'COMPACT_TEXT_TEMPO_PAIR_OWNER')
            require(limit >= -policy.max_tempo_shift_spaces*first_space-EPS,'COMPACT_TEXT_TEMPO_SHIFT_CAPACITY')
        _near(tempo["dy_px"], limit)
        _near(tempo["constraints"]["harmony_limit_dy_px"], harmony_limit)
        require(tempo["constraints"]["music_limit_dy_px"] is None if music_limit is None else
            abs(tempo["constraints"]["music_limit_dy_px"]-music_limit) <= EPS,
            "COMPACT_TEXT_TEMPO_MUSIC_LIMIT")
        _near(tempo["constraints"]["gap_px"], gap)
        require(_same_obstacle(tempo["constraints"]["limiting_obstacle"], obstacle),
            "COMPACT_TEXT_TEMPO_LIMITER")
        verified_tempos.append((tempo,ordinal))
    _system_capacity(visual, engraving, receipt, shapes)
    width, height = visual["raster_size"]
    margin = engraving["page_layout"]["margin_mm"]*height / (
        297 if engraving["page_layout"]["page_format"] == "A4_portrait" else 420)
    for system in systems:
        boxes = [_geometry(shape) for shape in shapes.values() if shape["system_id"] == system["system_id"]]
        bounds = _union(boxes)
        require(bounds[0] >= -EPS and bounds[2] <= width+EPS
            and bounds[1] >= margin-EPS and bounds[3] <= height-margin+EPS,
            "COMPACT_TEXT_PAGE_CAPACITY")
    return {"policy_id": policy.policy_id, "status": "PASSED",
        "control_id": controls[0]["control_id"] if controls else None, "measurement_frame": "CLEAN_PX",
        "observed_harmony_rows": len(receipt["rows"]), "observed_harmonies": len(harmonic),
        "observed_shapes": len(shapes), "exact_visible_ink": "NOT_COMPUTED",
        **({"control_ids": [c["control_id"] for c in controls]} if multi else {}),
        "recognition": "NOT_COMPUTED"}


def load_compact_text_lanes(dataset, row, render, semantic, visual, alignment,
                            transform, read_json, *, capture_map=None):
    clean = dataset.by_id[row["clean_parent_id"]]
    cv, cs = read_json(clean["roles"]["visual"]), read_json(clean["roles"]["staff_truth"])
    cv, cs = cv.get("visual_truth", cv), cs.get("staff_truth", cs)
    engraving = read_json(render["engraving"])
    result = validate_compact_clean(semantic, engraving, cv, alignment, cs)
    validate_compact_capture(cv, visual, transform["transform"] if transform is not None else None,
        capture_map=capture_map)
    return {**result, "clean_parent_id": row["clean_parent_id"], "capture_replay": transform is not None}


def validate_compact_capture(cv, visual, mapping, *, capture_map=None):
    """Replay complete primitive transport from one verified clean parent."""
    for key in ("text_lanes", "compact_text_lane_systems", "compact_text_lane_carriers"):
        require(visual.get(key) == cv[key], "COMPACT_TEXT_CAPTURE_SOURCE_METADATA")
    if mapping is not None:
        from .primitive_transport import PrimitiveTransport
        replay = PrimitiveTransport(mapping, page_map=capture_map, conservative_clean_bbox=True)
        for key, identity in (("objects", "visual_id"), ("text_regions", "region_id"),
                              ("compact_text_lane_shapes", "source_shape_number")):
            before = {r[identity]: r for r in cv[key]}
            after = {r[identity]: r for r in visual[key]}
            require(before.keys() == after.keys(), "COMPACT_TEXT_CAPTURE_MEMBERSHIP")
            for name, original in before.items():
                child = after[name]
                require(set(child) == set(original) | ({"clean_visibility"} if "visibility" in original else set()),
                    "COMPACT_TEXT_CAPTURE_FIELDS")
                require(all(child.get(k) == v for k, v in original.items()
                    if k not in {"geometry", "baseline", "visibility"}),
                    "COMPACT_TEXT_CAPTURE_OWNER")
                replay.validate(original["geometry"], child["geometry"], prefix="COMPACT_TEXT_CAPTURE")
                if "visibility" in original:
                    clipped = child["geometry"].get("clipping")
                    expected = ("OUTSIDE_PAGE" if clipped == "OUTSIDE_PAGE" else
                        "PARTIALLY_CLIPPED" if clipped == "CLIPPED" else original["visibility"])
                    require(child.get("clean_visibility") == original["visibility"]
                        and child.get("visibility") == expected, "COMPACT_TEXT_CAPTURE_VISIBILITY")
                if "baseline" in original and original["baseline"]["kind"] != "NOT_COMPUTED":
                    replay.validate(original["baseline"], child["baseline"], prefix="COMPACT_TEXT_BASELINE")
