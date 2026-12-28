"""Independent technique state, part projection and actual printed-ink joins."""
from .contract import require
from .grouped_graph import _ratio, _paired_rows, _fragments
from score_data_generator.notation.instrument_techniques import POLICY, POLICY_V2, STATE_TEXT, DEFAULTS, BOW_DIRECTION_INSTRUMENTS, eligible, eligible_technique_axis, state_text

def validate_requested_techniques(source,request):
    """Check the projected request and return only its explicit bow directions."""
    validate_technique_source(source)
    if request is None:
        require('instrument_techniques' not in source,'UNREQUESTED_INSTRUMENT_TECHNIQUES')
        return frozenset()
    feature=source.get('instrument_techniques');require(feature is not None,'REQUESTED_INSTRUMENT_TECHNIQUES_MISSING')
    parts={p['part_id'] for p in source['parts']};staves={s['part_id']:s['staff_id'] for s in source['staves']}
    expected=[]
    for i,r in enumerate(request['states'],1):
        if r['part_id'] not in parts:continue
        expected.append({'control_id':f"technique_{source['score_id']}_{i:03d}",
            'anchor':{'kind':'musical_time','part_id':r['part_id'],'staff_id':staves[r['part_id']],
                'measure_index':r['measure_index'],'onset':{'numerator':r['onset'][0],'denominator':r['onset'][1]}},'axis':r['axis'],'value':r['value']})
    require(feature['states']==expected,'TECHNIQUE_REQUEST_STATE_REALIZATION')
    if feature["policy_id"] == POLICY_V2:
        from .harmonics import validate_requested_harmonics
        validate_requested_harmonics(source, request["harmonics"])
        from .double_stops import validate as validate_double_stops
        validate_double_stops(source,request.get('double_stops',[]))
    bow_ids=[];controls={c['control_id']:c for c in source['notation_controls']}
    require(len(controls) == len(source['notation_controls']), 'TECHNIQUE_DUPLICATE_CONTROL_ID')
    for i,r in enumerate(request['bowings'],1):
        if r['part_id'] not in parts:continue
        candidates=sorted((e for e in source['events'] if e['semantic_staff_id']==staves[r['part_id']]
            and e['measure_index']==r['measure_index'] and e['notes']),key=lambda e:(_ratio(e['onset']),e['voice_id']))
        require(r['event_index']<len(candidates),'TECHNIQUE_REQUEST_BOW_ATTACK')
        eid=candidates[r['event_index']]['event_id'];identity=f"bowing_{source['score_id']}_{i:03d}";bow_ids.append(identity)
        actual=controls.get(identity,{})
        require(actual.get('value')==r['direction']+'bow' and actual.get('event_ids')==[eid],'TECHNIQUE_REQUEST_BOW_REALIZATION')
    contextual = _resource_bows(source, controls)
    require(feature['bowing_control_ids']==list(contextual)+bow_ids,'TECHNIQUE_REQUEST_BOW_IDS')
    return frozenset(bow_ids)


def _resource_bows(semantic, controls):
    """The contextual expression owner remains independent of technique ink."""
    from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT, resolve_plan
    plan = (semantic.get('musical_notation') or {}).get('expression_plan')
    if not isinstance(plan, dict) or plan.get('policy_id') != RESOURCE_CONTEXT:
        return {}
    expected = {r['control']['control_id']: r['control'] for r in resolve_plan(semantic, plan)
        if r['control']['kind'] == 'articulation' and r['control']['value'] in {'upbow','downbow'}}
    require(all(controls.get(i) == c for i,c in expected.items()), 'BOWING_RESOURCE_PLAN_REALIZATION')
    return expected


