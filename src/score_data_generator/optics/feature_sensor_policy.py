"""Explicit family requirements and conservative logical-grid proxy limits."""
from .feature_anchors import FAMILIES, _require

POLICY = "sensor-grid-feature-quality-v1"
MINIMUM_HEIGHT = {"dot": 2., "accidental": 6., "tuplet_digit": 6.,
    "beam_gap": 2., "lyric": 8., "tab_digit": 7.}
LIMITS = {"minimum_dark_cells": 2, "minimum_paper_cells": 6,
    "minimum_edge_pairs": 2, "minimum_absolute_contrast": .20,
    "minimum_detail_retention": .45, "minimum_separation_contrast": .20}


def normalize_feature_quality(value):
    _require(type(value) is dict and not set(value) - {"policy_id", "required_families"}
        and value.get("policy_id") == POLICY, "FEATURE_SENSOR_POLICY")
    required = value.get("required_families", [])
    _require(type(required) is list and all(type(f) is str and f in FAMILIES for f in required)
        and len(required) == len(set(required)), "FEATURE_REQUIRED_FAMILIES")
    return {"policy_id": POLICY, "required_families": [f for f in FAMILIES if f in required]}
