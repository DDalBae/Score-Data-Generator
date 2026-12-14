"""Versioned printed-state decisions, separate from complete musical states."""
from fractions import Fraction
from math import isfinite

POLICY = "changed-axes-state-display-v1"
MIN_GAP_STAFF_SPACES = 0.5
AXES = ("clef", "key", "meter")
REASONS = ("INITIAL", "CHANGE", "COURTESY_CHANGE", "SYSTEM_RESTATEMENT", "PAGE_RESTATEMENT")


def _get(value, key, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def normalize_policy(value):
    if hasattr(value, "policy_id") and not isinstance(value, dict):
        value = {"policy_id": value.policy_id}
    if type(value) is not dict or value != {"policy_id": POLICY}:
        raise ValueError("STATE_DISPLAY_POLICY")
    return dict(value)


def selected(engraving):
    policy = _get(engraving, "state_display")
    if policy is None:
        return False
    normalize_policy(policy)
    return True


def meter_signature(state):
    display = _get(state, "meter_display", "numeric")
    return (_get(state, "meter_count"), _get(state, "meter_unit"), display,
            tuple(_get(state, "beat_groups", ())) if display == "additive" else ())


def changed_axes(before, after):
    if before is None:
        return AXES
    return tuple(axis for axis, changed in (
        ("clef", (_get(before, "clef_shape"), _get(before, "clef_line")) !=
                 (_get(after, "clef_shape"), _get(after, "clef_line"))),
        ("key", _get(before, "key_fifths") != _get(after, "key_fifths")),
        ("meter", meter_signature(before) != meter_signature(after))) if changed)


def state_position(state):
    onset = _get(state, "onset", Fraction(0))
    if isinstance(onset, dict):
        onset = Fraction(onset["numerator"], onset["denominator"])
    return _get(state, "measure_index"), onset


def previous_state(score, state):
    states = _get(score, "state_timeline", ())
    rows = [row for row in states if _get(row, "staff_id") == _get(state, "staff_id")
            and state_position(row) < state_position(state)]
    return max(rows, key=state_position) if rows else None


def display_reason(axis, before, state, *, measure_number, onset=Fraction(0),
                   cautionary=False, system_start=False, page_start=False):
    """Classify one actual carrier; an unrelated extra carrier is rejected.

    CHANGE takes priority over a coincident page/system header. A later source
    mode snapshot does not itself permit repeated key or meter ink.
    """
    if axis not in AXES:
        raise ValueError("STATE_DISPLAY_AXIS")
    at_change = state_position(state) == (measure_number, onset)
    actual_change = before is not None and at_change and axis in changed_axes(before, state)
    if cautionary:
        if not actual_change:
            raise ValueError("STATE_DISPLAY_UNCHANGED_COURTESY")
        return "COURTESY_CHANGE"
    if before is None and measure_number == 1 and not onset:
        return "INITIAL"
    if actual_change:
        return "CHANGE"
    if axis in {"clef", "key"} and system_start:
        return "PAGE_RESTATEMENT" if page_start else "SYSTEM_RESTATEMENT"
    raise ValueError("STATE_DISPLAY_UNREQUESTED_RESTATEMENT")


def ordered_clearance(blocks, staff_space, *, right_boundary=None):
    """Replay horizontal order of actual envelope boxes, in one common frame.

    Blocks are ``(kind, bbox_xyxy)`` in source printing order. A zero-key restore
    contributes no block. This finite arithmetic measures envelopes, not exact
    ink; actual primitive identity and frame ownership are the caller's duty.
    """
    if type(staff_space) not in (int, float) or not isfinite(staff_space) or staff_space <= 0:
        raise ValueError("STATE_DISPLAY_STAFF_SPACE")
    for _, box in blocks:
        if (len(box) != 4 or any(type(x) not in (int, float) or not isfinite(x) for x in box)
                or box[0] >= box[2] or box[1] >= box[3]):
            raise ValueError("STATE_DISPLAY_ENVELOPE")
    gaps = []
    for (left_kind, left), (right_kind, right) in zip(blocks, blocks[1:]):
        gap = right[0] - left[2]
        if gap + 1e-8 < MIN_GAP_STAFF_SPACES * staff_space:
            raise ValueError("STATE_DISPLAY_BLOCK_CLEARANCE")
        gaps.append({"left": left_kind, "right": right_kind, "gap_px": gap,
                     "gap_staff_spaces": gap / staff_space})
    if right_boundary is not None:
        if type(right_boundary) not in (int, float) or not isfinite(right_boundary):
            raise ValueError("STATE_DISPLAY_BAR_BOUNDARY")
        if any(box[2] > right_boundary + 1e-8 for _, box in blocks):
            raise ValueError("STATE_DISPLAY_BAR_BOUNDARY")
    return gaps


def bounded_positions(boxes, staff_space, left, right):
    """Keep ordered, fixed-width native blocks inside a measured corridor.

    Prefer each original x position within the still-feasible interval. Only
    translation is returned; insufficient space never changes glyph scale or
    moves the neighboring musical event.
    """
    for box in boxes:
        ordered_clearance([("block", box)], staff_space)
    if (type(left) not in (int, float) or type(right) not in (int, float)
            or not isfinite(left) or not isfinite(right) or right <= left):
        raise ValueError("STATE_DISPLAY_CORRIDOR")
    gap = MIN_GAP_STAFF_SPACES * staff_space
    widths = [box[2] - box[0] for box in boxes]
    if sum(widths) + gap * max(0, len(widths) - 1) > right - left + 1e-8:
        raise ValueError("STATE_DISPLAY_LOCAL_CAPACITY")
    positions = []
    for i, box in enumerate(boxes):
        maximum = right - sum(widths[i:]) - gap * (len(widths) - i - 1)
        position = max(left, min(box[0], maximum))
        positions.append(position)
        left = position + widths[i] + gap
    return positions
