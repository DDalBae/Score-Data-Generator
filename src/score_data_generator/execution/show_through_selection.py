"""Resolve an explicit backside against admitted clean source rows, never a path.

This is capture admission, separate from the public package reader's independent
validation.  The returned identity is built from the catalog, not the request.
"""
from hashlib import sha256
from io import BytesIO

from score_data_generator.dataset.contract import require
from score_data_generator.dataset.page_policy import page_size_mm, selected_page_policy


def resolve_show_through(source, front_row, slot):
    appearance = slot.get("optics", {}).get("appearance", {})
    policy = appearance.get("show_through")
    if policy is None:
        return None, None
    from score_data_generator.optics.paper_material_policy import (POLICY_SHOW_THROUGH_CORNER,
        supports_show_through_material)
    composition = slot.get("optics", {}).get("composition", {}).get("policy_id")
    require(slot.get("profile") == "single-page-optics-v1"
        and (slot.get("preset") == "flat_page"
            or composition == POLICY_SHOW_THROUGH_CORNER and slot.get("preset") == "local_corner_curl")
        and front_row["sample_id"] == front_row["clean_parent_id"], "SHOW_THROUGH_FRONT_SCOPE")
    backside = policy["backside"]
    donor_id = backside["clean_sample_id"]
    matches = [row for row in source.rows if row["sample_id"] == donor_id]
    require(len(matches) == 1, "SHOW_THROUGH_DONOR_MISSING_OR_AMBIGUOUS")
    donor = matches[0]
    require(donor["sample_id"] == donor["clean_parent_id"]
        and donor["roles"].get("transform") is None, "SHOW_THROUGH_DONOR_NOT_CLEAN")
    require(front_row["sample_id"] != donor_id, "SHOW_THROUGH_SELF_DONOR")
    parents = {parent["parent_id"]: parent for parent in source.parents}
    require(front_row["parent_id"] in parents and donor["parent_id"] in parents,
        "SHOW_THROUGH_PARENT_MISSING")
    front_parent, donor_parent = parents[front_row["parent_id"]], parents[donor["parent_id"]]
    require(front_row["parent_id"] != donor["parent_id"]
        and front_parent["source_content_sha256"] != donor_parent["source_content_sha256"]
        and front_parent["semantic_fingerprint"] != donor_parent["semantic_fingerprint"],
        "SHOW_THROUGH_SAME_MUSIC_SOURCE")
    require(front_row["split"] == donor["split"] == front_parent["split"] == donor_parent["split"],
        "SHOW_THROUGH_SPLIT_MISMATCH")
    require(front_row["split_family"] == front_parent["split_family"]
        and donor["split_family"] == donor_parent["split_family"],
        "SHOW_THROUGH_SPLIT_FAMILY_BINDING")
    if supports_show_through_material(slot.get('optics', {})):
        require(front_row.get('variant') == donor.get('variant') == 'clean'
            and front_row['roles'].get('transform') is None,
            'PAPER_MATERIAL_SHOW_THROUGH_CLEAN_SCOPE')
        require(front_row['split_family'] != donor['split_family'],
            'PAPER_MATERIAL_SHOW_THROUGH_DISTINCT_SOURCE_FAMILY')
    front_policy = selected_page_policy(front_parent, front_row.get("view_id"))
    donor_policy = selected_page_policy(donor_parent, donor.get("view_id"))
    front_size, donor_size = page_size_mm(front_policy), page_size_mm(donor_policy)
    require(front_policy["page_format"] == donor_policy["page_format"]
        and front_size == donor_size and front_row["raster_size"] == donor["raster_size"]
        and len(front_row["raster_size"]) == 2
        and all(type(n) is int and n > 0 for n in donor["raster_size"])
        and donor["raster_size"][0] * donor["raster_size"][1] <= 16_000_000,
        "SHOW_THROUGH_FRAME_MISMATCH")
    image_path = donor["roles"]["image"]
    front_image = front_row["roles"]["image"]
    require(image_path in source.files and front_image in source.files,
        "SHOW_THROUGH_CLEAN_IMAGE_MISSING")
    donor_sha = source.files[image_path]["sha256"]
    require(donor_sha == backside["clean_image_sha256"]
        and donor_sha != source.files[front_image]["sha256"],
        "SHOW_THROUGH_DONOR_IMAGE_DIGEST")
    binding = {"clean_sample_id": donor_id, "clean_image_sha256": donor_sha,
        "parent_id": donor["parent_id"], "source_origin_id": donor_parent["source_origin_id"],
        "split": donor["split"], "split_family": donor["split_family"],
        "page_id": donor["page_id"], "font_id": donor["font_id"], "page_no": donor["page_no"],
        "view_id": donor.get("view_id", "full_score"), "raster_size": donor["raster_size"],
        "paper_size_mm": donor_size}
    return binding, donor


def verified_donor_png(source, row, binding, *, neutral_required=False):
    """Recheck current bytes and the exact RGB8 PNG frame before worker use."""
    from PIL import Image
    path = row["roles"]["image"]
    data = source.read_payload(path)
    descriptor = source.files[path]
    require(len(data) == descriptor["size_bytes"] and sha256(data).hexdigest() == descriptor["sha256"]
        == binding["clean_image_sha256"], "SHOW_THROUGH_DONOR_BYTES_CHANGED")
    with Image.open(BytesIO(data)) as image:
        require(image.format == "PNG" and image.mode == "RGB"
            and list(image.size) == binding["raster_size"], "SHOW_THROUGH_DONOR_RGB8_FRAME")
        image.load()
        if neutral_required:
            import numpy as np
            from score_data_generator.optics.paper_aging_field import require_neutral_rgb8
            require_neutral_rgb8(np.asarray(image), binding['raster_size'])
    return data
