"""Deterministic request compiler; milestone recipes are separate callers."""
from collections import Counter
from copy import deepcopy

from score_data_generator.contracts import canonical_sha256, canonical_json_bytes
from score_data_generator.planning.musical_counts import projected_view_counts
from score_data_generator.planning.factory import FactoryPlan, _variant_seeds
from score_data_generator.planning.generation_request import GenerationRequest, BASE_FAMILIES
from score_data_generator.contracts.component_seeds import ComponentSeedTree

CURRENT_ALGORITHMS = {'composition': 'phrase-role-source-phrasing-grammar', 'notation': 'source-owned-contextual-phrasing-notation', 'mei': 'musical-score-view-mei-v6', 'render': 'bounded-smooth-source-fragment-render', 'visual_truth': 'source-view-contour-print-truth', 'staff': 'mixed-typed-group-staff-coordinate-v5', 'degradation': 'version-dispatched-injective-capture-v5', 'execution': 'ordered-transactional-run-v1', 'planning': 'current-generation-request', 'engraving': 'source-owned-readability-engraving-v2', 'readability': 'native-owned-ink-clearance-v2', 'continuity': 'actual-printed-document-intervals-v1', 'views': 'bounded-part-projection-v1', 'score_contract': 'sdg-semantic-score-1'}


def component_seed(root_seed, name):
    return ComponentSeedTree.derive(root_seed, (name,)).seed_for(name)


def _ranks(seed, count, component):
    order = sorted(range(count), key=lambda n: component_seed(seed, f"{component}/{n}"))
    return {index: rank for rank, index in enumerate(order)}


def _capture_specs(capture, names, root_seed, index):
    from score_data_generator.planning.capture_plan import capture_slot_id
    slots = {capture_slot_id(slot): slot for slot in capture["specs"]}
    # Same-model strengths deliberately share the map's random realization.
    return [{**slots[name], "seed": component_seed(root_seed,
        f"capture/{index}/{slots[name]['preset']}")} for name in names]


