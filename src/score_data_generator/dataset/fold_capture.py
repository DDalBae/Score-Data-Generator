"""Independent folded-page consumer from packaged clean bytes and frozen math.

No producer, native renderer, original RUN, font, CAS or resource path is read.
NumPy/Pillow remain lazy behind the decoded-image boundary.
"""
from __future__ import annotations

from copy import deepcopy
import math
import re
import struct

from .contract import MASK_ROLES, canonical_digest, digest, require
from .fold_contract import (ALGORITHM, CAPTURE_KIND, TRANSFORM_SCHEMA, FOLD_ROLES,
    load_arrays, validate_fold_clean_fields, validate_fold_row)

_FIELDS = {"schema_version", "algorithm_id", "profile", "capture_id", "seed", "geometry_input",
    "realization_receipt", "mesh", "camera", "source_binding", "source_frame_size", "target_frame_size",
    "clean_parent_id", "split_family", "split", "view_id", "font_id", "page_id", "page_no",
    "resource_binding", "sampling", "appearance"}


def _png_header(payload, size, *, rgb=False):
    require(type(payload) is bytes and len(payload) >= 33
        and payload[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", "FOLD_PNG_HEADER")
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload[16:29])
    require([width, height] == list(size) and depth == 8 and color == (2 if rgb else 0)
        and (compression, filtering, interlace) == (0, 0, 0), "FOLD_PNG_FRAME_OR_MODE")


def source_binding(dataset, clean_row):
    from .local_corner import source_binding as a4_source_binding
    require(clean_row.get("view_id", "full_score") == "full_score", "FOLD_SOURCE_FULL_SCORE")
    binding = a4_source_binding(dataset, clean_row)
    validate_fold_clean_fields(clean_row, dataset.files)
    path = clean_row["fold_clean_fields"]["nonstaff_foreground"]
    payload = dataset.payload(path)
    _png_header(payload, binding["source_raster_size"])
    require(digest(payload) == dataset.files[path]["sha256"], "FOLD_SOURCE_FOREGROUND_BYTES")
    binding["nonstaff_foreground_sha256"] = digest(payload)
    binding["clean_roles_sha256"] = canonical_digest({role: dataset.files[path]["sha256"] if path else None
        for role, path in clean_row["roles"].items()})
    return binding


def make_fold_capture(query, slot, source_binding, lineage, resource_binding, sampling_receipt, *,
                      request_schema="omr_folded_page_capture_request_v1"):
    from score_data_generator.geometry.fold_policy import normalize_geometry, realize_geometry
    from score_data_generator.geometry.fold_capture_policy import normalize_slot, slot_sampling_policy
    from score_data_generator.geometry.fold_sampling import FoldSamplingPlan
    from score_data_generator.optics.fold_image import light_receipt
    slot = normalize_slot(slot, request_schema=request_schema)
    policy = slot_sampling_policy(slot, request_schema=request_schema)
    require(canonical_digest(sampling_receipt) == canonical_digest(FoldSamplingPlan(query,
        sampling_policy=policy).as_mapping()), "FOLD_FACTORY_SAMPLING_BINDING")
    geometry = normalize_geometry(slot["geometry"])
    size = [query.surface.source_width, query.surface.source_height]
    receipt = realize_geometry(geometry, instance_id=slot["capture_id"], source_width=size[0], source_height=size[1])
    return {"schema_version": TRANSFORM_SCHEMA, "algorithm_id": ALGORITHM, "profile": CAPTURE_KIND,
        "capture_id": slot["capture_id"], "seed": slot["seed"], "geometry_input": geometry,
        "realization_receipt": receipt, "mesh": query.surface.as_mapping(), "camera": query.camera.as_mapping(),
        "source_binding": deepcopy(source_binding), "source_frame_size": size,
        "target_frame_size": [query.width, query.height],
        **{key: lineage[key] for key in ("clean_parent_id", "split_family", "split", "font_id", "page_id", "page_no")},
        "view_id": lineage.get("view_id", "full_score"),
        "resource_binding": deepcopy(resource_binding), "sampling": deepcopy(sampling_receipt),
        "appearance": light_receipt()}


def validate_fold_request(capture, slot, *, request_schema="omr_folded_page_capture_request_v1"):
    from score_data_generator.geometry.fold_policy import normalize_geometry
    from score_data_generator.geometry.fold_capture_policy import slot_sampling_policy
    require(type(capture) is dict and set(capture) == _FIELDS
        and capture["schema_version"] == TRANSFORM_SCHEMA and capture["algorithm_id"] == ALGORITHM
        and capture["profile"] == CAPTURE_KIND, "FOLD_CAPTURE_SCHEMA")
    require(type(capture["seed"]) is int and 0 <= capture["seed"] < (1 << 63)
        and capture["seed"] == slot["seed"] and capture["capture_id"] == slot["capture_id"]
        and canonical_digest(capture["geometry_input"]) == canonical_digest(normalize_geometry(slot["geometry"])),
        "FOLD_REQUEST_BINDING")
    policy = slot_sampling_policy(slot, request_schema=request_schema)
    require(type(capture["sampling"]) is dict and capture["sampling"].get("policy_id") == policy,
        "FOLD_REQUEST_SAMPLING_BINDING")


def validate_metadata(dataset, row, capture, *, sampling_policy="fold_directional_midpoint_quadrature_v1"):
    from score_data_generator.geometry.fold_policy import validate_realization_receipt
    from score_data_generator.geometry.fold_surface import FoldSurface, build_surface
    from score_data_generator.geometry.fold_query import FoldQuery
    from score_data_generator.geometry.sheet_camera import SheetCamera, single_leaf_camera
    require(type(capture) is dict and set(capture) == _FIELDS
        and capture["schema_version"] == TRANSFORM_SCHEMA and capture["algorithm_id"] == ALGORITHM
        and capture["profile"] == CAPTURE_KIND, "FOLD_CAPTURE_SCHEMA")
    require(type(capture["seed"]) is int and 0 <= capture["seed"] < (1 << 63), "FOLD_CAPTURE_SEED")
    require(type(capture["sampling"]) is dict and capture["sampling"].get("policy_id") == sampling_policy,
        "FOLD_REQUEST_SAMPLING_BINDING")
    require(type(capture["capture_id"]) is str and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", capture["capture_id"]) is not None,
        "FOLD_CAPTURE_ID")
    from score_data_generator.optics.fold_image import light_receipt
    require(canonical_digest(capture["appearance"]) == canonical_digest(light_receipt()), "FOLD_FIXED_APPEARANCE")
    clean = dataset.by_id[row["clean_parent_id"]]
    require(row["sample_id"] == clean["sample_id"] + "." + capture["capture_id"], "FOLD_SAMPLE_CAPTURE_ID")
    require(clean["sample_id"] == clean["clean_parent_id"] and all(row[key] == clean[key]
        for key in ("parent_id", "split", "split_family", "font_id", "page_id", "page_no"))
        and row.get("view_id", "full_score") == clean.get("view_id", "full_score"), "FOLD_SOURCE_LINEAGE")
    require(all(canonical_digest(capture[key]) == canonical_digest(row[key]) for key in ("clean_parent_id", "split", "split_family", "font_id", "page_id", "page_no"))
        and capture["view_id"] == row.get("view_id", "full_score"), "FOLD_CHILD_LINEAGE")
    binding = source_binding(dataset, clean)
    require(canonical_digest(binding) == canonical_digest(capture["source_binding"]), "FOLD_CURRENT_SOURCE_BINDING")
    from .quartet_authority import identity_for_parent
    origin = identity_for_parent(dataset.manifest["source"], dataset.parents[row["parent_id"]])
    require(canonical_digest(capture["resource_binding"]) == canonical_digest(origin["resource_binding"]), "FOLD_SOURCE_RESOURCE_BINDING")
    size = binding["source_raster_size"]
    require(canonical_digest(capture["source_frame_size"]) == canonical_digest(size)
        and canonical_digest(capture["target_frame_size"]) == canonical_digest(row["raster_size"]), "FOLD_FRAMES")
    receipt = validate_realization_receipt(capture["realization_receipt"], source_width=size[0], source_height=size[1])
    require(receipt["input"] == capture["geometry_input"] and receipt["instance_id"] == capture["capture_id"], "FOLD_REALIZATION_REQUEST")
    surface = FoldSurface.from_mapping(capture["mesh"])
    rebuilt = build_surface(receipt["concrete_geometry"], *size)
    require(canonical_digest(surface.as_mapping()) == canonical_digest(rebuilt.as_mapping()), "FOLD_REQUEST_MESH")
    camera = SheetCamera.from_mapping(capture["camera"])
    # The existing flat framing helper is invoked once on the flat reference.
    # No deformed vertex extent can change camera density or canvas.
    flat = build_surface({"policy_id": "corner-crease-folds-v1", "folds": []}, *size)
    expected_camera = single_leaf_camera(flat)
    require(canonical_digest(camera.as_mapping()) == canonical_digest(expected_camera.as_mapping()), "FOLD_FIXED_FLAT_CAMERA")
    require([camera.width, camera.height] == row["raster_size"], "FOLD_CAMERA_FRAME")
    surface.validate_camera(camera)
    if getattr(surface, "geometry_policy", None) == "small-corner-crumple-folds-v1":
        surface.validate_no_occlusion(camera)
    query = FoldQuery(surface, camera)
    from score_data_generator.geometry.fold_sampling import FoldSamplingPlan
    sampling = FoldSamplingPlan(query, sampling_policy=sampling_policy)
    require(canonical_digest(capture["sampling"]) == canonical_digest(sampling.as_mapping()), "FOLD_SAMPLING_BINDING")
    return query, binding


def make_fold_staff_metadata(clean_metadata, capture, mask_payloads):
    from .contract import DEFINITIONS
    require(type(mask_payloads) is dict and set(mask_payloads) == set(MASK_ROLES), "FOLD_TARGET_PAYLOADS")
    for payload in mask_payloads.values():
        _png_header(payload, capture["target_frame_size"])
    return {"schema_version": "omr_folded_staff_targets_v1", "coordinate_space": "DEGRADED_PX",
        "page_id": capture["page_id"], "raster_size": list(capture["target_frame_size"]),
        "source_raster_size": list(capture["source_frame_size"]), "clean_parent_id": capture["clean_parent_id"],
        "source_staff_metadata_sha256": canonical_digest(clean_metadata),
        "capture_sha256": canonical_digest(capture),
        "staff_instance_count": clean_metadata["staff_instance_count"],
        "source_strokes": deepcopy(clean_metadata["source_strokes"]),
        "payload_sha256": {role: digest(payload) for role, payload in mask_payloads.items()},
        "mask_definitions": {role: DEFINITIONS[role] for role in MASK_ROLES},
        "sampling_mask_is_not_occlusion": True, "staff_targets_are_amodal": True,
        "training_admitted": False, "recognition_prediction": False}


def _array_fields(actual, expected, query):
    import numpy as np
    require(set(actual) == set(expected) == set(FOLD_ROLES), "FOLD_ARRAY_MEMBERSHIP")
    maxima = {}
    for role in FOLD_ROLES:
        a, b = actual[role], expected[role]
        require(a.shape == b.shape and a.dtype == b.dtype, "FOLD_ARRAY_FRAME_DTYPE:" + role)
        if role in {"source_uv", "depth_mm"}:
            require(np.isfinite(a).all(), "FOLD_ARRAY_NONFINITE:" + role)
            maximum = float(np.max(np.abs(a.astype(np.float64)-b.astype(np.float64))))
            ceiling = 2e-6 if role == "source_uv" else .001
            require(maximum <= ceiling, "FOLD_FLOAT_REPLAY:" + role)
        else:
            maximum = int(np.max(np.abs(a.astype(np.int64)-b.astype(np.int64))))
            require(maximum == 0, "FOLD_INTEGER_REPLAY:" + role)
        maxima[role] = maximum
    valid = actual["center_valid"] != 0
    require(np.all((actual["center_valid"] == 0) | (actual["center_valid"] == 255))
        and np.array_equal(valid, actual["facet_id"] != 0)
        and np.array_equal(valid, actual["side"] != 0), "FOLD_CENTER_VALIDITY")
    require(np.all(actual["source_uv"][~valid] == 0) and np.all(actual["depth_mm"][~valid] == 0)
        and np.all(actual["source_uv"][valid] >= -2e-6) and np.all(actual["source_uv"][valid] <= 1+2e-6)
        and np.all(actual["depth_mm"][valid] > 0), "FOLD_CENTER_DOMAIN")
    require(np.array_equal(actual["visible_front_coverage"].astype(np.uint16)
        + actual["visible_back_coverage"].astype(np.uint16), actual["visible_page_coverage"].astype(np.uint16)),
        "FOLD_COVERAGE_PARTITION")
    return maxima


def load_fold_sample(dataset, row, *, requested_targets=(), decode_images=True):
    validate_fold_row(row, dataset.files, max_image_pixels=getattr(dataset, 'max_image_pixels', 16000000))
    clean_row = dataset.by_id[row['clean_parent_id']]
    from .sample import load_sample
    clean = load_sample(dataset, clean_row, decode_images=decode_images)
    capture = dataset.json(row['roles']['transform'])
    from .capture_source import validate_capture_sample
    slot = validate_capture_sample(dataset.manifest['source'], dataset.parents[row['parent_id']], row, capture, index=getattr(dataset, 'capture_index', None))
    from score_data_generator.geometry.fold_capture_policy import REQUEST, slot_sampling_policy
    require(type(slot) is dict, 'FOLD_ACTUAL_SELECTED_REQUEST_REQUIRED')
    plan = dataset.manifest['source']['capture_plan']
    policy = slot_sampling_policy(slot, request_schema=plan.get('request_schema', REQUEST))
    query, binding = validate_metadata(dataset, row, capture, sampling_policy=policy)
    small = getattr(query.surface, 'geometry_policy', None) == 'small-corner-crumple-folds-v1'
    preservation = None
    if small:
        from score_data_generator.optics.corner_preservation import small_corner_preservation_metadata
        preservation = small_corner_preservation_metadata(query)
    arrays = load_arrays(dataset, row, decode=decode_images)
    truth = dataset.json(row['fold_truth'])
    payloads = {role: dataset.payload(row['roles'][role]) for role in ('image', *MASK_ROLES)}
    for role, payload in payloads.items():
        _png_header(payload, row['raster_size'], rgb=role == 'image')
    require(row['roles']['visual'] == row['roles']['staff_truth'] == row['fold_truth'], 'FOLD_TRUTH_ROLE_BINDING')
    require(row['roles']['alignment'] == clean_row['roles']['alignment'], 'FOLD_SOURCE_ALIGNMENT_UNCHANGED')
    expected_metadata = make_fold_staff_metadata(clean['staff_metadata'], capture, {role: payloads[role] for role in MASK_ROLES})
    metadata = dataset.json(row['roles']['staff_metadata'])
    require(canonical_digest(metadata) == canonical_digest(expected_metadata), 'FOLD_STAFF_METADATA_RECOMPUTATION')
    from .fold_visibility import validate_fold_truth
    replay = {'rgb_status': 'NOT_RUN_METADATA_ONLY', 'staff_pixel_replay': 'NOT_RUN_METADATA_ONLY'}
    if decode_images:
        import numpy as np
        from .sample import _array
        from score_data_generator.optics.fold_image import render_fold
        image = _array(payloads['image'], 'RGB', row['raster_size'])
        targets = {role: _array(payloads[role], 'L', row['raster_size']) for role in MASK_ROLES}
        foreground = _array(dataset.payload(clean_row['fold_clean_fields']['nonstaff_foreground']), 'L', clean_row['raster_size'])
        staff = clean['amodal_staff_coverage']
        expected = render_fold(clean['image'], query, sampling_policy=policy, source_fields={'amodal_staff_coverage': staff, 'nonstaff_foreground': foreground, 'sampling_valid_mask': clean['sampling_valid_mask'].astype(np.uint8) * 255})
        maxima = _array_fields(arrays, expected['fold_arrays'], query)
        error = np.abs(image.astype(np.int16) - expected['rgb'].astype(np.int16))
        rgb_max = [int(x) for x in error.max(axis=(0, 1))]
        require(max(rgb_max) <= 1, 'FOLD_RGB_REPLAY')
        for role, key in (('amodal_staff_coverage', 'amodal_staff_coverage'), ('overlap_ignore', 'overlap_ignore_mask'), ('sampling_valid_mask', 'sampling_valid_mask')):
            require(np.array_equal(targets[role], expected[key]), 'FOLD_STAFF_MASK_REPLAY:' + role)
        if small:
            from score_data_generator.optics.corner_preservation import validate_small_corner_preservation
            preservation = validate_small_corner_preservation(query, clean['image'], staff, foreground, {'fold_arrays': arrays, 'amodal_staff_coverage': targets['amodal_staff_coverage'], 'sampling_valid_mask': targets['sampling_valid_mask']})
        for role in ('overlap_ignore', 'sampling_valid_mask'):
            require(np.all((targets[role] == 0) | (targets[role] == 255)), 'NONBINARY_MASK:' + role)
            targets[role] = targets[role] != 0
        visibility = validate_fold_truth(truth, clean, query, staff_coverage=staff)
        replay = {'rgb_status': 'ACTUAL_PACKAGED_CLEAN_RGB_REPLAYED', 'rgb_max_error_lsb_per_channel': rgb_max, 'rgb_ceiling_lsb': 1, 'array_max_error': maxima, 'uv_ceiling': 2e-06, 'depth_ceiling_mm': 0.001, 'staff_pixel_replay': 'ACTUAL_CLEAN_COVERAGE_REPLAYED'}
    else:
        image, targets = (payloads['image'], {role: payloads[role] for role in MASK_ROLES})
        visibility = validate_fold_truth(truth, clean, query)
    result = {**clean, **{key: row[key] for key in ('sample_id', 'parent_id', 'clean_parent_id', 'split_family', 'split', 'font_id', 'page_id', 'page_no', 'coordinate_frame')}, 'view_id': row.get('view_id', 'full_score'), 'image': image, 'image_sha256': dataset.files[row['roles']['image']]['sha256'], **targets, 'capture_kind': CAPTURE_KIND, 'transform': capture, 'fold_arrays': arrays, 'fold_truth': truth, 'staff_metadata': metadata, 'fold_geometry': query.surface.as_mapping(), 'fold_visibility': visibility, 'fold_replay': replay, 'source_visual': clean['visual'], 'source_staff_truth': clean['staff_truth'], 'source_coordinate_frame': 'CLEAN_PX', 'visual': {'coordinate_space': 'DEGRADED_PX', 'geometry_kind': 'piecewise_source_amodal_forward_fragments', 'forward_fragments': truth['forward_fragments']}, 'staff_truth': {'coordinate_space': 'DEGRADED_RASTER_PIXEL', 'source_only_amodal': True, 'forward_fragments': [record for record in truth['forward_fragments'] if record['source_path'][0] == 'staff_truth']}, 'visible_staff_ink': {'status': 'NOT_COMPUTED'}, 'training_admitted': False, 'recognition_prediction': False}
    if small:
        result['corner_notation_preservation'] = preservation
    result['source_observation_frames'] = {name: {'coordinate_frame': 'CLEAN_PX', 'source_sample_id': clean_row['sample_id'], 'folded_geometry_status': 'NOT_COMPUTED'} for name in ('document', 'document_fragments', 'page_occupancy', 'part_labels', 'text_lanes', 'music_density', 'printed_tokens', 'harmony') if name in clean}
    result['target_diagnostics'] = {}
    for name in requested_targets:
        value = result.get(name)
        result['target_diagnostics'][name] = {'status': 'NOT_COMPUTED', 'reason': 'requested target is not provided'} if name not in result else value if type(value) is dict and value.get('status') == 'NOT_COMPUTED' else {'status': 'AVAILABLE', **result['source_observation_frames'].get(name, {})}
    return result
