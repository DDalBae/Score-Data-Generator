"""Straight glissandi crossing other activity on the same staff.

All dimensions here are in the clean page frame. The tiny search is over
vertical translations of one existing native straight segment. It never
changes its endpoints' owners, angle, length, stroke, staff or time.
"""
from fractions import Fraction
from math import hypot, isfinite


def shared_staff_crossing(semantic, event_ids):
    """Both anchors are on this system. Grace approaches have a separate policy."""
    endpoints = {e["event_id"]: e for e in semantic["events"] if e["event_id"] in event_ids}
    first, last = (endpoints[k] for k in event_ids)
    if (first["measure_index"] != last["measure_index"]
            or first["display_staff_id"] != last["display_staff_id"]
            or any(g["anchor_event_id"] in event_ids for g in semantic.get("grace_groups", ()))):
        return False

    def onset(e):
        t = e["onset"]
        return Fraction(t["numerator"], t["denominator"])

    left, right = onset(first), onset(last)
    return any(e["measure_index"] == first["measure_index"]
               and e["display_staff_id"] == first["display_staff_id"]
               and e["voice_id"] != first["voice_id"]
               and left < onset(e) < right for e in semantic["events"])


def _inside(line, box, pad):
    """Test the segment only where it meets a padded horizontal interval."""
    (x, y), (u, v) = line
    l, t, r, b = box
    start, stop = max(x, l-pad), min(u, r+pad)
    if stop < start:
        return False
    slope = (v-y)/(u-x)
    near, far = sorted((y+(start-x)*slope, y+(stop-x)*slope))
    return near <= b+pad and t-pad <= far


def _near_heads(line, heads):
    """The extended axis has to pass through both head-height bands."""
    (x, y), (u, v) = line
    length = hypot(u-x, v-y)
    for end, (l, t, r, b) in zip((x, u), heads, strict=True):
        mid = (l+r)/2
        residual = (u-x)*((t+b)/2-y) - (v-y)*(mid-x)
        if abs(residual) > length*(b-t)/2 or abs(end-mid) > 1.5*(b-t):
            return False
    return (heads[0][0]+heads[0][2])/2 < x < u < (heads[1][0]+heads[1][2])/2


def segment_shift(geometry, heads, obstacles, *, validate_only=False):
    """Zero for a clear line. A reader only checks position zero.

    A two-point straight segment has no interior miter. The half stroke
    bound includes a round cap. Test a conservative envelope, not a claim
    about exact glyph ink. The actual final ink gate runs independently.
    """
    points = geometry.get("points", ())
    stroke = geometry.get("stroke_width_upper_bound_px")
    if (geometry.get("kind") != "polyline" or len(points) < 2
            or type(stroke) not in (int, float) or not isfinite(stroke) or stroke <= 0):
        raise ValueError("STRAIGHT_SPAN_PATH")
    a, b = points[0], points[-1]
    if (a[0] >= b[0] or not all(isfinite(c) for p in (a, b) for c in p)
            or any(p != a and p != b for p in points)):
        raise ValueError("STRAIGHT_SPAN_SEGMENT")
    if len(heads) != 2 or any(not all(isfinite(x) for x in rect)
                              or rect[0] >= rect[2] or rect[1] >= rect[3]
                              for rect in (*heads, *obstacles)):
        raise ValueError("STRAIGHT_SPAN_BOXES")
    height = min(rect[3]-rect[1] for rect in heads)
    pad = stroke/2 + height/16
    offsets = (0,) if validate_only else (0, *(s*k for k in range(1, 17) for s in (1, -1)))
    for unit in offsets:
        dy = unit*height/32
        line = ((a[0], a[1]+dy), (b[0], b[1]+dy))
        if (_near_heads(line, heads)
                and not any(_inside(line, rect, pad) for rect in obstacles)):
            return dy
    raise ValueError("STRAIGHT_SPAN_CLEARANCE")
