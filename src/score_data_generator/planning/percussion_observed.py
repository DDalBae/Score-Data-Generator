"""Declared targets count only after actual hit/control/staff ink validation."""
from collections import Counter


def semantic_percussion(score):
    hits = [n for e in score.events for n in e.notes]
    features = {"sound:unpitched", "clef:percussion",
        "staff:single_line" if score.staves[0].line_count == 1 else "staff:five_line"}
    features.update("hit:" + n.instrument_id for n in hits)
    features.update("notehead:" + n.notehead_kind for n in hits)
    features.update("relation:" + r.kind for r in score.relations)
    features.update(c.kind + ":" + c.value for c in score.notation_controls)
    times = Counter((e.measure_index, e.onset) for e in score.events if e.notes)
    if max(times.values(), default=0) > 1 or any(len(e.notes) > 1 for e in score.events):
        features.add("rhythm:simultaneous_hits")
    return {"feature_keys": sorted(features), "sound_kind": "unpitched", "kit_map_id": score.kit_map_id,
        "instrument_hit_counts": dict(sorted(Counter(n.instrument_id for n in hits).items())),
        "performed_pitch": "NOT_APPLICABLE_UNPITCHED", "native_midi": "NOT_COMPUTED"}


def observe_percussion(score, parent, pages_by_font):
    semantic = semantic_percussion(score)
    fonts = {}
    for font, pages in pages_by_font.items():
        if score.musical_notation is not None:
            from score_data_generator.dataset.musical_notation import validate_notation_links
            for page in pages:
                validate_notation_links(score.as_mapping(), page['visual_truth'], page['alignment'],
                    engraving=page.get('engraving'))
        rows = [r for p in pages for r in p["staff_truth"]["notehead_staff_alignment"]]
        relations = [r for p in pages for r in p["visual_truth"]["relations"]]
        objects = [o for p in pages for o in p["visual_truth"]["objects"]]
        features = {"sound:unpitched"} if rows and all(r["unpitched_geometry"]["status"] == "PASSED" for r in rows) else set()
        if any(o["class_key"] == "clef_percussion" for o in objects):
            features.add("clef:percussion")
        surfaces = [s for p in pages for s in p["staff_truth"]["surfaces"]]
        for count, key in ((1, "single_line"), (5, "five_line")):
            if surfaces and all(s["line_count"] == count for s in surfaces):
                features.add("staff:" + key)
        features.update("hit:" + r["instrument_id"] for r in rows)
        features.update("notehead:" + r["notehead_kind"] for r in rows)
        features.update(r.get("notation_feature_key", "relation:" + r["kind"]) for r in relations if r["fragments"])
        groups = Counter(r["simultaneous_hit_group_id"] for r in rows
            if "grace_group_id" not in r and r["simultaneous_hit_group_id"] is not None)
        if max(groups.values(), default=0) > 1:
            features.add("rhythm:simultaneous_hits")
        features &= set(semantic["feature_keys"])
        fonts[font] = {"feature_keys": sorted(features), "register_checks": [],
            "checked_hit_heads": len(rows), "actual_class_counts": dict(sorted(Counter(o["class_key"] for o in objects).items())),
            "actual_relation_ids": sorted({r["relation_id"] for r in relations})}
    accepted = set.intersection(*(set(row["feature_keys"]) for row in fonts.values()))
    missing = sorted(set(parent["intent"]["targets"]) - accepted)
    return {"schema_version": "omr_notation_breadth_core_v4", "semantic": semantic, "fonts": fonts,
        "allocation": {"complexity": parent["complexity"], "lane": "naturalistic", "texture": "unpitched_rhythm"},
        "requested_targets": parent["intent"]["targets"], "accepted_feature_keys": sorted(accepted),
        "missing_targets": missing, "register_failures": [], "status": "PASSED" if not missing else "FAILED",
        "basis": "validated_typed_hit_and_actual_selected_font_source_position_shape", "training_admitted": False}
