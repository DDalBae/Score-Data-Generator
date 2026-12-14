"""Actual point-control form and attachment, taken from the native SVG tree."""
from score_data_generator.notation.attachment import point_owner
from .semantic_join import source_id


def expression_owner(graph, control):
    from score_data_generator.notation.score_display import compact_voice_staves
    return point_owner(control, *({row[key]: row for row in graph[name]} for name, key in
        (("events", "event_id"), ("staves", "staff_id"), ("voices", "voice_id"), ("parts", "part_id"))),
        compact_staves=compact_voice_staves(graph))


def actual_point_attachment(index, node, graph, control, spec, owner, *, printed_binding=None):
    from score_data_generator.notation.tab_controls import actual as tab_actual, actual_event
    tab_point = tab_actual(index, node, graph, control)
    tab_event = actual_event(index, node, graph, control)
    if tab_point is not None:
        kind, anchors = tab_point['kind'], tab_point['anchor_ids']
    elif tab_event is not None:
        kind, anchors = owner['attachment'], list(control['event_ids'])
    elif control["kind"] == "articulation":
        note, chord = index.ancestor(node, "note"), index.ancestor(node, "chord")
        if note is not None:
            kind = "chord_leaf" if chord is not None else "event"
            anchors = [source_id(note)]
            if chord is not None and source_id(chord) != (printed_binding['event_ids'][0] if printed_binding else control["event_ids"][0]):
                raise ValueError("ACTUAL_EXPRESSION_CHORD_OWNER")
        else:
            kind, anchors = "chord", [source_id(chord)]
    else:
        kind = printed_binding['attachment']['kind'] if printed_binding else owner["attachment"]
        anchors = ([value.removeprefix("#") for value in node.get("data-plist", "").split()]
            if control["kind"] == "arpeggio" else [node.get("data-startid", "").removeprefix("#")])
        from score_data_generator.notation.score_display import staff_numbers, voice_bindings
        staff = printed_binding['display_staff_id'] if printed_binding else owner['display_staff_id']
        layer = printed_binding['layer_number'] if printed_binding else voice_bindings(graph)[owner['voice_id']]['layer_number']
        if node.get("data-staff") != str(staff_numbers(graph)[staff]) or node.get("data-layer") != str(layer):
            raise ValueError("ACTUAL_EXPRESSION_STAFF_VOICE")
    expected = printed_binding['attachment'] if printed_binding else {
        "kind": owner["attachment"], "anchor_ids": control["note_ids"] or control["event_ids"]}
    attachment = {"kind": kind, "anchor_ids": anchors}
    if attachment != expected:
        raise ValueError("ACTUAL_EXPRESSION_ATTACHMENT")
    attributes = {key: node.get("data-" + key) for key in (*dict(spec.mei_attributes), "place")}
    if tab_point is not None:
        attributes.update(dict(spec.mei_attributes))  # native type + actual glyph, checked independently
    if attributes != {**dict(spec.mei_attributes), "place": control["placement"]}:
        raise ValueError("ACTUAL_EXPRESSION_FORM")
    return {"actual_attachment": attachment, "actual_attributes": attributes}
