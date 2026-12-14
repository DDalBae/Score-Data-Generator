"""Actual native group and musical-time ink joins with explicit source carriers.

Pinned Verovio clones grouping symbols/labels with new IDs on each system.
Their MEI type/corresp attributes preserve the logical owner: these are checked
directly, never assigned by proximity to a staff or a convenient note.
"""
from dataclasses import asdict
from decimal import Decimal
from score_data_generator.core.wire import json_value
from score_data_generator.mei.grouped import displayed_time_text, time_stamp
from .geometry import envelope_for_shapes, geometry_for_shape
from .semantic_join import source_id


def _fragment(index, node, owner, *, identity, role):
    shapes = index.descendant_shapes(node)
    return {"fragment_id": f"{owner(node)['system_id']}.{identity}.{role}",
        "source_svg_id": source_id(node), **owner(node), "kind": role,
        "geometry": envelope_for_shapes(index, shapes) if shapes else {"kind": "NOT_COMPUTED", "reason": "declared_group_symbol_none", "frame": "CLEAN_PX"},
        "shape_numbers": [s.shape_number for s in shapes]}


def grouped_fragments(index, score, owner, text_regions, *, engraving=None, objects=None):
    from score_data_generator.core.compact_satb import typed_display_staves, typed_display_groups
    from score_data_generator.notation.score_display import staff_numbers
    mapping = engraving.as_mapping() if hasattr(engraving, "as_mapping") else engraving or {}
    page_policy=mapping.get("page_layout",{})
    visibility=page_policy.get("part_label_display")
    policy = page_policy.get("part_labels")
    if policy is not None:
        from score_data_generator.notation.part_labels import resolve_part_labels
        display_by_group = {row["group_id"]: row for row in resolve_part_labels(policy, score).values()}
        if objects is None:
            raise ValueError("PART_LABEL_ACTUAL_OBJECTS_REQUIRED")
    else:
        display_by_group = {}
    displayed_staves = typed_display_staves(score)
    displayed_groups = typed_display_groups(score, part_label_display=visibility)
    groups = {g.group_id: g for g in displayed_groups}
    systems = [n for n in index.elements if n.get("class") == "system" and not index.hidden[n]]
    from score_data_generator.notation.ensemble_display import selected as ensemble_selected, system_topology
    graph=score.as_mapping()
    from score_data_generator.notation.score_display import compact_staff_labels
    paired_labels = compact_staff_labels(graph) if visibility is not None else {}
    ensemble=ensemble_selected(graph)
    visible={system:system_topology(graph,[int(n.get('data-n')) for n in system.iter()
        if n.get('class')=='measure' and not index.hidden[n]])['staff_ids'] for system in systems}
    def leaves(group):
        return list(group.staff_ids) or [s for c in group.child_group_ids for s in leaves(groups[c])]
    group_rows = []
    all_symbols = [n for n in index.elements if n.get("class") == "grpSym" and not index.hidden[n]]
    from score_data_generator.notation.ossia import printed_windows
    auxiliary_groups = {f"ossia_{r['window']['window_id']}_{r['alternative']['alternative_id']}_staffgrp"
        for r in printed_windows(score)}
    if auxiliary_groups:
        auxiliary_groups.add('ossia_auxiliary_container_'+score.score_id)
    auxiliary_symbols = [n for n in all_symbols if n.get('data-type') in auxiliary_groups]
    if any(n.get('data-symbol') != 'none' or index.descendant_shapes(n) for n in auxiliary_symbols):
        raise ValueError('OSSIA_UNDECLARED_FULL_SYSTEM_GROUP_INK')
    all_symbols = [n for n in all_symbols if n not in auxiliary_symbols]
    if any(n.get("data-type") not in groups for n in all_symbols):
        raise ValueError("UNOWNED_ACTUAL_GROUP_SYMBOL")
    for group in displayed_groups:
        members, fragments = leaves(group), []
        display = display_by_group.get(group.group_id)
        # The mixed policy numbers repeated strings. Other labels retain the
        # existing native group-label contract (including one-line snare).
        # Do not infer five measured staff lines for unpitched labels.
        label_scope = (policy is not None and group.role == "part"
            and (policy.get('policy_id') != 'mixed-instrument-part-labels-v1' or display is not None))
        visibility_scope=visibility is not None and bool(group.staff_ids) and not group.child_group_ids
        pair = paired_labels.get(group.group_id)
        if visibility_scope:
            owners = {staff.part_id for staff in displayed_staves if staff.staff_id in members}
            if len(owners) != 1 or (pair and members != [pair["owners"]["display_staff_id"]]):
                raise ValueError("PART_LABEL_DISPLAY_LEAF_OWNER")
            if objects is None:raise ValueError("PART_LABEL_ACTUAL_OBJECTS_REQUIRED")
        part_id = next((staff.part_id for staff in displayed_staves if staff.staff_id == members[0]), None)
        label_owner = {"compact_label_owners": pair["owners"]} if pair else {"part_id": part_id}
        if label_scope and (part_id is None or (len(members)!=1 and (
                graph.get('ensemble_context') is None or len(members) not in (2,3)
                or any(s.part_id!=part_id for s in displayed_staves if s.staff_id in members)))):
            raise ValueError("PART_LABEL_SINGLE_STAFF_OWNER_REQUIRED")
        label_scope=label_scope or visibility_scope
        for system in systems:
            printed_members=[m for m in members if m in visible[system]]
            matches = [n for n in all_symbols if n.get("data-type") == group.group_id and index.ancestor(n, "system") is system]
            if not printed_members:
                orphan_labels=[n for n in system.iter() if n.get('class') in {'label','labelAbbr'}
                    and n.get('data-corresp')=='#'+group.group_id and not index.hidden[n]]
                if any(index.descendant_shapes(n) for n in (*matches,*orphan_labels)):
                    raise ValueError('ENSEMBLE_HIDDEN_GROUP_HAS_INK')
                continue
            if len(matches) != 1 or matches[0].get("data-symbol") != group.symbol:
                raise ValueError("ACTUAL_GROUP_SOURCE_OR_SYMBOL_MISMATCH:" + group.group_id)
            symbol = matches[0]
            shapes = index.descendant_shapes(symbol)
            if bool(shapes) != (group.symbol != "none"):
                raise ValueError("ACTUAL_GROUP_SYMBOL_INK_MISMATCH")
            fragment = _fragment(index, symbol, owner, identity=group.group_id, role="GROUP_SYMBOL")
            first_measure = next((n for n in system.iter() if n.get("class") == "measure" and not index.hidden[n]), None)
            actual_staff_nodes = [n for n in first_measure if n.get("class") == "staff" and not index.hidden[n]]
            actual_numbers = [int(n.get("data-n")) for n in actual_staff_nodes]
            if actual_numbers != [s.number for s in displayed_staves if s.staff_id in visible[system]]:
                raise ValueError("ACTUAL_GROUPED_STAFF_ORDER_MISMATCH")
            fragment.update(staff_ids=printed_members, source_carrier="actual_grpSym_data_type",
                source_staff_instances=[source_id(n) for n in actual_staff_nodes
                    if next(s.staff_id for s in displayed_staves if s.number == int(n.get("data-n"))) in printed_members])
            if ensemble and group.symbol!='none':
                spans=[];spaces=[]
                for staff_node in actual_staff_nodes:
                    identity=next(s.staff_id for s in displayed_staves if s.number==int(staff_node.get('data-n')))
                    if identity not in printed_members:continue
                    lines=[geometry_for_shape(index,s)['bbox_xyxy'] for s in index.descendant_shapes(staff_node)
                        if index.parents.get(s.element) is staff_node]
                    if len(lines)<2:raise ValueError('ENSEMBLE_GROUP_STAFF_LINES')
                    centers=sorted((b[1]+b[3])/2 for b in lines)
                    spans.extend((centers[0],centers[-1]));spaces.extend(b-a for a,b in zip(centers,centers[1:]))
                top,bottom=min(spans),max(spans);space=min(spaces)
                box=fragment['geometry']['bbox_xyxy']
                if not (top-2*space<=box[1]<=top+.1*space and bottom-.1*space<=box[3]<=bottom+2*space):
                    raise ValueError('ENSEMBLE_GROUP_EXCEEDS_VISIBLE_STAFF_SPAN')
            fragment["labels"] = []
            label_nodes = [n for n in system.iter() if n.get("class") in {"label", "labelAbbr"}
                and n.get("data-corresp") == "#" + group.group_id and not index.hidden[n]]
            first_system = owner(symbol)["page_no"] == 1 and owner(symbol)["native_system_number"] == 1
            expected_text = (display["label"] if first_system else display["abbreviation"]) if display is not None else (
                group.label if first_system else group.abbreviation)
            from score_data_generator.notation.document_presentation import label_kind,label_text
            effective_visibility=visibility if visibility_scope else None
            selected_kind=label_kind(effective_visibility,first_system)
            if effective_visibility is not None:
                expected_text=label_text(display if display is not None else {"label":group.label,"abbreviation":group.abbreviation},selected_kind)
                label_nodes=[n for n in label_nodes if index.descendant_shapes(n)]
            if bool(label_nodes) != bool(expected_text) or len(label_nodes) > 1:
                raise ValueError("ACTUAL_GROUP_LABEL_CARDINALITY")
            for label in label_nodes:
                text = "".join(n.get("data-text", "") for n in label.iter() if "omr-text-outline" in n.get("class", "").split())
                if text != expected_text:
                    raise ValueError("ACTUAL_GROUP_LABEL_TEXT_MISMATCH")
                label_fragment = _fragment(index, label, owner, identity=group.group_id, role="GROUP_LABEL")
                label_fragment.update(text=text, source_carrier="actual_label_data_corresp")
                fragment["labels"].append(label_fragment)
                matching_regions = [row for row in text_regions if set(row["source_shape_numbers"]) == set(label_fragment["shape_numbers"])]
                if label_scope:
                    if (not label_fragment["shape_numbers"] or label_fragment["geometry"]["kind"] == "NOT_COMPUTED"
                            or len(matching_regions) != 1 or matching_regions[0]["role"] != "instrument_label"
                            or matching_regions[0]["text"] != text
                            or matching_regions[0]["baseline"]["kind"] != "polyline"
                            or len(matching_regions[0]["baseline"]["points"]) != 2):
                        raise ValueError("PART_LABEL_ACTUAL_OUTLINE_OR_BASELINE_REQUIRED")
                for row in matching_regions:
                    row.update(group_id=group.group_id, source_svg_id=source_id(label), source_alignment="PASSED")
                    if label_scope:
                        row.update(**label_owner, view_id=(score.view_projection.view_id
                            if score.view_projection else "full_score"), font_id=mapping["font_id"])
                        if display is not None:
                            row["display_identity"] = display
                if label_scope:
                    region = matching_regions[0]
                    label_fragment.update(**label_owner, label_kind=(selected_kind if visibility is not None else "full" if first_system else "abbreviation"),
                        group_id=group.group_id, text_region_id=region["region_id"],
                        baseline=region["baseline"], view_id=(score.view_projection.view_id
                            if score.view_projection else "full_score"), font_id=mapping["font_id"])
                    if display is not None:
                        label_fragment["display_identity"] = display
                    from score_data_generator.geometry.part_label_clearance import measure_part_label_clearance
                    from score_data_generator.notation.text_lanes import presentation_staff_lines
                    line_count = presentation_staff_lines(score.as_mapping(), printed_members[0])
                    unit_context = {}
                    if line_count == 1:
                        from score_data_generator.geometry.part_label_clearance import single_line_native_context
                        unit_context["single_line_context"] = single_line_native_context(
                            index, label_fragment, printed_members[0], displayed_staves,
                            page_size=(mapping["page_width"], mapping["page_height"]))
                    label_fragment["clearance"] = measure_part_label_clearance(
                        label_fragment, printed_members[0], objects, text_regions,
                        line_count=line_count, **unit_context)
                    if label_fragment["clearance"]["status"] != "PASSED":
                        raise ValueError("PART_LABEL_ACTUAL_CLEARANCE_REJECTED")
            fragments.append(fragment)
        group_rows.append({**json_value(asdict(group)), **({"display_identity": display} if display is not None else {}),
            "descendant_staff_ids": members,
            "fragments": fragments, "source_alignment": "PASSED"})
    _bar_through(index, score, groups, group_rows, leaves)
    times = []
    measures = {m.number: m.measure_id for m in score.measures}
    actual_measure_ids = {source_id(n) for n in index.elements if n.get("class") == "measure" and not index.hidden[n]}
    for control in score.time_controls:
        if measures[control.anchor.measure_index] not in actual_measure_ids:
            continue
        nodes = [n for n in index.source_instances(control.control_id) if not index.hidden[n]
            and n.get("class") == {"tempo": "tempo", "expression": "dir", "rehearsal": "reh"}[control.kind]]
        if len(nodes) != 1:
            raise ValueError("TIME_CONTROL_ACTUAL_SOURCE_CARDINALITY")
        node = nodes[0]
        if (node.get("data-startid") is not None or owner(node)["measure_id"] != measures[control.anchor.measure_index]
                or Decimal(node.get("data-tstamp", "-1")) != Decimal(time_stamp(control.anchor, score))
                or node.get("data-staff") != str(staff_numbers(score.as_mapping())[control.anchor.staff_id])
                or node.get("data-place") != control.placement):
            raise ValueError("TIME_CONTROL_ACTUAL_ANCHOR_MISMATCH")
        from score_data_generator.core.grouped_layout import grouped_time_layout
        expected_offset = next(r.vertical_offset_vu for r in grouped_time_layout(score).placements if r.control_id == control.control_id)
        if node.get("data-vo") != str(expected_offset) + "vu":
            raise ValueError("TIME_CONTROL_ACTUAL_VISUAL_LANE_MISMATCH")
        bpm = control.metronome_quarter_bpm
        from score_data_generator.core.metronome import DISPLAY_POLICY, decimal_bpm
        expanded_beat = getattr(control, "display_policy", None) == DISPLAY_POLICY
        expected_tempo = ((str(control.metronome_bpm), str(control.beat_unit), decimal_bpm(control.quarter_equivalent_bpm))
            if expanded_beat and control.metronome_bpm is not None else
            (str(bpm), "4", str(bpm)) if bpm is not None else (None, None, None))
        from score_data_generator.notation.document_presentation import tempo_projection,printed_time_text
        projection=tempo_projection(control,page_policy)
        if projection is not None and not projection["metronome_printed"]:
            expected_tempo=(None,None,expected_tempo[2])
        if ((node.get("data-mm"), node.get("data-mm.unit"), node.get("data-midi.bpm")) != expected_tempo
                or expanded_beat and node.get("data-mm.dots") != (str(control.beat_dots) if control.metronome_bpm is not None and (projection is None or projection["metronome_printed"]) else None)):
            raise ValueError("TIME_CONTROL_ACTUAL_METRONOME_MISMATCH")
        texts = [r for r in text_regions if r.get("source_svg_id") == control.control_id]
        musical = hasattr(control, "metronome_bpm")
        actual_text = " ".join(" ".join(t["text"] for t in texts).split()) if musical else texts[0]["text"] if len(texts) == 1 else None
        if actual_text != printed_time_text(control,page_policy):
            raise ValueError("TIME_CONTROL_ACTUAL_TEXT_MISMATCH")
        for text in texts:
            text.update(owner_kind="musical_time", time_control_id=control.control_id,
                time_anchor=json_value(asdict(control.anchor)), source_alignment="PASSED")
        fragment = _fragment(index, node, owner, identity=control.control_id, role="MUSICAL_TIME_CONTROL")
        if not fragment["shape_numbers"]:
            raise ValueError("TIME_CONTROL_WITHOUT_ACTUAL_INK")
        row = {**json_value(asdict(control)), "displayed_text": printed_time_text(control,page_policy),
            "fragments": [fragment], "source_alignment": "PASSED"}
        if getattr(getattr(score.musical, 'tempo_timeline', None), 'policy_id', None) in {'anchored-tempo-curve-v1','anchored-tempo-curve-v2'} and control.kind == 'tempo':
            from .tempo_curve import native_time_anchor
            row['native_time_anchor'] = native_time_anchor(index, node, score, control)
        if musical:
            from .musical import metronome_glyph
            row["metronome_glyph"] = metronome_glyph(index, node, control, page_policy=page_policy)
            if projection is not None:row["tempo_projection"]=projection
        times.append(row)
    return group_rows, times


