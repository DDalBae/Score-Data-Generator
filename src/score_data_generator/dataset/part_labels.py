"""Independent display/source/outline joins for opt-in same-instrument labels.

This consumer uses pure policy and geometry contracts only. It does not render
fonts, run OCR, or infer ink from metadata; decoded transport remains separate.
"""
from math import isfinite

from .contract import canonical_digest, require
from score_data_generator.notation.part_labels import (
    PartLabels, part_label_binding, resolve_part_labels,
)


def validate_origin_part_labels(identity, parents):
    for p in parents:
        policies=[p.get("source_page_policy",{}),*[v.get("source_page_policy",{}) for v in p.get("score_views",())]]
        if any(any(key in policy for key in ("part_label_display","tempo_presentation")) for policy in policies):
            require(type(identity.get("algorithms")) is dict, "DOCUMENT_PRESENTATION_SOURCE_ALGORITHM_BINDING")
            require(identity.get("algorithms",{}).get("document_presentation")=="document-presentation-v1",
                "DOCUMENT_PRESENTATION_SOURCE_ALGORITHM_BINDING")
    selected = [p.get("source_page_policy", {}).get("part_labels") for p in parents]
    # A run can contain both styled and old parents; export may select only
    # the latter while retaining the complete source run's algorithm map.
    if any(p is not None for p in selected):
        require(type(identity.get("algorithms")) is dict, "PART_LABELS_SOURCE_ALGORITHM_BINDING")
        if identity["algorithms"].get("dispatch") == "composable-music-v1":
            # This wire binds component choices per parent, not by a last-wins
            # global algorithm. Replay its immutable request before accepting
            # the exact selected page policy; a marker alone is insufficient.
            from .composition_source_authority import _origin
            expected, _ = _origin(identity, parents)
            for parent, policy in zip(parents, selected):
                if policy is None:
                    continue
                frozen = expected[parent["parent_id"]]
                require(parent.get("source_composition") == frozen["composition"]
                    and parent.get("source_page_policy") == frozen.get(
                        "print_page_layout", frozen["intent"]["page_layout"]),
                    "PART_LABELS_COMPOSABLE_REQUEST_BINDING")
        else:
            require(identity.get("algorithms", {}).get("part_labels") == "same-instrument-part-labels-v1",
                "PART_LABELS_SOURCE_ALGORITHM_BINDING")


def resolved_display(semantic, visual, alignment, engraving):
    policy = (engraving or {}).get("page_layout", {}).get("part_labels")
    if policy is None and "part_label_display" in (engraving or {}).get("page_layout",{}):
        require("part_label_binding" not in visual and "part_label_binding" not in alignment,"PART_LABELS_UNREQUESTED_RECEIPT")
        return {}
    if policy is None:
        for graph in (visual, alignment):
            require("part_label_binding" not in graph, "PART_LABELS_REQUIRED_ENGRAVING_CONTEXT")
            for group in graph.get("staff_groups", ()):
                require("display_identity" not in group, "PART_LABELS_UNREQUESTED_GROUP_STYLE")
                for fragment in group.get("fragments", ()):
                    for label in fragment.get("labels", ()):
                        require(not set(label) & {"part_id", "label_kind", "text_region_id", "clearance",
                            "baseline", "font_id", "view_id", "display_identity"},
                            "PART_LABELS_UNREQUESTED_LABEL_STYLE")
            for region in graph.get("text_regions", ()):
                if region.get("role") == "instrument_label":
                    require(not set(region) & {"part_id", "font_id", "view_id", "display_identity"},
                        "PART_LABELS_UNREQUESTED_REGION_STYLE")
        return {}
    expected = part_label_binding(PartLabels.from_mapping(policy), semantic)
    require(visual.get("part_label_binding") == alignment.get("part_label_binding") == expected,
        "PART_LABELS_RECEIPT_BINDING")
    return resolve_part_labels(PartLabels.from_mapping(policy), semantic)


