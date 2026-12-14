"""Source-owned piecewise forward fragments and separately classified visibility.

Portable fragment math never imports a renderer or image library. Pixel staff
witnesses use the same actual packaged clean coverage in the lazy decoded tier.
"""
from __future__ import annotations

import math

from .contract import canonical_digest, require
from .fold_contract import TRUTH_SCHEMA

POLICY = "source_uv_facet_depth_split_visibility_v1"
MAX_FRAGMENTS = 100_000
MAX_WITNESSES = 64


def _weights(triangle, point):
    a, b, c = triangle
    determinant = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
    if abs(determinant) <= 1e-16:
        return None
    first = ((b[1]-c[1])*(point[0]-c[0])+(c[0]-b[0])*(point[1]-c[1]))/determinant
    second = ((c[1]-a[1])*(point[0]-c[0])+(a[0]-c[0])*(point[1]-c[1]))/determinant
    return first, second, 1-first-second


def _interval(triangle, a, b):
    first, last = _weights(triangle, a), _weights(triangle, b)
    if first is None:
        return None
    low, high = 0., 1.
    for x, y in zip(first, last):
        slope = y-x
        if slope == 0:
            if x < -2e-12:
                return None
        elif slope > 0:
            low = max(low, -x/slope)
        else:
            high = min(high, -x/slope)
    return (low, high) if high-low > 1e-12 else None


def _lerp(a, b, t):
    return tuple(x+(y-x)*t for x, y in zip(a, b))


def _ordered(values):
    result = []
    for value in sorted(max(0., min(1., t)) for t in values):
        if not result or value-result[-1] > 1e-12:
            result.append(value)
    return result


def _screen_cuts(a, b, query, owner_index=None):
    cuts, rows = {0., 1.}, []
    for row in query.rows:
        interval = _interval(row["screen"], a, b)
        if interval is None:
            continue
        low, high = interval
        first, last = _weights(row["screen"], a), _weights(row["screen"], b)
        start = sum(w/d for w, d in zip(first, row["depth"]))
        end = sum(w/d for w, d in zip(last, row["depth"]))
        rows.append((row["index"], low, high, start, end-start))
        cuts.update((low, high))
    for first in rows:
        if owner_index is not None and first[0] != owner_index:
            continue
        for second in rows:
            slope = first[4]-second[4]
            if first[0] != second[0] and slope:
                t = (second[3]-first[3])/slope
                if max(first[1], second[1]) < t < min(first[2], second[2]):
                    cuts.add(t)
    for axis, bound in ((0, 0.), (0, float(query.width)), (1, 0.), (1, float(query.height))):
        if b[axis] != a[axis]:
            t = (bound-a[axis])/(b[axis]-a[axis])
            if 0 < t < 1:
                cuts.add(t)
    return _ordered(cuts)


def _source_on_segment(a, b, depth_a, depth_b, screen_parameter):
    # Perspective interpolation along the material line remains defined even
    # when its owning facet is exactly edge-on in the projected image.
    t = screen_parameter*depth_a / ((1-screen_parameter)*depth_b + screen_parameter*depth_a)
    return _lerp(a, b, t)


