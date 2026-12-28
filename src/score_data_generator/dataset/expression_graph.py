"""Independent source, actual glyph/form and point-attachment product checks."""
from score_data_generator.notation.attachment import common_point, point_owner
from score_data_generator.notation.registry import control_spec
from .contract import require
from .grouped_graph import _fragments, _index, _paired_rows


def _composable_points(semantic):
    return ((semantic.get("composition") or {}).get("policy_id") == "composable-music-v1"
        and (semantic.get("musical_notation") or {}).get("policy_id") == "common-pitched-notation-v1"
        and ('occurrence_plan' not in (semantic.get('musical_notation') or {})
            or 'expression_plan' in semantic['musical_notation']))


def validate_expression_links(semantic, visual, alignment, *, engraving=None):
    explicit = (semantic.get("musical_notation") or {}).get("policy_id") == "common-pitched-notation-v1"
    actual = [r for r in visual["relations"] if "expression_owner" in r]
    aligned = [r for r in alignment["relations"] if "expression_owner" in r]
    if not explicit:
        require(not actual and not aligned, "EXPRESSION_REQUIRES_COMMON_POLICY")
        return
    finger_ids = set()
    if 'fingering_plan' in semantic:
        from .fingering import validate_source
        fingers = validate_source(semantic)
        finger_ids = {row['control_id'] for row in fingers['controls']}
    events = {e['event_id']: e for e in semantic['events']}
    controls = _index([c for c in semantic.get("notation_controls", [])
        if c['control_id'] not in finger_ids and common_point(c, events[c['event_ids'][0]])],
        "control_id", "EXPRESSION_SOURCE_IDS")
    source_maps = [_index(semantic[key], identity, "EXPRESSION_SOURCE_" + key.upper()) for key, identity in
        (("events", "event_id"), ("staves", "staff_id"), ("voices", "voice_id"), ("parts", "part_id"))]
    from score_data_generator.notation.score_display import compact_voice_staves
    compact_staves = compact_voice_staves(semantic)
    owners = {identity: point_owner(c, *source_maps, compact_staves=compact_staves) for identity, c in controls.items()}
    rows = _index(actual, "relation_id", "EXPRESSION_ACTUAL_IDS")
    expected = {i for i, c in controls.items() if c["event_ids"][0] in alignment["event_ids"]}
    if _composable_points(semantic):
        from score_data_generator.notation.document_context import page_measures
        local = page_measures(engraving, visual.get('page_no'))
        required = set(controls) if local is None else {i for i,c in controls.items()
            if source_maps[0][c['event_ids'][0]]['measure_index'] in local}
        require(expected == required, "EXPRESSION_SINGLE_PAGE_ANCHOR_MEMBERSHIP")
    require(set(rows) == expected, "EXPRESSION_ACTUAL_MEMBERSHIP")
    _paired_rows({"relations": actual, "coordinate_space": visual["coordinate_space"]},
        {"relations": aligned}, "relations", "relation_id", rows)
    seen = set()
    for identity, row in rows.items():
        control, owner = controls[identity], owners[identity]
        from .ensemble_display import control_expectation
        printed = control_expectation(semantic, control)
        fragment_owner = {**owner, **({'display_staff_id': printed['display_staff_id']} if printed else {})}
        spec = control_spec(control["kind"], control["value"])
        require(row["expression_owner"] == owner and all(row.get(key) == control.get(key) for key in
            ("kind", "value", "event_ids", "note_ids", "voice_id", "placement", "strokes", "performance_policy", "display_policy"))
            and row.get("semantic_staff_id") == (owner["semantic_staff_id"] if compact_staves is not None else control["staff_id"])
            and row.get("notation_feature_key") == spec.feature_key, "EXPRESSION_ACTUAL_SOURCE_OWNER")
        expected_anchors = control["note_ids"] or control["event_ids"]
        require(row.get("source_endpoint_validation") == row.get("actual_symbol_validation") == "PASSED",
            "EXPRESSION_ACTUAL_VALIDATION")
        for fragment in _fragments(row, visual, seen):
            require(fragment["source_svg_id"] == (printed['carrier_id'] if printed else identity) and all(fragment.get(key) == fragment_owner[key] for key in
                ("semantic_staff_id", "display_staff_id", "voice_id")), "EXPRESSION_FRAGMENT_OWNER")
            require(fragment.get("actual_attachment") == (printed['attachment'] if printed else {"kind": owner["attachment"], "anchor_ids": expected_anchors}),
                "EXPRESSION_ACTUAL_ATTACHMENT")
            attributes = {**dict(spec.mei_attributes), "place": control["placement"]}
            require(fragment.get("actual_attributes") == attributes, "EXPRESSION_ACTUAL_FORM")
            glyphs, wanted = fragment.get("observed_glyphs"), list(spec.glyphs(control["placement"]))
            if spec.geometry_role == "repeated_glyph":
                require(type(glyphs) is list and glyphs.count(wanted[0]) >= 1 and glyphs.count(wanted[1]) == 1
                    and set(glyphs) == set(wanted), "EXPRESSION_ACTUAL_REPEATED_GLYPHS")
            else:
                require(glyphs == wanted, "EXPRESSION_ACTUAL_GLYPHS")
            shapes = fragment.get("shape_numbers")
            require(type(shapes) is list and bool(shapes) and len(shapes) == len(set(shapes))
                and all(type(n) is int and n >= 0 for n in shapes)
                and fragment["geometry"].get("kind") != "NOT_COMPUTED", "EXPRESSION_ACTUAL_INK")
    if _composable_points(semantic):
        from score_data_generator.notation.composable_expressions import check_source
        check_source(semantic)
        _validate_point_objects(semantic, visual, alignment, controls, owners, rows)
        from .expression_plan_graph import validate_hairpin_links
        validate_hairpin_links(semantic, visual, alignment, engraving=engraving)


