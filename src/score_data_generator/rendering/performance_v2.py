"""Explicit printed realization boundary plus exact ordinary metrical audit.

The same worker-owned toolkit loads a source-derived, unornamented linear MEI
after all printed SVG pages are finished. It emits MIDI only, never a second
score image/corpus. This does not claim that Verovio implements D.C./D.S. or
chooses an authoritative realization for grace, tremolo, fermata or ornaments.
Every metrical tone remains covered by the strict existing stream audit.
"""
from __future__ import annotations
import base64, hashlib
from dataclasses import replace
from score_data_generator.core.navigation import RepeatNavigation, playback_traversal
from score_data_generator.core.score import Score
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.mei.general import write_general_mei
from .performed_pitch import midi_note_events, verify_performed_pitch_evidence

SCHEMA = "omr_native_performance_audit_v2"


def metrical_projection(score, engraving):
    # Retain all events, rests, voices, spelling, state changes, ties, beams,
    # tuplets, ottava and their IDs. Remove only the explicitly unmeasured
    # expressive/control layer and printed navigation from this diagnostic.
    projected = replace(score, notation=replace(score.notation, controls=(), graces=(), navigation=RepeatNavigation()))
    layout = replace(engraving, semantic_sha256=projected.semantic_sha256)
    return projected, write_general_mei(projected, layout)


def _printed_policy(score):
    return {"realization": "NOT_COMPUTED_PERFORMANCE",
        "reason": "pinned_native_expressive_realization_not_unique_or_complete",
        "control_ids": [control.control_id for control in score.notation_controls
                        if control.performance_policy == "NOT_COMPUTED_PERFORMANCE"],
        "grace_group_ids": [group.group_id for group in score.grace_groups],
        "navigation": "NOT_COMPUTED_NATIVE_JUMP_AND_REPEAT_REALIZATION",
        "ordinary_metrical_coverage": "EVERY_METRICAL_TONE_IN_SOURCE_DERIVED_LINEAR_PROJECTION"}


def _snapshot(toolkit, note_ids):
    encoded = toolkit.renderToMIDI()
    if type(encoded) is not str or not encoded:
        raise ValueError("NATIVE_MIDI_RENDER_FAILED")
    payload = base64.b64decode(encoded, validate=True)
    division, events = midi_note_events(payload)
    return {"midi_base64": encoded, "midi_sha256": hashlib.sha256(payload).hexdigest(),
            "element_values": {identity: toolkit.getMIDIValuesForElement(identity) for identity in note_ids},
            "midi_ticks_per_quarter": division, "note_on_count": sum(event["on"] for event in events)}


def audit_score_performance(toolkit, score_mapping, engraving_mapping):
    score = Score.from_mapping(score_mapping)
    engraving = EngravingPlan.from_mapping(engraving_mapping, score)
    note_ids = [note.note_id for event in score.events for note in event.notes]
    grace_ids = [note.note_id for group in score.grace_groups for note in group.notes]
    printed = _snapshot(toolkit, note_ids + grace_ids)
    printed["policy"] = _printed_policy(score)
    projected, mei = metrical_projection(score, engraving)
    if toolkit.loadData(mei.decode("utf-8")) is False:
        raise ValueError("NATIVE_METRICAL_PROJECTION_LOAD_FAILED")
    linear = _snapshot(toolkit, note_ids)
    linear_report = verify_performed_pitch_evidence(projected,
        base64.b64decode(linear["midi_base64"], validate=True), linear["element_values"])
    linear = {**linear_report, "midi_base64": linear["midi_base64"],
              "element_values": linear["element_values"],
              "projection_mei_sha256": hashlib.sha256(mei).hexdigest(),
              "projection_policy": "source_derived_unornamented_linear_same_toolkit_midi_only"}
    result = {"schema_version": SCHEMA, "passed": True, "linear_metrical": linear,
              "printed_realization": printed, "traversal": playback_traversal(score)}
    verify_score_performance_evidence(score, engraving, result)
    return result


def verify_score_performance_evidence(score, engraving, report):
    if set(report) != {"schema_version", "passed", "linear_metrical", "printed_realization", "traversal"} or report["schema_version"] != SCHEMA or report["passed"] is not True:
        raise ValueError("INVALID_CORE_V2_PERFORMANCE_REPORT")
    projected, mei = metrical_projection(score, engraving)
    linear = report["linear_metrical"]
    payload = base64.b64decode(linear["midi_base64"], validate=True)
    expected = verify_performed_pitch_evidence(projected, payload, linear["element_values"])
    expected.update(midi_base64=linear["midi_base64"], element_values=linear["element_values"],
        projection_mei_sha256=hashlib.sha256(mei).hexdigest(),
        projection_policy="source_derived_unornamented_linear_same_toolkit_midi_only")
    if linear != expected:
        raise ValueError("CORE_V2_LINEAR_MIDI_EVIDENCE_MISMATCH")
    printed = report["printed_realization"]
    if set(printed) != {"midi_base64", "midi_sha256", "element_values", "midi_ticks_per_quarter", "note_on_count", "policy"}:
        raise ValueError("INVALID_PRINTED_NATIVE_REALIZATION_EVIDENCE")
    raw = base64.b64decode(printed["midi_base64"], validate=True)
    division, events = midi_note_events(raw)
    if printed["midi_sha256"] != hashlib.sha256(raw).hexdigest() or printed["midi_ticks_per_quarter"] != division or printed["note_on_count"] != sum(event["on"] for event in events) or printed["policy"] != _printed_policy(score):
        raise ValueError("PRINTED_NATIVE_REALIZATION_IDENTITY_MISMATCH")
    note_ids = {note.note_id for event in score.events for note in event.notes}
    note_ids.update(note.note_id for group in score.grace_groups for note in group.notes)
    if set(printed["element_values"]) != note_ids:
        raise ValueError("PRINTED_NATIVE_ELEMENT_IDENTITY_MISMATCH")
    if report["traversal"] != playback_traversal(score):
        raise ValueError("SOURCE_PLAYBACK_TRAVERSAL_EVIDENCE_MISMATCH")
    return report
