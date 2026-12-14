"""Independent consumer checks for typed part/staff/voice/time ownership.

No generator dataclasses, resources, renderer or notation engine are imported.
These are package joins, not a claim of musical or corpus admission.
"""
from fractions import Fraction

from .contract import require


def _index(rows, key, code):
    require(type(rows) is list and all(type(r) is dict and type(r.get(key)) is str and r[key] for r in rows), code)
    indexed = {r[key]: r for r in rows}
    require(len(indexed) == len(rows), code)
    return indexed


def _ratio(value):
    require(type(value) is dict and set(value) == {"numerator", "denominator"}
        and type(value["numerator"]) is int and type(value["denominator"]) is int
        and value["denominator"] > 0, "GROUPED_RATIONAL")
    return Fraction(value["numerator"], value["denominator"])


_GEOMETRY = {"point", "keypoint", "polyline", "centerline", "path_outline", "polygon", "multipolygon",
    "conservative_envelope", "tight_bbox", "NOT_COMPUTED"}


def _geometry_projection(value, frame):
    """Check every nested geometry frame without importing the warp engine.

    Geometry coordinates legitimately differ in a child. All other source
    identity, lyric/time ownership, and fragment metadata must remain exact.
    """
    if type(value) is dict:
        if value.get("kind") in _GEOMETRY:
            absent = value["kind"] == "NOT_COMPUTED"
            require(value.get("frame") == frame or absent and value.get("frame") is None, "GROUPED_DEEP_GEOMETRY_FRAME")
            return {"geometry_status": "NOT_COMPUTED" if absent else "COMPUTED"}
        return {key: _geometry_projection(child, frame) for key, child in value.items()}
    return [_geometry_projection(item, frame) for item in value] if type(value) is list else value


def _paired_rows(visual, alignment, key, identity, expected):
    rows = _index(visual.get(key, []), identity, "GROUPED_VISUAL_DUPLICATE")
    aligned = _index(alignment.get(key, []), identity, "GROUPED_ALIGNMENT_DUPLICATE")
    require(set(rows) == set(aligned) == set(expected), "GROUPED_VISUAL_ALIGNMENT_MEMBERSHIP")
    frame = visual.get("coordinate_space")
    require(frame in {"CLEAN_PX", "DEGRADED_PX"}, "GROUPED_VISUAL_FRAME")
    for name, item in rows.items():
        before = _geometry_projection(aligned[name], "CLEAN_PX")
        after = _geometry_projection(item, frame)
        require(item == aligned[name] if frame == "CLEAN_PX" else before == after, "GROUPED_VISUAL_ALIGNMENT_BINDING")
    return rows


def _fragments(item, visual, all_ids, *, allow_empty=False):
    fragments = _index(item.get("fragments", []), "fragment_id", "GROUPED_FRAGMENT_IDS")
    require((bool(fragments) or allow_empty) and not set(fragments) & all_ids, "GROUPED_FRAGMENT_MEMBERSHIP")
    all_ids.update(fragments)
    for fragment in fragments.values():
        require(fragment.get("page_id") == visual["page_id"] and type(fragment.get("source_svg_id")) is str
            and fragment["source_svg_id"] and type(fragment.get("system_id")) is str and fragment["system_id"], "GROUPED_FRAGMENT_SOURCE_PAGE")
        require("geometry" in fragment, "GROUPED_FRAGMENT_GEOMETRY_REQUIRED")
    return list(fragments.values())


