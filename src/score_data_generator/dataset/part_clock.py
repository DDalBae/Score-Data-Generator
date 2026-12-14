"""Independent part-clock authority, preserved-origin proof and exact integrals."""
from dataclasses import replace
from fractions import Fraction
import re
from .contract import require,canonical_digest
from .tempo_curve import integral_v2
from score_data_generator.core.temporal import LocalTimeDomain

POLICY='part-clock-local-bars-v1'
LAWS={'linear_quarter_period','smoothstep_quarter_period'}


def restored_origin(score):
    d=score.temporal_domain;o=d.origin
    return replace(score,score_id=o.score_id,document_id=o.document_id,input_plan_id=o.input_plan_id,
        temporal_domain=LocalTimeDomain('shared-pulse-local-bars-v1',d.regions,d.local_bars,d.sync_ids,o.prior_quarter_bpm))


def validate(score):
    d=score.temporal_domain;o=d.origin
    require(d.policy_id==POLICY and re.fullmatch('[0-9a-f]{64}',o.source_sha256 or '') is not None
        and o.prior_quarter_bpm==96,'PART_CLOCK_ORIGIN_FIELDS')
    original=restored_origin(score)
    require(canonical_digest(original.as_mapping())==o.source_sha256 and score.score_id!=o.score_id,'PART_CLOCK_MUSIC_ORIGIN_CHANGED')
    # Independent reconstruction includes every event, ID, relation, local bar
    # and state. No composer or preserved PASS receipt supplies this proof.
    from .local_time import validate_source
    validate_source(original.as_mapping())
    parts={p.part_id for p in score.parts};regions={r.region_id:r for r in d.regions}
    require(len(parts)==3 and len(regions)==2 and len(d.sync_seconds)==3 and d.sync_seconds[0]==0
        and all(a<b for a,b in zip(d.sync_seconds,d.sync_seconds[1:])) and d.sync_seconds[-1]<=3600
        and all(t.denominator<=2**20 and abs(t.numerator).bit_length()<=63 for t in d.sync_seconds),
        'PART_CLOCK_SYNC_BOUNDS')
    require(6<=len(d.time_controls)<=32 and len(d.ramps)<=8,'PART_CLOCK_CONTROL_BOUNDS')
    seen=set();points={};prior={};groups={(p,r):[] for p in parts for r in regions}
    occupied={e.event_id for e in score.events}|{n.note_id for e in score.events for n in e.notes}|{r.relation_id for r in score.relations}
    occupied.update(d.sync_ids);occupied.update(b.local_bar_id for b in d.local_bars)
    occupied.update(s.state_id for s in score.state_timeline)
    bars={b.local_bar_id:b for b in d.local_bars}
    for c in d.time_controls:
        require(re.fullmatch('[A-Za-z_][A-Za-z0-9_.-]{0,63}',c.control_id or '') is not None
            and c.control_id not in seen|occupied and c.part_id in parts and c.region_id in regions,
            'PART_CLOCK_POINT_OWNER_OR_ID')
        require(0<=c.quarter_offset<=4*regions[c.region_id].duration and c.quarter_offset.denominator<=2**20
            and type(c.quarter_bpm) is int and 40<=c.quarter_bpm<=200,'PART_CLOCK_RATE_OR_POSITION')
        require(c.quarter_offset==4*regions[c.region_id].duration or any(
            bars[e.anchor.local_bar_id].part_id==c.part_id and bars[e.anchor.local_bar_id].region_id==c.region_id
            and 4*(bars[e.anchor.local_bar_id].start+e.anchor.onset)==c.quarter_offset for e in score.events),
            'PART_CLOCK_POINT_NOT_EVENT_OR_SPAN_ENDPOINT')
        position=(list(regions).index(c.region_id),c.quarter_offset)
        require(c.part_id not in prior or position>prior[c.part_id],'PART_CLOCK_POINT_ORDER')
        if c.return_to_control_id is not None:
            target=points.get(c.return_to_control_id)
            require(target is not None and target.part_id==c.part_id and target.quarter_bpm==c.quarter_bpm,
                'PART_CLOCK_RETURN_SAME_PART_PRIOR_RATE')
        prior[c.part_id]=position;points[c.control_id]=c;seen.add(c.control_id);groups[c.part_id,c.region_id].append(c)
    ramps={}
    for r in d.ramps:
        require(re.fullmatch('[A-Za-z_][A-Za-z0-9_.-]{0,63}',r.transition_id or '') is not None
            and r.transition_id not in seen|occupied and r.law in LAWS,'PART_CLOCK_RAMP_FIELDS')
        a,b=points.get(r.start_control_id),points.get(r.end_control_id)
        require(a is not None and b is not None and a.part_id==b.part_id and a.region_id==b.region_id
            and a.quarter_offset<b.quarter_offset and a.quarter_bpm!=b.quarter_bpm
            and a.control_id not in ramps,'PART_CLOCK_RAMP_OWNER_OR_BOUNDS')
        own=groups[a.part_id,a.region_id];i=own.index(a)
        require(i+1<len(own) and own[i+1]==b,'PART_CLOCK_RAMP_ADJACENT_POINTS')
        ramps[a.control_id]=r;seen.add(r.transition_id)
    segments={}
    for (part,rid),own in groups.items():
        require(own and own[0].quarter_offset==0,'PART_CLOCK_INITIAL_RATE_REQUIRED')
        length=4*regions[rid].duration;rows=[];elapsed=Fraction(0)
        for i,a in enumerate(own):
            end=own[i+1].quarter_offset if i+1<len(own) else length
            if a.quarter_offset==length:
                require(i>0 and own[i-1].control_id in ramps,'PART_CLOCK_UNUSED_ENDPOINT_POINT')
                continue
            r=ramps.get(a.control_id);b=points[r.end_control_id] if r else a
            law=r.law if r else 'constant';span=end-a.quarter_offset
            seconds=(span*Fraction(60,a.quarter_bpm) if not r else integral_v2(law,span,span,Fraction(a.quarter_bpm),Fraction(b.quarter_bpm)))
            rows.append({'start':a.quarter_offset,'end':end,'rate0':Fraction(a.quarter_bpm),'rate1':Fraction(b.quarter_bpm),
                'law':law,'start_seconds':elapsed,'control_id':a.control_id,'end_control_id':b.control_id})
            elapsed+=seconds
        ri=list(regions).index(rid)
        require(elapsed==d.sync_seconds[ri+1]-d.sync_seconds[ri],'PART_CLOCK_SYNC_INTEGRAL_MISMATCH')
        segments[part,rid]=rows
    return segments


