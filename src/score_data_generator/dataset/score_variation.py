"""Portable reconstruction of the selected variation and component authority."""
from .contract import require
from score_data_generator.notation.score_variation import plan, kind_for, compiled


def _expected_plan(selection, kind, count, meter, voices, *, pickup=False, music_context=None):
    """Memoize only this reader's exact rule-plan calculation in its operation.

    The observed source is compared afresh below. No producer result or source
    validation receipt enters this namespace, and a fresh operation recomputes.
    """
    from score_data_generator.notation.rule_sampling import selected as rule_selected
    if not rule_selected(selection):
        return plan(selection, kind, count, meter, voices,
            pickup=pickup, music_context=music_context)
    from score_data_generator.contracts.json_codec import canonical_json_bytes
    from .validation_session import operation_computation_result
    def inputs():
        return dict(selection=selection, kind=kind, count=count, meter=list(meter),
            voices=[list(voice) for voice in voices], pickup=pickup, music_context=music_context)
    snapshot = inputs()
    frozen = canonical_json_bytes(snapshot)
    def unchanged():
        require(canonical_json_bytes(inputs()) == frozen, 'SCORE_VARIATION_PLAN_INPUT_CHANGED')
    def compute():
        result = plan(selection, kind, count, meter, voices,
            pickup=pickup, music_context=music_context)
        unchanged()
        return result
    result, _ = operation_computation_result('dataset.score_variation.expected_rule_plan',
        'complete_plan_inputs_v1', snapshot, compute)
    unchanged()
    return result


def _expected_compiled(music, family):
    """Reuse this reader's component calculation, never its source comparison."""
    from score_data_generator.notation.rule_sampling import selected as rule_selected
    if not rule_selected(music.get('score_variation')):
        return compiled(music, family)
    from .validation_session import operation_computation_result
    # Preserve the owner's comparison/error order through canonical JSON,
    # whose object-key sorting would otherwise reorder compiled components.
    def compute():
        return [[path, value] for path, value in compiled(music, family).items()]
    rows, _ = operation_computation_result('dataset.score_variation.expected_compiled_rule_components',
        'complete_music_family_inputs_v1', dict(music=music, family=family), compute)
    return dict(rows)


