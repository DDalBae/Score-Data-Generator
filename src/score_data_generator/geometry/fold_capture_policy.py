"""Portable folded-capture catalog policy shared by admission and readers."""
from copy import deepcopy
import re
from score_data_generator.dataset.contract import require
from .fold_policy import POLICY, SMALL_POLICY, normalize_geometry

REQUEST = "omr_folded_page_capture_request_v1"
REQUEST_V2 = "omr_folded_page_capture_request_v2"
REQUEST_SMALL = "omr_small_corner_capture_request_v1"
REQUESTS = (REQUEST, REQUEST_V2, REQUEST_SMALL)
SAMPLING_V1 = "fold_directional_midpoint_quadrature_v1"
SAMPLING_V2 = "fold_subcell_midpoint_quadrature_v1"
PROFILE = "single-page-folds-v1"


def normalize_slot(slot, *, request_schema=REQUEST):
    require(request_schema in REQUESTS, "FOLD_REQUEST_SCHEMA")
    required = {"capture_id", "seed", "geometry"} | ({"sampling"} if request_schema == REQUEST_V2 else set())
    require(type(slot) is dict and set(slot) == required, "FOLD_SLOT_FIELDS")
    if request_schema == REQUEST_V2:
        require(type(slot["sampling"]) is dict and slot["sampling"] == {"policy_id": SAMPLING_V2}, "FOLD_SAMPLING_SELECTION")
    require(type(slot["capture_id"]) is str and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", slot["capture_id"]), "FOLD_SLOT_ID")
    require(type(slot["seed"]) is int and 0 <= slot["seed"] < 2**63, "FOLD_SLOT_SEED")
    geometry = normalize_geometry(slot["geometry"])
    require(geometry["policy_id"] == (SMALL_POLICY if request_schema == REQUEST_SMALL else POLICY),
        "FOLD_REQUEST_GEOMETRY_POLICY")
    return {**deepcopy(slot), "geometry": geometry}


def slot_sampling_policy(slot, *, request_schema=REQUEST):
    checked = normalize_slot(slot, request_schema=request_schema)
    return checked["sampling"]["policy_id"] if request_schema == REQUEST_V2 else SAMPLING_V1


def page_slots(plan, page):
    names = page.get("capture_ids", [s["capture_id"] for s in plan["captures"]])
    return [s for s in plan["captures"] if s["capture_id"] in names]


def planned_children(plan):
    return [p["sample_id"] + "." + s["capture_id"] for p in plan["pages"] for s in page_slots(plan, p)]
