"""Bind actual source-owned fretted technique fragments and outlined labels."""
import json
from score_data_generator.geometry.affine import numbers
from score_data_generator.geometry.frames import PageFrames
from .geometry import envelope_for_shapes, geometry_for_shape
from .ontology import ontology_id
from .semantic_join import source_id
from .ownership import projected_staff_fields


def add(index,source,owner,regions,objects,links):
    from score_data_generator.rendering.guitar_instructions import BACKEND,label
    declaration={r['instruction_id']:r for r in source.get('tablature',{}).get('instructions',[])}
    if not declaration:return []
    events={e['event_id']:e for e in source['events']};rows=[]
    for node in index.elements:
        if node.get('class')!='guitar-instruction' or index.hidden[node]:continue
        identity=node.get('data-instruction-id');row=declaration.get(identity)
        if (row is None or node.get('data-backend')!=BACKEND or node.get('data-kind')!=row['kind']
                or node.get('data-start-note')!=row['note_ids'][0] or node.get('data-end-note')!=row['note_ids'][-1]):
            raise ValueError('GUITAR_ACTUAL_DECLARATION')
        eids=json.loads(node.get('data-event-ids','null'))
        if not eids or any(e not in events or events[e]['voice_id']!=row['voice_id'] for e in eids):
            raise ValueError('GUITAR_ACTUAL_FRAGMENT_EVENTS')
        event=events[eids[0]];sid=source_id(node)
        text=[r for r in regions if r.get('role')=='guitar_instruction' and r.get('source_svg_id')==sid]
        if len(text)!=1 or text[0]['text']!=label(row):raise ValueError('GUITAR_ACTUAL_TEXT')
        shapes=[s for s in index.descendant_shapes(node) if s.visible]
        primitives=[s for s in shapes if s.element.get('data-guitar-role')]
        if (len(primitives)!=(1 if len(row['event_ids'])==2 else 0)
                or any(s.element.get('data-guitar-role')!='extent' for s in primitives)):
            raise ValueError('GUITAR_ACTUAL_SPAN_PRIMITIVE')
        ownership=owner(node);ownership.update({k:event[k] for k in ('semantic_staff_id','display_staff_id','voice_id')})
        ownership.update(projected_staff_fields(source,event['display_staff_id']))
        vid=ownership['page_id']+'.visual_guitar_'+str(index.node_numbers[node])
        obj=dict(visual_id=vid,ontology_id=ontology_id('guitar_instruction'),class_key='guitar_instruction',
            source_svg_id=sid,source_shape_number=shapes[0].shape_number,source_shape_numbers=[s.shape_number for s in shapes],
            geometry=envelope_for_shapes(index,shapes),visibility='VISIBLE',semantic_event_ids=row['event_ids'],
            tone_ids=row['note_ids'],relation_ids=[],state_id=None,notation_role='guitar_instruction',
            instruction_id=identity,**ownership)
        objects.append(obj)
        links.append(dict(visual_id=vid,event_ids=row['event_ids'],note_ids=row['note_ids'],relation_ids=[],
            state_id=None,source_svg_id=sid,instruction_id=identity,ownership_validation='PASSED',**ownership))
        text[0].update(instruction_id=identity,event_ids=row['event_ids'],note_ids=row['note_ids'],part_id=row['part_id'],
            **{k:event[k] for k in ('semantic_staff_id','display_staff_id','voice_id')})
        matrix=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster@index.matrices[node]
        anchors=[]
        for attr in ('data-start-anchor','data-end-anchor'):
            values=numbers(node.get(attr,''))
            if len(values)!=2:raise ValueError('GUITAR_ACTUAL_NATIVE_ANCHOR')
            p=list(matrix.apply(*values));anchors.append(dict(kind='point',frame='CLEAN_PX',points=[p],bbox_xyxy=[*p,*p]))
        rows.append(dict(**row,fragment_id=sid,fragment_event_ids=eids,visual_id=vid,region_id=text[0]['region_id'],
            start_present=node.get('data-start-present')=='true',end_present=node.get('data-end-present')=='true',
            backend=BACKEND,primitives=[dict(role='extent',shape_number=s.shape_number,geometry=geometry_for_shape(index,s)) for s in primitives],
            native_start_geometry=anchors[0],native_end_geometry=anchors[1]))
    return rows
