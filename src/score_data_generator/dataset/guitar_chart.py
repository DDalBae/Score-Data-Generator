"""Independent harmony-grid source, primitive, text and capture validation."""
from .contract import require
from score_data_generator.notation.guitar_chart import validate_source
from .tablature_graph import validate_diagram_geometry


def validate_actual(source,visual,alignment,transform,*,_capture_map=None):
    validate_source(source)
    chart=source.get('tablature',{}).get('harmony_chart')
    rows=visual.get('tablature',{}).get('harmony_chart',[])
    clean=alignment.get('tablature',{}).get('harmony_chart',[])
    if chart is None:
        require(not rows and not clean,'GUITAR_CHART_UNREQUESTED_INK');return
    events={e['event_id']:e for e in source['events']}
    measures={events[k]['measure_index'] for k in alignment['event_ids']}
    expected={d['diagram_id']:d for d in chart['diagrams'] if d['measure_index'] in measures}
    require(type(rows) is list and type(clean) is list and len(rows)==len(clean)==len(expected)
        and {r['diagram_id'] for r in rows}=={r['diagram_id'] for r in clean}==set(expected),'GUITAR_CHART_PAGE_MEMBERSHIP')
    objects={o['visual_id']:o for o in visual['objects']};links={l['visual_id']:l for l in alignment['links']}
    regions={r['region_id']:r for r in visual['text_regions']}
    from .primitive_transport import PrimitiveTransport
    replay=PrimitiveTransport(transform['transform'],page_map=_capture_map,
        conservative_clean_bbox=True) if transform else None
    clean_by={r['diagram_id']:r for r in clean}
    for row in rows:
        d=expected[row['diagram_id']];before=clean_by[d['diagram_id']]
        require(all(row.get(k)==before.get(k)==v for k,v in d.items()),'GUITAR_CHART_SOURCE_DIAGRAM_BINDING')
        require(all(row.get(k)==before.get(k) for k in ('visual_id','region_ids','source_shape_numbers','backend','geometry_policy'))
            and row['backend']=='harmony-chord-grid-svg-v1' and row['geometry_policy']=='actual_staff_space_local_clearance_v1',
            'GUITAR_CHART_ACTUAL_POLICY')
        validate_diagram_geometry(d,before['primitives'])
        obj=objects.get(row['visual_id']);link=links.get(row['visual_id'])
        require(obj is not None and link is not None and obj['class_key']=='tablature_chord_diagram'
            and obj.get('guitar_chart_id')==link.get('guitar_chart_id')==d['diagram_id']
            and obj.get('harmony_id')==link.get('harmony_id')==d['harmony_id']
            and obj['semantic_event_ids']==link['event_ids']==obj['tone_ids']==link['note_ids']==[]
            and obj['voice_id'] is None and obj['measure_number']==d['measure_index']
            and obj['source_shape_numbers']==row['source_shape_numbers'],'GUITAR_CHART_HARMONY_OWNER_NOT_PERFORMANCE')
        text=[regions.get(k) for k in row['region_ids']]
        require(len(text)==2 and all(r is not None and r.get('guitar_chart_id')==d['diagram_id']
            and r.get('harmony_id')==d['harmony_id'] and r.get('part_id')==d['part_id'] for r in text),
            'GUITAR_CHART_TEXT_OWNERSHIP')
        require(sorted((r['role'],r['text']) for r in text)==sorted([('guitar_chart_label',d['printed_label']),
            ('guitar_chart_fret',str(d['first_fret'])+'fr')]),'GUITAR_CHART_LABEL_CAPO_FRET')
        if replay:
            require(len(row['primitives'])==len(before['primitives']),'GUITAR_CHART_CAPTURE_PRIMITIVES')
            for a,b in zip(before['primitives'],row['primitives'],strict=True):
                require({k:v for k,v in a.items() if k!='geometry'}=={k:v for k,v in b.items() if k!='geometry'},'GUITAR_CHART_CAPTURE_ROLES')
                replay.validate(a['geometry'],b['geometry'],prefix='GUITAR_CHART')
            for key in ('native_anchor_geometry','staff_bounds_geometry'):
                replay.validate(before[key],row[key],prefix='GUITAR_CHART_REFERENCE')
        else:
            require(row==before,'GUITAR_CHART_CLEAN_ALIGNMENT')
            strings=sorted((p for p in row['primitives'] if p['role']=='string'),key=lambda p:p['string_number'])
            left=strings[-1]['geometry']['points'][0][0];right=strings[0]['geometry']['points'][0][0]
            space=(right-left)/800*180
            bounds=row['staff_bounds_geometry']['points'];anchor=row['native_anchor_geometry']['points'][0]
            # Bind the reference to actual staff carriers. Moving a whole grid
            # together with its self-reported reference must still be rejected.
            lines=[o for o in objects.values() if o['class_key']=='staff_line'
                and o.get('display_staff_id')==obj['display_staff_id']
                and o.get('measure_number')==d['measure_index']]
            from score_data_generator.notation.text_lanes import presentation_staff_lines
            line_count=presentation_staff_lines(source,obj['display_staff_id'])
            require(bool(lines),'GUITAR_CHART_ACTUAL_STAFF_CARRIERS')
            points=[o['geometry']['points'] for o in lines]
            require(all(p and max(q[1] for q in p)-min(q[1] for q in p)<1e-5 for p in points),
                'GUITAR_CHART_HORIZONTAL_STAFF_CARRIERS')
            ys=[]
            for y in sorted(p[0][1] for p in points):
                if not ys or abs(y-ys[-1])>1e-5:ys.append(y)
            require(len(ys)==line_count,'GUITAR_CHART_ACTUAL_STAFF_CARRIERS')
            require(abs(ys[0]-bounds[0][1])<1e-5 and abs(ys[-1]-bounds[1][1])<1e-5
                and abs(min(q[0] for p in points for q in p)-bounds[0][0])<1e-5
                and abs(max(q[0] for p in points for q in p)-bounds[1][0])<1e-5
                and all(abs(b-a-space)<1e-5 for a,b in zip(ys,ys[1:])),
                'GUITAR_CHART_STAFF_REFERENCE_BINDING')
            width=max(1000,len(d['printed_label'])*120)*space/180
            wanted=max(bounds[0][0]+.6*space,min(anchor[0],bounds[1][0]-width-.6*space))+160*space/180
            require(abs(left-wanted)<1e-5 and bounds[0][1]<bounds[1][1]
                and abs(bounds[1][1]-anchor[1])<1e-5,'GUITAR_CHART_ACTUAL_COLUMN')
            require(abs(anchor[0]-bounds[0][0]-space)<1e-5,'GUITAR_CHART_MEASURE_LEGEND_COLUMN')
            require(obj['geometry']['bbox_xyxy'][1]>bounds[1][1], 'GUITAR_CHART_BELOW_STAFF')


