"""Pure admission of the historical clean-capture request wire."""
from copy import deepcopy
import re
from score_data_generator.dataset.contract import require
from score_data_generator.dataset.source_set import parse_source_selections


def validate_request(value):
    from .fold_request import REQUESTS as FOLD_REQUESTS
    if type(value) is dict and value.get("schema_version") in FOLD_REQUESTS:
        from .fold_request import validate_request as validate_fold_request
        return validate_fold_request(value)
    from score_data_generator.optics.capture_policy import REQUEST
    if type(value) is dict and value.get("schema_version") == REQUEST:
        return _single_page_request(value)
    return _legacy_request(value)


def _legacy_request(value):
    require(type(value) is dict and set(value) == {"schema_version", "sources", "pages", "captures",
        "retain_existing_children", "budgets"} and value["schema_version"] == "omr_clean_capture_request_v1",
        "CLEAN_CAPTURE_REQUEST_SCHEMA")
    parse_source_selections(value["sources"])
    require(len(value["sources"]) <= 96 and type(value["retain_existing_children"]) is bool, "CLEAN_CAPTURE_SOURCE_BOUND")
    pages = value["pages"]
    require(type(pages) is list and 1 <= len(pages) <= 96 and len({p["sample_id"] for p in pages}) == len(pages),
        "CLEAN_CAPTURE_PAGE_BOUND")
    for page in pages:
        require(type(page) is dict and set(page) == {"sample_id", "clean_image_sha256"}
            and type(page["sample_id"]) is str and re.fullmatch(r"[a-f0-9]{64}", page["clean_image_sha256"]),
            "CLEAN_CAPTURE_PAGE_SELECTION")
    captures = value["captures"]
    require(type(captures) is list and 1 <= len(captures) <= 16, "CLEAN_CAPTURE_SLOT_BOUND")
    ids = set()
    for slot in captures:
        require(type(slot) is dict and {"capture_id", "preset", "severity", "seed"} <= set(slot)
            and set(slot) <= {"capture_id", "preset", "severity", "seed", "view", "liquids", "ink_attenuation", "material_policy", "sheet", "material"},
            "CLEAN_CAPTURE_SLOT_SCHEMA")
        name = slot["capture_id"]
        require(type(name) is str and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name)
            and name not in ids, "CLEAN_CAPTURE_SLOT_ID")
        ids.add(name)
        require(type(slot["seed"]) is int and 0 <= slot["seed"] < 2**63, "CLEAN_CAPTURE_SEED")
        # Reuse the pure request boundary. Building a fictitious page surface
        # here duplicated the costly topology work before the actual clean size
        # was known; real dimensional/inverse checks remain in build_child.
        from score_data_generator.planning.grouped_request import capture_v2
        checked = capture_v2({"mode": "explicit_list", "children_per_clean": 1,
            "specs": [{k: v for k, v in slot.items() if k != "seed"}]})["specs"][0]
        from score_data_generator.degradation.paper_spec import LIQUID_EFFECTS
        require(slot["preset"] not in LIQUID_EFFECTS or not checked.get("liquids")
            or slot["preset"] in {liquid["effect"] for liquid in checked["liquids"]}, "CLEAN_CAPTURE_NAMED_LIQUID_REQUIRED")
    budgets = value["budgets"]
    require(type(budgets) is dict and set(budgets) == {"max_clean_pages", "max_images", "max_payload_bytes"},
        "CLEAN_CAPTURE_BUDGET_SCHEMA")
    for key, high in (("max_clean_pages", 512), ("max_images", 2048), ("max_payload_bytes", 2_500_000_000)):
        require(type(budgets[key]) is int and 1 <= budgets[key] <= high, "CLEAN_CAPTURE_BUDGET")
    require(len(pages) * (len(captures) + 1) <= budgets["max_images"], "CLEAN_CAPTURE_REQUEST_IMAGE_BUDGET")
    return deepcopy(value)


def _single_page_request(value):
    from score_data_generator.optics.capture_policy import PROFILE, normalize_slot, planned_children
    require(set(value) == {"schema_version", "profile", "sources", "pages", "captures",
        "retain_existing_children", "budgets"} and value["profile"] == PROFILE,
        "SINGLE_PAGE_UNKNOWN_OR_INCOMPATIBLE_REQUEST_FIELD")
    parse_source_selections(value["sources"])
    require(len(value["sources"]) <= 96 and value["retain_existing_children"] is False,
        "SINGLE_PAGE_REQUIRES_CLEAN_ONLY_REUSE_NO_LEGACY_SCENE_CHILDREN")
    slots = value["captures"]
    # The new explicit optics policy admits a larger sparse catalog for same-map
    # one-factor studies. Historical v1 requests retain their exact 16-slot cap.
    new_catalog=type(slots) is list and all(type(slot) is dict and type(slot.get('optics')) is dict
        and slot['optics'].get('policy_id')=='single-page-optics-v2' for slot in slots)
    require(type(slots) is list and 1 <= len(slots) <= (32 if new_catalog else 16), "CLEAN_CAPTURE_SLOT_BOUND")
    normalized, ids = [], set()
    for slot in slots:
        require(type(slot) is dict and {"capture_id", "preset", "severity", "seed"} <= set(slot),
            "CLEAN_CAPTURE_SLOT_SCHEMA")
        name = slot["capture_id"]
        require(type(name) is str and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name)
            and name not in ids, "CLEAN_CAPTURE_SLOT_ID")
        require(type(slot["seed"]) is int and 0 <= slot["seed"] < 2**63, "CLEAN_CAPTURE_SEED")
        optics = slot.get("optics")
        if (type(optics) is dict and type(optics.get("composition")) is dict):
            from score_data_generator.optics.paper_material_policy import (
                supports_show_through_material, validate_show_through_raw_optics)
            if supports_show_through_material(optics):
                validate_show_through_raw_optics(optics)
        ids.add(name)
        normalized.append(normalize_slot(slot))
    pages = value["pages"]
    require(type(pages) is list and 1 <= len(pages) <= 96, "CLEAN_CAPTURE_PAGE_BOUND")
    seen = set()
    for page in pages:
        require(type(page) is dict and {"sample_id", "clean_image_sha256"} <= set(page)
            and set(page) <= {"sample_id", "clean_image_sha256", "capture_ids"}, "CLEAN_CAPTURE_PAGE_SELECTION")
        require(type(page["sample_id"]) is str and page["sample_id"] not in seen
            and type(page["clean_image_sha256"]) is str
            and re.fullmatch(r"[a-f0-9]{64}", page["clean_image_sha256"]), "CLEAN_CAPTURE_PAGE_SELECTION")
        seen.add(page["sample_id"])
        chosen = page.get("capture_ids", list(ids))
        require(type(chosen) is list and bool(chosen) and all(type(k) is str for k in chosen)
            and len(set(chosen)) == len(chosen) and set(chosen) <= ids, "SINGLE_PAGE_SELECTED_CAPTURE_IDS")
    budgets = value["budgets"]
    limits = {"max_clean_pages": 512, "max_images": 2048, "max_payload_bytes": 2_500_000_000}
    require(type(budgets) is dict and set(budgets) == set(limits), "CLEAN_CAPTURE_BUDGET_SCHEMA")
    require(all(type(budgets[k]) is int and 1 <= budgets[k] <= v for k, v in limits.items()), "CLEAN_CAPTURE_BUDGET")
    require(len(pages) + len(planned_children(value)) <= budgets["max_images"], "CLEAN_CAPTURE_REQUEST_IMAGE_BUDGET")
    return {**deepcopy(value), "captures": normalized}

