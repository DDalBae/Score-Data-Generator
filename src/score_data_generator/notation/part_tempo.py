"""Source-bound part tempo annotation; no event generation or I/O."""
from dataclasses import replace
from fractions import Fraction
import re
from score_data_generator.contracts import canonical_sha256
from score_data_generator.core.temporal import PartClockDomain,TemporalOrigin,PartTempoPoint,PartTempoRamp,document_for
from score_data_generator.core.wire import _wire_value,json_value

POLICY='part-clock-local-bars-v1'


def normalize(value):
    if (type(value) is not dict or set(value)!={'policy_id','origin_source_sha256','time_controls','ramps','sync_seconds'}
            or value['policy_id']!=POLICY or type(value['origin_source_sha256']) is not str
            or re.fullmatch('[0-9a-f]{64}',value['origin_source_sha256']) is None):raise ValueError('PART_CLOCK_SELECTION_FIELDS')
    points=_wire_value(tuple[PartTempoPoint,...],value['time_controls'],'time_controls')
    ramps=_wire_value(tuple[PartTempoRamp,...],value['ramps'],'ramps')
    syncs=_wire_value(tuple[Fraction,...],value['sync_seconds'],'sync_seconds')
    if not 6<=len(points)<=32 or len(ramps)>8 or len(syncs)!=3:raise ValueError('PART_CLOCK_SELECTION_BOUNDS')
    return {**value,'time_controls':json_value(points),'ramps':json_value(ramps),'sync_seconds':json_value(syncs)}


def with_part_tempos(origin,request):
    """Add only clock annotations to a validated immutable local-bar Score."""
    from score_data_generator.core.score import Score
    if type(origin) is dict:origin=Score.from_mapping(origin)
    origin.validate()
    if (type(request) is not dict or set(request)!={'family','seed','split','temporal_domain'}
            or (request['family'],request['seed'],request['split'])!=(origin.family,origin.seed,origin.split)
            or getattr(origin.temporal_domain,'policy_id',None)!='shared-pulse-local-bars-v1'):
        raise ValueError('PART_CLOCK_REQUEST_ORIGIN_SCOPE')
    selected=normalize(request['temporal_domain'])
    if selected['origin_source_sha256']!=origin.semantic_sha256:raise ValueError('PART_CLOCK_ORIGIN_HASH')
    d=origin.temporal_domain;key=canonical_sha256(request);sid='localtime-'+key[:24]
    clock=PartClockDomain(POLICY,d.regions,d.local_bars,d.sync_ids,
        _wire_value(tuple[PartTempoPoint,...],selected['time_controls'],'time_controls'),
        _wire_value(tuple[PartTempoRamp,...],selected['ramps'],'ramps'),
        _wire_value(tuple[Fraction,...],selected['sync_seconds'],'sync_seconds'),
        TemporalOrigin(origin.semantic_sha256,origin.score_id,origin.document_id,origin.input_plan_id,d.quarter_bpm))
    result=replace(origin,score_id=sid,document_id=sid,input_plan_id='local-request-'+key,temporal_domain=clock)
    result.validate()
    return result,document_for(result)


def print_controls(score,part_id,region_id):
    """Presentation references authoritative points; ramp endpoint is named."""
    d=score.temporal_domain;points={c.control_id:c for c in d.time_controls};ramps={r.start_control_id:r for r in d.ramps}
    consumed={r.end_control_id for r in d.ramps if points[r.end_control_id].quarter_offset==4*next(
        x.duration for x in d.regions if x.region_id==points[r.end_control_id].region_id)}
    rows=[]
    for p in d.time_controls:
        if (p.part_id,p.region_id)!=(part_id,region_id) or p.control_id in consumed:continue
        ramp=ramps.get(p.control_id);end=points[ramp.end_control_id] if ramp else None
        prefix=('rit. ' if end.quarter_bpm<p.quarter_bpm else 'accel. ') if end else 'a tempo ' if p.return_to_control_id else ''
        suffix=' = '+str(p.quarter_bpm)+((' to '+str(end.quarter_bpm)) if end else '')
        refs=[p.control_id]+([end.control_id,ramp.transition_id] if ramp else [])
        rows.append({'control_id':p.control_id,'quarter_offset':p.quarter_offset,'bpm':p.quarter_bpm,
            'prefix':prefix,'suffix':suffix,'references':refs})
    return rows
