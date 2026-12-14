"""Pure declared percussion display vocabulary for source and portable consumers."""

KIT_MAP_ID = "omr-bounded-drum-kit-v1"
KIT = {
    "kick": (-4, "normal", "ordinary", 36),
    "snare": (0, "normal", "ordinary", 38),
    "closed_hi_hat": (4, "x", "closed", 42),
    "open_hi_hat": (4, "x", "open", 46),
    "cymbal": (6, "x", "ordinary", 49),
}
PERCUSSION_FAMILIES = ("percussion_single_line", "drumset")

METERED_KIT_MAP_ID = "omr-bounded-drum-kit-tom-v2"
METERED_KIT = {**KIT, "tom": (2, "normal", "ordinary", 48)}


def kit_mapping(policy_id):
    if policy_id == KIT_MAP_ID:
        return KIT
    if policy_id == METERED_KIT_MAP_ID:
        return METERED_KIT
    raise ValueError("UNDECLARED_PERCUSSION_KIT_MAP")