def validate_source(source):
    selected = source.get('score_variation')
    if selected is None:
        return None
    require(type(selected) is dict, 'SCORE_VARIATION_PLAN')
    voices = [(v['voice_id'], v.get('role', 'kit_upper' if v['number'] == 1 else 'kit_kick')) for v in source['voices']]
    # Full selection remains bound on a projected part; the full authority is
    # separately validated by the reader before projection comparison.
    projected = source.get('view_projection') is not None
    if projected:
        require(all(v in {b['voice_id'] for b in selected['bars']} for v, _ in voices), 'SCORE_VARIATION_VIEW_VOICES')
        return {'status': 'PROJECTED_PLAN_BOUND_TO_FULL_AUTHORITY'}
    # Role motion, tonal spelling and advanced sonorities all describe the
    # same musical pitch. An octave line changes the printed octave only.
    # The inverse checks the entire display plan and replays its projection.
    if 'piano_display_plan' in source:
        from .piano_display import music_source
        source = music_source(source)
        selected = source['score_variation']
    count = len(source['measures']); first = source['state_timeline'][0]
    meter = (first['meter_count'], first['meter_unit'])
    policy = source.get('polyphony', {}).get('policy')
    kind = kind_for(source['family'], policy)
    from score_data_generator.notation.metric_rhythm import pickup_selected
    pickup = pickup_selected(source)
    music_context = None
    from score_data_generator.notation.tonal_grammar import selected as tonal_selected
    if selected['policy'].get('sampling', {}).get('prepared_suspension_policy') is not None:
        grammar = source['grammar_plan']['policy']
        music_context = dict(instrumentation=source['instrumentation'],
            concert_fifths=[first['concert_key_fifths']],
            grammar={k: grammar[k] for k in ('mode','minor_policy','key_changes')})
    elif tonal_selected(selected['policy']):
        # Every functional form checks the spelling of a 4–3 suspension.
        # Rebuild this from the grammar; never infer a default major scale.
        grammar = source['grammar_plan']['policy']
        music_context = dict(grammar={k: grammar[k] for k in ('mode','minor_policy')})
    expected = _expected_plan(selected['policy'], kind, count, meter, voices,
        pickup=pickup, music_context=music_context)
    require(selected == expected, 'SCORE_VARIATION_RECONSTRUCTED_PLAN')
    if kind == 'kit':
        from score_data_generator.notation.difficulty import selected as difficulty_selected
        from score_data_generator.notation.rule_sampling import selected as rule_selected
        from score_data_generator.notation.score_variation import stream
        require(source['percussion_groove']['phrase_distribution']=={
            'policy_id':'role-aware-phrase-distribution-v1','level':selected['policy']['level'],
            'variation_seed': stream(selected['policy'],kind,count,'rhythm') % 16 if 'batch' in selected['policy'] or rule_selected(selected)
                else selected['policy']['variation_seed'] % 16 if difficulty_selected(selected['policy'])
                else selected['policy']['variation_seed']},'SCORE_VARIATION_KIT_COMPONENT')
    if kind != 'kit':
        music = {'score_variation': selected['policy'], 'measure_counts': [count], 'meters': [list(meter)],
            'polyphony': policy, 'harmony':source.get('structured_harmony',{}).get('policy',{}),
            'instrumentation': {'parts': [{'part_id': v['part_id'], 'role': v['role'], 'instrument_id':
                next(p['instrument_id'] for p in source['parts'] if p['part_id'] == v['part_id'])}
                for v in source['voices']]}}
        from score_data_generator.notation.music_development import selected as development_selected
        from score_data_generator.notation.instrument_profiles import RESOURCE_PROFILE
        if development_selected(selected) or source.get('instrumentation', {}).get('range_profile') == RESOURCE_PROFILE:
            # The selected range profile is authority, not just the instrument
            # name. In particular the explicit cello profile differs from v1.
            if source.get('instrumentation') is not None:
                music['instrumentation'] = source['instrumentation']
            else:
                music.pop('instrumentation')
        if pickup:
            grammar = source['grammar_plan']['policy']
            duration = grammar['pickup_duration']
            music['grammar'] = {'metric_rhythm': {'policy_id': grammar['metric_rhythm']['policy_id']},
                'pickup_duration': [duration['numerator'], duration['denominator']],
                'meter_timeline': grammar['meter_timeline']}
        if tonal_selected(selected):
            grammar = source['grammar_plan']['policy']
            music['concert_fifths'] = [first['concert_key_fifths']]
            music['grammar'] = {k: grammar[k] for k in ('mode', 'minor_policy', 'key_changes')}
        from score_data_generator.notation.planned_ottava import selected as ottava_selected, annotation
        if ottava_selected(source.get('musical_notation')):
            music['notation'] = annotation(source['musical_notation'])
        from score_data_generator.notation.guitar_chart import register_selected, realization_selected as rhythm_selected
        from score_data_generator.notation.guitar_surface import selected as surface_selected
        chart=(source.get('tablature') or {}).get('harmony_chart')
        if chart is not None and rhythm_selected(chart['policy']) and (register_selected(chart['policy']) or surface_selected(chart['policy'])):
            # Reconstruct the same optional chord-register authority from public
            # source meaning. The original harmonic request's target index is
            # irrelevant here; only its actual selected kind/part reserves range.
            music['instrumentation']=source['instrumentation']
            music['tablature']={'harmony_chart':chart['policy']}
            music['techniques']={'harmonics':source.get('instrument_techniques',{}).get('harmonics',[])}
        for path, value in _expected_compiled(music, source['family']).items():
            if path.startswith('grammar.'):
                observed = source['grammar_plan']['policy'].get(path.split('.')[1])
            elif path == 'notation':
                observed = dict(source.get('musical_notation',{}))
                if 'policy_id' in observed:
                    observed['policy']=observed.pop('policy_id')
                if 'attachments' in observed:
                    observed['attachments']=dict(observed['attachments'])
            elif path == 'harmony':
                observed = source.get('structured_harmony', {}).get('policy')
            else:
                observed = source.get(path, {}).get('policy')
            require(observed == value, 'SCORE_VARIATION_COMPILED_COMPONENT:'+path)
    from .difficulty import validate as validate_difficulty
    observed = validate_difficulty(source)
    from .tonal_grammar import validate as validate_tonal
    tonal = validate_tonal(source)
    from .music_development import validate as validate_development
    development = validate_development(source)
    from .advanced_tonality import validate as validate_advanced
    advanced=validate_advanced(source)
    from .phrase_texture import observe
    phrases=observe(source)
    from score_data_generator.notation.role_motion import selected as role_selected
    roles=None
    if role_selected(selected):
        from .role_motion import observe as observe_roles
        roles=observe_roles(source)
    return {'status': 'SOURCE_COMPONENT_PLAN_RECONSTRUCTED', 'policy_id': selected['policy']['policy_id'],
        **({'tonal_observation': tonal} if tonal is not None else {}),
        **({'development_observation': development} if development is not None else {}),
        **({'advanced_observation': advanced} if advanced is not None else {}),
        **({'phrase_observation': phrases} if phrases is not None else {}),
        **({'role_motion_observation': roles} if roles is not None else {}),
        **({'difficulty_observation': observed} if observed is not None else {})}


def validate_requested(source, semantic, selection):
    require((selection is not None) == ('score_variation' in source), 'SCORE_VARIATION_REQUEST_SELECTION')
    if selection is not None:
        require(source['score_variation']['policy'] == selection
            and semantic.get('score_variation') == source['score_variation'], 'SCORE_VARIATION_REQUEST_SOURCE_BINDING')
        validate_source(source)