def _box(geometry, frame):
    require(type(geometry) is dict and geometry.get("frame") == frame
        and geometry.get("kind") not in (None, "NOT_COMPUTED"), "PART_LABELS_GEOMETRY_REQUIRED")
    box = geometry.get("bbox_xyxy")
    require(type(box) is list and len(box) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in box)
        and box[0] <= box[2] and box[1] <= box[3], "PART_LABELS_FINITE_GEOMETRY")
    return box

def _legacy_group_labels(source,row,visual,text,used_shapes,used_regions,other_shapes):
    """A leaf selector leaves nonleaf labels on their exact old group owners."""
    require(all(row.get(k)==v for k,v in source.items()) and row.get('source_alignment')=='PASSED',
        'PART_LABELS_LEGACY_GROUP_SOURCE')
    for fragment in row['fragments']:
        first=fragment.get('page_no')==1 and fragment.get('native_system_number')==1
        expected=source['label'] if first else source['abbreviation']
        labels=fragment.get('labels',())
        require(len(labels)==int(bool(expected)),'PART_LABELS_LEGACY_GROUP_CARDINALITY')
        for label in labels:
            require(not set(label)&{'part_id','label_kind','text_region_id','clearance','baseline','font_id','view_id','display_identity'},
                'PART_LABELS_LEGACY_GROUP_UNREQUESTED_LABEL_STYLE')
            numbers=label.get('shape_numbers')
            require(type(numbers) is list and bool(numbers) and all(type(n) is int and n>0 for n in numbers)
                and len(numbers)==len(set(numbers)) and not used_shapes.intersection(numbers)
                and not other_shapes.intersection(numbers),'PART_LABELS_SHAPE_OWNER')
            matches=[r for r in text.values() if r.get('group_id')==source['group_id']
                and r.get('system_id')==fragment['system_id'] and r.get('source_svg_id')==label.get('source_svg_id')]
            require(len(matches)==1,'PART_LABELS_LEGACY_GROUP_TEXT')
            region=matches[0]
            require(not set(region)&{'part_id','font_id','view_id','display_identity'},
                'PART_LABELS_LEGACY_GROUP_UNREQUESTED_REGION_STYLE')
            require(region['region_id'] not in used_regions and label.get('text')==region.get('text')==expected
                and label.get('source_carrier')=='actual_label_data_corresp'
                and region.get('source_shape_numbers')==numbers and region.get('role')=='instrument_label'
                and region.get('source_alignment')=='PASSED'
                and region.get('font_source')=='verified_bundle_Liberation_css'
                and region.get('target_disposition')=='DOCUMENTED_NON_TARGET_TEXT'
                and region.get('geometry')==label.get('geometry')
                and all(label.get(k)==region.get(k)==fragment.get(k) for k in
                    ('page_id','page_no','system_id','native_system_number')),
                'PART_LABELS_LEGACY_GROUP_OUTLINE')
            box=_box(label['geometry'],'CLEAN_PX');baseline=region.get('baseline')
            _box(baseline,'CLEAN_PX')
            from .primitive_transport import clean_linear_geometry
            clean_linear_geometry(baseline,prefix='PART_LABELS_LEGACY_BASELINE')
            require(baseline.get('kind')=='polyline' and len(baseline.get('points',()))==2
                and baseline['points'][0]!=baseline['points'][1]
                and 0<=box[0]<box[2]<=visual['raster_size'][0]
                and 0<=box[1]<box[3]<=visual['raster_size'][1], 'PART_LABELS_LEGACY_GROUP_GEOMETRY')
            used_shapes.update(numbers);used_regions.add(region['region_id'])