def _bar_through(index, score, groups, rows, leaves):
    """Check actual vertical gap ink at every measure against deepest group."""
    from score_data_generator.core.compact_satb import typed_display_staves
    by_group = {r["group_id"]: r for r in rows}
    def depth(group):
        return 0 if group.parent_group_id is None else 1 + depth(groups[group.parent_group_id])
    for row in rows:
        row["bar_through_alignment"] = []
    for measure in [n for n in index.elements if n.get("class") == "measure" and not index.hidden[n]]:
        staff_nodes = [n for n in measure if n.get("class") == "staff" and not index.hidden[n]]
        bounds = {}
        for node in staff_nodes:
            shapes = [s for s in index.descendant_shapes(node) if index.parents.get(s.element) is node]
            if not shapes:
                raise ValueError("GROUP_BAR_THROUGH_ACTUAL_STAFF_LINES_MISSING")
            boxes = [geometry_for_shape(index, s)["bbox_xyxy"] for s in shapes]
            bounds[int(node.get("data-n"))] = (min(b[1] for b in boxes), max(b[3] for b in boxes))
        bars = [geometry_for_shape(index, s) for s in index.descendant_shapes(measure)
            if index.ancestor(s.element, "barLine") is not None]
        visible_staves=[s for s in typed_display_staves(score) if s.number in bounds]
        for upper, lower in zip(visible_staves, visible_staves[1:]):
            shared = [g for g in groups.values() if upper.staff_id in leaves(g) and lower.staff_id in leaves(g)]
            group = min(shared, key=lambda g: (len(leaves(g)), -depth(g)))
            y0, y1 = bounds[upper.number][1], bounds[lower.number][0]
            matches = [b for b in bars if b.get("points") and b["bbox_xyxy"][1] <= y0 + 0.6 and b["bbox_xyxy"][3] >= y1 - 0.6]
            if bool(matches) != group.bar_thru:
                raise ValueError("ACTUAL_GROUP_BAR_THROUGH_MISMATCH:" + group.group_id)
            by_group[group.group_id]["bar_through_alignment"].append({"measure_id": source_id(measure),
                "upper_staff_id": upper.staff_id, "lower_staff_id": lower.staff_id,
                "expected_connected": group.bar_thru, "actual_connected": bool(matches),
                "actual_geometry": matches, "status": "PASSED"})
