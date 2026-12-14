"""Current owner-derived capability and recorded-ink observations.

This report does not revalidate stored payloads or infer a readback from a clean
PASSED record. Historical coverage objects are never mutated in place.
"""
from copy import deepcopy


def musical_capability_report(plan=None, outcomes=None):
    from score_data_generator.core.metronome import BEAT_GLYPHS, DISPLAY_POLICY
    from score_data_generator.core.harmony_display import POLICIES
    from score_data_generator.core.tablature import POLICY as TAB_POLICY, TUNINGS
    outcomes = outcomes or {}
    rows = {
        "dotted_metronome_beat": {"owner": "core.metronome.BEAT_GLYPHS",
            "implementation": "BOUNDED_IMPLEMENTED" if any(dots for _, dots in BEAT_GLYPHS) else "NOT_IMPLEMENTED",
            "supported_scope": {"policy_id": DISPLAY_POLICY, "beats": [list(b) for b in sorted(BEAT_GLYPHS)],
                "requires": "explicit notation profile and selected-font glyph qualification"}},
        "written_transposing_harmony_spelling": {"owner": "core.harmony_display.POLICIES",
            "implementation": "BOUNDED_IMPLEMENTED" if "written" in POLICIES else "NOT_IMPLEMENTED",
            "supported_scope": {"display_policies": sorted(POLICIES),
                "requires": "explicit part view; supported spelled root/slash-bass and actual text"}},
        "guitar_diagrams_TAB": {"owner": "core.tablature.POLICY/TUNINGS/normalize_tablature",
            "implementation": "BOUNDED_IMPLEMENTED",
            "supported_scope": {"policy_id": TAB_POLICY, "instruments": sorted(TUNINGS),
                "string_counts": sorted({len(v) for v in TUNINGS.values()}),
                "requires": "declared string setup, actual chord assignment and independently qualified view"}}}
    for row in rows.values():
        row.update(requested_parent_ids=[], accepted_requested_parent_ids=[],
            request_outcomes=[], recorded_ink_witnesses=[], product_readback="NOT_RECORDED_BY_THIS_REPORT")
    for parent in (plan.parents if plan is not None else ()):
        identity, intent = parent["score_id"], parent.get("intent", {})
        views = parent.get("score_views", parent.get("views", ()))
        requested = {
            "dotted_metronome_beat": any(c.get("beat_dots", 0) > 0 and c.get("bpm", c.get("metronome_bpm")) is not None
                for c in intent.get("time_controls", ())),
            "written_transposing_harmony_spelling": bool(intent.get("notation") is not None and
                any(v.get("harmony_policy", "written") == "written" for v in views)),
            "guitar_diagrams_TAB": "tablature" in intent and intent["tablature"].get("chord_diagrams", True)}
        outcome = outcomes.get(identity, {})
        for key, selected in requested.items():
            if not selected: continue
            rows[key]["requested_parent_ids"].append(identity)
            rows[key]["request_outcomes"].append({"parent_id": identity,
                "status": outcome.get("status", "NOT_RUN"), "reason": outcome.get("reason_code")})
            if outcome.get("status") == "PASSED":
                rows[key]["accepted_requested_parent_ids"].append(identity)
        if outcome.get("status") != "PASSED": continue
        metadata = outcome.get("metadata", {})
        for view, product in [("full_score", metadata), *[(v["view_id"], v["metadata"]) for v in metadata.get("score_views", ())]]:
            for render in product.get("renders", ()):
                for page in render.get("pages", ()):
                    facts = page.get("joint_page_facts", {}).get("musical", {})
                    binding = {"parent_id": identity, "view_id": view, "font_id": render["font_id"],
                               "page_no": page["page_no"], "page_id": facts.get("page_id")}
                    for control in facts.get("time_controls", ()):
                        beat = control.get("metronome_beat", {})
                        if control.get("metronome_glyph") and (beat.get("unit"), beat.get("dots")) in BEAT_GLYPHS and beat.get("dots", 0) > 0:
                            rows["dotted_metronome_beat"]["recorded_ink_witnesses"].append({**binding,
                                "source_id": control["control_id"], "beat": deepcopy(beat)})
                    for harmony in facts.get("harmonies", ()):
                        display = harmony.get("display_spelling", {})
                        if display.get("policy") == "written":
                            rows["written_transposing_harmony_spelling"]["recorded_ink_witnesses"].append({**binding,
                                "source_id": harmony["harmony_id"], "display_spelling": deepcopy(display)})
    for key, row in rows.items():
        for name in ("requested_parent_ids", "accepted_requested_parent_ids"):
            row[name] = sorted(set(row[name]))
        row["request_state"] = "REQUESTED" if row["requested_parent_ids"] else "NOT_REQUESTED"
        row["ink_observation"] = "RECORDED_ACTUAL_INK" if row["recorded_ink_witnesses"] else "NOT_RECORDED"
        row["ink_parent_count"] = len({w["parent_id"] for w in row["recorded_ink_witnesses"]})
    return {"schema_version": "omr_musical_capability_observation_v1", "features": rows,
        "basis": "current owner declarations plus accepted stored actual-page facts; no payload revalidation",
        "tab_ink_limit": "TAB/diagram request acceptance is reported, but this musical-page-facts report has no diagram ink adapter",
        "registry_or_request_is_not_actual_ink_or_product": True}
