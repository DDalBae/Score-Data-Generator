"""Source constraints shared by composition, projected views and wire decoding."""
from dataclasses import asdict
from .musical import Harmony, PhrasePlan, ScopedTimeControl, QUALITIES


def ledger_eligible(pitch, state, direction):
    from score_data_generator.geometry.pitch_alignment import expected_staff_step
    from score_data_generator.geometry.ledger_alignment import ledger_steps
    step = expected_staff_step(asdict(pitch), {**asdict(state), "written_pitch_is_display_pitch": True})
    return bool(ledger_steps(step)) and (step < 0 if direction == "lower" else step > 0)


def validate_musical_score(score):
    if score.musical.composition is not None:
        from .music_features import MusicCompositionPlan
        from score_data_generator.notation.music_features import presentation_for
        if type(score.musical.composition) is not MusicCompositionPlan:
            raise ValueError("COMPOSITION_TYPED_PLAN")
        presentation_for(score)
        from score_data_generator.notation.composable_expressions import check_source as check_expressions
        check_expressions(score)
    tempo_plan = score.musical.tempo_timeline
    if tempo_plan is not None:
        from .music_features import TempoTimelinePolicy, AnchoredTempoPolicy, AnchoredTempoPolicyV2, decode_tempo_policy
        if type(tempo_plan) not in {TempoTimelinePolicy, AnchoredTempoPolicy, AnchoredTempoPolicyV2}:
            raise ValueError("TEMPO_TIMELINE_TYPED_POLICY_REQUIRED")
        from .wire import json_value
        if type(tempo_plan) in {AnchoredTempoPolicy, AnchoredTempoPolicyV2} and decode_tempo_policy(json_value(tempo_plan)) != tempo_plan:
            raise ValueError('TEMPO_TIMELINE_TYPED_POLICY_REQUIRED')
    if tempo_plan is not None or score.musical.composition is not None and any(
            row.stage_id == "tempo_timeline" for row in score.musical.composition.resolved_music.stages):
        from score_data_generator.notation.tempo_timeline import validate_source as validate_tempo_timeline
        validate_tempo_timeline(score.as_mapping())
    from .notation import active_state
    parts = {p.part_id: p for p in score.parts}
    staves = {s.staff_id: s for s in score.staves}
    measures = {m.number: m for m in score.measures}
    ids = {e.event_id for e in score.events} | {n.note_id for e in score.events for n in e.notes}
    ids |= {c.control_id for c in score.time_controls} | {m.measure_id for m in score.measures}
    ids |= {r.relation_id for r in score.relations} | {s.state_id for s in score.state_timeline}
    ids |= set(parts) | set(staves) | {v.voice_id for v in score.voices} | {g.group_id for g in score.staff_groups}
    ids |= {c.control_id for c in score.notation_controls} | {g.group_id for g in score.grace_groups}
    ids |= {n.note_id for g in score.grace_groups for n in g.notes}
    ids |= {r.repeat_id for r in score.navigation.repeats} | {e.ending_id for e in score.navigation.endings}
    ids |= {m.mark_id for m in score.navigation.marks}
    from .structured_harmony import StructuredHarmony, StructuredHarmonyPlan, PlannedHarmonyPlan
    from score_data_generator.dataset.structured_harmony import validate_structured_source
    expected_plan = PlannedHarmonyPlan if score.musical.grammar_plan is not None else StructuredHarmonyPlan
    if score.musical.structured_harmony is not None and type(score.musical.structured_harmony) is not expected_plan:
        raise ValueError("STRUCTURED_HARMONY_TYPED_PLAN")
    validate_structured_source(score.as_mapping())
    for harmony in score.harmonies:
        anchor = harmony.anchor
        if type(harmony) not in {Harmony, StructuredHarmony} or harmony.harmony_id in ids or not harmony.harmony_id:
            raise ValueError("MUSICAL_HARMONY_SOURCE_ID")
        ids.add(harmony.harmony_id)
        measure = measures.get(anchor.measure_index)
        if (anchor.kind != "musical_time" or measure is None or anchor.staff_id not in staves
                or staves[anchor.staff_id].part_id != anchor.part_id or anchor.part_id not in parts
                or not 0 <= anchor.onset < measure.duration or not 0 < harmony.duration <= measure.duration - anchor.onset):
            raise ValueError("HARMONY_INTERVAL_OR_OWNER")
        if type(harmony) is StructuredHarmony:
            continue  # Exact extended fields/meaning checked by the portable source owner above.
        basic_symbol = harmony.quality in QUALITIES and harmony.root_alter in {-1, 0, 1}
        if not basic_symbol:
            from score_data_generator.notation.authority_boundaries import matches_section_harmony
            basic_symbol = matches_section_harmony(harmony, getattr(score.composition_strategy, 'harmonic_intervals', ()))
        if (harmony.root_step not in tuple("cdefgab") or type(harmony.root_alter) is not int or not basic_symbol
                or harmony.extension != (7 if harmony.quality.endswith("7") else None)
                or harmony.bass_step not in (None, *tuple("cdefgab")) or type(harmony.bass_alter) is not int or harmony.bass_alter not in {-1, 0, 1}
                or harmony.bass_step is None and harmony.bass_alter != 0 or type(harmony.display) is not bool
                or harmony.scope not in {"global", "part"} or harmony.spelling_policy != "concert_basic_latin_v1"):
            raise ValueError("UNSUPPORTED_HARMONY_COMBINATION")
    for control in score.time_controls:
        from .metronome import BEAT_GLYPHS, EXTENDED_BEAT_GLYPHS, DISPLAY_POLICY
        from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
        explicit = score.musical_notation is not None or grouped_meter_selected(
            getattr(score.musical.grammar_plan, "policy", None)) or hasattr(
                getattr(score.musical.grammar_plan, "policy", None), "part_rhythm_plan")
        explicit = explicit or score.ensemble_context is not None and control.control_id.startswith("ensemble_")
        reason = "UNSUPPORTED_MUSICAL_BEAT_CONTROL" if explicit else "UNSUPPORTED_R8_TIME_CONTROL"
        from .musical import AnchoredTempoControl, MetricTempoControl
        from score_data_generator.notation.tempo_timeline import CURVE_POLICY
        anchored = tempo_plan is not None and tempo_plan.policy_id in {CURVE_POLICY, 'anchored-tempo-curve-v2'}
        extended = tempo_plan is not None and tempo_plan.policy_id == 'anchored-tempo-curve-v2'
        metric = extended and any(r.control_id==control.control_id for r in tempo_plan.metric_relations)
        allowed_type = MetricTempoControl if extended and control.kind == "tempo" else AnchoredTempoControl if anchored and control.kind == 'tempo' else ScopedTimeControl
        if type(control) is not allowed_type:
            raise ValueError(reason)
        expected_legacy = control.metronome_bpm if (control.beat_unit, control.beat_dots) == (4, 0) else None
        if (type(control) is not allowed_type or control.scope not in {"global", "part"}
                or type(control.beat_unit) is not int or type(control.beat_dots) is not int
                or (control.beat_unit, control.beat_dots) not in (EXTENDED_BEAT_GLYPHS if extended else BEAT_GLYPHS if explicit else {(4, 0)})
                or control.display_policy != (DISPLAY_POLICY if explicit else "native_metrend_quarter_glyph_v1")
                or expected_legacy != control.metronome_quarter_bpm
                or control.metronome_bpm is not None and (control.kind != "tempo"
                    or type(control.metronome_bpm) is not int or not 40 <= control.metronome_bpm <= 200)):
            raise ValueError(reason)
    plan = score.phrase_plan
    if not isinstance(plan, PhrasePlan) or plan.grammar_version != "musical-role-phrase-v1":
        raise ValueError("MUSICAL_PHRASE_PLAN_REQUIRED")
    strategy = score.composition_strategy
    variable_material = (strategy is not None
        and strategy.selection.policy_id in ('instrumental-section-strategy-v1',))
    if variable_material:
        atoms = strategy.materials[0].atoms if strategy.materials else ()
        expected_motive = tuple(a.rank_offset for a in atoms if a.rank_offset is not None)
        valid_motive = (2 <= len(expected_motive) <= 16
            and all(type(n) is int for n in expected_motive)
            and plan.motive_degrees == expected_motive)
    else:
        valid_motive = (len(plan.motive_degrees) == 4 and plan.motive_degrees[0] == 0
            and all(type(n) is int and -2 <= n <= 2 for n in plan.motive_degrees))
    if (type(plan.component_seed) is not int or plan.component_seed != score.seed or not valid_motive
            or plan.ledger_policy != "consecutive_events_all_chord_notes_eligible_rest_or_tie_breaks_v1"):
        raise ValueError("INVALID_MUSICAL_PHRASE_COMPONENT")
    if not score.view_projection and set(plan.harmony_ids) != {h.harmony_id for h in score.harmonies}:
        raise ValueError("PHRASE_HARMONY_MEMBERSHIP")
    voices = {v.voice_id: v for v in score.voices}
    if len({v.voice_id for v in plan.voices}) != len(plan.voices) or not set(voices) <= {v.voice_id for v in plan.voices}:
        raise ValueError("PHRASE_VOICE_MEMBERSHIP")
    tied = {identity for r in score.relations if r.kind == "tie" for identity in r.event_ids}
    for phrase in plan.voices:
        if phrase.voice_id not in voices:
            if score.view_projection is not None:
                continue
            raise ValueError("PHRASE_VOICE_OWNER")
        events = sorted((e for e in score.events if e.voice_id == phrase.voice_id), key=lambda e: (e.measure_index, e.onset))
        first = next(e for e in events if e.notes)
        if (phrase.role != voices[phrase.voice_id].role or (phrase.entry_measure, phrase.entry_onset) != (first.measure_index, first.onset)
                or phrase.rhythm_transform not in {"original", "diminution"} or phrase.register_direction not in {"none", "lower", "upper"}
                or phrase.minimum_consecutive_ledger_events != (0 if phrase.register_direction == "none" else 4)):
            raise ValueError("PHRASE_ROLE_ENTRY_REGISTER_MISMATCH")
        actual_rests = tuple(e.measure_index for e in events if e.kind == "mrest")
        if actual_rests != phrase.rest_measures:
            raise ValueError("PHRASE_REST_DECLARATION_MISMATCH")
        reentries = tuple(n for n in measures if n > 1 and n - 1 in actual_rests and n not in actual_rests)
        if reentries != phrase.reentry_measures or phrase.motive_id != plan.motive_id:
            raise ValueError("PHRASE_REENTRY_OR_MOTIVE_MISMATCH")
        if phrase.minimum_consecutive_ledger_events:
            run = longest = 0
            for event in events:
                state = active_state(score, event.display_staff_id, event.measure_index, event.onset)
                eligible = event.notes and event.event_id not in tied and all(
                    ledger_eligible(n.written_pitch, state, phrase.register_direction) for n in event.notes)
                run = run + 1 if eligible else 0
                longest = max(longest, run)
            if longest < phrase.minimum_consecutive_ledger_events:
                raise ValueError("COMPOSITION_LEDGER_PHRASE_CONSTRAINT_UNSATISFIED")
