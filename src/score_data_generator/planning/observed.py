"""Actual distinct music, font renders and degraded children counted separately."""
from __future__ import annotations
from score_data_generator.contracts.score_schema import score_profile

from collections import Counter
from fractions import Fraction

from score_data_generator.contracts import canonical_sha256


def musical_fingerprint(score: dict) -> str:
    """Normalize arbitrary IDs/seed/split; exclude display/engraving choices.

    This is exact normalized notation/music identity, not an audio equivalence
    or near-duplicate model. Beam/stem/display-staff and clef choices are visual.
    """
    parts = {row["part_id"]: i for i, row in enumerate(score["parts"])}
    staves = {row["staff_id"]: i for i, row in enumerate(score["staves"])}
    voices = {row["voice_id"]: i for i, row in enumerate(score["voices"])}
    events = {row["event_id"]: i for i, row in enumerate(score["events"])}
    notes = {note["note_id"]: (i, j) for i, row in enumerate(score["events"]) for j, note in enumerate(row["notes"])}
    part_metadata = {"part_id", "label", "abbreviation"}
    if score_profile(score) in {"grouped", "musical"}:
        # A wider admissible range does not create new realized music. Keep
        # the exact source range in semantic truth, not duplicate identity.
        part_metadata.add("declared_range")
    musical = {"time_unit": score["time_unit"], "accidental_policy": score["accidental_policy"],
        "parts": [{k: v for k, v in row.items() if k not in part_metadata}
            for row in score["parts"]],
        "staves": [{"part": parts[row["part_id"]], "line_count": row["line_count"]} for row in score["staves"]],
        "voices": [{"staff": staves[row["semantic_staff_id"]], "role": row["role"]} for row in score["voices"]],
        "measures": [{k: v for k, v in row.items() if k not in {"measure_id"}} for row in score["measures"]],
        "events": [], "relations": [], "states": []}
    for event in score["events"]:
        musical["events"].append({"measure": event["measure_index"], "onset": event["onset"],
            "duration": event["duration"], "notated_duration": event["notated_duration"],
            "kind": event["kind"], "voice": voices[event["voice_id"]],
            "staff": staves[event["semantic_staff_id"]], "articulations": event["articulations"],
            "notes": [{k: v for k, v in note.items() if k != "note_id"} if note.get("sound_kind") == "unpitched" else {"written_pitch": note["written_pitch"], "sounding_midi": note["sounding_midi"]}
                for note in event["notes"]]})
    for relation in score["relations"]:
        if relation["kind"] == "beam":
            continue
        musical["relations"].append({"kind": relation["kind"], "value": relation["value"],
            "ratio": relation["ratio"], "events": [events[item] for item in relation["event_ids"]],
            "notes": [notes[item] for item in relation["note_ids"]],
            "staff": staves.get(relation["staff_id"]), "voice": voices.get(relation["voice_id"])})
    expanded = score_profile(score) in {"notated", "vocal", "unpitched", "grouped", "musical"}
    if score.get("sound_kind") == "unpitched":
        musical.update(sound_kind="unpitched", kit_map_id=score["kit_map_id"])
    states = score["state_timeline"]
    if expanded:
        states = sorted(states, key=lambda s: (staves[s["staff_id"]], s["measure_index"],
            Fraction(s["onset"]["numerator"], s["onset"]["denominator"])))
    previous = {}
    for state in states:
        normalized = {k: v for k, v in state.items()
            if k not in {"state_id", "staff_id", "clef_shape", "clef_line"}} | {"staff": staves[state["staff_id"]]}
        content = {k: v for k, v in normalized.items() if k not in {"measure_index", "onset"}}
        if expanded and previous.get(state["staff_id"]) == content:
            continue  # A clef-only state does not create different music.
        previous[state["staff_id"]] = content
        musical["states"].append(normalized)
    if expanded:
        # Additive notation changes must participate in duplicate identity.
        # Normalize every arbitrary ID, including score-level navigation.
        musical["notation_identity_version"] = 2
        musical["controls"] = [{k: v for k, v in row.items() if k not in {
            "control_id", "event_ids", "note_ids", "staff_id", "voice_id", "placement"}} |
            {"events": [events[i] for i in row["event_ids"]], "notes": [notes[i] for i in row["note_ids"]],
             "staff": staves[row["staff_id"]], "voice": voices[row["voice_id"]]}
            for row in score["notation_controls"]]
        musical["graces"] = [{k: v for k, v in row.items() if k not in {"group_id", "anchor_event_id", "notes"}} |
            {"anchor": events[row["anchor_event_id"]], "notes": [{k: v for k, v in note.items() if k != "note_id"}
                for note in row["notes"]]} for row in score["grace_groups"]]
        nav = score["navigation"]
        repeat_ids = {r["repeat_id"]: i for i, r in enumerate(nav["repeats"])}
        mark_ids = {r["mark_id"]: i for i, r in enumerate(nav["marks"])}
        musical["navigation"] = {k: v for k, v in nav.items() if k not in {"repeats", "endings", "marks"}} | {
            "repeats": [{k: v for k, v in r.items() if k != "repeat_id"} for r in nav["repeats"]],
            "endings": [{k: v for k, v in r.items() if k not in {"ending_id", "repeat_id"}} |
                {"repeat": repeat_ids[r["repeat_id"]]} for r in nav["endings"]],
            "marks": [{k: v for k, v in r.items() if k not in {"mark_id", "target_id"}} |
                {"target": mark_ids.get(r["target_id"])} for r in nav["marks"]]}
    if score_profile(score) in {"grouped", "musical"}:
        musical["notation_identity_version"] = 5
        musical["event_sound_kinds"] = [e["sound_kind"] for e in score["events"]]
        musical["staff_sound_kinds"] = [s["sound_kind"] for s in score["staves"]]
        musical["time_controls"] = [{k: v for k, v in c.items() if k not in {"control_id", "anchor", "placement"}} |
            {"anchor": {k: v for k, v in c["anchor"].items() if k not in {"part_id", "staff_id"}} |
             {"part": parts[c["anchor"]["part_id"]], "staff": staves[c["anchor"]["staff_id"]]}}
            for c in score["time_controls"]]
        # Group appearance is engraving; source staff/part/voice ownership is
        # already retained. No arbitrary group ID leaks into musical identity.
    if score_profile(score) == "musical":
        musical["notation_identity_version"] = 6
        musical["harmonies"] = [{k: v for k, v in h.items() if k not in {"harmony_id", "anchor", "display", "suffix_convention"}} |
            {"anchor": {k: v for k, v in h["anchor"].items() if k not in {"part_id", "staff_id"}} |
             {"part": parts[h["anchor"]["part_id"]], "staff": staves[h["anchor"]["staff_id"]]}}
            for h in score["harmonies"]]
    if score.get("instrument_techniques") is not None:
        feature = score["instrument_techniques"]
        times = {row["control_id"]: i for i, row in enumerate(score["time_controls"])}
        controls = {row["control_id"]: i for i, row in enumerate(score["notation_controls"])}
        musical["instrument_techniques"] = {"policy_id": feature["policy_id"],
            "states": [{"control": times[s["control_id"]], "axis": s["axis"], "value": s["value"]}
                for s in feature["states"]],
            "bowings": [controls[i] for i in feature["bowing_control_ids"]]}
    return canonical_sha256(musical)


