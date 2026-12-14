"""Independent source/state/actual numeric-meter joins for bar timelines.

Native extraction validates SVG meter attributes and glyph providers. This
consumer binds each retained occurrence to its requested destination and actual
digit objects; a courtesy occurrence never replaces the destination signature.
"""
from math import isfinite
from fractions import Fraction

from .contract import require
from .grouped_graph import _index, _ratio


_OWNER = ("source_svg_id", "state_id", "display_staff_id", "measure_id",
    "measure_number", "page_id", "page_no", "system_id", "engraving_system_id",
    "native_system_number")


def _digits(visual):
    rows = visual.get("objects")
    require(type(rows) is list and all(type(row) is dict for row in rows), "METER_TIMELINE_OBJECTS")
    return [row for row in rows if isinstance(row.get("class_key"), str)
        and row["class_key"].startswith("meter_")]


def _box(obj, frame):
    geometry = obj.get("geometry")
    require(type(geometry) is dict and geometry.get("kind") not in {None, "NOT_COMPUTED"}
        and geometry.get("frame") == frame, "METER_TIMELINE_DIGIT_GEOMETRY")
    box = geometry.get("bbox_xyxy")
    require(type(box) is list and len(box) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in box)
        and box[0] < box[2] and box[1] < box[3], "METER_TIMELINE_DIGIT_GEOMETRY")
    return box


