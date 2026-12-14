"""Independent local-bar/source to MEI reference and time checks."""
from xml.etree import ElementTree as ET
from .contract import require
from score_data_generator.core.score import Score
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.temporal import FreeEvent, event_region, event_part, is_free, is_part_clock, bar_display_id


def validate_mei(semantic,document,payload):
    require(type(payload) is bytes and len(payload)<=8*1024**2 and b'<!DOCTYPE' not in payload.upper(),'TEMPORAL_MEI_BOUND')
    score=Score.from_mapping(semantic);eng=EngravingPlan.from_mapping(document,score)
    root=ET.fromstring(payload);ns='{http://www.music-encoding.org/ns/mei}'
    xid='{http://www.w3.org/XML/1998/namespace}id'
    nodes={n.get(xid):n for n in root.iter() if n.get(xid)}
    require(len(nodes)==sum(n.get(xid) is not None for n in root.iter()),'TEMPORAL_MEI_DUPLICATE_ID')
    carriers=list(root.iter(ns+'measure'))
    require([n.get(xid) for n in carriers]==[w.window_id for w in eng.temporal_document.windows],'TEMPORAL_MEI_WINDOWS')
    by_bar={b.local_bar_id:b for b in score.temporal_domain.local_bars}
    selected=eng.temporal_document.selected_part_ids
    wanted=[e for e in score.events if event_part(score,e) in selected]
    require({n.get(xid) for tag in ('note','rest') for n in root.iter(ns+tag)}=={e.event_id for e in wanted},'TEMPORAL_MEI_EVENT_COVERAGE')
    for event in wanted:
        node=nodes[event.event_id]
        require(node.tag==ns+event.kind and node.get('dur')==str(event.notated_duration.base)
            and int(node.get('dots','0'))==event.notated_duration.dots,'TEMPORAL_MEI_DURATION')
        if event.notes:
            p=event.notes[0].written_pitch
            require(node.get('pname')==p.step and node.get('oct')==str(p.octave),'TEMPORAL_MEI_PITCH')
    staves=[s for s in score.staves if s.part_id in selected]
    if is_part_clock(score):
        from .part_clock import printed_points
        required={p.control_id for s in staves for w in eng.temporal_document.windows
            for p,_,_ in printed_points(score,s.part_id,w.region_id)}
        require({n.get(xid) for n in root.iter(ns+'tempo')}==required,'PART_CLOCK_MEI_CONTROL_COVERAGE')
    for window,carrier in zip(eng.temporal_document.windows,carriers):
        require(carrier.get('metcon')=='false' and carrier.get('type')=='LAYOUT_ONLY_render_window'
            and carrier.get('corresp')=='#'+window.region_id,'TEMPORAL_MEI_CARRIER_NOT_MUSIC_BAR')
        actual=list(carrier.findall(ns+'staff'))
        require([n.get('n') for n in actual]==[str(s.number) for s in staves],'TEMPORAL_MEI_VIEW_STAVES')
        for typed,staff in zip(staves,actual):
            bars=[by_bar[bid] for bid in window.local_bar_ids if by_bar[bid].part_id==typed.part_id]
            voices=[v for v in score.voices if v.semantic_staff_id==typed.staff_id]
            layers=staff.findall(ns+'layer')
            require([n.get('n') for n in layers]==[str(v.number) for v in voices],'TEMPORAL_MEI_VOICE_LAYERS')
            for voice,layer in zip(voices,layers):
                if bars:
                    expected=[e.event_id for bar in bars for e in sorted((e for e in wanted if not isinstance(e,FreeEvent)),key=lambda e:e.anchor.onset)
                        if e.anchor.local_bar_id==bar.local_bar_id and e.voice_id==voice.voice_id]
                else:
                    expected=[e.event_id for e in wanted if isinstance(e,FreeEvent) and e.voice_id==voice.voice_id]
                    require(not list(layer.iter(ns+'barLine')) and not list(layer.iter(ns+'mRest')),'FREE_MEI_NOT_METER_FILL')
                    if not expected:
                        wait=next(w for w in score.temporal_domain.waits if w.voice_id==voice.voice_id)
                        node=nodes.get(wait.instruction_id)
                        require(node is not None and node.tag==ns+'dir' and node.text=='wait until S2'
                            and node.get('staff')==str(typed.number) and node.get('corresp')=='#'+wait.end_sync_id,'FREE_MEI_WAIT')
                        require(all(n.get('type')=='LAYOUT_ONLY_wait_carrier' for n in layer),'FREE_MEI_SPACER_IS_NOT_EVENT')
                observed=[n.get(xid) for n in layer.iter() if n.tag in (ns+'note',ns+'rest')]
                require(observed==expected,'TEMPORAL_MEI_PART_EVENT_ORDER')
            require([n.get('corresp') for n in staff.iter(ns+'barLine')]==['#'+b.local_bar_id for b in bars[1:]],'TEMPORAL_MEI_LOCAL_BARLINE_ORDER')
            for bar in bars:
                node=nodes[bar_display_id(score,bar,typed)+'_number']
                require(node.tag==ns+'dir' and node.text==str(bar.local_number) and node.get('corresp')=='#'+bar.local_bar_id
                    and node.get('staff')==str(typed.number),'TEMPORAL_MEI_LOCAL_NUMBER')
            if not bars:
                instruction=nodes.get(window.region_id+'_instruction_'+typed.staff_id)
                require(instruction is not None and instruction.text=='Cadenza (senza misura)'
                    and instruction.get('staff')==str(typed.number),'FREE_MEI_INSTRUCTION')
                visibility=nodes.get(window.window_id+'_meter_sig_'+typed.staff_id)
                require(visibility is not None and visibility.tag==ns+'meterSig' and visibility.get('visible')=='false','FREE_MEI_NO_NUMERIC_METER')
            if is_part_clock(score):
                from .part_clock import printed_points
                instruction=nodes.get(window.window_id+'_sync_only_'+typed.staff_id)
                require(instruction is not None and instruction.text=='Sync points only'
                    and instruction.get('staff')==str(typed.number),'PART_CLOCK_MEI_SYNC_INSTRUCTION')
                for point,wording,refs in printed_points(score,typed.part_id,window.region_id):
                    node=nodes.get(point.control_id)
                    require(node is not None and node.tag==ns+'tempo' and node.get('staff')==str(typed.number)
                        and node.get('mm')==str(point.quarter_bpm) and node.get('mm.unit')=='4'
                        and node.get('corresp')==refs and ''.join(node.itertext()).strip()==wording.strip()
                        and node.get('midi.bpm') is None,'PART_CLOCK_MEI_POINT')
                require(not any(nodes.get('tempo_'+s.staff_id) is not None for s in staves),'PART_CLOCK_COMPETING_GLOBAL_TEMPO')
    for r in score.relations:
        if set(r.event_ids)<={e.event_id for e in wanted}:
            node=nodes.get(r.relation_id)
            require(node is not None and node.tag==ns+r.kind,'TEMPORAL_MEI_RELATION_COVERAGE')
            if r.kind in ('tie','slur'):require(node.get('startid')=='#'+r.note_ids[0] and node.get('endid')=='#'+r.note_ids[-1],'TEMPORAL_MEI_TIE')
            if r.kind=='tuplet':require((node.get('num'),node.get('numbase'))==tuple(map(str,r.ratio)),'TEMPORAL_MEI_TUPLET')
    return {'status':'TEMPORAL_MEI_VERIFIED','events':len(wanted),'render_windows':len(carriers)}