def single_line_label_context(semantic, visual, staff, label, first_staff_id, *, engraving=None):
    """Rebuild the optional unit context from clean surfaces and actual ink."""
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.geometry.part_label_clearance import SINGLE_LINE_UNIT_POLICY
    require(type(staff) is dict and staff.get("coordinate_space") == "RASTER_PIXEL"
        and staff.get("page_id") == visual.get("page_id") == label.get("page_id"),
        "PART_LABELS_SINGLE_LINE_CLEAN_FRAME")
    frames = staff.get("frames", {})
    require(type(frames) is dict and frames.get("raster_size") == visual.get("raster_size"),
        "PART_LABELS_SINGLE_LINE_CLEAN_FRAME")
    require(frames == PageFrames(tuple(frames.get("svg_viewbox", ())),
        tuple(frames.get("raster_size", ()))).as_mapping(), "PART_LABELS_SINGLE_LINE_CLEAN_FRAME")
    provenance = staff.get("staff_unit_provenance", {})
    require(provenance.get("declared_unit") == 9.0
        and provenance.get("single_line_interline_spacing") == "NOT_MEASURABLE_SINGLE_LINE",
        "PART_LABELS_SINGLE_LINE_DECLARED_PROVENANCE")
    basis = label.get("clearance", {}).get("staff_space_basis", {})
    from score_data_generator.geometry.part_label_clearance import SINGLE_STAFF_PAGE_UNIT_POLICY
    if basis.get("policy_id") == SINGLE_STAFF_PAGE_UNIT_POLICY:
        system_surfaces = [s for s in staff.get("surfaces", ()) if s.get("system_id") == label.get("system_id")]
        require(engraving is not None and len(semantic.get("staves", ())) == len(system_surfaces) == 1
            and system_surfaces[0].get("display_staff_id") == first_staff_id
            and presentation_staff_lines(semantic, first_staff_id) == 1
            and provenance.get("native_runtime") == "Verovio 6.2.1"
            and provenance.get("one_line_basis") == "explicit_native_unit_transformed_through_actual_staff_and_page_matrices",
            "PART_LABELS_SINGLE_STAFF_SCALE_SCOPE")
        return {"policy_id": SINGLE_STAFF_PAGE_UNIT_POLICY, "surface": system_surfaces[0],
            "page_size": [engraving["page_width"], engraving["page_height"]],
            "raster_size": frames["raster_size"], "definition_viewbox": basis.get("definition_viewbox"),
            "native_to_clean_linear": basis.get("native_to_clean_linear")}
    require(basis.get("policy_id") == SINGLE_LINE_UNIT_POLICY, "PART_LABELS_SINGLE_LINE_UNIT_RECEIPT")
    reference_id = basis.get("reference_staff_id")
    require(presentation_staff_lines(semantic, first_staff_id) == 1
        and presentation_staff_lines(semantic, reference_id) == 5,
        "PART_LABELS_SINGLE_LINE_TYPED_REFERENCE")
    def surface(identity):
        rows = [s for s in staff.get("surfaces", ()) if s.get("display_staff_id") == identity
            and s.get("system_id") == label.get("system_id")]
        require(len(rows) == 1, "PART_LABELS_SINGLE_LINE_SURFACE_MEMBERSHIP")
        return rows[0]
    return {"surface": surface(first_staff_id), "reference_surface": surface(reference_id),
        "reference_staff_id": reference_id, "native_to_clean_linear": basis.get("native_to_clean_linear"),
        "reference_native_to_clean_linear": basis.get("reference_native_to_clean_linear")}


def single_line_staff_required(semantic):
    return any(s.get("line_count") == 1 for s in semantic.get("staves", ()))

