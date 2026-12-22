"""Public rule-sampling request builder; all musical realization stays shared."""
from copy import deepcopy
from score_data_generator.notation.capability_routing import policy_for, MIXED_POLICY, resolve
from score_data_generator.notation.rule_sampling import POLICY, LONG_POLICY, TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY
from .capability_request import build_request as routed_request


def build_request(logical_family, difficulty, *, root_seed, seed_index=0, candidate_index=0, meter=None, parts=None, all_parts=False, capture=None, budgets=None, policy_id=POLICY, body_measures=None, primary_pages=None, music_style=None, concert_fifths=0, mode='major', minor_policy='natural', advanced_harmony=None, variety=None):
    selection = {'policy_id': policy_for(logical_family), 'logical_family': logical_family}
    if parts is not None:
        selection['parts'] = deepcopy(parts)
    route = resolve(selection)
    meter = list(meter or ((4, 4) if seed_index % 2 == 0 else (6, 8)))
    from score_data_generator.notation.capability_routing import validate_skeleton
    if music_style is not None:
        from score_data_generator.notation.tonal_grammar import STYLES
        from score_data_generator.notation.advanced_tonality import STYLES as ADVANCED_STYLES
        if policy_id not in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) or music_style not in (ADVANCED_STYLES if advanced_harmony is not None else STYLES):
            raise ValueError('RULE_REQUEST_EXPLICIT_TONAL_SELECTION_REQUIRED')
    elif policy_id in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) or (concert_fifths, mode, minor_policy) != (0, 'major', 'natural'):
        raise ValueError('RULE_REQUEST_EXPLICIT_TONAL_SELECTION_REQUIRED')
    if policy_id not in (VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) and (advanced_harmony is not None) != (policy_id == ADVANCED_POLICY):
        raise ValueError('RULE_REQUEST_EXPLICIT_ADVANCED_SELECTION_REQUIRED')
    if (variety is not None) != (policy_id in (VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY)):
        raise ValueError('RULE_REQUEST_VARIETY_SELECTION')
    validate_skeleton(route, grade=difficulty, meter=meter, measures=body_measures if policy_id in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) else 8, rule_selection={'policy_id': policy_id, 'body_measures': body_measures, 'primary_pages': primary_pages, 'logical_family': logical_family} if policy_id in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) else None)
    page = {'policy_id': 'printable-score-page-v1', 'profile': 'standard', 'length_mode': 'fixed', 'page_format': 'A4_portrait', 'raster_scale': 40, 'exact_breaks': [[2, 2, 2, 2]]}
    if logical_family.endswith('_piano') and difficulty in ('D4', 'D5'):
        page.update(piano_engraving={'policy_id': 'piano-beam-clearance-v1'}, adaptive_staff_gap={'policy_id': 'adaptive-staff-gap-v1', 'beam_staff_policy': 'source-owned-beam-staff-joint-v2'})
    music = dict(measure_counts=[8], meters=[meter], page_counts=[1], densities=['medium'], page_layout=page, score_variation=dict(policy_id=POLICY, logical_family=logical_family, difficulty=difficulty, seed_index=seed_index, candidate_index=candidate_index, harmony_mode='auto'), time_controls=[dict(kind='tempo', measure_index=1, beat_unit=4, beat_dots=0, bpm=96, text='Moderato')])
    if policy_id in (LONG_POLICY, TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY):
        from score_data_generator.notation.rule_sampling import validate_length
        music['score_variation'].update(policy_id=policy_id, body_measures=body_measures, primary_pages=primary_pages)
        if policy_id in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY):
            music['score_variation']['music_style'] = music_style
        if advanced_harmony is not None:
            music['score_variation']['advanced_harmony'] = deepcopy(advanced_harmony)
        if policy_id in (VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY):
            music['score_variation']['variety'] = deepcopy(variety)
        validate_length(music['score_variation'], body_measures)
        music['measure_counts'] = [body_measures]
        page['exact_breaks'] = []
    elif policy_id != POLICY or body_measures is not None or primary_pages is not None:
        raise ValueError('RULE_REQUEST_EXPLICIT_LONG_SELECTION_REQUIRED')
    if logical_family == 'two_voice_drum_kit':
        music['percussion'] = dict(policy_id='phrase-aware-drum-grooves-v1', sticking=False, measured_roll=False, toms=True)
        if difficulty in ('D3', 'D4', 'D5'):
            from score_data_generator.notation.rule_music import normalize
            from score_data_generator.notation.rule_sampling import address, choose
            selected = normalize(music['score_variation'], root_seed=root_seed, canonical=False)
            bar = choose(address(selected, 'expression', 'technique', 'snare'), (2, 3, 4))
            music['percussion']['technique_plan'] = dict(policy_id='unpitched-technique-plan-v1', occurrences=[dict(id='snare_color', measure_index=bar, voice_id='voice_1_1', instrument_id='snare', attack_index=0, technique=choose(address(selected, 'expression', 'technique', 'snare_color'), ('ghost', 'rimshot')))])
            music['percussion']['grace_plan'] = dict(policy_id='unpitched-grace-plan-v1', occurrences=[dict(measure_index=6, snare_attack_index=0, kind='flam'), dict(measure_index=7, snare_attack_index=0, kind='drag')])
    else:
        music.update(composition={'policy_id': 'composable-music-v1'}, concert_fifths=[concert_fifths], navigation='none', register_profiles=['normal'], rest_plan='none', textures=['broken_chord_bass' if logical_family.endswith('_piano') else 'roles'], harmony={'display': False}, part_counts=[len(route.parts)], views=dict(part_indices=[], page_count=1, compress_rests=False, written_policy='written', parent_count=None))
        music['grammar'] = dict(policy_id='planned-tonal-rhythm-v1', beat_groups=[3, 3] if meter == [6, 8] else [1] * meter[0], key_changes=[], meter_timeline={'policy_id': 'bar-meter-timeline-v3', 'changes': []}, state_context={'policy_id': 'pitched-state-context-v1', 'clef_changes': [], 'ties': []}, tonal_context={'policy_id': 'tonal-sections-v2', 'modulations': []})
        if policy_id in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY):
            music['grammar'].update(mode=mode, minor_policy=minor_policy)
        if advanced_harmony is not None:
            music['grammar']['tonal_context']['policy_id'] = 'tonal-sections-v3'
        if logical_family == 'grouped_piano':
            music['polyphony'] = {'policy_id': 'rule-planned-piano-textures-v1'}
            if policy_id in (PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY):
                from score_data_generator.notation.phrase_texture import PIANO_POLICY
                music['polyphony'] = dict(policy_id=PIANO_POLICY, piano_voice_count=4 if variety['piano_inner_voice'] else 3)
            music['grammar']['continuity'] = dict(policy_id='role-aware-phrase-continuity-v3', phrase_measures=2, register_radius=12)
        elif logical_family == 'sustained_piano':
            music['polyphony'] = {'policy_id': 'sustained-piano-polyphony-v3'}
            music['grammar'] = dict(policy_id='planned-tonal-rhythm-v1', mode='major', style='naturalistic', tuplet_presentation={'number_format': 'ratio', 'bracket': 'visible', 'beam_subdivision': 0})
            music['harmony'] = {'display': False, 'qualities': ['major', 'minor', 'dominant7'], 'slash_bass': True}
        elif logical_family == 'wind_string_trio':
            music['instrumentation'] = dict(policy_id='declarative-instruments-register-v3', preset='custom', parts=[dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in route.parts])
        elif logical_family == 'mixed_chamber_six':
            music['instrumentation'] = dict(policy_id='declarative-instruments-v1', preset='chamber_orchestra', parts=[dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in route.parts])
        if all_parts:
            if len(route.parts) < 2:
                raise ValueError('RULE_REQUEST_ORIGINAL_PARTS_COUNT')
            music['views'].update(part_indices=list(range(1, len(route.parts) + 1)), bundle_policy={'policy_id': 'instrumental-all-parts-v2'})
        if logical_family == 'fretted_guitar':
            music['tablature'] = {'policy_id': 'modern-string-tab-v1', 'parts': [{'part_id': route.parts[0].part_id, 'capo_fret': 0, 'max_fret': 12}]}
            music['views']['tab_part_indices'] = [1]
            if policy_id in (TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY):
                music['tablature'].update(policy_id='modern-string-tab-v2', chord_diagrams=False, harmony_chart=dict(policy_id='guitar-harmony-chart-v2' if policy_id == FUNCTIONAL_POLICY else 'guitar-harmony-chart-v1', kind='guitar_lead_sheet', part_id=route.parts[0].part_id, diagram_measures=[1], label_mode='concert', optional_fifth=False))
            if difficulty in ('D3', 'D4', 'D5'):
                from score_data_generator.notation.rule_music import normalize, fretted_harmonic_measure
                from score_data_generator.notation.rule_sampling import address, choose
                selected = normalize(music['score_variation'], root_seed=root_seed, canonical=False)
                part = route.parts[0].part_id
                music['tablature']['policy_id'] = 'modern-string-tab-v2'
                music['tablature']['chord_diagrams'] = False
                music['tablature']['instructions'] = dict(policy_id='fretted-instructions-v1', part_id=part, occurrences=[dict(id='finger_' + str(bar), kind='finger', value=choose(address(selected, 'expression', 'technique', 'finger', bar), tuple('pima')), start=dict(measure_index=bar, voice_number=1, event_index=0, note_index=0)) for bar in (1, 3, 5) if policy_id not in (LONG_POLICY, TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) or bar <= body_measures])
                music['techniques'] = dict(policy_id='instrument-techniques-v2', harmonics=[dict(part_id=part, kind='natural_octave', measure_index=fretted_harmonic_measure(selected), event_index=0, note_index=0)])
        if logical_family == 'mixed_chamber_eight':
            music['page_layout']['part_labels'] = dict(policy_id='mixed-instrument-part-labels-v1', parts=[dict(part_id=p.part_id, ordinal=i + 1, label='Violin ' + ('I', 'II')[i], abbreviation='Vln. ' + ('I', 'II')[i]) for i, p in enumerate(route.parts[3:5])])
        if logical_family == 'string_quartet':
            from score_data_generator.notation.part_labels import repeated_string_labels
            labels = repeated_string_labels([dict(part_id=p.part_id, instrument_id=p.instrument_id)
                for p in route.parts])
            if labels is not None:
                music['page_layout']['part_labels'] = labels
            if difficulty in ('D3', 'D4', 'D5'):
                from score_data_generator.notation.rule_music import normalize
                from score_data_generator.notation.rule_sampling import address, choose
                selected = normalize(music['score_variation'], root_seed=root_seed, canonical=False)
                from score_data_generator.notation.instrument_techniques import BOWED_STRINGS
                playable = [p.part_id for p in route.parts if p.instrument_id in BOWED_STRINGS]
                if not playable:
                    raise ValueError('QUARTET_BOWING_RESOURCE_REQUIRED')
                part = choose(address(selected, 'expression', 'technique', 'string_part'), playable)
                music['techniques'] = dict(policy_id='instrument-techniques-v2', states=[dict(part_id=part, measure_index=2, axis='bowing_mode', value='pizzicato'), dict(part_id=part, measure_index=4, axis='bowing_mode', value='arco')], bowings=[dict(part_id=part, measure_index=1 if policy_id in (LONG_POLICY, TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY, VARIED_POLICY, PHRASE_POLICY, ROLE_POLICY, FUNCTIONAL_POLICY) and body_measures == 4 else 5, direction=choose(address(selected, 'expression', 'technique', 'bow'), ('up', 'down')))])
    if (policy_id == FUNCTIONAL_POLICY and variety.get('selection_mode') is not None
            and route.wire_family == 'ensemble_score_bounded' and len(route.parts) > 1
            and music_style != 'strict-four-part-v1'):
        from score_data_generator.notation.instrument_profiles import RESOURCE_PROFILE
        music['instrumentation'] = dict(policy_id='declarative-instruments-v1', preset='custom',
            range_profile=RESOURCE_PROFILE,
            parts=[dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in route.parts])
    result = routed_request(selection, root_seed=root_seed, music=music, fonts={'mode': 'one', 'ids': ['bravura']}, capture=capture or {'mode': 'none'}, budgets=budgets or dict(max_parents=1, max_clean_pages=16, max_images=32, max_pages_per_parent=4, max_workers=1, max_attempts=1, max_retries=0, max_layout_attempts=6, max_payload_bytes=134217728, max_worker_buffer_bytes=768000000, max_image_pixels=4500000, max_total_score_pixels=144000000 if route.policy_id == MIXED_POLICY else 72000000))
    if policy_id in (ROLE_POLICY, FUNCTIONAL_POLICY) and logical_family == 'string_quartet' and ('techniques' in music):
        from score_data_generator.notation.rule_music import normalize, plan
        from score_data_generator.notation.score_variation import voice_rows
        family = result['families'][0]
        concrete = family['music']
        resolved = normalize(concrete['score_variation'], root_seed=root_seed, canonical=False)
        rows = plan(resolved, 'wind', body_measures, meter, voice_rows(family['family'], concrete),
                    music_context=concrete)['bars']
        declarations = concrete['instrumentation']['parts']
        for bow in concrete['techniques']['bowings']:
            voice = 'voice_' + str(next((i for i, p in enumerate(declarations, 1) if p['part_id'] == bow['part_id']))) + '_1'
            eligible = {r['measure_index'] for r in rows if r['voice_id'] == voice and r['activity'] != 'silence' and (r['measure_index'] == 1 or r['measure_index'] >= 4)}
            candidates = [bow['measure_index']] + [m for m in range(4, body_measures + 1) if m != bow['measure_index']]
            target = next((m for m in candidates if m in eligible), None)
            if target is None:
                raise ValueError('NO_FEASIBLE_DOMAIN:automatic_bowing_planned_attack')
            bow['measure_index'] = target
    return result


