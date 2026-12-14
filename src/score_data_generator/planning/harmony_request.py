"""Versioned opt-in harmony request; historical quality lists remain untouched."""
from score_data_generator.notation.structured_harmony import (
    POLICY, EXTENSIONS_POLICY, SUPPORTED_POLICIES, ATTACK_ALGORITHM, normalize_policy)
from score_data_generator.contracts.request_context import attach_request_context


def structured(value):
    return type(value) is dict and value.get("policy_id") in SUPPORTED_POLICIES


def check_context(policy, *, family, grammar, polyphony, tablature, rhythm_section, techniques, repedal, notation, register_profile, navigation, meter, measure_count, page_count=None, part_count=None, texture=None, rest_plan=None, page_layout=None, instrumentation=None, ensemble_interaction=None, measure_repeats=None, beat_repeats=None, piano_layout=None, composable=False, harmony_response=None, rule_selection=None):
    from score_data_generator.notation.meter_timeline import selected as grouped_meter
    from score_data_generator.notation.harmony_response import normalize_policy
    response = harmony_response is not None
    if response:
        normalize_policy(harmony_response)
    if policy['policy_id'] == 'structured-harmony-timeline-v1':
        from score_data_generator.notation.tonal_context import extended
        from score_data_generator.notation.rule_music import instrumental_route
        route = instrumental_route({'score_variation': rule_selection, 'instrumentation': instrumentation}, family)
        routed_tab = route is not None and route.logical_family == 'fretted_guitar'
        if not composable or not extended(grammar) or family not in {'piano_grand_staff', 'ensemble_score_bounded'} or (tablature is not None and (not routed_tab)) or any((v is not None for v in (rhythm_section, None, repedal, measure_repeats, beat_repeats, piano_layout))):
            raise ValueError('HARMONY_TIMELINE_COMPONENT_SCOPE')
        return
    if composable and (policy['policy_id'] == EXTENSIONS_POLICY or grouped_meter({'grammar': grammar})):
        if not response and any((s['kind'] == 'no_chord' for s in policy['symbols'])) and (grammar is not None or family != 'lead_sheet'):
            raise ValueError('COMPOSITION_PLANNED_NO_CHORD_NOT_IMPLEMENTED')
        if grammar is not None and len(policy['symbols']) > measure_count:
            raise attach_request_context(ValueError('PLANNED_HARMONY_SYMBOL_CAPACITY'), request_path='harmony.symbols', owner='planning.harmony_request.check_context', dependencies=[{'request_path': 'measure_counts', 'required_by_path': 'harmony.symbols', 'selected_measure_count': measure_count, 'state': 'CAPACITY_EXCEEDED'}])
        if len(policy['symbols']) > measure_count + measure_count // 2:
            raise ValueError('STRUCTURED_HARMONY_SYMBOL_CAPACITY')
        return
    if policy['policy_id'] == EXTENSIONS_POLICY:
        expected = {'lead_sheet': (1, 'melody_harmony'), 'piano_vocal': (2, 'broken_chord_bass')}.get(family)
        if expected is None or type(part_count) is not int or ((part_count, texture) != expected) or any((v is not None for v in (grammar, polyphony, tablature, rhythm_section, techniques, None, repedal, notation, instrumentation, ensemble_interaction, measure_repeats, beat_repeats, piano_layout))) or (register_profile != 'normal') or (navigation != 'none') or (tuple(meter) != (4, 4)) or (type(measure_count) is not int) or (not 4 <= measure_count <= 8) or (type(page_count) is not int) or (page_count != 1) or (rest_plan != 'none') or (policy['display'] is not True) or (policy['slash_bass'] is not False):
            raise ValueError('HARMONY_EXTENSIONS_CONTEXT_NOT_IMPLEMENTED')
        breaks = page_layout.get('exact_breaks') if type(page_layout) is dict else None
        if type(page_layout) is not dict or page_layout.get('profile') != 'standard' or page_layout.get('length_mode') != 'fixed' or (page_layout.get('page_format') != 'A4_portrait') or ('text_lanes' in page_layout) or ('part_labels' in page_layout) or (type(breaks) is not list) or (len(breaks) != 1) or (type(breaks[0]) is not list) or (not breaks[0]) or any((type(n) is not int or n <= 0 for n in breaks[0])) or (sum(breaks[0]) != measure_count):
            raise ValueError('HARMONY_EXTENSIONS_FIXED_A4_PAGE_REQUIRED')
        if any((s['kind'] == 'no_chord' for s in policy['symbols'])) and family != 'lead_sheet':
            raise ValueError('NO_CHORD_REALIZATION_SINGLE_LEAD_ONLY')
        if len(policy['symbols']) > measure_count + measure_count // 2:
            raise ValueError('STRUCTURED_HARMONY_SYMBOL_CAPACITY')
        return
    if notation is not None and type(notation) is not dict:
        raise ValueError('STRUCTURED_HARMONY_NOTATION_TYPE')
    if grammar is not None:
        from score_data_generator.notation.accompaniment_patterns import METERED_POLICY
        metered = type(polyphony) is dict and polyphony.get('policy_id') == METERED_POLICY
        from score_data_generator.notation.planned_harmony import check_grammar
        from score_data_generator.notation.accompaniment_patterns import supports_planned_piano
        check_grammar(grammar, policy, response=response and composable and (family == 'piano_grand_staff'))
        if family not in {'lead_sheet', 'piano_grand_staff'} or any((v is not None for v in (tablature, rhythm_section, techniques, None, repedal, notation))) or register_profile != 'normal' or (navigation != 'none') or (tuple(meter) not in ({(4, 4), (3, 4)} if metered else {(4, 4)})) or (family == 'lead_sheet' and polyphony is not None) or (family == 'piano_grand_staff' and ('continuity' not in grammar or not supports_planned_piano(polyphony))):
            raise ValueError('PLANNED_HARMONY_CONTEXT_NOT_IMPLEMENTED')
        if len(policy['symbols']) > measure_count:
            raise ValueError('PLANNED_HARMONY_SYMBOL_CAPACITY')
        return
    if family not in {'lead_sheet', 'piano_vocal', 'ensemble_score_bounded'} or any((v is not None for v in (grammar, polyphony, tablature, rhythm_section, techniques, None, repedal))) or register_profile != 'normal' or (navigation != 'none') or (tuple(meter) != (4, 4)) or (notation is not None and (notation.get('targets') or notation.get('joints'))):
        raise ValueError('STRUCTURED_HARMONY_CONTEXT_NOT_IMPLEMENTED')
    if any((s['kind'] == 'no_chord' for s in policy['symbols'])) and family != 'lead_sheet':
        raise ValueError('NO_CHORD_REALIZATION_SINGLE_LEAD_ONLY')
    if len(policy['symbols']) > measure_count + measure_count // 2:
        raise ValueError('STRUCTURED_HARMONY_SYMBOL_CAPACITY')


