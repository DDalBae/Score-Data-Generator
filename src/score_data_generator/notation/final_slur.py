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


def realized_guitar_tab(graph):
    """Actual source-owned two-voice guitar TAB, independent of pitch strategy."""
    tab = graph.get("tablature") or {}
    chart = tab.get("harmony_chart") or {}
    strategy = (graph.get('composition_strategy') or {}).get('selection')
    if realized_guitar_slur_policy(chart.get('policy'), strategy=strategy) is None:
        return False
    parts, staves, voices = (graph.get(key, ()) for key in ("parts", "staves", "voices"))
    if (len(parts) != 1 or parts[0].get("instrument_id") != "guitar"
            or len(staves) != 1 or len(voices) != 2):
        return False
    part_id = parts[0].get("part_id")
    projection = graph.get("view_projection") or {}
    return (staves[0].get("coordinate_policy") == "tablature_string_lines"
        and staves[0].get("line_count") == 6
        and tab.get("policy_id") == "modern-string-tab-v2"
        and tab.get("view_kind") == "tablature"
        and projection.get("kind") == "part_view"
        and projection.get("selected_part_ids") == [part_id]
        and projection.get("source_part_ids") == [part_id]
        and (not chart or chart['policy'].get('part_id') == part_id))


def tab_anchor_beams(relation, events):
    """Only complete same-bar slurs can use the local beam-tip rule."""
    ids = relation.get('event_ids', ())
    if len(ids) < 2:
        return ()
    a, b = events[ids[0]], events[ids[-1]]
    if (a.get('measure_index') != b.get('measure_index')
            or a.get('voice_id') != b.get('voice_id')
            or a.get('display_staff_id') != b.get('display_staff_id')):
        return ()
    pair = a.get('beam_group_id'), b.get('beam_group_id')
    return pair if any(pair) else ()