def validate_grouped_links(semantic, visual, alignment, *, engraving=None):
    from score_data_generator.notation.score_display import compact, display_groups, display_staves
    from .ensemble_display import validate_links as validate_ensemble_links
    validate_ensemble_links(semantic,visual,alignment,engraving)
    if compact(semantic):
        from .compact_satb import validate_compact_source, validate_compact_links
        validate_compact_source(semantic)
        validate_compact_links(semantic, visual, alignment, engraving=engraving)
    display_ids = [s["staff_id"] for s in display_staves(semantic)]
    from .document_presentation import validate_binding
    validate_binding(semantic,visual,alignment,engraving)
    from .part_labels import resolved_display
    display = resolved_display(semantic, visual, alignment, engraving)
    parts = _index(semantic["parts"], "part_id", "GROUPED_OWNER_IDS")
    staves = _index(semantic["staves"], "staff_id", "GROUPED_OWNER_IDS")
    voices = _index(semantic["voices"], "voice_id", "GROUPED_OWNER_IDS")
    events = _index(semantic["events"], "event_id", "GROUPED_EVENT_IDS")
    measures = {m["number"]: m for m in semantic["measures"]}
    for source, indexed in ((semantic["parts"], parts), (semantic["staves"], staves),
            (semantic["voices"], voices), (semantic["measures"], measures)):
        require(bool(source) and len(source) == len(indexed), "GROUPED_OWNER_CARDINALITY")
    for part in parts.values():
        require(part["sound_kind"] in {"pitched", "unpitched"}, "GROUPED_PART_SOUND_TYPE")
        if part["sound_kind"] == "unpitched":
            require(part["declared_range"] is None and part["transposition_semitones"] == part["transposition_diatonic"] == 0,
                "GROUPED_UNPITCHED_PART_FAKE_PITCH")
    for staff in staves.values():
        require(staff["part_id"] in parts and staff["sound_kind"] == parts[staff["part_id"]]["sound_kind"], "GROUPED_STAFF_PART")
        unpitched = staff["sound_kind"] == "unpitched"
        tab_view = (semantic.get("tablature") or {}).get("view_kind") == "tablature"
        require(staff["coordinate_policy"] == ("tablature_string_lines" if tab_view else "unpitched_display_steps" if unpitched else "clef_diatonic_display_steps")
            and staff["line_count"] in ({4, 6} if tab_view else {1, 5} if unpitched else {5}), "GROUPED_STAFF_COORDINATE_TYPE")
    for voice in voices.values():
        require(voice["semantic_staff_id"] in staves
            and voice["part_id"] == staves[voice["semantic_staff_id"]]["part_id"], "GROUPED_VOICE_STAFF_PART")
    for event in events.values():
        require(event["voice_id"] in voices and event["semantic_staff_id"] in staves
            and event["display_staff_id"] in staves
            and voices[event["voice_id"]]["semantic_staff_id"] == event["semantic_staff_id"], "GROUPED_EVENT_OWNER")
        staff = staves[event["semantic_staff_id"]]
        require(event["sound_kind"] == staff["sound_kind"] or (
            'rhythm_slash' in semantic and event['kind'] == 'rhythm'
            and event['sound_kind'] == 'unspecified' and staff['sound_kind'] == 'pitched'), "GROUPED_EVENT_SOUND_OWNER")
        require(event["measure_index"] in measures, "GROUPED_EVENT_MEASURE")
        measure = measures[event["measure_index"]]
        if event["kind"] == "mrest":
            require(not event["notes"] and _ratio(event["onset"]) == 0
                and _ratio(event["duration"]) == _ratio(measure["duration"])
                and event.get("silence_scope") == "one_complete_voice_measure"
                and sum(e["voice_id"] == event["voice_id"] and e["measure_index"] == event["measure_index"] for e in events.values()) == 1,
                "GROUPED_CONTEXTUAL_MEASURE_REST")
        for note in event["notes"]:
            if event["sound_kind"] == "unpitched":
                require(note.get("sound_kind") == "unpitched" and "written_pitch" not in note
                    and "sounding_midi" not in note, "GROUPED_UNPITCHED_FAKE_PITCH")
            else:
                require(note.get("sound_kind", "pitched") == "pitched" and "written_pitch" in note
                    and "sounding_midi" in note, "GROUPED_PITCHED_NOTE_TYPE")
    policy = (engraving or {}).get("page_layout", {}).get("part_label_display")
    groups = _index(display_groups(semantic, part_label_display=policy), "group_id", "GROUPED_GROUP_IDS")
    require(bool(groups), "GROUPED_GROUP_IDS")
    roots = [g for g in groups.values() if g["parent_group_id"] is None]
    require(len(roots) == 1, "GROUPED_GROUP_ROOT")
    visited, ordered, descendants = set(), [], {}
    def visit(group, parent):
        require(group["group_id"] not in visited and group["parent_group_id"] == parent, "GROUPED_GROUP_CYCLE_PARENT")
        visited.add(group["group_id"])
        require(bool(group["staff_ids"]) != bool(group["child_group_ids"])
            and group["symbol"] in {"none", "brace", "bracket"} and type(group["bar_thru"]) is bool, "GROUPED_GROUP_NODE")
        ordered.extend(group["staff_ids"])
        for child in group["child_group_ids"]:
            require(child in groups, "GROUPED_GROUP_CHILD")
            visit(groups[child], group["group_id"])
        descendants[group["group_id"]] = group["staff_ids"] or [s for c in group["child_group_ids"] for s in descendants[c]]
    visit(roots[0], None)
    def depth(identity):
        parent = groups[identity]["parent_group_id"]
        return 0 if parent is None else 1 + depth(parent)
    require(visited == set(groups) and ordered == display_ids, "GROUPED_GROUP_STAFF_ORDER")
    controls = _index(semantic["time_controls"], "control_id", "GROUPED_TIME_IDS")
    existing_ids = set(events) | set(parts) | set(staves) | set(voices)
    existing_ids.update(n["note_id"] for e in events.values() for n in e["notes"])
    for key, identity in (("measures", "measure_id"), ("relations", "relation_id"), ("notation_controls", "control_id"),
            ("state_timeline", "state_id"), ("grace_groups", "group_id")):
        existing_ids.update(row[identity] for row in semantic.get(key, []))
    require(not set(groups) & set(controls) and not (set(groups) | set(controls)) & existing_ids, "GROUPED_SOURCE_ID_COLLISION")
    for control in controls.values():
        anchor = control["anchor"]
        require(set(anchor) == {"kind", "staff_id", "part_id", "measure_index", "onset"}
            and anchor["kind"] == "musical_time" and anchor["staff_id"] in staves
            and anchor["part_id"] == staves[anchor["staff_id"]]["part_id"]
            and anchor["measure_index"] in measures, "GROUPED_TIME_SCOPE")
        require(0 <= _ratio(anchor["onset"]) < _ratio(measures[anchor["measure_index"]]["duration"]), "GROUPED_TIME_ONSET")
        require(not any(control.get(k) for k in ("event_ids", "note_ids", "start_event_id", "end_event_id")), "GROUPED_TIME_HAS_FAKE_EVENT_ANCHOR")
    for relation in visual["relations"]:
        if relation["relation_id"] in controls:
            require(not relation.get("event_ids") and not relation.get("note_ids")
                and relation.get("start_event_id") is None and relation.get("end_event_id") is None,
                "GROUPED_TIME_HAS_FAKE_EVENT_ANCHOR")
    page_events = set(alignment["event_ids"])
    require(page_events <= set(events), "GROUPED_PAGE_EVENT_MEMBERSHIP")
    page_measures = {events[e]["measure_index"] for e in page_events}
    from score_data_generator.notation.repeat_display import printed_tokens
    printed_measures = {t['source_measure_numbers'][0] for t in printed_tokens(semantic, engraving)} & page_measures
    fragments = set()
    from score_data_generator.notation.ensemble_display import selected as ensemble_selected, system_topology
    ensemble=ensemble_selected(semantic)
    local_systems={f"{visual['page_id']}.system_{i:03d}":system_topology(semantic,s['measure_numbers'])
        for i,s in enumerate((s for s in (engraving or {}).get('systems',[]) if s['page_number']==visual['page_no']),1)}
    def visible_members(identity,members):
        require(identity in local_systems,'ENSEMBLE_EXPECTED_SYSTEM_TOPOLOGY')
        return [s for s in members if s in local_systems[identity]['staff_ids']]
    for key, identity, declared in (("staff_groups", "group_id", groups), ("time_controls", "control_id", controls)):
        expected = groups if key == "staff_groups" else {k for k, c in controls.items() if c["anchor"]["measure_index"] in page_measures}
        rows = _paired_rows(visual, alignment, key, identity, expected)
        for item in rows.values():
            require(item[identity] in declared and item.get("source_alignment") == "PASSED", "GROUPED_ACTUAL_SOURCE")
            actual_fragments = _fragments(item, visual, fragments,allow_empty=bool(ensemble and key=='staff_groups'
                and not any(visible_members(i,descendants[item[identity]] ) for i in local_systems)))
            if key == "time_controls":
                source = controls[item[identity]]
                require(all(item.get(k) == v for k, v in source.items()), "GROUPED_ACTUAL_TIME_BINDING")
                require(all(f["source_svg_id"] == source["control_id"] and f.get("measure_id") == measures[source["anchor"]["measure_index"]]["measure_id"]
                    and f["geometry"]["kind"] != "NOT_COMPUTED" for f in actual_fragments), "GROUPED_ACTUAL_TIME_FRAGMENT")
            else:
                source = groups[item[identity]]
                for field in source:
                    require(item[field] == source[field], "GROUPED_ACTUAL_GROUP_BINDING")
                members = descendants[source["group_id"]]
                expected_display = next((r for r in display.values() if r["group_id"] == source["group_id"]), None)
                require(item.get("display_identity") == expected_display,
                    "PART_LABELS_GROUP_DISPLAY_BINDING")
                require(item.get("descendant_staff_ids") == members, "GROUPED_ACTUAL_DESCENDANT_STAVES")
                expected_systems=({i for i in local_systems if visible_members(i,members)} if ensemble
                    else {o['system_id'] for o in visual['objects']})
                require({f["system_id"] for f in actual_fragments} == expected_systems
                    and len(actual_fragments) == len({f["system_id"] for f in actual_fragments}), "GROUPED_ACTUAL_SYSTEM_MEMBERSHIP")
                require(all(bool(f["geometry"]["kind"] != "NOT_COMPUTED") == (source["symbol"] != "none")
                    and f.get("source_carrier") == "actual_grpSym_data_type" for f in actual_fragments), "GROUPED_ACTUAL_GROUP_FRAGMENT")
                for fragment in actual_fragments:
                    printed_members=visible_members(fragment['system_id'],members) if ensemble else members
                    require(fragment.get("staff_ids") == printed_members and len(fragment.get("source_staff_instances", []))
                        == len(set(fragment.get("source_staff_instances", []))) == len(printed_members), "GROUPED_ACTUAL_STAFF_INSTANCES")
                    effective = expected_display or source
                    from score_data_generator.notation.document_presentation import label_kind,label_text
                    visibility=(engraving or {}).get("page_layout",{}).get("part_label_display")
                    if not source["staff_ids"] or source["child_group_ids"]:
                        visibility=None
                    kind=label_kind(visibility,visual["page_no"]==1 and fragment["native_system_number"]==1)
                    label=label_text(effective,kind)
                    labels = fragment.get("labels", [])
                    require(len(labels) == bool(label), "GROUPED_ACTUAL_LABEL_CARDINALITY")
                    for item_label in labels:
                        _fragments({"fragments": [item_label]}, visual, fragments)
                        require(item_label.get("text") == label and item_label.get("source_carrier") == "actual_label_data_corresp",
                            "GROUPED_ACTUAL_LABEL_BINDING")
                expected_bars = {(measures[n]["measure_id"], a, b) for a, b in zip(display_ids, display_ids[1:])
                    if min((g for g, staff_ids in descendants.items() if a in staff_ids and b in staff_ids),
                        key=lambda g: (len(descendants[g]), -depth(g))) == source["group_id"] for n in printed_measures}
                if ensemble:
                    expected_bars=set()
                    for system in (engraving or {})['systems']:
                        if system['page_number']!=visual['page_no']:continue
                        physical=system_topology(semantic,system['measure_numbers'])['staff_ids']
                        for a,b in zip(physical,physical[1:]):
                            owner=min((g for g,ids in descendants.items() if a in ids and b in ids),
                                key=lambda g:(len(descendants[g]),-depth(g)))
                            if owner==source['group_id']:
                                expected_bars.update((measures[n]['measure_id'],a,b) for n in system['measure_numbers'] if n in printed_measures)
                actual_bars = [(b["measure_id"], b["upper_staff_id"], b["lower_staff_id"]) for b in item.get("bar_through_alignment", [])]
                require(set(actual_bars) == expected_bars and len(actual_bars) == len(expected_bars), "GROUPED_ACTUAL_BAR_MEMBERSHIP")
                for bar in item.get("bar_through_alignment", []):
                    require(bar.get("status") == "PASSED" and type(bar["actual_connected"]) is bool
                        and type(bar["expected_connected"]) is bool and bar["expected_connected"] == bar["actual_connected"] == source["bar_thru"]
                        and bool(bar["actual_geometry"]) == source["bar_thru"]
                        and bar["upper_staff_id"] in staves and bar["lower_staff_id"] in staves
                        and bar["measure_id"] in {measures[n]["measure_id"] for n in page_measures}, "GROUPED_ACTUAL_BAR_THROUGH")
    return {"status": "PASSED", "part_count": len(parts), "staff_group_count": len(groups),
        "time_control_count": len(controls), "recognition_prediction": False}
