"""Small request/outcome joins over source-bound R8 page facts and views."""
from collections import defaultdict

JOINTS = ("full_and_part_views", "part_view_multi_rest", "part_view_navigation", "part_view_harmony",
    "harmony_navigation_same_measure", "multi_rest_navigation_same_page", "harmony_metronome_same_time",
    "strong_harmony_same_view_page", "strong_multi_rest_same_view_page", "rectified_musical_same_view_page", "clean_only_grouped")


def musical_page_facts(visual):
    numbers = sorted({o["measure_number"] for o in visual["objects"] if o.get("measure_number") is not None})
    harmonies = [{"harmony_id": h["harmony_id"], "anchor": h["anchor"], "quality": h["quality"],
        "slash_bass": h["bass_step"] is not None, "displayed_text": h["displayed_text"],
        **({"display_spelling": h["display_spelling"],
            "source_spelling": {k: h[k] for k in ("root_step", "root_alter", "bass_step", "bass_alter")}}
            if "display_spelling" in h else {})}
        for h in visual.get("harmonies", ()) if h.get("source_alignment") == "PASSED" and h.get("fragments")]
    tokens = [{"token_id": t["token_id"], "source_measure_numbers": t["source_measure_numbers"],
        "source_measure_ids": t["source_measure_ids"], "source_event_ids": t["source_event_ids"], "staff_ids": t["staff_ids"],
        "measure_count": t["measure_count"]} for t in visual.get("printed_tokens", ()) if t.get("source_alignment") == "PASSED"]
    navigation = [{"relation_id": r["relation_id"], "kind": r["kind"],
        "measure_numbers": sorted(set(r["measure_numbers"]) & set(numbers))}
        for r in visual["relations"] if r.get("kind", "").startswith("navigation_")
        and r.get("actual_symbol_validation") == "PASSED" and r.get("source_endpoint_validation") == "PASSED"]
    controls = [{"control_id": c["control_id"], "anchor": c["anchor"], "kind": c["kind"], "text": c["text"],
        "metronome_glyph": c.get("metronome_glyph", {}).get("status") == "PASSED",
        **({"metronome_beat": {"unit": c["beat_unit"], "dots": c["beat_dots"], "bpm": c["metronome_bpm"],
            "quarter_equivalent_bpm": c["metronome_glyph"]["quarter_equivalent_bpm"],
            "glyph_codepoints": [c["metronome_glyph"]["codepoint"],
                *(d["codepoint"] for d in c["metronome_glyph"]["dot_glyphs"])]}}
            if c.get("metronome_glyph", {}).get("status") == "PASSED"
                and "quarter_equivalent_bpm" in c.get("metronome_glyph", {}) else {}),
        **({"source_metronome_beat": {"unit": c["beat_unit"], "dots": c["beat_dots"],
            "bpm": c["metronome_bpm"], "quarter_equivalent_bpm": c["metronome_glyph"]["quarter_equivalent_bpm"],
            "status": "SOURCE_ONLY_NOT_PRINTED", "actual_glyph_count": 0}}
            if c.get("metronome_glyph", {}).get("status") == "SOURCE_ONLY_NOT_PRINTED" else {})}
        for c in visual.get("time_controls", ()) if c.get("source_alignment") == "PASSED"]
    return {"schema_version": "omr_musical_page_facts_v6", "view_id": visual["view_id"],
        "page_id": visual["page_id"], "page_no": visual["page_no"], "measure_numbers": numbers,
        "harmonies": harmonies, "multi_rests": tokens, "navigation": navigation, "time_controls": controls,
        "basis": "actual_final_source_aligned_page_ink_no_requested_feature_substitution"}


def _requests(parent):
    intent = parent.get("intent", {})
    views = parent.get("score_views", parent.get("views", ()))
    harmony = (intent.get("harmony") or {}).get("display", False)
    rest = intent.get("rest_plan") == "planned"
    navigation = intent.get("navigation", "none") != "none"
    requested = set()
    if views:
        requested.add("full_and_part_views")
        if rest and any(v.get("compress_rests", False) for v in views):
            requested.add("part_view_multi_rest")
        if navigation:
            requested.add("part_view_navigation")
        if harmony and any(v.get("harmony_policy") != "none" for v in views):
            requested.add("part_view_harmony")
        if navigation and rest:
            requested.add("multi_rest_navigation_same_page")
    if harmony and navigation:
        requested.add("harmony_navigation_same_measure")
    if harmony and any(c.get("bpm") is not None for c in intent.get("time_controls", ())):
        requested.add("harmony_metronome_same_time")
    captures = parent.get("capture_specs", ())
    if not captures:
        requested.add("clean_only_grouped")
    if any(c["preset"] in {"book_curl_strong", "multi_crease_strong"} for c in captures):
        if harmony:
            requested.add("strong_harmony_same_view_page")
        if views and rest:
            requested.add("strong_multi_rest_same_view_page")
    if any(c.get("view") == "rectified_residual" for c in captures):
        requested.add("rectified_musical_same_view_page")
    return requested