def forward_curve(points, query, *, closed=False):
    """Split exact supplied source line segments at material and depth edges."""
    surface = query.surface
    values = [tuple(float(x) for x in p) for p in points]
    require(bool(values) and len(values) <= 32_768 and all(len(p) == 2
        and all(math.isfinite(x) for x in p) for p in values), "FOLD_SOURCE_CURVE")
    uv = [(p[0]/surface.source_width, p[1]/surface.source_height) for p in values]
    require(all(-2e-12 <= x <= 1+2e-12 for p in uv for x in p), "FOLD_SOURCE_CURVE_DOMAIN")
    uv = [tuple(max(0., min(1., x)) for x in p) for p in uv]
    if closed and uv[0] != uv[-1]:
        uv.append(uv[0])
    if len(uv) == 1:
        observed = query.source_visibility(*uv[0])
        return [{"source_uv": [list(uv[0])], "target_px": [list(observed["camera_xy"])],
            **{k: observed[k] for k in ("facet_id", "triangle_id", "front_facing", "in_frame",
                "occluded_by_other_facet", "visible_front")},
            "occluder_facet_id": observed["frontmost"]["facet_id"] if observed["occluded_by_other_facet"] else 0}]
    output = []
    by_index = {row["index"]: row for row in query.rows}
    for start, end in zip(uv, uv[1:]):
        if math.dist(start, end) == 0:
            continue
        cuts = {0., 1.}
        for ids in surface.triangle_indices:
            interval = _interval(tuple(surface.vertex_uv[i] for i in ids), start, end)
            if interval:
                cuts.update(interval)
        order = _ordered(cuts)
        for low, high in zip(order, order[1:]):
            mid = _lerp(start, end, (low+high)/2)
            index = surface.triangle_at_uv(*mid)
            row = by_index[index]
            a_uv, b_uv = _lerp(start, end, low), _lerp(start, end, high)
            a, b = query.camera.project(surface.position_uv(*a_uv)), query.camera.project(surface.position_uv(*b_uv))
            depth_a = query.camera.depth(surface.position_uv(*a_uv))
            depth_b = query.camera.depth(surface.position_uv(*b_uv))
            subcuts = _screen_cuts(a, b, query, index)
            for first, last in zip(subcuts, subcuts[1:]):
                if last-first <= 1e-12:
                    continue
                pa, pb = _lerp(a, b, first), _lerp(a, b, last)
                center = _lerp(pa, pb, .5)
                source_center = _source_on_segment(a_uv, b_uv, depth_a, depth_b, (first+last)/2)
                # Source material ownership on this open interval is explicit;
                # using a nearest hit alone would lose the hidden source owner.
                world = surface.position_uv(*source_center)
                front = sum(n*(c-p) for n, c, p in zip(row["normal"], query.camera.position_mm(), world)) > 0
                in_frame = 0 <= center[0] < query.width and 0 <= center[1] < query.height
                winner = query.hit(*center)
                own_depth = query.camera.depth(world)
                occluded = bool(winner["valid"] and winner["facet_id"] != row["facet_id"]
                    and winner["depth_mm"] < own_depth-query.depth_tie_mm)
                output.append({"source_uv": [list(_source_on_segment(a_uv, b_uv, depth_a, depth_b, first)),
                        list(_source_on_segment(a_uv, b_uv, depth_a, depth_b, last))],
                    "target_px": [list(pa), list(pb)], "facet_id": row["facet_id"],
                    "triangle_id": row["triangle_id"], "front_facing": front, "in_frame": in_frame,
                    "occluded_by_other_facet": occluded,
                    "visible_front": bool(front and in_frame and not occluded),
                    "occluder_facet_id": winner["facet_id"] if occluded else 0})
                require(len(output) <= MAX_FRAGMENTS, "FOLD_FRAGMENT_BOUND")
    return output


def _geometries(value, path):
    if type(value) is dict:
        kind = value.get("kind")
        if value.get("frame") == "CLEAN_PX" and kind in {"point", "polyline", "polygon", "conservative_envelope"}:
            points = value.get("points") or ([value["point"]] if "point" in value else None)
            if not points and kind == "conservative_envelope":
                x0, y0, x1, y1 = value["bbox_xyxy"]
                points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
            require(points is not None, "FOLD_SOURCE_PRIMITIVE")
            yield path, kind, points, kind in {"polygon", "conservative_envelope"}
            return
        for key, item in value.items():
            if key == "ordered_line_curves_px":
                for index, curve in enumerate(item):
                    yield [*path, key, index], "polyline", curve, False
            elif key in {"centerline_px"}:
                yield [*path, key], "polyline", item, False
            elif key in {"center_px", "clean_center_px"} and type(item) is list and len(item) == 2:
                yield [*path, key], "point", [item], False
            else:
                yield from _geometries(item, [*path, key])
    elif type(value) in (list, tuple):
        for index, item in enumerate(value):
            yield from _geometries(item, [*path, index])


