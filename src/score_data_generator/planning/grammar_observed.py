"""Grammar facts admitted only after all source-bound actual ink is present."""
from .breadth import semantic_breadth


def grammar_features(score):
    semantic = semantic_breadth(score)
    prefixes = ("mode:", "minor_policy:", "meter:", "meter_display:", "meter_group:", "key_fifths:", "rhythm:", "state:")
    features = {f for f in semantic["feature_keys"] if f.startswith(prefixes)}
    if any(r.kind == "tie" for r in score.relations):
        features.add("relation:tie")
    if getattr(score.musical.grammar_plan.policy, "state_context", None):
        features.add("state:pitched_context")
    features.add("music:grammar_plan")
    return features, semantic["tonal_witnesses"]


def tab_source_only_features(score, features):
    from score_data_generator.core.tablature import is_tab_view
    from score_data_generator.notation.rule_sampling import selected
    if not is_tab_view(score) or not selected(score.as_mapping().get('score_variation')):
        return set()
    return {f for f in features if f.startswith(('mode:', 'minor_policy:', 'key_fifths:',
        'meter:', 'meter_display:', 'meter_group:', 'state:'))}


def observe_grammar(score, pages, *, engraving=None):
    from score_data_generator.dataset.grammar_plan import validate_grammar_source
    source = score.as_mapping()
    validate_grammar_source(source)
    features, tonal = grammar_features(score)
    source_only = tab_source_only_features(score, features)
    features -= source_only
    objects = [o for p in pages for o in p["visual_truth"]["objects"]]
    actual = {e for o in objects for e in o.get("semantic_event_ids", ())}
    actual.update(e for p in pages for t in p["visual_truth"].get("printed_tokens", ())
        if t.get("source_alignment") == "PASSED" for e in t["source_event_ids"])
    pitched = {n["tone_id"] for p in pages for n in p["staff_truth"]["notehead_staff_alignment"]
        if n.get("pitch_geometry", {}).get("status") == "PASSED"}
    if source_only:
        pitched.update(n['tone_id'] for p in pages for n in p['staff_truth']['notehead_staff_alignment']
            if n.get('tablature_geometry', {}).get('status') == 'PASSED')
    represented = frozenset()
    if source.get('measure_repeats', {}).get('policy', {}).get('policy_id') == 'previous-measure-repeat-v2':
        from score_data_generator.dataset.measure_repeat_ink import validate_repeat_links
        from score_data_generator.notation.measure_repeats import represented_event_ids
        if engraving is None:
            raise ValueError('MEASURE_REPEAT_OBSERVATION_ENGRAVING_REQUIRED')
        # Suppressed heads are admitted only through independently verified
        # native repeat carriers and their complete original-event mapping.
        for page in pages:
            validate_repeat_links(source, page['visual_truth'], page['alignment'], engraving=engraving)
        represented = represented_event_ids(source, engraving)
    if source.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2':
        from score_data_generator.dataset.beat_repeat_ink import validate_beat_repeat_links
        from score_data_generator.notation.beat_repeats import represented_event_ids
        if engraving is None:
            raise ValueError('BEAT_REPEAT_OBSERVATION_ENGRAVING_REQUIRED')
        for page in pages:
            validate_beat_repeat_links(source, page['visual_truth'], page['alignment'], engraving=engraving)
        represented = represented | represented_event_ids(source, engraving)
    from score_data_generator.dataset.ensemble_display import validated_omitted_events
    omitted = validated_omitted_events(source, pages, engraving)
    if not set(e.event_id for e in score.events) <= actual | omitted or any(n.note_id not in pitched
            for e in score.events if e.event_id not in represented
            and getattr(e, "sound_kind", "pitched") == "pitched" for n in e.notes):
        features.clear()
    relations = {r["relation_id"] for p in pages for r in p["visual_truth"]["relations"] if r.get("fragments")}
    for relation in score.relations:
        if relation.kind in {"tie", "tuplet"} and relation.relation_id not in relations:
            features.discard("relation:" + relation.kind)
            if relation.kind == "tuplet":
                features.discard("rhythm:tuplet_" + "_".join(map(str, relation.ratio)))
    meter_observation = {}
    if "state_context" in source["grammar_plan"]["policy"] and not source_only:
        carriers = [s for p in pages for s in p["visual_truth"].get("notation_states", ())]
        required = []
        for staff in score.staves:
            states = sorted((s for s in score.state_timeline if s.staff_id == staff.staff_id),
                key=lambda s: (s.measure_index, s.onset))
            for before, after in zip(states, states[1:]):
                if (before.clef_shape, before.clef_line) != (after.clef_shape, after.clef_line):
                    required.append((after.state_id, staff.staff_id, "clef"))
                if before.key_fifths != after.key_fifths:
                    required.append((after.state_id, staff.staff_id, "keySig"))
        observed = {(r["state_id"], r["display_staff_id"], r["kind"]) for r in carriers
            if r.get("validation") == "PASSED" and not r.get("cautionary") and r.get("observed_glyphs")}
        ties = {r.relation_id for r in score.relations if r.kind == "tie"}
        complete = "music:grammar_plan" in features and set(required) <= observed and ties <= relations
        if not complete:
            features.discard("state:pitched_context")
        meter_observation["grammar_state_context"] = {
            "required_changed_carriers": [list(r) for r in required],
            "observed_changed_carriers": [list(r) for r in required if r in observed],
            "source_tie_ids": sorted(ties), "observed_tie_ids": sorted(ties & relations),
            "status": "PASSED" if complete else "FAILED"}
    if "meter_timeline" in (source.get("grammar_plan") or {}).get("policy", {}):
        from score_data_generator.dataset.contract import require
        from score_data_generator.dataset.meter_timeline_ink import validate_meter_timeline_links
        from score_data_generator.notation.document_context import page_measures
        document = page_measures(engraving, 1)
        if document is None or len({s['page_number'] for s in engraving['systems']}) == 1:
            require(len(pages) == 1, "METER_TIMELINE_OBSERVATION_PAGE_COUNT")
            report = validate_meter_timeline_links(source, pages[0]["visual_truth"], pages[0]["alignment"],
                engraving=engraving)
        else:
            expected_pages = sorted({s['page_number'] for s in engraving['systems']})
            require([p['visual_truth'].get('page_no') for p in pages] == expected_pages,
                "METER_TIMELINE_OBSERVATION_DOCUMENT_PAGE_COUNT")
            reports = [validate_meter_timeline_links(source, p['visual_truth'], p['alignment'], engraving=engraving)
                for p in pages]
            occurrences = [row for r in reports for row in r['occurrences']]
            source_numbers = reports[0]['source_destination_measure_indices']
            from fractions import Fraction
            positions=reports[0].get('source_destination_positions',
                [{'measure_index':n,'onset':{'numerator':0,'denominator':1}} for n in source_numbers])
            coordinate=lambda r: (r['display_staff_id'],r['measure_index'],Fraction(**r.get('onset',{'numerator':0,'denominator':1})))
            destinations = [coordinate(r) for r in occurrences if not r['cautionary']]
            courtesy = [coordinate(r) for r in occurrences if r['cautionary']]
            expected = [(s['staff_id'],r['measure_index'],Fraction(**r['onset']))
                for r in positions for s in source['staves']]
            if (source.get('view_projection') or {}).get('ensemble_display') is not None:
                from score_data_generator.notation.ensemble_display import system_topology
                visible = {n: set(system_topology(source, system['measure_numbers'])['staff_ids'])
                    for system in engraving['systems'] for n in system['measure_numbers']}
                # Each page has already checked the complete original state
                # timeline and the actual shared display surfaces. The document
                # join must retain that projection rather than demand hidden ink.
                expected = [(staff, n, q) for staff, n, q in expected if staff in visible[n]]
            require(destinations == expected
                and len(courtesy) == len(set(courtesy)), "METER_TIMELINE_OBSERVATION_DOCUMENT_DESTINATIONS")
            report = {**reports[0], 'destination_measure_indices': source_numbers,
                'occurrences': occurrences, 'courtesy_count': len(courtesy),
                'initial_occurrence_count': sum(n == 1 and not q for staff, n,q in destinations),
                'change_occurrence_count': sum(n != 1 or q!=0 for staff, n,q in destinations),
                'destination_occurrence_count': len(destinations), 'pages': reports,
                'scope': 'VALIDATED_COMPLETE_EXPLICIT_DOCUMENT'}
            report.pop('page_no'); report.pop('physical_measure_numbers')
        features.discard("state:bar_meter_timeline")
        if "music:grammar_plan" in features:
            features.add("state:bar_meter_timeline")
        meter_observation["grammar_meter_timeline"] = report
    if omitted:
        meter_observation['grammar_source_only_omitted_event_ids'] = sorted(omitted)
    return {"feature_keys": sorted(features), "grammar_tonal_witnesses": tonal,
        **({'grammar_source_only_state_targets': sorted(source_only),
            'grammar_state_print_status': 'SOURCE_ONLY_NOT_PRINTED'} if source_only else {}),
        "grammar_actual_event_ids": sorted(actual), "grammar_actual_relation_ids": sorted(relations),
        "grammar_basis": "planned_cells_and_tonal_spelling_with_source_bound_actual_notes_states_and_relations",
        **meter_observation}
