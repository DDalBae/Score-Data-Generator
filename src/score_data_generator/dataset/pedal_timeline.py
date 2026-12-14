"""Independent exact-time sustain source and actual interval joins."""
from math import isfinite, isclose
from score_data_generator.notation.pedal_policy import POLICY, POLICY_V2, normalize_repedal, intervals, label_for, printed_measures
from .contract import require
from .percussion_graph import _fraction


def source_descriptor(owner_payload_utf8, selected_parent_ids):
    from .harmony_source_authority import source_descriptor as descriptor
    value = descriptor(owner_payload_utf8, selected_parent_ids)
    value['policy_id'] = 'independent-pedal-source-authority-v1'
    return value


def validate_origin_authority(identity, parents):
    """Bind v2 axes to the immutable public RUN request, including legacy music."""
    from score_data_generator.contracts.json_codec import parse_json_strict
    from .contract import digest, canonical_digest, portable_text
    from .harmony_source_authority import MAX_OWNER_BYTES
    selected = [p for p in parents if p.get('source_pedal_request', {}).get('policy_id') == POLICY_V2]
    value = identity.get('pedal_source_authority')
    require((value is not None) == bool(selected), 'PEDAL_AXES_ORIGIN_REQUIRED')
    if not selected:
        return
    require(type(value) is dict and set(value) == {'policy_id','run_owner_payload_utf8','selected_parent_ids'}
        and value['policy_id'] == 'independent-pedal-source-authority-v1'
        and value['selected_parent_ids'] == [p['parent_id'] for p in selected], 'PEDAL_AXES_ORIGIN_SCHEMA')
    raw = value['run_owner_payload_utf8']
    require(type(raw) is str and len(raw.encode('utf8')) <= MAX_OWNER_BYTES
        and digest(raw.encode('utf8')) == identity.get('run_owner_sha256'), 'PEDAL_AXES_ORIGIN_HASH')
    portable_text(raw)
    owner = parse_json_strict(raw.encode('utf8')); plan = owner['plan']
    require(owner['schema_version'] == 'omr_active_run_owner_v1'
        and plan['plan_id'] == identity['plan_id'] == 'factory-plan-sha256-' + canonical_digest(
            {k:v for k,v in plan.items() if k not in {'plan_id','execution_binding'}})
        and identity['algorithms'] == plan['algorithms'] and identity['resource_binding'] == plan['resource_binding']
        and identity['execution_binding_sha256'] == canonical_digest(plan['execution_binding']), 'PEDAL_AXES_ORIGIN_PLAN')
    request = plan['generation_request']
    require(plan['generation_request_id'] == 'generation-request-sha256-' + canonical_digest(request),
        'PEDAL_AXES_ORIGIN_PUBLIC_REQUEST')
    frozen = {p['score_id']:p for p in plan['parents']}
    for parent in selected:
        require(parent['parent_id'] in frozen, 'PEDAL_AXES_ORIGIN_PARENT')
        p = frozen[parent['parent_id']]; intent = p['intent']
        choices = [f['music'].get('repedal') for f in request['families'] if f['family'] == p['family']]
        require(intent['repedal'] in choices and intent['repedal'] == parent['source_pedal_request']
            and parent['family'] == p['family'] and parent['split'] == p['split']
            and normalize_repedal(intent['repedal'], measures=intent['measure_count']) == intent['repedal'],
            'PEDAL_AXES_ORIGIN_REQUEST_BINDING')


def validate_axis_labels(semantic, visual, alignment, measures):
    timeline = semantic['pedal_timeline']
    if timeline['policy_id'] != POLICY_V2:
        return
    labels = {a['control_id']+'_label': a for a in timeline['actions']
        if a['anchor']['measure_index'] in measures}
    for identity, action in labels.items():
        regions = [r for r in visual['text_regions'] if r.get('source_svg_id') == identity]
        rows = [r for r in visual['time_controls'] if r['control_id'] == identity]
        clean = [r for r in alignment['time_controls'] if r['control_id'] == identity]
        require(len(rows) == len(clean) == 1 and rows[0]['displayed_text'] == clean[0]['displayed_text'] == label_for(action),
            'PEDAL_AXES_PRINTED_LABEL_CONTROL')
        shapes = {n for f in rows[0]['fragments'] for n in f['shape_numbers']}
        require(bool(regions) and ' '.join(' '.join(r['text'] for r in regions).split()) == label_for(action)
            and all(r.get('role') == 'technical_instruction' and r.get('owner_kind') == 'musical_time'
                and r.get('time_control_id') == identity and r.get('time_anchor') == action['anchor']
                and r['source_shape_numbers'] and set(r['source_shape_numbers']) <= shapes for r in regions),
            'PEDAL_AXES_PRINTED_LABEL_ACTUAL_TEXT_OWNER')