def validate_meter_timeline_links(semantic, visual, alignment, *, engraving=None):
    """Join the validated source timeline to one complete page's meter ink."""
    from .meter_timeline import timeline_policy
    policy = timeline_policy(semantic)
    if policy is None:
        return None
    from score_data_generator.notation.meter_timeline import GROUPED_METERS, selected
    grouped = selected(policy)
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get("page_no"))
    frame = visual.get("coordinate_space")
    require(frame in {"CLEAN_PX", "DEGRADED_PX"} and (local is not None or visual.get("page_no") == 1)
        and visual.get("score_id") == semantic["score_id"]
        and visual.get("page_id") == alignment.get("page_id"), "METER_TIMELINE_PAGE")
    page = visual["page_no"]
    if local is not None:
        require(engraving.get("score_id") == semantic["score_id"]
            and visual["page_id"] == f'{semantic["score_id"]}_p{page:03d}', "METER_TIMELINE_DOCUMENT_BINDING")
        page_systems = [s for s in engraving["systems"] if s["page_number"] == page]
    staves = _index(semantic.get("staves"), "staff_id", "METER_TIMELINE_INK_STAFF_IDS")
    staff_order = {identity: i for i, identity in enumerate(staves)}
    numbers = [1, *(row["measure_index"] for row in policy["changes"])]
    from score_data_generator.notation.metric_segments import selected as segmented, changes as segment_changes
    segmented_context=segmented(policy)
    if segmented_context:
        first=semantic['state_timeline'][0]
        coordinates=[(1,Fraction(0)), *((r['measure_index'],Fraction(*r['onset'])) for r in
            segment_changes(policy,(first['meter_count'],first['meter_unit']),first['beat_groups']))]
        numbers=[n for n,q in coordinates]
    else:coordinates=[(n,Fraction(0)) for n in numbers]
    source_states = semantic.get("state_timeline")
    _index(source_states, "state_id", "METER_TIMELINE_INK_STATE_IDS")
    require(all(type(row.get("staff_id")) is str and type(row.get("measure_index")) is int
        and type(row.get("meter_count")) is int and type(row.get("meter_unit")) is int
        and (row["meter_count"], row["meter_unit"]) in (GROUPED_METERS if grouped else {(3, 4), (4, 4)})
        for row in source_states),
        "METER_TIMELINE_INK_SOURCE_STATES")
    from .tonal_context import selected as tonal_selected, validate_tonal_source
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    meter_states = source_states
    if tonal_selected(semantic) or metric_selected(semantic):
        # Key/mode/clef declarations belong to the same chronological source
        # timeline. Validate every axis, then select only actual meter-policy
        # declaration coordinates for the numeric ink join. A key-only state
        # must neither require another meter glyph nor replace its owner ID.
        if metric_selected(semantic):
            from .metric_rhythm import validate_states
            validate_states(semantic)
        else:
            validate_tonal_source(semantic)
        meter_states = [row for row in source_states if (row['measure_index'],_ratio(row['onset'])) in coordinates]
        if metric_selected(semantic):
            # The selected shared state owner serializes chronological rows
            # per staff. Numeric occurrences are compared in score order.
            meter_states.sort(key=lambda row: (row['measure_index'], _ratio(row['onset']), staff_order[row['staff_id']]))
    states = {(row.get("staff_id"), row.get("measure_index"),
        _ratio(row.get('onset',{'numerator':0,'denominator':1}))): row for row in meter_states}
    measures = {row["number"]: row for row in semantic["measures"]}
    expected_states = [(identity, number, onset) for number,onset in coordinates for identity in staves]
    require(staves and len(states) == len(meter_states)
        and list(states) == expected_states, "METER_TIMELINE_INK_SOURCE_STATES")
    if grouped:
        # Reconstruct numeric destinations from the ordered source states. A
        # group-only state is required semantic data, not printed numeric ink.
        previous, destinations_by_staff = {}, {}
        for staff, number, onset in expected_states:
            state = states[staff, number, onset]
            meter = (state["meter_count"], state["meter_unit"])
            if previous.get(staff) != meter:
                destinations_by_staff.setdefault(staff, []).append((number,onset))
            previous[staff] = meter
        require(len({tuple(v) for v in destinations_by_staff.values()}) == 1,
            "METER_TIMELINE_INK_STAFF_DESTINATIONS")
        coordinates = next(iter(destinations_by_staff.values()))
        numbers=[n for n,q in coordinates]
    all_destinations = [(identity, number,onset) for number,onset in coordinates for identity in staves]
    visible = None
    if (semantic.get('view_projection') or {}).get('ensemble_display') is not None:
        # A condensed glyph is carried on the common display surface, while
        # every original part keeps its semantic state. Hidden source staves
        # must not acquire a fabricated second meter signature.
        require(type(engraving) is dict and type(engraving.get('systems')) is list,
            'METER_TIMELINE_ENSEMBLE_SYSTEMS_REQUIRED')
        from score_data_generator.notation.ensemble_display import system_topology
        visible = {n:set(system_topology(semantic,system['measure_numbers'])['staff_ids'])
            for system in engraving['systems'] for n in system['measure_numbers']}
        require(set(visible)==set(measures), 'METER_TIMELINE_ENSEMBLE_SYSTEM_COVERAGE')
    expected_destinations = [(identity, number,onset) for identity, number,onset in all_destinations
        if (local is None or number in local) and (visible is None or identity in visible[number])]
    rows = visual.get("notation_states")
    require(type(rows) is list and all(type(row) is dict for row in rows), "METER_TIMELINE_NOTATION_STATES")
    meters = [row for row in rows if row.get("kind") == "meterSig"]
    _index(meters, "source_svg_id", "METER_TIMELINE_OCCURRENCE_IDS")
    digits = _digits(visual)
    _index(digits, "visual_id", "METER_TIMELINE_DIGIT_IDS")
    links = _index(alignment.get("links"), "visual_id", "METER_TIMELINE_ALIGNMENT_IDS")
    require(all(type(row.get("source_shape_number")) is int and row["source_shape_number"] > 0
        for row in digits) and len({row["source_shape_number"] for row in digits}) == len(digits),
        "METER_TIMELINE_DIGIT_SHAPES")
    destinations, courtesy, claimed, witnesses = [], [], set(), []
    positions = []
    for row in meters:
        number, physical = row.get("notation_measure_number"), row.get("measure_number")
        staff = row.get("display_staff_id")
        onset=_ratio(row.get('onset',{'numerator':0,'denominator':1}))
        key = (staff, number,onset)
        require(type(staff) is str and staff in staves and type(number) is int
            and key in all_destinations and type(physical) is int
            and physical in measures and (local is None or physical in local)
            and (visible is None or staff in visible[physical])
            and type(row.get("cautionary")) is bool,
            "METER_TIMELINE_OCCURRENCE_MEASURE")
        cautionary = row["cautionary"]
        state = states[key]
        require(physical == number - int(cautionary)
            and (not cautionary or not onset and number in numbers[1:]), "METER_TIMELINE_COURTESY_DESTINATION")
        require(row.get("state_id") == state["state_id"] and row.get("display_staff_id") == staff
            and row.get("validation") == "PASSED"
            and _ratio(state.get('onset',{'numerator':0,'denominator':1}))==onset
            and row.get("measure_id") == measures[physical]["measure_id"]
            and row.get("page_id") == visual["page_id"] and type(row.get("page_no")) is int
            and row["page_no"] == page and type(row.get("native_system_number")) is int
            and row["native_system_number"] > 0
            and all(type(row.get(k)) is str and row[k] for k in ("system_id", "engraving_system_id")),
            "METER_TIMELINE_OCCURRENCE_OWNER")
        if local is not None:
            system = next(s for s in page_systems if physical in s["measure_numbers"])
            ordinal = page_systems.index(system) + 1
            require(row["engraving_system_id"] == system["system_id"]
                and row["native_system_number"] == ordinal
                and row["system_id"] == f'{visual["page_id"]}.system_{ordinal:03d}',
                "METER_TIMELINE_DOCUMENT_SYSTEM_OWNER")
        expected = [state["meter_count"], state["meter_unit"]]
        values = [int(digit) for value in expected for digit in str(value)] if grouped else expected
        numerator_size = len(str(expected[0])) if grouped else 1
        require(row.get("observed_glyphs") == [f"E08{value:X}" for value in values],
            "METER_TIMELINE_OBSERVED_GLYPHS")
        owned = [obj for obj in digits if obj.get("source_svg_id") == row["source_svg_id"]]
        require(len(owned) == len(values) and [obj.get("class_key") for obj in owned]
            == ["meter_digit_" + str(value) for value in values]
            and [obj["source_shape_number"] for obj in owned]
            == sorted(obj["source_shape_number"] for obj in owned), "METER_TIMELINE_ACTUAL_DIGITS")
        boxes = []
        for obj in owned:
            link = links.get(obj["visual_id"])
            require(link is not None and all(obj.get(k) == row[k] == link.get(k) for k in _OWNER)
                and link.get("ownership_validation") == "PASSED"
                and not obj.get("semantic_event_ids") and not obj.get("tone_ids")
                and not link.get("event_ids") and not link.get("note_ids"), "METER_TIMELINE_DIGIT_OWNER")
            boxes.append(_box(obj, frame))
            claimed.add(obj["visual_id"])
        if frame == "CLEAN_PX":
            require(all(obj.get("visibility") == "VISIBLE" for obj in owned)
                and all(top[1] + top[3] < bottom[1] + bottom[3]
                    for top in boxes[:numerator_size] for bottom in boxes[numerator_size:]),
                "METER_TIMELINE_CLEAN_DIGIT_ORDER")
            if grouped:
                for row_boxes in (boxes[:numerator_size], boxes[numerator_size:]):
                    require(all(a[0] + a[2] < b[0] + b[2]
                        and max(a[1], b[1]) < min(a[3], b[3])
                        for a, b in zip(row_boxes, row_boxes[1:])),
                        "METER_TIMELINE_CLEAN_DIGIT_ROW_ORDER")
        (courtesy if cautionary else destinations).append(key)
        positions.append((physical, staff_order[staff], int(cautionary),onset))
        witnesses.append({"state_id": state["state_id"], "meter": expected,
            "measure_index": number, "physical_measure_index": physical,
            **({'onset':row['onset']} if onset else {}),
            "display_staff_id": staff, "cautionary": cautionary,
            "source_svg_id": row["source_svg_id"], "page_id": row["page_id"],
            "system_id": row["system_id"], "engraving_system_id": row["engraving_system_id"],
            "digit_visual_ids": [obj["visual_id"] for obj in owned],
            "digit_shape_numbers": [obj["source_shape_number"] for obj in owned], "status": "PASSED",
            **({"digit_rows": ["numerator"] * numerator_size + ["denominator"] * (len(values) - numerator_size),
                "digit_values": values} if grouped else {})})
    require(destinations == expected_destinations and len(courtesy) == len(set(courtesy))
        and positions == sorted(positions), "METER_TIMELINE_REQUIRED_DESTINATIONS")
    require(claimed == {obj["visual_id"] for obj in digits}, "METER_TIMELINE_UNOWNED_DIGITS")
    result = {"policy_id": policy["policy_id"], "status": "PASSED", "destination_measure_indices": numbers,
        "change_count": len(numbers) - 1, "courtesy_count": len(courtesy), "occurrences": witnesses,
        "basis": "source_state_and_ordered_actual_numeric_glyph_objects_with_alignment",
        "capture_visibility": "NOT_COMPUTED" if frame == "DEGRADED_PX" else "NOT_APPLICABLE"}
    if len(staves) > 1:
        result.update({"staff_ids": list(staves), "initial_occurrence_count": len(staves),
            "change_occurrence_count": (len(numbers) - 1) * len(staves),
            "destination_occurrence_count": len(destinations)})
    if local is not None and len({s['page_number'] for s in engraving['systems']}) > 1:
        result.update(page_no=page, source_destination_measure_indices=numbers,
            destination_measure_indices=[n for n in numbers if n in local],
            initial_occurrence_count=sum(number == 1 and not onset for staff, number,onset in destinations),
            change_occurrence_count=sum(number != 1 or onset!=0 for staff, number,onset in destinations),
            destination_occurrence_count=len(destinations),
            physical_measure_numbers=sorted(local),
            scope="VALIDATED_EXPLICIT_DOCUMENT_PAGE")
    if segmented_context:
        result['source_destination_positions']=[{'measure_index':n,'onset':{'numerator':q.numerator,'denominator':q.denominator}}
            for n,q in coordinates]
    if visible is not None:
        result.update(display_scope='SOURCE_BOUND_ENSEMBLE_SURFACES',
            initial_occurrence_count=sum(n==1 and not onset for staff,n,onset in destinations),
            change_occurrence_count=sum(n!=1 or bool(onset) for staff,n,onset in destinations),
            destination_occurrence_count=len(destinations))
    return result


