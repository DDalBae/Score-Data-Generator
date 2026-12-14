"""Independent donor joins and actual package replay for source-paper attenuation.

Metadata checks stay portable. Decoded replay uses only a verified donor payload,
the shared pure source-paper primitive and portable geometry arithmetic; it never
asks a capture producer for expected pixels.
"""
from __future__ import annotations

import hashlib

from .contract import canonical_digest, require
from .page_policy import page_size_mm, selected_page_policy


SCOPE = "source_paper_attenuation_proxy_not_donor_glyph_or_visible_ink"
BINDING_KEYS = {"clean_sample_id", "clean_image_sha256", "parent_id", "source_origin_id",
    "split", "split_family", "page_id", "font_id", "page_no", "view_id",
    "raster_size", "paper_size_mm"}


def expected_donor_binding(front_row, selected, parents, rows, files, *, distinct_family=False):
    """Derive the dependency from clean catalog records, never the receipt.

    The caller supplies an actual front clean row and the normalized P3 policy.
    This function performs no image decode and is safe in Portable metadata reads.
    """
    require(front_row["sample_id"] == front_row["clean_parent_id"]
        and front_row["roles"]["transform"] is None, "SHOW_THROUGH_FRONT_NOT_CLEAN")
    backside = selected["backside"]
    donor_id = backside["clean_sample_id"]
    donor = rows.get(donor_id)
    require(donor is not None, "SHOW_THROUGH_DONOR_CLOSURE")
    require(donor["sample_id"] == donor["clean_parent_id"]
        and donor["roles"]["transform"] is None
        and donor.get("variant") == "clean", "SHOW_THROUGH_DONOR_NOT_CLEAN")
    require(donor_id != front_row["sample_id"] and donor["parent_id"] != front_row["parent_id"],
        "SHOW_THROUGH_SELF_OR_SAME_PARENT")
    front_parent = parents.get(front_row["parent_id"])
    donor_parent = parents.get(donor["parent_id"])
    require(front_parent is not None and donor_parent is not None
        and type(donor_parent.get("source_origin_id")) is str,
        "SHOW_THROUGH_PARENT_CLOSURE")
    require(front_parent.get("source_content_sha256") != donor_parent.get("source_content_sha256")
        and front_parent.get("semantic_fingerprint") != donor_parent.get("semantic_fingerprint")
        and front_parent["semantic"] != donor_parent["semantic"]
        and files[front_parent["semantic"]]["sha256"] != files[donor_parent["semantic"]]["sha256"],
        "SHOW_THROUGH_SAME_MUSIC")
    require(front_row["split"] == donor["split"] == front_parent["split"] == donor_parent["split"]
        and front_row["split_family"] == front_parent["split_family"]
        and donor["split_family"] == donor_parent["split_family"], "SHOW_THROUGH_SPLIT")
    if distinct_family:
        require(front_row.get('variant') == 'clean', 'PAPER_MATERIAL_SHOW_THROUGH_CLEAN_SCOPE')
        require(front_row['split_family'] != donor['split_family'],
            'PAPER_MATERIAL_SHOW_THROUGH_DISTINCT_SOURCE_FAMILY')
    front_policy = selected_page_policy(front_parent, front_row.get("view_id"))
    donor_policy = selected_page_policy(donor_parent, donor.get("view_id"))
    require(front_policy is not None and donor_policy is not None
        and front_policy["page_format"] == donor_policy["page_format"],
        "SHOW_THROUGH_PHYSICAL_FRAME")
    front_paper, donor_paper = page_size_mm(front_policy), page_size_mm(donor_policy)
    require(front_paper == donor_paper and front_row["raster_size"] == donor["raster_size"]
        and donor["raster_size"][0] * donor["raster_size"][1] <= 16_000_000,
        "SHOW_THROUGH_FRAME")
    front_path, donor_path = front_row["roles"]["image"], donor["roles"]["image"]
    require(front_path in files and donor_path in files, "SHOW_THROUGH_IMAGE_CLOSURE")
    donor_sha = files[donor_path]["sha256"]
    require(donor_sha == backside["clean_image_sha256"]
        and donor_sha != files[front_path]["sha256"], "SHOW_THROUGH_IMAGE_IDENTITY")
    return {"clean_sample_id": donor_id, "clean_image_sha256": donor_sha,
        "parent_id": donor["parent_id"], "source_origin_id": donor_parent["source_origin_id"],
        "split": donor["split"], "split_family": donor["split_family"],
        "page_id": donor["page_id"], "font_id": donor["font_id"], "page_no": donor["page_no"],
        "view_id": donor.get("view_id", "full_score"), "raster_size": donor["raster_size"],
        "paper_size_mm": donor_paper}


