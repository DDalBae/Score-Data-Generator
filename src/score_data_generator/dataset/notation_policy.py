"""Closed portable wire checks for common notation requests carried by a source."""
from .contract import require
from score_data_generator.notation.registry import control_spec


def validate_endpoint_request(span):
    """Independent closed wire contract; never import typed producer Score."""
    from fractions import Fraction
    value = span["endpoint_selection"]
    require(type(value) is dict and set(value) == {"policy_id", "voice_id", "start_onset", "end_onset", "start_leaf_index", "end_leaf_index"},
        "SPAN_EXPLICIT_ENDPOINT_FIELDS")
    require(value["policy_id"] == "explicit-pitched-endpoints-v1"
        and type(value["voice_id"]) is str and 0 < len(value["voice_id"]) <= 128
        and span["target"] in {"glissando:straight", "glissando:wavy"}
        and type(span["start_measure"]) is int and 1 <= span["start_measure"] <= 16
        and all(type(value[k]) is int and value[k] >= 0 for k in ("start_leaf_index", "end_leaf_index")),
        "SPAN_EXPLICIT_ENDPOINT_POLICY")
    times = []
    for key in ("start_onset", "end_onset"):
        ratio = value[key]
        require(type(ratio) is list and len(ratio) == 2 and all(type(n) is int for n in ratio)
            and ratio[0] >= 0 and ratio[1] > 0, "SPAN_EXPLICIT_ENDPOINT_TIME")
        time = Fraction(*ratio)
        require([time.numerator, time.denominator] == ratio, "SPAN_EXPLICIT_ENDPOINT_CANONICAL_TIME")
        times.append(time)
    require(span["measure_span"] != 1 or times[0] < times[1], "SPAN_EXPLICIT_ENDPOINT_ORDER")


def validate_common_declaration(declaration):
    combination = "combination_policy" in declaration
    if combination:
        from score_data_generator.notation.span_context import check_selection
        check_selection(declaration)
    spans = declaration["spans"]
    require(type(spans) is list, "COMMON_NOTATION_SPAN_ARRAY")
    targets = []
    for span in spans:
        require(type(span) is dict and set(span) == ({"target", "measure_span", "start_measure", "direction", "label", "auxiliary_upper", "auxiliary_lower"}
            | ({"endpoint_selection"} if "endpoint_selection" in span else set())),
            "COMMON_NOTATION_SPAN_FIELDS")
        require(span["target"] in ({"glissando:straight", "glissando:wavy", "ornament:trill_extender"}
            | ({"ottava:up", "ottava:down"} if combination else set()))
            and span["target"] in declaration["targets"] and type(span["measure_span"]) is int
            and 1 <= span["measure_span"] <= 4 and span["direction"] in {None, "up", "down"}
            and (span["start_measure"] is None or type(span["start_measure"]) is int and 1 <= span["start_measure"] <= 16)
            and span["label"] in {None, "gliss."}
            and span["auxiliary_upper"] in {None, "natural", "sharp", "flat"}
            and span["auxiliary_lower"] in {None, "natural", "sharp", "flat"}
            and not (span["auxiliary_upper"] and span["auxiliary_lower"]), "COMMON_NOTATION_SPAN_POLICY")
        require(not (span["target"].startswith("glissando:") and (span["auxiliary_upper"] or span["auxiliary_lower"]))
            and not (span["target"] == "ornament:trill_extender" and (span["direction"] or span["label"])), "COMMON_NOTATION_SPAN_COMBINATION")
        targets.append(span["target"])
        if "endpoint_selection" in span:
            validate_endpoint_request(span)
    require(targets == sorted(set(targets)), "COMMON_NOTATION_SPAN_MEMBERSHIP")
    finger = declaration["fingering"]
    if finger is not None:
        require(type(finger) is dict and set(finger) == {"hands", "attachment", "cross_staff"}, "COMMON_NOTATION_HAND_FIELDS")
        require(type(finger["hands"]) is list and finger["hands"] and all(type(h) is str for h in finger["hands"])
            and finger["hands"] == sorted(set(finger["hands"])) and set(finger["hands"]) <= {"left", "right"}
            and finger["attachment"] in {"note", "chord_leaf"} and type(finger["cross_staff"]) is bool
            and any(t.startswith("fingering:") for t in declaration["targets"]), "COMMON_NOTATION_HAND_POLICY")
    attachments = declaration["attachments"]
    require(type(attachments) is list and all(type(row) is list and len(row) == 2 and all(type(v) is str for v in row)
        for row in attachments), "COMMON_NOTATION_ATTACHMENT_FIELDS")
    require([k for k, _ in attachments] == sorted({k for k, _ in attachments}), "COMMON_NOTATION_ATTACHMENT_ORDER")
    for target, attachment in attachments:
        require(target in declaration["targets"], "COMMON_NOTATION_ATTACHMENT_TARGET")
        spec = control_spec(*target.split(":", 1))
        require(spec.min_events == spec.max_events == 1 and attachment in spec.attachments, "COMMON_NOTATION_ATTACHMENT_SCOPE")
