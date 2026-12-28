"""Explicit eight-bar resources using the existing public rule planner."""
from copy import deepcopy

from score_data_generator.notation.capability_routing import policy_for, resolve
from score_data_generator.notation.rule_sampling import integer


def resolve_rhythmic_request(value, seed, receipts, pick):
    """Intersect the requested locks before selecting the two short-score owners.

    These families already have typed groove and rapid-window rules. Neither
    is a generic pitch strategy. Keep their original sampler and seed address.
    """
    from .automatic_music import CURRENT_POLICY, ResolvedMusicRequest
    from .rule_request import build_request
    supported = {'policy_id', 'family', 'instrument', 'parts', 'all_parts', 'root_seed',
        'difficulty', 'body_measures', 'primary_pages', 'meter', 'beat_groups',
        'presentation', 'presentation_seed', 'capture', 'budgets',
        'quarter_bpm', 'tempo_word', 'tempo_change', 'navigation', 'selection_mode'}
    if value['family'] == 'sustained_piano':
        supported.add('expression')
        if 'expression' in value and value['expression'] != 'auto' and type(value['expression']) is not bool:
            raise ValueError('RHYTHMIC_EXPRESSION_BOOL')
    extra = set(value) - supported
    if extra:
        raise ValueError('RHYTHMIC_UNSUPPORTED_LOCK:' + ','.join(sorted(extra)))
    family = value['family']
    route = resolve(dict(policy_id=policy_for(family), logical_family=family))
    part, = route.parts
    pick('family', (family,), 'topology')
    pick('instrument', (part.instrument_id,), 'topology')
    if 'parts' in value:
        pick('parts', ([dict(part_id=part.part_id, instrument_id=part.instrument_id,
                             role=part.role)],), 'topology')
    pick('all_parts', (False,), 'topology')
    grade = pick('difficulty', route.grades, 'complexity')
    pick('body_measures', route.body_measures, 'structure')
    pick('tempo_change', ('none',), 'tempo')
    pick('navigation', ('none',), 'structure')

    # A group lock constrains the eligible meters even when meter is omitted.
    groups = {(4,4): [1,1,1,1], (6,8): [3,3]}
    for key in ('meter','beat_groups'):
        if key in value and (type(value[key]) is not list or any(type(n) is not int for n in value[key])):
            raise ValueError('PROCEDURAL_EXPLICIT_CONDITION:' + key)
    meter = pick('meter', [list(m) for m in route.meters
                           if 'beat_groups' not in value or value['beat_groups']==groups[m]], 'metric')
    pick('beat_groups', (groups[tuple(meter)],), 'metric')

    # A request for different paper or labels never seeds a different score.
    pages = value.get('primary_pages', 1)
    if type(pages) is not int or not 1 <= pages <= (3 if route.wire_family=='drumset' else 4):
        raise ValueError('PROCEDURAL_PRIMARY_PAGES')
    ps = value.get('presentation_seed', integer([CURRENT_POLICY, seed, 'presentation'], 2**63))
    if type(ps) is not int or not 0 <= ps < 2**63:
        raise ValueError('PROCEDURAL_PRESENTATION_SEED')
    for key in ('capture','budgets'):
        if key in value and type(value[key]) is not dict:
            raise ValueError('PROCEDURAL_OPERATIONAL_OBJECT:' + key)
    expression = value.get('expression','auto')
    from score_data_generator.notation.selection_law import MODES
    law = pick('selection_mode', MODES, 'selection_law')
    request = build_request(family,grade,root_seed=seed,meter=meter,selection_mode=law,
                            expression=None if expression=='auto' else expression)
    if family == 'sustained_piano':
        receipts.append(dict(field='expression',origin='auto' if expression=='auto' else 'explicit',
            selected='notation' in request['families'][0]['music'],
            authority='sustained melodic gesture around the reserved rapid window'))
    for key in ('capture','budgets'):
        if key in value:
            request[key] = deepcopy(value[key])
    if value.get('budgets'):
        # Physical reflow derives page counts from its one-page predecessor.
        # Reject a smaller explicit ceiling rather than raising that ceiling.
        from .grouped_request import capture_v2
        capture = capture_v2(request['capture'], allow_clean_only=True)
        limits = value['budgets']
        if any(type(n) is not int or n < 0 for n in limits.values()):
            raise ValueError('RHYTHMIC_BUDGET_VALUE')
        children = (0 if capture.get('clean_only_parents') else len(capture['specs'])
                    if capture['matched_ladder_parents'] else capture['children_per_clean'])
        images = pages * (1 + children)
        for key, minimum in (('max_pages_per_parent',pages),('max_clean_pages',pages),
                            ('max_images',images),
                            ('max_total_score_pixels',images*limits.get('max_image_pixels',4500000))):
            if key in limits and limits[key] < minimum:
                raise ValueError('RHYTHMIC_DOCUMENT_BUDGET:' + key)
    music = request['families'][0]['music']
    tempo, = music['time_controls']
    if 'quarter_bpm' in value:
        tempo['bpm'] = pick('quarter_bpm',(72,84,96,108,120),'tempo')
        tempo['text'] = {72:'Andante',84:'Andante',96:'Moderato',108:'Moderato',120:'Allegro'}[tempo['bpm']]
    if 'tempo_word' in value:
        if type(value['tempo_word']) is not str or not value['tempo_word'].strip():
            raise ValueError('PROCEDURAL_TEMPO_WORD')
        tempo['text'] = value['tempo_word']
    receipts.append(dict(field='rhythmic_owner', origin='existing_rule_request',
        selected=music['score_variation']['policy_id'], wire_family=route.wire_family,
        initial_tempo=deepcopy(tempo)))
    for key, selected in (('primary_pages',pages),('presentation_seed',ps)):
        receipts.append(dict(field=key, origin='explicit' if key in value else 'derived', selected=selected))
    return ResolvedMusicRequest(request,tuple(receipts),value.get('presentation','auto'),ps,pages)
