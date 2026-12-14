"""Exact final-SVG staff stroke ownership and a compact source-footprint query."""
from __future__ import annotations

import copy
import math
from xml.etree import ElementTree as ET

from score_data_generator.geometry.affine import Affine2D
from score_data_generator.contracts.json_codec import canonical_json_bytes
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.rendering.svg_index import GEOMETRY_TAGS, local_name, local_points


def _inherited(index, element, name, default):
    while element is not None:
        style = dict(item.split(":", 1) for item in element.get("style", "").split(";") if ":" in item)
        style = {key.strip(): value.strip() for key, value in style.items()}
        if name in style or name in element.attrib:
            return style.get(name, element.get(name))
        element = index.parents.get(element)
    return default


def staff_stroke_sources(index, truth: dict) -> tuple[dict, ...]:
    """Resolve original native direct staff paths, retaining inherited paint/transforms.

    The current final-SVG staff authority already requires straight explicit M/L
    paths. A source stroke is not a dilation of a sampled latent centerline.
    All ranks are one-based from the top of the physical printed staff.
    """
    if truth.get("latent_geometry_status") != "FINAL_SVG_DERIVED":
        raise ValueError("STAFF_TARGET_REQUIRES_FINAL_SVG_TRUTH")
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    owners = {}
    for surface in truth["surfaces"]:
        for group_id in surface["source_staff_group_ids"]:
            if group_id in owners:
                raise ValueError("STAFF_TARGET_AMBIGUOUS_SOURCE_GROUP")
            owners[group_id] = surface
    records = []
    observed = set()
    for group in index.elements:
        classes = set(group.get("class", "").split())
        if classes not in ({"staff"}, {"staff", "ossia"}):
            continue
        if index.hidden[group]:
            continue
        group_id = group.get("data-id", group.get("id", ""))
        surface = owners.get(group_id)
        if surface is None:
            raise ValueError("STAFF_TARGET_UNKNOWN_NATIVE_GROUP")
        observed.add(group_id)
        strokes = []
        for child in group:
            if local_name(child) not in {"path", "line", "polyline"}:
                continue
            shape = index.shape_by_element.get(child)
            if shape is None or not shape.visible:
                raise ValueError("STAFF_TARGET_HIDDEN_OR_MISSING_SOURCE_STROKE")
            points = local_points(child)
            points = tuple(dict.fromkeys(points))
            if len(points) != 2:
                raise ValueError("STAFF_TARGET_REQUIRES_NATIVE_STRAIGHT_STROKE")
            matrix = frame @ index.matrices[child]
            endpoints = tuple(matrix.apply(*point) for point in points)
            width = float(_inherited(index, child, "stroke-width", "1"))
            cap = _inherited(index, child, "stroke-linecap", "butt")
            if not math.isfinite(width) or width <= 0 or cap not in {"butt", "round", "square"}:
                raise ValueError("STAFF_TARGET_UNSUPPORTED_STROKE_PAINT")
            if _inherited(index, child, "stroke", "none") == "none":
                raise ValueError("STAFF_TARGET_SOURCE_HAS_NO_STROKE")
            if _inherited(index, child, "vector-effect", "none") != "none":
                raise ValueError("STAFF_TARGET_NON_SCALING_STROKE_UNSUPPORTED")
            if any(_inherited(index, child, name, "none") != "none"
                   for name in ("filter", "clip-path", "mask", "stroke-dasharray")):
                raise ValueError("STAFF_TARGET_FILTER_CLIP_OR_DASH_UNSUPPORTED")
            strokes.append((sum(point[1] for point in endpoints) / 2, child, points, matrix, width, cap))
        strokes.sort(key=lambda row: row[0])
        tab = truth.get("staff_line_policy") == "native_tab_gap_segments_latent_collinear_completion"
        if tab:
            from score_data_generator.geometry.curves import y_at_x
            ranked = []
            for stroke in strokes:
                _, child, points, matrix, _, _ = stroke
                endpoints = tuple(matrix.apply(*point) for point in points)
                ranks = [rank for rank, curve in enumerate(surface["ordered_line_curves_px"], 1)
                    if all(abs(y - y_at_x(curve, x)) < 1e-6 for x, y in endpoints)]
                if len(ranks) != 1:
                    raise ValueError("TAB_TARGET_SEGMENT_STRING_LINE_MISMATCH")
                ranked.append((ranks[0], stroke))
            if {rank for rank, _ in ranked} != set(range(1, surface["line_count"] + 1)):
                raise ValueError("TAB_TARGET_MISSING_STRING_LINE")
        elif len(strokes) != surface["line_count"]:
            raise ValueError("STAFF_TARGET_SOURCE_LINE_COUNT_MISMATCH")
        else:
            ranked = list(enumerate(strokes, 1))
        for rank, (_, child, points, matrix, width, cap) in ranked:
            records.append({"source_node_number": index.node_numbers[child], "source_staff_group_id": group_id,
                "surface_id": surface["surface_id"], "system_id": surface["system_id"],
                "display_staff_id": surface["display_staff_id"], "line_rank": rank,
                "line_id": f'{surface["surface_id"]}.line_{rank}',
                "local_endpoints": points, "stroke_width_local": width, "stroke_linecap": cap,
                "local_to_clean_px": matrix.as_tuple(), "clean_px_to_local": matrix.inverse().as_tuple()})
    if observed != set(owners) or not records:
        raise ValueError("STAFF_TARGET_MISSING_NATIVE_STAFF_SOURCE")
    return tuple(records)


