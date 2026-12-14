"""Portable replay of alternative ink, auxiliary surfaces and capture transport."""
from copy import deepcopy
from fractions import Fraction
from math import hypot
from xml.etree import ElementTree as ET

from .contract import require, canonical_digest
from .ossia import validate_source, _q


def _selected(source):
    plan=validate_source(source)
    if plan is None or plan['display']['placement']=='hidden':return []
    number=max(s['number'] for s in source['staves']);rows=[]
    choices={c['window_id']:c['alternative_id'] for c in plan['display']['choices']}
    for w in plan['windows']:
        a=next(a for a in w['alternatives'] if a['alternative_id']==choices[w['window_id']])
        staffs=[]
        for identity in w['host_staff_ids']:
            number+=1
            staffs.append({'host_staff_id':identity,'number':number,
                'display_staff_id':'ossia_'+w['window_id']+'_'+identity})
        rows.append((w,a,staffs))
    return rows


def auxiliary_state_nodes(source,root):
    """Verify auxiliary state carriers separately from the body's state axes."""
    xml_id='{http://www.w3.org/XML/1998/namespace}id'
    tag=lambda n:n.tag.rsplit('}',1)[-1]
    by_id={n.get(xml_id):n for n in root.iter() if n.get(xml_id)}
    parents={c:n for n in root.iter() for c in n}
    definitions=[];keys=[];clefs=[]
    initial=next((n for n in root.iter() if tag(n)=='scoreDef'),None)
    for w,a,staffs in _selected(source):
        for staff in staffs:
            states=[s for s in source['state_timeline'] if s['staff_id']==staff['host_staff_id']
                and (s['measure_index'],_q(s.get('onset',[0,1]))) <= (w['start']['measure'],_q(w['start']['onset']))]
            require(states,'OSSIA_MEI_ACTIVE_STATE')
            state=max(states,key=lambda s:(s['measure_index'],_q(s.get('onset',[0,1]))))
            fifths=state['key_fifths'];key='0' if fifths==0 else str(abs(fifths))+('s' if fifths>0 else 'f')
            identity=staff['display_staff_id']+'_definition';n=by_id.get(identity)
            attrs={xml_id:identity,'n':str(staff['number']),'lines':'5','scale':'70%',
                'clef.shape':state['clef_shape'],'clef.line':str(state['clef_line']),
                'key.sig':key,'meter.visible':'false','trans.semi':str(state['transposition_semitones']),
                'trans.diat':str(state['transposition_diatonic'])}
            require(n is not None and tag(n)=='staffDef' and n.attrib==attrs and not list(n),
                'OSSIA_MEI_AUXILIARY_DEFINITION')
            cursor=n
            while cursor in parents and tag(cursor)!='scoreDef':cursor=parents[cursor]
            require(cursor is initial,'OSSIA_MEI_AUXILIARY_DEFINITION_POSITION')
            definitions.append(n)
            stem=f"{staff['display_staff_id']}_{a['alternative_id']}_m{w['start']['measure']:03d}"
            for kind,suffix,expected,collection in (
                ('keySig','_entry_key',{'sig':key},keys),
                ('clef','_entry_clef',{'shape':state['clef_shape'],'line':str(state['clef_line'])},clefs)):
                entry=by_id.get(stem+suffix)
                if entry is None:continue
                require(tag(entry)==kind and entry.attrib=={xml_id:stem+suffix,**expected}
                    and not list(entry),'OSSIA_MEI_ENTRY_STATE')
                cursor=entry
                while cursor in parents and tag(cursor)!='staff':cursor=parents[cursor]
                require(cursor.get(xml_id)==stem and cursor.get('n')==str(staff['number']),
                    'OSSIA_MEI_ENTRY_STATE_OWNER')
                collection.append(entry)
    actual=[n for n in root.iter() if tag(n)=='staffDef' and n.get(xml_id,'').startswith('ossia_')]
    require(set(actual)==set(definitions),'OSSIA_MEI_AUXILIARY_DEFINITION_MEMBERSHIP')
    return definitions,keys,clefs


