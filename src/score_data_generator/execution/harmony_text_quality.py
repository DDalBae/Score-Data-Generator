"""Source-derived H3 text carrier, provider and actual envelope admission."""
from dataclasses import asdict
from .quality_io import require, same


def _provider_shapes(index, group, shapes, text):
    import hashlib
    from score_data_generator.geometry.text_envelopes import has_visible_primitive_paint
    from score_data_generator.resources.text_policy import TEXT_POLICY
    require(group.get("data-text-css-sha256") == TEXT_POLICY["sha256"]
            and group.get("data-text-profile") == TEXT_POLICY["profile"], "H3_TEXT_CSS_PROVIDER_BINDING")
    glyphs = [s.element for s in shapes]
    require(all(g.tag.rsplit("}", 1)[-1] == "path" and g.get("data-text-face") in TEXT_POLICY["faces"]
                and g.get("data-text-glyph-sha256") == hashlib.sha256(g.get("d", "").encode("utf-8")).hexdigest()
                and has_visible_primitive_paint(index, index.shape_by_element[g]) for g in glyphs)
            and [g.get("data-text-codepoint") for g in glyphs] == [f"U+{ord(c):04X}" for c in text if c != " "],
            "H3_TEXT_ACTUAL_GLYPH_PROVIDER_BINDING")
    return glyphs