def staff_occlusion_witnesses(query, staff_coverage):
    """First64 distinct target centers with actual hidden front staff support."""
    import numpy as np
    from score_data_generator.geometry.sheet_sampling import bilinear_plan, bilinear_samples
    surface = query.surface
    require(type(staff_coverage) is np.ndarray and staff_coverage.dtype == np.uint8
        and staff_coverage.shape == (surface.source_height, surface.source_width), "FOLD_WITNESS_SOURCE_FRAME")
    source = staff_coverage.astype(np.float32)/255
    result, occupied = [], set()
    # A hidden front can occur only inside the projected bounds of some
    # nonflat facet. Tile bounds remain local; no H*W*triangle allocation.
    boxes = [row["bounds"] for row in query.rows if abs(row["normal"][2]-1.) > 1e-10]
    if not boxes:
        return result
    x0 = max(0, math.floor(min(b[0] for b in boxes))); x1 = min(query.width, math.ceil(max(b[2] for b in boxes)))
    y0 = max(0, math.floor(min(b[1] for b in boxes))); y1 = min(query.height, math.ceil(max(b[3] for b in boxes)))
    for top in range(y0, y1, 64):
        for left in range(x0, x1, 64):
            yy, xx = np.mgrid[top:min(top+64, y1), left:min(left+64, x1)]
            hits = query.camera_samples(xx+.5, yy+.5, return_layers=True)
            for layer in hits["layers"]:
                selected = (layer["valid"] & (layer["side"] == 1) & hits["valid"]
                    & (layer["facet_id"] != hits["facet_id"])
                    & (layer["depth_mm"] > hits["depth_mm"]+query.depth_tie_mm)
                    & ~layer["edge_ambiguity"] & ~hits["edge_ambiguity"])
                rows, cols = np.nonzero(selected)
                if not len(rows):
                    continue
                uv = layer["source_uv"][rows, cols]
                sampled = bilinear_samples(source, bilinear_plan(uv[:, 0]*surface.source_width,
                    uv[:, 1]*surface.source_height, source.shape))
                for index in np.flatnonzero(sampled > 0):
                    r, c = int(rows[index]), int(cols[index])
                    pixel = int(xx[r, c]), int(yy[r, c])
                    if pixel in occupied:
                        continue
                    occupied.add(pixel)
                    result.append({"target_center_px": [pixel[0]+.5, pixel[1]+.5],
                        "source_uv": [float(x) for x in uv[index]],
                        "source_staff_coverage": float(sampled[index]), "front_facing": True,
                        "in_frame": True, "occluded_by_other_facet": True,
                        "facet_id": int(layer["facet_id"][r, c]), "triangle_id": int(layer["triangle_id"][r, c]),
                        "depth_mm": float(layer["depth_mm"][r, c]),
                        "occluder_facet_id": int(hits["facet_id"][r, c]),
                        "occluder_triangle_id": int(hits["triangle_id"][r, c]),
                        "occluder_depth_mm": float(hits["depth_mm"][r, c])})
                    if len(result) == MAX_WITNESSES:
                        return result
    return result


def build_fold_truth(clean, query, *, staff_coverage=None):
    fragments, total = [], 0
    for name in ("staff_truth", "visual", "document"):
        for path, kind, points, closed in _geometries(clean[name], [name]):
            pieces = forward_curve(points, query, closed=closed)
            total += len(pieces)
            require(total <= MAX_FRAGMENTS, "FOLD_FRAGMENT_BOUND")
            fragments.append({"source_path": path, "source_kind": kind,
                "scope": "boundary_or_curve_not_filled_glyph_ink" if kind == "conservative_envelope" else "source_linear_geometry",
                "fragments": pieces})
    crease_receipt = query.crease_visibility()
    return {"schema_version": TRUTH_SCHEMA, "policy_id": POLICY,
        "clean_parent_id": clean["sample_id"],
        "source_input_sha256": canonical_digest({"image_sha256": clean["image_sha256"],
            **{key: clean[key] for key in ("staff_truth", "visual", "document", "semantic")}}),
        "mesh_sha256": canonical_digest(query.surface.as_mapping()), "camera_sha256": canonical_digest(query.camera.as_mapping()),
        "forward_fragments": fragments, "fragment_count": total, "creases": crease_receipt["creases"],
        "crease_visibility_policy": crease_receipt["method"],
        "geometrically_exposed_crease_count": crease_receipt["geometrically_exposed_crease_count"],
        "staff_witness_policy": "FIRST64_UNIQUE_TARGET_CENTERS_FRONT_FACING_HIDDEN_BY_OTHER_FACET",
        "staff_occlusion_witnesses": staff_occlusion_witnesses(query, staff_coverage) if staff_coverage is not None else [],
        "source_front_semantics": "UNCHANGED_SOURCE_ONLY_AMODAL", "single_valued_global_inverse": False,
        "visible_glyph_ink": "NOT_COMPUTED", "glyph_legibility": "UNKNOWN"}


