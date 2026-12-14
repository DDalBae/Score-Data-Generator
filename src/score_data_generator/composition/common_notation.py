"""Apply explicit notation through existing specialized and common source owners."""
from dataclasses import replace

from score_data_generator.core.music_types import Relation
from score_data_generator.core.musical_notation import COMMON_POLICY, target_scope


def add_common_notation(score, request):
    notation = score.musical_notation
    if notation is None or notation.policy_id != COMMON_POLICY:
        raise ValueError("COMMON_NOTATION_POLICY_REQUIRED")
    if notation.occurrence_plan is not None and notation.expression_plan is not None:
        from score_data_generator.notation.attachment_plan import resolve
        from score_data_generator.notation.spans import decode_control
        from score_data_generator.core.notation_features import GraceGroup
        from score_data_generator.core.wire import _wire_value
        if score.notation_controls or score.grace_groups:
            raise ValueError('ATTACHMENT_PLAN_EXISTING_AUTHORITY')
        selected = resolve(score)
        controls = tuple(decode_control(row, 'attachment.control') for row in selected['controls'])
        graces = tuple(_wire_value(GraceGroup, row, 'attachment.grace') for row in selected['graces'])
        slurs = tuple(_wire_value(Relation, row, 'attachment.slur') for row in selected['slurs'])
        return replace(score, relations=(*score.relations, *slurs),
            notation=replace(score.notation, controls=controls, graces=graces))
    if notation.occurrence_plan is not None:
        from score_data_generator.core.wire import json_value
        from score_data_generator.notation.occurrences import resolve
        from score_data_generator.notation.spans import decode_control
        controls = tuple(decode_control(row, 'notation.occurrence') for row in resolve(score, json_value(notation.occurrence_plan)))
        from score_data_generator.notation.occurrence_grace import resolve as grace_groups
        from score_data_generator.core.notation_features import GraceGroup
        from score_data_generator.core.wire import _wire_value
        groups = tuple(_wire_value(GraceGroup, row, 'notation.occurrence.grace')
            for row in grace_groups(score, json_value(notation.occurrence_plan)))
        score = replace(score, notation=replace(score.notation, controls=(*score.notation_controls, *controls),
            graces=(*score.grace_groups, *groups)))
        if notation.spans:
            from .pitched_spans import add_pitched_spans
            score = add_pitched_spans(score, notation)
        return score
    from score_data_generator.notation.expression_plan import CONTEXT_POLICIES
    if getattr(notation.expression_plan,'policy_id',None) in CONTEXT_POLICIES:
        # This explicit plan owns its pedal/slur endpoints. Do not also run
        # the historical free allocator for the same declared targets.
        from .common_expressions import add_common_expression_controls
        score = add_common_expression_controls(score,notation)
        if notation.symbol_plan is not None:
            from score_data_generator.notation.context_symbols import resolve
            from score_data_generator.notation.spans import decode_control
            from score_data_generator.core.notation_features import GraceGroup
            from score_data_generator.core.wire import _wire_value
            selected=resolve(score.as_mapping())
            controls=tuple(decode_control(c,'context.symbol') for c in selected['controls'])
            graces=tuple(_wire_value(GraceGroup,g,'context.grace') for g in selected['graces'])
            score=replace(score,notation=replace(score.notation,controls=(*score.notation_controls,*controls),graces=(*score.grace_groups,*graces)))
        return score
    piano_targets = {t for t in notation.targets if target_scope(t) == "piano_grand_staff"
        and not t.startswith("fingering:")}
    if piano_targets or notation.joints:
        from .piano_notation import add_piano_notation
        score = add_piano_notation(score, request.get("continuity"))
    elif "relation:tie" in notation.targets and not any(r.kind == "tie" for r in score.relations):
        from .piano_notation import _ordinary_tie
        event = next((e for e in score.events if e.notes and e.sound_kind == "pitched"), None)
        if event is None:
            raise ValueError("COMMON_NOTATION_NO_PITCHED_EVENT")
        score = _ordinary_tie(score, event.semantic_staff_id)
    if "relation:slur" in notation.targets and not any(r.kind == "slur" for r in score.relations):
        voice = next((v for v in score.voices if sum(bool(e.notes) and e.sound_kind == "pitched"
            for e in score.events if e.voice_id == v.voice_id) >= 2), None)
        if voice is None:
            raise ValueError("COMMON_NOTATION_NO_SLUR_ENDPOINTS")
        a, b = sorted((e for e in score.events if e.voice_id == voice.voice_id and e.notes),
            key=lambda e: (e.measure_index, e.onset))[:2]
        relation = Relation("slur_" + score.score_id + "_common", "slur", (a.event_id, b.event_id),
            (a.notes[0].note_id, b.notes[0].note_id), a.semantic_staff_id, a.voice_id, "above")
        score = replace(score, relations=(*score.relations, relation))
    from .common_expressions import add_common_expression_controls
    from .pitched_spans import add_pitched_spans
    score = add_common_expression_controls(score, notation)
    score = add_pitched_spans(score, notation)
    return score