def validate_capture(source,child,alignment,clean_payload,transform):
    clean=clean_payload.get('visual_truth',clean_payload)
    require(alignment.get('tablature',{}).get('harmony_chart')==clean.get('tablature',{}).get('harmony_chart'),
        'GUITAR_CHART_CAPTURE_PARENT')
    validate_actual(source,clean,alignment,None)
    from .primitive_transport import PrimitiveTransport
    replay=PrimitiveTransport(transform['transform'],conservative_clean_bbox=True)
    for key,id_key in (('objects','visual_id'),('text_regions','region_id')):
        a={r[id_key]:r for r in clean[key] if r.get('guitar_chart_id')}
        b={r[id_key]:r for r in child[key] if r.get('guitar_chart_id')}
        require(a.keys()==b.keys(),'GUITAR_CHART_CAPTURE_INVENTORY')
        for identity,row in a.items():
            require(all(b[identity].get(k)==v for k,v in row.items() if k not in {'geometry','baseline','visibility'}),'GUITAR_CHART_CAPTURE_OWNER')
            replay.validate(row['geometry'],b[identity]['geometry'],prefix='GUITAR_CHART_OBJECT')
            if 'baseline' in row and row['baseline']['kind']!='NOT_COMPUTED':
                replay.validate(row['baseline'],b[identity]['baseline'],prefix='GUITAR_CHART_BASELINE')
