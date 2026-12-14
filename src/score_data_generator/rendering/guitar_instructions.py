"""Source-owned guitar labels/brackets anchored to actual native notation.

These are final SVG carriers, not a claim of Verovio technique support. Music,
fret assignments and native staff/voice placement are never rewritten here.
"""
from collections import defaultdict
import json
import re
from statistics import median
from xml.etree import ElementTree as ET
from score_data_generator.geometry.affine import numbers

SVG='{http://www.w3.org/2000/svg}'
BACKEND='source-owned-fretted-instructions-svg-v1'


def label(row):
    if row['kind']=='string':return '('+str(row['string_numbers'][0])+')'
    if row['kind']=='fret':return str(row['frets'][0])+'fr'
    if row['kind']=='barre':return 'C'+str(row['frets'][0])
    return row['value']


def add(root,score,raster_size):
    tab=getattr(getattr(score,'musical',None),'tablature',None)
    if tab is None or not tab.instructions:return
    if any(n.get('class')=='guitar-instruction' for n in root.iter()):
        raise ValueError('GUITAR_INSTRUCTION_ADAPTER_ALREADY_APPLIED')
    from score_data_generator.rendering.svg_index import SvgIndex
    from score_data_generator.core.wire import json_value
    index=SvgIndex(ET.tostring(root),raster_size)
    original=tuple(root.iter()); events={e.event_id:e for e in score.events}
    nodes={n.get('data-id'):n for n in index.elements if n.get('class')=='note' and not index.hidden[n]}
    def actual(nid):
        n=nodes.get(nid)
        if n is None:return None
        staff=index.ancestor(n,'staff');system=index.ancestor(n,'system');measure=index.ancestor(n,'measure')
        if staff is None or system is None or measure is None:raise ValueError('GUITAR_NATIVE_OWNERSHIP')
        def horizontal(shape):
            match=re.fullmatch(r'M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)',shape.element.get('d',''))
            return match is not None and match[2]==match[4]
        lines=[s for s in index.shapes if s.element in set(staff) and s.element.tag==SVG+'path'
            and s.bbox is not None and horizontal(s)]
        ys=sorted({(s.bbox[1]+s.bbox[3])/2 for s in lines})
        if len(ys)!=(6 if tab.view_kind=='tablature' else 5):raise ValueError('GUITAR_NATIVE_STAFF_LINES')
        spacing=median(b-a for a,b in zip(ys,ys[1:]))
        if tab.view_kind=='tablature':
            texts=[t for t in n.iter(SVG+'text')]
            if len(texts)!=1:raise ValueError('GUITAR_NATIVE_FRET_ANCHOR')
            t=texts[0];x,y=index.matrices[t].apply(float(t.get('x')),float(t.get('y')))
        else:
            heads=[s for s in index.descendant_shapes(n) if index.ancestor(s.element,'notehead') is not None]
            if len(heads)!=1 or heads[0].bbox is None:raise ValueError('GUITAR_NATIVE_HEAD_ANCHOR')
            b=heads[0].bbox;x,y=(b[0]+b[2])/2,(b[1]+b[3])/2
        return dict(node=n,staff=staff,system=system,measure=measure,x=x,y=y,space=spacing,
            top=ys[0],bottom=ys[-1],left=min(s.bbox[0] for s in lines),right=max(s.bbox[2] for s in lines))
    lanes=defaultdict(list)
    for instruction in tab.instructions:
        row=json_value(instruction);start=events[row['event_ids'][0]];end=events[row['event_ids'][-1]]
        timed=lambda e:(e.measure_index,e.onset)
        members=[e for e in score.events if e.voice_id==row['voice_id'] and e.notes
            and timed(start)<=timed(e)<=timed(end)]
        fragments=defaultdict(list)
        for e in members:
            nid=row['note_ids'][0] if e.event_id==start.event_id else row['note_ids'][-1] if e.event_id==end.event_id else e.notes[0].note_id
            a=actual(nid)
            if a is not None:fragments[index.node_numbers[a['system']]].append((e,a))
        for ordinal,(_,members) in enumerate(sorted(fragments.items()),1):
            first,a=members[0];last,b=members[-1];space=a['space']
            point=len(row['event_ids'])==1
            x0=a['x'] if first.event_id==start.event_id else min(x['left'] for _,x in members)+.3*space
            x1=b['x'] if last.event_id==end.event_id else max(x['right'] for _,x in members)-.3*space
            if not point and x1-x0<.75*space:raise ValueError('GUITAR_INSTRUCTION_NATIVE_SPAN_SPACE')
            # Disjoint local x intervals reuse a lane. Stacked chord labels do
            # not silently overwrite each other at a shared note column.
            lane_key=(index.node_numbers[a['system']],start.display_staff_id)
            width=max(.8,len(label(row))*.8)*space
            box=(x0-.2*space,max(x1,x0+width))
            lane=0
            while any(other==lane and left<box[1] and box[0]<right for other,left,right,_ in lanes[lane_key]):lane+=1
            if lane>3:raise ValueError('GUITAR_INSTRUCTION_FOUR_LANE_BOUND')
            # Native stems/beams may rise well above the staff. Reserve the
            # label and bracket against the actual local horizontal interval,
            # not merely the top staff line. The ordinary final ink/page gates
            # still judge this source-owned placement independently.
            obstacles=[s for s in index.shapes if s.visible and s.bbox is not None
                and index.ancestor(s.element,'system') is a['system']
                and s.bbox[0]<box[1] and box[0]<s.bbox[2]]
            baseline=min(min(x['top'] for _,x in members)-1.7*space,
                min((s.bbox[1] for s in obstacles),default=a['top'])-1.25*space)
            for _,left,right,other_baseline in lanes[lane_key]:
                if left<box[1] and box[0]<right:
                    baseline=min(baseline,other_baseline-1.5*space)
            lanes[lane_key].append((lane,*box,baseline))
            measure=a['measure'];matrix=index.matrices[measure].inverse()
            group=ET.SubElement(original[index.node_numbers[measure]-1],SVG+'g',{'class':'guitar-instruction',
                'data-id':row['instruction_id']+'_fragment_'+str(ordinal),'data-instruction-id':row['instruction_id'],
                'data-kind':row['kind'],'data-backend':BACKEND,'data-start-note':row['note_ids'][0],
                'data-end-note':row['note_ids'][-1],'data-event-ids':json.dumps([e.event_id for e,_ in members]),
                'data-start-present':str(first.event_id==start.event_id).lower(),
                'data-end-present':str(last.event_id==end.event_id).lower(),
                'data-start-anchor':f"{a['x']} {a['y']}", 'data-end-anchor':f"{b['x']} {b['y']}",
                'transform':f'matrix({matrix.a} {matrix.b} {matrix.c} {matrix.d} {matrix.e} {matrix.f})'})
            text=ET.SubElement(group,SVG+'text',{'x':str(x0),'y':str(baseline),'font-family':'Liberation',
                'font-size':str(1.1*space),'font-style':'normal','font-weight':'normal','stroke':'none','fill':'black'})
            text.text=label(row)
            if not point:
                y=baseline+.35*space
                ET.SubElement(group,SVG+'path',{'d':f'M{x0} {y} L{x1} {y} L{x1} {y+.4*space}',
                    'fill':'none','stroke':'black','stroke-width':str(.08*space),'data-guitar-role':'extent'})
