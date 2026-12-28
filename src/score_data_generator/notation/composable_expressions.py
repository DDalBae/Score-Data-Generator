"""Closed common expression eligibility and exact source ownership.

Omission retains the existing common point allocator. An explicit plan selects
existing attacks by role and position. This portable conjunction validates the
declaration and its source result without generating music or rendering symbols.
"""
from score_data_generator.notation.variation_context import form_graph
from collections import Counter

POLICY = 'common-pitched-notation-v1'
ALGORITHM = 'common-pitched-point-expressions-v1'
TARGETS = frozenset({'dynamic:p','dynamic:mf','dynamic:f',
    'articulation:staccato','articulation:tenuto','articulation:accent'})
STAGE = {'stage_id':'expressions','algorithm':ALGORITHM,'owner':'composition.common_expressions',
    'requires':['events'],'produces':['notation_controls']}


def source_notation_bars(source):
    """Use one horizon for decoding and validating the same source."""
    from .sectional_form import selected_v2
    from .beat_repeats import selected_v2 as beat_chain
    from .rhythm_section import timed_band
    repeats = source.get('beat_repeats')
    section = source.get('rhythm_section')
    count = len(source.get('measures', ()))
    policy = section.get('policy') if type(section) is dict else None
    if ('composition_strategy' in source or selected_v2(source)
            or type(repeats) is dict and beat_chain(repeats.get('policy'))
            or timed_band(policy) and policy['form_measures'] == count):
        return count
    return 8


def stage_for(notation):
    from .attachment_plan import selected, ALGORITHM
    if selected(notation):
        return {**STAGE, 'algorithm': ALGORITHM, 'owner': 'composition.common_notation'}
    if 'symbol_plan' in notation:
        return {**STAGE, 'algorithm': notation['symbol_plan']['policy_id'], 'owner':'composition.common_notation'}
    if 'occurrence_plan' in notation:
        return {**STAGE, 'algorithm': notation['occurrence_plan']['policy_id'], 'owner': 'composition.common_notation'}
    if 'combination_policy' in notation:
        return {**STAGE, 'algorithm':notation['combination_policy']['policy_id'], 'owner':'composition.common_notation'}
    if notation.get('targets') == ['pedal:span']:
        return {**STAGE, 'algorithm':'common-pitched-notation-v1', 'owner':'composition.musical_notation'}
    return {**STAGE, 'algorithm':notation["expression_plan"]["policy_id"]} if 'expression_plan' in notation else STAGE


def check_selection(value, *, phrase_piano=False, measure_count=8):
    """Check raw or normalized request data without silently selecting defaults."""
    from .occurrences import selected as occurrence_selected, check_selection as check_occurrences
    if occurrence_selected(value):
        check_occurrences(value, measure_count=measure_count)
        return
    from .planned_ottava import selected, check_selection as check_ottava
    if selected(value):
        check_ottava(value, measure_count=measure_count)
        return
    if phrase_piano:
        from .phrase_piano import check_notation
        check_notation(value)
        return
    from .expression_plan import CONTEXT_POLICIES, RESOURCE_CONTEXT, RESOURCE_POINTS
    contextual=type(value) is dict and value.get('expression_plan',{}).get('policy_id') in CONTEXT_POLICIES
    contextual_targets={'breath:comma','pedal:span','relation:slur'} if contextual else set()
    if type(value) is dict and 'expression_plan' in value and not contextual:
        from .phrase_expression import LEVEL_TARGETS
        contextual_targets |= LEVEL_TARGETS
    if type(value) is dict and value.get('expression_plan',{}).get('policy_id') == RESOURCE_CONTEXT:
        contextual_targets |= RESOURCE_POINTS
    if type(value) is dict and 'symbol_plan' in value:
        from .context_symbols import normalize
        normalize(value['symbol_plan'])
        if not contextual or value['expression_plan']['policy_id'] != RESOURCE_CONTEXT:
            raise ValueError('CONTEXT_SYMBOL_RESOURCE_EXPRESSION_REQUIRED')
    if (type(value) is not dict or set(value)-{'policy','targets','joints','spans','fingering','attachments','expression_plan','symbol_plan'}
            or value.get('policy')!=POLICY or type(value.get('targets')) is not list
            or not value['targets'] or any(type(t) is not str for t in value['targets'])
            or len(value['targets'])!=len(set(value['targets']))
            or not set(value['targets'])<=((TARGETS|{'hairpin:cres','hairpin:dim'} if 'expression_plan' in value else TARGETS)|contextual_targets)
            or type(value.get('joints',[])) is not list or value.get('joints',[])!=[]
            or type(value.get('spans',[])) is not list or value.get('spans',[])!=[]
            or value.get('fingering') is not None):
        raise ValueError('COMPOSABLE_EXPRESSION_SELECTION_SCOPE')
    attachments=value.get('attachments',{})
    if (type(attachments) is not dict or not set(attachments)<=set(value['targets'])
            or any(type(k) is not str or v!='event' or type(v) is not str for k,v in attachments.items())):
        raise ValueError('COMPOSABLE_EXPRESSION_EVENT_ATTACHMENT_REQUIRED')
    if 'expression_plan' in value:
        from .expression_plan import normalize_plan
        normalize_plan(value['expression_plan'], value['targets'], measure_count=measure_count)
        if attachments:
            raise ValueError('EXPRESSION_PLAN_NOTATION_OPTIONS')