def with_fretted_bend(request, source):
    """Choose a legal existing attack, then return a normal public request.

    The bend is an annotation on the reserved source, not pitch replacement.
    Fret occupancy and every held tie remain owned by modern-string-tab-v2.
    The caller must compile and verify the returned request before rendering.
    """
    from fractions import Fraction
    from score_data_generator.notation.rule_music import normalize
    from score_data_generator.notation.rule_sampling import address, choose
    from score_data_generator.notation.string_positions import tie_predecessors
    result = deepcopy(request)
    music = result['families'][0]['music']
    selected = normalize(music['score_variation'], root_seed=result['root_seed'], canonical=False)
    if (selected['sampling']['logical_family'] != 'fretted_guitar'
            or source.get('score_variation', {}).get('policy') != selected
            or source.get('tablature', {}).get('policy_id') != 'modern-string-tab-v2'
            or 'bends' in music['tablature']):
        raise ValueError('RULE_FRETTED_ANNOTATION_SOURCE_OR_AUTHORITY')
    assignments = {r['note_id']: r for r in source['tablature']['assignments']}
    tied = tie_predecessors(source)
    unavailable = set(tied) | set(tied.values()) | {
        r['note_id'] for r in source.get('instrument_techniques', {}).get('harmonics', [])}
    voices = {v['voice_id']: v for v in source['voices']}
    q = lambda x: Fraction(x['numerator'], x['denominator'])
    candidates = []
    for e in sorted(source['events'], key=lambda e: (e['measure_index'], q(e['onset']), e['voice_id'])):
        if q(e['duration']) < Fraction(1, 8):
            continue
        attacks = sorted((x for x in source['events'] if x['voice_id'] == e['voice_id']
            and x['measure_index'] == e['measure_index'] and x['notes']), key=lambda x: q(x['onset']))
        for i, n in enumerate(e['notes']):
            if n['note_id'] not in unavailable and assignments[n['note_id']]['fret'] > 0:
                candidates.append(dict(part_id=voices[e['voice_id']]['part_id'],
                    voice_number=voices[e['voice_id']]['number'], measure_index=e['measure_index'],
                    event_index=attacks.index(e), note_index=i))
    anchor = choose(address(selected, 'expression', 'technique', 'eligible_bend'), candidates)
    music['tablature']['bends'] = dict(policy_id='fretted-tie-chain-bend-v2', occurrences=[dict(
        **anchor, kind='prebend_release', amount_semitones=1)])
    return result