def _validate_point_objects(semantic, visual, alignment, controls, owners, rows):
    """Join declared point glyphs to the actual primitive inventory and owners.

    Fragment glyph lists and stored PASSED fields cannot establish that the
    corresponding objects still exist. Historical noncomposable contracts
    retain their existing wire requirements.
    """
    from math import isfinite
    from score_data_generator.notation.registry import REGISTRY_VERSION
    objects = _index(visual.get("objects"), "visual_id", "EXPRESSION_OBJECT_IDS")
    links = _index(alignment.get("links"), "visual_id", "EXPRESSION_LINK_IDS")
    require(objects.keys() == links.keys(), "EXPRESSION_OBJECT_LINK_MEMBERSHIP")
    numbers = [obj.get("source_shape_number") for obj in objects.values()]
    require(all(type(n) is int and n > 0 for n in numbers) and len(set(numbers)) == len(numbers),
        "EXPRESSION_OBJECT_SHAPE_IDS")
    by_shape = dict(zip(numbers, objects.values(), strict=True))
    events = {event["event_id"]: event for event in semantic["events"]}
    measures = {measure["number"]: measure["measure_id"] for measure in semantic["measures"]}
    claimed = {}
    for identity, row in rows.items():
        control, owner = controls[identity], owners[identity]
        from .ensemble_display import control_expectation
        printed = control_expectation(semantic, control)
        carrier_id = printed['carrier_id'] if printed else identity
        object_owner = printed['owner'] if printed else owner
        event = events[control["event_ids"][0]]
        spec = control_spec(control["kind"], control["value"])
        # This selected subset has one primitive per point. Keep its portable
        # wire-name check independent of the producer's visual package; the
        # registry glyph and MEI form were checked above.
        expected_classes = [_point_class(control["kind"], control["value"], control["placement"])]
        require(row.get("registry_version") == REGISTRY_VERSION and len(row["fragments"]) == 1,
            "EXPRESSION_POINT_FRAGMENT_CARDINALITY")
        fragment = row["fragments"][0]
        shapes = fragment["shape_numbers"]
        owned = [obj for obj in objects.values() if identity in obj.get("relation_ids", ())]
        require([obj.get("source_shape_number") for obj in owned] == shapes
            and len(shapes) == len(expected_classes) and all(n not in claimed or claimed[n] == carrier_id for n in shapes)
            and all(number in by_shape for number in shapes), "EXPRESSION_POINT_OBJECT_MEMBERSHIP")
        claimed.update((n, carrier_id) for n in shapes)
        require(fragment.get("measure_number") == event["measure_index"]
            and fragment.get("measure_id") == measures[event["measure_index"]],
            "EXPRESSION_POINT_MEASURE_OWNER")
        boxes = []
        for obj, expected_class in zip(owned, expected_classes, strict=True):
            link = links[obj["visual_id"]]
            require(obj.get("class_key") == expected_class
                and obj.get("ontology_id") == "omr.visual.v1/" + expected_class, "EXPRESSION_POINT_OBJECT_GLYPH")
            require(obj.get("owner_kind") == link.get("owner_kind") == "event_anchored_notation_control"
                and all(obj.get(key) == link.get(key) == object_owner[key]
                    for key in ("semantic_staff_id", "display_staff_id", "voice_id"))
                and all(obj.get(key) == link.get(key) == fragment.get(key)
                    for key in ("page_id", "page_no", "system_id", "engraving_system_id",
                        "native_system_number", "measure_id", "measure_number"))
                and obj.get("semantic_event_ids") == link.get("event_ids") == (printed['semantic_event_ids'] if printed else owner["event_ids"])
                and obj.get("tone_ids") == link.get("note_ids")
                and (obj.get('tone_ids') == printed['tone_ids'] if printed else
                    set(obj.get("tone_ids", ())) <= {note["note_id"] for note in event["notes"]})
                and obj.get("relation_ids") == link.get("relation_ids"), "EXPRESSION_POINT_OBJECT_OWNER")
            box = obj.get("geometry", {}).get("bbox_xyxy")
            require(type(box) is list and len(box) == 4
                and all(type(v) in (int, float) and isfinite(v) for v in box)
                and box[0] < box[2] and box[1] < box[3], "EXPRESSION_POINT_OBJECT_GEOMETRY")
            boxes.append(box)
        if visual["coordinate_space"] == "CLEAN_PX":
            envelope = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)]
            actual = fragment["geometry"].get("bbox_xyxy")
            require(type(actual) is list and len(actual) == 4
                and all(type(v) in (int, float) and isfinite(v) for v in actual)
                and all(abs(a - b) <= 1e-6 for a, b in zip(actual, envelope)),
                "EXPRESSION_POINT_FRAGMENT_ENVELOPE")
    from score_data_generator.notation.expression_plan import POINT_TARGETS
    point_classes = {_point_class(*target.split(':'), placement) for target in POINT_TARGETS
                     for placement in ("above", "below")}
    if (semantic.get("tempo_timeline") or {}).get("policy_id") == "anchored-tempo-curve-v2":
        # check_source already binds the exact hold controls. Include their
        # actual primitive classes so extra, unowned fermatas also fail closed.
        point_classes.update(_point_class("fermata", "normal", place) for place in ("above", "below"))
    from score_data_generator.notation.expression_plan import CONTEXT_POLICIES
    if (semantic.get('musical_notation') or {}).get('expression_plan', {}).get('policy_id') in CONTEXT_POLICIES:
        # Contextual wind releases are actual point controls. Include the
        # class even when no breath was requested, so extra glyphs fail closed.
        point_classes.add(_point_class('breath', 'comma', 'above'))
    from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT, RESOURCE_POINTS
    if (semantic.get('musical_notation') or {}).get('expression_plan', {}).get('policy_id') == RESOURCE_CONTEXT:
        # Family-specific marks are not aliases of ordinary articulations.
        # Only registered point forms can enter the common inventory.
        from score_data_generator.contracts.visual_ontology import GLYPHS
        from .instrument_techniques import validate_expression_bows
        known = frozenset(GLYPHS.values())
        require(all(key in known for obj in objects.values()
                    if (key := obj.get('class_key', '')).startswith('articulation_')),
                'EXPRESSION_UNREQUESTED_POINT_OBJECT')
        validate_expression_bows(semantic, visual, alignment, by_shape, links)
        point_classes.update(_point_class(*target.split(':'), place)
            for target in RESOURCE_POINTS if control_spec(*target.split(':')).common_request
            for place in ('above','below'))
    span_shapes=set()
    if 'occurrence_plan' in (semantic.get('musical_notation') or {}):
        # Explicit occurrences retain their separate actual glyph/form owner.
        # A source ID alone cannot exempt an extra glyph from expression checks.
        from .notation_occurrences import validate_links as validate_occurrences
        validate_occurrences(semantic, visual, alignment)
        occurrence_ids = {c['control_id'] for c in semantic['notation_controls'] if c.get('occurrence')}
        span_shapes.update(n for row in visual['relations'] if row['relation_id'] in occurrence_ids
            for fragment in row['fragments'] for n in fragment['shape_numbers'])
    if (semantic.get("musical_notation") or {}).get("combination_policy") == {"policy_id":"pitched-span-context-v1"}:
        point_classes.update(_point_class("ornament", value, "above") for value in ("trill", "mordent", "turn"))
        # A trill extender's initial trill glyph belongs to its validated span,
        # not to the separate point allocator. Never exempt unowned glyphs.
        from .spans_graph import validate_span_links
        validate_span_links(semantic,visual,alignment)
        span_shapes={n for row in visual["relations"] if row.get("span")
            for fragment in row["fragments"] for n in fragment["shape_numbers"]}
    observed={obj["source_shape_number"] for obj in objects.values() if obj.get("class_key") in point_classes}
    require(not set(claimed).intersection(span_shapes) and observed == set(claimed) | observed.intersection(span_shapes),
        "EXPRESSION_UNREQUESTED_POINT_OBJECT")


