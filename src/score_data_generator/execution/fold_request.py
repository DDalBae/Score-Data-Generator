"""Closed public folded-page request; old capture catalogs keep their limits."""
from copy import deepcopy
import re

from score_data_generator.dataset.contract import require
from score_data_generator.dataset.source_set import parse_source_selections
from score_data_generator.geometry.fold_capture_policy import REQUEST, REQUEST_V2, REQUESTS, PROFILE, normalize_slot, page_slots, planned_children


def validate_request(value):
    require(type(value) is dict and set(value) == {"schema_version", "profile", "sources", "pages", "captures",
        "retain_existing_children", "budgets"} and value["schema_version"] in REQUESTS
        and value["profile"] == PROFILE and value["retain_existing_children"] is False, "FOLD_REQUEST_FIELDS")
    parse_source_selections(value["sources"])
    require(len(value["sources"]) <= 96, "FOLD_SOURCE_BOUND")
    require(type(value["captures"]) is list and 1 <= len(value["captures"]) <= 32, "FOLD_SLOT_BOUND")
    slots = [normalize_slot(s, request_schema=value["schema_version"]) for s in value["captures"]]
    names = [s["capture_id"] for s in slots]
    require(len(set(names)) == len(names), "FOLD_DUPLICATE_SLOT")
    require(type(value["pages"]) is list and 1 <= len(value["pages"]) <= 96, "FOLD_PAGE_BOUND")
    ids = set()
    for page in value["pages"]:
        require(type(page) is dict and {"sample_id", "clean_image_sha256"} <= set(page)
            and set(page) <= {"sample_id", "clean_image_sha256", "capture_ids"}, "FOLD_PAGE_FIELDS")
        require(type(page["sample_id"]) is str and page["sample_id"] not in ids
            and type(page["clean_image_sha256"]) is str and re.fullmatch("[a-f0-9]{64}", page["clean_image_sha256"]), "FOLD_PAGE_ID")
        ids.add(page["sample_id"])
        chosen = page.get("capture_ids", names)
        require(type(chosen) is list and bool(chosen) and all(type(s) is str for s in chosen)
            and len(set(chosen)) == len(chosen) and set(chosen) <= set(names), "FOLD_PAGE_SLOTS")
    limits = {"max_clean_pages": 512, "max_images": 2048, "max_payload_bytes": 2_500_000_000}
    budgets = value["budgets"]
    require(type(budgets) is dict and set(budgets) == set(limits)
        and all(type(budgets[k]) is int and 1 <= budgets[k] <= v for k, v in limits.items()), "FOLD_BUDGET")
    checked = {**deepcopy(value), "captures": slots}
    require(len(ids) <= budgets["max_clean_pages"] and len(ids) + len(planned_children(checked)) <= budgets["max_images"], "FOLD_IMAGE_BUDGET")
    return checked
