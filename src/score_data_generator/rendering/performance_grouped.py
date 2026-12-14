"""Strict native attacks on every pitched leaf, explicitly scoped drum limits."""
import base64
from score_data_generator.core.score import Score
from .performed_pitch import verify_performed_pitch_evidence

SCHEMA = "omr_native_performance_grouped_v1"


def _scope(score):
    return frozenset(s.staff_id for s in score.staves if s.sound_kind == "pitched")


def _unpitched(score):
    return {"status": "NOT_COMPUTED", "scope": "native_unpitched_midi_only",
        "reason": "pinned_native_kit_playback_not_qualified",
        "staff_ids": [s.staff_id for s in score.staves if s.sound_kind == "unpitched"],
        "hit_ids": [n.note_id for e in score.events for n in e.notes if getattr(n, "sound_kind", "pitched") == "unpitched"]}


def audit_grouped_native_performance(toolkit, mapping, engraving=None, *, load_data=None):
    score = Score.from_mapping(mapping)
    if score.profile.is_musical:
        from .performance_musical import needs_projection, audit_musical_performance
        if needs_projection(score, engraving):
            return audit_musical_performance(toolkit, score, engraving, load_data or toolkit.loadData)
    encoded = toolkit.renderToMIDI()
    payload = base64.b64decode(encoded, validate=True)
    scope = _scope(score)
    values = {n.note_id: toolkit.getMIDIValuesForElement(n.note_id)
        for e in score.events if e.semantic_staff_id in scope for n in e.notes}
    strict = verify_performed_pitch_evidence(score, payload, values, pitched_staff_scope=scope)
    result = {"schema_version": SCHEMA, "passed": True, "pitched": strict,
        "pitched_staff_ids": sorted(scope), "unpitched": _unpitched(score),
        "expressive_timing": {"status": "NOT_COMPUTED", "time_control_ids": [c.control_id for c in score.time_controls]},
        "midi_base64": encoded, "element_values": values}
    return verify_grouped_native_performance(score, result)


def verify_grouped_native_performance(score, report, engraving=None):
    if score.profile.is_musical:
        from .performance_musical import needs_projection, verify_musical_performance
        if needs_projection(score, engraving):
            return verify_musical_performance(score, engraving, report)
    if set(report) != {"schema_version", "passed", "pitched", "pitched_staff_ids", "unpitched", "expressive_timing", "midi_base64", "element_values"}:
        raise ValueError("INVALID_GROUPED_NATIVE_PERFORMANCE_REPORT")
    scope = _scope(score)
    expected = verify_performed_pitch_evidence(score,
        base64.b64decode(report["midi_base64"], validate=True), report["element_values"], pitched_staff_scope=scope)
    if (report["schema_version"] != SCHEMA or report["passed"] is not True or report["pitched"] != expected
            or report["pitched_staff_ids"] != sorted(scope) or report["unpitched"] != _unpitched(score)
            or report["expressive_timing"] != {"status": "NOT_COMPUTED", "time_control_ids": [c.control_id for c in score.time_controls]}):
        raise ValueError("GROUPED_NATIVE_PERFORMANCE_EVIDENCE_MISMATCH")
    return report