def validate_meter_timeline_capture_parent(semantic, visual, alignment, clean_visual, *, engraving=None, transform=None):
    """Clean glyph order is retained identity, not warped camera y order."""
    from .meter_timeline import timeline_policy
    if timeline_policy(semantic) is None:
        return
    require(visual.get("coordinate_space") == "DEGRADED_PX"
        and clean_visual.get("coordinate_space") == "CLEAN_PX"
        and clean_visual.get("source") == "actual_final_svg"
        and all(clean_visual.get(k) == visual.get(k) for k in ("score_id", "page_id", "page_no", "view_id")),
        "METER_TIMELINE_CAPTURE_FRAME")
    validate_meter_timeline_links(semantic, clean_visual, alignment, engraving=engraving)
    from .state_display import selected, validate_capture_carriers
    if selected(engraving):
        validate_capture_carriers(visual, clean_visual, engraving=engraving, transform=transform,
            prefix='METER_TIMELINE_CAPTURE')
    else:
        require(visual.get("notation_states") == clean_visual.get("notation_states"), "METER_TIMELINE_CAPTURE_STATES")
    clean = _index(_digits(clean_visual), "visual_id", "METER_TIMELINE_CLEAN_DIGIT_IDS")
    child = _index(_digits(visual), "visual_id", "METER_TIMELINE_CHILD_DIGIT_IDS")
    require(set(clean) == set(child), "METER_TIMELINE_CAPTURE_DIGIT_MEMBERSHIP")
    for identity, obj in child.items():
        require(all(obj.get(k) == clean[identity].get(k) for k in
            (*_OWNER, "class_key", "source_shape_number", "semantic_event_ids", "tone_ids", "relation_ids")),
            "METER_TIMELINE_CAPTURE_DIGIT_BINDING")
