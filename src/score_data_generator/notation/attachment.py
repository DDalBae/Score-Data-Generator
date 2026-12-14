"""Pure point-control ownership shared by source adapters and portable readers."""
from .registry import control_spec


def _require(condition, code):
    if not condition:
        raise ValueError(code)


def common_point(control, event=None):
    if control.get('occurrence') is not None:
        return False
    # Adding an explicit occurrence plan to a kit does not turn its existing
    # hit-owned accents/sticking into pitched common-expression controls.
    if event is not None and event.get('sound_kind', 'pitched') != 'pitched':
        return False
    spec = control_spec(control["kind"], control["value"])
    return spec.common_request and spec.min_events == spec.max_events == 1


def point_owner(control, events, staves, voices, parts, *, compact_staves=None):
    from .score_display import display_part_matches
    spec = control_spec(control["kind"], control["value"])
    event_ids, note_ids = control["event_ids"], control["note_ids"]
    _require(type(event_ids) in {list, tuple} and len(event_ids) == 1 and event_ids[0] in events,
        "EXPRESSION_EVENT_MEMBERSHIP")
    _require(type(note_ids) in {list, tuple} and len(note_ids) == len(set(note_ids)), "EXPRESSION_LEAF_IDS")
    event = events[event_ids[0]]
    _require(event["semantic_staff_id"] in staves and event["display_staff_id"] in staves
        and event["voice_id"] in voices, "EXPRESSION_STAFF_VOICE")
    staff, voice = staves[event["semantic_staff_id"]], voices[event["voice_id"]]
    part_id = staff["part_id"]
    _require(part_id in parts and display_part_matches(event, staves, compact_staves)
        and voice["semantic_staff_id"] == event["semantic_staff_id"]
        and control["staff_id"] == event["display_staff_id"] and control["voice_id"] == event["voice_id"],
        "EXPRESSION_OWNER")
    _require(event.get("sound_kind", "pitched") == "pitched"
        and (event["notes"] or control["kind"] == "fermata" and event["kind"] in {"rest", "mrest"}),
        "EXPRESSION_PITCHED_ANCHOR")
    leaves = [n["note_id"] for n in event["notes"]]
    _require(set(note_ids) <= set(leaves), "EXPRESSION_LEAF_MEMBERSHIP")
    hand = None
    policy = "ordinary"
    if control["kind"] == "fingering":
        ordered = sorted((s for s in staves.values() if s["part_id"] == part_id), key=lambda s: s["number"])
        _require(parts[part_id]["instrument_id"] == "piano" and len(ordered) == 2 and len(note_ids) == 1,
            "EXPRESSION_FINGERING_GRAND_STAFF_LEAF")
        hand = "right" if event["semantic_staff_id"] == ordered[0]["staff_id"] else "left"
        policy = "piano_" + hand + "_hand_v1"
        attachment = "chord_leaf" if event["kind"] == "chord" else "note"
    elif control["kind"] == "arpeggio":
        _require(event["kind"] == "chord" and list(note_ids) == leaves, "EXPRESSION_WHOLE_CHORD_LEAVES")
        attachment = "chord"
    elif note_ids:
        _require(control["kind"] == "articulation" and event["kind"] == "chord" and len(note_ids) == 1,
            "EXPRESSION_POINT_LEAF_SCOPE")
        attachment, policy = "chord_leaf", "chord_leaf_articulation_v1"
    else:
        attachment = "chord" if event["kind"] == "chord" else "event"
    _require(attachment in spec.attachments and control["display_policy"] == policy
        and control["performance_policy"] == spec.performance_policy and control["strokes"] is None
        and control["placement"] in {"above", "below"}, "EXPRESSION_ATTACHMENT_OR_POLICY")
    return {"attachment": attachment, "part_id": part_id, "semantic_staff_id": event["semantic_staff_id"],
        "display_staff_id": event["display_staff_id"], "voice_id": event["voice_id"],
        "event_ids": list(event_ids), "note_ids": list(note_ids), "hand": hand}


def validate_requested_points(semantic):
    notation = semantic.get("musical_notation") or {}
    if notation.get("policy_id") != "common-pitched-notation-v1":
        return
    if 'occurrence_plan' in notation:
        from .occurrences import validate_source
        validate_source(semantic)
        if 'expression_plan' not in notation:
            return
    from .score_display import compact
    if compact(semantic):
        from score_data_generator.dataset.compact_satb import validate_compact_source
        semantic = validate_compact_source(semantic)
    source_maps = [{row[key]: row for row in semantic[name]} for name, key in
        (("events", "event_id"), ("staves", "staff_id"), ("voices", "voice_id"), ("parts", "part_id"))]
    rows = [(c, point_owner(c, *source_maps)) for c in semantic.get("notation_controls", []) if common_point(c)]
    projected = semantic.get("view_projection") is not None
    plan = notation.get('expression_plan') or {}
    if plan.get('policy_id') in ('strategy-context-expression-v2','strategy-capability-expression-v1'):
        # V2 declares an admitted vocabulary; its addressed motif plan selects
        # exact occurrences. Reconstruct them independently instead of treating
        # every allowed symbol as a mandatory printed point on every score.
        from .expression_plan import normalize_plan, resolve_plan
        from .attachment_plan import expression_targets
        normalize_plan(plan, expression_targets(notation))
        expected = [r['control'] for r in resolve_plan(semantic, plan)
            if common_point(r['control'])]
        _require([c for c, _ in rows] == expected, 'EXPRESSION_PLAN_EXACT_SOURCE_CONTROLS')
    elif not projected:
        required = {target for target in notation["targets"] if not target.startswith(("relation:", "ottava:", "cross_staff:"))
            and common_point(dict(zip(("kind", "value"), target.split(":", 1))))}
        _require(required <= {c["kind"] + ":" + c["value"] for c, _ in rows}, "EXPRESSION_REQUIRED_SOURCE_MISSING")
    for target, attachment in notation.get("attachments", []):
        matches = [owner for c, owner in rows if c["kind"] + ":" + c["value"] == target]
        # A part retains the full declaration; its exact source projection binds
        # which controls belong here. Any retained target must still match.
        _require((projected or bool(matches)) and all(owner["attachment"] in ({"event", "chord"} if attachment == "event" else {attachment})
            for owner in matches), "EXPRESSION_REQUESTED_ATTACHMENT")
    request = notation.get("fingering")
    piano_view = any(p["instrument_id"] == "piano" for p in semantic["parts"])
    if request is not None and (not projected or piano_view):
        fingerings = [(c, owner) for c, owner in rows if c["kind"] == "fingering"]
        expected = {(hand, target.split(":", 1)[1]) for hand in request["hands"]
            for target in notation["targets"] if target.startswith("fingering:")}
        observed = [(owner["hand"], c["value"]) for c, owner in fingerings]
        _require(set(observed) == expected and len(observed) == len(expected)
            and all(owner["attachment"] == request["attachment"] for _, owner in fingerings),
            "FINGERING_REQUEST_HAND_DIGIT_ATTACHMENT")
        if request["cross_staff"]:
            # One crossed event across the requested hands is sufficient; the
            # hand itself always comes from its immutable semantic staff.
            _require(any(owner["semantic_staff_id"] != owner["display_staff_id"]
                for _, owner in fingerings), "FINGERING_REQUEST_CROSS_STAFF")