def with_eligible_harmonic_targets(request):
    """Opt in only from the new automatic resolver, after legacy resolution.

    The reserved harmonic measure and kind stay fixed. Actual leaf eligibility
    belongs to the common harmonic owner after rhythmic/tie planning.
    """
    result = deepcopy(request)
    music = result['families'][0]['music']
    variation = music.get('score_variation', {})
    if (variation.get('policy_id') != FUNCTIONAL_POLICY
            or variation.get('logical_family') != 'fretted_guitar'):
        return result
    technique = music.get('techniques')
    if technique is None or not technique.get('harmonics'):
        return result
    from score_data_generator.notation.harmonics import TARGET_POLICY
    if technique.get('policy_id') != 'instrument-techniques-v2':
        raise ValueError('AUTOMATIC_HARMONIC_SELECTOR_AUTHORITY')
    for row in technique['harmonics']:
        if (set(row) != {'part_id','kind','measure_index','event_index','note_index'}
                or row['event_index'] != 0 or row['note_index'] != 0):
            raise ValueError('AUTOMATIC_HARMONIC_SELECTOR_AUTHORITY')
        row.pop('event_index'); row.pop('note_index')
        row['target_policy'] = TARGET_POLICY
    return result


def with_procedural_guitar_chart(request):
    """The v5 automatic caller alone opts into the explicit finite v3 domain."""
    result=deepcopy(request)
    music=result['families'][0]['music']
    selected=music.get('score_variation',{})
    if (selected.get('policy_id')!=FUNCTIONAL_POLICY
            or selected.get('logical_family')!='fretted_guitar'):
        return result
    chart=music.get('tablature',{}).get('harmony_chart')
    if chart is None:return result
    if chart.get('policy_id')!='guitar-harmony-chart-v2':
        raise ValueError('AUTOMATIC_GUITAR_PROCEDURAL_CHART_AUTHORITY')
    from score_data_generator.notation.guitar_chart import REGISTER_POLICY
    chart['policy_id']='guitar-harmony-chart-v3'
    chart['register_selection']=REGISTER_POLICY
    return result
