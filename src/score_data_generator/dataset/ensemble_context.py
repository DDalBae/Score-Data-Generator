"""Independent player/instance/subgroup reconstruction from portable mappings."""
from fractions import Fraction

from .contract import require
from score_data_generator.notation.ensemble_context import (
    POLICY, normalize, effective_instrument, player_for, subgroup_state)


def _q(value):
    if type(value) is dict:
        require(set(value)=={'numerator','denominator'},'ENSEMBLE_CONTEXT_FRACTION_FIELDS')
        value=[value['numerator'],value['denominator']]
    require(type(value) is list and len(value)==2 and all(type(n) is int for n in value)
        and value[1]>0,'ENSEMBLE_CONTEXT_FRACTION')
    return Fraction(*value)


def event_value(event):
    return (event['onset'],event['duration'],event['notated_duration'],event['kind'],
        [(n['written_pitch'],n['sounding_midi'],n['accidental_display']) for n in event['notes']])


def validate_source(source):
    context=source.get('ensemble_context')
    if context is None:return
    require(type(context) is dict and set(context)=={'policy_id','selection','voice_owners'}
        and context['policy_id']==POLICY,'ENSEMBLE_CONTEXT_SCHEMA')
    selected=normalize(context['selection'],instrumentation=source.get('instrumentation'),measure_count=len(source['measures']))
    from score_data_generator.notation.ensemble_context import context_labels
    expected_labels=context_labels(context,source['staves'])
    actual={c['control_id']:c for c in source['time_controls'] if c['control_id'].startswith('ensemble_')}
    require(set(actual)=={r['control_id'] for r in expected_labels},'ENSEMBLE_CONTEXT_INSTRUCTION_MEMBERSHIP')
    for r in expected_labels:
        c=actual[r['control_id']]
        from score_data_generator.notation.metronome import DISPLAY_POLICY
        require(c['kind']=='expression' and c['text']==r['text'] and c['scope']=='part'
            and c['metronome_bpm'] is None and c['metronome_quarter_bpm'] is None
            and c['placement']=='above' and c['beat_unit']==4 and c['beat_dots']==0
            and c['display_policy']==DISPLAY_POLICY
            and c['anchor']=={'kind':'musical_time','part_id':r['part_id'],'staff_id':r['staff_id'],
                'measure_index':r['measure_index'],'onset':{'numerator':r['onset'][0],'denominator':r['onset'][1]}},
            'ENSEMBLE_CONTEXT_INSTRUCTION_SOURCE')
    require(source.get('composition',{}).get('policy_id')=='composable-music-v1'
        and source['family']=='ensemble_score_bounded','ENSEMBLE_CONTEXT_COMPOSITION')
    parts={p['part_id']:p for p in source['parts']}
    staves={s['staff_id']:s for s in source['staves']}
    voices={v['voice_id']:v for v in source['voices']}
    all_owners=context['voice_owners']
    require(type(all_owners) is list and all(type(r) is dict and set(r)=={
        'voice_id','semantic_staff_id','part_id','player_id','subgroup_id'} for r in all_owners)
        and len({r['voice_id'] for r in all_owners})==len(all_owners),'ENSEMBLE_CONTEXT_VOICE_OWNERS')
    owners={r['voice_id']:r for r in all_owners if r['part_id'] in parts}
    require(set(owners)==set(voices),'ENSEMBLE_CONTEXT_REALIZED_VOICES')
    for pid in parts:
        player=player_for(selected,pid)
        local=[v for v in source['voices'] if v['part_id']==pid]
        require(len(local)==(len(player['subgroups']) or 1),'ENSEMBLE_CONTEXT_SUBGROUP_CARDINALITY')
        for index,voice in enumerate(local):
            expected={'voice_id':voice['voice_id'],'semantic_staff_id':voice['semantic_staff_id'],
                'part_id':pid,'player_id':player['player_id'],
                'subgroup_id':player['subgroups'][index] if player['subgroups'] else None}
            require(owners[voice['voice_id']]==expected and staves[voice['semantic_staff_id']]['part_id']==pid,
                'ENSEMBLE_CONTEXT_STABLE_OWNER_BINDING')
    prefix={};total=Fraction(0)
    for m in source['measures']:
        prefix[m['number']]=total;total+=_q(m['duration'])
    events_by_voice={v:[] for v in voices}
    for event in source['events']:
        require(type(event) is dict and type(event.get('voice_id')) is str
            and event['voice_id'] in owners, 'ENSEMBLE_CONTEXT_EVENT_VOICE_OWNER')
        owner=owners[event['voice_id']];pid=owner['part_id']
        events_by_voice[event['voice_id']].append(event)
        profile=effective_instrument(selected,pid,event['measure_index'],_q(event['onset']))
        bounds=parts[pid]['declared_range'] if profile['instrument_id']==parts[pid]['instrument_id'] else {
            'written_min':profile['written_range'][0],'written_max':profile['written_range'][1],
            'sounding_min':profile['sounding_range'][0],'sounding_max':profile['sounding_range'][1]}
        for note in event['notes']:
            p=note['written_pitch'];written=12*(p['octave']+1)+dict(c=0,d=2,e=4,f=5,g=7,a=9,b=11)[p['step']]+p['alter']
            require(note['sounding_midi']==written+profile['transposition_semitones']
                and bounds['written_min']<=written<=bounds['written_max']
                and bounds['sounding_min']<=note['sounding_midi']<=bounds['sounding_max'],
                'ENSEMBLE_CONTEXT_ACTIVE_PITCH_RANGE')
        if owner['subgroup_id'] is not None:
            state=subgroup_state(selected,owner['player_id'],event['measure_index'])
            if owner['subgroup_id'] not in state['active_subgroups']:
                require(not event['notes'],'ENSEMBLE_CONTEXT_INACTIVE_SUBGROUP_ATTACK')
    for state in source['state_timeline']:
        pid=staves[state['staff_id']]['part_id']
        profile=effective_instrument(selected,pid,state['measure_index'],_q(state['onset']))
        require(state['transposition_semitones']==profile['transposition_semitones']
            and state['transposition_diatonic']==profile['transposition_diatonic']
            and state['key_fifths']==state['concert_key_fifths']-
                (7*profile['transposition_semitones']-12*profile['transposition_diatonic']),
            'ENSEMBLE_CONTEXT_ACTIVE_WRITTEN_STATE')
    for player in selected['players']:
        if player['part_id'] not in parts:continue
        local_voices=[v for v,r in owners.items() if r['player_id']==player['player_id']]
        for change in player['changes'][1:]:
            point=prefix[change['measure_index']]+_q(change['onset'])
            for vid in local_voices:
                require(any(s['staff_id']==voices[vid]['semantic_staff_id'] and s['measure_index']==change['measure_index']
                    and _q(s['onset'])==_q(change['onset']) for s in source['state_timeline']),
                    'ENSEMBLE_CONTEXT_MISSING_INSTRUMENT_STATE')
                pitched=[e for e in events_by_voice[vid] if e['notes'] and prefix[e['measure_index']]+_q(e['onset'])<point]
                release=max((prefix[e['measure_index']]+_q(e['onset'])+_q(e['duration']) for e in pitched),default=Fraction(0))
                # This explicit synthetic profile reserves at least a quarter
                # of whole-note time. It is not a physical player model.
                require(release<=point-Fraction(1,4),'ENSEMBLE_CONTEXT_INSTRUMENT_CHANGE_WITHOUT_RELEASED_REST')
        if player['subgroups']:
            leader=local_voices[0]
            for m in prefix:
                if subgroup_state(selected,player['player_id'],m)['mode'] not in {'unis','tutti'}:continue
                expected=[event_value(e) for e in events_by_voice[leader] if e['measure_index']==m]
                for vid in local_voices[1:]:
                    require([event_value(e) for e in events_by_voice[vid] if e['measure_index']==m]==expected,
                        'ENSEMBLE_CONTEXT_UNISON_SUBGROUP_MUSIC')
    for window in selected['unison_windows']:
        if not {window['leader_part_id'],window['follower_part_id']}<=set(parts):continue
        leader=next(v for v in voices if voices[v]['part_id']==window['leader_part_id'])
        follower=next(v for v in voices if voices[v]['part_id']==window['follower_part_id'])
        for m in range(window['start_measure'],window['end_measure']+1):
            require([event_value(e) for e in events_by_voice[leader] if e['measure_index']==m]
                ==[event_value(e) for e in events_by_voice[follower] if e['measure_index']==m],
                'ENSEMBLE_CONTEXT_UNISON_PLAYER_MUSIC')


def validate_requested(source, displayed, requested):
    context=source.get('ensemble_context')
    require((context is not None)==(requested is not None),'ENSEMBLE_CONTEXT_REQUEST_PRESENCE')
    if requested is None:
        require('ensemble_context' not in displayed,'ENSEMBLE_CONTEXT_UNREQUESTED_VIEW')
        return
    require(context['selection']==normalize(requested)
        and displayed.get('ensemble_context')==context,'ENSEMBLE_CONTEXT_REQUEST_BINDING')
    validate_source(source)
    if displayed is not source:validate_source(displayed)
