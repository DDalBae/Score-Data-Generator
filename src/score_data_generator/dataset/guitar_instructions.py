"""Portable fretted labels and span endpoints; no composer/native imports."""
from .contract import require
from score_data_generator.notation.guitar_instructions import validate, SPANS


def text(row):
    if row['kind']=='string':return '('+str(row['string_numbers'][0])+')'
    if row['kind']=='fret':return str(row['frets'][0])+'fr'
    if row['kind']=='barre':return 'C'+str(row['frets'][0])
    return row['value']


def owns_fragment(source,visual,obj,numbers):
    """A validated bracket keeps global endpoints, but owns local span ink."""
    if (obj.get('class_key'),obj.get('ontology_id')) != ('guitar_instruction','omr.visual.v1/guitar_instruction'):
        return False
    rows=[r for r in visual.get('tablature',{}).get('instructions',[]) if r['visual_id']==obj['visual_id']]
    if len(rows)!=1:return False
    row=rows[0];events={e['event_id']:e for e in source['events']}
    from .grouped_graph import _ratio
    pos=lambda e:(e['measure_index'],_ratio(e['onset']))
    start,end=(events[row['event_ids'][i]] for i in (0,-1))
    local=[e for e in events.values() if e['voice_id']==row['voice_id'] and e['notes']
        and e['measure_index'] in numbers and pos(start)<=pos(e)<=pos(end)]
    return (bool(local) and row['fragment_event_ids']==[e['event_id'] for e in local]
        and obj['source_svg_id']==row['fragment_id'] and obj.get('instruction_id')==row['instruction_id']
        and obj['semantic_event_ids']==row['event_ids'] and obj['tone_ids']==row['note_ids']
        and all(obj.get(k)==local[0].get(k) for k in ('semantic_staff_id','display_staff_id','voice_id'))
        and obj.get('measure_number')==local[0]['measure_index'])


