"""Independent rational clock reconstruction and actual SMF validation.

No producer schedule, MIDI writer, composer, renderer or task data is imported.
"""
import hashlib
from fractions import Fraction
from .contract import require,canonical_digest
from .source_performance import _q,parse_midi
from .local_time import validate_source


def validate_bytes(source,midi,timing):
    validate_source(source)
    domain=source['temporal_domain']
    part_clock=domain['policy_id']=='part-clock-local-bars-v1'
    require(part_clock or domain['policy_id']=='metrical-free-metrical-v1','LOCAL_PERFORMANCE_SCOPE')
    require(type(timing) is dict and set(timing)=={'policy_id','grid','source_sha256','source_id','ticks_per_quarter',
        'tempo_us_per_quarter','velocity','realization','sync_seconds','endpoint_seconds','release_policy',
        'dynamics_articulation_audio_status','voices','notes','midi_sha256'},'LOCAL_PERFORMANCE_FIELDS')
    require(timing['policy_id']=='local-time-performance-v1' and timing['grid']=='fixed-rate-seconds-grid-v1'
        and timing['source_sha256']==canonical_digest(source) and timing['source_id']==source['score_id']
        and type(timing['ticks_per_quarter']) is int and timing['ticks_per_quarter']==32767
        and type(timing['tempo_us_per_quarter']) is int and timing['tempo_us_per_quarter']==500000
        and type(timing['velocity']) is int and timing['velocity']==80
        and timing['midi_sha256']==hashlib.sha256(midi).hexdigest()
        and timing['release_policy']=='source_musical_endpoint'
        and timing['dynamics_articulation_audio_status']=='NOT_APPLIED_BY_TEMPO_ONLY_PREVIEW','LOCAL_PERFORMANCE_BINDING')
    realization=timing['realization']
    if part_clock:
        from score_data_generator.core.temporal_codec import decode
        from .part_clock import validate,seconds_at
        typed=decode(source,validate=False);segments=validate(typed)
        require(realization is None,'PART_CLOCK_NO_FREE_REALIZATION')
        clock=list(typed.temporal_domain.sync_seconds)
    else:
        require(type(realization) is dict and set(realization)=={'source_sha256','region_id','realization_id','duration_seconds','law'}
        and realization['source_sha256']==canonical_digest(source) and realization['region_id']==domain['regions'][1]['region_id']
        and type(realization['realization_id']) is str and 1<=len(realization['realization_id'])<=96
        and realization['law']=='notated-proportion-v1','FREE_REALIZATION_BINDING')
        seconds=_q(realization['duration_seconds']);require(0<seconds<=3600,'FREE_REALIZATION_DURATION')
        period=Fraction(60,domain['quarter_bpm']);clock=[Fraction(0)]
        for region in domain['regions']:
            clock.append(clock[-1]+(seconds if region['kind']=='free' else 4*_q(region['duration'])*period))
    require(type(timing['sync_seconds']) is list and len(timing['sync_seconds'])==len(clock),'FREE_PERFORMANCE_SYNC_COUNT')
    for row,sync,time in zip(timing['sync_seconds'],domain['sync_ids'],clock):
        require(type(row) is dict and set(row)=={'sync_id','seconds'} and row['sync_id']==sync and _q(row['seconds'])==time,
            'FREE_PERFORMANCE_SYNC_SECONDS')
    require(_q(timing['endpoint_seconds'])==clock[-1],'FREE_PERFORMANCE_ENDPOINT')
    free=[e for e in source['events'] if e['anchor']['kind']=='free_region_sequence']
    weights=[_q(e['nominal_duration']) for e in free];total=sum(weights,Fraction(0))
    bars={b['local_bar_id']:b for b in domain['local_bars']};regions={r['region_id']:i for i,r in enumerate(domain['regions'])}
    def event_seconds(e,end=False):
        if e['anchor']['kind']=='free_region_sequence':
            index=e['anchor']['sequence_index'];offset=sum(weights[:index],Fraction(0))+(weights[index] if end else 0)
            return clock[1]+seconds*offset/total
        bar=bars[e['anchor']['local_bar_id']];offset=_q(bar['start'])+_q(e['anchor']['onset'])+(_q(e['duration']) if end else 0)
        if part_clock:return seconds_at(typed,segments,bar['part_id'],bar['region_id'],4*offset)
        return clock[regions[bar['region_id']]]+4*period*offset
    staff_parts={s['staff_id']:s['part_id'] for s in source['staves']};parts={p['part_id']:p for p in source['parts']}
    from score_data_generator.notation.instrument_registry import GM_PROGRAMS
    channels=[n for n in range(16) if n!=9];voices=[]
    for i,v in enumerate(source['voices']):
        part=parts[staff_parts[v['semantic_staff_id']]]
        voices.append({'voice_id':v['voice_id'],'part_id':part['part_id'],'staff_id':v['semantic_staff_id'],
            'instrument_id':part['instrument_id'],'program':GM_PROGRAMS[part['instrument_id']],'channel':channels[i],'track':i+1})
    require(canonical_digest(timing['voices'])==canonical_digest(voices),'LOCAL_PERFORMANCE_VOICES')
    leaves={n['note_id']:(e,n) for e in source['events'] for n in e['notes']};links={};incoming=set()
    for r in source['relations']:
        if r['kind']=='tie':
            a,b=r['note_ids'];require(a not in links and b not in incoming,'LOCAL_PERFORMANCE_TIE_BRANCH')
            links[a]=b;incoming.add(b)
    roots=set(leaves)-incoming;seen=set();expected=[[] for v in voices];actual_rows=timing['notes']
    require(type(actual_rows) is list and len(actual_rows)==len(roots),'LOCAL_PERFORMANCE_ATTACK_COUNT')
    for row in actual_rows:
        require(type(row) is dict and set(row)=={'note_ids','event_ids','voice_id','part_id','channel','track','sounding_midi',
            'onset_seconds','end_seconds','note_on_tick','note_off_tick','velocity'},'LOCAL_PERFORMANCE_NOTE_FIELDS')
        ids=row['note_ids'];require(type(ids) is list and ids and ids[0] in roots,'LOCAL_PERFORMANCE_ATTACK_ROOT')
        chain=[ids[0]]
        while chain[-1] in links:
            target=links[chain[-1]];require(target not in chain,'LOCAL_PERFORMANCE_TIE_CYCLE');chain.append(target)
        require(ids==chain and not seen.intersection(ids),'LOCAL_PERFORMANCE_TIE_CHAIN');seen.update(ids)
        first,note=leaves[ids[0]];last=leaves[ids[-1]][0];voice=next(v for v in voices if v['voice_id']==first['voice_id'])
        require(all(type(row[k]) is type(voice[k]) and row[k]==voice[k] for k in ('voice_id','part_id','channel','track'))
            and type(row['sounding_midi']) is int and row['sounding_midi']==note['sounding_midi']
            and type(row['velocity']) is int and row['velocity']==80
            and row['event_ids']==[leaves[x][0]['event_id'] for x in ids],'LOCAL_PERFORMANCE_NOTE_BINDING')
        ticks=[]
        for t,key in ((event_seconds(first),'onset'),(event_seconds(last,True),'end')):
            require(_q(row[key+'_seconds'])==t,'LOCAL_PERFORMANCE_RATIONAL_SECONDS')
            # Exact quotient/remainder implements ties-to-even independently.
            scaled=t*65534;whole,remainder=divmod(scaled.numerator,scaled.denominator)
            rounded=whole+(2*remainder>scaled.denominator or 2*remainder==scaled.denominator and whole%2==1)
            stored=row['note_on_tick' if key=='onset' else 'note_off_tick']
            require(type(stored) is int and stored==rounded and 0<=stored<2**28
                and abs(Fraction(stored,65534)-t)<=Fraction(1,131068),'LOCAL_PERFORMANCE_TICK')
            ticks.append(stored)
        require(ticks[1]>ticks[0],'LOCAL_PERFORMANCE_POSITIVE_NOTE')
        expected[voice['track']-1].extend([('on',ticks[0],voice['channel'],note['sounding_midi'],80),
            ('off',ticks[1],voice['channel'],note['sounding_midi'],0)])
    require(seen==set(leaves),'LOCAL_PERFORMANCE_NOTE_COVERAGE')
    actual=parse_midi(midi,local_time=True);require(len(actual)==len(voices)+1,'LOCAL_PERFORMANCE_TRACK_COUNT')
    for voice,events,track in zip(voices,expected,actual[1:]):
        events.sort(key=lambda e:(e[1],e[0]=='on',e[3]))
        require(track==[('program',0,voice['channel'],voice['program']),*events],'LOCAL_PERFORMANCE_ACTUAL_MIDI_EVENTS')
        require(max(e[1] for e in events)==round(clock[-1]*65534),'LOCAL_PERFORMANCE_ACTUAL_ENDPOINT')
    return {'status':'SOURCE_TIMED_PERFORMANCE_MIDI_VERIFIED_SCOPED','source_sha256':canonical_digest(source),
        'midi_sha256':hashlib.sha256(midi).hexdigest(),'attacks':len(actual_rows),'note_leaves':len(leaves),
        'endpoint_seconds':timing['endpoint_seconds'],'native_printed_mei_midi':'NOT_QUALIFIED',
        'human_expression':'NOT_COMPUTED','grid':'fixed-rate-seconds-grid-v1'}
