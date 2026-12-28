"""Independent package-byte proof of sequential notation and source intervals."""
from fractions import Fraction
from xml.etree import ElementTree as ET
from .contract import require
from score_data_generator.notation.sustain_carriers import allocate, carrier_maps, selected, policy_for, MEASURE_RESTS


def expectation(graph, engraving):
    plan = allocate(graph, engraving)
    events={e['event_id']:e for e in graph['events']}
    notes={n['note_id']:(e,n) for e in graph['events'] for n in e['notes']}
    ties={tuple(r['note_ids']) for r in graph['relations'] if r['kind']=='tie'}
    # Independently check each many-to-one claim against actual leaves. A
    # producer receipt or planner output cannot authorize missing attacks.
    for row in plan['carriers']:
        members=[events[i] for i in row['event_ids']]
        first=members[0]
        require(len(members)>1 and row['carrier_id']==first['event_id'], 'SUSTAIN_SOURCE_MEMBERSHIP')
        require(all(e['measure_index']==first['measure_index'] and
            all(e[k]==first[k] for k in ('voice_id','semantic_staff_id','display_staff_id')) for e in members),
            'SUSTAIN_SOURCE_TIME_OWNER')
        require(all(Fraction(**a['onset'])+Fraction(**a['duration'])==Fraction(**b['onset'])
            for a,b in zip(members,members[1:])), 'SUSTAIN_SOURCE_CONTIGUITY')
        require(Fraction(**row['duration'])==sum((Fraction(**e['duration']) for e in members),Fraction()),
            'SUSTAIN_SOURCE_DURATION')
        if row['mode'] == 'whole_measure_rest':
            m = next(m for m in graph['measures'] if m['number'] == first['measure_index'])
            actual = [e for e in graph['events'] if e['voice_id'] == first['voice_id']
                      and e['measure_index'] == m['number']]
            require(m['kind'] == 'complete' and members == sorted(actual, key=lambda e: Fraction(**e['onset']))
                    and Fraction(**first['onset']) == 0
                    and Fraction(**m['duration']) == Fraction(**row['duration']) == Fraction(**m['nominal_duration'])
                    and all(e['kind'] == 'rest' and not e['notes'] and not e['articulations']
                            and not e['beam_group_id'] and not e['tuplet_group_id'] for e in members)
                    and not any(set(c['event_ids']).intersection(row['event_ids'])
                                for c in (*graph['relations'], *graph.get('notation_controls', ()))),
                    'MEASURE_REST_UNBROKEN_SILENCE')
            continue
        for leaf in row['notes']:
            require(len(leaf['note_ids'])==len(members) and leaf['carrier_id']==leaf['note_ids'][0], 'SUSTAIN_SOURCE_LEAVES')
            originals=[notes[i] for i in leaf['note_ids']]
            require([e['event_id'] for e,n in originals]==row['event_ids'] and
                all(n['written_pitch']==originals[0][1]['written_pitch'] and
                    n['sounding_midi']==originals[0][1]['sounding_midi'] for e,n in originals)
                and all(pair in ties for pair in zip(leaf['note_ids'],leaf['note_ids'][1:])),
                'SUSTAIN_SOURCE_PITCH_TIE_CHAIN')
    return plan


def validate_mei(graph, engraving, raw):
    if not selected(engraving):return
    plan=expectation(graph,engraving);emap,nmap=carrier_maps(plan)
    root=ET.fromstring(raw);xmlid='{http://www.w3.org/XML/1998/namespace}id'
    ids={n.get(xmlid):n for n in root.iter() if n.get(xmlid)}
    require(len(ids)==sum(bool(n.get(xmlid)) for n in root.iter()),'SUSTAIN_MEI_DUPLICATE_ID')
    tab=(graph.get('tablature') or {}).get('view_kind')=='tablature'
    for row in plan['carriers']:
        identity=row['carrier_id']+('_tab_group' if tab else '')
        node=ids.get(identity);d=row['notated_duration']
        require(node is not None and node.get('corresp')==' '.join('#'+i for i in row['event_ids']),
            'SUSTAIN_MEI_CARRIER_DURATION_OWNERS')
        if row['mode'] == 'whole_measure_rest':
            require(node.tag.rsplit('}', 1)[-1] == 'mRest' and not len(node)
                    and set(node.attrib) == {xmlid, 'corresp'}, 'MEASURE_REST_MEI_GLYPH')
        else:
            require(node.get('dur')==str(d['base']) and int(node.get('dots','0'))==d['dots'],
                    'SUSTAIN_MEI_CARRIER_DURATION_OWNERS')
        require(all(i+('_tab_group' if tab else '') not in ids for i in row['event_ids'][1:]),'SUSTAIN_MEI_DUPLICATE_SOURCE_INK')
        for leaf in row['notes']:
            require(leaf['carrier_id'] in ids and ids[leaf['carrier_id']].get('corresp')==' '.join('#'+i for i in leaf['note_ids']),
                'SUSTAIN_MEI_LEAF_OWNERS')
    require(not set(plan['represented_relation_ids'])&set(ids),'SUSTAIN_MEI_REPRESENTED_RELATION_INK')
    for relation in graph['relations']:
        if relation['kind']!='tie' or relation['relation_id'] in plan['represented_relation_ids']:continue
        node=ids.get(relation['relation_id'])
        expected=[nmap[i]['carrier_id'] if i in nmap else i for i in relation['note_ids']]
        require(node is not None and node.get('startid')=='#'+expected[0] and node.get('endid')=='#'+expected[-1],
            'SUSTAIN_MEI_BOUNDARY_TIE')
    return plan