def validate_metadata_binding(dataset, row, capture):
    """Check current child, plan, receipt and donor catalog before pixel reads."""
    selected = capture["optics"]["appearance"].get("show_through")
    if selected is None:
        require("show_through_source_binding" not in capture, "SHOW_THROUGH_UNREQUESTED_BINDING")
        return None
    front = dataset.by_id.get(row["clean_parent_id"])
    require(front is not None and row["parent_id"] == front["parent_id"],
        "SHOW_THROUGH_FRONT_CLOSURE")
    from score_data_generator.optics.paper_material_policy import supports_show_through_material
    new_material = supports_show_through_material(capture['optics'])
    expected = expected_donor_binding(front, selected, dataset.parents, dataset.by_id, dataset.files,
        distinct_family=new_material)
    binding = capture.get("show_through_source_binding")
    require(type(binding) is dict and set(binding) == BINDING_KEYS
        and canonical_digest(binding) == canonical_digest(expected), "SHOW_THROUGH_SOURCE_BINDING")
    component = capture["appearance_parameters"]["components"].get("show_through")
    require(type(component) is dict and canonical_digest(component.get("source_binding")) == canonical_digest(expected),
        "SHOW_THROUGH_RECEIPT_SOURCE_BINDING")
    return expected


def replay_show_through(dataset, row, capture, stored, transform):
    """Recompute and compare every stored target pixel from actual donor bytes."""
    import io
    import numpy as np
    from PIL import Image
    from score_data_generator.optics.show_through_field import source_attenuation

    binding = validate_metadata_binding(dataset, row, capture)
    require(binding is not None, "SHOW_THROUGH_REPLAY_REQUEST")
    donor = dataset.by_id[binding["clean_sample_id"]]
    payload = dataset.payload(donor["roles"]["image"])
    require(hashlib.sha256(payload).hexdigest() == binding["clean_image_sha256"],
        "SHOW_THROUGH_DONOR_ACTUAL_CONTENT")
    with Image.open(io.BytesIO(payload)) as image:
        require(image.format == "PNG" and image.mode == "RGB"
            and list(image.size) == binding["raster_size"], "SHOW_THROUGH_DONOR_PNG_FRAME")
        donor_rgb = np.asarray(image, dtype=np.uint8)
    from score_data_generator.optics.paper_material_policy import supports_show_through_material
    if supports_show_through_material(capture['optics']):
        from score_data_generator.optics.paper_aging_field import require_neutral_rgb8
        require_neutral_rgb8(donor_rgb, binding['raster_size'])
    field, settings = source_attenuation(donor_rgb, capture["optics"]["appearance"]["show_through"],
        binding["paper_size_mm"])
    component = capture["appearance_parameters"]["components"]["show_through"]
    require(canonical_digest(component["settings"]) == canonical_digest(settings),
        "SHOW_THROUGH_ACTUAL_SETTINGS")
    require(hashlib.sha256(field.astype("<f4", copy=False).tobytes(order="C")).hexdigest()
        == component["source_field_sha256"], "SHOW_THROUGH_ACTUAL_SOURCE_FIELD")
    projected = _project_scalar(field, transform)
    encoded = np.rint(projected * 255).clip(0, 255).astype(np.uint8)
    require(np.array_equal(encoded, stored), "SHOW_THROUGH_ACTUAL_PROJECTED_FIELD")
    return {"status": "ACTUAL_FIELD_REPLAYED", "donor_clean_sample_id": binding["clean_sample_id"],
        "source_field_sha256": component["source_field_sha256"], "projected_pixels": int(encoded.size),
        "final_rgb_physics_replayed": False, "exact_visible_glyph_ink": "NOT_COMPUTED"}


from .field_transport import project_scalar as _project_scalar
