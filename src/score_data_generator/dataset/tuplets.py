"""Independent bounded complete tuplet source and actual presentation checks."""
from fractions import Fraction
from math import isfinite
from .contract import require
from score_data_generator.notation.tab_presentation import printed_tuplet_selection, uses_tab_tuplet_lanes
from .grouped_graph import _ratio


def _clean_digit_order(objects):
    centers = []
    for obj in objects:
        geometry = obj["geometry"]
        box = geometry.get("bbox_xyxy")
        require(geometry.get("frame") == "CLEAN_PX" and isinstance(box, (list, tuple)) and len(box) == 4
            and all(type(v) in (int, float) and isfinite(v) for v in box)
            and box[0] < box[2] and box[1] < box[3], "TUPLET_CLEAN_DIGIT_GEOMETRY")
        centers.append((box[0] + box[2]) / 2)
    require(all(a < b for a, b in zip(centers, centers[1:])), "TUPLET_CLEAN_DIGIT_SPATIAL_ORDER")


def validate_tuplets_source(semantic):
    from score_data_generator.notation.metric_rhythm import selected
    if selected(semantic):
        from .metric_rhythm import validate_windows
        validate_windows(semantic)
        return
    from .nested_tuplets import validate_nested_tuplets_source
    validate_nested_tuplets_source(semantic)
    plan = semantic.get("grammar_plan")
    if plan is None:
        return
    from .mixed_tuplets import mixed_policy, validate_mixed_group
    mixed = mixed_policy(plan["policy"])
    display = plan["policy"].get("tuplet_presentation")
    if display is not None:
        require(type(display) is dict and set(display) == {"number_format", "bracket", "beam_subdivision"}
            and display["number_format"] in {"number", "ratio"} and display["bracket"] in {"auto", "visible", "hidden"}
            and type(display["beam_subdivision"]) is int and display["beam_subdivision"] in {0, 2, 3}, "TUPLET_PRESENTATION_POLICY")
    events = {e["event_id"]: e for e in semantic["events"]}
    groups = {r["relation_id"]: r for r in semantic["relations"] if r["kind"] == "tuplet"}
    for identity, group in groups.items():
        if "parent_tuplet_id" in group:
            continue  # Exact parent/child schedule and deepest membership were checked above.
        ratio = group["ratio"]
        require(ratio in ([3, 2], [5, 4], [6, 4], [7, 4], [9, 8])
            and len(group["event_ids"]) == ratio[0]-(1 if mixed else 0)
            and len(set(group["event_ids"])) == len(group["event_ids"])
            and all(i in events for i in group["event_ids"]), "TUPLET_COMPLETE_MEMBER_COUNT")
        rows = [events[i] for i in group["event_ids"]]
        require({e["event_id"] for e in events.values() if e["tuplet_group_id"] == identity} == set(group["event_ids"]),
            "TUPLET_EXACT_SOURCE_MEMBERSHIP")
        if mixed:
            require(all(e["voice_id"] == group["voice_id"] and e["semantic_staff_id"] == group["staff_id"]
                and e["measure_index"] == rows[0]["measure_index"] for e in rows), "MIXED_TUPLET_OWNER")
            validate_mixed_group(plan["policy"], ratio, rows)
            continue
        cursor = _ratio(rows[0]["onset"])
        for event in rows:
            duration = event["notated_duration"]
            require(event["voice_id"] == group["voice_id"] and event["semantic_staff_id"] == group["staff_id"]
                and event["measure_index"] == rows[0]["measure_index"] and _ratio(event["onset"]) == cursor
                and duration == {"base": ratio[1] * 4, "dots": 0, "tuplet_ratio": ratio}
                and _ratio(event["duration"]) == Fraction(1, ratio[0] * 4), "TUPLET_MEMBER_VOICE_ORDER_BASE_RATIO_TIME")
            cursor += _ratio(event["duration"])
        require(cursor - _ratio(rows[0]["onset"]) == Fraction(1, 4), "TUPLET_EXACT_QUARTER_GROUP_SPAN")
        if display and display["beam_subdivision"]:
            subdivision = display["beam_subdivision"]
            beam = next((r for r in semantic["relations"] if r["kind"] == "beam" and r["event_ids"] == group["event_ids"]), None)
            expected = [{"after_event_id": rows[i - 1]["event_id"], "remaining_levels": 1}
                for i in range(subdivision, len(rows), subdivision)] if ratio[1] >= 4 else []
            require(beam is not None and beam["breaks"] == expected, "TUPLET_BEAM_SUBDIVISION_SOURCE")
    require(all(e["tuplet_group_id"] is None or e["tuplet_group_id"] in groups for e in events.values()), "TUPLET_SOURCE_GROUP_MISSING")


def _check_tab_stems(visual):
    """Independently intersect actual TAB bracket segments with stem centrelines."""
    from math import isfinite

    stems = {}
    arms = []
    for obj in visual['objects']:
        if obj['class_key'] not in {'stem', 'tuplet_bracket'}:
            continue
        geom = obj['geometry']
        points = geom.get('points', ())
        require(geom.get('frame') == 'CLEAN_PX' and geom.get('kind') == 'polyline'
                and len(points) >= 2 and all(len(p) == 2 and all(isfinite(x) for x in p) for p in points),
                'TAB_TUPLET_LINE_GEOMETRY')
        lane = obj['system_id'], obj['display_staff_id']
        if obj['class_key'] == 'stem':
            x = points[0][0]
            ys = [p[1] for p in points]
            require(all(abs(px-x) < 1e-5 for px, _ in points) and max(ys) > min(ys),
                    'TAB_TUPLET_STEM_AXIS')
            stems.setdefault(lane, []).append((x, min(ys), max(ys)))
        else:
            arms.append((lane, points))
    for lane, points in arms:
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            require(abs(x1-x2) < 1e-5 or abs(y1-y2) < 1e-5, 'TAB_TUPLET_BRACKET_AXIS')
            for x, top, bottom in stems.get(lane, ()):
                require(x < min(x1,x2)-1e-5 or x > max(x1,x2)+1e-5
                        or min(y1,y2) > bottom+1e-5 or max(y1,y2) < top-1e-5,
                        'TAB_TUPLET_STEM_INTERSECTION')