def validate_actual(source,visual,alignment,transform,*,_capture_map=None):
    validate(source)
    selected={r['instruction_id']:r for r in source.get('tablature',{}).get('instructions',[])}
    actual=visual.get('tablature',{}).get('instructions',[])
    clean=alignment.get('tablature',{}).get('instructions',[])
    require(type(actual) is list and type(clean) is list and len(actual)==len(clean),'GUITAR_FRAGMENT_ROWS')
    if not selected:
        require(not actual and not clean,'GUITAR_UNREQUESTED_FRAGMENTS')
        return
    events={e['event_id']:e for e in source['events']};page=set(alignment['event_ids'])
    from .grouped_graph import _ratio
    position=lambda e:(e['measure_index'],_ratio(e['onset']))
    def members(row):
        start,end=(events[row['event_ids'][i]] for i in (0,-1))
        return {e['event_id'] for e in events.values() if e['event_id'] in page and e['voice_id']==row['voice_id']
            and e['notes'] and position(start)<=position(e)<=position(end)}
    expected={key:members(row) for key,row in selected.items() if members(row)}
    require({r.get('instruction_id') for r in actual}==set(expected)
        and len({r['fragment_id'] for r in actual})==len(actual),'GUITAR_FRAGMENT_MEMBERSHIP')
    objects={o['visual_id']:o for o in visual['objects']};links={l['visual_id']:l for l in alignment['links']}
    regions={r['region_id']:r for r in visual['text_regions']}
    from .primitive_transport import PrimitiveTransport,clean_linear_geometry
    replay=PrimitiveTransport(transform['transform'],page_map=_capture_map) if transform else None
    for identity,wanted in expected.items():
        fragments=[r for r in actual if r['instruction_id']==identity]
        flattened=[e for r in fragments for e in r['fragment_event_ids']]
        require(len(flattened)==len(set(flattened)) and set(flattened)==wanted,'GUITAR_FRAGMENT_TIME_COVERAGE')
    for row,before in zip(actual,clean,strict=True):
        declaration=selected[row['instruction_id']]
        require(all(row.get(k)==before.get(k)==v for k,v in declaration.items())
            and all(row.get(k)==before.get(k) for k in ('fragment_id','fragment_event_ids','start_present','end_present','backend','visual_id','region_id'))
            and row['backend']=='source-owned-fretted-instructions-svg-v1',
            'GUITAR_ACTUAL_SOURCE')
        obj=objects.get(row['visual_id']);link=links.get(row['visual_id']);region=regions.get(row['region_id'])
        require(obj is not None and link is not None and region is not None and obj['class_key']=='guitar_instruction'
            and obj['instruction_id']==link['instruction_id']==region['instruction_id']==row['instruction_id']
            and obj['tone_ids']==link['note_ids']==region['note_ids']==row['note_ids']
            and obj['semantic_event_ids']==link['event_ids']==region['event_ids']==row['event_ids']
            and region['role']=='guitar_instruction' and region['text']==text(row),'GUITAR_ACTUAL_LINKS')
        require(row['start_present']==(row['event_ids'][0] in row['fragment_event_ids'])
            and row['end_present']==(row['event_ids'][-1] in row['fragment_event_ids']), 'GUITAR_FRAGMENT_ENDPOINT_FLAGS')
        require(len(row['primitives'])==(1 if row['kind'] in SPANS else 0),'GUITAR_FRAGMENT_EXTENT')
        for primitive in before['primitives']:
            clean_linear_geometry(primitive['geometry'],prefix='GUITAR_INSTRUCTION')
            points=primitive['geometry'].get('points',[])
            require(primitive['role']=='extent' and len(points)>=3 and points[0][0]<points[-1][0]
                and points[-1][1]>points[0][1],'GUITAR_EXTENT_DIRECTION')
        if transform is None:
            require(row==before,'GUITAR_CLEAN_PARITY')
            for end,key in ((0,'native_start_geometry'),(-1,'native_end_geometry')):
                if not row['start_present' if end==0 else 'end_present']:continue
                nid=row['note_ids'][end]
                carriers=[o for o in objects.values() if o.get('tone_ids')==[nid]
                    and (o['class_key'].startswith('notehead_') or o['class_key']=='tablature_fret')]
                require(len(carriers)==1,'GUITAR_NATIVE_ENDPOINT_CARRIER')
                anchor=before[key]['points'][0];box=carriers[0]['geometry']['bbox_xyxy']
                require(box[0]-1<=anchor[0]<=box[2]+1,'GUITAR_NATIVE_ENDPOINT_X')
        else:
            for left,right in zip(before['primitives'],row['primitives'],strict=True):
                require((left['role'],left['shape_number'])==(right['role'],right['shape_number']),'GUITAR_CAPTURE_PRIMITIVE')
                replay.validate(left['geometry'],right['geometry'],prefix='GUITAR_INSTRUCTION')
            for key in ('native_start_geometry','native_end_geometry'):
                replay.validate(before[key],row[key],prefix='GUITAR_INSTRUCTION_ANCHOR')


def validate_capture(source,child,alignment,clean_payload,transform):
    clean=clean_payload.get('visual_truth',clean_payload)
    require(alignment.get('tablature',{}).get('instructions')==clean.get('tablature',{}).get('instructions'),
        'GUITAR_CAPTURE_ACTUAL_CLEAN_PARENT')
    validate_actual(source,clean,alignment,None)
    from .primitive_transport import PrimitiveTransport
    replay=PrimitiveTransport(transform['transform'],conservative_clean_bbox=True)
    for key,field in (('objects','visual_id'),('text_regions','region_id')):
        before={r[field]:r for r in clean[key] if r.get('instruction_id')}
        after={r[field]:r for r in child[key] if r.get('instruction_id')}
        require(before.keys()==after.keys(),'GUITAR_CAPTURE_INVENTORY')
        for identity,row in before.items():
            require(all(after[identity].get(k)==v for k,v in row.items() if k not in {'geometry','baseline','visibility'}),
                'GUITAR_CAPTURE_OWNERSHIP')
            replay.validate(row['geometry'],after[identity]['geometry'],prefix='GUITAR_CAPTURE')
            if 'baseline' in row and row['baseline']['kind'] != 'NOT_COMPUTED':
                replay.validate(row['baseline'],after[identity]['baseline'],prefix='GUITAR_CAPTURE_BASELINE')
