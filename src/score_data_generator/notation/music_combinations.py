"""Finite conjunctions of existing music policies; no generator dependencies."""

PEDAL_RELATIONS = frozenset({"relation:tie", "relation:slur", "ottava:up", "ottava:down",
    "pedal:span", "pedal:down", "pedal:up"})




def validate_repedal_notation_combination(repedal, notation):
    if repedal is None or notation is None:
        return
    from .pedal_policy import POLICY_V2
    from .occurrences import selected as occurrences, check_selection as check_occurrences
    if repedal.get("policy_id")==POLICY_V2 and occurrences(notation):
        check_occurrences(notation)
        return
    from .span_context import selected, check_repedal
    if selected(notation):
        if type(repedal) is dict and "staff_id" in repedal:
            # Dataset's pedal owner validates the typed timeline immediately
            # after this conjunction check; it is not the public request wire.
            from .span_context import check_selection
            check_selection(notation)
            if "pedal:span" not in notation["targets"]:
                raise ValueError("PITCHED_SPAN_CONTEXT_REPEDAL_TARGET")
        else:
            check_repedal(repedal, notation)
        return
    # An ordinary pedal span is admitted here. Its actual part/time overlap
    # with the sustain timeline is checked after both source owners exist.
    targets = notation["targets"]
    finger = notation.get("fingering")
    if (notation.get("policy", notation.get("policy_id")) != "common-pitched-notation-v1"
            or notation["joints"] or notation.get("spans") or notation.get("attachments")
            or any(t not in PEDAL_RELATIONS and not t.startswith(("dynamic:", "hairpin:", "fingering:")) for t in targets)
            or finger is not None and (len(finger["hands"]) != 1 or finger["cross_staff"])):
        raise ValueError("REPEDAL_NOTATION_COMBINATION_SCOPE")
