"""Independent base/touch/sounding reconstruction without composition/native."""
from .contract import require
from .grouped_graph import _ratio


def pitch(value):
    require(type(value) is dict and set(value)=={"step","octave","alter"}
        and value["step"] in "cdefgab" and type(value["octave"]) is int and 0<=value["octave"]<=9
        and type(value["alter"]) is int and value["alter"] in {-2,-1,0,1,2},"HARMONIC_PITCH")
    return 12*(value["octave"]+1)+dict(c=0,d=2,e=4,f=5,g=7,a=9,b=11)[value["step"]]+value["alter"], 7*value["octave"]+"cdefgab".index(value["step"])


def _context(source,event):
    """Reconstruct the selected time state, including an ordinary ottava."""
    time=lambda e:(e['measure_index'],_ratio(e['onset']))
    position=time(event)
    states=[s for s in source['state_timeline'] if s['staff_id']==event['semantic_staff_id'] and time(s)<=position]
    require(bool(states),'HARMONIC_ACTIVE_STATE')
    state=max(states,key=time);events={e['event_id']:e for e in source['events']}
    shift=sum(int(r['value']) for r in source['relations'] if r['kind']=='ottava'
        and r['staff_id']==event['display_staff_id'] and time(events[r['event_ids'][0]])<=position<=time(events[r['event_ids'][-1]]))
    return state['transposition_semitones'],shift


def _eligible_selector_target(source, part_id, measure_index, kind):
    """Independently reconstruct the first legal base leaf in the reserved bar."""
    parts={p['part_id']:p for p in source['parts']}
    staves={s['staff_id']:s['part_id'] for s in source['staves']}
    require(part_id in parts and parts[part_id]['instrument_id'] in
        {'violin','viola','cello','guitar'}, 'HARMONIC_SELECTOR_PART')
    require(kind in {'natural_octave','artificial_fourth'}, 'HARMONIC_SELECTOR_KIND')
    semitones,steps,offset=(12,7,12) if kind=='natural_octave' else (5,3,24)
    events=sorted((e for e in source['events'] if staves[e['semantic_staff_id']]==part_id
        and e['measure_index']==measure_index and e['notes']),key=lambda e:(_ratio(e['onset']),e['voice_id']))
    bounds=parts[part_id]['declared_range']
    for e in events:
        for n in e['notes']:
            if 'written_pitch' not in n or any(r['kind']=='tie' and
                    (n['note_id'] in r['note_ids'] or not r['note_ids'] and e['event_id'] in r['event_ids'])
                    for r in source['relations']):
                continue
            base,diatonic=pitch(n['written_pitch'])
            transposition,ottava=_context(source,e)
            sounding=base+transposition+12*ottava+offset
            octave,index=divmod(diatonic+steps,7)
            touch_alter=base+semitones-(12*(octave+1)+(0,2,4,5,7,9,11)[index])
            if (touch_alter not in {-2,-1,0,1,2}
                    or not bounds['written_min']<=base<=bounds['written_max']
                    or not bounds['sounding_min']<=sounding<=bounds['sounding_max']):
                continue
            return e,n
    raise ValueError('HARMONIC_SELECTOR_NO_LEGAL_UNTIED_LEAF_IN_RESERVED_BAR')

