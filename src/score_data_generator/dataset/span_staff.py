"""Portable source and printed-staff binding for endpoint-free gliss fragments."""
import math
from .contract import require
from .grouped_graph import _ratio, _geometry_projection

_POLICY = {"policy_id": "native-gliss-middle-source-staff-v1",
    "correction": "vertical_translation_of_existing_native_contour", "tolerance_staff_spaces": 0.15}


def _step(semantic, event, note_id):
    state = max((s for s in semantic["state_timeline"] if s["staff_id"] == event["display_staff_id"]
        and (s["measure_index"], _ratio(s["onset"])) <= (event["measure_index"], _ratio(event["onset"]))),
        key=lambda s: (s["measure_index"], _ratio(s["onset"])))
    anchor = {"G": ("g", 4), "F": ("f", 3), "C": ("c", 4)}.get(state["clef_shape"])
    require(anchor is not None and type(state["clef_line"]) is int and 1 <= state["clef_line"] <= 5, "SPAN_REFERENCE_CLEF")
    pitch = next(n["written_pitch"] for n in event["notes"] if n["note_id"] == note_id)
    center = anchor[1] * 7 + "cdefgab".index(anchor[0]) + 4 - 2 * (state["clef_line"] - 1)
    return pitch["octave"] * 7 + "cdefgab".index(pitch["step"]) - center


def _points(value, count, kind):
    require(type(value) is dict and value.get("kind") == kind and value.get("frame") == "CLEAN_PX", "SPAN_REFERENCE_GEOMETRY")
    points = value.get("points")
    require(type(points) is list and len(points) == count and all(type(p) is list and len(p) == 2
        and all(type(n) in {int, float} and math.isfinite(n) for n in p) for p in points), "SPAN_REFERENCE_POINTS")
    return points


