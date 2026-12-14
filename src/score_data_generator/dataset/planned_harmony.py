"""Independent structural bounds for planned harmony plus optional continuity."""
from .contract import require
from score_data_generator.notation.planned_harmony import POLICY, check_grammar
from score_data_generator.notation.accompaniment_patterns import supports_planned_piano


def validate_planned_scope(source, plan, harmony):
    if harmony.get('policy_id') == 'structured-harmony-timeline-v1':
        from .harmony_timeline import validate_scope
        return validate_scope(source, plan, harmony)
    grammar = source.get('grammar_plan')
    require(type(grammar) is dict and type(grammar.get('policy')) is dict and (plan.get('schedule_policy') == POLICY), 'PLANNED_HARMONY_SCHEDULE_REQUIRED')
    policy = grammar['policy']
    from .tonal_context import selected as tonal_selected, validate_tonal_source
    tonal = tonal_selected(source)
    if tonal:
        validate_tonal_source(source)
    minor = not tonal and policy.get('mode') == 'minor' and (source.get('composition', {}).get('policy_id') == 'composable-music-v1')
    if minor:
        from score_data_generator.notation.composable_minor import check_source
        check_source(source)
    from .harmony_response import response_selection
    response = response_selection(source)
    check_grammar(policy, harmony, response=response)
    from .planned_extensions import planned_extensions
    from score_data_generator.notation.meter_timeline import selected as grouped_meter
    grouped = grouped_meter(source)
    if harmony.get('policy_id') == 'structured-harmony-extensions-v1':
        require(planned_extensions(source), 'PLANNED_EXTENSION_COMPOSABLE_REQUIRED')
        continuity, polyphony = (policy.get('continuity'), source.get('polyphony'))
        require(source.get('family') == 'piano_grand_staff' and 4 <= len(source['measures']) <= 8 and (policy.get('mode') == 'major' or minor or tonal) and (type(continuity) is dict) and (continuity.get('policy_id') == ('role-aware-phrase-continuity-v3' if grouped else 'role-aware-phrase-continuity-v1')) and (continuity.get('register_radius') == 12) and (type(polyphony) is dict) and (type(polyphony.get('policy')) is dict) and (polyphony['policy'].get('policy_id') == (('grouped-piano-accompaniment-v2' if 'voicing' in source else 'grouped-piano-accompaniment-v1') if grouped else 'piano-accompaniment-patterns-v1')) and (type(harmony.get('slash_bass')) is bool), 'PLANNED_EXTENSION_COMPONENT_SCOPE')
    require(source.get('family') in {'lead_sheet', 'piano_grand_staff'} and source.get('view_projection') is None and (4 <= len(source['measures']) <= 64) and (len(harmony['symbols']) <= len(source['measures'])), 'PLANNED_HARMONY_SCORE_SCOPE')
    selected_points = bool(source.get('musical_notation')) and source.get('composition', {}).get('policy_id') == 'composable-music-v1'
    if selected_points:
        from score_data_generator.notation.composable_expressions import check_source
        check_source(source)
    require(not any((source.get(k) for k in ('tablature', 'rhythm_section', 'pedal_timeline', 'instrument_techniques', 'instrumentation'))) and (not source.get('musical_notation') or selected_points), 'PLANNED_HARMONY_OPTIONAL_SCOPE')
    parts, staves, voices = (source['parts'], source['staves'], source['voices'])
    require(len(parts) == 1 and parts[0]['transposition_semitones'] == parts[0]['transposition_diatonic'] == 0 and all((e['semantic_staff_id'] == e['display_staff_id'] for e in source['events'])), 'PLANNED_HARMONY_SOURCE_FRAME')
    roles = sorted((v['role'] for v in voices))
    poly = source.get('polyphony')
    if source['family'] == 'lead_sheet':
        require(poly is None and len(staves) == 1 and (roles == ['melody']), 'PLANNED_HARMONY_LEAD')
    else:
        require('continuity' in policy and type(poly) is dict and (type(poly.get('policy')) is dict), 'PLANNED_HARMONY_PIANO_POLICY')
        p = poly['policy']
        require(supports_planned_piano(p) and len(staves) == 2 and (parts[0]['instrument_id'] == 'piano') and (roles in [sorted(['melody', 'broken_chord', 'bass']), sorted(['melody', 'broken_chord', 'bass', 'support'])]), 'PLANNED_HARMONY_PIANO')
    require(not source['navigation']['repeats'] and (not source['navigation']['endings']) and (not source['navigation']['marks']) and (not source.get('grace_groups')) and all((r['kind'] != 'tie' for r in source['relations'])) and all((v['register_direction'] == 'none' for v in source['phrase_plan']['voices'])), 'PLANNED_HARMONY_NOTATION_SCOPE')
