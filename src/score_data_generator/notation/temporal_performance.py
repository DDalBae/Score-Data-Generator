"""Explicit realizations of typed local time onto one fixed seconds grid."""
from fractions import Fraction
from score_data_generator.contracts import canonical_sha256
from score_data_generator.core.score import Score
from score_data_generator.core.temporal import FreeEvent, notation_position, region_notation_length, is_free, is_part_clock, event_part
from score_data_generator.core.wire import json_value, _wire_value
from .instrument_registry import GM_PROGRAMS

POLICY='local-time-performance-v1'
GRID='fixed-rate-seconds-grid-v1'
PPQ=32767


def realization_for(source,value):
    score=Score.from_mapping(source)
    if not is_free(score):raise ValueError('TEMPORAL_PERFORMANCE_SCOPE')
    if value is None:raise ValueError('UNRESOLVED_FREE_TIME')
    if (type(value) is not dict or set(value)!={'source_sha256','region_id','realization_id','duration_seconds','law'}
            or value['source_sha256']!=canonical_sha256(source) or value['region_id']!=score.temporal_domain.regions[1].region_id
            or type(value['realization_id']) is not str or not 1<=len(value['realization_id'])<=96
            or value['law']!='notated-proportion-v1'):
        raise ValueError('FREE_REALIZATION_BINDING')
    seconds=_wire_value(Fraction,value['duration_seconds'],'free.duration_seconds')
    if not 0<seconds<=3600:raise ValueError('FREE_REALIZATION_DURATION')
    return score,seconds


def tick(seconds):
    result=round(seconds*65534)
    if not 0<=result<2**28 or abs(Fraction(result,65534)-seconds)>Fraction(1,131068):
        raise ValueError('TEMPORAL_PERFORMANCE_TICK_BOUND')
    return result


def schedule(source,realization):
    score=Score.from_mapping(source);domain=score.temporal_domain
    if is_part_clock(score):
        if realization is not None:raise ValueError('PART_CLOCK_UNREQUESTED_REALIZATION')
        starts=list(domain.sync_seconds)
    else:
        score,free_seconds=realization_for(source,realization)
        starts=[Fraction(0)]
        for r in domain.regions:
            starts.append(starts[-1]+(free_seconds if r.kind=='free' else r.duration*4*Fraction(60,domain.quarter_bpm)))
    def seconds(event,end=False):
        ri,position=notation_position(score,event)
        if end:position+=event.duration
        region=domain.regions[ri]
        if is_part_clock(score):
            from .tempo_math import integral
            own=[p for p in domain.time_controls if p.part_id==event_part(score,event) and p.region_id==region.region_id]
            ramps={r.start_control_id:r for r in domain.ramps};points={p.control_id:p for p in domain.time_controls}
            q=4*position;elapsed=Fraction(0)
            for i,p in enumerate(own):
                stop=own[i+1].quarter_offset if i+1<len(own) else region.duration*4
                if q<=p.quarter_offset:break
                width=stop-p.quarter_offset;inside=min(q,stop)-p.quarter_offset;ramp=ramps.get(p.control_id)
                elapsed+=(integral(ramp.law,width,inside,Fraction(p.quarter_bpm),Fraction(points[ramp.end_control_id].quarter_bpm))
                    if ramp else inside*Fraction(60,p.quarter_bpm))
            return starts[ri]+elapsed
        return starts[ri]+(position/region_notation_length(score,region)*free_seconds if region.kind=='free'
            else position*4*Fraction(60,domain.quarter_bpm))
    parts={p.part_id:p for p in score.parts};staves={s.staff_id:s for s in score.staves}
    channels=[i for i in range(16) if i!=9];voices=[]
    for i,v in enumerate(score.voices):
        part=parts[staves[v.semantic_staff_id].part_id]
        voices.append({'voice_id':v.voice_id,'part_id':part.part_id,'staff_id':v.semantic_staff_id,
            'instrument_id':part.instrument_id,'program':GM_PROGRAMS[part.instrument_id],'channel':channels[i],'track':i+1})
    by_voice={v['voice_id']:v for v in voices}
    leaves={n.note_id:(e,n) for e in score.events for n in e.notes}
    following={};incoming=set()
    for r in score.relations:
        if r.kind=='tie':
            a,b=r.note_ids
            if a in following or b in incoming:raise ValueError('TEMPORAL_PERFORMANCE_TIE_BRANCH')
            following[a]=b;incoming.add(b)
    rows=[];consumed=set()
    for nid,(e,n) in leaves.items():
        if nid in incoming:continue
        chain=[nid]
        while chain[-1] in following:
            target=following[chain[-1]]
            if target in chain:raise ValueError('TEMPORAL_PERFORMANCE_TIE_CYCLE')
            chain.append(target)
        consumed.update(chain);last=leaves[chain[-1]][0];binding=by_voice[e.voice_id]
        on,off=seconds(e),seconds(last,True)
        if off<=on:raise ValueError('TEMPORAL_PERFORMANCE_DURATION')
        rows.append({'note_ids':chain,'event_ids':[leaves[x][0].event_id for x in chain],
            **{k:binding[k] for k in ('voice_id','part_id','channel','track')},'sounding_midi':n.sounding_midi,
            'onset_seconds':json_value(on),'end_seconds':json_value(off),'note_on_tick':tick(on),'note_off_tick':tick(off),'velocity':80})
    if consumed!=set(leaves):raise ValueError('TEMPORAL_PERFORMANCE_TIE_COVERAGE')
    rows.sort(key=lambda r:(r['note_on_tick'],r['track'],r['sounding_midi'],r['note_ids']))
    active={}
    for r in rows:
        key=r['channel'],r['sounding_midi']
        if active.get(key,-1)>r['note_on_tick']:raise ValueError('TEMPORAL_PERFORMANCE_PITCH_OVERLAP')
        active[key]=r['note_off_tick']
    return {'policy_id':POLICY,'grid':GRID,'source_sha256':canonical_sha256(source),'source_id':score.score_id,
        'ticks_per_quarter':PPQ,'tempo_us_per_quarter':500000,'velocity':80,'realization':realization,
        'sync_seconds':[{'sync_id':s,'seconds':json_value(t)} for s,t in zip(domain.sync_ids,starts)],
        'endpoint_seconds':json_value(starts[-1]),'release_policy':'source_musical_endpoint',
        'dynamics_articulation_audio_status':'NOT_APPLIED_BY_TEMPO_ONLY_PREVIEW','voices':voices,'notes':rows}