def seconds_at(score,segments,part_id,region_id,quarter):
    region=next(r for r in score.temporal_domain.regions if r.region_id==region_id)
    require(0<=quarter<=4*region.duration,'PART_CLOCK_TIME_BOUND')
    row=next(r for r in segments[part_id,region_id] if r['start']<=quarter<=r['end'])
    q=quarter-row['start'];length=row['end']-row['start']
    delta=q*60/row['rate0'] if row['law']=='constant' else integral_v2(row['law'],length,q,row['rate0'],row['rate1'])
    return score.temporal_domain.sync_seconds[score.temporal_domain.regions.index(region)]+row['start_seconds']+delta


def printed_points(score,part_id,region_id):
    """Reader projection of rate/endpoint meaning, independent of MEI writer."""
    d=score.temporal_domain;by_id={p.control_id:p for p in d.time_controls};region=next(r for r in d.regions if r.region_id==region_id)
    incoming={r.end_control_id for r in d.ramps}
    result=[]
    for p in d.time_controls:
        if p.part_id!=part_id or p.region_id!=region_id or p.control_id in incoming and p.quarter_offset==region.duration*4:continue
        r=next((r for r in d.ramps if r.start_control_id==p.control_id),None)
        end=by_id[r.end_control_id] if r else None
        wording=('rit. ' if p.quarter_bpm>end.quarter_bpm else 'accel. ') if end else 'a tempo ' if p.return_to_control_id else ''
        wording+=' = '+str(p.quarter_bpm)+(' to '+str(end.quarter_bpm) if end else '')
        refs=[p.control_id]+([end.control_id,r.transition_id] if r else [])
        result.append((p,wording,' '.join('#'+x for x in refs)))
    return result
