"""Explicit folded-page wires, separate from historical package row semantics."""
from .contract import DEFINITIONS, require
from score_data_generator.contracts.binary_array import MEDIA_TYPE, decode_payload, decode_array

FOLD_PACKAGE = "omr_folded_page_dataset_v1"
FOLD_PRODUCT = "omr_folded_page_capture_product_v1"
CAPTURE_KIND = "single-page-folds-v1"
ALGORITHM = "single_page_corner_folds_v1"
TRANSFORM_SCHEMA = "omr_folded_page_capture_transform_v1"
TRUTH_SCHEMA = "omr_folded_page_truth_v1"
FOLD_MAP_ROLES = ("facet_id", "side", "source_uv", "depth_mm")
FOLD_MASK_ROLES = ("center_valid", "visible_page_coverage", "visible_front_coverage",
    "visible_back_coverage", "visible_front_staff_coverage", "ambiguous_edge_ignore")
FOLD_ROLES = (*FOLD_MAP_ROLES, *FOLD_MASK_ROLES)
FOLD_DEFINITIONS = {
    **DEFINITIONS,
    "facet_id": "uint16 stable frontmost material facet at target center; 0 background",
    "side": "uint8 frontmost material side at target center: 0 background,1 front,2 blank back",
    "source_uv": "float32 normalized original material UV at target center; invalid0, validity separate",
    "depth_mm": "float32 positive camera depth in mm at target center; invalid0, validity separate",
    "center_valid": "binary uint8 center hit on original material; not visibility or ink",
    "visible_page_coverage": "uint8 union opaque frontmost material subpixel coverage",
    "visible_front_coverage": "uint8 visible front material subpixel coverage; partition with back equals page",
    "visible_back_coverage": "uint8 visible blank back material subpixel coverage; never front music targets",
    "visible_front_staff_coverage": "uint8 original clean staff coverage only on visible frontmost front material",
    "ambiguous_edge_ignore": "binary uint8 declared crease/material ownership edge ambiguity; not occlusion truth",
    "fold_truth": "source-bound piecewise amodal forward fragments and separately classified per-point geometric visibility",
}


def validate_fold_clean_fields(row, files):
    require(row["sample_id"] == row["clean_parent_id"] and row["variant"] == "clean"
        and type(row.get("fold_clean_fields")) is dict
        and set(row["fold_clean_fields"]) == {"nonstaff_foreground"}, "FOLD_CLEAN_FIELDS")
    path = row["fold_clean_fields"]["nonstaff_foreground"]
    require(type(path) is str and path in files and files[path]["media_type"] == "image/png"
        and path.startswith("samples/" + row["parent_id"] + "/"), "FOLD_CLEAN_FIELD_REFERENCE")
    return {path}


def array_spec(role, raster_size):
    require(role in FOLD_ROLES, "FOLD_ARRAY_ROLE")
    require(type(raster_size) is list and len(raster_size) == 2
        and all(type(n) is int and 2 <= n <= 16_384 for n in raster_size)
        and raster_size[0] * raster_size[1] <= 16_000_000, "FOLD_ARRAY_FRAME")
    w, h = raster_size
    dtype = "<u2" if role == "facet_id" else "<f4" if role in {"source_uv", "depth_mm"} else "u1"
    return dtype, [h, w, 2] if role == "source_uv" else [h, w]


def validate_fold_row(row, files, *, max_image_pixels=16_000_000):
    require(row.get("capture_kind") == CAPTURE_KIND
        and row["sample_id"] != row["clean_parent_id"] and row["variant"] != "clean"
        and row["coordinate_frame"] == "DEGRADED_PX", "FOLD_ROW_KIND")
    require(type(row.get("fold_arrays")) is dict and set(row["fold_arrays"]) == set(FOLD_ROLES), "FOLD_ARRAY_MEMBERSHIP")
    require(type(row.get("fold_truth")) is str and row["fold_truth"] in files
        and files[row["fold_truth"]]["media_type"] == "application/json", "FOLD_TRUTH_REFERENCE")
    array_spec("side", row["raster_size"])
    require(row["raster_size"][0] * row["raster_size"][1] <= max_image_pixels, "FOLD_PIXEL_BOUND")
    refs = {row["fold_truth"]}
    for role, path in row["fold_arrays"].items():
        array_spec(role, row["raster_size"])
        require(type(path) is str and path in files and files[path]["media_type"] == MEDIA_TYPE,
            "FOLD_ARRAY_MEDIA_OR_REFERENCE")
        require(path.startswith("samples/" + row["parent_id"] + "/"), "FOLD_ARRAY_PARENT_PATH")
        refs.add(path)
    require(len(refs) == len(FOLD_ROLES) + 1, "FOLD_ARRAY_REFERENCE_ALIAS")
    return refs


def fold_counts(rows, files):
    children = [row for row in rows if row.get("capture_kind") == CAPTURE_KIND]
    return {"fold_children": len(children), "fold_masks": len(children) * len(FOLD_MASK_ROLES),
        "fold_geometry_maps": len(children) * len(FOLD_MAP_ROLES),
        "fold_arrays": len(children) * len(FOLD_ROLES)}


def load_arrays(dataset, row, *, decode=False):
    result = {}
    for role in FOLD_ROLES:
        dtype, shape = array_spec(role, row["raster_size"])
        payload = dataset.payload(row["fold_arrays"][role])
        if decode:
            result[role] = decode_array(payload, expected_dtype=dtype, expected_shape=shape)
        else:
            # Metadata checks validate the actual bounded stream, EOF and
            # uncompressed hash without importing an array/image library.
            decode_payload(payload, expected_dtype=dtype, expected_shape=shape)
            result[role] = payload
    return result
