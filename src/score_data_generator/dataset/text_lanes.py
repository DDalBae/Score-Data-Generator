"""Package-only initial tempo row validation and clean-parent capture replay."""
from math import isfinite
from statistics import median

from score_data_generator.notation.text_lanes import COMPACT_POLICIES, TextLanes, source_control
from .contract import canonical_digest, require


def _box(value):
    require(type(value) in (tuple, list) and len(value) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in value)
        and value[0] <= value[2] and value[1] <= value[3], "TEXT_LANES_FINITE_BOX")
    return value


def _union(boxes):
    require(bool(boxes), "TEXT_LANES_COMPONENT_INK")
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _close(a, b):
    return len(a) == len(b) and all(abs(x-y) <= 1e-6 for x, y in zip(a, b))


def validate_clean(source, engraving, visual, alignment, staff):
    policy = engraving.get("page_layout", {}).get("text_lanes")
    receipt = visual.get("text_lanes")
    if policy is None:
        require(receipt is None and "text_lanes" not in alignment, "TEXT_LANES_UNREQUESTED_RECEIPT")
        return None
    expected = TextLanes.from_mapping(policy).as_mapping()
    control = source_control(source, policy_id=expected["policy_id"])
    require(type(receipt) is dict and set(receipt) == {"policy", "source_sha256", "engraving_sha256",
        "control_id", "anchor_kind", "anchor_svg_id", "staff_space_px", "tempo", "systems", "before_shapes"}
        and receipt == alignment.get("text_lanes") and receipt["policy"] == expected == policy
        and receipt["source_sha256"] == canonical_digest(source)
        and receipt["engraving_sha256"] == canonical_digest(engraving)
        and receipt["control_id"] == control["control_id"], "TEXT_LANES_RECEIPT_BINDING")
    require(visual["coordinate_space"] == "CLEAN_PX" and visual["page_no"] == 1
        and all(s["page_number"] == 1 for s in engraving["systems"]), "TEXT_LANES_CLEAN_PAGE")
    actual = [c for c in visual["time_controls"] if c["control_id"] == control["control_id"]]
    require(len(actual) == 1 and len(actual[0]["fragments"]) == 1, "TEXT_LANES_TEMPO_MEMBERSHIP")
    fragment = actual[0]["fragments"][0]
    system = fragment["system_id"]
    require(fragment["native_system_number"] == 1 and fragment["measure_number"] == 1
        and fragment["source_svg_id"] == control["control_id"], "TEXT_LANES_TEMPO_OWNER")
    texts = [r for r in visual["text_regions"] if r.get("source_svg_id") == control["control_id"]]
    from score_data_generator.notation.document_presentation import tempo_projection
    projection=tempo_projection(control,engraving.get("page_layout",{}))
    expected_texts=projection["expected_texts"] if projection is not None else [control["text"],"= "+str(control["metronome_bpm"])]
    require(len(texts) == len(expected_texts) and [r["text"].strip() for r in texts] == expected_texts
        and all(r.get("time_control_id") == control["control_id"] and r.get("time_anchor") == control["anchor"]
                and r["system_id"] == system and r["measure_number"] == 1 for r in texts), "TEXT_LANES_COMPLETE_TEMPO_TEXT")
    glyphs = [o for o in visual["objects"] if o["source_svg_id"] == control["control_id"]]
    expected_classes=([{2:"metronome_half_note",4:"metronome_quarter_note",8:"metronome_eighth_note"}[control["beat_unit"]]]
        + ["metronome_augmentation_dot"]*control["beat_dots"]) if projection is None or projection["metronome_printed"] else []
    require([g["class_key"] for g in glyphs] == expected_classes, "TEXT_LANES_BEAT_GLYPHS")
    components = [(r["source_shape_numbers"], r["geometry"]) for r in texts]
    components += [([g["source_shape_number"]], g["geometry"]) for g in glyphs]
    numbers = [n for ns, _ in components for n in ns]
    originals = receipt["before_shapes"]
    require(type(originals) is list and 1 <= len(originals) <= 128
        and all(type(r) is dict and set(r) == {"number", "bbox"} and type(r["number"]) is int for r in originals)
        and len(numbers) == len(set(numbers)) == len(originals)
        and sorted(numbers) == sorted(r["number"] for r in originals) == sorted(fragment["shape_numbers"]),
        "TEXT_LANES_WHOLE_CARRIER_MEMBERSHIP")
    before = {r["number"]: _box(r["bbox"]) for r in originals}
    transforms = [receipt["tempo"], *receipt["systems"]]
    require(len(receipt["systems"]) == len(engraving["systems"])
        and all(type(t) is dict and set(t) == {"original_transform", "dx", "dy", "local_dx", "local_dy"}
            and all(type(t[k]) in (float, int) and isfinite(t[k]) for k in ("dx", "dy", "local_dx", "local_dy"))
            and (t["original_transform"] is None or type(t["original_transform"]) is str) for t in transforms),
        "TEXT_LANES_RIGID_TRANSFORMS")
    dx, dy = receipt["tempo"]["dx"], receipt["tempo"]["dy"] + receipt["systems"][0]["dy"]
    for ns, geometry in components:
        b = _union([before[n] for n in ns])
        require(geometry["frame"] == "CLEAN_PX" and _close(_box(geometry["bbox_xyxy"]),
            [b[0]+dx, b[1]+dy, b[2]+dx, b[3]+dy]), "TEXT_LANES_RIGID_COMPONENT_GEOMETRY")
    box = _union([_box(g["bbox_xyxy"]) for _, g in components])
    require(_close(box, _box(fragment["geometry"]["bbox_xyxy"])), "TEXT_LANES_CARRIER_ENVELOPE")
    require((not glyphs or projection is not None and not projection["word_printed"] or texts[0]["geometry"]["bbox_xyxy"][2] <= glyphs[0]["geometry"]["bbox_xyxy"][0])
        and (not glyphs or glyphs[-1]["geometry"]["bbox_xyxy"][2] <= texts[-1]["geometry"]["bbox_xyxy"][0])
        and (len(texts)<2 or abs(texts[0]["baseline"]["bbox_xyxy"][1]-texts[-1]["baseline"]["bbox_xyxy"][1]) <= 1e-6),
        "TEXT_LANES_TEXT_BEAT_NUMBER_ORDER")
    surfaces = [s for s in staff["surfaces"] if s["display_staff_id"] == control["anchor"]["staff_id"]
                and s["system_id"] == system]
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    require(len(surfaces) == 1 and surfaces[0]["line_count"] == presentation_staff_lines(source, control['anchor']['staff_id']), "TEXT_LANES_ACTUAL_STAFF")
    space = median(v for _, v in surfaces[0]["local_spacing_px"])
    require(abs(space-receipt["staff_space_px"]) <= 1e-6, "TEXT_LANES_STAFF_SPACE_BINDING")
    meter = [r for r in visual["notation_states"] if r["kind"] == "meterSig"
        and r["display_staff_id"] == control["anchor"]["staff_id"] and r["measure_number"] == 1
        and r["notation_measure_number"] == 1 and not r["cautionary"] and r["system_id"] == system]
    if projection is not None and projection["policy"]["horizontal_anchor"]=="staff_start":
        from .document_presentation import staff_start,staff_anchor_id
        require(receipt["anchor_kind"]=="staff_start" and receipt["anchor_svg_id"]==staff_anchor_id(
            staff,control["anchor"]["staff_id"],system,fragment["measure_id"]),"TEXT_LANES_STAFF_START_ANCHOR")
        target=staff_start(staff,control["anchor"]["staff_id"],system,source=source)
        candidates=None
    elif meter:
        require(len(meter) == 1 and receipt["anchor_kind"] == "initial_meter"
            and receipt["anchor_svg_id"] == meter[0]["source_svg_id"], "TEXT_LANES_ACTUAL_METER_ANCHOR")
        candidates = [o for o in visual["objects"] if o["source_svg_id"] == meter[0]["source_svg_id"]]
    else:
        events = {e["event_id"] for e in source["events"] if e["measure_index"] == 1
            and e["display_staff_id"] == control["anchor"]["staff_id"] and e["onset"] == {"numerator": 0, "denominator": 1}}
        require(receipt["anchor_kind"] == "initial_music" and receipt["anchor_svg_id"] in events,
            "TEXT_LANES_ACTUAL_MUSIC_ANCHOR")
        candidates = [o for o in visual["objects"] if receipt["anchor_svg_id"] in o["semantic_event_ids"]]
    if candidates is not None:target=_union([_box(o["geometry"]["bbox_xyxy"]) for o in candidates])[0]
    require(abs(box[0]-target) <= 1e-6, "TEXT_LANES_INITIAL_LEFT_ALIGNMENT")
    harmonies = [f for h in visual["harmonies"] for f in h["fragments"] if f["system_id"] == system]
    require(bool(harmonies), "TEXT_LANES_HARMONY_ROW_REQUIRED")
    gap = min(_box(f["geometry"]["bbox_xyxy"])[1] for f in harmonies)-box[3]
    require(gap >= .75*space-1e-6, "TEXT_LANES_TEMPO_HARMONY_GAP")
    for obj in visual["objects"]:
        if obj["system_id"] != system or obj["source_svg_id"] == control["control_id"]:
            continue
        b = _box(obj["geometry"]["bbox_xyxy"])
        if b[0] < box[2] and b[2] > box[0]:
            require(b[1]-box[3] >= .75*space-1e-6, "TEXT_LANES_MUSIC_CLEARANCE")
    width, height = visual["raster_size"]
    require(0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height, "TEXT_LANES_PAGE_BOUNDS")
    return {"policy_id": expected["policy_id"], "status": "PASSED", "control_id": control["control_id"],
        "measurement_frame": "CLEAN_PX", "staff_space_px": space, "tempo_bbox": box,
        "harmony_gap_staff_spaces": gap/space, "shape_count": len(numbers),
        "exact_visible_ink": "NOT_COMPUTED", "recognition": "NOT_COMPUTED"}


