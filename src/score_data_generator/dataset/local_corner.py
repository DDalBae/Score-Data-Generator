"""Narrow A4 source authority and independent local-corner pixel replay.

Metadata admission is portable. The decoded path loads image libraries lazily
and reconstructs only the qualified unmaterialled, unlensed optical scope.
"""
import struct

from .contract import canonical_digest, digest, require
from .page_policy import page_size_mm, selected_page_policy, validate_page_engraving

PRESET = "local_corner_curl"
PAPER_MM = [210., 297.]


def source_binding(dataset, clean_row):
    """Bind actual selected clean bytes to source page and engraving authority."""
    require(clean_row["sample_id"] == clean_row["clean_parent_id"]
        and clean_row["variant"] == "clean" and clean_row["roles"]["transform"] is None,
        "LOCAL_CORNER_SOURCE_NOT_CLEAN")
    parent = dataset.parents.get(clean_row["parent_id"])
    require(parent is not None and clean_row["split"] == parent["split"]
        and clean_row["split_family"] == parent["split_family"],
        "LOCAL_CORNER_SOURCE_PARENT")
    from .views_graph import selected_view
    view = selected_view(parent, clean_row.get("view_id"))
    policy = selected_page_policy(parent, clean_row.get("view_id"))
    require(type(policy) is dict and page_size_mm(policy) == PAPER_MM,
        "LOCAL_CORNER_SOURCE_A4")
    renders = [r for r in view["renders"] if r["font_id"] == clean_row["font_id"]]
    require(len(renders) == 1 and "engraving" in renders[0],
        "LOCAL_CORNER_SOURCE_ENGRAVING_REQUIRED")
    render = renders[0]
    require(clean_row["page_no"] in range(1, len(render["page_order"]) + 1)
        and clean_row["page_id"] == render["page_order"][clean_row["page_no"] - 1],
        "LOCAL_CORNER_SOURCE_PAGE_BINDING")
    semantic = dataset.json(view["semantic"])
    engraving = dataset.json(render["engraving"])
    document = dataset.json(render["document"])
    require(type(engraving) is dict and type(engraving.get("page_layout")) is dict
        and canonical_digest(engraving["page_layout"]) == canonical_digest(policy),
        "LOCAL_CORNER_SOURCE_POLICY_BINDING")
    validate_page_engraving(policy, engraving, semantic, render)
    from .graph import semantic_links, document_links
    events, _notes, relations = semantic_links(semantic)
    require(type(document) is dict and document.get("score_id") == semantic["score_id"],
        "LOCAL_CORNER_SOURCE_DOCUMENT_BINDING")
    document_links(document, events, relations, render["page_order"])
    size = clean_row["raster_size"]
    require(type(size) is list and len(size) == 2 and all(type(x) is int and 2 <= x <= 16384 for x in size)
        and size[0] * size[1] <= 16_000_000,
        "LOCAL_CORNER_SOURCE_RASTER_SIZE")
    image_path = clean_row["roles"]["image"]
    payload = dataset.payload(image_path)
    require(type(payload) is bytes and len(payload) >= 33
        and payload[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
        and digest(payload) == dataset.files[image_path]["sha256"],
        "LOCAL_CORNER_SOURCE_CLEAN_BYTES")
    header = struct.unpack(">IIBBBBB", payload[16:29])
    require(list(header[:2]) == size and header[2:] == (8, 2, 0, 0, 0),
        "LOCAL_CORNER_SOURCE_CLEAN_RGB8_FRAME")
    return {"clean_sample_id": clean_row["sample_id"],
        "clean_image_sha256": digest(payload), "source_raster_size": list(size),
        "paper_size_mm": list(PAPER_MM),
        "source_semantic_sha256": dataset.files[view["semantic"]]["sha256"],
        "document_sha256": dataset.files[render["document"]]["sha256"],
        "engraving_sha256": dataset.files[render["engraving"]]["sha256"],
        "source_page_policy_sha256": canonical_digest(policy)}


def validate_child_source(dataset, row, capture):
    """Repeat source authority from the package, before decoded image replay."""
    require(type(capture) is dict and capture.get("preset") == PRESET,
        "LOCAL_CORNER_CHILD_PRESET")
    clean = dataset.by_id.get(row["clean_parent_id"])
    require(clean is not None and row["parent_id"] == clean["parent_id"]
        and all(row[key] == clean[key] for key in ("split", "split_family", "font_id", "page_id", "page_no"))
        and row.get("view_id") == clean.get("view_id"),
        "LOCAL_CORNER_CLEAN_PARENT_BINDING")
    binding = source_binding(dataset, clean)
    sheet = capture.get("sheet")
    require(type(sheet) is dict and [sheet.get("width_mm"), sheet.get("height_mm")] == PAPER_MM
        and canonical_digest(capture.get("source_frame_size")) == canonical_digest(binding["source_raster_size"])
        and capture.get("clean_image_sha256") == binding["clean_image_sha256"],
        "LOCAL_CORNER_SOURCE_FRAME_BINDING")
    return binding


def replay_pixels(dataset, row, capture, transform, paper_arrays, output_rgb, binding):
    """Decode the stored clean once and replay RGB/scalars through pure math."""
    import numpy as np
    from .sample import _array
    from .field_transport import project_fields
    from score_data_generator.optics.illumination_field import illumination_fields
    from score_data_generator.optics.filters import sensor_integrate

    clean = dataset.by_id[binding["clean_sample_id"]]
    clean_rgb = _array(dataset.payload(clean["roles"]["image"]), "RGB", binding["source_raster_size"])
    encoded = np.asarray(clean_rgb, dtype=np.float64) / 255.
    linear = np.where(encoded <= .04045, encoded / 12.92,
        ((encoded + .055) / 1.055) ** 2.4).astype(np.float32)
    del encoded, clean_rgb
    illumination = capture["optics"]["appearance"]["illumination"]
    fields = []
    if illumination is not None:
        h, w = linear.shape[:2]
        u = (np.arange(w, dtype=np.float64)[None, :] + .5) / w
        v = (np.arange(h, dtype=np.float64)[:, None] + .5) / h
        normals = transform.surface.normal_uv_arrays(u, v).astype(np.float32)
        if illumination["strength"]:
            visibility, gain = illumination_fields(illumination, normals, (h, w))
            linear = (linear * gain[..., None]).astype(np.float32)
            fields = [visibility.astype(np.float32), (gain / 2).astype(np.float32)]
        else:
            fields = [np.ones((h, w), np.float32), np.full((h, w), .5, np.float32)]
        del normals
    projected, coverage = project_fields((linear, *fields), transform)
    del linear, fields
    background = np.asarray((.20, .19, .17), dtype=np.float32)
    radiance = projected[0] + (1 - coverage)[..., None] * background
    signal = sensor_integrate(radiance, [transform.width, transform.height])
    saturation = np.any(signal >= 1, axis=2).astype(np.uint8) * 255
    final = np.clip(signal, 0, 1).astype(np.float32)
    srgb = np.where(final <= .0031308, final * 12.92,
        1.055 * final ** (1 / 2.4) - .055)
    replay = np.rint(srgb * 255).clip(0, 255).astype(np.uint8)
    require(output_rgb.shape == replay.shape and output_rgb.dtype == np.uint8,
        "LOCAL_CORNER_FINAL_RGB_FRAME")
    difference = np.abs(output_rgb.astype(np.int16) - replay.astype(np.int16))
    maximum = [int(value) for value in difference.max(axis=(0, 1))]
    require(max(maximum) <= 1, "LOCAL_CORNER_FINAL_RGB_PROXY")
    scalar_maxima = {}
    expected_fields = {"leaf_coverage": coverage, "sensor_saturation": saturation}
    if illumination is not None:
        expected_fields.update(zip(("illumination_direct_visibility", "illumination_gain_over_two"),
            projected[1:], strict=True))
    for name, field in expected_fields.items():
        expected = field if field.dtype == np.uint8 else np.rint(field * 255).clip(0, 255).astype(np.uint8)
        actual = paper_arrays.get(name)
        require(type(actual) is np.ndarray and actual.shape == expected.shape and actual.dtype == np.uint8,
            "LOCAL_CORNER_SCALAR_FRAME:" + name)
        maximum_scalar = int(np.max(np.abs(actual.astype(np.int16) - expected.astype(np.int16))))
        require(maximum_scalar == 0, "LOCAL_CORNER_SCALAR_REPLAY:" + name)
        scalar_maxima[name] = maximum_scalar
    return {"status": "ACTUAL_CLEAN_RGB_REPLAYED", "final_rgb_status": "FINAL_RGB_PROXY_REPLAYED",
        "clean_sample_id": binding["clean_sample_id"],
        "rgb_pixels_compared": int(output_rgb.shape[0] * output_rgb.shape[1]),
        "rgb_max_error_lsb_per_channel": maximum, "rgb_ceiling_lsb": 1,
        "scalar_max_error_lsb": scalar_maxima, "scalar_ceiling_lsb": 0,
        "exact_visible_glyph_ink": "NOT_COMPUTED", "calibrated_camera": "NOT_COMPUTED"}