def validate_harmonics(source):
    feature=source.get("instrument_techniques",{})
    rows=feature.get("harmonics",[])
    require(type(rows) is list and len(rows)<=24,"HARMONIC_TYPED_BUDGET")
    parts={p["part_id"]:p for p in source["parts"]}
    staves={s["staff_id"]:s["part_id"] for s in source["staves"]}
    events={e["event_id"]:e for e in source["events"]}
    seen=set();ids=set()
    for r in rows:
        require(type(r) is dict and set(r)-{"target_policy"}=={"control_id","part_id","event_id","note_id","kind","base_pitch","touch_pitch","base_sounding_midi","sounding_midi","performance_policy"} and ("target_policy" not in r or r["target_policy"]=="first-eligible-untied-leaf-v1"),"HARMONIC_TYPED_FIELDS")
        require(r["control_id"] not in ids and r["note_id"] not in seen and r["event_id"] in events and r["part_id"] in parts,"HARMONIC_UNIQUE_OWNER")
        e=events[r["event_id"]];p=parts[r["part_id"]]
        require(staves[e["semantic_staff_id"]]==r["part_id"] and p["instrument_id"] in {"violin","viola","cello","guitar"},"HARMONIC_INSTRUMENT_OWNER")
        notes=[n for n in e["notes"] if n["note_id"]==r["note_id"]]
        require(len(notes)==1,"HARMONIC_EXACT_LEAF")
        n=notes[0];base,base_d=pitch(r["base_pitch"]);touch,touch_d=pitch(r["touch_pitch"])
        transposition,ottava=_context(source,e)
        require(r["kind"] in {"natural_octave","artificial_fourth"},"HARMONIC_UNSUPPORTED_PARTIAL")
        semitones,steps,offset=(12,7,12) if r["kind"]=="natural_octave" else (5,3,24)
        require(n["written_pitch"]==r["base_pitch"] and (touch-base,touch_d-base_d)==(semitones,steps)
            and type(r["base_sounding_midi"]) is int and r["base_sounding_midi"]==base+transposition+12*ottava
            and type(r["sounding_midi"]) is int and n["sounding_midi"]==r["sounding_midi"]==r["base_sounding_midi"]+offset,
            "HARMONIC_CONVENTIONAL_PITCH_BINDING")
        bounds=p["declared_range"]
        require(bounds["written_min"]<=base<=bounds["written_max"] and bounds["sounding_min"]<=r["sounding_midi"]<=bounds["sounding_max"],"HARMONIC_DECLARED_REGISTER")
        require(r["performance_policy"]=="CONVENTIONAL_INTEGER_PITCH_NOT_PHYSICAL_PARTIAL_SIMULATION","HARMONIC_PERFORMANCE_SCOPE")
        require(not any(rel["kind"]=="tie" and (r["note_id"] in rel["note_ids"] or not rel["note_ids"] and e["event_id"] in rel["event_ids"]) for rel in source["relations"]),"HARMONIC_PARTIAL_TIE_SELECTION")
        if "target_policy" in r:
            selected_event,selected_note=_eligible_selector_target(source,r["part_id"],e["measure_index"],r["kind"])
            require((e["event_id"],n["note_id"])==(selected_event["event_id"],selected_note["note_id"]),
                "HARMONIC_SELECTOR_REALIZATION")
        ids.add(r["control_id"]);seen.add(r["note_id"])


def validate_requested_harmonics(source, request):
    validate_harmonics(source)
    parts={p["part_id"] for p in source["parts"]}
    staves={s["staff_id"]:s["part_id"] for s in source["staves"]}
    actual=source["instrument_techniques"]["harmonics"];expected=[];policies=[]
    for i,r in enumerate(request,1):
        if r["part_id"] not in parts:continue
        if "target_policy" in r:
            require(set(r)=={"part_id","measure_index","kind","target_policy"}
                and r["target_policy"]=="first-eligible-untied-leaf-v1","HARMONIC_SELECTOR_REQUEST_AUTHORITY")
            e,n=_eligible_selector_target(source,r["part_id"],r["measure_index"],r["kind"])
        else:
            events=sorted((e for e in source["events"] if staves[e["semantic_staff_id"]]==r["part_id"] and e["measure_index"]==r["measure_index"] and e["notes"]),key=lambda e:(_ratio(e["onset"]),e["voice_id"]))
            require(r["event_index"]<len(events),"HARMONIC_REQUEST_ATTACK")
            e=events[r["event_index"]]
            require(r["note_index"]<len(e["notes"]),"HARMONIC_REQUEST_LEAF")
            n=e["notes"][r["note_index"]]
        expected.append((f"harmonic_{source['score_id']}_{i:03d}",r["part_id"],e["event_id"],n["note_id"],r["kind"]))
        policies.append(r.get("target_policy"))
    require([(r["control_id"],r["part_id"],r["event_id"],r["note_id"],r["kind"]) for r in actual]==expected,"HARMONIC_REQUEST_REALIZATION")
    require([r.get("target_policy") for r in actual]==policies,"HARMONIC_SELECTOR_REQUEST_BINDING")

