"""Actual source raster support and geometric preservation for small corners.

Whole-sheet frontness, framing and injectivity protect every represented
material point. The raster gate additionally excludes the complete declared
corner region from observed staff/nonstaff/RGB support. Neither claim is a
glyph ink silhouette, recognition result or assertion of legibility.
"""
from __future__ import annotations

import hashlib
import math

SMALL_POLICY = "small-corner-crumple-folds-v1"
POLICY = "small_corner_notation_preservation_v1"
SOURCE_CELL_EXPANSION = 1


def _require(condition, reason):
    if not condition:
        raise ValueError("SMALL_CORNER_" + reason)


def small_corner_preservation_metadata(query):
    """Portable geometry proof; raster checks are explicitly not performed."""
    surface = query.surface
    _require(getattr(surface, "geometry_policy", None) == SMALL_POLICY, "PRESERVATION_POLICY")
    proof = surface.validate_no_occlusion(query.camera)
    return {"policy_id": POLICY, "geometry_proof": proof,
        "source_raster_size": [surface.source_width, surface.source_height],
        "raster_support_status": "NOT_RUN_METADATA_ONLY", "decoded_arrays_status": "NOT_RUN",
        "root_regions_checked": len(surface.moved_root_triangles_uv),
        "source_pixel_cell_expansion": SOURCE_CELL_EXPANSION,
        "source_support_root_intersections": "NOT_COMPUTED",
        "visible_back_support_pixels": "NOT_COMPUTED", "staff_visibility_mismatch_pixels": "NOT_COMPUTED",
        "source_support_basis": "union_actual_staff_nonstaff_and_any_nonwhite_clean_RGB",
        "source_cell_basis": "closed_pixel_cell_expanded1pixel_each_axis_contains_bilinear_four_tap_support",
        "sampling_validity_is_not_occlusion": True,
        "visible_glyph_ink": "NOT_COMPUTED", "glyph_legibility": "UNKNOWN"}


def _coverage(array, shape):
    import numpy as np
    _require(type(array) is np.ndarray and array.shape == shape, "SOURCE_FIELD_FRAME")
    _require(array.dtype == np.uint8 or array.dtype.kind == "f", "SOURCE_FIELD_DTYPE")
    if array.dtype.kind == "f":
        _require(np.isfinite(array).all() and not ((array < 0) | (array > 1)).any(), "SOURCE_FIELD_DOMAIN")
    values = array.astype(np.float32) / 255. if array.dtype == np.uint8 else array.astype(np.float32)
    _require(np.isfinite(values).all() and not ((values < 0) | (values > 1)).any(), "SOURCE_FIELD_DOMAIN")
    _require(np.array_equal(array > 0, values > 0), "SOURCE_FIELD_SUPPORT_SHRINK")
    return values


def _root_intersections(support, root_uv):
    """Closed triangle versus expanded source cells, using all SAT axes."""
    import numpy as np
    height, width = support.shape
    _require(type(root_uv) in (tuple, list) and len(root_uv) == 3
        and all(type(p) in (tuple, list) and len(p) == 2 and all(type(x) in (int, float)
            and math.isfinite(x) and 0 <= x <= 1 for x in p) for p in root_uv), "ROOT_UV_TRIANGLE")
    triangle = np.asarray(root_uv, dtype=np.float64) * np.array([width, height])
    left, top = np.maximum(np.floor(triangle.min(axis=0)).astype(int)-2, 0)
    right, bottom = np.minimum(np.ceil(triangle.max(axis=0)).astype(int)+2, [width, height])
    yy, xx = np.nonzero(support[top:bottom, left:right])
    if not len(xx):
        return 0
    xx, yy = xx + left, yy + top
    x0, y0 = np.maximum(xx-SOURCE_CELL_EXPANSION, 0), np.maximum(yy-SOURCE_CELL_EXPANSION, 0)
    x1, y1 = np.minimum(xx+1+SOURCE_CELL_EXPANSION, width), np.minimum(yy+1+SOURCE_CELL_EXPANSION, height)
    intersects = ((x1 >= triangle[:, 0].min()) & (x0 <= triangle[:, 0].max())
        & (y1 >= triangle[:, 1].min()) & (y0 <= triangle[:, 1].max()))
    for a, b in zip(triangle, np.roll(triangle, -1, axis=0), strict=True):
        normal = np.array([a[1]-b[1], b[0]-a[0]])
        projected = triangle @ normal
        box_min = normal[0] * (x0 if normal[0] >= 0 else x1) + normal[1] * (y0 if normal[1] >= 0 else y1)
        box_max = normal[0] * (x1 if normal[0] >= 0 else x0) + normal[1] * (y1 if normal[1] >= 0 else y0)
        intersects &= (box_max >= projected.min()) & (box_min <= projected.max())
    return int(np.count_nonzero(intersects))