def validate_tuplet_links(semantic, visual, alignment):
    validate_tuplets_source(semantic)
    from .nested_tuplets import validate_nested_tuplet_links
    validate_nested_tuplet_links(semantic, visual, alignment)
    if (visual.get('coordinate_space') == 'CLEAN_PX' and uses_tab_tuplet_lanes(semantic)
            and any(r['kind'] == 'tuplet' for r in semantic['relations'])):
        _check_tab_stems(visual)
    display = printed_tuplet_selection(semantic)
    if display is None:
        return
    source = {r["relation_id"]: r for r in semantic["relations"] if r["kind"] == "tuplet"}
    objects = {o["visual_id"]: o for o in visual["objects"]}
    aligned = {r["relation_id"]: r for r in alignment["relations"]}
    for row in visual["relations"]:
        if row["kind"] != "tuplet":
            continue
        relation = source[row["relation_id"]]
        ratio = relation["ratio"]
        expected = [f"E88{int(n):X}" for n in str(ratio[0])]
        if display["number_format"] == "ratio":
            expected += ["E88A", *(f"E88{int(n):X}" for n in str(ratio[1]))]
        for fragment in row["fragments"]:
            measured = fragment.get("tuplet_presentation")
            require(type(measured) is dict and measured == next(f for f in aligned[row["relation_id"]]["fragments"]
                if f["fragment_id"] == fragment["fragment_id"]).get("tuplet_presentation"), "TUPLET_ACTUAL_PRESENTATION_PARITY")
            require(measured["number_format"] == display["number_format"] and measured["glyph_codepoints"] == expected
                and measured["actual_num"] == ratio[0] and measured["actual_numbase"] == ratio[1]
                and (display["bracket"] == "auto" or measured["bracket_present"] == (display["bracket"] == "visible")),
                "TUPLET_ACTUAL_PRESENTATION_BINDING")
            by_shape = {o["source_shape_number"]: o for o in objects.values()}
            numbers = measured["digit_shape_numbers"]
            require(len(numbers) == len(expected) and len(set(numbers)) == len(numbers)
                and all(n in by_shape for n in numbers), "TUPLET_ACTUAL_DIGIT_SHAPES")
            for number, cp in zip(numbers, expected):
                obj = by_shape[number]
                require(row["relation_id"] in obj["relation_ids"]
                    and obj["class_key"] == ("tuplet_colon" if cp == "E88A" else "tuplet_digit_" + str(int(cp[-1], 16)))
                    and obj["geometry"]["kind"] != "NOT_COMPUTED", "TUPLET_ACTUAL_DIGIT_OWNERSHIP")
            if visual.get("coordinate_space") == "CLEAN_PX":
                _clean_digit_order([by_shape[n] for n in numbers])
            brackets = measured["bracket_shape_numbers"]
            require(bool(brackets) == measured["bracket_present"] and all(n in by_shape
                and by_shape[n]["class_key"] == "tuplet_bracket" and row["relation_id"] in by_shape[n]["relation_ids"]
                for n in brackets), "TUPLET_ACTUAL_BRACKET_OWNERSHIP")


def validate_tuplet_capture_parent(semantic, visual, alignment, clean_visual, *, transform=None):
    """Bind capture glyphs to their stored clean parent; warped x order is not musical order."""
    if printed_tuplet_selection(semantic) is None:
        return
    require(visual.get("coordinate_space") == "DEGRADED_PX"
        and clean_visual.get("coordinate_space") == "CLEAN_PX"
        and clean_visual.get("source") == "actual_final_svg"
        and all(clean_visual.get(k) == visual.get(k) for k in ("score_id", "page_id", "page_no", "view_id")),
        "TUPLET_CAPTURE_CLEAN_FRAME_BINDING")
    validate_tuplet_links(semantic, clean_visual, alignment)
    clean = {o["visual_id"]: o for o in clean_visual["objects"] if o["class_key"].startswith("tuplet_")}
    child = {o["visual_id"]: o for o in visual["objects"] if o["class_key"].startswith("tuplet_")}
    require(set(clean) == set(child), "TUPLET_CAPTURE_CLEAN_GLYPH_MEMBERSHIP")
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    replay = None
    if metric_selected(semantic) or uses_tab_tuplet_lanes(semantic):
        from .primitive_transport import PrimitiveTransport
        require(type(transform) is dict and type(transform.get('transform')) is dict,
            'METRIC_TUPLET_CAPTURE_MAP_REQUIRED')
        replay = PrimitiveTransport(transform['transform'], conservative_clean_bbox=True)
    for identity, obj in child.items():
        require(all(obj.get(k) == clean[identity].get(k) for k in ("class_key", "source_shape_number",
            "source_svg_id", "relation_ids", "display_staff_id", "system_id", "engraving_system_id")),
            "TUPLET_CAPTURE_CLEAN_GLYPH_BINDING")
        if replay is not None:
            replay.validate(clean[identity]['geometry'], obj['geometry'], prefix='METRIC_TUPLET_CAPTURE')
