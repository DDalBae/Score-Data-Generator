"""Requested common point expressions over existing pitched event and leaf owners."""
from dataclasses import replace
import hashlib

from score_data_generator.core.notation_features import NotationControl
from score_data_generator.notation.registry import control_spec
from .piano_marks import add_requested_fingerings


def add_common_expression_controls(score, notation):
    """No event/time generation: bounded marks bind to existing eligible music."""
    if notation.policy_id != "common-pitched-notation-v1":
        raise ValueError("COMMON_EXPRESSIONS_REQUIRE_EXPLICIT_POLICY")
    if notation.expression_plan is not None:
        from score_data_generator.core.wire import json_value
        from score_data_generator.notation.expression_plan import resolve_plan
        if score.notation_controls:
            raise ValueError("EXPRESSION_PLAN_EXISTING_CONTROLS")
        resolved = resolve_plan(score, json_value(notation.expression_plan))
        controls = tuple(NotationControl(**{**row["control"],
            "event_ids": tuple(row["control"]["event_ids"]), "note_ids": ()}) for row in resolved)
        from score_data_generator.notation.expression_plan import context_slurs
        from score_data_generator.core.music_types import Relation
        from score_data_generator.core.wire import _wire_value
        slurs=tuple(_wire_value(Relation,row,'context.slur')
            for row in context_slurs(score,json_value(notation.expression_plan)))
        return replace(score, relations=score.relations+slurs, notation=replace(score.notation, controls=controls))
    attachments = dict(notation.attachments)
    targets = []
    for key in notation.targets:
        kind, value = key.split(":", 1)
        if kind not in {"dynamic", "articulation", "fermata", "breath", "ornament", "arpeggio", "fingering"}:
            continue
        spec = control_spec(kind, value)
        if not spec.common_request or spec.min_events != 1:
            continue
        if kind != "fingering":
            targets.append(spec)
    controls = list(score.notation_controls)
    used = {i for row in controls for i in row.event_ids}
    staves = {s.staff_id: s for s in score.staves}
    parts = {p.part_id: p for p in score.parts}
    strategy = score.composition_strategy
    emphasis = None
    if strategy is not None and strategy.selection.policy_id in ('instrumental-section-strategy-v1',):
        materials = {m.material_id: m for m in strategy.materials}
        placements = {p.placement_id: p for p in strategy.placements}
        emphasis = {(s.voice_id, s.measure_index, s.onset) for s in strategy.rhythm_slots
            if s.placement_id is not None and not s.rest
            and materials[placements[s.placement_id].material_id].atoms[s.atom_index].emphasis}
    for ordinal, spec in enumerate(targets):
        attachment = attachments.get(spec.feature_key, "chord" if spec.kind == "arpeggio" else "event")
        if attachment not in spec.attachments:
            raise ValueError("UNSUPPORTED_EXPRESSION_ATTACHMENT:" + spec.feature_key)
        candidates = [e for e in score.events if e.notes and e.event_id not in used
            and getattr(e, "sound_kind", "pitched") != "unpitched"
            and parts[staves[e.semantic_staff_id].part_id].instrument_id != "drumset"]
        if attachment in {"chord", "chord_leaf"}:
            candidates = [e for e in candidates if e.kind == "chord"]
        elif attachment == "event":
            # An event target can own a note or a whole chord. A requested chord
            # or chord leaf is stricter and never silently falls back to a note.
            pass
        if emphasis is not None and spec.feature_key == 'articulation:accent':
            # The selected ordinary point target expresses a pre-event motif
            # emphasis; no extra mark or changed metrical duration is invented.
            candidates = [e for e in candidates if (e.voice_id, e.measure_index, e.onset) in emphasis]
        if not candidates:
            raise ValueError("UNSATISFIED_EXPRESSION_ATTACHMENT:" + spec.feature_key + ":" + attachment)
        candidates.sort(key=lambda e: (e.measure_index, e.onset, e.voice_id, e.event_id))
        choice = int.from_bytes(hashlib.sha256(f"{score.seed}:expression:{spec.feature_key}".encode()).digest()[:8], "big")
        event = candidates[choice % len(candidates)]
        placement = "below" if spec.kind == "dynamic" else "above"
        note_ids = (event.notes[-1].note_id,) if attachment == "chord_leaf" else (
            tuple(n.note_id for n in event.notes) if spec.kind == "arpeggio" else ())
        controls.append(NotationControl(f"expression_{score.score_id}_{ordinal:03d}", spec.kind, spec.value,
            (event.event_id,), note_ids, event.display_staff_id, event.voice_id, placement=placement,
            performance_policy=spec.performance_policy,
            display_policy="chord_leaf_articulation_v1" if attachment == "chord_leaf" else "ordinary"))
        used.add(event.event_id)
    score = replace(score, notation=replace(score.notation, controls=tuple(controls)))
    return add_requested_fingerings(score, notation.targets, notation.fingering)
