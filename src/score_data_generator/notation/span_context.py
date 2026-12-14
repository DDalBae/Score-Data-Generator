"""Closed selection of existing pitched notation owners in phrase piano."""

POLICY = "pitched-span-context-v1"
TARGETS = frozenset({"dynamic:p", "dynamic:mf", "dynamic:f", "articulation:staccato",
    "articulation:tenuto", "articulation:accent", "ornament:trill", "ornament:mordent",
    "ornament:turn", "ornament:trill_extender", "ottava:up", "ottava:down",
    "pedal:span", "glissando:straight", "glissando:wavy"})


def selected(notation):
    return type(notation) is dict and "combination_policy" in notation


def normalize_grace_selection(value):
    """One explicit nonmetrical melody group; base phrase grace remains separate."""
    if (type(value) is not dict or set(value) != {"policy_id", "measure_index"}
            or value["policy_id"] != "explicit-phrase-grace-v1"
            or type(value["measure_index"]) is not int or not 1 <= value["measure_index"] <= 8):
        raise ValueError("PHRASE_GRACE_SELECTION_VALUE")
    return dict(value)


def check_selection(value):
    from .planned_ottava import selected as planned, check_selection as check_planned
    if planned(value):
        check_planned(value)
        return
    if (type(value) is not dict or value.get("policy", value.get("policy_id")) != "common-pitched-notation-v1"
            or value.get("combination_policy") != {"policy_id": POLICY}
            or set(value) - {"policy", "policy_id", "targets", "joints", "spans", "fingering", "attachments", "combination_policy", "grace_selection"}
            or type(value.get("targets")) is not list or not value["targets"]
            or any(type(t) is not str for t in value["targets"])
            or len(value["targets"]) != len(set(value["targets"])) or not set(value["targets"]) <= TARGETS
            or value.get("joints", []) != [] or value.get("fingering") is not None):
        raise ValueError("PITCHED_SPAN_CONTEXT_SELECTION")
    if "grace_selection" in value:
        normalize_grace_selection(value["grace_selection"])
    spans = value.get("spans", [])
    if type(spans) is not list or len(spans) > 6 or any(type(s) is not dict for s in spans):
        raise ValueError("PITCHED_SPAN_CONTEXT_SPAN_BOUNDS")
    ottavas = [s for s in spans if s.get("target") in {"ottava:up", "ottava:down"}]
    if {s["target"] for s in ottavas} != set(value["targets"]) & {"ottava:up", "ottava:down"}:
        raise ValueError("PITCHED_SPAN_CONTEXT_EXPLICIT_OTTAVA_RANGE")
    for span in spans:
        if (type(span.get("start_measure")) is not int or type(span.get("measure_span", 1)) is not int
                or not 1 <= span["start_measure"] <= 8 or not 1 <= span.get("measure_span", 1) <= 4
                or span["start_measure"] + span.get("measure_span", 1) > 9):
            raise ValueError("PITCHED_SPAN_CONTEXT_CLOSED_TIME_RANGE")
        if span in ottavas and any(span.get(k) is not None for k in ("direction", "label", "auxiliary_upper", "auxiliary_lower")):
            raise ValueError("PITCHED_SPAN_CONTEXT_OTTAVA_OPTIONS")
    if len(ottavas) > 2 or len(spans) - len(ottavas) > 4:
        raise ValueError("PITCHED_SPAN_CONTEXT_SPAN_BOUNDS")
    if "grace_selection" in value and any(s["start_measure"] <= value["grace_selection"]["measure_index"]
            < s["start_measure"] + s.get("measure_span", 1) for s in ottavas):
        raise ValueError("PHRASE_GRACE_OTTAVA_OVERLAP_NOT_SELECTED")
    attachments = value.get("attachments", {})
    if type(attachments) is list:
        attachments = dict(attachments)
    if (type(attachments) is not dict or not set(attachments) <= set(value["targets"])
            or any(t not in {"ornament:trill", "ornament:mordent", "ornament:turn"}
                or a not in {"event", "chord_leaf"} for t, a in attachments.items())):
        raise ValueError("PITCHED_SPAN_CONTEXT_POINT_ATTACHMENT")


def check_repedal(repedal, notation, *, meter=None):
    check_selection(notation)
    if "pedal:span" not in notation["targets"]:
        raise ValueError("PITCHED_SPAN_CONTEXT_REPEDAL_TARGET")
    from .pedal_policy import normalize_repedal
    return normalize_repedal(repedal, measures=8, meter=meter)