def validate_mei(source,payload):
    root=ET.fromstring(payload);parents={c:n for n in root.iter() for c in n}
    auxiliary_state_nodes(source,root)
    def tag(n):return n.tag.rsplit('}',1)[-1]
    def identity(n):return n.get('{http://www.w3.org/XML/1998/namespace}id')
    by_id={identity(n):n for n in root.iter() if identity(n)}
    selected=_selected(source);expected=set()
    _validate_auxiliary_timeline(source,root,selected)
    for w,a,staffs in selected:
        mapping={s['host_staff_id']:s for s in staffs}
        for e in a['events']:
            expected.add(e['event_id']);n=by_id.get(e['event_id'])
            require(n is not None and tag(n)==e['kind'], 'OSSIA_MEI_EVENT')
            require(n.get('dur')==str(e['notated_duration']['base'])
                and int(n.get('dots','0'))==e['notated_duration']['dots'], 'OSSIA_MEI_DURATION')
            cursor=n
            while tag(cursor)!='staff':cursor=parents[cursor]
            require(cursor.get('n')==str(mapping[e['semantic_staff_id']]['number'])
                and cursor.get('type')=='ossia','OSSIA_MEI_STAFF')
            for note in e['notes']:
                leaf=by_id.get(note['note_id']);pitch=note['written_pitch']
                require(leaf is not None and tag(leaf)=='note' and leaf.get('pname')==pitch['step']
                    and leaf.get('oct')==str(pitch['octave']),'OSSIA_MEI_PITCH')
                accidentals=[c for c in leaf if tag(c)=='accid']
                token=(accidentals[0].get('accid',accidentals[0].get('accid.ges')) if accidentals
                    else leaf.get('accid',leaf.get('accid.ges')))
                require(token=={-2:'ff',-1:'f',0:'n',1:'s',2:'ss'}[pitch['alter']], 'OSSIA_MEI_EFFECTIVE_ACCIDENTAL')
        for r in a['relations']:
            n=by_id.get(r['relation_id'])
            require(n is not None and tag(n)==r['kind'],'OSSIA_MEI_RELATION')
            if r['kind']!='beam':
                refs=r['note_ids'] if r['kind']=='tie' else r['event_ids']
                require(n.get('startid')=='#'+refs[0] and n.get('endid')=='#'+refs[-1], 'OSSIA_MEI_ENDPOINT')
    actual={identity(n) for n in root.iter() if tag(n) in {'note','chord','rest'}
        and identity(n) and identity(n).startswith('ossia_')}
    leaf_ids={n['note_id'] for _,a,_ in selected for e in a['events'] for n in e['notes']}
    require(actual==expected|leaf_ids,'OSSIA_MEI_EXACT_ALTERNATIVE_MEMBERSHIP')
    return {'events':len(expected),'windows':len(selected)}