def validate_technique_source(semantic):
    feature = semantic.get("instrument_techniques")
    controls = {c["control_id"]: c for c in semantic.get("notation_controls", [])}
    bow_ids = {identity for identity, c in controls.items() if c["kind"] == "articulation" and c["value"] in {"upbow", "downbow"}}
    if feature is None:
        if bow_ids:
            # The shared expression plan is a second explicit typed owner.
            # Reconstruct its occurrences; a resource claim alone is not proof.
            from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT, resolve_plan
            from score_data_generator.notation.instrument_resources import ALGORITHM
            plan = (semantic.get('musical_notation') or {}).get('expression_plan')
            strategy = semantic.get('composition_strategy') or {}
            require(isinstance(plan, dict) and plan.get('policy_id') == RESOURCE_CONTEXT
                and strategy.get('algorithm') == ALGORITHM,
                "BOWING_REQUIRES_TYPED_INSTRUMENT_TECHNIQUES")
            expected = {r['control']['control_id']: r['control'] for r in resolve_plan(semantic, plan)
                if r['control']['kind'] == 'articulation' and r['control']['value'] in {'upbow','downbow'}}
            require(set(expected) == bow_ids and all(controls[i] == c for i,c in expected.items()),
                'BOWING_RESOURCE_PLAN_REALIZATION')
            _validate_bowing_controls(semantic, controls, bow_ids, {'states': []})
        return
    modern = feature.get("policy_id") == POLICY_V2
    vocabulary = state_text(feature.get("policy_id"))
    eligible_state = eligible_technique_axis if modern else eligible
    require(type(feature) is dict and set(feature)-({'double_stops'} if modern else set()) == ({"policy_id", "states", "bowing_control_ids", "harmonics"} if modern else {"policy_id", "states", "bowing_control_ids"})
        and feature["policy_id"] in {POLICY, POLICY_V2} and type(feature["states"]) is list and len(feature["states"]) <= 12
        and type(feature["bowing_control_ids"]) is list and len(feature["bowing_control_ids"]) <= 24,
        "INSTRUMENT_TECHNIQUE_FIELDS")
    parts = {p["part_id"]: p for p in semantic["parts"]}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    times = {c["control_id"]: c for c in semantic["time_controls"]}
    measures = {m["number"]: m for m in semantic["measures"]}
    seen, previous, ordering = set(), {}, []
    for change in feature["states"]:
        require(type(change) is dict and set(change) == {"control_id", "anchor", "axis", "value"}, "TECHNIQUE_CHANGE_FIELDS")
        identity, anchor = change["control_id"], change["anchor"]
        require(identity not in seen and identity in times and type(anchor) is dict
            and set(anchor) == {"kind", "part_id", "staff_id", "measure_index", "onset"}
            and anchor["kind"] == "musical_time" and anchor["part_id"] in parts and anchor["staff_id"] in staves
            and staves[anchor["staff_id"]]["part_id"] == anchor["part_id"] and anchor["measure_index"] in measures,
            "TECHNIQUE_CHANGE_SOURCE_OWNER")
        require(eligible_state(parts[anchor["part_id"]]["instrument_id"], change["axis"])
            and (change["axis"], change["value"]) in vocabulary
            and 0 <= _ratio(anchor["onset"]) < _ratio(measures[anchor["measure_index"]]["duration"]), "TECHNIQUE_INSTRUMENT_OR_TIME")
        carrier = times[identity]
        require(carrier["anchor"] == anchor and carrier["scope"] == "part" and carrier["kind"] == "expression"
            and carrier["text"] == vocabulary[(change["axis"], change["value"])] and carrier["metronome_bpm"] is None,
            "TECHNIQUE_PRINTED_TIME_CARRIER")
        key = anchor["part_id"], change["axis"]
        time = anchor["measure_index"], _ratio(anchor["onset"])
        require(key not in previous or time > previous[key], "TECHNIQUE_CONFLICTING_STATE_TIME")
        previous[key] = time
        ordering.append((*key, *time))
        seen.add(identity)
    require(ordering == sorted(ordering), "TECHNIQUE_STATE_ORDER")
    if modern:
        from score_data_generator.notation.instrument_techniques import validate_combined_states
        validate_combined_states([{**s['anchor'], 'axis':s['axis'], 'value':s['value']}
            for s in feature['states']])
        from .harmonics import validate_harmonics
        validate_harmonics(semantic)
        from .double_stops import validate as validate_double_stops
        validate_double_stops(semantic)
    require(len(feature["bowing_control_ids"]) == len(bow_ids) and set(feature["bowing_control_ids"]) == bow_ids,
        "TECHNIQUE_BOWING_CONTROL_MEMBERSHIP")
    _validate_bowing_controls(semantic, controls, bow_ids, feature)


