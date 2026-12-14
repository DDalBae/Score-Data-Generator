"""Deterministic small-feature selection from admitted final-render visual truth.

This portable owner accepts the whole clean visual document, not user supplied
boxes. Its source-shape references retain the existing SVG/semantic admission
authority; conservative envelopes are never relabelled exact glyph silhouettes.
"""
from collections import defaultdict
from hashlib import sha256
import math

from score_data_generator.contracts import canonical_json_bytes

ANCHOR_POLICY = "source_owned_small_feature_anchors_v1"
FAMILIES = ("dot", "accidental", "tuplet_digit", "beam_gap", "tab_digit")
MAX_PER_FAMILY = 8
MAX_ANCHORS = len(FAMILIES) * MAX_PER_FAMILY
MAX_ROI_PIXELS = 2048
MAX_PAGE_PIXELS = MAX_ANCHORS * MAX_ROI_PIXELS


def digest(value):
    return sha256(canonical_json_bytes(value)).hexdigest()


def _require(condition, code):
    if not condition:
        raise ValueError(code)


def _box(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    if not all(type(v) in (int, float) and math.isfinite(v) for v in value):
        return None
    x0, y0, x1, y1 = value
    if not (0 <= x0 < x1 <= size[0] and 0 <= y0 < y1 <= size[1]):
        return None
    return list(value)


def _owned(row):
    number = row.get("source_shape_number")
    return (isinstance(row.get("visual_id"), str) and bool(row["visual_id"])
        and isinstance(row.get("source_svg_id"), str) and bool(row["source_svg_id"])
        and type(number) is int and number > 0
        and bool(row.get("semantic_event_ids") or row.get("tone_ids") or row.get("relation_ids")))


def _binding(rows):
    return {"visual_ids": sorted(row["visual_id"] for row in rows),
        "source_svg_ids": sorted({row["source_svg_id"] for row in rows}),
        "source_shape_numbers": sorted({row["source_shape_number"] for row in rows}),
        **{key: sorted({v for row in rows for v in row.get(key, [])})
            for key in ("semantic_event_ids", "tone_ids", "relation_ids")},
        "system_ids": sorted({row["system_id"] for row in rows if row.get("system_id")})}


def _candidate(family, box, owner, **extra):
    body = {"family": family, "source_box_px": box, "owner": owner, **extra}
    return {"anchor_id": "feature-" + digest(body)[:24], **body}


def _interval(points, x):
    ys = [a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
        for a, b in zip(points, points[1:] + points[:1])
        if a[0] != b[0] and min(a[0], b[0]) <= x <= max(a[0], b[0])]
    return (min(ys), max(ys)) if ys else None


def _select(rows, height):
    # A smallest envelope from each vertical band avoids selecting only the
    # first system. Unselected source candidates remain explicitly counted.
    key = lambda a: ((a["source_box_px"][2] - a["source_box_px"][0])
        * (a["source_box_px"][3] - a["source_box_px"][1]), a["anchor_id"])
    bands = defaultdict(list)
    for row in rows:
        y = (row["source_box_px"][1] + row["source_box_px"][3]) / 2
        bands[min(MAX_PER_FAMILY - 1, int(y / height * MAX_PER_FAMILY))].append(row)
    chosen = [min(group, key=key) for _, group in sorted(bands.items())]
    ids = {row["anchor_id"] for row in chosen}
    chosen += sorted((row for row in rows if row["anchor_id"] not in ids), key=key)[:MAX_PER_FAMILY - len(chosen)]
    return sorted(chosen, key=lambda row: row["anchor_id"])


def build_anchor_plan(visual, *, clean_image_sha256):
    """Select at most eight anchors per family from source-owned actual rows."""
    _require(type(visual) is dict and visual.get('coordinate_space') == 'CLEAN_PX', 'FEATURE_SOURCE_VISUAL_FRAME')
    size = visual.get('raster_size')
    _require(type(size) is list and len(size) == 2 and all((type(v) is int and 0 < v <= 16000 for v in size)), 'FEATURE_SOURCE_SIZE')
    _require(isinstance(clean_image_sha256, str) and len(clean_image_sha256) == 64 and all((c in '0123456789abcdef' for c in clean_image_sha256)), 'FEATURE_SOURCE_IMAGE_DIGEST')
    objects = visual.get('objects', [])
    _require(type(objects) is list and len(objects) <= 200000, 'FEATURE_SOURCE_OBJECT_BUDGET')
    candidates = {family: [] for family in FAMILIES}
    unknown = {family: 0 for family in FAMILIES}
    beams = defaultdict(list)
    background_lines = []
    for row in objects:
        if row.get('visibility') != 'VISIBLE':
            continue
        cls = row.get('class_key', '')
        family = 'dot' if cls == 'augmentation_dot' or 'staccato' in cls else 'accidental' if cls.startswith('accidental_') else 'tuplet_digit' if cls.startswith('tuplet_digit_') else 'tab_digit' if cls == 'tablature_fret' else None
        geometry = row.get('geometry', {})
        box = _box(geometry.get('bbox_xyxy'), size)
        if cls in {'staff_line', 'ledger_line'} and geometry.get('kind') == 'polyline' and box:
            points = geometry.get('points', [])
            stroke = geometry.get('stroke_width_upper_bound_px')
            if isinstance(points, list) and 2 <= len(points) <= 64 and (type(stroke) in (int, float)) and math.isfinite(stroke) and (0 < stroke <= 8) and row.get('visual_id') and row.get('source_svg_id') and (type(row.get('source_shape_number')) is int) and all((isinstance(p, list) and len(p) == 2 and all((type(v) in (int, float) and math.isfinite(v) for v in p)) for p in points)):
                background_lines.append({'visual_id': row['visual_id'], 'source_svg_id': row['source_svg_id'], 'source_shape_number': row['source_shape_number'], 'box': box, 'points': points, 'radius_px': stroke / 2 + 0.75})
        if family:
            if box is None or not _owned(row):
                unknown[family] += 1
            else:
                candidates[family].append(_candidate(family, box, _binding([row]), class_key=cls))
        if cls == 'beam' and geometry.get('kind') == 'polygon' and box and _owned(row):
            points = geometry.get('points')
            if isinstance(points, list) and 3 <= len(points) <= 16 and all((isinstance(p, list) and len(p) == 2 and all((type(v) in (int, float) and math.isfinite(v) for v in p)) for p in points)):
                beams[row.get('system_id'), row['source_svg_id']].append(row)
    for group in beams.values():
        if len(group) > 64:
            unknown['beam_gap'] += 1
            continue
        for i, first in enumerate(group):
            for last in group[i + 1:]:
                a, b = (first['geometry'], last['geometry'])
                left, right = (max(a['bbox_xyxy'][0], b['bbox_xyxy'][0]), min(a['bbox_xyxy'][2], b['bbox_xyxy'][2]))
                if right - left < 8:
                    continue
                x = (left + right) / 2
                one, two = (_interval(a['points'], x), _interval(b['points'], x))
                if not one or not two:
                    continue
                upper, lower = sorted((one, two))
                if not 0.1 < lower[0] - upper[1] < 20:
                    continue
                half = min(4.0, (right - left) / 4)
                box = _box([x - half, upper[0], x + half, lower[1]], size)
                if box:
                    candidates['beam_gap'].append(_candidate('beam_gap', box, _binding([first, last]), gap_intervals_px=[list(upper), list(lower)], gap_source_x=x))
    selected = {family: _select(rows, size[1]) for family, rows in candidates.items()}
    for family, rows in selected.items():
        for anchor in rows:
            x0, y0, x1, y1 = anchor['source_box_px']
            relevant = [line for line in background_lines if line['box'][0] < x1 + 2 and line['box'][2] > x0 - 2 and (line['box'][1] < y1 + 2) and (line['box'][3] > y0 - 2)]
            _require(len(relevant) <= 64, 'FEATURE_BACKGROUND_LINE_BUDGET')
            anchor['background_lines'] = sorted(relevant, key=lambda line: line['visual_id'])
    body = {'policy': ANCHOR_POLICY, 'clean_image_sha256': clean_image_sha256, 'source_visual_sha256': digest(visual), 'source_frame_size': size, 'selection': 'smallest_envelope_per_vertical_band_then_smallest_remaining_v1', 'limits': {'per_family': MAX_PER_FAMILY, 'anchors': MAX_ANCHORS, 'roi_pixels': MAX_ROI_PIXELS, 'page_pixels': MAX_PAGE_PIXELS}, 'families': {family: {'source_candidates': len(candidates[family]), 'selected': len(selected[family]), 'unselected': len(candidates[family]) - len(selected[family]), 'unknown_source_geometry_or_owner': unknown[family]} for family in FAMILIES}, 'anchors': [row for family in FAMILIES for row in selected[family]], 'scope': 'admitted_final_svg_derived_visual_owners_and_envelopes_not_exact_ink'}
    return {**body, 'plan_sha256': digest(body)}


def validate_anchor_plan(plan, visual, *, clean_image_sha256):
    expected = build_anchor_plan(visual, clean_image_sha256=clean_image_sha256)
    _require(canonical_json_bytes(plan) == canonical_json_bytes(expected), "FEATURE_ANCHOR_SOURCE_BINDING")


def target_windows(transform, plan):
    """Exactly transport each source envelope edge through the mesh partition."""
    _require(type(plan) is dict and plan.get("policy") == ANCHOR_POLICY
        and type(plan.get("anchors")) is list and len(plan["anchors"]) <= MAX_ANCHORS
        and plan.get("plan_sha256") == digest({k: v for k, v in plan.items() if k != "plan_sha256"}),
        "FEATURE_PLAN_SCHEMA_OR_DIGEST")
    _require(canonical_json_bytes(plan["source_frame_size"]) ==
        canonical_json_bytes([transform.source_width, transform.source_height]), "FEATURE_MAP_SOURCE_FRAME")
    result = []
    for anchor in plan["anchors"]:
        _require(anchor.get("family") in FAMILIES and _box(anchor.get("source_box_px"), plan["source_frame_size"])
            is not None, "FEATURE_PLAN_ANCHOR_BOX")
        result.append(envelope_window(transform, anchor["anchor_id"], anchor["source_box_px"]))
    return result


def envelope_window(transform, anchor_id, box):
    """Transport an admitted envelope; ownership belongs to the calling adapter."""
    x0, y0, x1, y1 = box
    pad = 2.
    x0, y0, x1, y1 = max(0., x0 - pad), max(0., y0 - pad), min(transform.source_width, x1 + pad), min(transform.source_height, y1 + pad)
    edge = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    projected = [transform.forward(*p) for p in transform.sample_source_polyline(edge)]
    margin = transform.transport_error_bound() if getattr(transform, "kind", None) == "world_triangle_sheet_radial_camera_v1" else 0.
    bounds = [max(0, math.floor(min(p[0] for p in projected) - margin)), max(0, math.floor(min(p[1] for p in projected) - margin)),
        min(transform.width, math.ceil(max(p[0] for p in projected) + margin)), min(transform.height, math.ceil(max(p[1] for p in projected) + margin))]
    pixels = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
    return {"anchor_id": anchor_id, "target_box_px": bounds,
        "status": "WITHIN_BUDGET" if 0 < pixels <= MAX_ROI_PIXELS else "UNKNOWN_ROI_PIXEL_BUDGET",
        "pixels": pixels}