def requested_timeline(timeline):
    return {"policy_id":timeline["policy_id"],"part_id":timeline["part_id"],"actions":[{
        "action":a["action"],"measure_index":a["anchor"]["measure_index"],
        "onset":[_fraction(a["anchor"]["onset"]).numerator,_fraction(a["anchor"]["onset"]).denominator],
        **({"axis":a["axis"],"state":a["state"]} if timeline["policy_id"]==POLICY_V2 else {})}
        for a in timeline["actions"]]}


def validate_requested_pedal(source,selected,request):
    timeline=source.get("pedal_timeline")
    require((timeline is not None)==(request is not None),"SOURCE_REPEDAL_REQUEST_REQUIRED")
    if timeline is not None:
        require(requested_timeline(timeline)==request and selected.get("pedal_timeline")==timeline,
                "SOURCE_REPEDAL_REQUEST_BINDING")


def validate_pedal_source(semantic):
    timeline=semantic.get("pedal_timeline")
    if timeline is None:return None
    from score_data_generator.notation.music_combinations import validate_repedal_notation_combination
    validate_repedal_notation_combination(timeline, semantic.get("musical_notation"))
    modern=timeline.get("policy_id")==POLICY_V2
    require(type(timeline) is dict and set(timeline)=={"policy_id","part_id","staff_id","actions","performance_policy"}
        and timeline["policy_id"] in {POLICY,POLICY_V2}
        and timeline["performance_policy"]==("NOT_COMPUTED_PEDAL_RESONANCE_AUDIO_OR_MIDI" if modern else "NOT_COMPUTED_SUSTAIN_AUDIO_OR_MIDI"), "REPEDAL_SOURCE_FIELDS")
    request=requested_timeline(timeline)
    require(normalize_repedal(request,measures=len(semantic["measures"]))==request,"REPEDAL_SOURCE_CANONICAL")
    part=next((p for p in semantic["parts"] if p["part_id"]==timeline["part_id"]),None)
    if part is None:
        require(semantic.get("view_projection") is not None
            and timeline["part_id"] in semantic["view_projection"]["source_part_ids"],"REPEDAL_PART_MISSING")
        return timeline
    require(part["instrument_id"]=="piano","REPEDAL_ACTUAL_PIANO_PART")
    staff=max((s for s in semantic["staves"] if s["part_id"]==part["part_id"]),key=lambda s:s["number"])
    require(timeline["staff_id"]==staff["staff_id"],"REPEDAL_LOWER_PIANO_STAFF")
    namespace = semantic.get('piano_hand_plan', {}).get('origin_score_id',
        semantic.get('piano_display_plan', {}).get('origin_score_id', semantic['score_id']))
    for i,action in enumerate(timeline["actions"],1):
        require(set(action)==({"control_id","action","anchor","axis","state"} if modern else {"control_id","action","anchor"})
            and action["control_id"]==f"pedal_{namespace}_{i:03d}","REPEDAL_ACTION_SOURCE_ID")
        anchor=action["anchor"]
        require(set(anchor)=={"kind","measure_index","onset","part_id","staff_id"}
            and anchor["kind"]=="musical_time" and anchor["part_id"]==part["part_id"]
            and anchor["staff_id"]==staff["staff_id"],"REPEDAL_TIME_OWNER")
        measure=semantic["measures"][anchor["measure_index"]-1]
        require(_fraction(anchor["onset"])<_fraction(measure["duration"]),"REPEDAL_TIME_OUTSIDE_MEASURE")
        if modern:
            labels=[c for c in semantic["time_controls"] if c["control_id"]==action["control_id"]+"_label"]
            require(len(labels)==1 and labels[0]["kind"]=="expression" and labels[0]["scope"]=="part"
                and labels[0]["placement"]=="below" and labels[0]["anchor"]==anchor
                and labels[0]["text"]==label_for(action) and labels[0]["metronome_bpm"] is None,
                "PEDAL_AXES_STATE_LABEL_BINDING")
    validate_sustain_owner_overlap(semantic, timeline)
    return timeline


