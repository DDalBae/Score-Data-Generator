"""Closed R8 final-engraving geometry policy; portable and native-free."""
from score_data_generator.contracts import canonical_sha256
from score_data_generator.notation.guitar_realization import REALIZED_GUITAR_SLUR_ALGORITHM

FINAL_SLUR_POLICY = "source-fragment-smooth-slur"
FINAL_SLUR_DIRECTIONS = ("source_side", "opposite_side", "nearest_space")
FINAL_SLUR_SWEEPS = 3
FINAL_SLUR_CLEARANCE_SPACES = .22
FINAL_SLUR_MAX_SHIFT_SPACES = 6.


def final_slur_policy(direction="source_side"):
    if direction not in FINAL_SLUR_DIRECTIONS:
        raise ValueError("UNKNOWN_FINAL_SLUR_DIRECTION")
    return {"policy_id": FINAL_SLUR_POLICY, "direction": direction,
        "max_geometry_sweeps": FINAL_SLUR_SWEEPS,
        "clearance_staff_spaces": FINAL_SLUR_CLEARANCE_SPACES,
        "max_shift_staff_spaces": FINAL_SLUR_MAX_SHIFT_SPACES}


def validate_final_slur_policy(policy):
    if (type(policy) is not dict or policy.get("direction") not in FINAL_SLUR_DIRECTIONS
            or canonical_sha256(policy) != canonical_sha256(final_slur_policy(policy["direction"]))):
        raise ValueError("UNBOUND_FINAL_SLUR_POLICY")


# Explicit new chart realization selects this display dependency. It is not a
# source/pitch algorithm and is omitted for every historical chart selection.
def realized_guitar_slur_policy(chart_selection, *, strategy=None):
    from score_data_generator.notation.guitar_realization import selected
    current = (strategy or {}).get("policy_id") == "instrumental-section-strategy-v1"
    return final_slur_policy("nearest_space") if selected(chart_selection) or current else None
