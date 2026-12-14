"""Actual source-owned ensemble mode labels and print omissions."""
from score_data_generator.notation.ensemble_display import labels,selected,system_topology
from .semantic_join import source_id
from .geometry import envelope_for_shapes


def bind(index,graph,engraving,owner,truth,alignment):
    if selected(graph) is None:return
    numbers={n for s in engraving['systems'] if s['page_number']==truth['page_no'] for n in s['measure_numbers']}
    expected=[r for r in labels(graph) if r['measure_index'] in numbers]
    nodes=[n for n in index.elements if 'dir' in n.get('class','').split()
        and n.get('data-type')=='ensemble_display_mode' and not index.hidden[n]]
    if {source_id(n) for n in nodes}!={r['label_id'] for r in expected}:
        raise ValueError('ENSEMBLE_MODE_LABEL_NATIVE_MEMBERSHIP')
    rows=[]
    staves={s['staff_id']:s['number'] for s in graph['staves']}
    for row in expected:
        node=next(n for n in nodes if source_id(n)==row['label_id'])
        owned=owner(node)
        regions=[r for r in truth['text_regions'] if r.get('source_svg_id')==row['label_id']]
        shapes=index.descendant_shapes(node)
        if (owned['measure_number']!=row['measure_index'] or node.get('data-staff')!=str(staves[row['display_staff_id']])
                or node.get('data-tstamp')!='1' or not shapes or len(regions)!=1 or regions[0]['text']!=row['text']):
            raise ValueError('ENSEMBLE_MODE_LABEL_NATIVE_OWNER_TEXT')
        regions[0].update(owner_kind='ensemble_display',ensemble_label_id=row['label_id'],
            display_staff_id=row['display_staff_id'],source_alignment='PASSED')
        rows.append({**row,**owned,'display_staff_id':row['display_staff_id'],'source_svg_id':source_id(node),
            'text_region_id':regions[0]['region_id'],'shape_numbers':[s.shape_number for s in shapes],
            'native_attributes':{k:node.get('data-'+k) for k in ('type','staff','tstamp')},
            'geometry':envelope_for_shapes(index,shapes),'source_alignment':'PASSED'})
    omitted=[e for s in engraving['systems'] if s['page_number']==truth['page_no']
        for e in system_topology(graph,s['measure_numbers'])['omitted_event_ids']]
    record={'labels':rows,'omitted_empty_staff_event_ids':omitted,
        'omission_policy':'source_rests_preserved_without_fabricated_geometry'}
    truth['ensemble_display']=record;alignment['ensemble_display']=record