def observe_music(score: dict) -> dict:
    from score_data_generator.notation.score_display import cross_staff_event_ids
    events = score["events"]
    relations = score["relations"]
    result = {"family": score["family"], "event_count": len(events),
        "note_count": sum(len(row["notes"]) for row in events),
        "part_count": len(score["parts"]), "staff_count": len(score["staves"]),
        "voice_count": len(score["voices"]), "measure_count": len(score["measures"]),
        "chord_cardinalities": sorted({len(e["notes"]) for e in events if e["kind"] == "chord"}),
        "notated_bases": sorted({e["notated_duration"]["base"] for e in events}),
        "dotted_events": sum(e["notated_duration"]["dots"] > 0 for e in events),
        "tuplets": dict(sorted(Counter(f'{r["ratio"][0]}:{r["ratio"][1]}' for r in relations if r["kind"] == "tuplet").items())),
        "relation_kinds": dict(sorted(Counter(r["kind"] for r in relations).items())),
        "beam_levels": sorted({level for r in relations if r["kind"] == "beam" for level in r["beam_levels"]}),
        "partial_beam_breaks": sum(len(r["breaks"]) for r in relations if r["kind"] == "beam"),
        "cross_staff_events": len(cross_staff_event_ids(score)),
        "state_change_count": len(score["state_timeline"]) - len(score["staves"]),
        "transposing_parts": sum(p["transposition_semitones"] != 0 for p in score["parts"])}
    if "instrumentation" in score:
        result["instrumentation"] = {"policy_id": score["instrumentation"]["policy_id"],
            "preset": score["instrumentation"]["preset"], "instrument_ids": [p["instrument_id"] for p in score["parts"]],
            "part_ids": [p["part_id"] for p in score["parts"]], "source_range_policy": "conservative_synthetic_not_universal"}
    if "tablature" in score:
        parts = {p["part_id"] for p in score["parts"]}
        tab = score["tablature"]
        selected = [r for r in tab["assignments"] if r["part_id"] in parts]
        result["tablature"] = {"policy_id": tab["policy_id"], "view_kind": tab["view_kind"],
            "assigned_notes": len(selected), "open_notes": sum(r["fret"] == 0 for r in selected),
            "setups": [s for s in tab["setups"] if s["part_id"] in parts],
            "diagrams": [d for d in tab["diagrams"] if d["part_id"] in parts],
            "basis": "source_declaration_actual_ink_counted_in_breadth"}
    if score.get("sound_kind") == "unpitched":
        hits = [n for e in events for n in e["notes"]]
        result.update(sound_kind="unpitched", hit_count=len(hits), pitched_note_count=0,
            kit_map_id=score["kit_map_id"], instrument_hit_counts=dict(sorted(Counter(n["instrument_id"] for n in hits).items())),
            notehead_kinds=sorted({n["notehead_kind"] for n in hits}),
            line_counts=[s["line_count"] for s in score["staves"]])
    if score_profile(score) in {"grouped", "musical"}:
        hits = [n for e in events for n in e["notes"] if n.get("sound_kind") == "unpitched"]
        result.update(sound_kind="mixed" if hits else "pitched", hit_count=len(hits),
            pitched_note_count=result["note_count"] - len(hits),
            full_measure_rest_count=sum(e["kind"] == "mrest" for e in events),
            staff_group_count=len(score["staff_groups"]),
            line_counts=[s["line_count"] for s in score["staves"]],
            time_control_counts=dict(sorted(Counter(c["kind"] for c in score["time_controls"]).items())),
            time_control_values=sorted({c["text"] for c in score["time_controls"]}))
    if score_profile(score) == "musical":
        result.update(harmony_count=len(score["harmonies"]),
            harmony_quality_counts=dict(sorted(Counter(h["quality"] for h in score["harmonies"]).items())),
            phrase_texture=score["phrase_plan"]["texture"],
            planned_voice_reentries=sum(len(v["reentry_measures"]) for v in score["phrase_plan"]["voices"]))
    return result


