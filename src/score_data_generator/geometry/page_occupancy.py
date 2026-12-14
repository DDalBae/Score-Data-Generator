"""Measure source-bound music bands in a final clean page, without raster imports.

Bands are envelopes of actual staff curves and source-owned musical ink in each
physical system. Their vertical union is distinct from the first-to-last extent;
neither quantity is black-pixel density or an exact ink silhouette. This observer
does not replace the existing semantic, collision or final-render quality gates.
"""
from collections import Counter
from math import isfinite
from statistics import median
from .control_fragment_ownership import ControlFragmentBindings


MEASUREMENT_POLICY = "actual-music-system-bands-v1"
MINIMUM_UNION_PER_MILLE = 250
_PAGE_MM = {"A4_portrait": (210, 297), "A3_portrait": (297, 420)}
_NON_BODY_TEXT = {"title", "subtitle", "composer", "copyright", "page_number",
    "page_header", "page_footer", "instrument_label", "measure_number"}


def _require(condition, reason):
    if not condition:
        raise ValueError("PAGE_OCCUPANCY_" + reason)


def _number(value):
    return type(value) in {int, float} and isfinite(value)


def _box(geometry):
    _require(isinstance(geometry, dict) and geometry.get("frame") == "CLEAN_PX",
        "CLEAN_GEOMETRY_REQUIRED")
    box = geometry.get("bbox_xyxy")
    _require(type(box) in {list, tuple} and len(box) == 4 and all(_number(v) for v in box)
        and box[0] <= box[2] and box[1] <= box[3], "FINITE_GEOMETRY_BOX")
    return tuple(box)


def _envelope(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
        max(b[2] for b in boxes), max(b[3] for b in boxes)] if boxes else None


def _clip(box, rectangle):
    result = (max(box[0], rectangle[0]), max(box[1], rectangle[1]),
        min(box[2], rectangle[2]), min(box[3], rectangle[3]))
    return result if result[0] <= result[2] and result[1] <= result[3] else None


def _intervals(intervals):
    merged = []
    for left, right in sorted(intervals):
        if merged and left <= merged[-1][1]:
            merged[-1][1] = max(right, merged[-1][1])
        else:
            merged.append([left, right])
    return merged


def _ratios(intervals, start, end):
    merged = _intervals(intervals)
    inner = [max(0., b[0] - a[1]) for a, b in zip(merged, merged[1:])]
    leading = max(0., merged[0][0] - start) if merged else end - start
    trailing = max(0., end - merged[-1][1]) if merged else end - start
    union = sum(b - a for a, b in merged)
    extent = merged[-1][1] - merged[0][0] if merged else 0.
    return {"intervals_px": merged, "union_px": union, "extent_px": extent,
        "union_per_mille": 1000 * union / (end - start),
        "extent_per_mille": 1000 * extent / (end - start),
        "maximum_internal_gap_px": max(inner, default=0.),
        "maximum_internal_gap_per_mille": 1000 * max(inner, default=0.) / (end - start),
        "leading_blank_px": leading, "trailing_blank_px": trailing,
        "maximum_blank_strip_px": max([leading, trailing, *inner]),
        "maximum_blank_strip_per_mille": 1000 * max([leading, trailing, *inner]) / (end - start)}


def _tokens(semantic, page_systems, engraving=None):
    measures = {m["number"]: m["measure_id"] for m in semantic["measures"]}
    _require(len(measures) == len(semantic["measures"])
        and len(set(measures.values())) == len(measures), "SOURCE_MEASURE_IDENTITIES")
    from score_data_generator.notation.repeat_display import printed_tokens
    tokens = printed_tokens(semantic, engraving)
    covered = [n for t in tokens for n in t["source_measure_numbers"]]
    _require(covered == list(measures), "SOURCE_PRINT_TOKEN_PARTITION")
    result = {}
    for system in page_systems:
        numbers = system["measure_numbers"]
        selected = [t for t in tokens if set(t["source_measure_numbers"]) & set(numbers)]
        _require([n for t in selected for n in t["source_measure_numbers"]] == numbers,
            "PRINT_TOKEN_CROSSES_SYSTEM")
        for token in selected:
            _require(token["source_measure_ids"] == [measures[n] for n in token["source_measure_numbers"]]
                and token["kind"] in {"measure", "multi_rest", "measure_repeat"}, "PRINT_TOKEN_SOURCE_MEASURES")
        result[system["system_id"]] = selected
    return measures, result