def validate_links(graph, engraving, visual, alignment):
    if not selected(engraving):
        require('sustain_carriers' not in visual and 'sustain_carriers' not in alignment,'SUSTAIN_UNSELECTED_CARRIER')
        return
    from .grouped_graph import _geometry_projection
    plan=expectation(graph,engraving)
    numbers={n for s in engraving['systems'] if s['page_number']==visual['page_no'] for n in s['measure_numbers']}
    expected=[r for r in plan['carriers'] if r['measure_index'] in numbers]
    actual=visual.get('sustain_carriers');aligned=alignment.get('sustain_carriers')
    policy = policy_for(engraving)
    require(type(actual) is dict and type(aligned) is dict and actual.get('policy_id')==policy and
        _geometry_projection(actual,visual['coordinate_space'])==_geometry_projection(aligned,'CLEAN_PX'),
        'SUSTAIN_CARRIER_ALIGNMENT')
    if visual['coordinate_space']=='CLEAN_PX':require(actual==aligned,'SUSTAIN_CLEAN_CARRIER_GEOMETRY')
    require(set(actual)=={'policy_id','carriers','represented_relation_ids','source_relation_status','source_events','performed_attacks'}
        and actual['source_events']=='UNCHANGED' and actual['performed_attacks']=='TIE_MERGED_SOURCE_AUTHORITY'
        and actual['source_relation_status']==('NO_RELATION_ABSORBED' if policy == MEASURE_RESTS
            else 'REPRESENTED_BY_CONTINUOUS_SUSTAIN_CARRIER')
        and len(actual['carriers'])==len(expected),'SUSTAIN_CARRIER_CONTRACT')
    events={e['event_id']:e for e in graph['events']}
    represented=[r['relation_id'] for r in graph['relations'] if r['relation_id'] in plan['represented_relation_ids']
        and events[r['event_ids'][0]]['measure_index'] in numbers]
    require(actual['represented_relation_ids']==represented and not set(represented)&{r['relation_id'] for r in visual['relations']},
        'SUSTAIN_REPRESENTED_RELATION_MEMBERSHIP')
    tab=(graph.get('tablature') or {}).get('view_kind')=='tablature'
    emap,nmap=carrier_maps(plan)
    for observed,want in zip(actual['carriers'],expected,strict=True):
        d=want['notated_duration']
        if want['mode'] == 'whole_measure_rest':
            owners = want['event_ids']
            rests = [o for o in visual['objects'] if set(owners).intersection(o['semantic_event_ids'])
                     and o['class_key'].startswith('rest_')]
            bindings = [{k:events[i][k] for k in ('event_id','voice_id','semantic_staff_id','display_staff_id')}
                        for i in owners]
            require(len(rests) == 1 and rests[0]['class_key'] == 'rest_1'
                    and rests[0]['source_svg_id'] == want['carrier_id']
                    and rests[0]['semantic_event_ids'] == owners and rests[0]['tone_ids'] == []
                    and rests[0].get('source_owner_bindings') == bindings
                    and observed.get('shape_numbers') == [rests[0]['source_shape_number']],
                    'MEASURE_REST_ACTUAL_GLYPH_OWNERS')
        require(all(k in observed and observed[k]==v for k,v in want.items()) and
            observed.get('source_svg_id')==want['carrier_id']+('_tab_group' if tab else '') and
            observed.get('native_attributes')=={'dur':str(d['base']) if d else None,'dots':str(d['dots']) if d and d['dots'] else None,
                'corresp':' '.join('#'+i for i in want['event_ids'])} and observed.get('shape_numbers') and
            observed.get('geometry',{}).get('kind') not in {None,'NOT_COMPUTED'},'SUSTAIN_NATIVE_CARRIER_PROOF')
        for leaf in want['notes']:
            objects=[o for o in visual['objects'] if o['class_key'].startswith('notehead_') or o['class_key']=='tablature_fret']
            matches=[o for o in objects if leaf['carrier_id'] in o['tone_ids']]
            require(matches and all(o['tone_ids']==leaf['note_ids'] and o['semantic_event_ids']==want['event_ids'] and
                o['source_svg_id']==leaf['carrier_id'] for o in matches),'SUSTAIN_ACTUAL_PLURAL_LEAF_GEOMETRY')
    for obj in visual['objects']:
        if len(obj['tone_ids'])<=1:continue
        if obj['source_svg_id'] in nmap:
            require(obj['tone_ids']==nmap[obj['source_svg_id']]['note_ids'],'SUSTAIN_INVENTED_LEAF_OWNER')
    return plan


def validate_capture(child, alignment, clean_payload, transform):
    """Replay every plural carrier envelope from actual clean package bytes."""
    clean = clean_payload.get('visual_truth', clean_payload)
    before = clean.get('sustain_carriers')
    require(before is not None and alignment.get('sustain_carriers') == before,
        'SUSTAIN_CAPTURE_CLEAN_PARENT')
    after = child.get('sustain_carriers')
    require(type(after) is dict and len(after.get('carriers', ())) == len(before['carriers']),
        'SUSTAIN_CAPTURE_INVENTORY')
    from .primitive_transport import PrimitiveTransport
    replay = PrimitiveTransport(transform['transform'], conservative_clean_bbox=True)
    for original, observed in zip(before['carriers'], after['carriers'], strict=True):
        require({k:v for k,v in original.items() if k!='geometry'} ==
            {k:v for k,v in observed.items() if k!='geometry'}, 'SUSTAIN_CAPTURE_OWNERSHIP')
        replay.validate(original['geometry'], observed['geometry'], prefix='SUSTAIN_CAPTURE')