def validate_label_membership(semantic, engraving, visual, alignment, *, staff=None):
    """Bind all actual clean labels, including the unrenamed Viola and Cello."""
    resolved = resolved_display(semantic, visual, alignment, engraving)
    from score_data_generator.notation.document_presentation import label_kind,label_text
    visibility=engraving.get("page_layout",{}).get("part_label_display")
    require(visual.get("coordinate_space") == "CLEAN_PX", "PART_LABELS_CLEAN_FRAME")
    systems = engraving["systems"]
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    require(local is not None or all(s["page_number"] == 1 for s in systems), "PART_LABELS_ONE_PAGE")
    if local is not None:
        systems = [s for s in systems if s['page_number'] == visual['page_no']]
    from score_data_generator.notation.score_display import display_groups, compact_staff_labels
    groups = {g["group_id"]: g for g in display_groups(semantic, part_label_display=visibility)}
    pairs = compact_staff_labels(semantic) if visibility is not None else {}
    if semantic.get('percussion_groove') is not None and visibility is not None:
        require(len(groups) == 1 and
                [g['group_id'] for g in visual.get('staff_groups', ())] == list(groups)
                and visual['staff_groups'] == alignment.get('staff_groups'),
                'GROOVE_LABEL_DISPLAY_GROUP')
    if pairs:
        require([g["group_id"] for g in visual["staff_groups"]] == list(groups),
                "PART_LABELS_COMPACT_DISPLAY_GROUPS")
    staff_parts = {s["staff_id"]: s["part_id"] for s in semantic["staves"]}
    text = {r["region_id"]: r for r in visual["text_regions"]}
    require(len(text) == len(visual["text_regions"]), "PART_LABELS_DUPLICATE_TEXT_REGION")
    used_shapes, used_regions, observations = set(), set(), []
    other_shapes = {o.get("source_shape_number") for o in visual["objects"]}
    other_shapes.update(n for r in visual["text_regions"] if r.get("role") != "instrument_label"
        for n in r.get("source_shape_numbers", ()))
    from score_data_generator.geometry.part_label_clearance import measure_part_label_clearance
    for row in visual["staff_groups"]:
        source = groups[row["group_id"]]
        mixed_labels = engraving.get('page_layout', {}).get('part_labels', {}).get('policy_id') == 'mixed-instrument-part-labels-v1'
        if mixed_labels and visibility is None and not any(staff_parts[s] in resolved for s in source['staff_ids']):
            require(row in alignment.get('staff_groups',()), 'PART_LABELS_LEGACY_GROUP_ALIGNMENT')
            _legacy_group_labels(source, row, visual, text, used_shapes, used_regions, other_shapes)
            continue
        if visibility is not None and (not source['staff_ids'] or source['child_group_ids']):
            require(row in alignment.get('staff_groups',()),'PART_LABELS_LEGACY_GROUP_ALIGNMENT')
            _legacy_group_labels(source,row,visual,text,used_shapes,used_regions,other_shapes)
            continue
        if not source["staff_ids"] or not source["label"] and visibility is None:
            continue
        pair = pairs.get(source["group_id"])
        owner_ids = {staff_parts[s] for s in source["staff_ids"]}
        require(len(owner_ids) == 1, "PART_LABELS_LEAF_OWNER")
        owner_id = next(iter(owner_ids))
        label_owner = {"compact_label_owners": pair["owners"]} if pair else {"part_id": owner_id}
        display = None if pair else resolved.get(owner_id)
        effective = display or source
        if (semantic.get('view_projection') or {}).get('ensemble_display') is not None:
            from score_data_generator.notation.ensemble_display import system_topology
            visible={s['system_id']:system_topology(semantic,s['measure_numbers'])['staff_ids'] for s in systems}
            required_systems={s['system_id'] for s in systems if set(source['staff_ids']) & set(visible[s['system_id']])}
            require({f['engraving_system_id'] for f in row['fragments']}==required_systems
                and len(row['fragments'])==len(required_systems),'PART_LABELS_ENSEMBLE_SYSTEM_CARDINALITY')
        else:
            visible={s['system_id']:source['staff_ids'] for s in systems}
            require(len(row["fragments"]) == len(systems), "PART_LABELS_SYSTEM_CARDINALITY")
        for fragment in row["fragments"]:
            number = fragment.get("native_system_number")
            require(type(number) is int and 1 <= number <= len(systems)
                and fragment.get("engraving_system_id") == systems[number - 1]["system_id"]
                and fragment.get("system_id") == visual["page_id"] + f".system_{number:03d}"
                and fragment.get("page_id") == visual["page_id"] and fragment.get("page_no") == visual['page_no'],
                "PART_LABELS_SYSTEM_OWNER")
            labels = fragment["labels"]
            kind=label_kind(visibility,fragment['page_no']==1 and fragment["native_system_number"]==1)
            expected_text=label_text(effective,kind)
            require(len(labels) == (int(bool(expected_text)) if visibility is not None else 1), "PART_LABELS_LABEL_CARDINALITY")
            if not labels:
                observations.append({**label_owner,"group_id":source["group_id"],"ordinal":display["ordinal"] if display else None,
                    "selected_kind":kind,"state":"SOURCE_ONLY_NOT_PRINTED","system_id":fragment["system_id"],"actual_label_count":0})
                continue
            label = labels[0]
            require(label["text"] == expected_text and label.get("source_carrier") == "actual_label_data_corresp",
                "PART_LABELS_ACTUAL_TEXT")
            numbers = label.get("shape_numbers")
            require(type(numbers) is list and numbers and all(type(n) is int and n > 0 for n in numbers)
                and len(numbers) == len(set(numbers)) and not used_shapes.intersection(numbers)
                and not other_shapes.intersection(numbers),
                "PART_LABELS_SHAPE_OWNER")
            used_shapes.update(numbers)
            matches = [r for r in text.values() if r.get("group_id") == source["group_id"]
                and r.get("system_id") == fragment["system_id"] and r.get("source_svg_id") == label["source_svg_id"]]
            require(len(matches) == 1, "PART_LABELS_TEXT_MEMBERSHIP")
            region = matches[0]
            require(region["region_id"] not in used_regions and region["text"] == expected_text
                and region["source_shape_numbers"] == numbers
                and region["role"] == "instrument_label"
                and region["target_disposition"] == "DOCUMENTED_NON_TARGET_TEXT"
                and region["font_source"] == "verified_bundle_Liberation_css"
                and region["source_alignment"] == "PASSED", "PART_LABELS_OUTLINE_MEMBERSHIP")
            used_regions.add(region["region_id"])
            require(all(label.get(k) == fragment.get(k) == region.get(k)
                for k in ("page_id", "page_no", "system_id", "native_system_number")), "PART_LABELS_ACTUAL_FRAME_OWNER")
            box = _box(label["geometry"], "CLEAN_PX")
            require(region["geometry"] == label["geometry"], "PART_LABELS_REGION_GEOMETRY")
            baseline = region["baseline"]
            _box(baseline, "CLEAN_PX")
            require(baseline.get("kind") == "polyline" and len(baseline.get("points", [])) == 2,
                "PART_LABELS_BASELINE_REQUIRED")
            for point in baseline["points"]:
                require(type(point) is list and len(point) == 2
                    and all(type(v) in (int, float) and isfinite(v) for v in point), "PART_LABELS_BASELINE_FINITE")
            from .primitive_transport import clean_linear_geometry
            clean_linear_geometry(baseline, prefix="PART_LABELS_BASELINE")
            require(baseline["points"][0] != baseline["points"][1], "PART_LABELS_BASELINE_ADVANCE")
            require(all({k: r[k] for k in ("part_id", "compact_label_owners") if k in r} == label_owner
                        for r in (label, region))
                and label.get("group_id") == source["group_id"]
                and label.get("text_region_id") == region["region_id"]
                and label.get("baseline") == baseline
                and label.get("font_id") == region.get("font_id") == engraving["font_id"]
                and label.get("view_id") == region.get("view_id") == visual.get("view_id")
                and label.get("label_kind") == (kind if visibility is not None else "full" if fragment['page_no'] == 1 and fragment["native_system_number"] == 1 else "abbreviation"),
                "PART_LABELS_LABEL_OWNER")
            width, height = visual["raster_size"]
            require(0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height,
                "PART_LABELS_PAGE_BOUNDS")
            if display is not None:
                require(label.get("display_identity") == region.get("display_identity") == display,
                    "PART_LABELS_RESOLVED_OWNER")
            else:
                require("display_identity" not in label and "display_identity" not in region,
                    "PART_LABELS_UNREQUESTED_DISPLAY_OWNER")
            measure_input = {**label, "text_region_id": region["region_id"]}
            printed_members=[s for s in source['staff_ids'] if s in visible[fragment['engraving_system_id']]]
            from score_data_generator.notation.text_lanes import presentation_staff_lines
            line_count = presentation_staff_lines(semantic, printed_members[0])
            unit_context = {}
            if line_count == 1:
                unit_context["single_line_context"] = single_line_label_context(
                    semantic, visual, staff, label, printed_members[0], engraving=engraving)
            measured = measure_part_label_clearance(measure_input, printed_members[0],
                visual["objects"], visual["text_regions"], line_count=line_count, **unit_context)
            require(measured["status"] == "PASSED", "PART_LABELS_CLEARANCE_REQUIRED")
            require(label.get("clearance") == measured, "PART_LABELS_CLEARANCE_BINDING")
            observations.append({**label_owner, "group_id": source["group_id"],
                "ordinal": display["ordinal"] if display else None, "text": expected_text,
                "system_id": fragment["system_id"], "shape_count": len(numbers), "clearance": measured})
    actual_regions = {r["region_id"] for r in visual["text_regions"] if r["role"] == "instrument_label"}
    require(used_regions == actual_regions, "PART_LABELS_TEXT_EXCLUSIVE_MEMBERSHIP")
    return observations