def check_context(family, intent):
    """Only the existing planned grouped solo-piano frame gains this subset."""
    if 'notation' not in intent:
        return
    from .planned_ottava import selected as ottava_selected
    if ottava_selected(intent['notation']) and (family != 'piano_grand_staff' or not form_graph(intent.get('score_variation'))):
        raise ValueError('PLANNED_OTTAVA_VARIATION_CONTEXT')
    from .phrase_piano import selected as phrase_selected, check_context as check_phrase
    if phrase_selected(intent):
        check_phrase(family, intent)
        return
    from .sectional_form import selected_v2
    from .beat_repeats import selected_v2 as beat_v2, check_context as check_beat
    check_selection(intent['notation'], measure_count=intent['measure_count'] if selected_v2(intent) or beat_v2(intent.get('beat_repeats')) else 8)
    if beat_v2(intent.get('beat_repeats')) and family == 'lead_sheet':
        check_beat(family, intent)
        return
    from .sectional_form import selected as form_selected
    if form_selected(intent):
        from .metric_rhythm import check_context as check_metric
        check_metric(family, intent)
        return
    from .part_rhythm import selected, check_context as check_parts
    if selected(intent):
        check_parts(family, intent)
        return
    grammar = intent.get('grammar', {})
    poly = intent.get('polyphony', {})
    page = intent.get('page_layout', {})
    if family != 'piano_grand_staff' or intent.get('composition', {}).get('policy_id') != 'composable-music-v1' or grammar.get('meter_timeline', {}).get('policy_id') != 'bar-meter-timeline-v2' or (grammar.get('continuity', {}).get('policy_id') != 'role-aware-phrase-continuity-v3') or (grammar['continuity'].get('register_radius') != 12) or (poly.get('policy_id') != 'grouped-piano-accompaniment-v1') or (poly.get('piano_voice_count') != 3) or (poly.get('chord_size') != 3) or (type(intent.get('measure_count')) is not int) or (not 4 <= intent['measure_count'] <= 8) or ((intent.get('page_count'), intent.get('part_count'), 0) != (1, 1, 0)) or (intent.get('texture') != 'broken_chord_bass') or (intent.get('navigation') != 'none') or (intent.get('rest_plan') != 'none') or (intent.get('register_profile') != 'normal') or (page.get('policy_id') != 'printable-score-page-v1') or (page.get('profile') != 'standard') or (page.get('length_mode') != 'fixed') or (page.get('page_format') != 'A4_portrait'):
        raise ValueError('COMPOSABLE_EXPRESSION_PLANNED_PIANO_REQUIRED')
    if 'expression_plan' in intent['notation']:
        plan = intent['notation']['expression_plan']
        anchors = [row['anchor'] for row in plan['points']]
        anchors += [row[key] for row in plan['hairpins'] for key in ('start', 'end')]
        if any((row['measure_index'] > intent['measure_count'] for row in anchors)):
            raise ValueError('EXPRESSION_PLAN_MEASURE_ABSENT')