def validate_fold_truth(actual, clean, query, *, staff_coverage=None):
    expected = build_fold_truth(clean, query, staff_coverage=staff_coverage)
    require(type(actual) is dict and set(actual) == set(expected), "FOLD_TRUTH_SCHEMA")
    if staff_coverage is None:
        witnesses = actual["staff_occlusion_witnesses"]
        require(type(witnesses) is list and len(witnesses) <= MAX_WITNESSES, "FOLD_WITNESS_BOUND")
        expected["staff_occlusion_witnesses"] = witnesses
        seen = set()
        for witness in witnesses:
            require(type(witness) is dict and set(witness) == {"target_center_px", "source_uv", "source_staff_coverage",
                "front_facing", "in_frame", "occluded_by_other_facet", "facet_id", "triangle_id", "depth_mm",
                "occluder_facet_id", "occluder_triangle_id", "occluder_depth_mm"}, "FOLD_WITNESS_SCHEMA")
            point, uv = witness["target_center_px"], witness["source_uv"]
            require(type(point) is list and len(point) == 2 and all(type(x) in (int, float)
                and math.isfinite(x) and x % 1 == .5 for x in point)
                and tuple(point) not in seen, "FOLD_WITNESS_CENTER")
            seen.add(tuple(point))
            require(type(uv) is list and len(uv) == 2 and all(type(x) in (int, float)
                and math.isfinite(x) and 0 <= x <= 1 for x in uv), "FOLD_WITNESS_UV")
            require(all(type(witness[key]) is int and 0 < witness[key] <= 2_147_483_647
                for key in ("facet_id", "triangle_id", "occluder_facet_id", "occluder_triangle_id"))
                and all(type(witness[key]) in (int, float) and math.isfinite(witness[key]) and witness[key] > 0
                    for key in ("depth_mm", "occluder_depth_mm")), "FOLD_WITNESS_NUMERIC")
            observed = query.source_visibility(*uv)
            require(observed["front_facing"] and observed["in_frame"] and observed["occluded_by_other_facet"]
                and all(witness[k] is True for k in ("front_facing", "in_frame", "occluded_by_other_facet"))
                and math.dist(observed["camera_xy"], point) <= 1e-6
                and observed["facet_id"] == witness["facet_id"]
                and observed["triangle_id"] == witness["triangle_id"]
                and observed["frontmost"]["facet_id"] == witness["occluder_facet_id"]
                and observed["frontmost"]["triangle_id"] == witness["occluder_triangle_id"]
                and abs(observed["depth_mm"]-witness["depth_mm"]) <= .001
                and abs(observed["frontmost"]["depth_mm"]-witness["occluder_depth_mm"]) <= .001
                and type(witness["source_staff_coverage"]) in (int, float)
                and 0 < witness["source_staff_coverage"] <= 1, "FOLD_WITNESS_GEOMETRY")
    require(canonical_digest(actual) == canonical_digest(expected), "FOLD_TRUTH_RECOMPUTATION")
    return {"status": "GEOMETRIC_VISIBILITY_RECOMPUTED", "forward_fragment_count": expected["fragment_count"],
        "geometrically_exposed_crease_count": expected["geometrically_exposed_crease_count"],
        "qualified_staff_target_centers": len(actual["staff_occlusion_witnesses"]),
        "staff_pixel_replay": "ACTUAL_CLEAN_COVERAGE_REPLAYED" if staff_coverage is not None else "NOT_RUN_METADATA_ONLY",
        "visible_glyph_ink": "NOT_COMPUTED", "glyph_legibility": "UNKNOWN"}
