"""Small source/print observation vector over the existing density owners.

This is descriptive evidence, not a scalar difficulty or recognition score.
It does not certify a package; callers retain the independent reader result.
"""
from collections import Counter

from score_data_generator.dataset.music_density import measure_source_density


def source_complexity(semantic):
    from score_data_generator.notation.score_display import cross_staff_event_ids
    density = measure_source_density(semantic)
    events = semantic["events"]
    relations = semantic.get("relations", [])
    by_id = {e["event_id"]: e for e in events}
    incoming = Counter(r["event_ids"][1] for r in relations if r["kind"] == "tie")
    beams = [r for r in relations if r["kind"] == "beam"]
    tuplets = [r for r in relations if r["kind"] == "tuplet"]
    controls = semantic.get("notation_controls", [])
    return {
        "schema_version": "omr_music_complexity_observation_v1",
        "score_id": semantic["score_id"],
        "view_id": (semantic.get("view_projection") or {}).get("view_id", "full_score"),
        "part_ids": [p["part_id"] for p in semantic["parts"]],
        "event_count": len(events),
        "pitched_events": sum(bool(e["notes"]) for e in events),
        "rest_events": sum(e.get("kind") == "rest" for e in events),
        "measure_rest_events": sum(e.get("kind") == "mrest" for e in events),
        "note_leaves": sum(len(e["notes"]) for e in events),
        "grace_groups": len(semantic.get("grace_groups", [])),
        "grace_leaves_nonmetrical": sum(len(g["notes"]) for g in semantic.get("grace_groups", [])),
        "partial_tied_chord_events": sum(0 < incoming[e["event_id"]] < len(e["notes"]) for e in events),
        "relation_kind_counts": dict(sorted(Counter(r["kind"] for r in relations).items())),
        "tuplets": [{k: r[k] for k in ("relation_id", "event_ids", "ratio")} for r in tuplets],
        "beams": [{k: r.get(k) for k in ("relation_id", "event_ids", "beam_levels", "breaks")} for r in beams],
        "cross_staff_events": cross_staff_event_ids(semantic),
        "cross_staff_same_voice_beams": [r["relation_id"] for r in beams
            if len({by_id[e]["voice_id"] for e in r["event_ids"]}) == 1
            and len({by_id[e]["display_staff_id"] for e in r["event_ids"]}) > 1],
        "source_controls": [{k: c.get(k) for k in ("control_id", "kind", "value", "event_ids")} for c in controls],
        "source_control_count": len(controls),
        "density": density,
        "definitions": {
            "event": "one metrical event; a chord is one event with several note leaves",
            "attack": "density counts incoming tied leaves separately; a partially tied chord still attacks",
            "fast": "density uses actual Fraction duration; notated base counts remain separate",
            "grace": "nonmetrical leaves excluded from event timing and metrical density",
            "native_fragment": "one printed fragment is not an additional source control",
        },
        "native_observation": "NOT_COMPUTED",
        "statistical_independence": "NOT_COMPUTED",
        "recognition_accuracy": "NOT_COMPUTED",
    }


def printed_complexity(semantic, engraving, visual, staff):
    from score_data_generator.dataset.printed_density import measure_printed_density
    report = source_complexity(semantic)
    report["printed_density"] = measure_printed_density(semantic, engraving, visual, staff)
    report["native_observation"] = {
        "source": visual["source"], "frame": visual["coordinate_space"],
        "relation_fragments": [{"relation_id": r["relation_id"], "kind": r["kind"],
            "fragment_count": len(r["fragments"])} for r in visual["relations"]],
        "object_class_counts": dict(sorted(Counter(o["class_key"] for o in visual["objects"]).items())),
        "text_regions": len(visual.get("text_regions", [])),
    }
    return report