def validate_mei(source, payload):
    import xml.etree.ElementTree as ET
    validate_harmonics(source)
    require(type(payload) is bytes and len(payload)<=8*1024**2 and b"<!DOCTYPE" not in payload.upper() and b"<!ENTITY" not in payload.upper(),"HARMONIC_MEI_BYTES")
    root=ET.fromstring(payload);key="{http://www.w3.org/XML/1998/namespace}id"
    nodes=[n for n in root.iter() if n.get(key)];by_id={n.get(key):n for n in nodes}
    require(len(nodes)==len(by_id),"HARMONIC_MEI_DUPLICATE_ID")
    parents={c:p for p in root.iter() for c in p};expected=set()
    events={e["event_id"]:e for e in source["events"]}
    for r in source.get("instrument_techniques",{}).get("harmonics",[]):
        identity=r["control_id"]+"_touch";expected.add(identity)
        if source.get('tablature',{}).get('view_kind')=='tablature':
            node=by_id.get(identity);container=by_id.get(r['event_id']+'_tab_group');base=by_id.get(r['note_id'])
            assignment=next(a for a in source['tablature']['assignments'] if a['note_id']==r['note_id'])
            require(node is not None and container is not None and base is not None
                and parents[node] is container and parents[base] is container and node.tag.endswith('}annot')
                and node.get('type')=='harmonic-touch-reference' and node.get('corresp')=='#'+r['note_id']
                and node.get('pname')==r['touch_pitch']['step'] and node.get('oct')==str(r['touch_pitch']['octave'])
                and node.get('accid')=={-2:'ff',-1:'f',0:'n',1:'s',2:'ss'}[r['touch_pitch']['alter']]
                and base.get('tab.course')==str(assignment['string_number']) and base.get('tab.fret')==str(assignment['fret'])
                and not any(k in node.attrib for k in ('dur','dots','pnum')),'TAB_HARMONIC_MEI_REFERENCE')
            continue
        node=by_id.get(identity);container=by_id.get("harmonic_chord_"+r["event_id"])
        require(node is not None and container is not None and parents[node] is container and container.tag.rsplit("}",1)[-1]=="chord", "HARMONIC_MEI_CONTAINER")
        p=r["touch_pitch"];e=events[r["event_id"]]
        require(node.tag.rsplit("}",1)[-1]=="note" and node.get("head.shape")=="diamond"
            and node.get("pname")==p["step"] and node.get("oct")==str(p["octave"])
            and node.get("accid")=={-2:"ff",-1:"f",0:"n",1:"s",2:"ss"}[p["alter"]]
            and node.get("type")=="harmonic-touch-reference" and node.get("corresp")=="#"+r["note_id"]
            and not any(k in node.attrib for k in ("dur","dots","pnum")),"HARMONIC_MEI_TOUCH_BINDING")
        require(container.get("corresp")=="#"+r["event_id"] and container.get("dur")==str(e["notated_duration"]["base"])
            and int(container.get("dots","0"))==e["notated_duration"]["dots"],"HARMONIC_MEI_TIME_BINDING")
        base=by_id.get(r["note_id"])
        require(base is not None and parents[base] is container and base.get("pname")==r["base_pitch"]["step"]
            and base.get("oct")==str(r["base_pitch"]["octave"]),"HARMONIC_MEI_BASE_BINDING")
        require((base.get("accid.ges") or base.get("accid")) == {-2:"ff",-1:"f",0:"n",1:"s",2:"ss"}[r["base_pitch"]["alter"]],"HARMONIC_MEI_BASE_SPELLING")
        offset=1 if r["kind"]=="natural_octave" else 2
        require(base.get("oct.ges")==str(r["base_pitch"]["octave"]+_context(source,e)[1]+offset),"HARMONIC_MEI_SOUNDING_BINDING")
        expected_children={n["note_id"] for n in e["notes"]}|{x["control_id"]+"_touch" for x in source["instrument_techniques"]["harmonics"] if x["event_id"]==e["event_id"]}
        require({n.get(key) for n in container if n.tag.rsplit("}",1)[-1]=="note"}==expected_children,"HARMONIC_MEI_LEAF_INVENTORY")
    require({n.get(key) for n in root.iter() if n.get("type")=="harmonic-touch-reference"}==expected,"HARMONIC_MEI_TOUCH_INVENTORY")


