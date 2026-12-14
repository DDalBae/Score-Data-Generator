"""Portable identities and payload roles for explicit multi-page book scenes.

A scene is not an ordinary single-page sample. Its ordered leaves reference
distinct accepted pages in one source/view/font and retain separate truth.
"""
from __future__ import annotations

import re

from .contract import MASK_ROLES, canonical_digest, require

SCENE_PACKAGE = "omr_portable_scene_dataset_v1"
SCENE_PRODUCT = "omr_clean_capture_scene_product_v1"
SCENE_SOURCE = "accepted_clean_capture_scene_source_v1"
SCENE_GEOMETRY = "omr_book_scene_geometry_v1"
SCENE_ROLES = ("image", "geometry", "surface_id", "coverage", "boundary_ignore")
PAGE_ROLES = ("truth", "staff_metadata", *MASK_ROLES)
PARTIAL_SCENE_ROLES = (*SCENE_ROLES,"directional_light_visibility")
GEOMETRIC_VISIBILITY_ROLES = ("geometrically_visible_page_coverage","geometrically_visible_staff_coverage")


def scene_paths(scenes):
    paths = set()
    for scene in scenes:
        paths.update(scene["roles"].values())
        for page in scene["pages"]:
            paths.update(page["roles"].values())
            paths.update(page["appearance"].values())
            paths.update(page.get("geometric_visibility",{}).values())
            paths.add(page["crop"]["image"])
    return paths


def scene_counts(scenes, files):
    images = [s["roles"]["image"] for s in scenes]
    crops = [p["crop"]["image"] for s in scenes for p in s["pages"]]
    return {"raw_scenes": len(scenes), "page_crops": len(crops),
        "scene_pages": sum(len(s["pages"]) for s in scenes),
        "scene_staff_masks": sum(len(s["pages"]) * len(MASK_ROLES) for s in scenes),
        "scene_visibility_arrays": sum(len(s["roles"])-2+sum(len(p.get("geometric_visibility",{})) for p in s["pages"]) for s in scenes),
        "scene_material_arrays": sum(len(p["appearance"]) for s in scenes for p in s["pages"]),
        "scene_score_png_bytes": sum(files[p]["size_bytes"] for p in (*images, *crops))}