def _validate_bowing_controls(semantic, controls, bow_ids, feature):
    parts = {p['part_id']: p for p in semantic['parts']}
    staves = {s['staff_id']: s for s in semantic['staves']}
    events = {e["event_id"]: e for e in semantic["events"]}
    bow_events = set()
    for identity in bow_ids:
        bow = controls[identity]
        require(len(bow["event_ids"]) == 1 and bow["event_ids"][0] in events and not bow["note_ids"], "BOWING_EVENT_MEMBERSHIP")
        event = events[bow["event_ids"][0]]
        require(event["event_id"] not in bow_events, "BOWING_CONFLICTING_DIRECTION")
        bow_events.add(event["event_id"])
        part = staves[event["semantic_staff_id"]]["part_id"]
        instrument = parts[part]["instrument_id"]
        if semantic.get("ensemble_context"):
            from score_data_generator.notation.ensemble_context import effective_instrument
            instrument = effective_instrument(semantic["ensemble_context"]["selection"], part,
                event["measure_index"], _ratio(event["onset"]))["instrument_id"]
        require(instrument in BOW_DIRECTION_INSTRUMENTS and event["notes"]
            and bow["staff_id"] == event["display_staff_id"] and bow["voice_id"] == event["voice_id"], "BOWING_STRING_INSTRUMENT_OWNER")
        require(bow["placement"] in {"above", "below"} and bow["strokes"] is None
            and bow["display_policy"] == "ordinary" and bow["performance_policy"] == "ordinary_metrical"
            and not bow.get("span"), "BOWING_DISPLAY_AND_PERFORMANCE_POLICY")
        require(active_technique_state(feature, part, "bowing_mode", event["measure_index"], _ratio(event["onset"]))[0] == "arco",
            "BOWING_DURING_PIZZICATO")


def active_technique_state(feature, part, axis, measure, onset):
    matches = [s for s in feature["states"] if s["anchor"]["part_id"] == part and s["axis"] == axis
        and (s["anchor"]["measure_index"], _ratio(s["anchor"]["onset"])) <= (measure, onset)]
    last = max(matches, key=lambda s: (s["anchor"]["measure_index"], _ratio(s["anchor"]["onset"])), default=None)
    return (last["value"], last["control_id"]) if last else (DEFAULTS[axis], None)


def technique_page_semantics(semantic, page_event_ids):
    feature = semantic["instrument_techniques"]
    events = {e["event_id"]: e for e in semantic["events"]}
    numbers = {events[i]["measure_index"] for i in page_event_ids}
    require(numbers, "TECHNIQUE_PAGE_EVENTS_REQUIRED")
    axes = {(s["anchor"]["part_id"], s["anchor"]["staff_id"], s["axis"]) for s in feature["states"]}
    controls = {c["control_id"]: c for c in semantic["notation_controls"]}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    for identity in feature["bowing_control_ids"]:
        staff = events[controls[identity]["event_ids"][0]]["semantic_staff_id"]
        axes.add((staves[staff]["part_id"], staff, "bowing_mode"))
    active = []
    for part, staff, axis in sorted(axes):
        value, origin = active_technique_state(feature, part, axis, min(numbers), 0)
        active.append({"part_id": part, "staff_id": staff, "axis": axis, "value": value,
            "source_change_control_id": origin})
    return {"policy_id": feature["policy_id"], "active_at_page_start": active,
        "change_control_ids": [s["control_id"] for s in feature["states"] if s["anchor"]["measure_index"] in numbers],
        "bowing_control_ids": [i for i in feature["bowing_control_ids"] if controls[i]["event_ids"][0] in page_event_ids],
        "performance": "NOT_COMPUTED_TECHNIQUE_SOUND"}


def validate_technique_links(semantic, visual, alignment, *, engraving=None):
    validate_technique_source(semantic)
    if "instrument_techniques" not in semantic:
        require("instrument_techniques" not in visual and "instrument_techniques" not in alignment, "UNDECLARED_TECHNIQUE_STATE")
        return
    expected = technique_page_semantics(semantic, alignment["event_ids"])
    require(visual.get("instrument_techniques") == alignment.get("instrument_techniques") == expected, "TECHNIQUE_ACTUAL_PAGE_STATE")
    times = {c["control_id"]: c for c in visual["time_controls"]}
    controls = {c["control_id"]: c for c in semantic["notation_controls"]}
    for identity in expected["change_control_ids"]:
        require(identity in times and times[identity]["fragments"] and all(f["geometry"]["kind"] != "NOT_COMPUTED"
            and f["shape_numbers"] for f in times[identity]["fragments"]), "TECHNIQUE_ACTUAL_TIME_INK")
    _bowing_links(semantic, visual, alignment, controls, expected["bowing_control_ids"])
    if semantic["instrument_techniques"]["policy_id"] == POLICY_V2:
        from .harmonics import validate_links
        validate_links(semantic, visual, alignment, engraving=engraving)