def _staff_spacing(lines, *, tablature):
    from math import isfinite
    from statistics import median
    if tablature:
        from score_data_generator.geometry.tablature_alignment import join_tab_line_segments
        curves=[]
        for line in lines:
            points=line['geometry'].get('points', [])
            require(len(points)>=2 and all(len(p)==2 and all(type(v) in (int,float)
                and isfinite(v) for v in p) for p in points), 'HARMONIC_OWNED_STAFF_SCALE')
            require(all(abs(p[1]-points[0][1])<=1e-7 for p in points), 'HARMONIC_OWNED_STAFF_SCALE')
            curves.append((tuple(points[0]),tuple(points[-1])))
        joined=join_tab_line_segments(curves)
        require(len(joined)==6, 'HARMONIC_OWNED_STAFF_SCALE')
        ys=[p[0][1] for p in joined]
    else:
        require(len(lines)==5, 'HARMONIC_OWNED_STAFF_SCALE')
        ys=sorted((x['geometry']['bbox_xyxy'][1]+x['geometry']['bbox_xyxy'][3])/2 for x in lines)
    space=median(b-a for a,b in zip(ys,ys[1:]))
    require(space>0 and all(abs((b-a)-space)<=1e-6 for a,b in zip(ys,ys[1:])), 'HARMONIC_OWNED_STAFF_SCALE')
    return space


