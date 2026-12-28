"""Re-derive typed group/time source geometry at the publication boundary."""
from .quality_io import finite_geometry, same, require


def validate_grouped_page(index, score, engraving, page_no, visual, alignment):
    from score_data_generator.visual.extraction import _owner_function
    from score_data_generator.visual.grouped import grouped_fragments
    from score_data_generator.visual.text import text_regions
    from score_data_generator.geometry.register_domain import check_page_geometry
    owner = _owner_function(index, score.as_mapping(), engraving.as_mapping(), page_no)
    actual_text = text_regions(index, owner)
    actual_groups, actual_times = grouped_fragments(index, score, owner, actual_text,
        engraving=engraving, objects=visual["objects"])
    rows = [("time_controls", actual_times)]
    if score.profile.is_grouped or (
            score.profile.is_percussion and score.percussion.groove is not None
            and 'part_label_display' in engraving.as_mapping().get('page_layout', {})):
        rows.insert(0, ("staff_groups", actual_groups))
    else:
        require(score.profile.is_percussion and not actual_groups,
            "UNGROUPED_TIME_SOURCE_CONTEXT_MISMATCH")
    from score_data_generator.visual.tempo_curve import tempo_curve_fragments
    curves = tempo_curve_fragments(index, score, engraving, page_no, actual_text)
    if curves is not None:
        rows.append(('tempo_curves', curves))
    collapsed = {}
    if score.profile.is_musical:
        from score_data_generator.visual.musical import musical_fragments
        from score_data_generator.visual.score_views import multirest_fragments, validate_multirest_carriers
        from score_data_generator.mei.score_views import collapsed_event_carriers
        rows.append(("harmonies", musical_fragments(index, score, owner, actual_text)))
        rows.append(("printed_tokens", multirest_fragments(index, score, owner)))
        collapsed = collapsed_event_carriers(score)
        page_measures = {e.measure_index for e in score.events if e.event_id in alignment["event_ids"]}
        validate_multirest_carriers(index, score, page_measures)
        from score_data_generator.visual.measure_repeats import validate_actual_repeat_ink
        validate_actual_repeat_ink(index, score, page_measures, owner, visual, alignment, engraving=engraving)
        from score_data_generator.visual.beat_repeats import validate_actual_beat_repeat_ink
        validate_actual_beat_repeat_ink(index, score, page_measures, owner, visual, alignment, engraving=engraving)
        from score_data_generator.visual.rhythm_slash import validate_actual_rhythm_slash_ink
        validate_actual_rhythm_slash_ink(index, score, engraving, page_no, owner, visual, alignment)
    # Re-read native text geometry and source carriers. Feeding stored regions
    # back into the join would allow a true string/ID to mask a forged box.
    if getattr(getattr(score.musical, 'tablature', None), 'harmony_chart', None) is not None:
        from score_data_generator.visual.guitar_chart import add as chart_fragments
        actual_charts = chart_fragments(index, score.as_mapping(), owner, actual_text, [], [])
        same(visual['tablature']['harmony_chart'], actual_charts, 'GUITAR_CHART_ACTUAL_SOURCE_GEOMETRY')
        same(alignment['tablature']['harmony_chart'], actual_charts, 'GUITAR_CHART_ALIGNMENT_GEOMETRY')
    selected = lambda row: "group_id" in row or "time_control_id" in row or "harmony_id" in row or 'tempo_transition_id' in row
    same([row for row in visual["text_regions"] if selected(row)],
        [row for row in actual_text if selected(row)], "GROUPED_ACTUAL_TEXT_REGION_BINDING_MISMATCH")
    for key, actual in rows:
        same(visual[key], actual, "ACTUAL_GROUPED_SOURCE_GEOMETRY_MISMATCH")
        same(alignment[key], actual, "GROUPED_ALIGNMENT_GEOMETRY_MISMATCH")
        for row in actual:
            require(row["source_alignment"] == "PASSED", "GROUPED_SOURCE_NOT_VALIDATED")
            for fragment in row["fragments"]:
                geometries = [fragment["geometry"], *(label["geometry"] for label in fragment.get("labels", ()))]
                for geometry in geometries:
                    finite_geometry(geometry, frame="CLEAN_PX")
                    if geometry["kind"] != "NOT_COMPUTED":
                        check_page_geometry(geometry, index.raster_size, fragment["fragment_id"])
            for row in row.get("bar_through_alignment", ()):
                require(row["status"] == "PASSED" and row["actual_connected"] == row["expected_connected"], "GROUP_BARLINE_GAP_MISMATCH")
                for geometry in row["actual_geometry"]:
                    finite_geometry(geometry, frame="CLEAN_PX")
    # Silence-only pages are meaningful score content. Their contextual rest
    # source IDs and glyphs must be present; a blank page cannot pass this gate.
    require(bool(visual["objects"]) and bool(alignment["event_ids"]), "EMPTY_GROUPED_PAGE_CONTENT")
    page_events = {e.event_id: e for e in score.events if e.event_id in alignment["event_ids"]}
    from score_data_generator.notation.ensemble_display import selected, system_topology
    graph = score.as_mapping()
    omitted = {identity for system in engraving.as_mapping()['systems'] if system['page_number'] == page_no
        for identity in system_topology(graph, system['measure_numbers'])['omitted_event_ids']} if selected(graph) else set()
    if omitted:
        require(omitted <= page_events.keys() and all(page_events[i].kind in {'rest', 'mrest'} for i in omitted),
            'ENSEMBLE_HIDDEN_REST_SOURCE_MISSING')
        require(not any(omitted.intersection(o.get('semantic_event_ids', ())) for o in visual['objects']),
            'ENSEMBLE_HIDDEN_REST_HAS_INK')
    for event in page_events.values():
        if event.kind == "mrest" and event.event_id not in omitted:
            if event.event_id in collapsed:
                token, carrier = collapsed[event.event_id]
                require(any(o["class_key"] == "multi_rest_bar" and event.event_id in o["semantic_event_ids"]
                    and o.get("printed_token_id") == token.token_id and o.get("owner_kind") == "printed_multi_rest"
                    and o.get("semantic_staff_id") == event.semantic_staff_id for o in visual["objects"]),
                    "COMPRESSED_FULL_MEASURE_REST_ACTUAL_INK_MISSING")
            else:
                require(any(o["class_key"] == "rest_1" and event.event_id in o["semantic_event_ids"]
                    for o in visual["objects"]), "FULL_MEASURE_REST_ACTUAL_INK_MISSING")
    if collapsed:
        # The source token's actual staff carrier owns every collapsed silence
        # event; stored objects and alignment links cannot narrow that set.
        fragments = {number: (row, fragment) for row in dict(rows)["printed_tokens"]
            for fragment in row["fragments"] for number in fragment["shape_numbers"]}
        links = {row["visual_id"]: row for row in alignment["links"]}
        for obj in visual["objects"]:
            matched = fragments.get(obj["source_shape_number"])
            if matched is None:
                require(obj.get("owner_kind") != "printed_multi_rest", "UNPLANNED_MULTIREST_OBJECT_OWNER")
                continue
            token, fragment = matched
            for row, key in ((obj, "semantic_event_ids"), (links[obj["visual_id"]], "event_ids")):
                same(row[key], fragment["source_event_ids"], "MULTIREST_SOURCE_EVENT_OBJECT_BINDING_MISMATCH")
                require(row.get("owner_kind") == "printed_multi_rest"
                    and row.get("printed_token_id") == token["token_id"]
                    and row.get("source_measure_ids") == token["source_measure_ids"]
                    and row.get("semantic_staff_id") == fragment["semantic_staff_id"],
                    "MULTIREST_ACTUAL_CARRIER_OBJECT_BINDING_MISMATCH")
