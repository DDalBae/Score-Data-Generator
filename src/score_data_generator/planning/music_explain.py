"""Explain the validated public request through the actual selection owners."""
from copy import deepcopy
from score_data_generator.contracts import canonical_sha256


def _concrete_axes(parent):
    """Read each existing intent's actual axes without inventing absent keys."""
    intent = parent["intent"]
    result = {key: intent[key] for key in ("measure_count", "page_count", "part_count",
        "meter_count", "meter_unit", "concert_fifths") if key in intent}
    result.setdefault("page_count", parent["page_count"])
    meter = intent.get("meter")
    if type(meter) is dict:
        result.update(meter_count=meter["count"], meter_unit=meter["unit"])
    key = intent.get("key")
    if type(key) is dict:
        result["concert_fifths"] = key["concert_fifths"]
    return result


def _selection(component, value, *, path, parent, origin, default_owner=None):
    """Keep raw choice origin distinct from its propagation to a parent."""
    row = {"component": component, "request_path": path, "selection": origin,
        "selected": value, "provenance": {
            "origin": origin,
            "source_request_path": path if origin == "explicit" else None,
            "default_owner": default_owner if origin == "default" else None,
            "inheritance": {
                "state": "inherited" if value is not None else "absent",
                "from_path": path if origin == "explicit" else None,
                "from_owner": default_owner if origin == "default" else None,
                "to_parent_index": parent["score_index"],
                "to_score_id": parent["score_id"],
            }}}
    return row