def _rendered_arrays(query, rendered):
    import numpy as np
    _require(type(rendered) is dict and type(rendered.get("fold_arrays")) is dict, "RENDERED_FIELDS")
    arrays = rendered["fold_arrays"]
    shape = (query.height, query.width)
    names = ("side", "center_valid", "visible_back_coverage", "visible_front_coverage",
        "visible_page_coverage", "visible_front_staff_coverage")
    _require(all(type(arrays.get(name)) is np.ndarray and arrays[name].shape == shape
        and arrays[name].dtype == np.uint8 for name in names), "RENDERED_ARRAY_FRAME_DTYPE")
    side, valid = arrays["side"], arrays["center_valid"]
    _require(np.all((valid == 0) | (valid == 255)) and np.all((side == 0) | (side == 1))
        and np.array_equal(side != 0, valid != 0), "ACTUAL_ALL_FRONT_CENTERS")
    back = int(np.count_nonzero(arrays["visible_back_coverage"]))
    _require(back == 0, "ACTUAL_BACKSIDE_COVERAGE")
    _require(np.array_equal(arrays["visible_front_coverage"], arrays["visible_page_coverage"]), "ACTUAL_FRONT_PAGE_PARTITION")
    amodal, sampling = rendered.get("amodal_staff_coverage"), rendered.get("sampling_valid_mask")
    _require(type(amodal) is np.ndarray and amodal.shape == shape and amodal.dtype == np.uint8
        and type(sampling) is np.ndarray and sampling.shape == shape and sampling.dtype in (np.uint8, np.bool_),
        "RENDERED_STAFF_FRAME_DTYPE")
    _require(np.all((sampling == 0) | (sampling == (True if sampling.dtype == np.bool_ else 255))), "ACTUAL_SAMPLING_BINARY")
    defined = sampling != 0
    _require(not np.any((amodal > 0) & ~defined), "ACTUAL_STAFF_OUTSIDE_SAMPLING")
    mismatch = int(np.count_nonzero((arrays["visible_front_staff_coverage"] != amodal) & defined))
    _require(mismatch == 0, "ACTUAL_STAFF_VISIBILITY")
    return {"decoded_arrays_status": "ACTUAL_FRONT_AND_STAFF_ARRAYS_RECOMPUTED",
        "visible_back_support_pixels": back, "staff_visibility_mismatch_pixels": mismatch}


def validate_small_corner_preservation(query, source_rgb, staff_coverage, nonstaff_foreground, rendered=None):
    """Recompute blank-root and preservation facts from actual source arrays."""
    import numpy as np
    result = small_corner_preservation_metadata(query)
    shape = (query.surface.source_height, query.surface.source_width)
    _require(math.prod(shape) <= 16_000_000 and type(source_rgb) is np.ndarray
        and source_rgb.dtype == np.uint8 and source_rgb.shape == (*shape, 3), "SOURCE_RGB_FRAME_DTYPE")
    staff, foreground = _coverage(staff_coverage, shape), _coverage(nonstaff_foreground, shape)
    rgb_support = np.any(source_rgb != 255, axis=2)
    support = (staff > 0) | (foreground > 0) | rgb_support
    _require(np.any(staff > 0) and np.any(support), "SOURCE_EMPTY_OR_SHRUNK_SUPPORT")
    intersections = sum(_root_intersections(support, root) for root in query.surface.moved_root_triangles_uv)
    _require(intersections == 0, "SOURCE_SUPPORT_IN_CORNER_REGION")
    result.update(raster_support_status="ACTUAL_SOURCE_RASTER_RECOMPUTED",
        source_support_root_intersections=intersections,
        source_support_pixels=int(np.count_nonzero(support)),
        source_staff_support_pixels=int(np.count_nonzero(staff > 0)),
        source_nonstaff_support_pixels=int(np.count_nonzero(foreground > 0)),
        source_rgb_support_pixels=int(np.count_nonzero(rgb_support)),
        source_inputs_array_sha256={"rgb_u8": hashlib.sha256(source_rgb.tobytes(order="C")).hexdigest(),
            "staff_f32": hashlib.sha256(staff.tobytes(order="C")).hexdigest(),
            "nonstaff_f32": hashlib.sha256(foreground.tobytes(order="C")).hexdigest()})
    if rendered is not None:
        result.update(_rendered_arrays(query, rendered))
    return result