def validate_origin_text_lanes(identity, parents):
    """Bind the new policy to its source-run algorithm without changing old wires."""
    from score_data_generator.notation.text_lanes import COMPACT_V2_POLICY
    from score_data_generator.notation.music_features import POLICY as COMPOSITION_POLICY, presentation_for
    if identity.get("algorithms", {}).get("dispatch") == COMPOSITION_POLICY:
        digest = identity["algorithms"].get("parent_bindings_sha256")
        require(identity["algorithms"].get("composition") == COMPOSITION_POLICY
            and type(digest) is str and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest),
            "TEXT_LANES_SOURCE_ALGORITHM_BINDING")
        for parent in parents:
            receipt = parent.get("source_composition")
            require(type(receipt) is dict, "TEXT_LANES_SOURCE_COMPOSITION_REQUIRED")
            try:
                presentation = presentation_for({"score_id": parent["parent_id"], "family": parent.get("family"),
                    "seed": receipt["source_seed"], "composition": receipt,
                    **({'tempo_timeline':parent['source_tempo_timeline']}
                       if 'source_tempo_timeline' in parent else {}),
                    **({'rhythm_slash':parent['source_rhythm_slash']}
                       if 'source_rhythm_slash' in parent else {}),
                    **({'piano_hand_plan':parent['source_piano_hand_plan']}
                       if 'source_piano_hand_plan' in parent else {}),
                    **({'fingering_plan':parent['source_fingering_plan']}
                       if 'source_fingering_plan' in parent else {}),
                    **({'voicing':{'policy':parent['source_voicing']}}
                       if 'source_voicing' in parent else {}),
                    **({'tablature':{'harmony_chart':{'policy':parent['source_fretted_request']['harmony_chart']}}}
                       if 'harmony_chart' in parent.get('source_fretted_request',{}) else {})})
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("DATASET_TEXT_LANES_SOURCE_COMPOSITION_BINDING") from exc
            page = parent.get("source_page_policy")
            require(type(page) is dict, "PAGE_POLICY_FIELDS")
            require(presentation.get('piano_engraving') == page.get('piano_engraving'),
                'PIANO_ENGRAVING_SOURCE_PRESENTATION_BINDING')
            require(presentation.get('staff_clefs') == page.get('staff_clefs'),
                'STAFF_CLEFS_SOURCE_PRESENTATION_BINDING')
            require(presentation.get('piano_display') == page.get('piano_display'),
                'PIANO_DISPLAY_SOURCE_PRESENTATION_BINDING')
            require(presentation.get('adaptive_staff_gap') == page.get('adaptive_staff_gap'),
                'ADAPTIVE_STAFF_GAP_SOURCE_PRESENTATION_BINDING')
            lanes = page.get("text_lanes")
            require((presentation["selection"] == "explicit") == (lanes is not None)
                and (lanes is None or type(lanes) is dict
                    and lanes.get("policy_id") == presentation["policy_id"] == COMPACT_V2_POLICY),
                "TEXT_LANES_SOURCE_PRESENTATION_BINDING")
        return
    selected = []
    for parent in parents:
        page = parent.get("source_page_policy", {})
        require(type(page) is dict, "PAGE_POLICY_FIELDS")
        lanes = page.get("text_lanes", {})
        require(type(lanes) is dict, "TEXT_LANES_FIELDS")
        selected.append(lanes.get("policy_id"))
    if COMPACT_V2_POLICY in selected:
        require(type(identity.get("algorithms")) is dict and identity["algorithms"].get("text_lanes")
            in (COMPACT_V2_POLICY, "version-dispatched-text-lanes-v1"),
            "TEXT_LANES_SOURCE_ALGORITHM_BINDING")