def explain_request(raw):
    # The same positive public boundary serves explicit and omitted selection.
    # Unknown policies reach its ordinary validator, never a historical list.
    if type(raw) is dict and ('policy_id' in raw or
            not {'families', 'schema_version', 'temporal_domain'} & raw.keys()):
        from .automatic_music import resolve_request
        try:
            resolved=resolve_request(raw)
            explained=explain_request(resolved.request)
            return {**explained,'automatic_selection':resolved.as_mapping(),
                'presentation_selection':'PENDING_QUALIFIED_SOURCE_SAMPLER',
                'native_invocations':0,'product_qualification':'NOT_RUN'}
        except (ValueError, TypeError, KeyError) as exc:
            return {'status':'REJECTED','reason':str(exc),'native_invocations':0}
    if type(raw) is dict and 'temporal_domain' in raw:
        from score_data_generator.notation.local_time import explain
        return explain(raw)
    from .generation_request import GenerationRequest
    from .generation_plan import resolve_request_parents
    from score_data_generator.notation.music_features import resolved_music, resolve_presentation
    digest = canonical_sha256(raw)
    try:
        request = GenerationRequest.from_mapping(raw)
        parents = resolve_request_parents(request)
    except (ValueError, TypeError, KeyError) as exc:
        context = deepcopy(getattr(exc, "request_context", {
            "request_path": None, "path_precision": "UNVERIFIED",
            "owner": None, "dependencies": []}))
        return {"raw_request_sha256": digest, "status": "REJECTED", "reason": str(exc),
            "exception_type": type(exc).__name__, **context,
            "reason_kind": ("EXPLICIT_AUTHORITY_CONFLICT" if any(token in str(exc)
                for token in ('AUTHORITY_CONFLICT', 'SINGLE_AUTHORITY', 'DUPLICATE_AUTHORITY'))
                else "UNSUPPORTED_SELECTION" if 'UNSUPPORTED' in str(exc) else "INVALID_SELECTION"),
            "required_validation": "NOT_RUN", "native_invocations": 0}
    reports = []
    for p in parents:
        intent = p["intent"]
        family_index, raw_family = next((index, g) for index, g in enumerate(raw["families"])
            if g["family"] == p["family"])
        raw_music = raw_family.get("music", {})
        base_path = f"families[{family_index}].music"
        selections = []
        from score_data_generator.notation.selection_law import mode_for, REVISION as SELECTION_REVISION
        selection_mode = mode_for(intent.get('composition_strategy') or intent.get('score_variation'))
        from score_data_generator.notation.tonal_grammar import selected as tonal_selected
        if tonal_selected(intent.get('score_variation')):
            row=_selection('score_variation',intent['score_variation'],path=base_path+'.score_variation',
                parent=p,origin='explicit')
            row['semantic_dependencies']=['notation.tonal_grammar','composition.tonal_melody',
                'composition.constrained_voicing','dataset.tonal_grammar']
            row['compiled_harmonic_intervals']=len(intent.get('harmony',{}).get('events',[]))
            row['explicit_harmony']='PRESERVED_IF_COMPATIBLE_ELSE_REJECTED_BEFORE_EVENTS'
            row['source_and_native_qualification']='NOT_RUN_BY_SUPPORT'
            from score_data_generator.notation.advanced_tonality import selected as advanced_selected,options
            if advanced_selected(intent.get('score_variation')):
                row['semantic_dependencies']+=['notation.advanced_tonality','dataset.advanced_tonality']
                row['advanced_harmony']=options(intent['score_variation'])
                row['style']=intent['score_variation']['sampling']['music_style']
                row['tonal_value_authority']='grammar.key_changes; production targets reference actual timed harmonies'
                row['strict_voice_scope']='Logical S/A/T/B piano reduction; actual finite joint graph, not human vocal qualification'
                row['finite_feasibility']='EMPTY_DOMAIN_OR_EXACT_SEARCH_BOUND_REJECTS_WITHOUT_FALLBACK'
            from score_data_generator.notation.music_development import selected as development_selected
            if development_selected(intent.get('score_variation')):
                row['semantic_dependencies']+=['notation.music_development','dataset.music_development']
                row['development']='Pre-event whole-piece purposes and ordered material; harmonic adaptation, not literal pitch copying or measured human tension'
                from score_data_generator.notation.music_development import sentence_selected, SENTENCE_ALGORITHM
                if sentence_selected(intent['score_variation']):
                    row['sentence_plan'] = {
                        'algorithm': SENTENCE_ALGORITHM,
                        'scope': 'Pre-event phrase activity, material addresses and exact rhythm transformations',
                        'authority': 'notation.music_development',
                        'explicit_obligations': 'Preserve tied/held/cadence and selected structural carriers',
                        'verification': 'ACTUAL_SOURCE_AND_NATIVE_REQUIRED_NOT_RUN_BY_SUPPORT'}
            selections.append(row)
        if intent.get('instrumentation', {}).get('range_profile') is not None:
            row = _selection('instrumentation', intent['instrumentation'],
                path=base_path+'.instrumentation', parent=p, origin='explicit')
            row['range_authority'] = 'Selected project instrument profile intersected with explicit numeric ranges'
            row['range_claim'] = 'BOUNDED_PROJECT_PROFILE_NOT_UNIVERSAL_PHYSICAL_COMPASS'
            row['role_order'] = intent.get('voicing', {}).get('arrangement_order', 'strict_register')
            selections.append(row)
        for name in ("composition", "harmony", "grammar", "polyphony", "page_layout"):
            value = intent.get(name)
            origin = "explicit" if name in raw_music else "default" if value is not None else "absent"
            selections.append(_selection(name, value, path=base_path + "." + name,
                parent=p, origin=origin,
                default_owner="planning.generation_request.GenerationRequest._from_mapping"))
        if "composition" in intent:
            from score_data_generator.notation.meter_timeline import selected as grouped_meter
            grouped = grouped_meter(intent)
            selections.append(_selection("piano_layout", intent.get("piano_layout"),
                path=base_path + ".piano_layout", parent=p,
                origin="explicit" if "piano_layout" in raw_music else "absent"))
            selections.append(_selection('harmony_response', intent.get('harmony_response'),
                path=base_path + '.harmony_response', parent=p,
                origin='explicit' if 'harmony_response' in raw_music else 'absent'))
            if 'harmony_bass' in intent:
                selections.append(_selection('harmony_bass',intent['harmony_bass'],
                    path=base_path+'.harmony_bass',parent=p,origin='explicit'))
            if 'voicing' in intent:
                selections.append(_selection('voicing', intent['voicing'],
                    path=base_path+'.voicing', parent=p, origin='explicit'))
            if "pitch_motion" in intent:
                selections.append(_selection("pitch_motion", intent["pitch_motion"],
                    path=base_path + ".pitch_motion", parent=p,
                    origin="compiled_from_phrase_distribution" if "phrase_distribution" in intent else "explicit"))
            if "phrase_distribution" in intent:
                selections.append(_selection("phrase_distribution", intent["phrase_distribution"],
                    path=base_path + ".phrase_distribution", parent=p, origin="explicit"))
            if "tonal_context" in intent.get("grammar", {}):
                selections.append(_selection("tonal_context", intent["grammar"]["tonal_context"],
                    path=base_path + ".grammar.tonal_context", parent=p, origin="explicit"))
            if "tempo_timeline" in intent:
                selections.append(_selection("tempo_timeline", intent["tempo_timeline"],
                    path=base_path + ".tempo_timeline", parent=p, origin="explicit"))
            if 'notation' in intent:
                selections.append(_selection('notation',intent['notation'],
                    path=base_path+'.notation',parent=p,origin='explicit'))
            if 'piano_hand_plan' in intent:
                selections.append(_selection('piano_hand_plan', intent['piano_hand_plan'],
                    path=base_path+'.piano_hand_plan', parent=p, origin='explicit'))
            if 'fingering_plan' in intent:
                selections.append(_selection('fingering_plan', intent['fingering_plan'],
                    path=base_path+'.fingering_plan', parent=p, origin='explicit'))
            if 'ossia_plan' in intent:
                selections.append(_selection('ossia_plan', intent['ossia_plan'],
                    path=base_path+'.ossia_plan', parent=p, origin='explicit'))
            stage_rows = resolved_music(intent, p["family"])["stages"]
            owner_stages = {"composition": [r for r in stage_rows if r["stage_id"] == "frame"],
                "instrumentation": [r for r in stage_rows
                    if {"selected_instrument_domains", "instrument_resources"}.intersection(r["produces"])],
                "harmony": [r for r in stage_rows if r["stage_id"] == "harmony"],
                "grammar": [r for r in stage_rows if r["stage_id"] in {"rhythm", "continuity", "tonal_context", "tie_obligations", "section_form"}],
                "polyphony": [r for r in stage_rows if r["stage_id"] == "accompaniment"],
                "piano_layout": [r for r in stage_rows if r["stage_id"] == "hand_allocation"],
                'harmony_response': [r for r in stage_rows if r['stage_id'] == 'harmony_response'],
                "page_layout": [{"stage_id": "presentation", "owner": "rendering.text_lane_layout",
                    "algorithm": resolve_presentation(intent)["policy_id"], "requires": ["events", "actual_native_carriers"],
                    "produces": ["actual_final_geometry"]}]}
            if 'harmony_bass' in intent:
                owner_stages['harmony_bass']=[r for r in stage_rows if r['stage_id']=='harmony_bass']
            if 'voicing' in intent:
                owner_stages['voicing']=[r for r in stage_rows if r['stage_id']=='voicing']
            if tonal_selected(intent.get('score_variation')):
                owner_stages['score_variation']=[r for r in stage_rows if r['stage_id']=='score_variation']
            if "pitch_motion" in intent:
                owner_stages["pitch_motion"] = [r for r in stage_rows if r["stage_id"] == "pitch_motion"]
            if "phrase_distribution" in intent:
                owner_stages["phrase_distribution"] = [r for r in stage_rows if r["stage_id"] == "phrase_distribution"]
            if "tonal_context" in intent.get("grammar", {}):
                owner_stages["tonal_context"] = [r for r in stage_rows if r["stage_id"] == "tonal_context"]
            if "tempo_timeline" in intent:
                owner_stages["tempo_timeline"] = [r for r in stage_rows if r["stage_id"] == "tempo_timeline"]
            if 'notation' in intent:
                owner_stages['notation']=[r for r in stage_rows if r['stage_id']=='expressions']
            if 'piano_hand_plan' in intent:
                owner_stages['piano_hand_plan']=[r for r in stage_rows if r['stage_id']=='piano_hand_plan']
            if 'fingering_plan' in intent:
                owner_stages['fingering_plan']=[r for r in stage_rows if r['stage_id']=='fingering_plan']
            if 'ossia_plan' in intent:
                owner_stages['ossia_plan']=[r for r in stage_rows if r['stage_id']=='ossia']
            for row in selections:
                row["handlers"] = owner_stages[row["component"]]
                row["dependencies"] = [{"owner": stage["owner"], "requires": stage["requires"],
                    "produces": stage["produces"]} for stage in row["handlers"]]
                row["required_validation"] = "NOT_RUN" if row["selected"] is not None else "NOT_APPLICABLE_ABSENT"
                if row['component'] == 'ossia_plan':
                    row.update(value_authority='explicit alternative events and exact host interval',
                        default_performance='BODY_ONLY',alternative_performance='REPLACES_EXACT_INTERVAL',
                        cue_performance='REFERENCE_ADDS_NO_ATTACK',
                        required_validation_scope=['exact_body_and_alternative_owners',
                            'source_codec_MEI_and_boundary_mapping','actual_partial_small_staff_scale_and_context',
                            'native_system_page_fragments','hidden_carrier_zero','child_surfaces_and_masks',
                            'independent_package_reader','actual_selected_MIDI'],
                        internal_notation_state_change='UNSUPPORTED_FAIL_CLOSED',
                        unobserved_combination='REQUIRES_ACTUAL_QUALIFICATION')
                if row['component'] == 'piano_hand_plan':
                    row.update(value_authority='explicit voice defaults then unique exact leaf overrides',
                        inferred_from_staff_register_or_stem=False,
                        unselected_hand='UNASSIGNED', tie_handoff='UNSUPPORTED',
                        required_validation_scope=['exact_leaf_target_resolution', 'whole_tie_chain_hand',
                            'unchanged_original_music_and_IDs', 'native_text_and_source_bound_range_fragments',
                            'actual_final_clearance_and_child_transport', 'independent_moved_reader'],
                        human_playability='NOT_COMPUTED')
                if row['component'] == 'fingering_plan':
                    row.update(value_authority='exact note leaf and explicit piano_hand_plan',
                        hand_inferred_from_staff=False, music_rng_consumed=False,
                        declared_and_auto='distinct provenance; no fallback',
                        auto_bounds={'keys': [2, 5], 'width_semitones': 12, 'candidates': 10},
                        hold_interval='[start,end); release before attack; whole tie chain',
                        seed_scope='equivalent legal maps after explicit locks',
                        unknown_concurrent_hand='partial coverage or complete request rejection',
                        required_validation_scope=['exact_hand_leaf_digit_binding',
                            'carry_in_and_partial_tie_holds', 'independent_candidate_enumeration',
                            'actual_digit_and_subset_geometry', 'child_transport', 'independent_moved_reader'],
                        human_playability='NOT_COMPUTED')
                if row['component'] == 'voicing':
                    row['required_validation_scope'] = ['selected_spelled_degrees', 'close_precursor_exact_drop2',
                        'all_actual_sustain_bass_order', 'independent_source_and_moved_reader']
                    row['whole_excerpt_pitch_visit_bound'] = 32768
                    if intent['voicing']['policy_id']=='constrained-spelled-voicing-v2':
                        row.pop('whole_excerpt_pitch_visit_bound')
                        row['finite_graph_bounds']={'layers':1024,'states_per_layer':64,
                            'total_states':65536,'transition_checks':8388608,'note_leaves':8192}
                        row['required_validation_scope']=['explicit_degree_occurrences_and_lane_identity',
                            'exact_close_open_drop2', ('complete_finite_graph_global_optimum' if selection_mode is None
                                else 'exact_completion_mass_and_addressed_sampled_path'),
                            'all_sustain_order_and_last_pitch_reentry', 'anchored_passing_time_spelling',
                            'independent_source_and_moved_reader']
                        row['value_authority']='explicit slots and original structured harmony timeline'
                        from score_data_generator.notation.role_motion import ALGORITHM as ROLE_ALGORITHM
                        if intent['voicing']['algorithm']==ROLE_ALGORITHM:
                            from score_data_generator.notation.musical_variety import GRAPH_LIMITS
                            row['finite_graph_bounds'].update(zip(
                                ('layers','states_per_layer','total_states','transition_checks'),GRAPH_LIMITS))
                            row['required_validation_scope'] += ['whole_voice_role_history',
                                ('exact_future_domain_and_history_dominance' if selection_mode is None
                                    else 'all_feasible_prefix_mass_and_exact_future_state')]
                        if selection_mode is not None:
                            row['global_optimum'] = 'NOT_CLAIMED'
                    row['strict_playability'] = 'NOT_COMPUTED'
                if row["component"] == "tempo_timeline":
                    row["value_authority"] = base_path + ".time_controls"
                    row["required_validation_scope"] = ["two_ordered_global_bar_start_controls",
                        "exact_fraction_seconds_and_boundary_attacks", "actual_system_start_anchor",
                        "common_source_control_ownership", "independent_moved_reader"]
                    if intent['tempo_timeline']['policy_id']=='bar-boundary-tempo-v2':
                        row['required_validation_scope']=['two_or_three_ordered_global_bar_start_controls',
                            'exact_fraction_seconds_and_boundary_attacks','actual_bar_or_system_start_anchor',
                            'per_control_content_projection','same_system_tempo_clearance',
                            'common_source_control_ownership','independent_moved_reader']
                    if intent['tempo_timeline']['policy_id']=='anchored-tempo-curve-v1':
                        row['value_authority'] = base_path + '.time_controls[].control_id/bpm/beat_unit/beat_dots'
                        row['time_law'] = 'source-curve-linear-quarter-period-v1'
                        row['bpm_linear_interpolation'] = False
                        row['point_limit'] = 8; row['ramp_limit'] = 2
                        row['onset_denominator_limit'] = 96
                        row['required_validation_scope'] = ['exact_global_control_ID_and_fraction_onset',
                            'endpoint_reference_only_ramps', 'prior_control_a_tempo_rate',
                            'exact_quarter_period_integral_and_event_endpoints', 'accepted_principal_music_lineage',
                            'actual_native_time_anchor', 'cross_system_page_curve_fragments',
                            'silence_compression_preserves_instruction', 'independent_moved_reader']
                    if intent['tempo_timeline']['policy_id']=='anchored-tempo-curve-v2':
                        row.update(value_authority=base_path+'.time_controls',point_limit=32,ramp_limit=8,
                            onset_denominator_limit=2**20,time_laws=['linear_quarter_period','smoothstep_quarter_period','linear_quarter_bpm'],
                            metric_relation_limit=4,hold_limit=4,
                            required_validation_scope=['original_event_leaf_relation_IDs_unchanged','independent_fraction_and_decimal_integrals',
                                'actual_metric_equality_glyphs_and_native_fraction_anchor','explicit_ending_leaf_holds',
                                'fresh_SMFT1_file_and_timing_JSON_parse','independent_moved_reader'],
                            performance_preview='tempo/note timing preview; performed time grid, fixed velocity80; no audio/expression playback')
                    row["audio_native_MIDI_performance"] = "NOT_COMPUTED"
                if row['component']=='notation':
                    row['allocation']=('explicit_role_measure_attack_occurrences'
                        if 'expression_plan' in intent['notation'] else
                        'one_requested_point_per_distinct_existing_pitched_event')
                    if 'expression_plan' in intent['notation']:
                        row['value_authority']=base_path+'.notation.expression_plan'
                        row['required_validation_scope']=['actual_existing_pitched_attack_owners',
                            'repeated_points_and_kind_conflicts','bounded_same_voice_hairpin_endpoints',
                            'actual_native_fragment_continuity','independent_clean_child_transport']
                    row['event_times_and_pitches']='PRESERVED_SOURCE_OBLIGATION'
                    row['performance_loudness_MIDI']='NOT_COMPUTED'
                if row["component"] == "piano_layout" and row["selected"] is not None:
                    window = row['selected'].get('register_window')
                    row['register_window'] = {'selection': 'explicit' if window is not None else 'absent',
                        'policy': window, 'chosen_centers': 'NOT_RUN',
                        'canonical_delta_order': [d for d in [0, 1, -1, 2, -2, 3, -3, 4, -4]
                            if window is not None and abs(d) <= window['max_center_shift_semitones']],
                        'target_policy': ('legacy_strict' if window['max_center_shift_semitones'] == 0 else
                            'realized_center') if window is not None else 'EXISTING_STRICT',
                        'whole_excerpt_pitch_visit_bound': 32768}
                    row["required_validation_scope"] = ["actual_A1_cells_and_extension_degrees",
                        "degree_filter_before_retained12", "exact_all_sustain_hand_constraints",
                        "actual_semantic_display_staff", "independent_candidate_reconstruction"]
                    row["selection_dependencies"] = [
                        {"request_path": base_path + ".grammar.continuity", "policy_id": (
                            "role-aware-phrase-continuity-v3" if grouped else "role-aware-phrase-continuity-v1"),
                            "register_radius": 12, "phrase_measures": [2, 4]},
                        {"request_path": base_path + ".polyphony", "policy_id": (
                            "grouped-piano-accompaniment-v1" if grouped else "piano-accompaniment-patterns-v1")}]
                if row['component']=='harmony_bass':
                    row['required_validation_scope']=['per_recipe_surviving_degree','actual_diatonic_spelling',
                        'actual_bass_notes_and_NC_silence','source_identity_and_parent_authority',
                        'actual_MEI_provider_and_MIDI_intervals','independent_moved_reader']
                if row['component'] == 'harmony_response' and row['selected'] is not None:
                    row['required_validation_scope'] = ['actual_NC_rest_coverage', 'melody_preserved',
                        'no_sustained_bass_or_accompaniment_across_NC', 'chord_reentry',
                        'actual_MEI_rest_and_native_MIDI_intervals', 'independent_moved_reader']
            presentation = resolve_presentation(intent)
            continuity = intent.get("grammar", {}).get("continuity")
            raw_grammar = raw_music.get("grammar", {})
            continuity_origin = ("explicit" if "continuity" in raw_grammar else
                "default" if continuity is not None else "absent")
            continuity_row = _selection("grammar.continuity", continuity,
                path=base_path + ".grammar.continuity", parent=p, origin=continuity_origin,
                default_owner="planning.grammar_request.normalize_grammar")
            continuity_row.update(
                handlers=[r for r in stage_rows if r["stage_id"] == "continuity"],
                required_validation="NOT_RUN" if continuity is not None else "NOT_APPLICABLE_ABSENT")
            continuity_row["dependencies"] = [{"owner": r["owner"], "requires": r["requires"],
                "produces": r["produces"]} for r in continuity_row["handlers"]]
            display_row = _selection("harmony.display", presentation["harmony_display"],
                path=base_path + ".harmony.display", parent=p,
                origin=presentation["harmony_display_selection"],
                default_owner="planning.musical_request.musical_music")
            display_row.update(owner="notation.music_features.resolve_presentation",
                required_validation="NOT_RUN")
            presentation_row = _selection("presentation", presentation["policy_id"],
                path=base_path + ".page_layout.text_lanes", parent=p,
                origin=presentation["selection"],
                default_owner="notation.music_features.resolve_presentation")
            presentation_row.update(owner="rendering.text_lane_layout", required_validation="NOT_RUN")
            compact_row = presentation["policy_id"] == "compact-tempo-harmony-v2"
            presentation_row.update(
                behavior=("actual_staff_obstacle_row_placement" if compact_row
                    else "tempo_order_and_collision_protection"),
                row_placement_status=("NOT_APPLICABLE_NO_DISPLAYED_HARMONY"
                    if not presentation["harmony_display"] else
                    "SELECTED_REQUIRES_FINAL_SVG_VALIDATION" if compact_row else
                    "LEGACY_NO_ROW_COMPACTION"),
                geometry_basis="actual_final_SVG_staff_spaces_and_obstacle_envelopes",
                recommendation={"policy_id": "compact-tempo-harmony-v2",
                    "state": "NOT_APPLIED", "scope": "new_generation_requests",
                    "patch": [{"op": "add",
                        "path": f"/families/{family_index}/music/page_layout/text_lanes",
                        "value": {"policy_id": "compact-tempo-harmony-v2"}}]})
            selections.extend([continuity_row, display_row, presentation_row])
            if grouped:
                for component, value, path, owner in (
                        ("grammar.meter_timeline", intent["grammar"]["meter_timeline"],
                            ".grammar.meter_timeline", "notation.meter_timeline"),
                        ("grammar.beat_groups", intent["grammar"]["beat_groups"],
                            ".grammar.beat_groups", "notation.meter_timeline"),
                        ("time_controls", intent.get("time_controls"), ".time_controls", "composition.musical")):
                    item = _selection(component, value, path=base_path + path,
                        parent=p, origin="explicit")
                    item.update(owner=owner, required_validation="NOT_RUN",
                        handlers=[r for r in stage_rows if r["stage_id"] == "meter"],
                        dependencies=[{"owner": "notation.meter_timeline", "requires": ["frame"],
                            "produces": ["exact_metric_context", "ordered_group_boundaries"]}])
                    if (component=='time_controls' and
                            intent.get('tempo_timeline',{}).get('policy_id') in
                            {'bar-boundary-tempo-v2','anchored-tempo-curve-v1','anchored-tempo-curve-v2'}):
                        item['handlers']=[r for r in stage_rows if r['stage_id']=='tempo_timeline']
                        item['dependencies']=[{k:r[k] for k in ('owner','requires','produces')}
                            for r in item['handlers']]
                    selections.append(item)
        if intent.get('pattern_policy',{}).get('policy_id')=='phrase-aware-drum-grooves-v1':
            for component,value,path,owner in (
                    ('percussion',intent['pattern_policy'],'.percussion','notation.percussion_groove'),
                    ('measure_repeats',intent.get('measure_repeats'),'.measure_repeats','core.measure_repeats'),
                    ('time_controls',intent['time_controls'],'.time_controls','composition.musical.make_time_controls')):
                row=_selection(component,value,path=base_path+path,parent=p,origin='explicit')
                row.update(owner=owner,required_validation='NOT_RUN',dependencies=[
                    'exact_two_voice_source_partition','complete_part_repeat_equivalence','outside_fill_grace',
                    'actual_single_staff_token','source_time_and_actual_beat_glyph','independent_reader'])
                selections.append(row)
        entry = {"score_id": p["score_id"], "family": p["family"], "density": p["complexity"],
            "concrete_axes": _concrete_axes(p),
            "selections": selections, "required_validation": "NOT_RUN"}
        if selection_mode is not None:
            from score_data_generator.notation.path_sampling import SAMPLING_UNIT
            from score_data_generator.notation.guitar_realization import selected_goal
            material_selection = 'composition_strategy' in intent
            guitar_selection = selected_goal(intent.get('tablature', {}).get('harmony_chart'))
            entry['musical_selection'] = dict(mode=selection_mode, law_revision=SELECTION_REVISION,
                owner='notation.selection_law',
                sampling_unit=('declared-local-candidate' if material_selection else
                    'semantic-sounding-pitch-tuple-path' if guitar_selection else SAMPLING_UNIT),
                scope=('selected field and pitch episode choices' if material_selection else
                    'selected guitar phrase event paths with existential string resources' if guitar_selection else
                    'selected finite melody and voicing paths'),
                consumers=(['notation.strategy_materials'] if material_selection else
                    ['notation.guitar_goals'] if guitar_selection else
                    ['composition.tonal_melody', 'composition.constrained_voicing']),
                dependency_description='PUBLIC_EXPLANATION_PERSISTED_STAGE_CONTRACT_UNCHANGED',
                finite_domain='DECLARED_CANDIDATES_AND_RESOURCE_BOUNDS',
                free='NO_SOFT_PREFERENCE_WEIGHT_WITHIN_THE_SELECTED_DOMAIN',
                mixed='ONE_LAW_PER_DECLARED_OWNER_EPISODE',
                upstream_structure_and_rhythm='EXISTING_SELECTION_RULES_RETAINED',
                empty_or_budget_exhausted='REJECT_WITHOUT_FALLBACK',
                global_optimum='NOT_CLAIMED', whole_music_uniformity='NOT_CLAIMED',
                required_validation='NOT_RUN', native_invocations=0)
        if "composition" in intent:
            entry.update(resolved_music=resolved_music(intent, p["family"]), resolved_presentation=resolve_presentation(intent),
                music_content_key=p["composition"]["music_content_key"],
                identity_input_scope={"music": "root_seed/family/local_index/density/frame/topology/music_components",
                    "engraving": "music+presentation+page+font+renderer+resources", "capture": "exact_clean+engraving+font+resources+bytes+sampler+seed"},
                validation_obligations=["source_components_preserved", "planned_interval_extension_reservations", "C1_candidate_constraints",
                    "actual_font_provider", "actual_final_presentation", "clean_lineage", "independent_moved_reader"])
            if intent.get('composition_strategy', {}).get('policy_id') in ('instrumental-section-strategy-v1',):
                selection = _selection('composition_strategy', intent['composition_strategy'],
                    path=base_path+'.composition_strategy', parent=p, origin='explicit')
                selection.update(owner='notation.composition_strategy',
                    materializer_owner='composition.planned_strategy',
                    reader_owner='dataset.composition_strategy', required_validation='NOT_RUN',
                    strategy_authority='pre_event_lines_or_sonority_process_without_functional_harmony',
                    dependencies=['exact_metric_partition', 'section_reference_graph', 'role_activity_windows',
                        'actual_sounding_and_written_events', 'operation_effects', 'independent_source_replay'])
                selections.append(selection)
                entry['validation_obligations'] = [name for name in entry['validation_obligations']
                    if name not in ('planned_interval_extension_reservations', 'C1_candidate_constraints')]
                entry['validation_obligations'].extend(['actual_section_role_and_field_effects',
                    'ordered_group_rhythm_and_beams', 'all_voice_exact_time_and_range',
                    'actual_tie_continuations', 'source_MEI_native_and_child_bindings'])
                entry['strategy_scope'] = dict(selection='VALIDATED_SELECTION_ONLY',
                    source='NOT_RUN', native='NOT_RUN', product='NOT_RUN',
                    views='FULL_SCORE_ONLY', physical_playability='NOT_COMPUTED')
                if intent['composition_strategy']['policy_id'] in ('instrumental-section-strategy-v1',):
                    entry['strategy_scope']['views'] = 'OWNER_ADMITTED_FULL_SCORE_AND_GUITAR_TAB'
                    entry['validation_obligations'].extend(['joint_leader_response_timing',
                        'moving_roles_within_actual_pitch_field', 'typed_unpitched_lane_without_fake_pitch'])
                if intent['composition_strategy']['policy_id'] in ('instrumental-section-strategy-v1',):
                    entry['validation_obligations'].extend(['actual_material_fragment_and_ordered_transform',
                        'actual_fraction_call_response_overlap_handoff', 'actual_preplanned_rest_and_field_coverage'])
                if intent['composition_strategy']['policy_id'] == 'instrumental-section-strategy-v1':
                    entry['strategy_scope']['views'] = 'OWNER_ADMITTED_FULL_SCORE_GUITAR_TAB_AND_INSTRUMENTAL_PARTS'
                    entry['validation_obligations'].extend(['actual_selected_section_authorities',
                        'bounded_instrumental_topology_and_sustain', 'actual_string_and_partial_chord_owners'])
            if "tempo_timeline" in intent:
                entry["validation_obligations"].extend(["exact_source_tempo_seconds",
                    "tempo_boundary_new_control", "actual_system_tempo_ownership"])
                if intent['tempo_timeline']['policy_id']=='bar-boundary-tempo-v2':
                    entry['validation_obligations'].extend(['actual_internal_bar_ownership',
                        'per_control_printed_hidden_components','same_system_tempo_clearance'])
                if intent['tempo_timeline']['policy_id']=='anchored-tempo-curve-v1':
                    entry['validation_obligations'].extend(['quarter_period_linear_integral',
                        'actual_control_ID_anchor_and_return', 'principal_music_matches_accepted_origin',
                        'cross_page_curve_and_silence_instruction_visibility'])
                if intent['tempo_timeline']['policy_id']=='anchored-tempo-curve-v2':
                    entry['validation_obligations'].extend(['per_ramp_law_and_independent_time_integral',
                        'metric_equality_glyphs_and_hold_endpoints','actual_control_ID_anchor_and_return',
                        'principal_music_matches_accepted_origin','source_timed_file_independent_parse'])
            if "piano_layout" in intent:
                entry["validation_obligations"].extend(["RH_sequential_C1_only",
                    "LH_degree_constrained_candidate_counts", "all_sustain_hand_feasibility"])
                entry["pitch_allocation_responsibility"] = {
                    "right_hand": "sequential_C1", "left_hand": "phrase_target_ranked_joint_feasibility",
                    "search_visits": "external_execution_measurement", "global_optimum_or_fingering": "NOT_COMPUTED"}
            if 'notation' in intent:
                if 'expression_plan' in intent['notation']:
                    entry['validation_obligations'].extend(['exact_expression_occurrence_controls',
                        'actual_role_measure_pitched_attack_anchors','one_point_kind_per_event',
                        'same_voice_staff_hairpin_endpoints','actual_hairpin_native_fragments_and_continuity',
                        'preserved_pitches_rests_and_fraction_times','expression_clean_child_transport'])
                    entry['expression_plan'] = {
                        'policy_id': intent['notation']['expression_plan']['policy_id'],
                        'allocation_authority': 'notation.expression_plan',
                        'point_occurrences': len(intent['notation']['expression_plan']['points']),
                        'hairpin_occurrences': len(intent['notation']['expression_plan']['hairpins']),
                        'resolved_event_and_control_ids': 'REQUIRES_ACTUAL_SOURCE_VALIDATION',
                        'performance_loudness_velocity_audio': 'NOT_COMPUTED'}
                else:
                    entry['validation_obligations'].extend(['exact_requested_point_controls',
                        'distinct_existing_event_owners','preserved_pitches_rests_and_fraction_times',
                        'actual_expression_glyph_provider_and_geometry','expression_clean_child_transport'])
            if grouped:
                entry["validation_obligations"].extend(["exact_fraction_prefix_timeline",
                    "ordered_group_rhythm_and_beams", "actual_numeric_meter_glyphs",
                    "group_only_changes_without_redundant_signature", "complete_tempo_carrier_order"])
            grammar = intent.get("grammar", {})
            if grammar.get("mode") == "minor":
                entry["minor_scale_semantics"] = {
                    "mode": "minor", "minor_policy": grammar["minor_policy"],
                    "concert_fifths": intent["concert_fifths"],
                    "candidate_spelling_owner": "composition.continuity",
                    "independent_reader_owner": "dataset.continuity",
                    "eligibility_owner": "notation.composable_minor",
                    "direction": "actual_incoming_diatonic_attack_before_candidate_ranking",
                    "initial_direction": "ascending", "rest_repeat_phrase_NC_history": "preserved",
                    "explicit_harmony_recipes": "unchanged",
                    "source_native_product_validation": "NOT_RUN"}
                entry["validation_obligations"].extend(["actual_minor_six_seven_spelling",
                    "melodic_incoming_direction_before_pitch_selection",
                    "independent_actual_source_MEI_native_note_witness"])
        from score_data_generator.notation.document_presentation import SELECTORS
        page=intent.get("page_layout",{})
        if 'adaptive_staff_gap' in page:
            from score_data_generator.notation.adaptive_staff_gap import MIN_GAP_STAFF_SPACES, GRID_STAFF_SPACES
            item=_selection('page_layout.adaptive_staff_gap',page['adaptive_staff_gap'],
                path=base_path+'.page_layout.adaptive_staff_gap',parent=p,origin='explicit')
            item.update(owner='notation.adaptive_staff_gap/rendering.general_finalize',
                reader_owner='dataset.adaptive_staff_gap',required_validation='NOT_RUN',
                dependencies=['piano-beam-clearance-v1','exact_source_and_engraving',
                    'actual_final_vector_geometry','source_owned_crossstaff_connections'],
                minimum_gap_staff_spaces=MIN_GAP_STAFF_SPACES,grid_staff_spaces=GRID_STAFF_SPACES,
                minimum_gap_provenance='core.page_layout.PageLayout.native_options default spacingStaff=10',
                selection_scope='SYSTEM_AND_ADJACENT_STAFF_PAIR',staff_scale='PRESERVED',
                grid_minimum='REQUIRES_ACTUAL_GEOMETRY_VALIDATION',global_optimum='NOT_CLAIMED',
                formal_legibility='NOT_COMPUTED',music_rng_consumed=False)
            selections.append(item)
        if 'piano_display' in page:
            item=_selection('page_layout.piano_display',page['piano_display'],
                path=base_path+'.page_layout.piano_display',parent=p,origin='explicit')
            item.update(owner='notation.piano_display',reader_owner='dataset.piano_display',
                required_validation='NOT_RUN',mode=page['piano_display']['mode'],
                dependencies=['verified_original_music','preserved_hand_and_finger_assignments',
                    'staff_wide_clef_timeline','explicit_ottava_pitch_recovery',
                    'actual_final_notehead_and_staff_geometry','piano-beam-clearance-v1'],
                maximum_state_expansions=4096,maximum_final_candidates=4,
                global_optimum='NOT_CLAIMED',music_rng_consumed=False,finger_rng_consumed=False,
                formal_legibility='NOT_COMPUTED')
            selections.append(item)
        if 'piano_engraving' in page:
            item=_selection('page_layout.piano_engraving',page['piano_engraving'],
                path=base_path+'.page_layout.piano_engraving',parent=p,origin='explicit')
            item.update(owner='notation.piano_engraving/rendering.general_finalize',
                reader_owner='dataset.piano_clearance',required_validation='NOT_RUN',
                dependencies=['exact_source_and_engraving','actual_final_vector_geometry',
                    'measured_staff_space','source_owned_stems_and_beams'],
                minimum_multi_beam_free_stem_staff_spaces=1.,
                geometry_scope='FINAL_FILLED_CONTOURS_AND_SOURCE_OWNED_STRAIGHT_STEMS',
                global_exact_visible_ink='NOT_COMPUTED',formal_legibility='NOT_COMPUTED',
                music_rng_consumed=False)
            selections.append(item)
        if 'piano_hand_plan' in intent:
            from score_data_generator.notation.piano_hand_plan import print_policy
            item=_selection('page_layout.piano_hands', print_policy({},page.get('piano_hands')),
                path=base_path+'.page_layout.piano_hands',parent=p,
                origin='explicit' if 'piano_hands' in raw_music.get('page_layout',{}) else 'default',
                default_owner='notation.piano_hand_plan.print_policy')
            item.update(owner='mei.piano_hand/rendering.piano_hand',required_validation='NOT_RUN',
                dependencies=['resolved_leaf_hand_plan','actual_native_note_and_staff_anchors'],
                hidden_control_status='SOURCE_ONLY_NOT_PRINTED',music_rng_consumed=False)
            selections.append(item)
        if 'fingering_plan' in intent:
            from score_data_generator.notation.fingering_plan import print_policy
            item=_selection('page_layout.fingering', print_policy({},page.get('fingering')),
                path=base_path+'.page_layout.fingering',parent=p,
                origin='explicit' if 'fingering' in raw_music.get('page_layout',{}) else 'default',
                default_owner='notation.fingering_plan.print_policy')
            item.update(owner='mei.controls/rendering.fingering',required_validation='NOT_RUN',
                dependencies=['resolved_hand_finger_plan','actual_native_note_and_staff_anchors'],
                hidden_control_status='SOURCE_ONLY_NOT_PRINTED',music_rng_consumed=False)
            selections.append(item)
        for name in SELECTORS:
            if name in page:
                item=_selection(name,page[name],path=base_path+".page_layout."+name,parent=p,origin="explicit")
                item.update(owner="notation.document_presentation",required_validation="NOT_RUN",
                    dependencies=[{"owner":"mei.grouped" if name=="part_label_display" else "mei.musical",
                        "requires":["original_source_identity","selected_engraving","actual_native_carriers"],
                        "produces":["selected_print_projection","independent_reader_membership"]}],
                    semantics="source_preserved_print_only",actual_native_observation="NOT_RUN")
                if name=="part_label_display":
                    item["recommendation"]={"first_system":"full","subsequent_systems":"abbreviated",
                        "state":"NOT_APPLIED","multiinstrument_none":"EXPLICIT_EXPERIMENT_ONLY"}
                selections.append(item)
        from score_data_generator.notation.instrumental_views import selected as instrumental_selected
        if instrumental_selected(raw_music):
            item=_selection('views.bundle_policy',raw_music['views']['bundle_policy'],
                path=base_path+'.views.bundle_policy',parent=p,origin='explicit')
            item.update(owner='notation.instrumental_views',required_validation='NOT_RUN',
                dependencies=[{'owner':'core.score_views','requires':['one_original_declarative_source'],
                    'produces':['full_score','every_original_part_in_order']}],
                original_part_ids=[r['part_id'] for r in intent['instrumentation']['parts']],
                selected_view_ids=['full_score']+[v['view_id'] for v in p['score_views']],
                reader_owner='dataset.instrumental_authority')
            selections.append(item)
            entry['identity_input_scope']={'music':'root_seed/family/local_index/density/musical_intent',
                'excluded_from_music':['views','font','capture','budget','pure_label_and_tempo_presentation'],
                'input_plan_id':'each_actual_plan'}
            entry['validation_obligations']=['all_original_parts','written_sounding_diatonic_key',
                'global_tempo_projection','actual_native_geometry','independent_moved_reader']
        from score_data_generator.notation.part_rhythm import selected as part_rhythm_selected
        if part_rhythm_selected(intent):
            item = _selection('grammar.part_rhythm_plan', intent['grammar']['part_rhythm_plan'],
                path=base_path+'.grammar.part_rhythm_plan', parent=p, origin='explicit')
            item.update(owner='composition.part_rhythm', required_validation='NOT_RUN',
                handlers=[r for r in stage_rows if r['stage_id']=='rhythm'],
                dependencies=[{'requires':['frame','harmony_intervals'], 'produces':['rhythm_cells']}])
            selections.append(item)
            view_key='bundle_policy' if 'bundle_policy' in raw_music['views'] else 'part_indices'
            item = _selection('views.'+view_key, raw_music['views'][view_key],
                path=base_path+'.views.'+view_key, parent=p, origin='explicit')
            item.update(owner='notation.part_rhythm', reader_owner='dataset.composition_source_authority',
                required_validation='NOT_RUN', original_part_ids=[r['part_id'] for r in intent['instrumentation']['parts']],
                selected_view_ids=['full_score']+[v['view_id'] for v in p['score_views']])
            selections.append(item)
            entry['validation_obligations'] = [x for x in entry['validation_obligations']
                if x not in {'planned_interval_extension_reservations','C1_candidate_constraints'}]
            entry['validation_obligations'].extend(['exact_part_bar_packets_before_events',
                'ordinary_eighths_distinct_from_ratio_tuplets','original_all_part_event_note_control_ids',
                'written_sounding_diatonic_key','global_tempo_projection'])
        cue = raw_music.get('views', {}).get('cue_overlay')
        if cue is not None:
            item = _selection('views.cue_overlay', cue,
                path=base_path+'.views.cue_overlay', parent=p, origin='explicit')
            item.update(owner='notation.part_cue_overlay', reader_owner='dataset.part_cue_overlay',
                required_validation='NOT_RUN', source_event_mutation=False,
                performed_note_on_delta=0, music_rng_consumed=False,
                semantics='printed_reference', selected_view_ids=['full_score']+
                    [v['view_id'] for v in p['score_views']],
                dependencies=['exact_donor_events_and_fraction_times', 'target_written_pitch_and_key',
                    'retained_target_rests_and_reentry', 'actual_cue_scale_labels_beams_and_owners',
                    'independent_clean_child_and_package_reader'],
                hidden_status='CUE_OFF_VIEW_WITH_SAME_PERFORMED_SOURCE')
            selections.append(item)
        grammar = intent.get('grammar', {})
        explicit_time = (
            ('grammar.metric_rhythm', grammar.get('metric_rhythm'), 'bounded-rational-rhythm-v1',
             'notation.rational_tuplets/composition.rational_boundaries', 'dataset.rational_tuplets',
             ['local_ratio_distinct_from_effective_product', 'logical_leaf_fragment_tie_attack',
              'actual_native_ratio_glyphs_beams_and_boundaries']),
            ('grammar.meter_timeline', grammar.get('meter_timeline'), 'segmented-meter-timeline-v1',
             'notation.metric_segments/mei.general', 'dataset.inline_state',
             ['fraction_duration_prefix', 'metric_phase_reset_without_clock_reset',
              'actual_inline_state_adjacent_geometry']),
            ('navigation', intent.get('navigation'), 'bounded-score-navigation-v3',
             'core.navigation_plan', 'dataset.navigation',
             ['finite_repeat_stack_and_ending_passes', 'explicit_jump_target_and_post_jump_policy',
              'tie_safe_visit_order_and_replayed_state']),
        )
        for name, value, policy, owner, reader, obligations in explicit_time:
            if type(value) is dict and value.get('policy_id') == policy:
                item = _selection(name, value, path=base_path+'.'+name, parent=p, origin='explicit')
                item.update(owner=owner, reader_owner=reader, required_validation='NOT_RUN',
                    dependencies=obligations, actual_native_observation='NOT_RUN',
                    performance='EXPLICIT_SOURCE_TIMED_PROFILE_REQUIRES_SEPARATE_VALIDATION')
                selections.append(item)
        joint = []
        if intent.get('repedal', {}).get('policy_id') == 'piano-independent-pedals-v2':
            item = _selection('repedal', intent['repedal'], path=base_path+'.repedal',
                parent=p, origin='explicit')
            item.update(owner='core.pedal_timeline', reader_owner='dataset.pedal_timeline',
                required_validation='NOT_RUN', actual_native_observation='NOT_RUN',
                dependencies=['separate_axis_state_machines', 'exact_fraction_anchors',
                    'distinct_global_tempo_and_part_pedal_labels', 'actual_native_fragments'],
                acoustic_resonance='NOT_COMPUTED')
            selections.append(item)
            if grammar.get('metric_rhythm', {}).get('policy_id') == 'bounded-rational-rhythm-v1':
                joint.append('rational_clock_and_independent_pedal_axes')
        if 'ossia_plan' in intent:
            if 'piano_display' in page:
                joint.append('body_and_auxiliary_staff_owners_with_display_and_final_clearance')
            if part_rhythm_selected(intent):
                joint.append('part_rhythm_original_part_projection_and_alternative_owners')
        if 'ensemble_context' in intent:
            item = _selection('ensemble_context', intent['ensemble_context'],
                path=base_path+'.ensemble_context', parent=p, origin='explicit')
            item.update(owner='notation.ensemble_context', reader_owner='dataset.ensemble_context',
                required_validation='NOT_RUN', actual_native_observation='NOT_RUN',
                dependencies=['original_player_part_voice_identity', 'selected_display_projection',
                    'actual_multiowner_glyphs', 'retained_original_written_parts'])
            selections.append(item)
            if type(intent.get('navigation')) is dict:
                joint.append('ensemble_expression_projection_and_navigation_state_replay')
        if joint:
            entry['conjunctions'] = [{'responsibility': name,
                'selection_status': 'VALIDATED_SELECTIONS_ONLY',
                'source_and_native_product_status': 'NOT_RUN',
                'unobserved_cross_combinations': 'REQUIRES_ACTUAL_QUALIFICATION'} for name in joint]
        reports.append(entry)
    return {"raw_request_sha256": digest, "generation_request_id": request.request_id,
        "status": "VALIDATED_SELECTIONS_ONLY", "parents": reports,
        "required_validation": "NOT_RUN", "native_invocations": 0}