def validate_scene_rows(scenes, parents, rows, files, *, max_image_pixels=16_000_000, plan=None):
    """Check source ownership, page order and every scene-only file reference."""
    require(type(scenes) is list and 1 <= len(scenes) <= 32, "SCENE_COUNT_BOUND")
    parent_map = {p["parent_id"]: p for p in parents}
    by_id = {r["sample_id"]: r for r in rows}
    seen = set()
    for scene in scenes:
        partial="capture_policy" in scene
        from score_data_generator.geometry.scene_policy import PARTIAL_SCENE_POLICY
        require(type(scene) is dict and set(scene) == {"scene_id", "parent_id", "split_family",
            "split", "font_id", "view_id", "raster_size", "roles", "pages"} | ({"capture_policy"} if partial else set()), "SCENE_ROW_SCHEMA")
        require(not partial or scene["capture_policy"]==PARTIAL_SCENE_POLICY,"SCENE_CAPTURE_POLICY")
        identity = scene["scene_id"]
        require(type(identity) is str and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", identity)
            and identity not in seen, "SCENE_IDENTITY")
        seen.add(identity)
        parent = parent_map.get(scene["parent_id"])
        require(parent is not None and all(scene[k] == parent[k] for k in ("split", "split_family")),
            "SCENE_SOURCE_SPLIT")
        from .views_graph import selected_view
        view = selected_view(parent, scene["view_id"])
        renders = [r for r in view["renders"] if r["font_id"] == scene["font_id"]]
        require(len(renders) == 1, "SCENE_SOURCE_FONT")
        size = scene["raster_size"]
        require(type(size) is list and len(size) == 2 and all(type(v) is int and v >= 2 for v in size)
            and size[0] * size[1] <= max_image_pixels, "SCENE_RASTER_BOUND")
        scene_roles=PARTIAL_SCENE_ROLES if partial else SCENE_ROLES
        require(type(scene["roles"]) is dict and set(scene["roles"]) == set(scene_roles), "SCENE_ROLES")
        prefix = "samples/" + scene["parent_id"] + "/scenes/" + identity + "/"
        pages = scene["pages"]
        require(type(pages) is list and len(pages) == 2, "BOOK_SCENE_TWO_LEAVES")
        order = []
        for index, page in enumerate(pages):
            require(type(page) is dict and set(page) == {"page_id", "page_no", "clean_sample_id",
                "clean_image_sha256", "surface_id", "roles", "appearance", "crop"} | ({"geometric_visibility"} if partial else set()), "SCENE_PAGE_SCHEMA")
            if partial:
                require(type(page["geometric_visibility"]) is dict and set(page["geometric_visibility"])==set(GEOMETRIC_VISIBILITY_ROLES),
                    "SCENE_GEOMETRIC_VISIBILITY_ROLES")
            require(page["surface_id"] == index + 1, "SCENE_SURFACE_PAGE_ORDER")
            clean = by_id.get(page["clean_sample_id"])
            require(clean is not None and clean["sample_id"] == clean["clean_parent_id"]
                and all(clean[k] == scene[k] for k in ("parent_id", "split_family", "split", "font_id"))
                and clean.get("view_id", "full_score") == scene["view_id"], "SCENE_CLEAN_LINEAGE")
            require(all(clean[k] == page[k] for k in ("page_id", "page_no"))
                and files[clean["roles"]["image"]]["sha256"] == page["clean_image_sha256"], "SCENE_CLEAN_CONTENT")
            require(type(page["roles"]) is dict and set(page["roles"]) == set(PAGE_ROLES), "SCENE_PAGE_ROLES")
            from score_data_generator.materials.policy import SHEET_ARRAY_ROLES
            require(type(page["appearance"]) is dict and set(page["appearance"]) == set(SHEET_ARRAY_ROLES) | {"leaf_coverage"},
                "SCENE_MATERIAL_ROLES")
            crop = page["crop"]
            require(type(crop) is dict and set(crop) == {"image", "box_xyxy"}, "SCENE_CROP_SCHEMA")
            box = crop["box_xyxy"]
            require(type(box) is list and len(box) == 4 and all(type(v) is int for v in box)
                and 0 <= box[0] < box[2] <= size[0] and 0 <= box[1] < box[3] <= size[1], "SCENE_CROP_FRAME")
            order.append(page["page_id"])
        source_order = renders[0]["page_order"]
        require(order[0] != order[1] and order[0] in source_order
            and source_order[source_order.index(order[0]):source_order.index(order[0]) + 2] == order,
            "SCENE_ACTUAL_ADJACENT_PAGE_ORDER")
        paths = scene_paths([scene])
        require(len(paths) == len(scene_roles) + sum(len(PAGE_ROLES) + len(p["appearance"]) + len(p.get("geometric_visibility",{})) + 1 for p in pages), "SCENE_ROLE_ALIAS")
        json_paths = {scene["roles"]["geometry"], *(p["roles"][k] for p in pages for k in ("truth", "staff_metadata"))}
        for path in paths:
            require(type(path) is str and path.startswith(prefix) and path in files, "SCENE_PAYLOAD_REFERENCE")
            require(files[path]["media_type"] == ("application/json" if path in json_paths else "image/png"),
                "SCENE_PAYLOAD_MEDIA")
    if plan is not None:
        require(len(plan) == len(scenes) and [p["scene_id"] for p in plan] == [s["scene_id"] for s in scenes],
            "SCENE_PLANNED_MEMBERSHIP")
        for expected, actual in zip(plan, scenes, strict=True):
            require(actual.get("capture_policy")==expected.get("capture_policy",{}).get("policy_id"),"SCENE_REQUEST_CAPTURE_POLICY")
            require(expected["pages"] == [{"sample_id": p["clean_sample_id"],
                "clean_image_sha256": p["clean_image_sha256"]} for p in actual["pages"]], "SCENE_REQUEST_PAGE_BINDING")
    return scene_paths(scenes)


def validate_scene_provenance(source, parents):
    from .capture_source import CAPTURE_SOURCE, validate_capture_provenance
    require(type(source) is dict and set(source) == {"kind", "base", "scene_plan", "scene_plan_sha256",
        "scene_rows_sha256", "native_generation_loads"} and source["kind"] == SCENE_SOURCE,
        "SCENE_SOURCE_SCHEMA")
    require(source["base"].get("kind") == CAPTURE_SOURCE and source["native_generation_loads"] == 0,
        "SCENE_SOURCE_SCOPE")
    require(source["base"].get("capture_plan", {}).get("profile") != "single-page-optics-v1",
        "SINGLE_PAGE_SCENE_WRAPPER_FORBIDDEN")
    validate_capture_provenance(source["base"], parents)
    require(type(source["scene_plan"]) is list and 1 <= len(source["scene_plan"]) <= 16, "SCENE_PLAN_COUNT")
    from score_data_generator.geometry.scene_policy import normalize_scene_plan
    require([normalize_scene_plan(p) for p in source["scene_plan"]] == source["scene_plan"], "SCENE_PLAN_CANONICAL_POLICY")
    require(source["scene_plan_sha256"] == canonical_digest(source["scene_plan"]), "SCENE_PLAN_DIGEST")


def validate_scene_provenance_rows(source, scenes, parents, rows, files, **kwargs):
    validate_scene_provenance(source, parents)
    require(source["scene_rows_sha256"] == canonical_digest(scenes), "SCENE_ROWS_BINDING")
    return validate_scene_rows(scenes, parents, rows, files, plan=source["scene_plan"], **kwargs)
