"""Actual per-view musical observations, with source/view membership intact."""
from collections import Counter
from dataclasses import asdict
from .grouped_observed import observe_grouped, _semantic
from score_data_generator.core.wire import json_value
from score_data_generator.core.harmony_display import is_displayed, display_for, displayed_text
from score_data_generator.core.metronome import glyphs_for


def musical_required_targets(score, original_targets, *, page_policy=None):
    """Projected requirements arise from selected owners, not family renaming."""
    from score_data_generator.notation.document_presentation import print_required_targets
    from score_data_generator.notation.expression_trajectory import required_targets
    original_targets = required_targets(score.as_mapping(), original_targets)
    if score.view_projection is None:
        return print_required_targets(original_targets,page_policy,score.time_controls)
    relevant = {"topology:staff_groups", "music:phrase_plan"}
    if (getattr(score.musical, 'beat_repeats', None) is not None
            and score.musical.beat_repeats.policy.policy_id == 'previous-beat-repeat-v2'
            and score.musical.beat_repeats.repeats):
        relevant.add('repeat:previous_beat')
    if any(e.kind == "mrest" for e in score.events):
        relevant.update(("rest:full_measure", "rest:planned_reentry"))
    if any(is_displayed(score, h) for h in score.harmonies):
        relevant.add("harmony:timed_symbols")
    relevant.update("time:" + c.kind for c in score.time_controls)
    if any(c.metronome_bpm is not None for c in score.time_controls):
        relevant.add("time:metronome_glyph")
    if any(v.role == "block_chord" for v in score.voices):
        relevant.add("texture:block_chord")
    if any(v.role == "broken_chord" for v in score.voices):
        relevant.add("texture:broken_chord_bass")
    selected = {v.voice_id for v in score.voices}
    relevant.update("register:" + p.register_direction for p in score.phrase_plan.voices
        if p.voice_id in selected and p.minimum_consecutive_ledger_events)
    relevant.update(t for t in original_targets if t.startswith("navigation:"))
    if score.musical.tablature is not None:
        part_ids = {p.part_id for p in score.parts}
        relevant.update("tablature_technique:" + t.kind for t in score.musical.tablature.techniques if t.part_id in part_ids)
        relevant.update("tablature_bend:" + t.kind for t in score.musical.tablature.bends if t.part_id in part_ids)
    if score.musical.grammar_plan is not None:
        from .grammar_observed import grammar_features, tab_source_only_features
        grammar = grammar_features(score)[0]
        relevant.update(grammar - tab_source_only_features(score, grammar))
    if score.musical_notation is not None and score.musical_notation.policy_id == "common-pitched-notation-v1":
        from score_data_generator.dataset.musical_notation import validate_notation_source
        facts = validate_notation_source(score.as_mapping())
        relevant.update(key for key, ids in facts["features"].items() if ids)
        relevant.update("joint:" + key for key, rows in facts["joints"].items() if rows)
    elif score.musical_notation is not None and any(p.instrument_id == "piano" for p in score.parts):
        relevant.update(score.musical_notation.targets)
        relevant.update("joint:" + key for key in score.musical_notation.joints)
    return print_required_targets(sorted(set(original_targets) & relevant),page_policy,score.time_controls)


