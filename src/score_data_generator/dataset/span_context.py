"""Independent bounded octave membership and selected notation responsibility."""
from score_data_generator.notation.variation_context import form_graph
from collections import Counter
from .contract import require
from .grouped_graph import _ratio


def validate_source(source):
    declaration = source.get("musical_notation", {})
    if "combination_policy" not in declaration:
        return
    from score_data_generator.notation.span_context import check_selection
    from score_data_generator.notation.planned_ottava import selected as planned
    form_display = planned(declaration)
    check_selection(declaration)
    require(source.get("composition", {}).get("policy_id") == "composable-music-v1"
        and (form_graph(source.get('score_variation'))
            and source.get('polyphony', {}).get('policy', {}).get('policy_id') == 'planned-piano-textures-v2'
            and 8 <= len(source['measures']) <= 64 if form_display else
            source.get("polyphony", {}).get("policy", {}).get("policy_id") == "sustained-piano-polyphony-v3"
            and len(source["measures"]) == 8)
        and source["family"] == "piano_grand_staff" and len(source["staves"]) == 2
        and len(source["parts"]) == 1 and source["parts"][0]["instrument_id"] == "piano",
        "SPAN_CONTEXT_PIANO_TOPOLOGY")
    events = {e["event_id"]: e for e in source["events"]}
    staves = sorted(source["staves"], key=lambda s: s["number"])
    requested = [s for s in declaration["spans"] if s["target"].startswith("ottava:")]
    actual = [r for r in source["relations"] if r["kind"] == "ottava"]
    require(len(actual) == len(requested), "SPAN_CONTEXT_OTTAVA_CARDINALITY")
    offsets = {}
    for request in requested:
        up = request["target"] == "ottava:up"
        staff, offset = (staves[0], 1) if up else (staves[-1], -1)
        rows = [r for r in actual if r["staff_id"] == staff["staff_id"] and r["value"] == str(offset)]
        require(len(rows) == 1, "SPAN_CONTEXT_OTTAVA_DIRECTION_STAFF")
        local = sorted((e for e in events.values() if e["notes"] and e["display_staff_id"] == staff["staff_id"]
            and request["start_measure"] <= e["measure_index"] < request["start_measure"] + request["measure_span"]),
            key=lambda e: (e["measure_index"], _ratio(e["onset"]), e["voice_id"], e["event_id"]))
        require(local and local[0]["measure_index"] == request["start_measure"]
            and local[-1]["measure_index"] == request["start_measure"] + request["measure_span"] - 1
            and rows[0]["event_ids"] == [e["event_id"] for e in local]
            and rows[0]["note_ids"] == [] and rows[0]["voice_id"] is None,
            "SPAN_CONTEXT_OTTAVA_EXACT_INTERVAL")
        require(not set(offsets).intersection(rows[0]["event_ids"]), "SPAN_CONTEXT_OTTAVA_OVERLAP")
        offsets.update({e["event_id"]: offset for e in local})
    for tie in source["relations"]:
        if tie["kind"] == "tie":
            require(len({offsets.get(i, 0) for i in tie["event_ids"]}) == 1, "SPAN_CONTEXT_TIE_OTTAVA_BOUNDARY")
    if form_display:
        from score_data_generator.notation.planned_ottava import check_selection as check_planned
        from score_data_generator.notation.expression_plan import resolve_plan
        check_planned(declaration, measure_count=len(source['measures']))
        require(source['notation_controls'] == [row['control'] for row in resolve_plan(source, declaration['expression_plan'])],
            'PLANNED_OTTAVA_EXPRESSION_OWNERS')
        return
    # Exact sounding-vs-written equation is independently checked by the
    # existing notation reader for every event, including after cancellation.
    timeline = source.get("pedal_timeline")
    require((timeline is not None) == ("pedal:span" in declaration["targets"]),
        "SPAN_CONTEXT_SINGLE_PEDAL_AUTHORITY")
    if timeline is not None:
        require("pedal:span" in declaration["targets"] and not any(c["kind"] == "pedal"
            for c in source["notation_controls"]), "SPAN_CONTEXT_SINGLE_PEDAL_AUTHORITY")
    # This selection has one occurrence per target. Octaves and typed pedal
    # intervals have separate owners; all point and pitched span controls must
    # match the remaining declared targets exactly, including multiplicity.
    expected = Counter(t for t in declaration["targets"]
        if not t.startswith("ottava:") and t != "pedal:span")
    actual_controls = Counter(c["kind"] + ":" + c["value"] for c in source["notation_controls"])
    require(actual_controls == expected, "SPAN_CONTEXT_CONTROL_CARDINALITY")
    require(sum(c["kind"] == "ornament" and c["value"] != "trill_extender"
        for c in source["notation_controls"]) <= 6, "SPAN_CONTEXT_ORNAMENT_POINT_CAP")