def check_source(source):
    """Recheck declaration, exact controls and actual event owners independently."""
    if hasattr(source,'as_mapping'):source=source.as_mapping()
    if (source.get('view_projection') or {}).get('kind') == 'compact_satb' and source.get('composition_strategy'):
        from score_data_generator.dataset.compact_satb import validate_compact_source
        source = validate_compact_source(source)
    if 'piano_display_plan' in source:
        from .piano_display import origin_source
        source = origin_source(source)
    if 'fingering_plan' in source:
        from .fingering_plan import origin_source
        source = origin_source(source)
    if source.get('composition',{}).get('policy_id')!='composable-music-v1':return
    stages=source['composition'].get('resolved_music',{}).get('stages',[])
    if 'piano_hand_plan' in source:
        from .piano_hand_plan import validate_source
        validate_source(source)
        expected = {'stage_id': 'piano_hand_plan', 'algorithm': 'piano-hand-plan-v1',
            'owner': 'notation.piano_hand_plan', 'requires': ['events'],
            'produces': ['piano_hand_assignments', 'piano_hand_groups']}
        if not stages or stages[-1] != expected or sum(row.get('stage_id') == 'piano_hand_plan' for row in stages) != 1:
            raise ValueError('PIANO_HAND_EXPRESSION_STAGE_ORDER')
        stages = stages[:-1]
    if source.get('ossia_plan') is not None:
        from .ossia import STAGE,validate_source
        validate_source(source)
        if not stages or stages[-1]!=STAGE or sum(r.get('stage_id')=='ossia' for r in stages)!=1:
            raise ValueError('OSSIA_EXPRESSION_STAGE_ORDER')
        stages=stages[:-1]
    if 'rhythm_slash' in source:
        expected = [{'stage_id':'rhythm_slash','algorithm':'rhythm-slash-v1','owner':'notation.rhythm_slash',
            'requires':['events'],'produces':['rhythm_instructions']}]
        if source['rhythm_slash']['status'] == 'EXPLICITLY_REALIZED':
            expected.append({'stage_id':'rhythm_realization','algorithm':'explicit-rhythm-pitches-v1',
                'owner':'notation.rhythm_slash','requires':['rhythm_instructions'],'produces':['concrete_realization']})
        if stages[-len(expected):] != expected:
            raise ValueError('RHYTHM_SLASH_EXPRESSION_STAGE_ORDER')
        stages = stages[:-len(expected)]
    expression_stages=[r for r in stages if r.get('stage_id')=='expressions']
    declaration=source.get('musical_notation')
    if declaration is None:
        controls = source.get('notation_controls', [])
        if source.get('instrument_techniques'):
            # Technique bowings have their own typed declaration. Disabling
            # common expressions does not disable or relabel that owner.
            from score_data_generator.dataset.instrument_techniques import validate_technique_source
            validate_technique_source(source)
            bow_ids = set(source['instrument_techniques']['bowing_control_ids'])
            controls = [c for c in controls if c['control_id'] not in bow_ids]
        if expression_stages or controls:
            raise ValueError('COMPOSABLE_EXPRESSION_DECLARATION_MISSING')
        return
    occurrence = type(declaration) is dict and 'occurrence_plan' in declaration
    if occurrence:
        from .occurrences import validate_source
        validate_source(source)
        expected_stage = stage_for(declaration)
        if expression_stages != [expected_stage]:
            raise ValueError('NOTATION_OCCURRENCE_STAGE')
        return
    planned = type(declaration) is dict and 'expression_plan' in declaration
    combination = type(declaration) is dict and 'combination_policy' in declaration
    if (type(declaration) is not dict
            or set(declaration)!=({'policy_id','targets','joints','spans','fingering','attachments'}
                | ({'expression_plan'} if planned else set()) | ({'combination_policy'} if combination else set())
                | ({'grace_selection'} if 'grace_selection' in declaration else set())
                | ({'symbol_plan'} if 'symbol_plan' in declaration else set()))
            or type(declaration['attachments']) is not list
            or any(type(row) is not list or len(row)!=2 for row in declaration['attachments'])):
        raise ValueError('COMPOSABLE_EXPRESSION_SOURCE_DECLARATION')
    from .phrase_piano import selected as phrase_selected
    phrase_piano = phrase_selected(source)
    from .sectional_form import selected_v2
    from .beat_repeats import selected_v2 as beat_v2
    check_selection({**{k:declaration[k] for k in ('targets','joints','spans','fingering')},
        'policy':declaration['policy_id'],'attachments':dict(declaration['attachments']),
        **({'expression_plan':declaration['expression_plan']} if planned else {}),
        **({'combination_policy':declaration['combination_policy']} if combination else {}),
        **({'grace_selection':declaration['grace_selection']} if 'grace_selection' in declaration else {}),
        **({'symbol_plan':declaration['symbol_plan']} if 'symbol_plan' in declaration else {})}, phrase_piano=phrase_piano,
        measure_count=len(source['measures']) if selected_v2(source) or beat_v2(source.get('beat_repeats', {}).get('policy')) else 8)
    if (declaration['targets']!=sorted(declaration['targets'])
            or any(any(type(value) is not str for value in row) for row in declaration['attachments'])
            or declaration['attachments']!=sorted(declaration['attachments'])
            or len({row[0] for row in declaration['attachments']})!=len(declaration['attachments'])):
        raise ValueError('COMPOSABLE_EXPRESSION_SOURCE_DECLARATION')
    expected_stage = stage_for(declaration)
    strategy_context = 'composition_strategy' in source
    if strategy_context:
        from .composition_strategy import normalize
        selection=normalize(source['composition_strategy']['selection'])
        if (selection['policy_id']in ('instrumental-section-strategy-v1',)
                and source.get('view_projection') is not None
                and not (selection['policy_id']in ('instrumental-section-strategy-v1',) and not source.get('tablature'))):
            # Only the complete sole-guitar TAB sibling has an exact inverse.
            # Recheck that source binding before replaying expression owners.
            from score_data_generator.dataset.composition_strategy import _single_fretted_tab_source
            source=_single_fretted_tab_source(source,selection)
        procedural=selection['policy_id']in ('instrumental-section-strategy-v1',)
        from .score_formats import FIXED_SCORES
        families={'piano_grand_staff','ensemble_score_bounded'} | (set(FIXED_SCORES) if procedural else set())
        targets={'dynamic:p','dynamic:mf','dynamic:f'} | ({'articulation:staccato','articulation:tenuto','articulation:accent'} if procedural else set())
        if selection['policy_id']in ('instrumental-section-strategy-v1',): targets |= {'hairpin:cres','hairpin:dim','breath:comma','pedal:span','relation:slur'}
        from .instrument_resources import selected as shared_selected
        if shared_selected(selection):
            from .expression_plan import RESOURCE_POINTS
            targets |= RESOURCE_POINTS
        if (expression_stages != [expected_stage] or not stages or stages[-1] != expected_stage
                or source.get('view_projection') is not None and selection['policy_id']not in ('instrumental-section-strategy-v1',)
                or source.get('family') not in families
                or not set(declaration['targets']) <= targets):
            raise ValueError('COMPOSABLE_EXPRESSION_STRATEGY_CONTEXT_OR_STAGE')
    from .part_rhythm import selected as part_selected, validate_topology
    from .sectional_form import selected as form_selected
    form = form_selected(source)
    part_aware = part_selected(source) or form and source.get('family') == 'ensemble_score_bounded'
    if part_aware:
        validate_topology(source)
        relevant_stages=[r for r in stages if r.get('stage_id')!='instrument_techniques'] if source.get('instrument_techniques') else stages
        if (not planned or declaration["expression_plan"]["policy_id"] != "anchored-expression-plan-v2"
                or expression_stages != [expected_stage] or not relevant_stages or relevant_stages[-1] != expected_stage):
            raise ValueError("COMPOSABLE_EXPRESSION_PART_CONTEXT_OR_STAGE")
    if phrase_piano:
        if (expression_stages != [expected_stage] or not stages or stages[-1] != expected_stage
                or source.get('family') != 'piano_grand_staff' or source.get('view_projection') is not None
                or len(source.get('parts', [])) != 1 or len(source.get('staves', [])) != 2
                or not combination and any(c.get('kind') != 'pedal' for c in source.get('notation_controls', []))):
            raise ValueError('PHRASE_PIANO_PEDAL_CONTEXT')
        # Span target endpoints/ownership/continuity are independently checked
        # by the existing generic notation source validator.
        return
    beat_lead = (source.get('family') == 'lead_sheet'
        and source.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2')
    if beat_lead:
        from score_data_generator.dataset.beat_repeats import validate_repeat_source
        validate_repeat_source(source)
        if (expression_stages != [expected_stage] or not stages or stages[-1] != expected_stage
                or source.get('view_projection') is not None
                or tuple(len(source.get(k, [])) for k in ('parts', 'staves', 'voices')) != (1, 1, 1)):
            raise ValueError('COMPOSABLE_EXPRESSION_BEAT_LEAD_CONTEXT_OR_STAGE')
    if not part_aware and not beat_lead and not strategy_context and (source.get('family')!='piano_grand_staff' or expression_stages!=[expected_stage]
            or not stages or stages[-1]!=expected_stage or source.get('view_projection') is not None
            or len(source.get('parts',[]))!=1 or source['parts'][0].get('instrument_id')!='piano'
            or len(source.get('staves',[]))!=2 or len(source.get('voices',[]))!=(
                source['polyphony']['policy']['piano_voice_count'] if source.get('polyphony',{}).get('policy',{}).get('policy_id') == 'planned-piano-textures-v3' else 3)
            or source.get('grammar_plan',{}).get('policy',{}).get('meter_timeline',{}).get('policy_id') != ('bar-meter-timeline-v3' if form else 'bar-meter-timeline-v2')
            or source.get('polyphony',{}).get('policy',{}).get('policy_id') not in
                ({'grouped-piano-accompaniment-v1','grouped-piano-accompaniment-v2', *({'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'} if 'score_variation' in source else set())} if selected_v2(source)
                    else {'grouped-piano-accompaniment-v1'})):
        raise ValueError('COMPOSABLE_EXPRESSION_SOURCE_CONTEXT_OR_STAGE')
    controls=source.get('notation_controls',[])
    from .context_symbols import validate_source as validate_symbols, is_control
    validate_symbols(source)
    controls=[c for c in controls if not is_control(c)]
    if source.get('tempo_timeline',{}).get('policy_id')=='anchored-tempo-curve-v2':
        from .tempo_timeline import hold_notation_controls
        expected_holds=hold_notation_controls(source)
        hold_ids={c['control_id'] for c in expected_holds}
        if [c for c in controls if c['control_id'] in hold_ids]!=expected_holds:
            raise ValueError('TEMPO_HOLD_FERMATA_SOURCE_BINDING')
        controls=[c for c in controls if c['control_id'] not in hold_ids]
    if part_aware and source.get('instrument_techniques'):
        from score_data_generator.dataset.instrument_techniques import validate_technique_source
        validate_technique_source(source)
        bow_ids=set(source['instrument_techniques']['bowing_control_ids'])
        controls=[c for c in controls if c['control_id'] not in bow_ids]
    if planned:
        from .expression_plan import normalize_plan, resolve_plan
        plan = declaration['expression_plan']
        from .sectional_form import selected_v2
        from .planned_ottava import expression_targets
        if normalize_plan(plan, expression_targets(declaration), measure_count=len(source['measures']) if selected_v2(source) or beat_v2(source.get('beat_repeats', {}).get('policy')) else 8) != plan:
            raise ValueError('NONCANONICAL_EXPRESSION_PLAN')
        expected = [row['control'] for row in resolve_plan(source, plan)]
        if controls != expected:
            raise ValueError('EXPRESSION_PLAN_EXACT_SOURCE_CONTROLS')
        from .expression_plan import CONTEXT_POLICIES
        if plan.get('policy_id') in CONTEXT_POLICIES:
            from .expression_plan import context_slurs
            if [r for r in source['relations'] if r['kind']=='slur'] != context_slurs(source,plan):
                raise ValueError('EXPRESSION_CONTEXT_EXACT_SLURS')
        if any(row.get('kind') == 'hairpin' for row in source.get('relations', [])):
            raise ValueError('EXPRESSION_PLAN_DUPLICATE_HAIRPIN_AUTHORITY')
        return
    required=Counter(declaration['targets'])
    if (type(controls) is not list or any(type(c) is not dict for c in controls)
            or Counter(str(c.get('kind'))+':'+str(c.get('value')) for c in controls)!=required):
        raise ValueError('COMPOSABLE_EXPRESSION_EXACT_TARGET_CONTROLS')
    from .attachment import point_owner
    maps=[{row[key]:row for row in source[name]} for name,key in
        (('events','event_id'),('staves','staff_id'),('voices','voice_id'),('parts','part_id'))]
    used=set()
    for control in controls:
        owner=point_owner(control,*maps)
        identity=owner['event_ids'][0]
        if (identity in used or control['note_ids'] or owner['attachment'] not in {'event','chord'}
                or control['placement']!=('below' if control['kind']=='dynamic' else 'above')):
            raise ValueError('COMPOSABLE_EXPRESSION_DISTINCT_EVENT_ATTACHMENT')
        used.add(identity)
        strategy = source.get('composition_strategy', {})
        if (strategy.get('selection', {}).get('policy_id') in ('instrumental-section-strategy-v1',)
                and (control['kind'], control['value']) == ('articulation', 'accent')):
            # Verify the actual selected event against the typed pre-event atom,
            # independently of the producer's candidate ordering/random choice.
            event = maps[0][identity]
            placements = {p['placement_id']: p for p in strategy['placements']}
            materials = {m['material_id']: m for m in strategy['materials']}
            slots = [s for s in strategy['rhythm_slots'] if not s['rest']
                and s.get('placement_id') is not None and s['voice_id'] == event['voice_id']
                and s['measure_index'] == event['measure_index'] and s['onset'] == event['onset']]
            if (len(slots) != 1 or not materials[placements[slots[0]['placement_id']]['material_id']]
                    ['atoms'][slots[0]['atom_index']]['emphasis']):
                raise ValueError('STRATEGY_MATERIAL_ACCENT_ATTACHMENT')