def validate_middle_staff_reference(semantic, source, fragment, clean_fragment, objects, measure_numbers, frame):
    reference = fragment.get("span_staff_reference")
    clean = clean_fragment.get("span_staff_reference")
    fields = {"policy_id", "source_end_note_id", "source_start_staff_step", "source_end_staff_step", "display_staff_id",
        "system_id", "staff_line_shape_numbers", "native_slope_factor", "staff_geometry", "baseline_geometry", "layout"}
    require(type(reference) is dict and type(clean) is dict and set(reference) == set(clean) == fields, "SPAN_MIDDLE_STAFF_REFERENCE_REQUIRED")
    require(_geometry_projection(reference, frame) == _geometry_projection(clean, "CLEAN_PX"), "SPAN_MIDDLE_STAFF_REFERENCE_ALIGNMENT")
    events = {e["event_id"]: e for e in semantic["events"]}
    first, last = (events[i] for i in source["event_ids"])
    start_step, end_step = _step(semantic, first, source["note_ids"][0]), _step(semantic, last, source["note_ids"][-1])
    require(clean["policy_id"] == _POLICY["policy_id"] and clean["source_end_note_id"] == source["note_ids"][-1]
        and clean["source_start_staff_step"] == start_step and clean["source_end_staff_step"] == end_step
        and clean["display_staff_id"] == source["staff_id"] and clean["system_id"] == fragment["system_id"], "SPAN_MIDDLE_SOURCE_STAFF_PITCH")
    receipt = clean["layout"]
    require(type(receipt) is dict and set(receipt) == {"policy", "source_control_id", "source_start_note_id", "source_end_note_id",
        "display_staff_id", "voice_id", "measure_numbers", "delta_svg_y", "source_end_staff_step", "native_contour"}
        and receipt["policy"] == _POLICY and receipt["source_control_id"] == source["control_id"]
        and receipt["source_start_note_id"] == source["note_ids"][0] and receipt["source_end_note_id"] == source["note_ids"][-1]
        and receipt["display_staff_id"] == source["staff_id"] and receipt["voice_id"] == source["voice_id"]
        and receipt["measure_numbers"] == sorted(measure_numbers) and receipt["source_end_staff_step"] == end_step
        and receipt["native_contour"] == "PRESERVED" and type(receipt["delta_svg_y"]) in {int, float}
        and math.isfinite(receipt["delta_svg_y"]), "SPAN_MIDDLE_LAYOUT_SOURCE_RECEIPT")
    numbers = clean["staff_line_shape_numbers"]
    expected = {n for n, obj in objects.items() if obj["class_key"] == "staff_line"
        and obj.get("display_staff_id") == source["staff_id"] and obj.get("system_id") == fragment["system_id"]}
    require(type(numbers) is list and len(numbers) == len(set(numbers)) and set(numbers) == expected
        and len(numbers) == 5 * len(measure_numbers), "SPAN_MIDDLE_ACTUAL_STAFF_LINE_MEMBERSHIP")
    staff = _points(clean["staff_geometry"], 4, "polygon")
    baseline = _points(clean["baseline_geometry"], 2, "polyline")
    (x0, top), (x1, top2), (x2, bottom), (x3, bottom2) = staff
    require(x0 == x3 and x1 == x2 and top == top2 and bottom == bottom2 and x1 > x0 and bottom > top, "SPAN_MIDDLE_STAFF_RECTANGLE")
    space = (bottom - top) / 4
    if frame == "CLEAN_PX":
        rows = {}
        for number in numbers:
            obj = objects[number]
            points = obj.get("geometry", {}).get("points")
            require(type(points) is list and len(points) >= 2 and all(len(p) == 2 for p in points)
                and max(p[1] for p in points) - min(p[1] for p in points) < 1e-5, "SPAN_MIDDLE_ACTUAL_STAFF_LINES")
            rows.setdefault(obj["measure_number"], []).append(points[0][1])
        require(set(rows) == set(measure_numbers) and all(len(ys) == 5 and all(abs(y - (top + n * space)) < 1e-5
            for n, y in enumerate(sorted(ys))) for ys in rows.values()), "SPAN_MIDDLE_ACTUAL_STAFF_GEOMETRY")
        points = [p for number in numbers for p in objects[number]["geometry"]["points"]]
        require(abs(min(p[0] for p in points) - x0) < 1e-5 and abs(max(p[0] for p in points) - x1) < 1e-5, "SPAN_MIDDLE_ACTUAL_STAFF_EXTENT")
    slope = clean["native_slope_factor"]
    require(type(slope) in {int, float} and math.isfinite(slope) and abs(slope) < 1, "SPAN_MIDDLE_NATIVE_SLOPE")
    (ax, ay), (bx, by) = baseline
    # A higher source staff step must rise in SVG/raster coordinates. These
    # facts remain distinct from semitone direction for chromatic unisons.
    direction = (end_step > start_step) - (end_step < start_step)
    sign = lambda value: (value > 1e-9) - (value < -1e-9)
    require(sign(slope) == sign(by - ay) == -direction, "SPAN_MIDDLE_SOURCE_SLOPE_DIRECTION")
    target = (top + bottom) / 2 - end_step * space / 2 - (x1 - ax) * slope
    require(bx > ax and abs(ay - target) <= _POLICY["tolerance_staff_spaces"] * space, "SPAN_MIDDLE_WRONG_PRINTED_STAFF")
    component = next(c for c in clean_fragment["span_components"] if c["role"] == "glissando_line")
    box = component["geometry"].get("bbox_xyxy")
    require(type(box) is list and len(box) == 4 and all(type(n) in {int, float} and math.isfinite(n) for n in box)
        and all(box[0] - 1e-5 <= x <= box[2] + 1e-5 and box[1] - 1e-5 <= y <= box[3] + 1e-5 for x, y in baseline), "SPAN_MIDDLE_BASELINE_ACTUAL_CONTOUR_ENVELOPE")