def coverage_from_outcomes(outcomes: dict, target_quotas: dict | None = None, *, plan_parents=None) -> dict:
    """Rebuilt idempotently from terminal plan-order records, never incrementally doubled."""
    passed = [row for row in outcomes.values() if row["status"] == "PASSED"]
    parents = {row["sample_id"]: row["metadata"] for row in passed}
    products = [product for parent in parents.values()
                for product in [parent, *(v["metadata"] for v in parent.get("score_views", []))]]
    renders = [render for product in products for render in product["renders"]]
    children = [child for product in products for child in product["children"]]
    clean = sum(row["page_count"] for row in renders)
    result = {"schema_version": "omr_observed_coverage_core_v1", "distinct_composition_parents": len(parents),
        "families": dict(sorted(Counter(m["music"]["family"] for m in parents.values()).items())),
        "music": {key: value["music"] for key, value in parents.items()},
        "font_render_variants": len(renders), "clean_page_images": clean,
        "composition_pages": sum(m["renders"][0]["page_count"] if m["renders"] else 0 for m in parents.values()),
        "font_page_images": dict(sorted(Counter({font: sum(r["page_count"] for r in renders if r["font_id"] == font)
            for font in sorted({r["font_id"] for r in renders})}).items())),
        "degraded_images": len(children), "auxiliary_masks": len(children), "total_images": clean + len(children),
        "degradation": dict(sorted(Counter(row["preset"] for row in children).items())),
        "split_parent_counts": dict(sorted(Counter(m["split"] for m in parents.values()).items())),
        "rejections": {key: row["reason_code"] for key, row in outcomes.items() if row["status"] == "REJECTED"},
        "children_inflate_music": False, "training_admitted": False,
        "actual_visual_relations": dict(sorted(sum((Counter(r["visual_relation_counts"]) for r in renders), Counter()).items()))}
    if target_quotas is not None:
        from score_data_generator.planning.breadth import breadth_coverage
        result.update(schema_version="omr_observed_coverage_core_v2",
            notation=breadth_coverage(outcomes, target_quotas, plan_parents=plan_parents))
    if any("score_views" in p for p in parents.values()):
        result.update(score_views=len(products), part_views=len(products) - len(parents),
            view_pages=sum(p["renders"][0]["page_count"] for p in products))
    return result