def _validate_auxiliary_timeline(source,root,selected):
    """Reconstruct literal print time; layout spacers are never source events."""
    xid='{http://www.w3.org/XML/1998/namespace}id'
    tag=lambda n:n.tag.rsplit('}',1)[-1]
    named=[n for n in root.iter() if n.get(xid)]
    require(len({n.get(xid) for n in named})==len(named),'OSSIA_MEI_DUPLICATE_ID')
    by_id={n.get(xid):n for n in named};parents={c:n for n in root.iter() for c in n}
    claimed=set()
    for w,a,staffs in selected:
        relations={r['relation_id']:r for r in a['relations']}
        for spec in staffs:
            for measure in source['measures']:
                number=measure['number']
                stem=f"{spec['display_staff_id']}_{a['alternative_id']}_m{number:03d}"
                staff=by_id.get(stem);measure_node=by_id.get(measure['measure_id'])
                require(staff is not None and tag(staff)=='staff' and parents.get(staff) is measure_node
                    and measure_node is not None and tag(measure_node)=='measure'
                    and measure_node.get('n')==str(number) and staff.get('n')==str(spec['number'])
                    and staff.get('type')=='ossia','OSSIA_MEI_MEASURE_OWNER')
                claimed.add(staff)
                events=[e for e in a['events'] if e['measure_index']==number
                    and e['semantic_staff_id']==spec['host_staff_id']]
                layers=list(staff)
                if not events:
                    require(staff.get('visible')=='false' and len(layers)==1
                        and tag(layers[0])=='layer' and layers[0].get('n')=='1'
                        and layers[0].get(xid)==stem+'_spacer_layer' and len(layers[0])==1
                        and tag(layers[0][0])=='mSpace' and layers[0][0].get(xid)==stem+'_spacer'
                        and not list(layers[0][0]),'OSSIA_MEI_EMPTY_PRINT_SPACE')
                    continue
                voices=[v for v in source['voices'] if v['voice_id'] in w['host_voice_ids']
                    and v['semantic_staff_id']==spec['host_staff_id']]
                require(staff.get('visible') is None and len(layers)==len(voices),'OSSIA_MEI_LAYER_MEMBERSHIP')
                for layer,voice in zip(layers,voices,strict=True):
                    require(tag(layer)=='layer' and layer.get(xid)==stem+'_'+voice['voice_id']
                        and layer.get('n')==str(voice['number']),'OSSIA_MEI_VOICE_OWNER')
                    local=sorted((e for e in events if e['voice_id']==voice['voice_id']),key=lambda e:_q(e['onset']))
                    cursor=Fraction(0);seen=[];beams=[]
                    def walk(container,beam=None):
                        nonlocal cursor
                        for n in container:
                            kind=tag(n);identity=n.get(xid)
                            if kind in {'clef','keySig'}:
                                require(container is layer and number==w['start']['measure']
                                    and cursor==_q(w['start']['onset']) and not seen,
                                    'OSSIA_MEI_ENTRY_STATE_TIME')
                                continue
                            if kind=='space':
                                require(container is layer and n.get('type')=='ossia-layout-spacer'
                                    and n.get('dur') in {'1','2','4','8','16','32','64'}
                                    and set(n.attrib)=={xid,'dur','type'} and not list(n),
                                    'OSSIA_MEI_LAYOUT_SPACE')
                                cursor+=Fraction(1,int(n.get('dur')))
                                continue
                            if kind=='beam':
                                relation=relations.get(identity)
                                require(beam is None and relation is not None and relation['kind']=='beam',
                                    'OSSIA_MEI_BEAM_OWNER')
                                before=len(seen);walk(n,identity)
                                require(seen[before:]==relation['event_ids'],'OSSIA_MEI_BEAM_MEMBERSHIP')
                                beams.append(identity)
                                continue
                            require(kind in {'note','chord','rest'} and len(seen)<len(local),
                                'OSSIA_MEI_UNSELECTED_CARRIER')
                            event=local[len(seen)]
                            require(identity==event['event_id'] and kind==event['kind']
                                and cursor==_q(event['onset']),'OSSIA_MEI_EVENT_ORDER_TIME')
                            require(event.get('beam_group_id')==beam,'OSSIA_MEI_EVENT_BEAM')
                            leaves=[c for c in n if tag(c)=='note'] if kind=='chord' else [n] if kind=='note' else []
                            require([c.get(xid) for c in leaves]==[c['note_id'] for c in event['notes']],
                                'OSSIA_MEI_NOTE_PARENT')
                            require(all(tag(c) in ({'note'} if kind=='chord' else {'accid','verse'}) for c in n)
                                and all(not any(tag(x)=='note' for x in c) for c in leaves),
                                'OSSIA_MEI_EVENT_CHILDREN')
                            cursor+=_q(event['duration']);seen.append(identity)
                    walk(layer)
                    require(seen==[e['event_id'] for e in local] and cursor==_q(measure['duration']),
                        'OSSIA_MEI_LAYER_CLOSURE')
                    require(set(beams)=={e['beam_group_id'] for e in local if e.get('beam_group_id')},
                        'OSSIA_MEI_BEAM_COMPLETE')
    require(claimed=={n for n in root.iter() if tag(n)=='staff' and n.get('type')=='ossia'},
        'OSSIA_MEI_AUXILIARY_STAFF_MEMBERSHIP')