def measure_page_occupancy(semantic, engraving, visual, staff_truth, *, collision_status="NOT_COMPUTED"):
    """Return measured facts and finite layout debts for an opted-in clean page.

    Inputs are the actual semantic, engraving, visual and staff JSON mappings.
    Malformed/cross-page/cross-system bindings raise ValueError. Insufficient
    occupancy or sampling returns LAYOUT_DEBT without changing music or quality.
    The caller supplies an existing collision result; this module never infers
    collision freedom from band boxes. No files, images or native code are read.
    """
    policy = engraving.get("page_layout")
    _require(isinstance(policy, dict) and policy.get("policy_id") == "printable-score-page-v1"
        and policy.get("profile") in {"full_printable", "standard", "sparse_excerpt"}
        and policy.get("page_format") in _PAGE_MM, "EXPLICIT_PAGE_LAYOUT_POLICY_REQUIRED")
    width, height = visual["raster_size"]
    _require(all(type(v) is int and v > 0 for v in (width, height)), "RASTER_SIZE")
    if "raster_scale" in policy:
        scale = policy["raster_scale"]
        _require(type(scale) is int and scale in {40, 60, 80}, "REQUESTED_RASTER_SCALE")
        physical = _PAGE_MM[policy["page_format"]]
        _require((width, height) == tuple(mm * scale // 10 for mm in physical),
            "REQUESTED_RASTER_DIMENSIONS")
    _require(visual.get("source") == "actual_final_svg" and visual.get("coordinate_space") == "CLEAN_PX"
        and staff_truth.get("page_id") == visual.get("page_id")
        and staff_truth.get("frames", {}).get("raster_size") == [width, height]
        and semantic["score_id"] == engraving["score_id"] == visual.get("score_id"), "PAGE_FRAME_OR_SOURCE_BINDING")
    page_no = visual["page_no"]
    _require(type(page_no) is int and page_no > 0 and visual["page_id"] == f"{semantic['score_id']}_p{page_no:03d}",
        "PAGE_IDENTITY")
    expected_view = (semantic.get("view_projection") or {}).get("view_id", "full_score")
    _require(visual.get("view_id", "full_score") == expected_view, "VIEW_IDENTITY")
    all_systems = engraving["systems"]
    page_systems = [s for s in all_systems if s["page_number"] == page_no]
    _require(page_systems and len({s["system_id"] for s in all_systems}) == len(all_systems), "ENGRAVING_SYSTEMS")
    physical = {f"{visual['page_id']}.system_{i:03d}": s for i, s in enumerate(page_systems, 1)}
    physical_numbers = {identity: i for i, identity in enumerate(physical, 1)}
    measures, tokens = _tokens(semantic, page_systems, engraving)
    events = {e["event_id"]: e for e in semantic["events"]}
    notes = {n["note_id"]: e["event_id"] for e in semantic["events"] for n in e["notes"]}
    # Grace leaves are actual notes, but they do not add metrical events.
    notes.update({n["note_id"]: g["anchor_event_id"] for g in semantic.get("grace_groups", []) for n in g["notes"]})
    controls=ControlFragmentBindings(semantic,visual)
    from score_data_generator.notation.measure_repeats import represented_event_ids
    represented = set(represented_event_ids(semantic, engraving=engraving))
    if represented:
        from score_data_generator.dataset.measure_repeat_ink import validate_repeat_links
        # This page-only API has no separate alignment argument. Native and
        # package gates validate that second payload; here validate actual ink
        # with a derived endpoint projection before counting represented music.
        alignment = {**visual, "event_ids": [e for e in events if events[e]['measure_index'] in
            {n for system in page_systems for n in system['measure_numbers']}], "links": [
            {**o, "event_ids": o["semantic_event_ids"], "note_ids": o["tone_ids"],
                "ownership_validation": "PASSED"} for o in visual["objects"]]}
        validate_repeat_links(semantic, visual, alignment, engraving=engraving)
    from score_data_generator.notation.beat_repeats import represented_event_ids as beat_represented_event_ids
    beat_represented = beat_represented_event_ids(semantic, engraving)
    if beat_represented:
        from score_data_generator.dataset.beat_repeat_ink import validate_beat_repeat_links
        beat_v2 = semantic.get("beat_repeats", {}).get("policy", {}).get("policy_id") == "previous-beat-repeat-v2"
        alignment = {**visual, "event_ids": [identity for identity in events if not beat_v2
            or events[identity]["measure_index"] in {n for system in page_systems for n in system["measure_numbers"]}], "links": [
            {**obj, "event_ids": obj["semantic_event_ids"], "note_ids": obj["tone_ids"],
                "ownership_validation": "PASSED"} for obj in visual["objects"]]}
        validate_beat_repeat_links(semantic, visual, alignment, engraving=engraving)
        represented.update(beat_represented)
    if "rhythm_slash" in semantic:
        from score_data_generator.dataset.rhythm_slash_ink import validate_rhythm_slash_links
        alignment = {**visual, "event_ids": [identity for identity, event in events.items()
            if event["measure_index"] in {n for system in page_systems for n in system["measure_numbers"]}],
            "links": [{**obj, "event_ids": obj["semantic_event_ids"], "note_ids": obj["tone_ids"],
                "ownership_validation": "PASSED"} for obj in visual["objects"]]}
        validate_rhythm_slash_links(semantic, visual, alignment, engraving=engraving)
    cue_geometry = None
    if ((semantic.get('view_projection') or {}).get('cue_overlay') is not None
            or 'cues' in visual or any(o.get('owner_kind') == 'printed_reference' for o in visual['objects'])):
        from score_data_generator.dataset.cue_geometry import validate_clean
        # As with repeat ink above, independently reconstruct the projection
        # available to this page observer. Publication/reader also verify the
        # separately stored alignment, which is not an argument of this API.
        alignment = {**visual, 'links': [{**obj, 'event_ids': obj['semantic_event_ids'],
            'note_ids': obj['tone_ids'], 'ownership_validation': 'PASSED'} for obj in visual['objects']]}
        cue_geometry = validate_clean(semantic, engraving, visual, alignment, staff_truth)
    ossia_geometry=None
    auxiliary_ids=set()
    if semantic.get('ossia_plan') is not None or 'ossias' in visual:
        from score_data_generator.dataset.ossia_geometry import validate_clean
        alignment={**visual,'links':[{**obj,'event_ids':obj['semantic_event_ids'],
            'note_ids':obj['tone_ids'],'ownership_validation':'PASSED'} for obj in visual['objects']]}
        ossia_geometry=validate_clean(semantic,engraving,visual,alignment,staff_truth)
        auxiliary_ids={s['display_staff_id'] for row in visual['ossias'] for s in row['staves']}
    known_relations = {r["relation_id"] for r in semantic["relations"]}
    known_relations.update(c["control_id"] for c in semantic.get("notation_controls", []))
    rows = {identity: {"system_id": identity, "engraving_system_id": system["system_id"],
        "source_measure_numbers": list(system["measure_numbers"]), "surfaces": [], "staff_boxes": [], "boxes": [],
        "music_boxes": [], "event_ids": set(), "note_ids": set(), "carrier_measure_ids": set(),
        "symbol_heights": [], "notehead_heights": [], "tab_fret_heights": []}
        for identity, system in physical.items()}
    native_measures={measure:token['source_measure_ids'][0]
        for local in tokens.values() for token in local for measure in token['source_measure_ids']}
    measure_numbers={identity:number for number,identity in measures.items()}

    def owner(row):
        identity = row.get("system_id")
        _require(identity in physical and row.get("page_id") == visual["page_id"], "ACTUAL_SYSTEM_OWNER")
        system = physical[identity]
        _require(row.get("engraving_system_id") == system["system_id"]
            and row.get("native_system_number") == physical_numbers[identity]
            and row.get("page_no") == page_no, "ACTUAL_NATIVE_ENGRAVING_OWNER")
        measure_id = row.get("measure_id")
        if measure_id is not None:
            _require(row.get("measure_number") in system["measure_numbers"]
                and measures[row["measure_number"]] == measure_id, "ACTUAL_MEASURE_OWNER")
            carrier=native_measures[measure_id]
            if 'native_measure_id' in row or 'native_measure_number' in row:
                _require(row.get('native_measure_id')==carrier
                    and row.get('native_measure_number')==measure_numbers[carrier], 'ACTUAL_NATIVE_MEASURE_OWNER')
            rows[identity]["carrier_measure_ids"].add(carrier)
        return rows[identity]

    surface_ids, display_instances = set(), set()
    for surface in staff_truth["surfaces"]:
        identity = surface["system_id"]
        if surface['display_staff_id'] in auxiliary_ids:
            _require(identity in rows and surface['page_id']==visual['page_id'],'AUXILIARY_SYSTEM_OWNER')
            points=[p for curve in surface['ordered_line_curves_px'] for p in curve]
            box=[min(p[0] for p in points),min(p[1] for p in points),
                max(p[0] for p in points),max(p[1] for p in points)]
            rows[identity]['boxes'].append(box)
            continue
        _require(identity in rows and surface["page_id"] == visual["page_id"]
            and surface["surface_id"] not in surface_ids
            and (identity, surface["display_staff_id"]) not in display_instances, "ACTUAL_STAFF_SYSTEM_OWNER")
        surface_ids.add(surface["surface_id"])
        display_instances.add((identity, surface["display_staff_id"]))
        expected = [t["source_measure_ids"][0] for t in tokens[physical[identity]["system_id"]]]
        _require(list(surface["source_measure_ids"]) == expected, "ACTUAL_STAFF_PRINTED_MEASURES")
        curves = surface["ordered_line_curves_px"]
        _require(len(curves) == surface["line_count"] and curves, "ACTUAL_STAFF_LINE_COUNT")
        points = [p for curve in curves for p in curve]
        _require(points and all(len(p) == 2 and all(_number(v) for v in p) for p in points), "ACTUAL_STAFF_CURVES")
        row = rows[identity]
        row["surfaces"].append(surface)
        staff_box = [min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)]
        row["staff_boxes"].append(staff_box)
        row["boxes"].append(staff_box)
    _require(all(r["surfaces"] for r in rows.values()), "MISSING_ACTUAL_STAFF_SYSTEM")

    compressed = {t["token_id"]: t for local in tokens.values() for t in local if t["kind"] == "multi_rest"}
    observed_compressed = visual.get("printed_tokens", [])
    _require(len(observed_compressed) == len(compressed)
        and {t["token_id"] for t in observed_compressed} == set(compressed), "ACTUAL_COMPRESSED_TOKEN_MEMBERSHIP")
    for token in observed_compressed:
        expected = compressed[token["token_id"]]
        _require(token["source_measure_ids"] == expected["source_measure_ids"]
            and token["measure_count"] == len(expected["source_measure_ids"])
            and token.get("view_id") == expected_view and token.get("fragments"), "ACTUAL_COMPRESSED_TOKEN_SOURCE")
        for fragment in token["fragments"]:
            row = owner(fragment)
            _require(expected in tokens[row["engraving_system_id"]]
                and fragment["actual_count"] == token["measure_count"], "ACTUAL_COMPRESSED_TOKEN_SYSTEM")
            _box(fragment["geometry"])

    object_ids, seen_notes, seen_events, seen_staffs = set(), set(), set(), set()
    for obj in visual["objects"]:
        _require(obj["visual_id"] not in object_ids, "DUPLICATE_ACTUAL_OBJECT")
        object_ids.add(obj["visual_id"])
        row = owner(obj)
        box = _box(obj["geometry"])
        ids, tones = obj.get("semantic_event_ids", []), obj.get("tone_ids", [])
        if obj.get('owner_kind')=='ossia_alternative':
            _require(ossia_geometry is not None and not ids and not tones,'ALTERNATIVE_IS_NOT_BODY_MUSIC')
            row['boxes'].append(box)
            row['music_boxes'].append(box)
            continue
        if obj.get('owner_kind') == 'printed_reference':
            _require(cue_geometry is not None and not ids and not tones, 'REFERENCE_IS_NOT_PERFORMED_MUSIC')
            # Small reference notes occupy real page space, but do not add
            # performed events or enter the normal-size notehead denominator.
            row['boxes'].append(box)
            row['music_boxes'].append(box)
            continue
        local=all(e in events and events[e]["measure_index"] in row["source_measure_numbers"] for e in ids)
        _require(all(e in events for e in ids) and all(n in notes and notes[n] in ids for n in tones)
            and (local or controls.owns(obj,row["source_measure_numbers"],events,notes)), "ACTUAL_EVENT_NOTE_OWNER")
        key = obj["class_key"]
        if key == "staff_line":
            staff_key = (row["system_id"], obj.get("display_staff_id"))
            _require(staff_key in display_instances, "ACTUAL_STAFF_VISUAL_OWNER")
            seen_staffs.add(staff_key)
        leaf = key.startswith("notehead_") or key == "tablature_fret"
        rhythm = key.startswith("rhythm_slash_")
        rest = key.startswith("rest_") or key in {"multi_rest_bar", "multi_rest_number"}
        if key in {"multi_rest_bar", "multi_rest_number"}:
            _require(obj.get("printed_token_id") in compressed
                and set(ids) <= set(compressed[obj["printed_token_id"]]["source_event_ids"]), "ACTUAL_COMPRESSED_TOKEN_CARRIER")
        if leaf or rhythm or rest or key in {"measure_repeat", "beat_repeat"}:
            _require(ids and (not leaf or tones), "MUSICAL_CARRIER_WITHOUT_SOURCE")
            row["event_ids"].update(ids)
            seen_events.update(ids)
            row["note_ids"].update(tones)
            seen_notes.update(tones)
            row["music_boxes"].append(box)
            if leaf:
                row["symbol_heights"].append(box[3] - box[1])
                row["tab_fret_heights" if key == "tablature_fret" else "notehead_heights"].append(box[3] - box[1])
            elif rhythm:
                row["symbol_heights"].append(box[3] - box[1])
        # Clefs, labels and empty lines cannot make a music-bearing system.
        # Once there is actual music, include related ink in its band envelope.
        if ids or tones or set(obj.get("relation_ids", [])) & known_relations:
            row["boxes"].append(box)
            if not leaf and not rest:
                row["music_boxes"].append(box)

    _require(seen_staffs == display_instances, "MISSING_ACTUAL_STAFF_VISUAL_INK")
    page_numbers = {n for s in page_systems for n in s["measure_numbers"]}
    from score_data_generator.notation.ensemble_display import selected, system_topology
    omitted = set()
    if selected(semantic) is not None:
        # Empty source rests remain music data; a hidden surface has no ink.
        # The selection is independently reconstructed from its parent graph.
        from score_data_generator.dataset.ensemble_display import validate_projection
        validate_projection(semantic)
        expected_staffs = set()
        for identity, system in physical.items():
            topology = system_topology(semantic, system['measure_numbers'])
            omitted.update(topology['omitted_event_ids'])
            expected_staffs.update((identity, staff) for staff in topology['staff_ids'])
        _require(display_instances == expected_staffs, 'ENSEMBLE_VISIBLE_STAFF_INVENTORY')
    expected_events = {identity for identity, event in events.items()
        if event["measure_index"] in page_numbers and identity not in omitted}
    expected_notes = {identity for identity, event in notes.items() if event in expected_events and event not in represented}
    _require(seen_events == expected_events and seen_notes == expected_notes, "MISSING_ACTUAL_MUSIC_CARRIERS")
    excluded = Counter()
    for text in visual.get("text_regions", []):
        if text.get("role") in _NON_BODY_TEXT:
            excluded[text["role"]] += 1
            continue
        row = owner(text)
        if text.get("target_disposition") in {"LYRICS_REGION_TARGET", "MUSIC_NOTATION_TARGET"}:
            box = _box(text["geometry"])
            row["boxes"].append(box)
            row["music_boxes"].append(box)

    margin = policy.get("margin_mm", 15)
    _require(type(margin) is int and 0 <= margin < min(_PAGE_MM[policy["page_format"]]) / 2, "PRINTABLE_MARGIN")
    mm_width, mm_height = _PAGE_MM[policy["page_format"]]
    rectangle = [width * margin / mm_width, height * margin / mm_height,
        width * (mm_width - margin) / mm_width, height * (mm_height - margin) / mm_height]
    spacing, measured_spacing, declared_spacing, bands, body_boxes = [], [], [], [], []
    actual_systems = []
    for row in rows.values():
        expected_carriers = {t["source_measure_ids"][0] for t in tokens[row["engraving_system_id"]]}
        _require(row["carrier_measure_ids"] == expected_carriers, "ACTUAL_VISUAL_PRINTED_MEASURES")
        local_spacing = []
        for surface in row["surfaces"]:
            values = [pair[1] for pair in surface["local_spacing_px"]]
            _require(all(_number(v) and v > 0 for v in values), "ACTUAL_STAFF_SPACE")
            spacing.extend(values)
            local_spacing.extend(values)
            (measured_spacing if surface["spacing_status"] == "MEASURED" else declared_spacing).extend(values)
        music = bool(row["event_ids"])
        band = _envelope(row["boxes"]) if music else None
        body = _envelope(row["music_boxes"]) if music else None
        clipped = _clip(band, rectangle) if band else None
        if clipped:
            bands.append(clipped)
        if body and (clipped_body := _clip(body, rectangle)):
            body_boxes.append(clipped_body)
        local_tokens = tokens[row["engraving_system_id"]]
        actual_systems.append({"system_id": row["system_id"], "engraving_system_id": row["engraving_system_id"],
            "source_measure_numbers": row["source_measure_numbers"], "source_measure_count": len(row["source_measure_numbers"]),
            "actual_printed_token_count": len(local_tokens), "actual_printed_measure_count": len(expected_carriers),
            "display_staff_count": len(row["surfaces"]), "music_bearing": music,
            "minimum_staff_space_px": min(local_spacing, default=None),
            "staff_band_bbox_xyxy": _envelope(row["staff_boxes"]),
            "actual_event_count": len(row["event_ids"]), "actual_note_count": len(row["note_ids"]),
            "band_bbox_xyxy": band, "band_height_px": band[3] - band[1] if band else 0.,
            "music_content_bbox_xyxy": body, "music_content_width_px": body[2] - body[0] if body else 0.,
            "clipped_printable_band_bbox_xyxy": list(clipped) if clipped else None})
    gaps = []
    for first, second in zip(actual_systems, actual_systems[1:]):
        a, b = first["band_bbox_xyxy"], second["band_bbox_xyxy"]
        unit = min((v for v in (first["minimum_staff_space_px"], second["minimum_staff_space_px"]) if v is not None), default=None)
        if a is not None and b is not None:
            gap = max(0., b[1] - a[3])
            staff_gap = max(0., second["staff_band_bbox_xyxy"][1] - first["staff_band_bbox_xyxy"][3])
            gaps.append({"from_system_id": first["system_id"], "to_system_id": second["system_id"],
                "music_band_gap_px": gap, "music_band_gap_staff_spaces": gap / unit if unit else None,
                "staff_edge_gap_px": staff_gap, "staff_edge_gap_staff_spaces": staff_gap / unit if unit else None,
                "staff_space_basis_px": unit})
    vertical = _ratios([(b[1], b[3]) for b in bands], rectangle[1], rectangle[3])
    horizontal = _ratios([(b[0], b[2]) for b in body_boxes], rectangle[0], rectangle[2])
    heights = [h for row in rows.values() for h in row["symbol_heights"]]
    note_heights = [h for row in rows.values() for h in row["notehead_heights"]]
    tab_heights = [h for row in rows.values() for h in row["tab_fret_heights"]]
    debts, waived = [], []
    minimum_space = min(spacing, default=None)
    minimum_symbol = min(heights, default=None)
    if not seen_events:
        debts.append("NO_ACTUAL_MUSICAL_EVENTS")
    if minimum_space is None:
        debts.append("STAFF_SPACE_NOT_COMPUTED")
    elif minimum_space + 1e-8 < policy.get("minimum_staff_space_px", 5):
        debts.append("STAFF_SPACE_BELOW_MINIMUM")
    if minimum_symbol is not None and minimum_symbol + 1e-8 < policy.get("minimum_notehead_height_px", 3):
        debts.append("NOTEHEAD_OR_TAB_FRET_BELOW_MINIMUM")
    total_pages = max(s["page_number"] for s in all_systems)
    last_partial = (total_pages > 1 and page_no == total_pages and policy.get("allow_partial_last_page") is True)
    page_tokens = [t for local in tokens.values() for t in local]
    compressed_rest_part = bool(semantic.get("view_projection") and not seen_notes
        and any(t["kind"] == "multi_rest" for t in page_tokens))
    if policy["profile"] == "full_printable":
        filling = []
        maximum_system_gap = policy.get("system_gap_spaces", [0, None])[1]
        if maximum_system_gap is not None and any(g["music_band_gap_staff_spaces"] is not None
                and g["music_band_gap_staff_spaces"] > maximum_system_gap + 1e-8 for g in gaps):
            debts.append("SYSTEM_GAP_EXCEEDS_STAFF_SPACE_BUDGET")
        if vertical["extent_per_mille"] + 1e-8 < policy.get("min_vertical_per_mille", 750):
            filling.append("INSUFFICIENT_VERTICAL_EXTENT")
        if vertical["union_per_mille"] + 1e-8 < MINIMUM_UNION_PER_MILLE:
            filling.append("INSUFFICIENT_MUSIC_BAND_UNION")
        if vertical["maximum_internal_gap_per_mille"] > policy.get("max_gap_per_mille", 180) + 1e-8:
            debts.append("EXCESSIVE_INTERNAL_BLANK_STRIP")
        printable_height = rectangle[3] - rectangle[1]
        if 1000 * vertical["leading_blank_px"] / printable_height > policy.get("max_gap_per_mille", 180) + 1e-8:
            debts.append("EXCESSIVE_LEADING_BLANK_STRIP")
        if 1000 * vertical["trailing_blank_px"] / printable_height > policy.get("max_gap_per_mille", 180) + 1e-8:
            filling.append("EXCESSIVE_TRAILING_BLANK_STRIP")
        if last_partial or compressed_rest_part:
            waived = filling
        else:
            debts.extend(filling)
    _require(type(collision_status) is str and collision_status, "COLLISION_STATUS")
    if collision_status in {"FAILED", "REJECTED", "DESTRUCTIVE_COLLISION"}:
        debts.append("DESTRUCTIVE_COLLISION_REPORTED")
    from .tab_presentation import measure as measure_tab_presentation
    tab_presentation = measure_tab_presentation(semantic, engraving, visual, staff_truth)
    return {**({'tab_presentation': tab_presentation} if tab_presentation is not None else {}),
        "schema_version": "omr_page_occupancy_v1", "measurement_policy": MEASUREMENT_POLICY,
        "status": "LAYOUT_DEBT" if debts else "PASSED", "debt_reasons": debts,
        "page_id": visual["page_id"], "page_no": page_no, "page_count": total_pages,
        "view_id": visual.get("view_id", "full_score"), "profile": policy["profile"],
        "page_role": "compressed_rest_part" if compressed_rest_part else "partial_last_page_allowed" if last_partial else "body",
        "waived_fill_debts": waived, "raster_size": [width, height], "printable_rectangle_px": rectangle,
        "margin_mm": margin, "excluded_text_roles": dict(sorted(excluded.items())),
        "system_count": len(rows), "music_bearing_system_count": sum(s["music_bearing"] for s in actual_systems),
        "source_measure_count": sum(len(s["measure_numbers"]) for s in page_systems),
        "actual_printed_measure_count": sum(s["actual_printed_measure_count"] for s in actual_systems),
        "actual_printed_token_count": len(page_tokens), "actual_event_count": len(seen_events),
        "actual_note_count": len(seen_notes), "systems": actual_systems, "vertical": vertical,
        "system_gaps": gaps,
        "horizontal_music_body": horizontal,
        "minimum_staff_space_px": minimum_space, "median_staff_space_px": median(spacing) if spacing else None,
        "minimum_measured_staff_space_px": min(measured_spacing, default=None),
        "minimum_native_declared_staff_unit_px": min(declared_spacing, default=None),
        "minimum_notehead_height_px": min(note_heights, default=None),
        "minimum_tab_fret_height_px": min(tab_heights, default=None),
        "minimum_music_leaf_height_px": minimum_symbol, "destructive_collision_status": collision_status,
        "thresholds": {"minimum_vertical_extent_per_mille": policy.get("min_vertical_per_mille", 750),
            "minimum_music_band_union_per_mille": MINIMUM_UNION_PER_MILLE,
            "maximum_blank_strip_per_mille": policy.get("max_gap_per_mille", 180),
            "maximum_music_band_gap_staff_spaces": policy.get("system_gap_spaces", [0, None])[1],
            "minimum_staff_space_px": policy.get("minimum_staff_space_px", 5),
            "minimum_notehead_or_tab_fret_height_px": policy.get("minimum_notehead_height_px", 3)},
        "scope": "actual_final_staff_and_owned_music_envelopes; not_ink_density_or_collision_proof"}