def _measure_harmony_tempo_order(index, score, visual, targets, actual_text, systems, measures):
    """Source-owned complete tempo (words + beat + number), not text alone."""
    from decimal import Decimal, InvalidOperation
    from statistics import median
    from score_data_generator.core.wire import json_value
    from score_data_generator.core.metronome import decimal_bpm
    from score_data_generator.mei.grouped import time_stamp, displayed_time_text
    from score_data_generator.visual.geometry import envelope_for_shapes, geometry_for_shape
    from score_data_generator.visual.musical import metronome_glyph
    from score_data_generator.visual.semantic_join import source_id
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for
    presentation = presentation_for(score)
    controls = getattr(score, "time_controls", ())
    if presentation is not None:
        # The common selector validates every declared technique carrier before
        # separating it from the initial global tempo. Unowned text still fails.
        from score_data_generator.notation.text_lanes import source_control
        selected = source_control(score.as_mapping())
        controls = [c for c in controls if c.control_id == selected['control_id']]
    require(len(controls) == 1 and systems and score.staves, "H3_TEMPO_INITIAL_SOURCE_REQUIRED")
    control, staff = controls[0], score.staves[0]
    require(control.kind == "tempo" and control.scope == "global" and control.placement == "above"
            and bool(control.text.strip()) and control.metronome_bpm is not None
            and control.anchor.measure_index == 1 and control.anchor.onset == 0
            and control.anchor.staff_id == staff.staff_id and control.anchor.part_id == staff.part_id
            and staff.number == 1, "H3_TEMPO_INITIAL_SOURCE_REQUIRED")
    nodes = [n for n in index.source_instances(control.control_id) if "tempo" in n.get("class", "").split()]
    require(len(nodes) == 1, "H3_TEMPO_ACTUAL_CARRIER_REQUIRED")
    node, first_system = nodes[0], systems[0]
    measure = index.ancestor(node, "measure")
    require(index.ancestor(node, "system") is first_system and source_id(measure) == measures[1]
            and measure.get("data-n") == "1" and node.get("data-staff") == str(staff.number)
            and node.get("data-place") == "above" and node.get("data-startid") is None
            and node.get("data-vo") == "6vu"
            and node.get("data-mm") == str(control.metronome_bpm) and node.get("data-mm.unit") == str(control.beat_unit)
            and node.get("data-midi.bpm") == decimal_bpm(control.quarter_equivalent_bpm), "H3_TEMPO_ACTUAL_SOURCE_OWNER")
    try:
        stamp = Decimal(node.get("data-tstamp", ""))
    except InvalidOperation:
        stamp = None
    require(stamp == Decimal(time_stamp(control.anchor, score)), "H3_TEMPO_ACTUAL_TIMESTAMP")
    rows = [r for r in visual["text_regions"] if r.get("source_svg_id") == control.control_id]
    require(len(rows) == 2 and " ".join(" ".join(r["text"] for r in rows).split()) == displayed_time_text(control),
            "H3_TEMPO_COMPLETE_SOURCE_TEXT")
    for region in rows:
        identity = region["region_id"]
        require(identity in actual_text and index.ancestor(actual_text[identity][0], "tempo") is node
                and region.get("role") == "tempo_instruction" and region.get("time_control_id") == control.control_id
                and region.get("time_anchor") == json_value(asdict(control.anchor))
                and region.get("page_id") == visual["page_id"] and region.get("measure_id") == measures[1]
                and region.get("measure_number") == 1 and region.get("native_system_number") == 1
                and region.get("system_id") == visual["page_id"] + ".system_001", "H3_TEMPO_TEXT_SOURCE_OWNER")
        group, shapes, _ = actual_text[identity]
        _provider_shapes(index, group, shapes, region["text"])
    glyph = metronome_glyph(index, node, control)
    require(glyph.get("status") == "PASSED", "H3_TEMPO_ACTUAL_BEAT_GLYPH")
    shapes = list(index.descendant_shapes(node))
    numbers = [s.shape_number for s in shapes]
    expected_numbers = [n for r in rows for n in r["source_shape_numbers"]]
    expected_numbers += [glyph["source_shape_number"], *[g["source_shape_number"] for g in glyph.get("dot_glyphs", ())]]
    require(len(numbers) == len(expected_numbers) == len(set(expected_numbers))
            and set(numbers) == set(expected_numbers), "H3_TEMPO_WHOLE_CARRIER_MEMBERSHIP")
    geometry = envelope_for_shapes(index, shapes)
    actual = [r for r in visual.get("time_controls", ()) if r.get("control_id") == control.control_id]
    require(len(actual) == 1 and len(actual[0].get("fragments", ())) == 1, "H3_TEMPO_ACTUAL_FRAGMENT_REQUIRED")
    fragment = actual[0]["fragments"][0]
    require(fragment.get("source_svg_id") == control.control_id and fragment.get("shape_numbers") == numbers
            and fragment.get("system_id") == visual["page_id"] + ".system_001"
            and fragment.get("measure_id") == measures[1] and fragment.get("measure_number") == 1,
            "H3_TEMPO_ACTUAL_FRAGMENT_SOURCE")
    same(fragment.get("geometry"), geometry, "H3_TEMPO_ACTUAL_FRAGMENT_ENVELOPE")
    staff_nodes = [n for n in measure if n.get("class") == "staff" and n.get("data-n") == "1" and not index.hidden[n]]
    require(len(staff_nodes) == 1, "H3_TEMPO_ACTUAL_STAFF_REQUIRED")
    lines = [geometry_for_shape(index, s)["bbox_xyxy"] for s in index.descendant_shapes(staff_nodes[0])
             if index.parents[s.element] is staff_nodes[0]]
    centers = sorted((b[1] + b[3]) / 2 for b in lines)
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    line_count=presentation_staff_lines(score.as_mapping(),control.anchor.staff_id)
    if line_count != 5:
        axes=[]
        for y in centers:
            if not axes or abs(y-axes[-1])>1e-6:axes.append(y)
        centers=axes
    require(len(centers) == line_count, "H3_TEMPO_FIVE_STAFF_LINES_REQUIRED")
    if line_count == 1:
        from score_data_generator.geometry.staff import declared_native_staff_space
        space = declared_native_staff_space(index, staff_nodes[0], 9.0)
    else:
        space = median(b - a for a, b in zip(centers, centers[1:]))
    require(space > 0, "H3_TEMPO_ACTUAL_STAFF_SPACE")
    first_id = visual["page_id"] + ".system_001"
    row = [t for t in targets if t["system_id"] == first_id]
    from score_data_generator.notation.text_lanes import section_owned_harmony_rows
    require(row or presentation is not None and (not presentation["harmony_display"]
        or section_owned_harmony_rows(score.as_mapping())),
        "H3_TEMPO_HARMONY_ROW_REQUIRED")
    top, box = (min(t["bbox_xyxy"][1] for t in row) if row else None), geometry["bbox_xyxy"]
    gap, required_gap = (top - box[3], .75 * space) if row else (None, None)
    # Same numeric reconstruction tolerance as the existing package text-lanes
    # reader; positive-area H3 isolation is still separately strict area zero.
    if row:
        require(gap >= required_gap - 1e-6, "H3_TEMPO_ABOVE_HARMONY_GAP",
            f"actual={gap}:required={required_gap}:tempo={box}:harmony_top={top}")
    if presentation is not None:
        require(box[3] <= centers[0] - .75 * space + 1e-6, "COMPOSABLE_PRESENTATION_TEMPO_ABOVE_STAFF")
    return {"control_id": control.control_id, "time_anchor": json_value(asdict(control.anchor)),
        "tempo_source_shape_numbers": numbers, "tempo_bbox_xyxy": box,
        "staff_space_px": space, "minimum_gap_per_mille": 750, "required_gap_px": required_gap,
        "actual_gap_px": gap, "harmony_top_px": top, "first_system_id": first_id,
        "harmony_ids": [t["harmony_id"] for t in row], "beat_codepoint": glyph["codepoint"],
        "text_region_ids": [r["region_id"] for r in rows], "coordinate_frame": "CLEAN_PX",
        **({"resolved_presentation": presentation, "chord_row_gap_status":
            "REQUIRED" if presentation["harmony_display"] else "NOT_APPLICABLE_NO_DISPLAYED_HARMONY"}
            if presentation is not None else {})}