def observe_musical(score, parent, pages_by_font, *, engravings=None):
    from score_data_generator.core.tablature import is_tab_view
    tab_view = is_tab_view(score)
    from score_data_generator.planning.allocator import requested_targets
    source_targets = requested_targets(parent)
    baseline_targets = sorted(set(source_targets) & set(_semantic(score)["feature_keys"]))
    baseline = observe_grouped(score, {**parent, "intent": {**parent["intent"], "targets": baseline_targets}}, pages_by_font)
    failures = list(baseline["register_failures"])
    selected_voices = {v.voice_id for v in score.voices}
    expected_harmonies = {h.harmony_id: json_value(asdict(h)) for h in score.harmonies if is_displayed(score, h)}
    for harmony in score.harmonies:
        overlay = display_for(score, harmony)
        if overlay is not None and harmony.harmony_id in expected_harmonies:
            expected_harmonies[harmony.harmony_id].update(display_spelling=json_value(overlay),
                displayed_text=displayed_text(score, harmony))
    expected_silence = {e.event_id for e in score.events if e.kind == "mrest"}
    source_navigation = {r.repeat_id for r in score.navigation.repeats} | {e.ending_id for e in score.navigation.endings} | {m.mark_id for m in score.navigation.marks}
    for font, pages in pages_by_font.items():
        observed = baseline["fonts"][font]
        features = set(observed["feature_keys"])
        from score_data_generator.notation.document_presentation import print_required_targets
        if print_required_targets(['time:metronome_glyph'],parent["intent"].get("page_layout"),score.time_controls)==[]:
            features.discard('time:metronome')
        objects = [o for p in pages for o in p["visual_truth"]["objects"]]
        event_ids = {e for o in objects for e in o.get("semantic_event_ids", ())}
        tokens = [t for p in pages for t in p["visual_truth"].get("printed_tokens", ())]
        silent_ids = {e for o in objects if o["class_key"] == "rest_1" for e in o["semantic_event_ids"]}
        silent_ids.update(e for t in tokens if t.get("source_alignment") == "PASSED" for e in t["source_event_ids"])
        if expected_silence and expected_silence <= silent_ids:
            features.add("rest:full_measure")
            planned = [p for p in score.phrase_plan.voices if p.voice_id in selected_voices and p.reentry_measures]
            if planned and (getattr(score.musical, "grammar_plan", None) is not None or all(
                    any(b == a + 1 for a, b in zip(p.rest_measures, p.rest_measures[1:])) for p in planned)):
                reentries = [e.event_id for e in score.events if any(p.voice_id == e.voice_id and e.measure_index in p.reentry_measures for p in planned)]
                if reentries and set(reentries) <= event_ids:
                    features.add("rest:planned_reentry")
        from score_data_generator.dataset.ensemble_display import validated_omitted_events
        omitted = validated_omitted_events(score.as_mapping(), pages,
            None if engravings is None else engravings[font])
        if omitted:
            observed['source_only_omitted_empty_staff_event_ids'] = sorted(omitted)
        if set(e.event_id for e in score.events) <= event_ids | silent_ids | omitted and not baseline["register_failures"]:
            features.add("music:phrase_plan")
        harmonic_rows = [h for p in pages for h in p["visual_truth"].get("harmonies", ())]
        counts = Counter(h["harmony_id"] for h in harmonic_rows)
        valid_harmony = {h["harmony_id"] for h in harmonic_rows if h["harmony_id"] in expected_harmonies
            and counts[h["harmony_id"]] == 1 and h.get("source_alignment") == "PASSED" and h.get("fragments")
            and all(h.get(k) == v for k, v in expected_harmonies[h["harmony_id"]].items())}
        if expected_harmonies and valid_harmony == set(expected_harmonies):
            features.add("harmony:timed_symbols")
        elif expected_harmonies:
            failures.append(font + ":harmony_source_time_actual_ink")
        controls = [c for p in pages for c in p["visual_truth"].get("time_controls", ())]
        source_controls = {c.control_id: c for c in score.time_controls if c.metronome_bpm is not None}
        glyph_ids = {c["control_id"] for c in controls if c["control_id"] in source_controls
            and c.get("metronome_glyph", {}).get("status") == "PASSED"
            and c["metronome_glyph"].get("codepoint") == glyphs_for(source_controls[c["control_id"]])[0]
            and [g.get("codepoint") for g in c["metronome_glyph"].get("dot_glyphs", ())]
                == list(glyphs_for(source_controls[c["control_id"]])[1:])}
        requested_glyph_ids = {c.control_id for c in score.time_controls if c.metronome_bpm is not None}
        from score_data_generator.notation.document_presentation import BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY,tempo_projection
        page_policy=parent['intent'].get('page_layout',{})
        if page_policy.get('tempo_presentation',{}).get('policy_id') in {BAR_TEMPO_POLICY,ANCHORED_TEMPO_POLICY}:
            requested_glyph_ids={c.control_id for c in score.time_controls if c.metronome_bpm is not None
                and tempo_projection(c,page_policy)['metronome_printed']}
        if requested_glyph_ids and requested_glyph_ids <= glyph_ids:
            features.add("time:metronome_glyph")
        pitched = {r["tone_id"] for p in pages for r in p["staff_truth"]["notehead_staff_alignment"]
            if r.get("tablature_geometry" if tab_view else "pitch_geometry", {}).get("status") == "PASSED"}
        for role, feature in (("block_chord", "texture:block_chord"), ("broken_chord", "texture:broken_chord_bass")):
            roles = {v.voice_id for v in score.voices if v.role == role}
            active = [e for e in score.events if e.voice_id in roles and e.notes]
            bass = [e for e in score.events if any(v.voice_id == e.voice_id and v.role == "bass" for v in score.voices) and e.notes]
            if (active and all(n.note_id in pitched for e in active for n in e.notes)
                    and (all(e.kind == "chord" and len(e.notes) >= 3 for e in active) if role == "block_chord"
                         else bass and all(e.kind == "note" for e in active) and all(n.note_id in pitched for e in bass for n in e.notes))):
                features.add(feature)
        relations = [r for p in pages for r in p["visual_truth"]["relations"]]
        nav_ids = {r["relation_id"] for r in relations if r.get("kind", "").startswith("navigation_")
            and r.get("source_endpoint_validation") == "PASSED" and r.get("actual_symbol_validation") == "PASSED" and r.get("fragments")}
        if source_navigation <= nav_ids:
            features.update("navigation:" + r["kind"].removeprefix("navigation_") for r in relations if r["relation_id"] in nav_ids)
        elif source_navigation:
            failures.append(font + ":navigation_actual_source_fragments")
        ledger = {} if tab_view else {r["tone_id"]: r for p in pages for r in p["staff_truth"]["ledger_alignment"]["note_links"]}
        checks = []
        tied = {e for r in score.relations if r.kind == "tie" for e in r.event_ids}
        for phrase in score.phrase_plan.voices:
            if phrase.voice_id not in selected_voices or not phrase.minimum_consecutive_ledger_events:
                continue
            events = sorted((e for e in score.events if e.voice_id == phrase.voice_id), key=lambda e: (e.measure_index, e.onset))
            run = longest = 0
            for event in events:
                qualified = event.notes and event.event_id not in tied and all(n.note_id in ledger and ledger[n.note_id]["status"] == "PASSED"
                    and ledger[n.note_id]["side"] == phrase.register_direction and ledger[n.note_id]["observed_ink_ids"] for n in event.notes)
                run = run + 1 if qualified else 0
                longest = max(longest, run)
            passed = longest >= phrase.minimum_consecutive_ledger_events
            checks.append({"voice_id": phrase.voice_id, "direction": phrase.register_direction, "longest_target_event_phrase": longest,
                "minimum_consecutive_events": phrase.minimum_consecutive_ledger_events, "status": "PASSED" if passed else "FAILED"})
            if passed:
                features.add("register:" + phrase.register_direction)
            else:
                failures.append(font + ":ledger_phrase:" + phrase.voice_id)
        observed.update(feature_keys=sorted(features), register_checks=checks, actual_harmony_ids=sorted(valid_harmony),
            actual_multi_rest_token_ids=sorted(t["token_id"] for t in tokens), actual_navigation_ids=sorted(nav_ids))
        if score.musical_notation is not None:
            from .notation_observed import observe_notation
            notation = observe_notation(score.as_mapping(), pages)
            features.update(notation.pop("feature_keys"))
            observed.update(notation, feature_keys=sorted(features))
        if score.musical.grammar_plan is not None:
            from .grammar_observed import observe_grammar
            layout = None if engravings is None else engravings[font]
            if layout is not None and type(layout) is not dict:
                layout = layout.as_mapping()
            grammar = observe_grammar(score, pages, engraving=layout)
            features.update(grammar.pop("feature_keys"))
            observed.update(grammar, feature_keys=sorted(features))
        from score_data_generator.notation.accompaniment_patterns import POLICIES
        if score.musical.polyphony is not None and score.musical.polyphony.policy.policy_id in POLICIES:
            from .accompaniment_observed import observe_accompaniment
            accompaniment = observe_accompaniment(score.as_mapping(), pages)
            features.update(accompaniment.pop('feature_keys'))
            observed.update(accompaniment, feature_keys=sorted(features))
        if score.musical.instrumentation is not None:
            groups = [g for p in pages for g in p["visual_truth"].get("staff_groups", ())]
            if groups and all(g.get("source_alignment") == "PASSED" for g in groups):
                features.update("instrument:" + p.instrument_id for p in score.parts)
                features.add("instrumentation:" + score.musical.instrumentation.preset)
                observed["instrumentation_witnesses"] = [{"part_id": p.part_id, "instrument_id": p.instrument_id,
                    "transposition_semitones": p.transposition_semitones, "transposition_diatonic": p.transposition_diatonic,
                    "staff_ids": [s.staff_id for s in score.staves if s.part_id == p.part_id],
                    "actual_source_group_ids": [g["group_id"] for g in groups if any(s.staff_id in g.get("descendant_staff_ids", ())
                        for s in score.staves if s.part_id == p.part_id)]} for p in score.parts]
        if score.musical.tablature is not None and score.musical.tablature.view_kind == "tablature":
            frets = [o for o in objects if o["class_key"] == "tablature_fret"]
            expected = {n.note_id for e in score.events for n in e.notes}
            if {n for o in frets for n in o["tone_ids"]} == expected:
                features.add("tablature:modern_" + str(score.staves[0].line_count) + "_string")
                observed["tablature_witnesses"] = [{"page_id": o["page_id"], "event_ids": o["semantic_event_ids"],
                    "note_ids": o["tone_ids"], "visual_id": o["visual_id"], "geometry": o["geometry"]} for o in frets]
            diagrams = [o for o in objects if o["class_key"] == "tablature_chord_diagram"]
            if diagrams:
                features.add("tablature:chord_diagram")
                observed["tablature_diagram_witnesses"] = [{"page_id": o["page_id"], "visual_id": o["visual_id"],
                    "event_ids": o["semantic_event_ids"], "geometry": o["geometry"]} for o in diagrams]
        if score.musical.tablature is not None and score.musical.tablature.techniques:
            selected_parts = {p.part_id for p in score.parts}
            declared = {t.technique_id: t for t in score.musical.tablature.techniques if t.part_id in selected_parts}
            actual = [t for p in pages for t in p["visual_truth"].get("tablature", {}).get("techniques", ())]
            if {t["technique_id"] for t in actual} == set(declared) and all(t.get("source_endpoint_validation") == "PASSED" for t in actual):
                features.update("tablature_technique:" + t.kind for t in declared.values())
                observed["tablature_technique_witnesses"] = [{k: t[k] for k in
                    ("technique_id", "kind", "part_id", "note_ids", "event_ids", "string_number", "frets", "visual_id", "region_id", "actual_label", "display_policy")} for t in actual]
            else:
                failures.append(font + ":tablature_technique_actual_membership")
        if score.musical.tablature is not None and score.musical.tablature.bends:
            declared = {b.bend_id for b in score.musical.tablature.bends if b.part_id in {p.part_id for p in score.parts}}
            actual = [b for p in pages for b in p["visual_truth"].get("tablature", {}).get("bends", ())]
            if len(actual) == len(declared) and {b["bend_id"] for b in actual} == declared:
                features.update("tablature_bend:"+b["kind"] for b in actual)
                observed["tablature_bend_witnesses"] = [{k:b[k] for k in ("bend_id", "kind", "part_id", "note_id", "event_id", "amount_semitones", "actual_label")} for b in actual]
            else:
                failures.append(font+":tablature_bend_actual_membership")
        observed["feature_keys"] = sorted(features)
    accepted = set.intersection(*(set(f["feature_keys"]) for f in baseline["fonts"].values()))
    requested = musical_required_targets(score, source_targets,page_policy=parent["intent"].get("page_layout"))
    missing = sorted(set(requested) - accepted)
    baseline.update(schema_version="omr_notation_breadth_core_v6", requested_targets=requested,
        accepted_feature_keys=sorted(accepted), missing_targets=missing, register_failures=failures,
        status="PASSED" if not missing and not failures else "FAILED",
        basis="typed_phrase_harmony_view_and_actual_source_time_glyph_ledger_navigation_alignment")
    baseline["semantic"].update(harmony_count=len(score.harmonies), phrase_plan=json_value(asdict(score.phrase_plan)))
    from score_data_generator.notation.document_presentation import print_required_targets
    print_targets=print_required_targets(source_targets,parent["intent"].get("page_layout"),score.time_controls)
    source_only=sorted(set(source_targets)-set(print_targets))
    if source_only:
        baseline.update(source_requested_targets=sorted(source_targets),source_only_targets=source_only,
            source_only_target_state="SOURCE_ONLY_NOT_PRINTED")
    return baseline