def isolated_staff_svg(index, sources: tuple[dict, ...], *, staff_only: bool) -> bytes:
    """Copy in memory; preserve nested transforms, CSS, defs and actual stroke paint.

    No change is made to the shared index or the main SVG/PNG. Definitions are
    retained for non-staff glyph uses; only rendered geometry leaves are removed.
    """
    root = copy.deepcopy(index.root)
    nodes = tuple(root.iter())
    parents = {child: parent for parent in nodes for child in parent}
    selected = {row["source_node_number"] for row in sources}
    for ordinal, (original, copied) in enumerate(zip(index.elements, nodes), 1):
        if local_name(original) not in GEOMETRY_TAGS or index.in_defs[original]:
            continue
        if (ordinal in selected) != staff_only:
            parent = parents.get(copied)
            if parent is not None:
                parent.remove(copied)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def query_staff_lines(metadata: dict, x: float, y: float, *, capture_map=None) -> dict:
    """Continuous ideal stroke footprint, not a pixel classifier or ink prediction.

    Multiple lines/instances remain multiple labels. Pixel anti-aliasing and the
    separately supplied overlap-ignore mask are deliberately not inferred here.
    """
    if not all(math.isfinite(value) for value in (x, y)):
        raise ValueError("STAFF_QUERY_NONFINITE_POINT")
    if metadata.get("coordinate_space") == "DEGRADED_PX":
        if capture_map is None or canonical_json_bytes(capture_map.as_mapping()) != canonical_json_bytes(metadata.get("clean_to_degraded_frame")):
            raise ValueError("STAFF_QUERY_CAPTURE_MAP_BINDING_REQUIRED")
        x, y = capture_map.inverse(x, y)
    matches = {}
    for row in metadata["source_strokes"]:
        px, py = Affine2D(*row["clean_px_to_local"]).apply(x, y)
        a, b = row["local_endpoints"]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length <= 0:
            raise ValueError("STAFF_QUERY_ZERO_LENGTH_SOURCE")
        along = ((px - a[0]) * dx + (py - a[1]) * dy) / length
        normal = abs((px - a[0]) * dy - (py - a[1]) * dx) / length
        half = row["stroke_width_local"] / 2
        cap = row["stroke_linecap"]
        hit = normal <= half and 0 <= along <= length
        if cap == "square":
            hit = normal <= half and -half <= along <= length + half
        elif cap == "round":
            hit = math.hypot(normal, max(0, -along, along - length)) <= half
        if hit:
            matches[row["line_id"]] = {key: row[key] for key in
                ("surface_id", "system_id", "display_staff_id", "line_id", "line_rank")}
    return {"status": "MULTILABEL" if len(matches) > 1 else "SINGLE" if matches else "NO_STAFF_STROKE",
        "labels": list(matches.values()), "basis": "ideal_original_stroke_inverse_pullback",
        "pixel_overlap_ignore": "CONSULT_SEPARATE_RASTER", "recognition_prediction": False}
