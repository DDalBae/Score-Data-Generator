"""Actual chord-grid primitives, harmony ownership and page-space geometry."""
from .geometry import envelope_for_shapes
from .ownership import projected_staff_fields
from .ontology import ontology_id
from .semantic_join import source_id
from .tablature import diagram_primitives


def add(index,source,owner,regions,objects,links):
    chart=source.get('tablature',{}).get('harmony_chart')
    if chart is None:return []
    from score_data_generator.dataset.tablature_graph import validate_diagram_geometry
    selected={d['diagram_id']:d for d in chart['diagrams']}
    staves={s['part_id']:s for s in source['staves']};result=[]
    for node in index.elements:
        if node.get('class')!='guitar-chart-diagram' or index.hidden[node]:continue
        identity=source_id(node);d=selected.get(identity)
        if (d is None or node.get('data-harmony-id')!=d['harmony_id'] or node.get('data-part-id')!=d['part_id']
                or node.get('data-backend')!='harmony-chord-grid-svg-v1' or node.get('data-first-fret')!=str(d['first_fret'])
                or node.get('data-geometry-policy')!='actual_staff_space_local_clearance_v1'):
            raise ValueError('GUITAR_CHART_ACTUAL_DECLARATION')
        text=[r for r in regions if r.get('source_svg_id')==identity and r['role'] in ('guitar_chart_label','guitar_chart_fret')]
        if sorted((r['role'],r['text']) for r in text)!=sorted([('guitar_chart_label',d['printed_label']),('guitar_chart_fret',str(d['first_fret'])+'fr')]):
            raise ValueError('GUITAR_CHART_ACTUAL_LABELS')
        shapes=[s for s in index.descendant_shapes(node) if s.visible]
        primitives=diagram_primitives(index,shapes)
        validate_diagram_geometry(d,primitives)
        ownership=owner(node);sid=staves[d['part_id']]['staff_id']
        if ownership['measure_number']!=d['measure_index']:raise ValueError('GUITAR_CHART_MEASURE_OWNER')
        ownership.update(semantic_staff_id=sid,display_staff_id=sid,voice_id=None)
        ownership.update(projected_staff_fields(source,sid))
        vid=ownership['page_id']+'.visual_chart_'+str(index.node_numbers[node])
        shape_numbers=[s.shape_number for s in shapes]
        obj=dict(visual_id=vid,ontology_id=ontology_id('tablature_chord_diagram'),class_key='tablature_chord_diagram',
            source_svg_id=identity,source_shape_number=shape_numbers[0],source_shape_numbers=shape_numbers,
            geometry=envelope_for_shapes(index,shapes),visibility='VISIBLE',semantic_event_ids=[],tone_ids=[],
            relation_ids=[],state_id=None,notation_role='harmony_chord_diagram',guitar_chart_id=identity,
            harmony_id=d['harmony_id'],**ownership)
        objects.append(obj)
        links.append(dict(visual_id=vid,event_ids=[],note_ids=[],relation_ids=[],state_id=None,source_svg_id=identity,
            guitar_chart_id=identity,harmony_id=d['harmony_id'],ownership_validation='PASSED',**ownership))
        for region in text:
            region.update(guitar_chart_id=identity,harmony_id=d['harmony_id'],part_id=d['part_id'],
                semantic_staff_id=sid,display_staff_id=sid,voice_id=None)
            region.update(projected_staff_fields(source,sid))
        from score_data_generator.geometry.affine import numbers
        from score_data_generator.geometry.frames import PageFrames
        matrix=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster@index.matrices[node]
        def reference(attr,count):
            values=numbers(node.get(attr,''))
            if len(values)!=2*count:raise ValueError('GUITAR_CHART_ACTUAL_REFERENCE')
            points=[list(matrix.apply(*values[i:i+2])) for i in range(0,len(values),2)]
            return dict(kind='point' if count==1 else 'polyline',frame='CLEAN_PX',points=points,
                bbox_xyxy=[min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)])
        result.append(dict(**d,visual_id=vid,region_ids=[r['region_id'] for r in text],source_shape_numbers=shape_numbers,
            primitives=primitives,backend='harmony-chord-grid-svg-v1',geometry_policy='actual_staff_space_local_clearance_v1',
            native_anchor_geometry=reference('data-chart-anchor',1),staff_bounds_geometry=reference('data-chart-staff-bounds',2)))
    return result