def validate_sustain_owner_overlap(semantic, timeline):
    """Reject conflicting printed sustain owners on actual part/time only."""
    events = {e["event_id"]: e for e in semantic["events"]}
    parts = {s["staff_id"]: s["part_id"] for s in semantic["staves"]}
    active=[(a["anchor"],b["anchor"]) for a,b in intervals(timeline) if a.get("axis","sustain")=="sustain"]
    for control in semantic.get("notation_controls", ()):
        if control["kind"] != "pedal" or parts.get(control["staff_id"]) != timeline["part_id"]:
            continue
        require(control["event_ids"] and all(e in events for e in control["event_ids"]), "REPEDAL_OTHER_OWNER_ENDPOINTS")
        positions = [(events[e]["measure_index"], _fraction(events[e]["onset"])) for e in control["event_ids"]]
        low, high = min(positions), max(positions)
        require(all(high < (a["measure_index"],_fraction(a["onset"]))
            or low > (b["measure_index"],_fraction(b["onset"])) for a,b in active), "REPEDAL_OVERLAPPING_SUSTAIN_OWNER")


def validate_pedal_links(semantic,visual,alignment):
    timeline=validate_pedal_source(semantic)
    if timeline is None:return
    selected=timeline["part_id"] in {p["part_id"] for p in semantic["parts"]}
    events={e["event_id"]:e for e in semantic["events"]}
    measures={events[e]["measure_index"] for e in alignment["event_ids"]}
    if selected:
        validate_axis_labels(semantic, visual, alignment, measures)
    actual={r["relation_id"]:r for r in visual["relations"] if r.get("value")=="time_change_span"}
    expected={a["control_id"]:(a,b) for a,b in intervals(timeline)
        if selected and measures.intersection(printed_measures(a['anchor'],b['anchor'],timeline['policy_id']))}
    require(set(actual)==set(expected),"REPEDAL_ACTUAL_INTERVAL_MEMBERSHIP")
    objects={o["source_shape_number"]:o for o in visual["objects"]}
    for identity,(start,end) in expected.items():
        row=actual[identity]
        require(row["kind"]=="pedal" and row["start_anchor"]==start["anchor"] and row["end_anchor"]==end["anchor"]
            and row["start_action"]==start["action"] and row["end_action"]==end["action"]
            and row["semantic_staff_id"]==timeline["staff_id"] and row["voice_id"] is None
            and row["event_ids"]==row["note_ids"]==[] and row["start_event_id"] is row["end_event_id"] is None,
            "REPEDAL_TIME_BINDING_WITHOUT_FAKE_NOTES")
        clean=next(r for r in alignment["relations"] if r["relation_id"]==identity)
        require(all(row[k]==clean[k] for k in ("start_anchor","end_anchor","start_action","end_action")),"REPEDAL_CLEAN_SOURCE_BINDING")
        if timeline["policy_id"]==POLICY_V2:
            require(row.get("pedal_axis")==clean.get("pedal_axis")==start["axis"]==end["axis"]
                and row.get("start_state")==clean.get("start_state")==start["state"]
                and row.get("end_state")==clean.get("end_state")==end["state"],"PEDAL_AXES_INTERVAL_STATE_BINDING")
        require(bool(row["fragments"]),"REPEDAL_MISSING_NATIVE_FRAGMENT")
        aligned={f["fragment_id"]:f for f in clean["fragments"]}
        for fragment in row["fragments"]:
            counterpart=aligned.get(fragment["fragment_id"])
            require(counterpart is not None and all(fragment.get(k)==counterpart.get(k) for k in
                ("contains_change","notch_shape_numbers","shape_numbers","measure_number","engraving_system_id")),
                "REPEDAL_CLEAN_FRAGMENT_BINDING")
            contains=start["action"]=="change" and fragment["measure_number"]==start["anchor"]["measure_index"]
            require(type(fragment["contains_change"]) is bool and fragment["contains_change"]==contains,
                    "REPEDAL_CHANGE_FRAGMENT_LOCATION")
            require(fragment["display_staff_id"]==timeline["staff_id"] and fragment["shape_numbers"]
                and all(n in objects and objects[n]["class_key"]=="pedal_line"
                    and identity in objects[n]["relation_ids"] and not objects[n]["semantic_event_ids"]
                    and not objects[n]["tone_ids"] for n in fragment["shape_numbers"]),"REPEDAL_ACTUAL_INK_OWNER")
            if fragment["contains_change"]:
                require(start["action"]=="change" and len(fragment["notch_shape_numbers"])==1
                    and set(fragment["notch_shape_numbers"])<=set(fragment["shape_numbers"]),"REPEDAL_ACTUAL_CHANGE_NOTCH")
                if visual.get("coordinate_space")=="CLEAN_PX":
                    validate_clean_notch(objects[fragment["notch_shape_numbers"][0]]["geometry"])
            else:
                require(fragment["notch_shape_numbers"]==[],"REPEDAL_UNREQUESTED_CHANGE_NOTCH")