def load_text_lanes(dataset, row, render, semantic, visual, alignment, transform, read_json, *, capture_map=None):
    from .page_policy import selected_page_policy
    from score_data_generator.notation.music_features import presentation_for_view as presentation_for
    from score_data_generator.notation.text_lanes import COMPACT_V2_POLICY
    presentation = presentation_for(semantic)
    if presentation is not None and (not presentation["harmony_display"]
            or presentation["policy_id"] != COMPACT_V2_POLICY):
        # The common default/tempo-only stage has its SVG-only receipt. Its
        # actual carrier and capture replay are independently checked by
        # harmony_display; do not claim the historical explicit wire receipt.
        require("text_lanes" not in visual and "text_lanes" not in alignment
            and not any(key.startswith("compact_text_lane_") for key in visual),
            "COMPOSABLE_PRESENTATION_UNREQUESTED_TEXT_LANES_RECEIPT")
        return None
    policy = selected_page_policy(dataset.parents[row["parent_id"]], row.get("view_id")) or {}
    if "text_lanes" not in policy:
        require("text_lanes" not in visual and "text_lanes" not in alignment
            and not any(key.startswith("compact_text_lane_") for key in visual),
            "TEXT_LANES_UNREQUESTED_RECEIPT")
        return None
    engraving = read_json(render["engraving"])
    require(engraving["page_layout"] == policy, "TEXT_LANES_SOURCE_POLICY_BINDING")
    if policy["text_lanes"].get("policy_id") in COMPACT_POLICIES:
        from .compact_text_lanes import load_compact_text_lanes
        return load_compact_text_lanes(dataset, row, render, semantic, visual, alignment,
            transform, read_json, capture_map=capture_map)
    require(not any(key.startswith("compact_text_lane_") for key in visual),
        "TEXT_LANES_UNREQUESTED_COMPACT_INVENTORY")
    clean = dataset.by_id[row["clean_parent_id"]]
    cv, cs = read_json(clean["roles"]["visual"]), read_json(clean["roles"]["staff_truth"])
    cv, cs = cv.get("visual_truth", cv), cs.get("staff_truth", cs)
    result = validate_clean(semantic, engraving, cv, alignment, cs)
    require(visual.get("text_lanes") == cv["text_lanes"], "TEXT_LANES_CLEAN_PARENT_RECEIPT")
    if transform is not None:
        from .primitive_transport import PrimitiveTransport
        replay = PrimitiveTransport(transform["transform"], page_map=capture_map)
        ids = {c["control_id"] for c in semantic["time_controls"]} | {h["harmony_id"] for h in semantic["harmonies"]}
        for key, identity in (("objects", "visual_id"), ("text_regions", "region_id")):
            before = {r[identity]: r for r in cv[key] if r.get("source_svg_id") in ids}
            after = {r[identity]: r for r in visual[key] if r.get("source_svg_id") in ids}
            require(before.keys() == after.keys(), "TEXT_LANES_CAPTURE_MEMBERSHIP")
            for name, original in before.items():
                child = after[name]
                require(all(child.get(k) == v for k, v in original.items() if k not in {"geometry", "baseline"}),
                    "TEXT_LANES_CAPTURE_OWNER")
                replay.validate(original["geometry"], child["geometry"], prefix="TEXT_LANES_CAPTURE")
                if "baseline" in original:
                    replay.validate(original["baseline"], child["baseline"], prefix="TEXT_LANES_BASELINE")
    return {**result, "clean_parent_id": row["clean_parent_id"], "capture_replay": transform is not None}