def validate_links(source, visual, alignment, *, engraving=None):
    from math import isfinite
    from statistics import median
    validate_harmonics(source)
    selected=source.get("instrument_techniques",{}).get("harmonics",[])
    page=set(alignment["event_ids"]);events={e["event_id"]:e for e in source["events"]}
    expected={r["control_id"]+"_touch":r for r in selected if r["event_id"] in page}
    objects=visual.get("objects",[]);links={r["visual_id"]:r for r in alignment["links"]}
    heads=[o for o in objects if o.get("class_key")=="harmonic_touch"]
    require(len(heads)==len(expected) and {o["source_svg_id"] for o in heads}==set(expected),"HARMONIC_DIAMOND_CARDINALITY")
    if visual["coordinate_space"] == "CLEAN_PX":
        from score_data_generator.geometry.harmonic_reference import touch_ledger_ownership
        touch_ledger_ownership(source, visual)
    for o in heads:
        r=expected[o["source_svg_id"]];e=events[r["event_id"]];link=links.get(o["visual_id"])
        require(link is not None and o["semantic_event_ids"]==[e["event_id"]] and not o["tone_ids"]
            and link["event_ids"]==[e["event_id"]] and not link["note_ids"],"HARMONIC_REFERENCE_NOT_ATTACK")
        for key,value in {"owner_kind":"harmonic_touch_reference","harmonic_control_id":r["control_id"],
                "harmonic_note_id":r["note_id"],"performed_attack":False,**{k:e[k] for k in ("semantic_staff_id","display_staff_id","voice_id")}}.items():
            require(o.get(key)==link.get(key)==value,"HARMONIC_ACTUAL_REFERENCE_OWNER")
        require(o.get("music_glyph_codepoint") in {"E0D9","E0DB","E0DD"},"HARMONIC_ACTUAL_DIAMOND_GLYPH")
        box=o["geometry"].get("bbox_xyxy")
        require(o["geometry"].get("kind")!="NOT_COMPUTED" and type(box) is list and len(box)==4
            and all(type(v) in (int,float) and isfinite(v) for v in box) and box[2]>box[0] and box[3]>box[1],"HARMONIC_REQUIRED_GEOMETRY")
        if visual["coordinate_space"]=="CLEAN_PX":
            lines=[x for x in objects if x["class_key"]=="staff_line" and x.get("system_id")==o["system_id"]
                and x.get("display_staff_id")==o["display_staff_id"] and x.get("measure_number")==e["measure_index"]]
            tab=source.get('tablature',{}).get('view_kind')=='tablature'
            space=_staff_spacing(lines, tablature=tab)
            bases=[x for x in objects if (x['class_key']=='tablature_fret' if tab else x['class_key'].startswith('notehead_')) and x['tone_ids']==[r['note_id']]]
            require(len(bases)==1 and space>0,"HARMONIC_ACTUAL_BASE_HEAD")
            base=bases[0]["geometry"]["bbox_xyxy"]
            if tab:
                require(.25 < ((box[0]+box[2])-(base[0]+base[2]))/(2*space) < 2
                    and abs(((base[1]+base[3])-(box[1]+box[3]))/(2*space)) < 1.5,
                    'TAB_HARMONIC_ACTUAL_FRET_PROXIMITY')
                from score_data_generator.notation.tab_harmonic_placement import selection
                if selection(engraving) is not None:
                    validate_tab_placement_clearance(base, box, space)
                continue
            steps=7 if r["kind"]=="natural_octave" else 3
            require(abs(((base[1]+base[3])-(box[1]+box[3]))/(2*space)-steps/2)<=.15,
                "HARMONIC_TOUCH_STAFF_POSITION")


def validate_tab_placement_clearance(base, diamond, space):
    """Independent actual-carrier check; no renderer, receipt or native claim."""
    from math import isfinite
    require(type(space) in (int,float) and isfinite(space) and space > 0
        and all(len(box)==4 and all(type(x) in (int,float) and isfinite(x) for x in box)
            and box[0]<box[2] and box[1]<box[3] for box in (base,diamond)),
        'TAB_HARMONIC_PLACEMENT_GEOMETRY')
    clearance=.22*space
    require(diamond[2]+clearance <= base[0]+1e-7 or base[2]+clearance <= diamond[0]+1e-7
        or diamond[3]+clearance <= base[1]+1e-7 or base[3]+clearance <= diamond[1]+1e-7,
        'TAB_HARMONIC_PLACEMENT_ACTUAL_FRET_CLEARANCE')


def validate_capture(source, child, clean_payload, transform):
    from .primitive_transport import PrimitiveTransport
    clean=clean_payload.get("visual_truth",clean_payload)
    replay=PrimitiveTransport(transform["transform"],conservative_clean_bbox=True)
    wanted=lambda o:o.get("owner_kind")=="harmonic_touch_reference" or o.get("class_key")=="ledger_line"
    before={o["visual_id"]:o for o in clean["objects"] if wanted(o)}
    after={o["visual_id"]:o for o in child["objects"] if wanted(o)}
    require(before.keys()==after.keys(),"HARMONIC_CAPTURE_INVENTORY")
    for identity,original in before.items():
        actual=after[identity]
        require(all(actual.get(k)==v for k,v in original.items() if k not in {"geometry","visibility"}),"HARMONIC_CAPTURE_OWNER")
        replay.validate(original["geometry"],actual["geometry"],prefix="HARMONIC_CAPTURE")