def validate_clean(source,engraving,visual,alignment,staff):
    from score_data_generator.geometry.affine import Affine2D
    from score_data_generator.geometry.spacing_vector import pieces_from_evidence
    from score_data_generator.geometry.staff import StaffSurface, staff_coordinate
    from score_data_generator.geometry.pitch_alignment import expected_staff_step
    from score_data_generator.geometry.register_domain import check_page_geometry,check_neighbor_staff_core
    from score_data_generator.geometry.ledger_alignment import align_ledger_ink
    from .piano_clearance import _record_join,_inside_geometry
    from .cue_geometry import _carrier,_native_id,_close
    plan=validate_source(source)
    marked=[o for o in visual['objects'] if o.get('owner_kind')=='ossia_alternative']
    if plan is None:
        require(not marked and 'ossias' not in visual and 'ossias' not in alignment,'OSSIA_UNREQUESTED_INK')
        return None
    require(visual.get('coordinate_space')=='CLEAN_PX' and visual.get('ossias')==alignment.get('ossias'),
        'OSSIA_CLEAN_ALIGNMENT')
    page_measures={n for s in engraving['systems'] if s['page_number']==visual['page_no'] for n in s['measure_numbers']}
    selected=[(w,a,s) for w,a,s in _selected(source) if any(e['measure_index'] in page_measures for e in a['events'])]
    require([(r['window_id'],r['alternative_id']) for r in visual['ossias']]
        ==[(w['window_id'],a['alternative_id']) for w,a,_ in selected],'OSSIA_PRINTED_WINDOWS')
    objects={o['visual_id']:o for o in visual['objects']};links={o['visual_id']:o for o in alignment['links']}
    surfaces=[StaffSurface(**s) for s in staff['surfaces']]
    from score_data_generator.geometry.ossia_alignment import check_body_brace_ownership
    check_body_brace_ownership(visual,surfaces)
    claimed=set();heads=[];expected_surfaces=set()
    def primitive(p,row,space,window,alt,spec):
        number=p['source_shape_number'];vid=f"{visual['page_id']}.visual_{number:05d}"
        require(number not in claimed and vid in objects and vid in links,'OSSIA_PRIMITIVE_MEMBERSHIP')
        claimed.add(number);obj=objects[vid];link=links[vid];e=p['evidence']
        require(p['geometry']==obj['geometry'] and p['primitive_sha256']==e['primitive_sha256']
            and p['source_node_number']==obj['source_node_number']==e['source_node_number'],'OSSIA_PRIMITIVE_BINDING')
        _record_join(vid,e,visual)
        require(obj.get('owner_kind')=='ossia_alternative' and obj.get('ossia_window_id')==window['window_id']
            and obj.get('ossia_alternative_id')==alt['alternative_id'] and obj.get('host_part_id')==window['host_part_id']
            and obj.get('display_staff_id')==spec['display_staff_id'],'OSSIA_ALTERNATIVE_OWNER')
        fields=('owner_kind','ossia_window_id','ossia_alternative_id','alternative_event_id','alternative_note_id',
            'alternative_relation_id','host_part_id','host_staff_id','display_staff_id','page_id','system_id','measure_id')
        require(all(obj.get(k)==link.get(k)==e['source_owner'].get(k) for k in fields),'OSSIA_LITERAL_OWNER')
        require(obj['semantic_event_ids']==obj['tone_ids']==link['event_ids']==link['note_ids']==[],'OSSIA_NOT_BODY_ATTACK')
        pieces=pieces_from_evidence(e,strip_width_px=space/4)
        _inside_geometry([[p['bbox_xyxy'][:2],p['bbox_xyxy'][2:]] for p in pieces],obj['geometry'])
        check_page_geometry(obj['geometry'],visual['raster_size'],vid)
        native_staff=_carrier(e,'staff');native_measure=_carrier(e,'measure')
        if native_staff is not None:
            require(native_staff['attributes'].get('data-n')==str(spec['number'])
                and 'ossia' in native_staff['attributes'].get('class','').split(),'OSSIA_LITERAL_STAFF')
        if native_measure is not None:
            require(_native_id(native_measure)==obj['measure_id'],'OSSIA_LITERAL_MEASURE')
        matrix=Affine2D(*e['raster_matrix'])
        if 'codepoint' in p:
            sx,sy=hypot(matrix.a,matrix.b),hypot(matrix.c,matrix.d);observed=sx*250/space
            require(abs(sx-sy)<1e-7 and abs(observed-1)<1e-7
                and _close(p['actual_matrix'],e['raster_matrix'])
                and abs(p['glyph_scale']['observed']-observed)<1e-7
                and abs(p['glyph_scale']['staff_space_px']-space)<1e-7,'OSSIA_ACTUAL_GLYPH_SCALE')
            require(p['definition_id'] and all(c.get('definition_id')==p['definition_id'] for c in e['vector_components'])
                and p['codepoint'].upper() in p['definition_id'].upper(),'OSSIA_GLYPH_DEFINITION')
        require((e['element']['tag'].rsplit('}',1)[-1]=='use')==('codepoint' in p),'OSSIA_MISSING_GLYPH_EVIDENCE')
        return obj
    for row,(w,a,specs) in zip(visual['ossias'],selected,strict=True):
        require(row['host_part_id']==w['host_part_id'] and row['scale']==.7
            and row['placement']==plan['display']['placement'],'OSSIA_DISPLAY_SELECTION')
        expected=[e for e in a['events'] if e['measure_index'] in page_measures]
        require([e['event_id'] for e in row['events']]==[e['event_id'] for e in expected],'OSSIA_EVENT_MEMBERSHIP')
        spec_by_host={s['host_staff_id']:s for s in specs}
        local_surfaces={}
        for actual in row['staves']:
            spec=spec_by_host[actual['host_staff_id']]
            candidates=[s for s in surfaces if actual['source_staff_id'] in s.source_staff_group_ids]
            require(len(candidates)==1,'OSSIA_STAFF_FRAGMENT')
            surf=candidates[0];expected_surfaces.add(surf.surface_id)
            require(surf.display_staff_id==spec['display_staff_id'] and surf.line_count==5
                and actual['display_staff_id']==spec['display_staff_id']
                and actual['native_attributes'].get('data-n')==str(spec['number']),'OSSIA_SURFACE_BINDING')
            space=surf.local_spacing_px[0][1]
            require(all(abs(v-space)<1e-7 for _,v in surf.local_spacing_px)
                and abs(actual['staff_space_px']-space)<1e-7,'OSSIA_STAFF_SPACE')
            host=[s for s in surfaces if s.display_staff_id==spec['host_staff_id'] and s.system_id==surf.system_id]
            require(len(host)==1 and abs(space/host[0].local_spacing_px[0][1]-.7)<1e-7,'OSSIA_SURFACE_SCALE')
            local_surfaces[(spec['display_staff_id'],actual['measure_id'])]=surf
            lines=[]
            for p in actual['primitives']:
                obj=primitive(p,actual,space,w,a,spec)
                if obj['class_key']=='staff_line':lines.append(obj['geometry'])
            require(len(lines)==5,'OSSIA_FIVE_STROKES')
            number=next(m['number'] for m in source['measures'] if m['measure_id']==actual['measure_id'])
            state=max((s for s in source['state_timeline'] if s['staff_id']==spec['host_staff_id']
                and (s['measure_index'],_q(s['onset'])) <= (number, _q(w['start']['onset']) if number==w['start']['measure'] else 0)),
                key=lambda s:(s['measure_index'],_q(s['onset'])))
            entry=number==w['start']['measure'] or any(s['measure_numbers'][0]==number for s in engraving['systems'])
            clefs=[p for p in actual['primitives'] if _carrier(p['evidence'],'clef') is not None and 'codepoint' in p]
            keys=[p for p in actual['primitives'] if _carrier(p['evidence'],'keySig') is not None and 'codepoint' in p]
            expected_clef={'G':{'E050','E07A'},'F':{'E062','E07C'},'C':{'E05C','E07B'}}[state['clef_shape']]
            require(len(clefs)==int(entry) and all(p['codepoint'] in expected_clef for p in clefs),
                'OSSIA_ACTUAL_CONTEXT_CLEF')
            require([p['codepoint'] for p in keys]==(['E262' if state['key_fifths']>0 else 'E260']
                * abs(state['key_fifths']) if entry else []),'OSSIA_ACTUAL_CONTEXT_KEY')
            ys=sorted(g['points'][0][1] for g in lines)
            require(all(g['kind']=='polyline' and all(abs(p[1]-g['points'][0][1])<1e-7 for p in g['points']) for g in lines)
                and all(abs(y-x-space)<1e-7 for x,y in zip(ys,ys[1:])), 'OSSIA_STROKES_SPACING')
        for fragment,event in zip(row['events'],expected,strict=True):
            spec=spec_by_host[event['semantic_staff_id']];surf=local_surfaces[(spec['display_staff_id'],fragment['measure_id'])]
            space=surf.local_spacing_px[0][1]
            voice=next(v for v in source['voices'] if v['voice_id']==event['voice_id'])
            require(fragment['native_staff_number']==spec['number'] and fragment['native_layer_number']==voice['number']
                and fragment['measure_number']==event['measure_index'] and fragment['system_id']==surf.system_id,'OSSIA_EVENT_PHYSICAL_OWNER')
            attrs=fragment['native_attributes'];notation=event['notated_duration']
            require(attrs.get('data-dur')==str(notation['base']) and int(attrs.get('data-dots','0'))==notation['dots'], 'OSSIA_ACTUAL_DURATION')
            for p in fragment['primitives']:
                obj=primitive(p,fragment,space,w,a,spec)
                require(obj.get('alternative_event_id')==event['event_id'],'OSSIA_PRIMITIVE_EVENT')
            require([h['note_id'] for h in fragment['notes']]==[n['note_id'] for n in event['notes']],'OSSIA_NOTE_MEMBERSHIP')
            state=max((s for s in source['state_timeline'] if s['staff_id']==event['semantic_staff_id']
                and (s['measure_index'],_q(s['onset'])) <= (event['measure_index'],_q(event['onset']))),
                key=lambda s:(s['measure_index'],_q(s['onset'])))
            context={k:state[k] for k in ('clef_shape','clef_line','key_fifths','meter_count','meter_unit',
                'transposition_semitones','transposition_diatonic')}
            context.update(display_staff_id=event['semantic_staff_id'],ottava_octaves=0,written_pitch_is_display_pitch=True)
            for head,note in zip(fragment['notes'],event['notes'],strict=True):
                obj=objects[head['visual_id']];box=obj['geometry']['bbox_xyxy'];center=[(box[0]+box[2])/2,(box[1]+box[3])/2]
                require(obj['class_key'].startswith('notehead_') and obj['alternative_note_id']==note['note_id']
                    and _close(center,head['center_px']),'OSSIA_ACTUAL_HEAD')
                coord=staff_coordinate(surf,tuple(center),stationary_endpoints_only=True)
                expected_step=expected_staff_step(note['written_pitch'],context)
                require(coord['status']=='VALID' and abs(coord['continuous_staff_step_above_center']-expected_step)/2<=.15,
                    'OSSIA_PITCH_GEOMETRY')
                check_neighbor_staff_core(tuple(center),surf,surfaces,identity=note['note_id'])
                heads.append((head,event,note,coord,context,expected_step,surf))
        expected_rel=[r for r in a['relations'] if any(e in {x['event_id'] for x in expected} for e in r['event_ids'])]
        require([r['relation_id'] for r in row['relations']]==[r['relation_id'] for r in expected_rel],'OSSIA_RELATION_MEMBERSHIP')
        for fragment,rel in zip(row['relations'],expected_rel,strict=True):
            spec=spec_by_host[rel['staff_id']]
            space=next(s.local_spacing_px[0][1] for s in surfaces if s.display_staff_id==spec['display_staff_id'])
            require(fragment['native_attributes'],'OSSIA_RELATION_NATIVE_ATTRIBUTES')
            if rel['kind']!='beam':
                refs=rel['note_ids'] if rel['kind']=='tie' else rel['event_ids']
                require(all(n.get('data-startid')=='#'+refs[0] and n.get('data-endid')=='#'+refs[-1]
                    for n in fragment['native_attributes']),'OSSIA_RELATION_ENDPOINTS')
            for p in fragment['primitives']:primitive(p,fragment,space,w,a,spec)
        labels=[r for r in visual['text_regions'] if r.get('ossia_window_id')==w['window_id']]
        require(labels==row['labels'] and len(labels)==int(w['start']['measure'] in page_measures),'OSSIA_LABEL_MEMBERSHIP')
        for label in labels:
            require(label['text']==a['label'] and label['source_shape_numbers']
                and label['source_svg_id']==f"ossia_{w['window_id']}_{a['alternative_id']}_label",'OSSIA_LABEL_BINDING')
    require(claimed=={o['source_shape_number'] for o in marked},'OSSIA_ALL_PRIMITIVES_ACCOUNTED')
    require(expected_surfaces=={s.surface_id for s in surfaces if s.display_staff_id.startswith('ossia_')},'OSSIA_AUX_SURFACES_COMPLETE')
    aligned={r['tone_id']:r for r in staff.get('ossia_notehead_staff_alignment',[])}
    require(set(aligned)=={n['note_id'] for _,_,n,*_ in heads},'OSSIA_STAFF_HEAD_MEMBERSHIP')
    for head,event,note,coord,context,step,surf in heads:
        r=aligned[note['note_id']]
        require(r['visual_id']==head['visual_id'] and r['event_id']==event['event_id']
            and canonical_digest(r['staff_coordinate'])==canonical_digest(coord)
            and r['display_staff_id']==surf.display_staff_id and r['pitch_geometry']['written_pitch']==note['written_pitch']
            and r['pitch_geometry']['notation_context']==context and r['pitch_geometry']['expected_staff_step']==step,
            'OSSIA_STAFF_REPLAY')
    normal=[{**o,'tone_ids':[o['alternative_note_id']] if o.get('alternative_note_id') else [],
        'semantic_event_ids':[o['alternative_event_id']] if o.get('alternative_event_id') else []} for o in marked]
    ledger=align_ledger_ink({**visual,'objects':normal},list(aligned.values()),surfaces,visual['raster_size'])
    require(canonical_digest(ledger)==canonical_digest(staff.get('ossia_ledger_alignment')),'OSSIA_LEDGER_REPLAY')
    return {'windows':len(selected),'alternative_noteheads':len(heads),'primitives':len(claimed),
        'auxiliary_surfaces':len(expected_surfaces),'status':'OSSIA_SOURCE_GEOMETRY_VERIFIED'}