def _actual(metadata):
    cells = {key: [] for key in JOINTS}
    products = [("full_score", metadata)] + [(v["view_id"], v["metadata"]) for v in metadata.get("score_views", ())]
    if len(products) > 1:
        cells["full_and_part_views"].append({"view_ids": [v for v, _ in products]})
    if all(not m["children"] for _, m in products):
        cells["clean_only_grouped"].append({"view_ids": [v for v, _ in products], "children": 0})
    for view_id, product in products:
        for render in product["renders"]:
            for page in render["pages"]:
                facts = page.get("joint_page_facts", {}).get("musical")
                if not facts:
                    continue
                witness = {"view_id": view_id, "font_id": render["font_id"], "page_no": page["page_no"], "page_id": facts["page_id"]}
                harmonies, rests, nav = facts["harmonies"], facts["multi_rests"], facts["navigation"]
                if view_id != "full_score":
                    for key, rows, id_key in (("part_view_multi_rest", rests, "token_id"),
                            ("part_view_navigation", nav, "relation_id"), ("part_view_harmony", harmonies, "harmony_id")):
                        if rows:
                            cells[key].append({**witness, "source_ids": [r[id_key] for r in rows]})
                nav_numbers = {n for r in nav for n in r["measure_numbers"]}
                same = [h for h in harmonies if h["anchor"]["measure_index"] in nav_numbers]
                if same:
                    cells["harmony_navigation_same_measure"].append({**witness, "harmony_ids": [h["harmony_id"] for h in same],
                        "measure_numbers": sorted({h["anchor"]["measure_index"] for h in same})})
                if rests and nav:
                    cells["multi_rest_navigation_same_page"].append({**witness, "token_ids": [r["token_id"] for r in rests],
                        "navigation_ids": [r["relation_id"] for r in nav]})
                for harmony in harmonies:
                    for control in facts["time_controls"]:
                        if control["metronome_glyph"] and harmony["anchor"] == control["anchor"]:
                            cells["harmony_metronome_same_time"].append({**witness,
                                "harmony_id": harmony["harmony_id"], "control_id": control["control_id"], "anchor": control["anchor"]})
                for child in product["children"]:
                    if (child["font_id"], child["page_no"]) != (render["font_id"], page["page_no"]):
                        continue
                    geometry = child.get("strong_geometry_quality", {})
                    pixels = child.get("strong_pixel_quality", {})
                    strong = (child["preset"] in {"book_curl_strong", "multi_crease_strong"}
                        and geometry.get("status") == "MEASURED"
                        and geometry.get("target_status") == "WITHIN_ENGINEERING_TARGET"
                        and pixels.get("status") == "MEASURED"
                        and pixels.get("actual_png_dark_pixels_on_nonignored_staff_target", 0) > 0
                        and pixels.get("amodal_frame_change_l1_u8", 0) > 0)
                    record = {**witness, "child_id": child["child_id"], "capture_preset": child["preset"], "capture_view": child.get("view")}
                    if strong and harmonies:
                        cells["strong_harmony_same_view_page"].append(record)
                    if strong and rests:
                        cells["strong_multi_rest_same_view_page"].append(record)
                    if child.get("view") == "rectified_residual" and (harmonies or rests or nav):
                        cells["rectified_musical_same_view_page"].append(record)
    return cells


def musical_score_coverage(plan, outcomes):
    requests, actual = {k: [] for k in JOINTS}, {k: [] for k in JOINTS}
    features = defaultdict(set)
    from .capability_observation import musical_capability_report
    for parent in plan.parents:
        if parent.get("intent", {}).get("schema_version") not in {'sdg_musical_intent'}:
            continue
        identity = parent["score_id"]
        outcome = outcomes.get(identity)
        status = "SUPPORTED_UNOBSERVED" if outcome is None else "ACCEPTED_OBSERVED" if outcome["status"] == "PASSED" else "REQUESTED_REJECTED" if outcome["status"] == "REJECTED" else outcome["status"]
        for key in _requests(parent):
            requests[key].append({"parent_id": identity, "family": parent["family"], "status": status,
                "stage": (outcome or {}).get("stage", "NOT_RECORDED"), "reason_code": (outcome or {}).get("reason_code")})
        if status != "ACCEPTED_OBSERVED":
            continue
        metadata = outcome["metadata"]
        for product in [metadata, *(v["metadata"] for v in metadata.get("score_views", ()) )]:
            for feature in product["breadth"]["accepted_feature_keys"]:
                features[feature].add(identity)
        for key, witnesses in _actual(metadata).items():
            if witnesses:
                actual[key].append({"parent_id": identity, "family": parent["family"], "witnesses": witnesses[:8],
                    "witness_count": len(witnesses)})
    return {"schema_version": "omr_musical_joint_coverage_v6", "independent_unit": "source_composition_parent",
        "view_font_page_capture_inflate_music": False, "feature_parent_counts": {k: len(v) for k, v in sorted(features.items())},
        "cells": {key: {"implementation": "BOUNDED_IMPLEMENTED", "observation": "ACCEPTED_OBSERVED" if actual[key] else
            "REQUESTED_REJECTED" if any(r["status"] == "REQUESTED_REJECTED" for r in requests[key]) else "SUPPORTED_UNOBSERVED",
            "requested_parent_count": len(requests[key]), "accepted_independent_parent_count": len(actual[key]),
            "request_outcomes": requests[key], "actual_evidence": actual[key]} for key in JOINTS},
        "reporting_revision": "owner_capability_observation_v1",
        "bounded_capabilities": musical_capability_report(plan, outcomes),
        "not_implemented": ["unbounded_TAB_techniques", "TAB_document_continuity", "arbitrary_nested_navigation"],
        "not_computed_targets": ["native_repeat_jump_realization", "unpitched_native_MIDI", "expressive_timing", "visible_staff_ink"],
        "training_admitted": False}
