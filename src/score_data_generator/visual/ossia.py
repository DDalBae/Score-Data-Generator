"""Actual auxiliary staff carriers, with alternative rather than body ownership."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from xml.etree import ElementTree as ET

from score_data_generator.core.notation import note_notation_rows
from score_data_generator.core.score_features import NotationFeatures
from score_data_generator.notation.ossia import printed_windows
from .semantic_join import source_id, nearest_source_id, _note, _duration_and_groups
from .part_cue import _carrier, _actual, staff_metrics, _primitive
from .geometry import geometry_for_shape, envelope_for_shapes


def require(ok, code):
    if not ok:
        raise ValueError('OSSIA_' + code)


def validate_carriers(index, score, engraving, page_no):
    rows = printed_windows(score)
    marked = [n for n in index.elements if _actual(index, n)
        and 'ossia' in n.get('class', '').split() and not index.hidden[n]]
    if not rows:
        require(not marked, 'UNSELECTED_AUXILIARY_STAFF')
        return None
    measures = {n for s in engraving['systems'] if s['page_number'] == page_no for n in s['measure_numbers']}
    measure_ids = {m.number:m.measure_id for m in score.measures}
    actual, events, notes, relations, shape_owners, surfaces, fragments = {}, {}, {}, {}, {}, {}, []
    for row in rows:
        window, alt = row['window'], row['alternative']
        typed = next(w for w in score.ossia_plan.windows if w.window_id == window['window_id'])
        typed_alt = next(a for a in typed.alternatives if a.alternative_id == alt['alternative_id'])
        excerpt = replace(score, events=typed_alt.events, relations=typed_alt.relations,
            notation=NotationFeatures(), ossia_plan=None, piano_display_plan=None,
            piano_hand_plan=None, fingering_plan=None)
        notation = {r['note_id']:r for r in note_notation_rows(excerpt)}
        staff_by_host = {s['host_staff_id']:s for s in row['staves']}
        for event in alt['events']:
            if event['measure_index'] not in measures:
                continue
            eid = event['event_id']
            node = _carrier(index, eid, event['kind'])
            staff, lines, space, _ = staff_metrics(index, node)
            expected = staff_by_host[event['semantic_staff_id']]
            layer = index.ancestor(node, 'layer')
            voice = next(v for v in score.voices if v.voice_id == event['voice_id'])
            require(staff.get('data-n') == str(expected['number'])
                and 'ossia' in staff.get('class', '').split()
                and source_id(index.ancestor(node, 'measure')) == measure_ids[event['measure_index']]
                and layer is not None and layer.get('data-n') == str(voice.number), 'NATIVE_EVENT_OWNER')
            _duration_and_groups(index, node, event)
            actual[eid], events[eid] = node, (row, event)
            for note in event['notes']:
                leaf = _carrier(index, note['note_id'], 'note')
                require((source_id(index.ancestor(leaf, 'chord')) if event['kind'] == 'chord' else eid)
                    == eid, 'CHORD_LEAF_OWNER')
                _note(index, leaf, notation[note['note_id']])
                actual[note['note_id']], notes[note['note_id']] = leaf, (row, event, note, notation[note['note_id']])
            surfaces[source_id(staff)] = (row, expected, staff, lines, space)
        for rel in alt['relations']:
            local = [e for e in rel['event_ids'] if e in events]
            if not local:
                continue
            nodes = [n for n in index.elements if _actual(index,n) and not index.hidden[n]
                and source_id(n) == rel['relation_id'] and rel['kind'] in n.get('class','').split()]
            require(nodes, 'MISSING_RELATION_FRAGMENT')
            for n in nodes:
                if rel['kind'] == 'beam':
                    from .beams import validate_beam_geometry
                    validate_beam_geometry(index,n,rel,{'actual':actual})
                else:
                    refs = rel['note_ids'] if rel['kind'] == 'tie' else rel['event_ids']
                    require(n.get('data-startid') == '#' + refs[0]
                        and n.get('data-endid') == '#' + refs[-1], 'RELATION_ENDPOINTS')
            relations[rel['relation_id']] = (row, rel, nodes)
        local = [e for e in alt['events'] if e['measure_index'] in measures]
        if local:
            fragments.append((row, local))
    require({source_id(n) for n in marked} == set(surfaces), 'ACTUAL_AUXILIARY_STAFF_MEMBERSHIP')
    for sid, (row, expected, staff, lines, space) in surfaces.items():
        native_system = index.ancestor(staff,'system')
        body = [n for n in index.elements if _actual(index,n) and not index.hidden[n]
            and n.get('class') == 'staff' and index.ancestor(n,'system') is native_system]
        host_num = next(s.number for s in score.staves if s.staff_id == expected['host_staff_id'])
        host = next((n for n in body if n.get('data-n') == str(host_num)), None)
        require(host is not None, 'MISSING_HOST_STAFF')
        _, _, body_space, _ = staff_metrics(index, host)
        require(abs(space/body_space-row['scale']) < 1e-7, 'ACTUAL_STAFF_SCALE')
        for shape in index.descendant_shapes(staff):
            if not shape.visible or index.ancestor(shape.element,'omr-text-outline') is not None:
                continue
            ancestors=[]; cursor=shape.element
            while cursor is not None:
                ancestors.append(source_id(cursor));cursor=index.parents.get(cursor)
            leaf = next((i for i in ancestors if i in notes),None)
            eid = next((i for i in ancestors if i in events),None)
            rid = next((i for i in ancestors if i in relations),None)
            if leaf is None:
                cursor=shape.element;related=''
                while cursor is not None:
                    if cursor.get('data-related'):
                        related=cursor.get('data-related');break
                    cursor=index.parents.get(cursor)
                candidates={s.removeprefix('#') for s in related.split()} & set(notes)
                require(len(candidates)<=1,'LEDGER_OWNER_AMBIGUOUS')
                leaf=next(iter(candidates),None)
                if leaf:eid=notes[leaf][1]['event_id']
            shape_owners[shape.shape_number]=(row,expected,staff,space,eid,leaf,rid)
    # Span primitives are siblings of staff groups in native SVG.
    for rid,(row,rel,nodes) in relations.items():
        for node in nodes:
            native_system=index.ancestor(node,'system')
            local=[e for e in rel['event_ids'] if e in events
                and index.ancestor(actual[e],'system') is native_system]
            require(local,'RELATION_SYSTEM_WITHOUT_ALTERNATIVE_EVENTS')
            first=local[0]
            staff,_,space,_=staff_metrics(index,actual[first])
            spec=next(s for s in row['staves'] if s['number']==int(staff.get('data-n')))
            for shape in index.descendant_shapes(node):
                if shape.visible and shape.shape_number not in shape_owners:
                    shape_owners[shape.shape_number]=(row,spec,staff,space,None,None,rid)
    spacers=set()
    for node in index.elements:
        if not _actual(index,node) or index.hidden[node] or not set(node.get('class','').split()) & {'note','chord','rest','space','mSpace'}:
            continue
        staff=index.ancestor(node,'staff')
        if staff is None or source_id(staff) not in surfaces:
            continue
        require(source_id(node) in actual or node.get('data-type') == 'ossia-layout-spacer', 'UNOWNED_AUXILIARY_EVENT')
        if node.get('data-type')=='ossia-layout-spacer':
            require(node.get('class')=='space' and not index.descendant_shapes(node),'LAYOUT_SPACER_NOT_MUSIC')
            spacers.add(source_id(node))
    return {'rows':rows,'actual':actual,'events':events,'notes':notes,'relations':relations,
        'surfaces':surfaces,'shape_owners':shape_owners,'fragments':fragments,'spacers':spacers}


def bind_ossias(index, source, owner, visual, alignment, joined, *, compact=False):
    if source.get('ossia_plan') is None:
        return
    visual['ossias'] = alignment['ossias'] = []
    if joined is None:
        return
    from .extraction import _classify
    from .ontology import ontology_id
    shapes={s.shape_number:s for s in index.shapes}
    records={}
    for number,(row,spec,staff,space,eid,nid,rid) in joined['shape_owners'].items():
        shape=shapes[number];name=_classify(index,shape)
        physical={**owner(shape.element),'owner_kind':'ossia_alternative',
            'ossia_window_id':row['window']['window_id'],'ossia_alternative_id':row['alternative']['alternative_id'],
            'alternative_event_id':eid,'alternative_note_id':nid,'alternative_relation_id':rid,
            'host_part_id':row['window']['host_part_id'],'host_staff_id':spec['host_staff_id'],
            'display_staff_id':spec['display_staff_id']}
        primitive=_primitive(index,shape,space,1.,physical,name)
        records[number]=primitive
        vid=f"{physical['page_id']}.visual_{number:05d}"
        obj={'visual_id':vid,'ontology_id':ontology_id(name),'class_key':name,
            'source_svg_id':nid or eid or rid or nearest_source_id(index,shape.element),
            'source_shape_number':number,'source_node_number':shape.node_number,
            'geometry':primitive['geometry'],'visibility':'VISIBLE','semantic_event_ids':[],
            'tone_ids':[],'relation_ids':[],'state_id':None,**physical}
        if compact:
            parent=index.parents.get(shape.element)
            obj.update(source_parent_class=parent.get('class','') if parent is not None else '',
                native_obstacle_owner_id=nearest_source_id(index,shape.element),
                primitive_sha256=sha256(ET.tostring(shape.element,encoding='utf-8')).hexdigest())
        visual['objects'].append(obj)
        alignment['links'].append({'visual_id':vid,'source_svg_id':obj['source_svg_id'],'event_ids':[],
            'note_ids':[],'relation_ids':[],'state_id':None,'ownership_validation':'PASSED',**physical})
    for row, local in joined['fragments']:
        w,a=row['window'],row['alternative']
        result={'window_id':w['window_id'],'alternative_id':a['alternative_id'],'host_part_id':w['host_part_id'],
            'scale':row['scale'],'placement':row['placement'],'events':[],'staves':[],'relations':[],'labels':[]}
        for event in local:
            eid=event['event_id'];node=joined['actual'][eid]
            nums=[n for n,v in joined['shape_owners'].items() if v[4]==eid]
            heads=[]
            for note in event['notes']:
                ns=[n for n in nums if joined['shape_owners'][n][5]==note['note_id']
                    and _classify(index,shapes[n]).startswith('notehead_')]
                require(len(ns)==1,'ONE_ALTERNATIVE_HEAD_PER_LEAF')
                n=ns[0];box=records[n]['geometry']['bbox_xyxy']
                heads.append({'note_id':note['note_id'],'visual_id':f"{visual['page_id']}.visual_{n:05d}",
                    'center_px':[(box[0]+box[2])/2,(box[1]+box[3])/2]})
            result['events'].append({'event_id':eid,'native_attributes':dict(node.attrib),**owner(node),
                'display_staff_id':next(s['display_staff_id'] for s in row['staves'] if s['host_staff_id']==event['semantic_staff_id']),
                'native_staff_number':int(index.ancestor(node,'staff').get('data-n')),
                'native_layer_number':int(index.ancestor(node,'layer').get('data-n')),
                'primitives':[records[n] for n in nums],'notes':heads})
        for sid,(r,spec,staff,lines,space) in joined['surfaces'].items():
            if r is not row:continue
            nums=[n for n,v in joined['shape_owners'].items() if v[2] is staff and v[4] is None and v[6] is None]
            result['staves'].append({'source_staff_id':sid,**owner(staff),**spec,'staff_space_px':space,
                'native_attributes':dict(staff.attrib),'primitives':[records[n] for n in nums]})
        for rid,(r,rel,nodes) in joined['relations'].items():
            if r is not row:continue
            nums=[n for n,v in joined['shape_owners'].items() if v[6]==rid and v[4] is None]
            result['relations'].append({'relation_id':rid,'native_attributes':[dict(n.attrib) for n in nodes],
                'primitives':[records[n] for n in nums]})
        lid=f"ossia_{w['window_id']}_{a['alternative_id']}_label"
        for region in visual['text_regions']:
            if region.get('source_svg_id')==lid:
                region.update(owner_kind='ossia_alternative',ossia_window_id=w['window_id'],
                    ossia_alternative_id=a['alternative_id'],host_part_id=w['host_part_id'])
                require(region['text']==a['label'],'LABEL_TEXT')
                result['labels'].append(deepcopy(region))
        if w['start']['measure'] in {e['measure_index'] for e in local}:
            require(len(result['labels'])==1,'MISSING_ALTERNATIVE_LABEL')
        visual['ossias'].append(result)
    alignment['ossias']=deepcopy(visual['ossias'])