def algorithms_for_harmony(algorithms, parents):
    parents = [p for p in parents if 'composition_strategy' not in p.get('intent', {})]
    result = {**algorithms, 'structured_harmony_policy': POLICY} if any((p.get('intent', {}).get('harmony', {}).get('policy_id') == POLICY for p in parents)) else algorithms
    if any((p.get('intent', {}).get('harmony', {}).get('policy_id') == EXTENSIONS_POLICY for p in parents)):
        result = {**result, 'structured_harmony_extensions_policy': EXTENSIONS_POLICY, 'structured_harmony_extensions_allocation': ATTACK_ALGORITHM}
    if any((p.get('intent', {}).get('harmony', {}).get('policy_id') == POLICY and p['intent'].get('grammar') is not None for p in parents)):
        from score_data_generator.notation.planned_harmony import POLICY as PLANNED
        result = {**result, 'planned_harmony_policy': PLANNED}
        if any((p.get('intent', {}).get('harmony', {}).get('policy_id') == POLICY and p['intent'].get('grammar') is not None and ((p['intent'].get('page_layout') or {}).get('profile') == 'full_printable') for p in parents)):
            from score_data_generator.notation.planned_harmony import TEXT_LAYOUT_POLICY
            result = {**result, 'planned_harmony_text_layout': TEXT_LAYOUT_POLICY}
    return result