def validate_expression_bows(semantic, visual, alignment, by_shape, links):
    """Include the actual event glyphs for bows assigned by shared expressions.

    They belong to the instrument control, even on a page without technique
    state changes. Compare physical object membership, not just the control
    id, the notation request, or a fragment's reported class.
    """
    from score_data_generator.contracts.visual_ontology import GLYPHS, ontology_id
    from score_data_generator.notation.registry import control_spec

    directions = {way: control_spec('articulation', way).glyphs('above')[0]
                  for way in ('upbow', 'downbow')}
    classes = {GLYPHS[g] for g in directions.values()}
    actual = {n for n, obj in by_shape.items() if obj.get('class_key') in classes}
    bows = {c['control_id']: c for c in semantic.get('notation_controls', ())
            if c['kind'] == 'articulation' and c['value'] in directions}
    if not bows:
        require(not actual, 'EXPRESSION_UNREQUESTED_POINT_OBJECT')
        return
    page = set(alignment['event_ids'])
    expected = {i for i,c in bows.items() if c['event_ids'][0] in page}
    rows = _bowing_links(semantic, visual, alignment, bows, expected)
    claimed = set()
    events = {e['event_id']: e for e in semantic['events']}
    for identity, row in rows.items():
        c = bows[identity]
        event = events[c['event_ids'][0]]
        label = GLYPHS[directions[c['value']]]
        require(len(row['fragments']) == 1, 'BOW_POINT_FRAGMENT')
        part, = row['fragments']
        numbers = part['shape_numbers']
        require(len(numbers) == 1 and numbers[0] in actual and numbers[0] not in claimed,
                'BOW_POINT_MEMBERSHIP')
        number, = numbers
        claimed.add(number)
        obj = by_shape[number]
        link = links[obj['visual_id']]
        require(obj['class_key'] == label and obj.get('ontology_id') == ontology_id(label)
                and obj.get('owner_kind') == link.get('owner_kind') == 'event_anchored_notation_control'
                and identity in obj.get('relation_ids', ()) and obj['relation_ids'] == link.get('relation_ids')
                and obj.get('semantic_event_ids') == link.get('event_ids') == c['event_ids']
                and obj.get('tone_ids') == link.get('note_ids')
                and set(obj.get('tone_ids', ())) <= {n['note_id'] for n in event['notes']}
                and all(obj.get(k) == link.get(k) == event[k] for k in
                        ('semantic_staff_id','display_staff_id','voice_id'))
                and all(obj.get(k) == link.get(k) == part[k] for k in ('measure_id','page_id','system_id')),
                'BOW_POINT_OBJECT_OWNER')
    require(claimed == actual, 'EXPRESSION_UNREQUESTED_POINT_OBJECT')


def _bowing_links(semantic, visual, alignment, controls, expected):
    bow_ids = {identity for identity, c in controls.items()
               if c['kind'] == 'articulation' and c['value'] in ('upbow','downbow')}
    rows = _paired_rows({"coordinate_space": visual["coordinate_space"],
        "relations": [r for r in visual["relations"] if r["relation_id"] in bow_ids]},
        {"relations": [r for r in alignment["relations"] if r["relation_id"] in bow_ids]},
        "relations", "relation_id", expected)
    events = {e["event_id"]: e for e in semantic["events"]}
    measures = {m["number"]: m["measure_id"] for m in semantic["measures"]}
    fragments = set()
    for identity, row in rows.items():
        control = controls[identity]
        event = events[control["event_ids"][0]]
        require(all(row.get(k) == control[k] for k in ("kind", "value", "event_ids", "note_ids", "voice_id",
            "placement", "strokes", "display_policy", "performance_policy"))
            and row.get("semantic_staff_id") == event["semantic_staff_id"]
            and row.get("start_event_id") == row.get("end_event_id") == event["event_id"]
            and row.get("notation_feature_key") == "articulation:" + control["value"]
            and row.get("source_endpoint_validation") == row.get("actual_symbol_validation") == "PASSED",
            "TECHNIQUE_ACTUAL_BOWING_SOURCE_OWNER")
        glyph = {"downbow": "E610", "upbow": "E612"}[control["value"]]
        for fragment in _fragments(row, visual, fragments):
            require(fragment["source_svg_id"] == identity and fragment["measure_id"] == measures[event["measure_index"]]
                and all(fragment.get(k) == event[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")),
                "TECHNIQUE_ACTUAL_BOWING_FRAGMENT_OWNER")
            shapes = fragment.get("shape_numbers")
            require(fragment.get("observed_glyphs") == [glyph] and fragment["geometry"]["kind"] != "NOT_COMPUTED"
                and type(shapes) is list and bool(shapes) and all(type(n) is int and n >= 0 for n in shapes)
                and len(shapes) == len(set(shapes)), "TECHNIQUE_ACTUAL_BOWING_INK")
    return rows
