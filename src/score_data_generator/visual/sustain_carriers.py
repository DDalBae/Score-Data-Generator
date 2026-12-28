"""Final-frame receipt for every actual sequential print carrier."""
from score_data_generator.notation.sustain_carriers import allocate, policy_for, MEASURE_RESTS
from .geometry import envelope_for_shapes


def bind(index, graph, engraving, truth, alignment):
    policy = policy_for(engraving)
    if policy is None:return
    plan = allocate(graph, engraving)
    measures = {n for s in engraving['systems'] if s['page_number']==truth['page_no'] for n in s['measure_numbers']}
    tab = (graph.get('tablature') or {}).get('view_kind') == 'tablature'
    rows = []
    for row in plan['carriers']:
        if row['measure_index'] not in measures:continue
        identity = row['carrier_id'] + ('_tab_group' if tab else '')
        nodes = [n for n in index.source_instances(identity) if not index.hidden[n]]
        if len(nodes)!=1:raise ValueError('SUSTAIN_ACTUAL_CARRIER_CARDINALITY')
        node=nodes[0];shapes=index.descendant_shapes(node)
        if not shapes:raise ValueError('SUSTAIN_ACTUAL_CARRIER_INK_REQUIRED')
        rows.append({**row, 'source_svg_id':identity,
            'native_attributes':{k:node.get('data-'+k) for k in ('dur','dots','corresp')},
            'shape_numbers':[s.shape_number for s in shapes],
            'geometry':envelope_for_shapes(index,shapes)})
    events={e['event_id']:e for e in graph['events']}
    represented = [r['relation_id'] for r in graph['relations']
        if r['relation_id'] in plan['represented_relation_ids'] and events[r['event_ids'][0]]['measure_index'] in measures]
    receipt = dict(policy_id=policy, carriers=rows, represented_relation_ids=represented,
        source_relation_status=('NO_RELATION_ABSORBED' if policy == MEASURE_RESTS
             else 'REPRESENTED_BY_CONTINUOUS_SUSTAIN_CARRIER'),
        source_events='UNCHANGED', performed_attacks='TIE_MERGED_SOURCE_AUTHORITY')
    truth['sustain_carriers']=receipt
    alignment['sustain_carriers']=receipt