def validate_clean_notch(geometry):
    """Check the actual clean V polyline, never warped raster ordering."""
    points=geometry.get("points")
    require(geometry.get("frame")=="CLEAN_PX" and geometry.get("kind")=="polyline"
        and type(points) is list and len(points)==3 and all(type(p) is list and len(p)==2
        and all(type(v) in (int,float) and isfinite(v) for v in p) for p in points),"REPEDAL_NOTCH_GEOMETRY")
    left,tip,right=points
    require(left[0]<tip[0]<right[0] and tip[1]<left[1]
        and isclose(left[1],right[1],abs_tol=1e-7)
        and isclose(tip[0],(left[0]+right[0])/2,abs_tol=1e-7)
        and isclose(right[0]-left[0],left[1]-tip[1],abs_tol=1e-7),"REPEDAL_NOTCH_SPATIAL_FORM")


def validate_pedal_capture_parent(semantic,visual,alignment,clean_visual,transform=None):
    """Bind child pedal identity to verified clean ink without undoing nonlinear geometry."""
    clean_visual = clean_visual.get('visual_truth', clean_visual)
    require(visual.get("coordinate_space")=="DEGRADED_PX" and clean_visual.get("coordinate_space")=="CLEAN_PX"
        and clean_visual.get("source")=="actual_final_svg" and all(clean_visual.get(k)==visual.get(k)
        for k in ("score_id","page_id","page_no","view_id")),"REPEDAL_CAPTURE_CLEAN_FRAME")
    validate_pedal_links(semantic,clean_visual,alignment)
    ids={a["control_id"] for a in semantic["pedal_timeline"]["actions"]}
    def selected(v):return {o["visual_id"]:o for o in v["objects"] if ids.intersection(o["relation_ids"])}
    before,after=selected(clean_visual),selected(visual)
    require(set(before)==set(after),"REPEDAL_CAPTURE_INK_MEMBERSHIP")
    for identity,obj in after.items():
        require(all(obj.get(k)==before[identity].get(k) for k in ("class_key","source_shape_number",
            "source_svg_id","relation_ids","display_staff_id","system_id","engraving_system_id")),
            "REPEDAL_CAPTURE_INK_BINDING")
    if semantic['pedal_timeline']['policy_id'] == POLICY_V2:
        require(transform is not None, 'PEDAL_AXES_CAPTURE_TRANSFORM_REQUIRED')
        from .primitive_transport import PrimitiveTransport
        replay = PrimitiveTransport(transform['transform'], conservative_clean_bbox=True)
        labels = {identity+'_label' for identity in ids}
        for key, name in (('objects','visual_id'), ('text_regions','region_id')):
            def wanted(o):
                return bool(ids.intersection(o.get('relation_ids', ()))) or o.get('time_control_id') in labels
            original = {o[name]:o for o in clean_visual[key] if wanted(o)}
            captured = {o[name]:o for o in visual[key] if wanted(o)}
            require(original.keys() == captured.keys(), 'PEDAL_AXES_CAPTURE_MEMBERSHIP')
            for identity, before in original.items():
                after = captured[identity]
                require(all(after.get(k) == v for k,v in before.items()
                    if k not in {'geometry','baseline','visibility'}), 'PEDAL_AXES_CAPTURE_OWNER')
                replay.validate(before['geometry'], after['geometry'], prefix='PEDAL_AXES_CAPTURE')
                if 'baseline' in before and before['baseline']['kind'] != 'NOT_COMPUTED':
                    replay.validate(before['baseline'], after['baseline'], prefix='PEDAL_AXES_CAPTURE_BASELINE')
        before_rel = {r['relation_id']:r for r in clean_visual['relations'] if r['relation_id'] in ids}
        after_rel = {r['relation_id']:r for r in visual['relations'] if r['relation_id'] in ids}
        require(before_rel.keys() == after_rel.keys(), 'PEDAL_AXES_CAPTURE_RELATIONS')
        for identity, before in before_rel.items():
            after = after_rel[identity]
            require(len(before['fragments']) == len(after['fragments']), 'PEDAL_AXES_CAPTURE_FRAGMENTS')
            for a,b in zip(before['fragments'], after['fragments'], strict=True):
                replay.validate(a['geometry'], b['geometry'], prefix='PEDAL_AXES_CAPTURE_FRAGMENT')
