"""Literal touch-head/ledger geometry, separate from performed note leaves."""
from fractions import Fraction
from statistics import median
from .ledger_alignment import ledger_steps
from .pitch_alignment import expected_staff_step, PITCH_TOLERANCE_STAFF_SPACES


def touch_ledger_ownership(source, visual):
    """Return verified touch-only strokes; shared base strokes keep both uses.

    No ledger or head is constructed. Each required stroke must be present in
    the final frame. These references never join the performed tone count.
    """
    def check(condition, code):
        if not condition:raise ValueError('HARMONIC_REFERENCE_'+code)
    rows=source.get('instrument_techniques',{}).get('harmonics',[])
    if not rows or source.get('tablature',{}).get('view_kind')=='tablature':return set()  # TAB references use actual fret geometry, never pitched ledgers.
    check(visual['coordinate_space']=='CLEAN_PX','FRAME')
    events={e['event_id']:e for e in source['events']}
    objects=visual['objects'];exclusive=set()
    for row in rows:
        event=events[row['event_id']]
        heads=[o for o in objects if o.get('class_key')=='harmonic_touch'
            and o.get('harmonic_control_id')==row['control_id']]
        if not heads:continue  # Actual page membership is checked by the caller.
        check(len(heads)==1,'HEAD_CARDINALITY');head=heads[0]
        same=lambda o:all(o.get(k)==head.get(k) for k in ('page_id','system_id','measure_id','display_staff_id'))
        lines=[o for o in objects if o.get('class_key')=='staff_line' and same(o)]
        check(len(lines)==5,'FIVE_ACTUAL_LINES')
        ys=sorted((o['geometry']['bbox_xyxy'][1]+o['geometry']['bbox_xyxy'][3])/2 for o in lines)
        space=median(b-a for a,b in zip(ys,ys[1:]));check(space>0,'SPACE')
        box=head['geometry']['bbox_xyxy'];x=(box[0]+box[2])/2;y=(box[1]+box[3])/2
        time=(event['measure_index'],Fraction(**event['onset']))
        active=[s for s in source['state_timeline'] if s['staff_id']==event['display_staff_id']
            and (s['measure_index'],Fraction(**s['onset']))<=time]
        check(bool(active),'ACTIVE_CLEF')
        state=max(active,key=lambda s:(s['measure_index'],Fraction(**s['onset'])))
        expected=expected_staff_step(row['touch_pitch'],{**state,'written_pitch_is_display_pitch':True})
        observed=2*(ys[2]-y)/space
        check(abs(observed-expected)/2<=PITCH_TOLERANCE_STAFF_SPACES,'ACTUAL_PITCH')
        for level in ledger_steps(expected):
            matches=[]
            for o in objects:
                if o.get('class_key')!='ledger_line' or not same(o):continue
                g=o['geometry'];points=g.get('points',[])
                check(g.get('frame')=='CLEAN_PX' and g.get('kind') in {'polyline','centerline'} and len(points)>=2,'ACTUAL_STROKE')
                if min(p[0] for p in points)<=x<=max(p[0] for p in points) and all(abs(2*(ys[2]-p[1])/space-level)/2<=PITCH_TOLERANCE_STAFF_SPACES for p in points):
                    matches.append(o)
            check(len(matches)==1,'REQUIRED_LEDGER')
            stroke=matches[0];xs=[p[0] for p in stroke['geometry']['points']]
            shared=False
            for base in objects:
                if not base.get('class_key','').startswith('notehead_') or not same(base):continue
                b=base['geometry']['bbox_xyxy'];bx=(b[0]+b[2])/2;by=(b[1]+b[3])/2
                # Main alignment independently verifies the exact base pitch.
                base_step=round(2*(ys[2]-by)/space)
                if min(xs)<=bx<=max(xs) and level in ledger_steps(base_step):shared=True
            if not shared:exclusive.add(stroke['visual_id'])
    return exclusive
