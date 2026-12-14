"""Independent, exact authorization for the compact SATB display exception."""
from copy import deepcopy
from .contract import require, canonical_digest


def validate_compact_source(graph, source=None):
    p = graph.get("view_projection")
    fields = {"view_id", "source_score_id", "source_semantic_sha256", "source_part_ids", "selected_part_ids",
        "source_staff_numbers", "printed_tokens", "inherited_control_ids", "page_count", "kind", "written_policy",
        "multi_rest_policy", "harmony_policy", "display_staves", "voice_bindings", "display_policy"}
    require(type(p) is dict and set(p) == fields and p["kind"] == p["view_id"] == "compact_satb"
        and p["display_policy"] == "satb-two-staff-independent-layers-v1"
        and p["written_policy"] == "written" and p["multi_rest_policy"] == "disabled"
        and p["harmony_policy"] == "concert_symbols_hidden_on_transposing_written_part"
        and p["inherited_control_ids"] == [] and type(p["page_count"]) is int and 1 <= p["page_count"] <= 4,
        "COMPACT_SATB_PROJECTION_FIELDS")
    parts, staves, voices = graph["parts"], graph["staves"], graph["voices"]
    require(graph["family"] == "choir_satb_open" and len(parts) == len(staves) == len(voices) == 4
        and [r["instrument_id"] for r in parts] == ["voice_soprano", "voice_alto", "voice_tenor", "voice_bass"]
        and p["selected_part_ids"] == p["source_part_ids"] == [r["part_id"] for r in parts]
        and p["source_staff_numbers"] == [[s["staff_id"], s["number"]] for s in staves]
        and p["source_score_id"] == graph["score_id"], "COMPACT_SATB_SEMANTIC_TOPOLOGY")
    require(all(v["semantic_staff_id"] == s["staff_id"] and v["part_id"] == s["part_id"] == part["part_id"]
        for v, s, part in zip(voices, staves, parts)), "COMPACT_SATB_SOURCE_VOICE_PARTS")
    expected_staves = [{"staff_id": staves[i]["staff_id"], "number": i // 2 + 1,
        "semantic_staff_ids": [s["staff_id"] for s in staves[i:i + 2]]} for i in (0, 2)]
    expected_voices = [{"voice_id": v["voice_id"], "display_staff_id": staves[i // 2 * 2]["staff_id"],
        "layer_number": i % 2 + 1, "stem_direction": "up" if i % 2 == 0 else "down"}
        for i, v in enumerate(voices)]
    require(canonical_digest(p["display_staves"]) == canonical_digest(expected_staves)
        and canonical_digest(p["voice_bindings"]) == canonical_digest(expected_voices),
        "COMPACT_SATB_EXACT_DISPLAY_BINDINGS")
    bindings = {v["voice_id"]: v["display_staff_id"] for v in expected_voices}
    require(all(e["voice_id"] in bindings and e["display_staff_id"] == bindings[e["voice_id"]]
        for e in graph["events"]), "COMPACT_SATB_EVENT_DISPLAY_BINDING")
    tokens = [{"token_id": f"print_{graph['score_id']}_compact_satb_{m['number']:03d}", "kind": "measure",
        "source_measure_ids": [m["measure_id"]], "source_measure_numbers": [m["number"]],
        "source_measure_durations": [m["duration"]],
        "source_event_ids": [e["event_id"] for e in graph["events"] if e["measure_index"] == m["number"]],
        "staff_ids": [s["staff_id"] for s in staves], "duration": m["duration"]} for m in graph["measures"]]
    require(p["printed_tokens"] == tokens and p["page_count"] <= len(tokens), "COMPACT_SATB_COMPLETE_PRINT_TOKENS")
    # All source fields can be reconstructed exactly because only display IDs
    # differ. This binds every note, lyric, time and original semantic owner.
    reconstructed = deepcopy(graph)
    reconstructed["view_projection"] = None
    by_voice = {v["voice_id"]: v["semantic_staff_id"] for v in voices}
    for event in reconstructed["events"]:
        event["display_staff_id"] = by_voice[event["voice_id"]]
    anchors = {e['event_id']: e for e in graph['events']}
    for relation in graph['relations']:
        if relation['kind'] in {'slur', 'hairpin', 'dynamic'}:
            members = [anchors.get(i) for i in relation['event_ids']]
            voice = relation['voice_id']
            require(voice in bindings and relation['staff_id'] == by_voice[voice] and members
                and all(e is not None and e['voice_id'] == voice and e['semantic_staff_id'] == by_voice[voice]
                    and e['display_staff_id'] == bindings[voice] for e in members),
                'COMPACT_SATB_RELATION_SOURCE_OWNER')
    for control in reconstructed.get('notation_controls', ()):
        members = [anchors.get(i) for i in control['event_ids']]
        voice = control['voice_id']
        require(voice in bindings and control['staff_id'] == bindings[voice] and members
            and all(e is not None and e['voice_id'] == voice and e['semantic_staff_id'] == by_voice[voice]
                and e['display_staff_id'] == bindings[voice] for e in members),
            'COMPACT_SATB_CONTROL_OWNER')
        control['staff_id'] = by_voice[voice]
    require(canonical_digest(reconstructed) == p["source_semantic_sha256"], "COMPACT_SATB_SOURCE_BYTES_BINDING")
    if source is not None:
        require(reconstructed == source, "COMPACT_SATB_EXACT_ORIGINAL_SOURCE")
    return reconstructed


def validate_compact_label_mei(graph, payload, visibility):
    """Read the two actual MEI staff groups and their full/short label carriers."""
    from score_data_generator.notation.document_presentation import label_kind, label_text
    from score_data_generator.notation.page_fit_policy import parse_mei
    from score_data_generator.notation.score_display import compact_staff_labels

    pairs = compact_staff_labels(graph)
    require(len(pairs) == 2, "COMPACT_SATB_LABEL_SURFACE_COUNT")
    mei = parse_mei(payload)
    ns = "{http://www.music-encoding.org/ns/mei}"
    xml_id = "{http://www.w3.org/XML/1998/namespace}id"
    primary = mei.find(".//" + ns + "score/" + ns + "scoreDef/" + ns + "staffGrp")
    root = next(g for g in graph["staff_groups"] if g["parent_group_id"] is None)
    require(primary is not None and primary.get(xml_id) == root["group_id"],
            "COMPACT_SATB_LABEL_ROOT")
    leaves = primary.findall(ns + "staffGrp")
    require([n.get(xml_id) for n in leaves] == list(pairs)
            and [n.tag for n in primary] == [ns+"grpSym", ns+"staffGrp", ns+"staffGrp"],
            "COMPACT_SATB_LABEL_GROUPS")
    for number, (group, (key, pair)) in enumerate(zip(leaves, pairs.items(), strict=True), 1):
        require([n.tag for n in group] == [ns+"grpSym", ns+"label", ns+"labelAbbr", ns+"staffDef"]
                and group[-1].get("n") == str(number)
                and group[0].get("type") == key and group[0].get("symbol") == "none",
                "COMPACT_SATB_LABEL_SURFACE")
        for node, first, suffix in ((group[1], True, "_label"), (group[2], False, "_abbr")):
            expected = label_text(pair, label_kind(visibility, first))
            require(node.attrib == {xml_id: key + suffix, "corresp": "#" + key}
                    and (node.text or "") == expected and not list(node),
                    "COMPACT_SATB_LABEL_SOURCE_TEXT")


def validate_compact_links(graph, visual, alignment, *, engraving=None):
    """Join every source-owned printed object to its explicit display binding."""
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    events = {e["event_id"]: e for e in graph["events"]}
    numbers, bindings = staff_numbers(graph), voice_bindings(graph)
    for rows, key in ((visual["objects"], "semantic_event_ids"), (alignment["links"], "event_ids")):
        for row in rows:
            ids = row.get(key, [])
            if not ids:
                continue
            require(all(i in events for i in ids), "COMPACT_ACTUAL_EVENT_MEMBERSHIP")
            owners = {(events[i]["semantic_staff_id"], events[i]["display_staff_id"], events[i]["voice_id"]) for i in ids}
            require(len(owners) == 1 and tuple(row.get(k) for k in ("semantic_staff_id", "display_staff_id", "voice_id"))
                == next(iter(owners)), "COMPACT_ACTUAL_VOICE_DISPLAY_OWNER")
            require(row.get("view_local_staff_number") == numbers[row["display_staff_id"]], "COMPACT_ACTUAL_DISPLAY_NUMBER")
    _relation_links(graph, visual, alignment, events, engraving)


def _relation_links(graph, visual, alignment, events, engraving):
    from .grouped_graph import _paired_rows, _fragments
    source = {r["relation_id"]: r for r in graph["relations"]}
    if not source:
        return
    from .sustain_carriers import expectation
    represented = set(expectation(graph, engraving)["represented_relation_ids"])
    page_measures = {events[i]["measure_index"] for i in alignment["event_ids"]}
    expected = {identity for identity, r in source.items() if identity not in represented and any(
        min(events[i]["measure_index"] for i in r["event_ids"]) <= n <=
        max(events[i]["measure_index"] for i in r["event_ids"]) for n in page_measures)}
    rows = _paired_rows({"coordinate_space": visual["coordinate_space"],
        "relations": [r for r in visual["relations"] if r["relation_id"] in source]},
        {"relations": [r for r in alignment["relations"] if r["relation_id"] in source]},
        "relations", "relation_id", expected)
    fragments = set()
    for identity, row in rows.items():
        relation = source[identity]
        require(all(row.get(k) == relation[k] for k in ("kind", "event_ids", "note_ids", "voice_id", "ratio", "value"))
            and row.get("semantic_staff_id") == relation["staff_id"]
            and row.get("start_event_id") == relation["event_ids"][0]
            and row.get("end_event_id") == relation["event_ids"][-1]
            and row.get("source_endpoint_validation") == "PASSED", "COMPACT_ACTUAL_RELATION_ENDPOINTS")
        for fragment in _fragments(row, visual, fragments):
            # Native continuation curves may live outside the staff element.
            # Their actual source ID and endpoint join bind the source voice;
            # absence of a native staff carrier is never replaced with a label.
            require(fragment["source_svg_id"] == identity and fragment["geometry"]["kind"] != "NOT_COMPUTED"
                and fragment.get("shape_numbers"), "COMPACT_ACTUAL_RELATION_INK")