def _parents(request):
    from score_data_generator.composition.intent import build_intent
    from score_data_generator.core.layout_candidates import default_layout_candidates
    c = request.content
    musical_identity = deepcopy(c)
    for family_row in musical_identity['families']:
        family_row['music'].get('page_layout', {}).pop('text_lanes', None)
        family_row['music'].get('page_layout', {}).pop('part_labels', None)
        for key in ('part_label_display', 'tempo_presentation', 'technique_text'):
            family_row['music'].get('page_layout', {}).pop(key, None)
            family_row['music'].get('views', {}).get('page_layout', {}).pop(key, None)
        family_row['music'].get('views', {}).get('page_layout', {}).pop('part_labels', None)
        from score_data_generator.notation.measure_repeats import selected_blocks
        from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
        if selected_blocks(family_row['music'].get('measure_repeats')) or beat_v2(family_row['music'].get('beat_repeats')):
            family_row['music'].get('page_layout', {}).pop('repeat_display', None)
            family_row['music'].get('views', {}).get('page_layout', {}).pop('repeat_display', None)
    composition_request_id = GenerationRequest(musical_identity).request_id
    from score_data_generator.planning.grouped_request import GROUPED_FAMILIES
    from score_data_generator.planning.musical_request import MUSICAL_FAMILIES, selected_views, uses_musical_engine
    count, root_seed = (sum((r['count'] for r in c['families'])), c['root_seed'])
    if count * 8192 + len(canonical_json_bytes(c)) > c['budgets']['max_plan_metadata_bytes']:
        raise ValueError('PLANNING_METADATA_ESTIMATE_BUDGET')
    ranks = {name: _ranks(root_seed, count, name) for name in ('font', 'split', 'paired')}
    ranks['capture_ladder'] = _ranks(root_seed, count, 'capture_ladder')
    validation_count = (count * c['split']['validation_per_thousand'] + 500) // 1000
    parents = []
    for group in c['families']:
        family, music = (group['family'], group['music'])
        axes = {key: _ranks(root_seed, group['count'], f'{family}/{key}') for key in ('densities', 'register_profiles', 'concert_fifths', 'meters', 'measure_counts', 'page_counts')}
        if family in GROUPED_FAMILIES or uses_musical_engine(family, music):
            axes.update({key: _ranks(root_seed, group['count'], f'{family}/{key}') for key in ('part_counts', 'textures')})
        for local in range(group['count']):
            index = len(parents)
            choose = lambda key: music[key][axes[key][local] % len(music[key])]
            pages, measures, meter = (choose('page_counts'), choose('measure_counts'), choose('meters'))
            from .page_request import planned_length
            measures = planned_length(family, music, pages, choose('densities'), measures)
            if uses_musical_engine(family, music):
                from score_data_generator.composition.musical import build_musical_intent
                intent = build_musical_intent(family, measure_count=measures, page_count=pages, meter=tuple(meter), part_count=choose('part_counts'), texture=choose('textures'), concert_fifths=choose('concert_fifths'), register_profile=choose('register_profiles'), time_controls=music['time_controls'], navigation=music['navigation'], rest_plan=music['rest_plan'], harmony=music['harmony'], **{'composition': music['composition']} if 'composition' in music else {}, **{'composition_strategy': music['composition_strategy']} if 'composition_strategy' in music else {}, **{'harmony_response': music['harmony_response']} if 'harmony_response' in music else {}, **{'harmony_bass': music['harmony_bass']} if 'harmony_bass' in music else {}, **{'voicing': music['voicing']} if 'voicing' in music else {}, **{'pitch_motion': music['pitch_motion']} if 'pitch_motion' in music else {}, **{'register_plan': music['register_plan']} if 'register_plan' in music else {}, **{'score_variation': music['score_variation']} if 'score_variation' in music else {}, **{'piano_hand_plan': music['piano_hand_plan']} if 'piano_hand_plan' in music else {}, **{'fingering_plan': music['fingering_plan']} if 'fingering_plan' in music else {}, **{'ossia_plan': music['ossia_plan']} if 'ossia_plan' in music else {}, **{'ensemble_context': music['ensemble_context']} if 'ensemble_context' in music else {}, **{'phrase_distribution': music['phrase_distribution']} if 'phrase_distribution' in music else {}, **{'tempo_timeline': music['tempo_timeline']} if 'tempo_timeline' in music else {}, **{'notation': music['notation']} if 'notation' in music else {}, **{'grammar': music['grammar']} if 'grammar' in music else {}, **{'instrumentation': music['instrumentation']} if 'instrumentation' in music else {}, **{'ensemble_interaction': music['ensemble_interaction']} if 'ensemble_interaction' in music else {}, **{'rhythm_section': music['rhythm_section']} if 'rhythm_section' in music else {}, **{}, **{'repedal': music['repedal']} if 'repedal' in music else {}, **{'measure_repeats': music['measure_repeats']} if 'measure_repeats' in music else {}, **{'beat_repeats': music['beat_repeats']} if 'beat_repeats' in music else {}, **{'rhythm_slash': music['rhythm_slash']} if 'rhythm_slash' in music else {}, **{'piano_layout': music['piano_layout']} if 'piano_layout' in music else {}, **{'tablature': music['tablature']} if 'tablature' in music else {}, **{'techniques': music['techniques']} if 'techniques' in music else {}, **{'polyphony': music['polyphony']} if 'polyphony' in music else {}, **{'page_layout': music['page_layout']} if 'page_layout' in music else {})
            elif family in GROUPED_FAMILIES:
                from score_data_generator.composition.grouped import build_grouped_intent
                intent = build_grouped_intent(family, measure_count=measures, page_count=pages, meter=tuple(meter), part_count=choose('part_counts'), texture=choose('textures'), concert_fifths=choose('concert_fifths'), register_profile=choose('register_profiles'), time_controls=music['time_controls'])
            elif family in BASE_FAMILIES[-2:]:
                from score_data_generator.composition.percussion import build_percussion_intent
                intent = build_percussion_intent(family, measure_count=measures, page_count=pages, meter_count=meter[0], meter_unit=meter[1], **{'notation': music['notation']} if 'notation' in music else {}, **{'score_variation': music['score_variation']} if 'score_variation' in music else {}, **{'time_controls': music['time_controls']} if 'time_controls' in music else {}, **{'measure_repeats': music['measure_repeats']} if 'measure_repeats' in music else {}, **{'percussion': music['percussion']} if 'percussion' in music else {}, **{'page_layout': music['page_layout']} if 'page_layout' in music else {})
            else:
                intent = build_intent(family, concert_fifths=choose('concert_fifths'), meter=tuple(meter), register_profile=choose('register_profiles'), targets=music['targets'], texture=music['texture'], measure_count=measures, page_count=pages, measures_per_system=music['measures_per_system'], navigation=music['navigation'], **{'page_layout': music['page_layout']} if 'page_layout' in music else {})
            seed = component_seed(root_seed, f'music/{family}/{local}')
            music_identity = {'request_id': composition_request_id, 'family': family, 'local_index': local}
            source_score_id = None
            composition = None
            if 'composition' in intent:
                from score_data_generator.notation.music_features import source_identity, composition_binding, principal_source_identity, principal_music_content_key
                source_score_id, seed, music_key = source_identity(root_seed, family, local, choose('densities'), intent)
                composition = composition_binding(intent, family, seed, music_key, principal_source_id=principal_source_identity(root_seed, family, local, choose('densities'), intent), principal_music_content_key=principal_music_content_key(root_seed, family, local, choose('densities'), intent))
            if 'ensemble_interaction' in intent:
                from score_data_generator.notation.quartet_source_identity import source_identity
                source_score_id, seed = source_identity(root_seed, family, local, intent)
            from score_data_generator.notation.instrumental_views import selected as instrumental_views_selected
            if instrumental_views_selected(music):
                from score_data_generator.notation.instrumental_views import source_identity
                source_score_id, seed = source_identity(root_seed, family, local, choose('densities'), intent)
            fonts = c['fonts']
            paired = fonts['mode'] == 'explicit_list' or (fonts['mode'] == 'paired_subset' and ranks['paired'][index] < fonts['paired_count'])
            selected = fonts['ids'] if paired else [fonts['ids'][ranks['font'][index] % len(fonts['ids'])]]
            capture = c['capture']
            from score_data_generator.planning.capture_plan import capture_slot_id
            presets = [capture_slot_id(s) for s in capture['specs']]
            ladder = ranks['capture_ladder'][index] < capture['matched_ladder_parents']
            clean_only = capture['matched_ladder_parents'] <= ranks['capture_ladder'][index] < capture['matched_ladder_parents'] + capture.get('clean_only_parents', 0)
            if clean_only:
                presets = []
            elif capture['mode'] == 'balanced' and (not ladder):
                offset = component_seed(root_seed, f'capture-allocation/{family}') % len(presets)
                presets = [presets[(offset + local * capture['children_per_clean'] + n) % len(presets)] for n in range(capture['children_per_clean'])]
            specs = _capture_specs(capture, presets, root_seed, index)
            from score_data_generator.core.layout_candidates import final_slur_layout_candidates
            layouts = final_slur_layout_candidates(c['budgets']['max_layout_attempts'])
            parents.append({'score_id': source_score_id or 'composition-' + canonical_sha256(music_identity)[:24], 'score_index': index, 'seed': seed, **({'composition': composition} if composition is not None else {}), 'engraving_seed': component_seed(root_seed, f'engraving/{family}/{local}'), 'split': 'validation' if ranks['split'][index] < validation_count else 'train', 'family': family, 'complexity': choose('densities'), 'scenario': 'current_music_document', 'page_count': pages, 'fonts': list(selected), 'variant_seeds': _variant_seeds(seed), 'intent': intent, 'continuity': {'span_kinds': music['continuity_spans'], 'tie_at_page_boundary': music['tie_at_page_boundary']} if pages > 1 else None, 'capture_specs': specs, 'paired_capture_seeds': len(selected) > 1, 'layout_candidates': layouts})
            parents[-1]['score_views'] = selected_views(music, local) if uses_musical_engine(family, music) else []
    return parents


