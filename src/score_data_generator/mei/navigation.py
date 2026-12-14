"""Score-level printed navigation, distinct from playback traversal visits."""
from __future__ import annotations

NAVIGATION_TEXT = {"fine": "Fine", "to_coda": "To Coda", "dc_al_fine": "D.C. al Fine",
                   "ds_al_coda": "D.S. al Coda", "dc_al_coda": "D.C. al Coda", "ds_al_fine": "D.S. al Fine"}


def boundary_timestamp(score, number):
    """Exact finite decimal MEI beat timestamp, including pickup boundaries."""
    from score_data_generator.core.notation import active_state
    measure = next(m for m in score.measures if m.number == number)
    state = active_state(score, score.staves[0].staff_id, number)
    value = measure.duration * state.meter_unit + 1
    denominator = value.denominator
    for prime in (2, 5):
        while denominator % prime == 0:
            denominator //= prime
    if denominator != 1:
        raise ValueError("UNSUPPORTED_NONTERMINATING_NAVIGATION_TIMESTAMP")
    integer, remainder = divmod(value.numerator, value.denominator)
    digits = []
    while remainder:
        digit, remainder = divmod(remainder * 10, value.denominator)
        digits.append(str(digit))
    return str(integer) + ("." + "".join(digits) if digits else "")


def boundary_attributes(score, measure_number):
    nav = getattr(score, "navigation", None)
    if nav is None:
        return {}
    starts = {r.start_measure for r in nav.repeats}
    ends = {r.end_measure for r in nav.repeats}
    if nav.policy_id is not None:
        from score_data_generator.core.navigation_plan import repeat_boundaries
        ends = {n for r in nav.repeats for n,side in repeat_boundaries(nav,r) if side=='right'}
    # A combined repeat belongs to the preceding measure's right boundary.
    attrs = {}
    if measure_number in starts and measure_number - 1 not in ends:
        attrs["left"] = "rptstart"
    if measure_number in ends:
        attrs["right"] = "rptboth" if measure_number + 1 in starts else "rptend"
    return attrs


def navigation_controls(parent, score, number, node):
    nav = getattr(score, "navigation", None)
    if nav is None:
        return
    # Native timestamp is beats in the currently active meter; the value at
    # the right boundary is one plus actual (pickup-aware) measure duration.
    for mark in nav.marks:
        if mark.measure_index != number:
            continue
        function = {"segno": "segno", "coda": "coda", "fine": "fine",
                    "to_coda": "coda", "dc_al_fine": "daCapo", "ds_al_coda": "dalSegno",
                    "dc_al_coda": "daCapo", "ds_al_fine": "dalSegno"}[mark.kind]
        attrs = {"func": function, "staff": score.staves[0].number, "place": "above",
                 "tstamp": "1" if mark.kind in {"segno", "coda"} else boundary_timestamp(score, number)}
        node(parent, "repeatMark", mark.mark_id, attrs, NAVIGATION_TEXT.get(mark.kind))
    for repeat in nav.repeats:
        if repeat.times > 2 and repeat.end_measure == number:
            node(parent, "dir", repeat.repeat_id + "_count", {"staff": score.staves[0].number,
                "tstamp": boundary_timestamp(score, number), "place": "above", "type": "repeat-count"}, str(repeat.times) + " times")
