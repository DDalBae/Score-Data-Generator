"""Explicit adjacent-page scene requests; ordinary capture fields stay intact."""
from __future__ import annotations

from copy import deepcopy
import math
import re

from score_data_generator.materials.policy import normalize_sheet_material

SCENE_REQUEST = "omr_clean_capture_request_v2"
PARTIAL_SCENE_POLICY = "book-shadow-partial-v1"


def normalize_capture_policy(value):
    """Explicit optics/occlusion; absence still selects the historical scene."""
    if type(value) is not dict or set(value) - {"policy_id", "cast_shadow", "cover_occlusion"}:
        raise ValueError("SCENE_CAPTURE_POLICY_FIELDS")
    result = {"policy_id": PARTIAL_SCENE_POLICY, "cast_shadow": True,
        "cover_occlusion": {"side": "none", "width_mm": 40., "clearance_mm": 8.}} | deepcopy(value)
    if result["policy_id"] != PARTIAL_SCENE_POLICY or type(result["cast_shadow"]) is not bool:
        raise ValueError("SCENE_CAPTURE_POLICY_VALUE")
    cover = result["cover_occlusion"]
    if type(cover) is not dict or set(cover) - {"side", "width_mm", "clearance_mm"}:
        raise ValueError("SCENE_COVER_OCCLUSION_FIELDS")
    cover = {"side": "none", "width_mm": 40., "clearance_mm": 8.} | cover
    if type(cover["side"]) is not str or cover["side"] not in {"none", "left", "right"}:
        raise ValueError("SCENE_COVER_OCCLUSION_SIDE")
    cover["width_mm"] = _number(cover["width_mm"], 20, 65, "COVER_WIDTH")
    cover["clearance_mm"] = _number(cover["clearance_mm"], 3, 20, "COVER_CLEARANCE")
    result["cover_occlusion"] = cover
    return result


def _number(value, low, high, name):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("SCENE_REQUEST_" + name)
    return float(value)


def normalize_scene_request(value):
    ordinary = {"sources", "pages", "captures", "retain_existing_children", "budgets"}
    if type(value) is not dict or set(value) != ordinary | {"schema_version", "scenes"} or value["schema_version"] != SCENE_REQUEST:
        raise ValueError("SCENE_REQUEST_SCHEMA")
    scenes = value["scenes"]
    if type(scenes) is not list or not 1 <= len(scenes) <= 16:
        raise ValueError("SCENE_REQUEST_COUNT")
    result = deepcopy(value)
    result["scenes"] = []
    names = set()
    for scene in scenes:
        if type(scene) is not dict or not {"scene_id", "pages", "seed"} <= set(scene) <= {
                "scene_id", "pages", "seed", "severity", "book", "camera", "material", "capture_policy"}:
            raise ValueError("SCENE_REQUEST_FIELDS")
        name, pages, seed = scene["scene_id"], scene["pages"], scene["seed"]
        if type(name) is not str or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name) or name in names:
            raise ValueError("SCENE_REQUEST_ID")
        names.add(name)
        if type(pages) is not list or len(pages) != 2:
            raise ValueError("SCENE_REQUEST_PAIR")
        for page in pages:
            if type(page) is not dict or set(page) != {"sample_id", "clean_image_sha256"} or type(page["sample_id"]) is not str or type(page["clean_image_sha256"]) is not str or not re.fullmatch(r"[a-f0-9]{64}", page["clean_image_sha256"]):
                raise ValueError("SCENE_REQUEST_CLEAN_BINDING")
        if pages[0]["sample_id"] == pages[1]["sample_id"] or type(seed) is not int or not 0 <= seed < 2**63:
            raise ValueError("SCENE_REQUEST_DISTINCT_PAGES_OR_SEED")
        severity = scene.get("severity", "strong")
        if severity not in {"strong", "dramatic"}:
            raise ValueError("SCENE_REQUEST_SEVERITY")
        book = scene.get("book", {})
        book_defaults = {"opening_angle_degrees": 140., "left_stack_mm": 14., "right_stack_mm": 26.,
            "gutter_width_mm": 18., "free_edge_lift_mm": 5.}
        if type(book) is not dict or set(book) - set(book_defaults):
            raise ValueError("SCENE_REQUEST_BOOK")
        book = book_defaults | book
        book_bounds = {"opening_angle_degrees": (115, 170), "left_stack_mm": (3, 45),
            "right_stack_mm": (3, 45), "gutter_width_mm": (8, 35), "free_edge_lift_mm": (0, 12)}
        book = {k: _number(v, *book_bounds[k], k) for k, v in book.items()}
        camera = scene.get("camera", {})
        camera_defaults = {"yaw_degrees": -5., "pitch_degrees": 10., "distance_mm": 1200., "padding_mm": 12.}
        if type(camera) is not dict or set(camera) - set(camera_defaults):
            raise ValueError("SCENE_REQUEST_CAMERA")
        camera = camera_defaults | camera
        camera_bounds = {"yaw_degrees": (-12, 12), "pitch_degrees": (-15, 15),
            "distance_mm": (900, 2200), "padding_mm": (6, 25)}
        camera = {k: _number(v, *camera_bounds[k], k) for k, v in camera.items()}
        result["scenes"].append({"scene_id": name, "pages": deepcopy(pages), "seed": seed,
            "severity": severity, "book": book, "camera": camera,
            "material": normalize_sheet_material(scene.get("material"))})
        if "capture_policy" in scene:
            result["scenes"][-1]["capture_policy"] = normalize_capture_policy(scene["capture_policy"])
    return result


def ordinary_request(value):
    return {"schema_version": "omr_clean_capture_request_v1", **{k: deepcopy(v) for k, v in value.items()
        if k not in {"schema_version", "scenes"}}}


def normalize_scene_plan(value):
    """Use the same pure scene admission for a portable stored plan."""
    wrapper = {"schema_version":SCENE_REQUEST,"sources":[],"pages":[],"captures":[],
        "retain_existing_children":False,"budgets":{},"scenes":[value]}
    return normalize_scene_request(wrapper)["scenes"][0]