def _content(request, binding, repairs, *, corrected_state_display=True):
    return _assemble_content(request, binding, repairs, _parents(request),
        corrected_state_display=corrected_state_display)


def _assemble_content(request, binding, repairs, parents, *, corrected_state_display=True):
    """Shared bounded plan assembly after the selected allocation policy."""
    from score_data_generator.planning.allocator import requested_targets
    from score_data_generator.core.layout_candidates import default_layout_candidates
    for receipt in repairs:
        if type(receipt) is not dict or set(receipt) != {'source_plan_id', 'source_plan', 'source_run_result_sha256', 'source_parent', 'source_outcome'} or receipt['source_outcome'].get('status') != 'REJECTED' or (not receipt['source_plan_id'].startswith('factory-plan-sha256-')) or (len(receipt['source_run_result_sha256']) != 64):
            raise ValueError('INVALID_SAME_MUSIC_REPAIR_AUTHORITY')
        source_plan = FactoryPlan.from_mapping(receipt['source_plan'])
        if source_plan.content['schema_version'] != 'sdg_factory_plan' or source_plan.plan_id != receipt['source_plan_id'] or source_plan.content['resource_binding'] != binding or (receipt['source_parent'] not in source_plan.parents) or (receipt['source_outcome'].get('sample_id') != receipt['source_parent']['score_id']) or (receipt['source_outcome'].get('reason_code') != 'LAYOUT_BUDGET_EXHAUSTED'):
            raise ValueError('REPAIR_ORIGINAL_PLAN_PARENT_OUTCOME_BINDING')
        parent = deepcopy(receipt['source_parent'])
        if parent['family'] not in BASE_FAMILIES or ('layout_candidates' in parent) != True:
            raise ValueError('REPAIR_REQUIRES_ORIGINAL_PARENT')
        from score_data_generator.core.layout_candidates import final_slur_layout_candidates
        parent['layout_candidates'] = final_slur_layout_candidates(request.content['budgets']['max_layout_attempts'])
        parents.append(parent)
    if not set((f for p in parents for f in p['fonts'])) <= set(binding['font_candidates']):
        raise ValueError('UNBOUND_REQUEST_FONT')
    if len({p['score_id'] for p in parents}) != len(parents):
        raise ValueError('DUPLICATE_REQUEST_PARENT')
    budgets = request.content['budgets']
    counts = projected_view_counts(parents)
    counts['score_pixels_upper_bound'] = budgets['max_image_pixels'] * counts['total_images']
    for key, actual in (('max_parents', len(parents)), ('max_attempts', len(parents)), ('max_images', counts['total_images']), ('max_clean_pages', counts['clean_page_images']), ('max_pages_per_parent', max([p['page_count'] for p in parents] + [v['page_count'] for p in parents for v in p.get('score_views', ())])), ('max_total_score_pixels', counts['score_pixels_upper_bound'])):
        if actual > budgets[key]:
            raise ValueError('GENERATION_EXPANSION_BUDGET:' + key)
    quotas = Counter((t for p in parents for t in requested_targets(p)))
    from .notation_request import algorithms_for_notation
    algorithms = algorithms_for_notation(CURRENT_ALGORITHMS, parents)
    from .grammar_request import algorithms_for_grammar
    algorithms = algorithms_for_grammar(algorithms, parents)
    from .harmony_request import algorithms_for_harmony
    algorithms = algorithms_for_harmony(algorithms, parents)
    if any((p['intent'].get('pattern_policy', {}).get('policy_id') == 'phrase-aware-drum-grooves-v1' for p in parents)):
        from score_data_generator.notation.percussion_groove import algorithm_for
        algorithms['percussion_groove'] = algorithm_for((p['intent'] for p in parents))
    if any(('measure_repeats' in p['intent'] for p in parents)):
        from score_data_generator.notation.measure_repeats import ALGORITHM, V2_ALGORITHM, selected_v2, V3_ALGORITHM, selected_v3
        algorithms['measure_repeats'] = V3_ALGORITHM if any((selected_v3(p['intent'].get('measure_repeats')) for p in parents)) else V2_ALGORITHM if any((selected_v2(p['intent'].get('measure_repeats')) for p in parents)) else ALGORITHM
    if any(('beat_repeats' in p['intent'] for p in parents)):
        from score_data_generator.notation.beat_repeats import ALGORITHM, V2_ALGORITHM, selected_v2
        algorithms['beat_repeats'] = V2_ALGORITHM if any((selected_v2(p['intent'].get('beat_repeats')) for p in parents)) else ALGORITHM
    if any(('piano_layout' in p['intent'] for p in parents)):
        from score_data_generator.notation.piano_layout import ALGORITHM
        algorithms['piano_layout'] = ALGORITHM
    from score_data_generator.degradation.paper_spec import PAPER_PRESETS
    if any((slot['preset'] in PAPER_PRESETS for parent in parents for slot in parent['capture_specs'])):
        algorithms['degradation'] = 'version-dispatched-paper-uv-capture-v1'
    if any((slot.get('material_policy') == 'dried_fiber_paper_v2' for parent in parents for slot in parent['capture_specs'])):
        algorithms['degradation'] = 'version-dispatched-dried-fiber-paper-v2'
    if any((slot.get('material_policy') == 'deep_residual_paper_v1' for parent in parents for slot in parent['capture_specs'])):
        algorithms['degradation'] = 'version-dispatched-deep-residual-paper-v1'
    if any((slot.get('profile') == 'single-page-optics-v1' for parent in parents for slot in parent['capture_specs'])):
        algorithms['degradation'] = 'single-page-optics-v1'
    if any(('instrumentation' in parent.get('intent', {}) for parent in parents)):
        algorithms['composition'] = 'declarative-role-instruments-v1'
    if any(('tablature' in parent.get('intent', {}) for parent in parents)):
        algorithms.update(mei='source-string-fret-modern-tab-mei-v1', render='qualified-native-modern-tab-v1', visual_truth='source-string-fret-tab-truth-v1')
    if any(('pattern_policy' in parent.get('intent', {}) for parent in parents)):
        algorithms['composition'] = 'metered-drum-patterns-v1'
    if any(('grace_plan' in parent.get('intent', {}).get('pattern_policy', {}) for parent in parents)):
        algorithms['percussion_grace'] = 'unpitched-grace-plan-v1'
    if any(('technique_plan' in p.get('intent', {}).get('pattern_policy', {}) for p in parents)):
        algorithms['percussion_techniques'] = 'unpitched-technique-plan-v1'
    if any(('techniques' in parent.get('intent', {}) for parent in parents)):
        algorithms['instrument_techniques'] = 'instrument-techniques-v2' if any((p.get('intent', {}).get('techniques', {}).get('policy_id') == 'instrument-techniques-v2' for p in parents)) else 'instrument-techniques-v1'
    if any(('page_layout' in parent.get('intent', {}) for parent in parents)):
        algorithms.update(engraving='printable-score-page-v1', composition='planned-source-owned-phrases')
    if any((p.get('intent', {}).get('rhythm_section') for p in parents)):
        algorithms.update(composition='band-rhythm-section-v1', percussion='part-scoped-metered-kit-v1')
        if any((p.get('intent', {}).get('rhythm_section', {}).get('policy_id') == 'band-rhythm-section-v2' for p in parents)):
            algorithms.update(composition='band-rhythm-section-v2', engraving='source-cost-packed-musical-combinations-v1')
    if any((None for p in parents)):
        algorithms.update()
    if any((p.get('intent', {}).get('repedal') for p in parents)):
        algorithms.update(pedal='piano-independent-pedals-v2' if any((p.get('intent', {}).get('repedal', {}).get('policy_id') == 'piano-independent-pedals-v2' for p in parents)) else 'piano-sustain-changes-v1')
    if any((p.get('intent', {}).get('repedal') and p['intent'].get('notation') for p in parents)):
        algorithms.update(music_combinations='bounded-existing-music-policies-v1', engraving='source-cost-packed-musical-combinations-v1')
    if any((p.get('intent', {}).get('polyphony') for p in parents)):
        algorithms.update(composition='version-dispatched-sustained-piano-polyphony-v1', engraving='source-cost-packed-polyphonic-pages-v1', polyphony='sustained-piano-polyphony-v1')
        if any((p.get('intent', {}).get('polyphony', {}).get('policy_id') == 'sustained-piano-polyphony-v2' for p in parents)):
            algorithms.update(composition='version-dispatched-sustained-piano-polyphony-v2', polyphony='sustained-piano-polyphony-v2')
    if any((p.get('intent', {}).get('tablature', {}).get('policy_id') == 'modern-string-tab-v2' for p in parents)):
        algorithms.update(fretted_source='modern-string-tab-v2', guitar_instructions='source-owned-fretted-instructions-svg-v1')
    if any(('harmony_chart' in p.get('intent', {}).get('tablature', {}) for p in parents)):
        algorithms.update(guitar_chart='guitar-harmony-chart-v1', guitar_voicing='guitar-harmony-voicing-v1', guitar_chart_render='harmony-chord-grid-svg-v1')
        if any((p.get('intent', {}).get('tablature', {}).get('harmony_chart', {}).get('policy_id') == 'guitar-harmony-chart-v2' for p in parents)):
            algorithms.update(guitar_chart='guitar-harmony-chart-v2', guitar_voicing='guitar-harmony-voicing-v2')
        if any((p.get('intent', {}).get('tablature', {}).get('harmony_chart', {}).get('policy_id') == 'guitar-harmony-chart-v3' for p in parents)):
            algorithms.update(guitar_chart='guitar-harmony-chart-v3', guitar_voicing='guitar-harmony-voicing-v3')
        if any((p.get('intent', {}).get('tablature', {}).get('harmony_chart', {}).get('policy_id') == 'guitar-harmony-chart-v4' for p in parents)):
            from score_data_generator.notation.guitar_realization import GOAL_ALGORITHM
            algorithms.update(guitar_chart='guitar-harmony-chart-v4', guitar_voicing='guitar-harmony-voicing-v3', guitar_event_realization=GOAL_ALGORITHM)
        from score_data_generator.notation.guitar_surface import selected as surface_selected, POLICY as surface_policy
        if any((surface_selected(p.get('intent', {}).get('tablature', {}).get('harmony_chart')) for p in parents)):
            algorithms['guitar_surface'] = surface_policy
    if any((parent.get('intent', {}).get('tablature', {}).get('techniques') for parent in parents)):
        algorithms.update(composition='planned-full-page-same-string-phrases-v1' if any(('page_layout' in parent.get('intent', {}) for parent in parents)) else 'same-string-technique-phrase-v1', render='qualified-native-tab-techniques-v1', visual_truth='source-string-technique-truth-v1', tablature_techniques='same-string-legato-v1')
    if any((parent.get('intent', {}).get('tablature', {}).get('bends') for parent in parents)):
        algorithms.update(tablature_bends='fretted-single-note-bend-v1', bend_adapter='source-owned-tab-bend-svg-v1')
    if any((p.get('intent', {}).get('tablature', {}).get('bends', {}).get('policy_id') == 'fretted-tie-chain-bend-v2' for p in parents)):
        algorithms.update(tablature_bends='fretted-tie-chain-bend-v2', bend_adapter='source-owned-tab-bend-svg-v2')
    if any((p.get('intent', {}).get('tablature', {}).get('techniques', {}).get('policy_id') == 'same-string-legato-v2' for p in parents)):
        algorithms.update(tablature_techniques='same-string-legato-v2', composition='planned-adjacent-bar-string-phrases-v2')
    from score_data_generator.notation.accompaniment_patterns import POLICY, ALGORITHM, METERED_POLICY, METERED_ALGORITHM
    if any((p.get('intent', {}).get('polyphony', {}).get('policy_id') == POLICY for p in parents)):
        algorithms.update(composition=ALGORITHM, polyphony=POLICY)
    if any((p.get('intent', {}).get('polyphony', {}).get('policy_id') == METERED_POLICY for p in parents)):
        algorithms.update(composition=METERED_ALGORITHM, polyphony=METERED_POLICY, metered_accompaniment=METERED_ALGORITHM)
    if 'clean_only_parents' in request.content['capture']:
        algorithms['planning'] = 'mixed-clean-capture-allocation-v1'
    text_lane_policies = {p.get('intent', {}).get('page_layout', {}).get('text_lanes', {}).get('policy_id') for p in parents if 'text_lanes' in p.get('intent', {}).get('page_layout', {})}
    if text_lane_policies:
        algorithms['text_lanes'] = next(iter(text_lane_policies)) if len(text_lane_policies) == 1 else 'version-dispatched-text-lanes-v1'
    part_label_policies = {p.get('intent', {}).get('page_layout', {}).get('part_labels', {}).get('policy_id') for p in parents if 'part_labels' in p.get('intent', {}).get('page_layout', {})}
    if part_label_policies:
        algorithms['part_labels'] = next(iter(part_label_policies)) if len(part_label_policies) == 1 else 'version-dispatched-part-labels-v1'
    if any(('ensemble_interaction' in p.get('intent', {}) for p in parents)):
        from score_data_generator.notation.ensemble_interaction import ALGORITHM
        algorithms['ensemble_interaction'] = ALGORITHM
        algorithms['composition'] = ALGORITHM
    if any(('bundle_policy' in v for p in parents for v in p.get('score_views', ()))):
        from score_data_generator.notation.view_bundles import normalize_policy
        policies = {normalize_policy(v['bundle_policy'])['policy_id'] for p in parents for v in p.get('score_views', ()) if 'bundle_policy' in v}
        if len(policies) != 1:
            raise ValueError('MIXED_VIEW_BUNDLE_POLICIES_NOT_IMPLEMENTED')
        algorithms['view_bundle'] = next(iter(policies))
        from score_data_generator.notation.instrumental_views import POLICY, IDENTITY_POLICY
        if POLICY in policies:
            if any((not p.get('score_views') or any((v.get('bundle_policy') != {'policy_id': POLICY} for v in p['score_views'])) for p in parents)):
                raise ValueError('MIXED_INSTRUMENTAL_BUNDLE_RUN_NOT_IMPLEMENTED')
            algorithms['source_music_identity'] = IDENTITY_POLICY
    if parents and all(('composition' in p for p in parents)):
        algorithms = {'dispatch': 'composable-music-v1', 'parent_bindings_sha256': canonical_sha256([p['composition'] for p in parents]), 'execution': algorithms['execution'], 'degradation': algorithms['degradation'], 'mei': CURRENT_ALGORITHMS['mei'], 'render': CURRENT_ALGORITHMS['render'], 'visual_truth': CURRENT_ALGORITHMS['visual_truth'], 'staff': CURRENT_ALGORITHMS['staff'], 'planning': CURRENT_ALGORITHMS['planning'], 'composition': 'composable-music-v1', 'score_contract': CURRENT_ALGORITHMS['score_contract'], **({'view_bundle': algorithms['view_bundle']} if algorithms.get('view_bundle') == 'instrumental-all-parts-v2' else {})}
        for p in parents:
            from score_data_generator.notation.music_features import engraving_key
            p['engraving_key'] = engraving_key(p, binding, algorithms['render'])
    if any((any((key in p.get('intent', {}).get('page_layout', {}) or any((key in view.get('page_layout', {}) for view in p.get('score_views', ()))) for key in ('part_label_display', 'tempo_presentation'))) for p in parents)):
        algorithms['document_presentation'] = 'document-presentation-v1'
    if parents and all(('composition' in p for p in parents)):
        from score_data_generator.notation.measure_repeats import selected_v2, V2_ALGORITHM
        if any((selected_v2(p.get('intent', {}).get('measure_repeats')) for p in parents)):
            algorithms['measure_repeats'] = V2_ALGORITHM
        from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2, V2_ALGORITHM as BEAT_ALGORITHM
        if any((beat_v2(p.get('intent', {}).get('beat_repeats')) for p in parents)):
            algorithms['beat_repeats'] = BEAT_ALGORITHM
        if any(('rhythm_slash' in p.get('intent', {}) for p in parents)):
            algorithms['rhythm_slash'] = 'rhythm-slash-v1'
    if any(('technique_text' in p.get('intent', {}).get('page_layout', {}) or any(('technique_text' in v.get('page_layout', {}) for v in p.get('score_views', ()))) for p in parents)):
        from score_data_generator.notation.technique_presentation import POLICY, CORRIDOR_POLICY
        policies = {page['technique_text']['policy_id'] for p in parents for page in (p.get('intent', {}).get('page_layout', {}), *(v.get('page_layout', {}) for v in p.get('score_views', ()))) if 'technique_text' in page}
        algorithms['technique_text'] = CORRIDOR_POLICY if CORRIDOR_POLICY in policies else POLICY
    if corrected_state_display:
        from score_data_generator.core.state_display import ALGORITHMS as STATE_DISPLAY_ALGORITHMS
        algorithms.update(STATE_DISPLAY_ALGORITHMS)
        from score_data_generator.notation.music_features import engraving_key
        for parent in parents:
            if 'composition' in parent:
                parent['engraving_key'] = engraving_key(parent, binding, algorithms['render'])
    from score_data_generator.notation.final_slur import REALIZED_GUITAR_SLUR_ALGORITHM, realized_guitar_slur_policy
    if any((realized_guitar_slur_policy(p.get('intent', {}).get('tablature', {}).get('harmony_chart'), strategy=p.get('intent', {}).get('composition_strategy') if 'tablature' in p.get('intent', {}) else None) is not None for p in parents)):
        algorithms['guitar_slur_layout'] = REALIZED_GUITAR_SLUR_ALGORITHM
    from score_data_generator.notation.music_features import selected_layout_algorithms
    from score_data_generator.notation.guitar_surface import joint_selected, JOINT_POLICY
    for parent in parents:
        algorithms.update(selected_layout_algorithms(parent['intent'], parent.get('score_views', ())))
    if any((joint_selected(p.get('intent', {}).get('tablature', {}).get('harmony_chart')) for p in parents)):
        algorithms['guitar_joint_selection'] = JOINT_POLICY
    return {'schema_version': 'sdg_factory_plan', 'root_seed': request.content['root_seed'], 'families': list(dict.fromkeys((p['family'] for p in parents))), 'requested_parents': len(parents), 'parents': parents, 'variants': ['clean'], 'resource_binding': deepcopy(binding), 'algorithms': algorithms, 'budgets': deepcopy(budgets), 'projected_counts': counts, 'font_mode': request.content['fonts']['mode'], 'target_quotas': dict(sorted(quotas.items())), 'capture_quotas': {}, 'development_view': {'training_admitted': False, 'image_only_model': 'NOT_IMPLEMENTED'}, 'generation_request': request.as_mapping(), 'generation_request_id': request.request_id, 'repair_sources': deepcopy(repairs)}