def validate_extension_harmony_text(index, score, visual, *, text_outliner=None, page_policy=None, staff=None, alignment=None, engraving=None):
    """Recompute H3 carrier/provider/envelope measurements from the final SVG.

    Publication already re-audits the actual bundled font paths in validate_page.
    A readback witness can pass its verified TextOutliner to repeat that audit.
    Without that object this receipt labels the resource comparison uncomputed;
    actual outline membership, CSS binding and path hashes are still checked.
    No stored source_alignment or prior PASS receipt supplies the geometry.
    """
    from decimal import Decimal, InvalidOperation
    import hashlib
    from score_data_generator.core.harmony_display import is_displayed, displayed_text
    from score_data_generator.core.wire import json_value
    from score_data_generator.geometry.text_envelopes import positive_envelope_overlap, has_visible_primitive_paint
    from score_data_generator.mei.grouped import time_stamp
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
    from score_data_generator.resources.text_policy import TEXT_POLICY
    from score_data_generator.visual.geometry import envelope_for_shapes, geometry_for_shape
    from score_data_generator.visual.semantic_join import source_id
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for

    plan = getattr(getattr(score, "musical", None), "structured_harmony", None)
    presentation = presentation_for(score)
    selected = presentation is not None or getattr(getattr(plan, "policy", None), "policy_id", None) == EXTENSIONS_POLICY
    tagged = (list(getattr(score, "harmonies", ())) if presentation is not None else
        [h for h in getattr(score, "harmonies", ()) if getattr(h, "semantic_policy", None) == EXTENSIONS_POLICY])
    if not selected and not tagged:
        return None
    planned_strategy = score.composition_strategy is not None
    if planned_strategy:
        from score_data_generator.dataset.composition_strategy import validate_source
        source = score.as_mapping()
        validate_source(source)
        from score_data_generator.notation.text_lanes import source_control
        require(presentation is not None, 'STRATEGY_TEXT_SOURCE_POLICY_BINDING')
        # Also binds the public display selection to the timed functional intervals.
        source_control(source, policy_id=presentation['policy_id'])
        require(all(is_displayed(score, h) == presentation['harmony_display'] for h in tagged),
            'STRATEGY_TEXT_SOURCE_POLICY_BINDING')
    require(selected and (bool(tagged) or planned_strategy) and len(tagged) == len(score.harmonies),
        "H3_TEXT_SOURCE_POLICY_BINDING")
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    number=visual.get('page_no',1)
    require(visual.get("page_id") == score.score_id + f"_p{number:03d}"
        and (local is not None or number==1), "H3_TEXT_SINGLE_PAGE_SOURCE_BINDING")
    measures = {m.number: m.measure_id for m in score.measures}
    if local is not None:
        measures = {n:i for n,i in measures.items() if n in local}
        tagged = [h for h in tagged if h.anchor.measure_index in local]
    actual_measures = [n for n in index.elements if "measure" in n.get("class", "").split()
                       and not index.hidden[n] and not index.in_defs[n]]
    from score_data_generator.notation.document_context import printed_measure_starts
    carriers = printed_measure_starts(score.as_mapping(), sorted(measures), engraving)
    require(len(actual_measures) == len(carriers)
            and {source_id(n) for n in actual_measures} == {measures[n] for n in carriers}, "H3_TEXT_ACTUAL_MEASURE_BINDING")
    systems = [n for n in index.elements if "system" in n.get("class", "").split()
               and not index.hidden[n] and not index.in_defs[n]
               and not {"bounding-box", "content-bounding-box"}.intersection(n.get("class", "").split())]
    system_numbers = {node: number for number, node in enumerate(systems, 1)}
    groups = [n for n in index.elements if "omr-text-outline" in n.get("class", "").split()
              and not index.hidden[n] and not index.in_defs[n]]
    require(not any(n.tag.rsplit("}", 1)[-1] in {"text", "tspan"} and not index.hidden[n]
                    and not index.in_defs[n] for n in index.elements), "H3_TEXT_UNOUTLINED_PROVIDER")
    regions = visual.get("text_regions", ())
    region_by_id = {r.get("region_id"): r for r in regions}
    require(len(region_by_id) == len(regions) == len(groups), "H3_TEXT_ACTUAL_REGION_CARDINALITY")
    actual_text, text_shapes = {}, set()
    for group in groups:
        identity = f"text_{index.node_numbers[group]:05d}"
        require(identity in region_by_id, "H3_TEXT_ACTUAL_REGION_MISSING", identity)
        region = region_by_id[identity]
        shapes = list(index.descendant_shapes(group))
        require(shapes and region.get("source_shape_numbers") == [s.shape_number for s in shapes]
                and not text_shapes.intersection(s.shape_number for s in shapes), "H3_TEXT_ACTUAL_SHAPE_BINDING")
        geometry = envelope_for_shapes(index, shapes)
        same(region.get("geometry"), geometry, "H3_TEXT_ACTUAL_ENVELOPE_BINDING")
        require(region.get("text") == group.get("data-text")
                and region.get("font_source") == "verified_bundle_Liberation_css", "H3_TEXT_OUTLINED_PROVIDER_BINDING")
        text_shapes.update(s.shape_number for s in shapes)
        actual_text[identity] = (group, shapes, geometry)
    harmonies = [h for h in tagged if is_displayed(score, h)]
    if presentation is None:
        require(len(harmonies) == len(tagged), "H3_TEXT_DISPLAY_REQUIRED")
    else:
        require(all(type(h.display) is bool and h.display == presentation["harmony_display"] for h in tagged)
            and len(harmonies) == (len(tagged) if presentation["harmony_display"] else 0)
            and (presentation["harmony_display"] or presentation["harmony_display_selection"] in {"explicit", "written_part_projection"}),
            "COMPOSABLE_PRESENTATION_DISPLAY_BINDING")
    actual_harm = [n for n in index.elements if "harm" in n.get("class", "").split()
                   and not index.hidden[n] and not index.in_defs[n]]
    require(len(actual_harm) == len(harmonies)
            and {source_id(n) for n in actual_harm} == {h.harmony_id for h in harmonies}, "H3_TEXT_ACTUAL_CARRIER_CARDINALITY")
    provider_audit = None
    if text_outliner is not None:
        require(text_outliner.css_sha256 == TEXT_POLICY["sha256"], "H3_TEXT_RESOURCE_CSS_BINDING")
        provider_audit = text_outliner.audit(index)
    targets = []
    for harmony in harmonies:
        nodes = [n for n in actual_harm if source_id(n) == harmony.harmony_id]
        require(len(nodes) == 1, "H3_TEXT_ACTUAL_CARRIER_CARDINALITY")
        node = nodes[0]
        measure, system = index.ancestor(node, "measure"), index.ancestor(node, "system")
        source_staff = next((s for s in score.staves if s.staff_id == harmony.anchor.staff_id), None)
        require(source_staff is not None and source_staff.part_id == harmony.anchor.part_id and system in system_numbers
                and source_id(measure) == measures[harmony.anchor.measure_index]
                and measure.get("data-n") == str(harmony.anchor.measure_index)
                and node.get("data-staff") == str(source_staff.number) and node.get("data-place") == "above"
                and node.get("data-startid") is None, "H3_TEXT_ACTUAL_TIME_STAFF_OWNER")
        try:
            actual_stamp = Decimal(node.get("data-tstamp", ""))
        except InvalidOperation:
            actual_stamp = None
        require(actual_stamp == Decimal(time_stamp(harmony.anchor, score)), "H3_TEXT_ACTUAL_TIMESTAMP_BINDING")
        outlines = [g for g in groups if index.ancestor(g, "harm") is node]
        require(len(outlines) == 1, "H3_TEXT_UNIQUE_OUTLINED_PROVIDER")
        group = outlines[0]
        identity = f"text_{index.node_numbers[group]:05d}"
        region = region_by_id[identity]
        require(region.get("role") == "harmony_symbol" and region.get("target_disposition") == "MUSIC_NOTATION_TARGET"
                and region.get("source_svg_id") == harmony.harmony_id and region.get("harmony_id") == harmony.harmony_id
                and region.get("owner_kind") == "harmony" and region.get("page_id") == visual["page_id"]
                and region.get("measure_id") == source_id(measure)
                and region.get("measure_number") == harmony.anchor.measure_index
                and region.get("native_system_number") == system_numbers[system]
                and region.get("system_id") == f"{visual['page_id']}.system_{system_numbers[system]:03d}"
                and region.get("time_anchor") == json_value(asdict(harmony.anchor))
                and region.get("text") == displayed_text(score, harmony), "H3_TEXT_SOURCE_REGION_BINDING")
        shapes, geometry = actual_text[identity][1:]
        require([s.shape_number for s in index.descendant_shapes(node)] == [s.shape_number for s in shapes],
                "H3_TEXT_WHOLE_HARMONY_CARRIER")
        glyphs = _provider_shapes(index, group, shapes, region["text"])
        if presentation is not None:
            staff_nodes = [n for n in measure if "staff" in n.get("class", "").split()
                and n.get("data-n") == str(source_staff.number) and not index.hidden[n]]
            require(len(staff_nodes) == 1, "COMPOSABLE_PRESENTATION_ACTUAL_STAFF")
            lines = [geometry_for_shape(index, s)["bbox_xyxy"] for s in index.descendant_shapes(staff_nodes[0])
                if index.parents[s.element] is staff_nodes[0]]
            centers = sorted((b[1] + b[3]) / 2 for b in lines)
            from statistics import median
            from score_data_generator.notation.text_lanes import presentation_staff_lines
            line_count=presentation_staff_lines(score.as_mapping(),source_staff.staff_id)
            if line_count != 5:
                axes=[]
                for y in centers:
                    if not axes or abs(y-axes[-1])>1e-6:axes.append(y)
                centers=axes
            require(len(centers) == line_count,
                "COMPOSABLE_PRESENTATION_STAFF_LINES")
            if line_count == 1:
                from score_data_generator.geometry.staff import declared_native_staff_space
                space = declared_native_staff_space(index, staff_nodes[0], 9.0)
            else:
                space = median(b-a for a, b in zip(centers, centers[1:]))
            require(space > 0 and geometry["bbox_xyxy"][3] <= centers[0] - .75 * space + 1e-6,
                "COMPOSABLE_PRESENTATION_HARMONY_ABOVE_STAFF")
        targets.append({"harmony_id": harmony.harmony_id, "region_id": identity, "text": region["text"],
            "time_anchor": json_value(asdict(harmony.anchor)), "measure_id": source_id(measure),
            "staff_id": source_staff.staff_id, "part_id": source_staff.part_id, "native_staff_number": source_staff.number,
            "system_id": region["system_id"], "source_shape_numbers": [s.shape_number for s in shapes],
            "bbox_xyxy": geometry["bbox_xyxy"], "glyph_count": len(glyphs),
            "glyph_sha256": [g.get("data-text-glyph-sha256") for g in glyphs]})
    obstacles = [(s.shape_number, geometry_for_shape(index, s)) for s in index.shapes
                 if s.shape_number not in text_shapes and has_visible_primitive_paint(index, s)]
    require(all("bbox_xyxy" in geometry for _, geometry in obstacles), "H3_TEXT_ACTUAL_OBSTACLE_GEOMETRY_MISSING")
    text_pairs, primitive_pairs = 0, 0
    for target in targets:
        for identity, (_, _, geometry) in actual_text.items():
            if identity == target["region_id"]:
                continue
            text_pairs += 1
            area = positive_envelope_overlap(target["bbox_xyxy"], geometry["bbox_xyxy"])
            require(area == 0, "H3_TEXT_FOREIGN_TEXT_ENVELOPE_OVERLAP",
                f"{target['harmony_id']}:{identity}:area={area}:target={target['bbox_xyxy']}:foreign={geometry['bbox_xyxy']}")
        for number, geometry in obstacles:
            primitive_pairs += 1
            area = positive_envelope_overlap(target["bbox_xyxy"], geometry["bbox_xyxy"])
            require(area == 0, "H3_TEXT_NOTATION_ENVELOPE_OVERLAP",
                f"{target['harmony_id']}:{number}:area={area}:target={target['bbox_xyxy']}:foreign={geometry['bbox_xyxy']}")
    if "tempo_presentation" in (page_policy or {}) or local is not None:
        require(staff is not None and alignment is not None,"DOCUMENT_PRESENTATION_ACTUAL_STAFF_AND_ALIGNMENT_REQUIRED")
        from score_data_generator.dataset.harmony_display import validate_tempo_order
        tempo_order=validate_tempo_order(score.as_mapping(),visual,staff,alignment,page_policy=page_policy,engraving=engraving)
    else:
        tempo_order = _measure_harmony_tempo_order(index, score, visual, targets, actual_text, systems, measures)
    return {"policy_id": EXTENSIONS_POLICY if presentation is None else presentation["policy_id"],
        "page_id": visual["page_id"], "final_svg_sha256": index.payload_sha256,
        "coordinate_frame": "CLEAN_PX", "geometry_scope": "actual_primitive_union_envelopes_not_glyph_silhouettes",
        "target_count": len(targets), "outlined_provider_count": len(targets), "targets": targets,
        "foreign_text_pair_count": text_pairs, "notation_primitive_pair_count": primitive_pairs,
        "notation_obstacle_count": len(obstacles), "positive_area_overlap_count": 0, "maximum_overlap_area_px2": 0.,
        "harmony_tempo_order": tempo_order,
        "resource_outline_comparison": "NOT_COMPUTED" if provider_audit is None else "ACTUAL_BUNDLED_OUTLINES_VERIFIED",
        **({"resource_provider_audit": provider_audit} if provider_audit is not None else {})}