def load(dataset,row,render,source,visual,alignment,transform,read_json,*,staff,capture_map=None):
    plan=source.get('ossia_plan')
    if plan is None:
        require('ossias' not in visual and 'ossias' not in alignment,'OSSIA_UNREQUESTED_INK')
        return None
    mei=validate_mei(source,dataset.payload(render['mei']))
    clean=dataset.by_id[row['clean_parent_id']]
    cv=read_json(clean['roles']['visual']);cv=cv.get('visual_truth',cv)
    cs=read_json(clean['roles']['staff_truth']);cs=cs.get('staff_truth',cs)
    ca=read_json(clean['roles']['alignment']);engraving=read_json(render['engraving'])
    key=('ossia',canonical_digest(source),canonical_digest(engraving),canonical_digest(cv),canonical_digest(ca),canonical_digest(cs))
    check=lambda:validate_clean(source,engraving,cv,ca,cs)
    session=getattr(dataset,'session',None)
    result=check() if session is None else session.validated_json(key,check)
    if transform is not None:
        validate_capture(cv,visual,cs,staff,transform,capture_map=capture_map)
    return {**result,'mei':mei,'child_geometry_replayed':transform is not None}


def validate_capture(clean,child,clean_staff,child_staff,transform,*,capture_map=None):
    # Reuse the generic literal geometry/capture replay, retaining an explicit
    # alternative namespace instead of treating alternatives as cue attacks.
    from .cue_geometry import validate_capture as compare,validate_staff_capture
    def mapped(v):
        result={'cues':v.get('ossias',[]),'objects':[],'text_regions':[]}
        for key in ('objects','text_regions'):
            result[key]=[{**r,'owner_kind':'printed_reference'} for r in v.get(key,[])
                if r.get('owner_kind')=='ossia_alternative']
        return result
    compare(mapped(clean),mapped(child),transform,capture_map=capture_map)
    def staff_mapped(s, *, captured):
        heads=[]
        for row in s.get('ossia_notehead_staff_alignment',[]):
            r=deepcopy(row);r['cue_note_id']=r['tone_id']
            # The common staff transporter records this unchanged owner proof.
            require(r.pop('ownership_geometry_frame',None) == (
                'verified_clean_source_ownership_inverse_pullback' if captured else None),
                'OSSIA_CHILD_OWNERSHIP_FRAME')
            heads.append(r)
        ledger=deepcopy(s.get('ossia_ledger_alignment'))
        # Unlike the cue ledger, the main ledger owner includes its clean frame.
        # Check that explicit authority before adapting to the common replay.
        if not captured and ledger is not None:
            require(ledger.pop('coordinate_space',None)=='CLEAN_PX','OSSIA_CLEAN_LEDGER_FRAME')
        return {'cue_notehead_staff_alignment':heads,'cue_ledger_alignment':ledger}
    validate_staff_capture(staff_mapped(clean_staff,captured=False),
        staff_mapped(child_staff,captured=True),transform,capture_map=capture_map)