def compile_generation_plan(binding, request, *, repair_sources=()):
    request = (GenerationRequest.from_canonical_mapping(request.content)
        if isinstance(request, GenerationRequest) else GenerationRequest.from_mapping(request))
    plan = FactoryPlan(_content(request, binding, list(repair_sources)))
    if len(canonical_json_bytes(plan.as_mapping())) > request.content["budgets"]["max_plan_metadata_bytes"]:
        raise ValueError("ACTUAL_PLAN_METADATA_BYTE_BUDGET")
    return plan


def validate_plan(plan):
    c = plan.content
    if "print_allocation" in c:
        from .print_allocation import validate_print_allocation
        validate_print_allocation(plan)
        return
    if "job_batch" in c:
        from .job_plan import validate_job_batch
        validate_job_batch(plan)
        return
    try:
        request = GenerationRequest.from_canonical_mapping(c["generation_request"])
        from score_data_generator.core.state_display import algorithms_selected
        expected = _content(request, c["resource_binding"], c["repair_sources"],
            corrected_state_display=algorithms_selected(c['algorithms']))
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("CORE_V4_PLAN_SCHEMA_MISMATCH") from exc
    if canonical_sha256(expected) != canonical_sha256(c):
        raise ValueError("CORE_V4_REQUEST_COMPILATION_BINDING_MISMATCH")
    if len(canonical_json_bytes(plan.as_mapping())) > request.content["budgets"]["max_plan_metadata_bytes"]:
        raise ValueError("ACTUAL_PLAN_METADATA_BYTE_BUDGET")


def parent_chunks(plan):
    """Bounded metadata batches; no native/image allocations at planning time."""
    size = plan.content["budgets"]["metadata_chunk_parents"]
    parents = plan.content["parents"]
    for offset in range(0, len(parents), size):
        yield tuple(parents[offset:offset + size])


def resolve_request_parents(request):
    """Pure concrete selections, without resources, composition or rendering."""
    request = GenerationRequest.from_canonical_mapping(request.content) if isinstance(request, GenerationRequest) else GenerationRequest.from_mapping(request)
    return deepcopy(_parents(request))