def load_part_labels(dataset, row, render, source, semantic, visual, alignment, transform, read_json, *, capture_map=None):
    from .page_policy import selected_page_policy
    parent = dataset.parents[row["parent_id"]]
    page_policy = selected_page_policy(parent, row.get("view_id")) or {}
    if "part_labels" not in page_policy:
        require("part_label_binding" not in visual and "part_label_binding" not in alignment,
            "PART_LABELS_UNREQUESTED_RECEIPT")
        return None
    policy = PartLabels.from_mapping(page_policy["part_labels"])
    require("engraving" in render, "PART_LABELS_ENGRAVING_REQUIRED")
    engraving = read_json(render["engraving"])
    require(engraving.get("page_layout") == page_policy, "PART_LABELS_SOURCE_POLICY_BINDING")
    from .page_policy import validate_page_engraving
    validate_page_engraving(page_policy, engraving, semantic, render)
    full_binding = part_label_binding(policy, source)
    view_binding = part_label_binding(policy, semantic)
    require(full_binding["full_source_part_order"] == view_binding["full_source_part_order"]
        and view_binding["source_semantic_sha256"] == canonical_digest(source), "PART_LABELS_FULL_SOURCE_BINDING")
    clean = dataset.by_id[row["clean_parent_id"]]
    require(clean["parent_id"] == row["parent_id"] and clean.get("view_id") == row.get("view_id")
        and clean["font_id"] == row["font_id"] and clean["split"] == row["split"], "PART_LABELS_CLEAN_PARENT")
    cv = read_json(clean["roles"]["visual"])
    cv = cv.get("visual_truth", cv)
    ca = read_json(clean["roles"]["alignment"])
    unit_context = {}
    if single_line_staff_required(semantic):
        unit_context["staff"] = read_json(clean["roles"]["staff_truth"])
    observations = validate_label_membership(semantic, engraving, cv, ca, **unit_context)
    require(visual.get("part_label_binding") == cv.get("part_label_binding") == alignment.get("part_label_binding"),
        "PART_LABELS_CLEAN_PARENT_RECEIPT")
    if transform is not None:
        from .primitive_transport import PrimitiveTransport
        replay = PrimitiveTransport(transform["transform"], page_map=capture_map)
        before_rows = [r for r in cv["text_regions"] if r["role"] == "instrument_label"]
        after_rows = [r for r in visual["text_regions"] if r["role"] == "instrument_label"]
        before = {r["region_id"]: r for r in before_rows}
        after = {r["region_id"]: r for r in after_rows}
        require(len(before) == len(before_rows) and len(after) == len(after_rows),
            "PART_LABELS_CAPTURE_DUPLICATE_REGION")
        require(before.keys() == after.keys(), "PART_LABELS_CAPTURE_MEMBERSHIP")
        for name, original in before.items():
            child = after[name]
            require(all(child.get(k) == v for k, v in original.items() if k not in {"geometry", "baseline"}),
                "PART_LABELS_CAPTURE_OWNER")
            replay.validate(original["geometry"], child["geometry"], prefix="PART_LABELS_CAPTURE")
            replay.validate(original["baseline"], child["baseline"], prefix="PART_LABELS_BASELINE")
        def labels(graph):
            rows = [label for group in graph["staff_groups"]
                for fragment in group["fragments"] for label in fragment.get("labels", ())
                if "text_region_id" in label]
            by_id = {label["text_region_id"]: label for label in rows}
            mixed = policy.as_mapping()['policy_id'] == 'mixed-instrument-part-labels-v1'
            if 'part_label_display' in page_policy or mixed:
                for group in graph['staff_groups']:
                    if not mixed and group['staff_ids'] and not group['child_group_ids']:continue
                    for fragment in group['fragments']:
                        for label in fragment.get('labels',()):
                            if 'text_region_id' in label:
                                continue
                            matches=[r for r in graph['text_regions'] if r.get('group_id')==group['group_id']
                                and r.get('source_svg_id')==label.get('source_svg_id')
                                and r.get('system_id')==fragment['system_id']]
                            require(len(matches)==1 and matches[0]['region_id'] not in by_id,
                                'PART_LABELS_CAPTURE_LEGACY_GROUP_MEMBERSHIP')
                            by_id[matches[0]['region_id']]=label
                            rows.append(label)
            require(len(by_id) == len(rows), "PART_LABELS_CAPTURE_DUPLICATE_FRAGMENT")
            return by_id
        original_labels, child_labels = labels(cv), labels(visual)
        require(original_labels.keys() == child_labels.keys() == before.keys(),
            "PART_LABELS_CAPTURE_FRAGMENT_MEMBERSHIP")
        for name, original in original_labels.items():
            child = child_labels[name]
            require(all(child.get(k) == v for k, v in original.items() if k not in {"geometry", "baseline"}),
                "PART_LABELS_CAPTURE_FRAGMENT_OWNER")
            replay.validate(original["geometry"], child["geometry"], prefix="PART_LABELS_CAPTURE_FRAGMENT")
            if 'baseline' in original:
                replay.validate(original["baseline"], child["baseline"], prefix="PART_LABELS_CAPTURE_FRAGMENT_BASELINE")
            else:
                require('baseline' not in child,'PART_LABELS_CAPTURE_FRAGMENT_OWNER')
    return {"policy_id": policy.as_mapping()["policy_id"], "status": "PASSED",
        "source_semantic_sha256": canonical_digest(source), "view_semantic_sha256": canonical_digest(semantic),
        "clean_parent_id": row["clean_parent_id"], "observations": observations,
        "label_occurrences": (sum("shape_count" in r for r in observations) if "part_label_display" in page_policy else len(observations)), "capture_geometry_replayed": transform is not None,
        "child_label_visibility": "UNKNOWN" if transform is not None else "METADATA_BOUND_OUTLINE_GEOMETRY",
        "exact_visible_ink": "NOT_COMPUTED", "recognition": "NOT_COMPUTED"}
