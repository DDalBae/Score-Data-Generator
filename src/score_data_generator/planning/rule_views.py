"""Public editorial request helpers over the existing common source/view APIs.

They return request JSON, never render or modify an accepted source. The caller
compiles the resulting request normally and freezes it before native admission.
"""
from copy import deepcopy
from fractions import Fraction
from score_data_generator.notation.rule_music import normalize


def with_condensed_view(request, pair):
    result = deepcopy(request)
    music = result['families'][0]['music']
    selection = normalize(music['score_variation'], root_seed=result['root_seed'], canonical=False)
    if (selection['sampling']['logical_family'] != 'string_quartet'
            or 'ensemble_context' in music or 'ensemble_views' in music['views']):
        raise ValueError('RULE_CONDENSED_VIEW_CONTEXT_OR_AUTHORITY')
    parts = music['instrumentation']['parts']
    by_id = {p['part_id']: p for p in parts}
    if (len(pair) != 2 or len(set(pair)) != 2 or not set(pair) <= set(by_id)
            or len({by_id[p]['instrument_id'] for p in pair}) != 1):
        raise ValueError('RULE_CONDENSED_SAME_INSTRUMENT_PAIR')
    from score_data_generator.notation.ensemble_context import POLICY
    music['ensemble_context'] = dict(policy_id=POLICY, players=[dict(
        player_id='player_'+str(i+1), part_id=p['part_id'], kind='individual',
        instruments=[dict(instance_id='instance_'+str(i+1), instrument_id=p['instrument_id'])],
        changes=[dict(measure_index=1, onset=[0, 1], instance_id='instance_'+str(i+1))], subgroups=[])
        for i,p in enumerate(parts)], section_states=[], unison_windows=[])
    music['views']['ensemble_views'] = [dict(policy_id='bounded-ensemble-display-v1',
        selection='bounded_auto', groups=[dict(part_ids=list(pair), boundaries=[1,3,5,7], modes=[])],
        section_mode='split', hide_empty=True)]
    return result


def with_reversed_ossia(request, source, *, part_index=1, measure_index=2):
    """A one-bar alternative from actual source pitches, in reversed order.

    This finite operation preserves body/rest/time and adds a separate explicit
    alternative. It is not a cue or an extra simultaneous performance voice.
    """
    result = deepcopy(request); music = result['families'][0]['music']
    selection = normalize(music['score_variation'], root_seed=result['root_seed'], canonical=False)
    if (source.get('score_variation', {}).get('policy') != selection
            or 'ossia_plan' in music or 'ossia_views' in music['views']
            or type(part_index) is not int or not 1 <= part_index <= len(source['parts'])):
        raise ValueError('RULE_OSSIA_SOURCE_OR_AUTHORITY')
    part = source['parts'][part_index-1]['part_id']
    voices = [v['voice_id'] for v in source['voices'] if v['part_id'] == part]
    q = lambda x: Fraction(x['numerator'], x['denominator'])
    events = sorted((e for e in source['events'] if e['voice_id'] in voices
        and e['measure_index'] == measure_index), key=lambda e: (e['voice_id'], q(e['onset'])))
    if (len(voices) != 1 or not events or any(len(e['notes']) > 1
            or e['notated_duration'].get('tuplet_ratio') is not None for e in events)):
        raise ValueError('RULE_OSSIA_SINGLE_VOICE_ORDINARY_BAR_REQUIRED')
    ids = {e['event_id'] for e in events}
    if any(r['kind'] != 'beam' and ids.intersection(r['event_ids']) for r in source['relations']):
        raise ValueError('RULE_OSSIA_RELATION_WINDOW_REQUIRES_EXPLICIT_MAPPING')
    pitches = [n['written_pitch'] for e in events for n in e['notes']][::-1]
    if len({tuple(sorted(p.items())) for p in pitches}) < 2:
        raise ValueError('NO_FEASIBLE_DOMAIN:distinct_ossia_alternative')
    alternate=[]
    for i,e in enumerate(events):
        pitch = [pitches.pop(0)] if e['notes'] else []
        alternate.append(dict(id='alternative_'+str(i), voice_id=voices[0], measure=measure_index,
            onset=[q(e['onset']).numerator,q(e['onset']).denominator],
            base=e['notated_duration']['base'], dots=e['notated_duration']['dots'], pitches=pitch))
    music['ossia_plan'] = dict(policy_id='ossia-alternatives-v1', windows=[dict(
        id='reversed_bar', host_part_index=part_index, voice_ids=voices,
        start=dict(measure=measure_index,onset=[0,1]), end=dict(measure=measure_index+1,onset=[0,1]),
        endpoint_mappings=[], alternatives=[dict(id='retrograde_pitches', label='Ossia',
            events=alternate, relations=[])])])
    music['views']['ossia_views'] = [dict(part_index=part_index, display=dict(
        policy_id='partial-ossia-staves-v1', placement='above',
        choices=[dict(window_id='reversed_bar', alternative_id='retrograde_pitches')]))]
    return result