def _point_class(kind, value, placement):
    # MEI tokens are not visual classes. In particular, stacciss is the
    # wedge pair E4A8/9. Derive the expected key from the source selection
    # and common contracts without consulting the producer's object label.
    from score_data_generator.contracts.visual_ontology import GLYPHS
    spec = control_spec(kind, value)
    require(spec.common_request and spec.min_events == spec.max_events == 1
            and placement in ("above", "below"), "EXPRESSION_POINT_CLASS_SCOPE")
    glyphs = spec.glyphs(placement)
    require(len(glyphs) == 1 and glyphs[0] in GLYPHS, "EXPRESSION_POINT_CLASS_GLYPH")
    return GLYPHS[glyphs[0]]


def _without_geometry(value):
    if type(value) is dict:
        return {key: _without_geometry(child) for key, child in value.items() if key != "geometry"}
    if type(value) is list:
        return [_without_geometry(child) for child in value]
    return value


def load_expression_points(dataset, row, semantic, visual, alignment, transform, read_json, *, capture_map=None, engraving=None):
    """Replay this selected mode's point ink and complete carrier envelopes."""
    if not _composable_points(semantic):
        return None
    clean = dataset.by_id[row["clean_parent_id"]]
    require(clean["sample_id"] == clean["clean_parent_id"] and clean["coordinate_frame"] == "CLEAN_PX"
        and all(clean.get(key) == row.get(key) for key in
            ("parent_id", "font_id", "page_id", "page_no", "view_id", "split", "split_family")),
        "EXPRESSION_CLEAN_LINEAGE")
    payload = read_json(clean["roles"]["visual"])
    cv = payload.get("visual_truth", payload)
    ca = read_json(clean["roles"]["alignment"])
    validate_expression_links(semantic, cv, ca, engraving=engraving)
    identities = {c["control_id"] for c in semantic["notation_controls"]}
    before = [r for r in cv["relations"] if r["relation_id"] in identities]
    after = [r for r in visual["relations"] if r["relation_id"] in identities]
    require(_without_geometry(before) == _without_geometry(after), "EXPRESSION_CAPTURE_SOURCE_OWNER")
    if transform is None:
        require(visual == cv and alignment == ca, "EXPRESSION_CLEAN_PARENT_BINDING")
    else:
        from .primitive_transport import PrimitiveTransport
        replay = PrimitiveTransport(transform["transform"], page_map=capture_map, conservative_clean_bbox=True)
        for original, child in zip(before, after, strict=True):
            for fragment, captured in zip(original["fragments"], child["fragments"], strict=True):
                replay.validate(fragment["geometry"], captured["geometry"], prefix="EXPRESSION_CAPTURE_FRAGMENT")
        original_objects = {obj["visual_id"]: obj for obj in cv["objects"]
            if identities.intersection(obj.get("relation_ids", ()))}
        child_objects = {obj["visual_id"]: obj for obj in visual["objects"]
            if identities.intersection(obj.get("relation_ids", ()))}
        require(original_objects.keys() == child_objects.keys(), "EXPRESSION_CAPTURE_OBJECT_MEMBERSHIP")
        for identity, original in original_objects.items():
            child = child_objects[identity]
            expected = {key: value for key, value in original.items() if key not in {"geometry", "visibility"}}
            actual = {key: value for key, value in child.items() if key not in {"geometry", "visibility", "clean_visibility"}}
            require(actual == expected and child.get("clean_visibility") == original.get("visibility"),
                "EXPRESSION_CAPTURE_OBJECT_OWNER")
            replay.validate(original["geometry"], child["geometry"], prefix="EXPRESSION_CAPTURE_OBJECT")
            clipping = child["geometry"].get("clipping")
            expected_visibility = {"OUTSIDE_PAGE": "OUTSIDE_PAGE", "CLIPPED": "PARTIALLY_CLIPPED"}.get(
                clipping, original.get("visibility"))
            require(child.get("visibility") == expected_visibility, "EXPRESSION_CAPTURE_OBJECT_VISIBILITY")
    from .expression_plan_graph import selected_plan, observation
    return {"status": "ACTUAL_POINT_OBJECTS_AND_OWNERS_VERIFIED", "control_ids": sorted(identities),
        "source_control_count": len(identities), "capture_replay": transform is not None,
        "performance": "NOT_COMPUTED", "exact_visible_ink": "NOT_COMPUTED",
        **(observation(semantic, visual) if selected_plan(semantic) is not None else {})}
