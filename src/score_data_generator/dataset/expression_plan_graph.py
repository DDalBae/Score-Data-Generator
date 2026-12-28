"""Portable joins for selected expression occurrences and native wedge fragments."""
from math import isfinite
from fractions import Fraction

from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT, resolve_plan
from score_data_generator.notation.registry import REGISTRY_VERSION
from .contract import require
from .grouped_graph import _fragments, _index, _paired_rows, _ratio


def selected_plan(semantic):
    return (semantic.get("musical_notation") or {}).get("expression_plan")


def require_response_dynamic(events, controls, incoming_notes, voice, measure, onset, value=None):
    """Join a visible dynamic to the performed answer, including partial tie attacks."""
    answers = [e for e in events if e['voice_id'] == voice and e['measure_index'] == measure
        and _ratio(e['onset']) == onset and any(n['note_id'] not in incoming_notes for n in e['notes'])]
    require(len(answers) == 1, 'RESPONSE_EXPRESSION_FRESH_ATTACK')
    attack = answers[0]
    marks = [c for c in controls if c['kind'] == 'dynamic' and (value is None or c['value'] == value)
        and c['voice_id'] == voice and c['staff_id'] == attack['display_staff_id']
        and c['event_ids'] == [attack['event_id']] and c['display_policy'] == 'ordinary']
    require(len(marks) == 1, 'RESPONSE_EXPRESSION_DYNAMIC_OWNER')
    return marks[0]['control_id']


def _check_procedural_entry(semantic, plan, resolved):
    """Verify the exact new attack of each winning motif-entry dynamic.

    Other parts' controls have already been filtered by resolve_plan. A
    surviving control must belong to the selected player, even if a different
    player has a dynamic at precisely the same time.
    """
    if plan['policy_id'] != RESOURCE_CONTEXT:
        return
    from score_data_generator.notation.expression_trajectory import entry_subject
    strategy = semantic['composition_strategy']
    points = {r['occurrence_id']: r for r in resolved if r['target'].startswith('dynamic:')}
    incoming = {n for r in semantic['relations'] if r['kind'] == 'tie' for n in r['note_ids'][1:]}
    visible = {v['voice_id'] for v in semantic['voices']}
    sections = {s['section_id']: s for s in strategy['sections']}
    placements = {p['placement_id']: p['voice_id'] for p in strategy['placements']}
    for exchange in strategy['interactions']:
        ident = exchange['section_id']
        point = points.get(ident + '_entry')
        if point is None:
            continue
        role = entry_subject(strategy, sections[ident], exchange, plan['policy_id'])
        placement = exchange[role + '_placement_id']
        voice = placements[placement]
        if role == 'response':
            require(voice == exchange['response_voice_id'], 'RESPONSE_EXPRESSION_PART_OWNER')
        if role == 'call':
            require(voice == exchange['leader_voice_id'], 'RESPONSE_EXPRESSION_PART_OWNER')
        require(voice in visible, 'RESPONSE_EXPRESSION_PART_OWNER')
        slots = [s for s in strategy['rhythm_slots'] if s.get('placement_id') == placement and not s['rest']]
        require(slots and all(s['voice_id'] == voice for s in slots), 'RESPONSE_EXPRESSION_PLACEMENT')
        first = min(slots, key=lambda s: (s['measure_index'], _ratio(s['onset'])))
        control_id = require_response_dynamic(
            semantic['events'], semantic['notation_controls'], incoming,
            voice, first['measure_index'], _ratio(first['onset']), point['target'].split(':', 1)[1])
        require(control_id == point['control']['control_id'], 'RESPONSE_EXPRESSION_DYNAMIC_OWNER')


def _check_release(semantic, control, *, ensemble=False):
    """Count actual sounding events rather than trusting the planned gap."""
    cursor = 0
    starts = {}
    for measure in semantic['measures']:
        starts[measure['number']] = cursor
        cursor += _ratio(measure['duration'])
    part_by_staff = {s['staff_id']: s['part_id'] for s in semantic['staves']}
    anchor = next(e for e in semantic['events'] if [e['event_id']] == control['event_ids'])
    release = starts[anchor['measure_index']] + _ratio(anchor['onset']) + _ratio(anchor['duration'])
    if ensemble:
        # The independent score check sees all parts and all held leaves.
        # Even a different part sounding into the gap invalidates a pause.
        stop = min(cursor, release + Fraction(1,16))
        require(_ratio(anchor['duration']) >= Fraction(1,8) and release <= cursor
                and not any(e['notes'] and
                            (at := starts[e['measure_index']] + _ratio(e['onset'])) < stop
                            and at + _ratio(e['duration']) > release for e in semantic['events']),
                'PHRASE_PAUSE_INTERSECTION')
        return
    owner = part_by_staff[anchor['semantic_staff_id']]
    require(release < cursor and not any(
        e['notes'] and part_by_staff[e['semantic_staff_id']] == owner
        and (start := starts[e['measure_index']] + _ratio(e['onset'])) <= release < start + _ratio(e['duration'])
        for e in semantic['events']), 'PHRASE_BREATH_PERFORMED_SILENCE')


def _hairpins(semantic):
    plan = selected_plan(semantic)
    return {} if plan is None else {row["control"]["control_id"]: row
        for row in _expression_rows(semantic, plan) if row["control"]["kind"] == "hairpin"}


def _validate_resource_rolls(source, rows):
    """Check selected rolls against the actual attack, tie, staff and voice owners."""
    selected = [row['control'] for row in rows if row['target'] == 'tremolo_single:measured']
    if not selected:
        return
    tied = {n for r in source['relations'] if r['kind'] == 'tie' for n in r['note_ids']}
    events = {e['event_id']: e for e in source['events']}
    staff_parts = {s['staff_id']: s['part_id'] for s in source['staves']}
    parts = {p['part_id']: p['instrument_id'] for p in source['parts']}
    from score_data_generator.notation.ensemble_context import effective_instrument
    for control in selected:
        require(len(control['event_ids']) == 1 and control['event_ids'][0] in events,
            'MALLET_ROLL_ATTACK_REQUIRED')
        event = events[control['event_ids'][0]]
        pid = staff_parts[event['semantic_staff_id']]
        instrument = (effective_instrument(source['ensemble_context']['selection'], pid, event['measure_index'],
            _ratio(event['onset']))['instrument_id'] if source.get('ensemble_context') else parts[pid])
        require(instrument == 'marimba' and control['staff_id'] == event['display_staff_id']
            and control['voice_id'] == event['voice_id'] and event['notes']
            and not any(n['note_id'] in tied or n.get('sound_kind', 'pitched') != 'pitched' for n in event['notes'])
            and not event.get('tuplet_group_id') and not event.get('beam_group_id')
            and _ratio(event['duration']) >= Fraction(1, 4) and control['strokes'] == 2,
            'MALLET_ROLL_ATTACK_REQUIRED')


def _expression_rows(semantic, plan, **context):
    rows = resolve_plan(semantic, plan, **context)
    if plan is not None and plan.get("policy_id") == RESOURCE_CONTEXT:
        _validate_resource_rolls(semantic, rows)
    occurrence_plan = (semantic.get('musical_notation') or {}).get('occurrence_plan')
    if occurrence_plan is None:
        return rows
    from score_data_generator.notation.occurrences import resolve
    events = {event['event_id']: event for event in semantic['events']}
    staves = {staff['staff_id']: staff for staff in semantic['staves']}
    for control in resolve(semantic, occurrence_plan):
        if control['kind'] != 'hairpin':
            continue
        first = events[control['event_ids'][0]]
        rows.append(dict(control=control, occurrence_id=control['occurrence']['occurrence_id'],
            target='hairpin:' + control['value'], owner=dict(
                part_id=staves[first['semantic_staff_id']]['part_id'],
                semantic_staff_id=first['semantic_staff_id'], display_staff_id=first['display_staff_id'],
                voice_id=first['voice_id'], event_ids=control['event_ids'])))
    return rows


def _wedge(objects, form):
    """Inspect actual straight primitive vertices, including clipped wedges.

    A continuation may have two open ends. Its two arms must still widen
    (cres) or narrow (dim) left to right; a stored form flag is insufficient.
    """
    require(1 <= len(objects) <= 2, "EXPRESSION_HAIRPIN_ARM_PRIMITIVES")
    vertices = []
    for obj in objects:
        geometry = obj.get("geometry", {})
        points = geometry.get("points")
        require(geometry.get("kind") == "polyline" and geometry.get("frame") == "CLEAN_PX"
            and geometry.get("scope") == "actual_linear_geometry"
            and type(points) is list and len(points) >= 2
            and all(type(p) is list and len(p) == 2
                and all(type(v) in (int, float) and isfinite(v) for v in p) for p in points),
            "EXPRESSION_HAIRPIN_ACTUAL_LINEAR_INK")
        vertices.extend(points)
    left, right = min(p[0] for p in vertices), max(p[0] for p in vertices)
    require(right > left and all(p[0] in {left, right} for p in vertices),
        "EXPRESSION_HAIRPIN_HORIZONTAL_EXTENT")
    ends = [sorted({p[1] for p in vertices if p[0] == x}) for x in (left, right)]
    require(all(1 <= len(values) <= 2 for values in ends) and max(map(len, ends)) == 2,
        "EXPRESSION_HAIRPIN_TWO_ARMS")
    gaps = [values[-1] - values[0] for values in ends]
    require(gaps[0] < gaps[1] if form == "cres" else gaps[0] > gaps[1],
        "EXPRESSION_HAIRPIN_ACTUAL_WEDGE_FORM")


def validate_hairpin_links(semantic, visual, alignment, *, engraving=None):
    if selected_plan(semantic) is None:
        return
    declared = _hairpins(semantic)
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    if local is not None:
        events = {e['event_id']:e for e in semantic['events']}
        declared = {i:r for i,r in declared.items() if any(
            events[r['control']['event_ids'][0]]['measure_index'] <= n <=
            events[r['control']['event_ids'][-1]]['measure_index'] for n in local)}
    actual = [row for row in visual["relations"] if row.get("kind") == "hairpin"]
    aligned = [row for row in alignment["relations"] if row.get("kind") == "hairpin"]
    rows = _paired_rows({"relations": actual, "coordinate_space": visual["coordinate_space"]},
        {"relations": aligned}, "relations", "relation_id", declared)
    objects = _index(visual["objects"], "visual_id", "EXPRESSION_HAIRPIN_OBJECT_IDS")
    links = _index(alignment["links"], "visual_id", "EXPRESSION_HAIRPIN_LINK_IDS")
    require(objects.keys() == links.keys(), "EXPRESSION_HAIRPIN_OBJECT_LINKS")
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    numbers, layers = staff_numbers(semantic), voice_bindings(semantic)
    claimed, seen = {}, set()
    for identity, row in rows.items():
        control, owner = declared[identity]["control"], declared[identity]["owner"]
        from .ensemble_display import control_expectation
        printed = control_expectation(semantic, control)
        carrier_id = printed['carrier_id'] if printed else identity
        fragment_owner = {**owner, **({'display_staff_id': printed['display_staff_id']} if printed else {})}
        object_owner = printed['owner'] if printed else owner
        require(all(row.get(key) == control.get(key) for key in
            ("kind", "value", "event_ids", "note_ids", "voice_id", "placement", "strokes", "performance_policy", "display_policy"))
            and row.get("semantic_staff_id") == owner["semantic_staff_id"]
            and row.get("start_event_id") == control["event_ids"][0]
            and row.get("end_event_id") == control["event_ids"][-1]
            and row.get("notation_feature_key") == "hairpin:" + control["value"]
            and row.get("registry_version") == REGISTRY_VERSION
            and row.get("source_endpoint_validation") == row.get("actual_symbol_validation") == "PASSED",
            "EXPRESSION_HAIRPIN_SOURCE_OWNER")
        fragments = _fragments(row, visual, seen)
        require(1 <= len(fragments) <= (8 if local is not None else 2), "EXPRESSION_HAIRPIN_FRAGMENT_COUNT")
        row_shapes = []
        for ordinal, fragment in enumerate(fragments):
            require(fragment.get("fragment_index") == ordinal and fragment["source_svg_id"] == carrier_id
                and all(fragment.get(key) == fragment_owner[key] for key in
                    ("semantic_staff_id", "display_staff_id", "voice_id")), "EXPRESSION_HAIRPIN_FRAGMENT_OWNER")
            from score_data_generator.notation.tab_controls import event_binding
            tab_event = event_binding(semantic, control)
            expected_attributes = {"form": control["value"], "place": control["placement"],
                "staff": str(numbers[fragment_owner["display_staff_id"]]),
                "layer": str(printed['layer_number'] if printed else layers[owner["voice_id"]]["layer_number"]),
                "startid": "#" + (tab_event['anchor_ids'][0] if tab_event else printed['event_ids'][0] if printed else control["event_ids"][0]),
                "endid": "#" + (tab_event['anchor_ids'][-1] if tab_event else printed['event_ids'][-1] if printed else control["event_ids"][-1])}
            require(fragment.get("actual_attributes") == expected_attributes
                and fragment.get("observed_glyphs") == [], "EXPRESSION_HAIRPIN_ACTUAL_ATTRIBUTES")
            shapes = fragment.get("shape_numbers")
            require(type(shapes) is list and shapes and all(type(n) is int and n > 0 for n in shapes)
                and len(set(shapes)) == len(shapes) and all(n not in claimed or claimed[n] == carrier_id for n in shapes),
                "EXPRESSION_HAIRPIN_SHAPE_MEMBERSHIP")
            owned = [obj for obj in objects.values() if obj.get("source_shape_number") in shapes]
            require([obj.get("source_shape_number") for obj in owned] == shapes,
                "EXPRESSION_HAIRPIN_SHAPE_MEMBERSHIP")
            for obj in owned:
                link = links[obj["visual_id"]]
                require(obj.get("class_key") == "hairpin" and obj.get("ontology_id") == "omr.visual.v1/hairpin"
                    and obj.get("relation_ids") == link.get("relation_ids") == (printed['source_control_ids'] if printed else [identity])
                    and obj.get("source_svg_id") == link.get("source_svg_id") == carrier_id
                    and obj.get("owner_kind") == link.get("owner_kind") == "event_anchored_notation_control"
                    and obj.get("semantic_event_ids") == link.get("event_ids") == (printed['semantic_event_ids'] if printed else sorted(control["event_ids"]))
                    and obj.get("tone_ids") == link.get("note_ids") == []
                    and all(obj.get(key) == link.get(key) == object_owner[key] for key in
                        ("semantic_staff_id", "display_staff_id", "voice_id"))
                    and all(obj.get(key) == link.get(key) == fragment.get(key) for key in
                        ("page_id", "page_no", "system_id", "engraving_system_id", "native_system_number")),
                    "EXPRESSION_HAIRPIN_PRIMITIVE_OWNER")
            if visual["coordinate_space"] == "CLEAN_PX":
                _wedge(owned, control["value"])
                boxes = [obj["geometry"]["bbox_xyxy"] for obj in owned]
                envelope = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                    max(b[2] for b in boxes), max(b[3] for b in boxes)]
                require(fragment["geometry"].get("bbox_xyxy") == envelope,
                    "EXPRESSION_HAIRPIN_FRAGMENT_ENVELOPE")
            claimed.update((n, carrier_id) for n in shapes)
            row_shapes.extend(shapes)
        require([obj["source_shape_number"] for obj in objects.values()
            if identity in obj.get("relation_ids", [])] == row_shapes,
            "EXPRESSION_HAIRPIN_UNCLAIMED_SOURCE_PRIMITIVE")
    require({obj["source_shape_number"] for obj in objects.values() if obj.get("class_key") == "hairpin"}
        == set(claimed), "EXPRESSION_UNREQUESTED_HAIRPIN_OBJECT")


def validate_expression_document(semantic, visual, alignment, document, engraving):
    plan = selected_plan(semantic)
    if plan is None:
        return
    require(type(engraving) is dict and type(engraving.get("systems")) is list,
        "EXPRESSION_PLAN_ENGRAVING_REQUIRED")
    systems = engraving["systems"]
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    resolved = _expression_rows(semantic, plan, systems=systems, document_context=local is not None)
    _check_procedural_entry(semantic, plan, resolved)
    events = {event["event_id"]: event for event in semantic["events"]}
    declared = {row["control"]["control_id"]: row for row in resolved if row["control"]["kind"] == "hairpin"}
    chains = _index([row for row in document.get("chains", []) if row.get("kind") == "hairpin"],
        "relation_id", "EXPRESSION_DOCUMENT_CHAIN_IDS")
    require(chains.keys() == declared.keys(), "EXPRESSION_DOCUMENT_CHAIN_MEMBERSHIP")
    # Alignment retains the clean carrier geometry for capture children.
    carriers = {row["relation_id"]: row for row in alignment["relations"]}
    for occurrence in resolved:
        control = occurrence["control"]
        if plan['policy_id'] == RESOURCE_CONTEXT and occurrence['target'] == 'breath:comma':
            _check_release(semantic, control)
        if (plan['policy_id'] == RESOURCE_CONTEXT and occurrence['target'] == 'fermata:normal'
                and semantic['composition_strategy']['selection'].get('development_scope') == 'independent'):
            _check_release(semantic, control, ensemble=True)
        if control["kind"] == "hairpin":
            continue
        number = events[control["event_ids"][0]]["measure_index"]
        if local is not None and number not in local:
            require(control['control_id'] not in carriers, 'EXPRESSION_POINT_OTHER_PAGE')
            continue
        expected = [s for s in systems if number in s["measure_numbers"]]
        require(len(expected) == 1 and control["control_id"] in carriers,
            "EXPRESSION_POINT_ACTUAL_SYSTEM")
        fragments = carriers[control["control_id"]]["fragments"]
        require(len(fragments) == 1, "EXPRESSION_POINT_ACTUAL_SYSTEM")
        from score_data_generator.notation.ensemble_display import control_binding
        binding = control_binding(semantic, control)
        owner = {**occurrence['owner'], **({'display_staff_id': binding['display_staff_id']} if binding else {})}
        _printed_system(fragments[0], expected[0], systems, visual, owner)
    for identity, occurrence in declared.items():
        control, owner = occurrence["control"], occurrence["owner"]
        from score_data_generator.notation.ensemble_display import control_binding
        binding = control_binding(semantic, control)
        if binding:
            owner = {**owner, 'display_staff_id': binding['display_staff_id']}
        first, last = (events[e] for e in control["event_ids"])
        expected = [s for s in systems if any(first["measure_index"] <= n <= last["measure_index"]
            for n in s["measure_numbers"])]
        chain = chains[identity]
        carrier = carriers.get(identity)
        fragments = chain.get("fragments")
        require(chain.get("kind") == "hairpin" and chain.get("native_convention") == "native_wedge_fragments"
            and chain.get("start_measure") == first["measure_index"] and chain.get("end_measure") == last["measure_index"]
            and chain.get("start_event_id") == first["event_id"] and chain.get("end_event_id") == last["event_id"]
            and chain.get("semantic_staff_id") == owner["semantic_staff_id"] and chain.get("voice_id") == owner["voice_id"]
            and chain.get("status") == "PASSED" and type(fragments) is list
            and len(fragments) == len(expected)
            and chain.get("expected_printed_system_ids") == [s["system_id"] for s in expected]
            and chain.get("ordered_fragment_ids") == [f["fragment_id"] for f in fragments],
            "EXPRESSION_DOCUMENT_SOURCE_SYSTEMS")
        page_fragments = [f for f in fragments if f['page_no'] == visual['page_no']]
        actual_fragments = carrier['fragments'] if carrier is not None else []
        require(len(actual_fragments) == len(page_fragments), 'EXPRESSION_DOCUMENT_PAGE_MEMBERSHIP')
        for fragment, actual in zip(page_fragments, actual_fragments, strict=True):
            require(all(fragment.get(key) == value for key,value in actual.items()), 'EXPRESSION_DOCUMENT_ACTUAL_FRAGMENT')
        for fragment, system in zip(fragments, expected, strict=True):
            start = first["measure_index"] in system["measure_numbers"]
            end = last["measure_index"] in system["measure_numbers"]
            require(fragment.get("engraving_system_id") == system["system_id"]
                and fragment.get("page_no") == system["page_number"]
                and fragment.get("boundary_role") == ("SINGLE" if start and end else "START" if start else "END" if end else "CONTINUE")
                and fragment.get("semantic_start_present") is start and fragment.get("semantic_end_present") is end
                and fragment.get("visual_start_boundary") == ("semantic_anchor" if start else "clipped_printed_system_boundary")
                and fragment.get("visual_end_boundary") == ("semantic_anchor" if end else "clipped_printed_system_boundary")
                and fragment.get("part_id") is None and fragment.get("display_staff_id") == owner["display_staff_id"],
                "EXPRESSION_DOCUMENT_FRAGMENT_CONTINUITY")
            if fragment['page_no'] == visual['page_no']:
                _printed_system(fragment, system, systems, visual, owner)


def _printed_system(fragment, system, systems, visual, owner):
    page_systems = [s for s in systems if s["page_number"] == system["page_number"]]
    ordinal = page_systems.index(system) + 1
    require(fragment.get("engraving_system_id") == system["system_id"]
        and fragment.get("page_no") == system["page_number"]
        and fragment.get("native_system_number") == ordinal
        and fragment.get("system_id") == fragment["page_id"] + f".system_{ordinal:03d}",
        "EXPRESSION_ACTUAL_SYSTEM_OWNER")
    printed = [obj for obj in visual["objects"] if obj.get("class_key") == "staff_line"
        and obj.get("system_id") == fragment["system_id"]
        and obj.get("display_staff_id") == owner["display_staff_id"]]
    require(len(printed) >= 5 and all(obj.get("engraving_system_id") == system["system_id"]
        and obj.get("page_no") == system["page_number"] and obj.get("native_system_number") == ordinal
        for obj in printed), "EXPRESSION_DOCUMENT_ACTUAL_STAFF_SYSTEM")


def observation(semantic, visual):
    rows = resolve_plan(semantic, selected_plan(semantic))
    counts = {kind: sum(row["control"]["kind"] == kind for row in rows)
        for kind in ("dynamic", "articulation", "hairpin")}
    return {"status": "ACTUAL_EXPRESSION_OCCURRENCES_AND_FRAGMENTS_VERIFIED",
        "occurrence_ids": [row["occurrence_id"] for row in rows], "control_counts": counts,
        "hairpin_fragment_count": sum(len(row["fragments"]) for row in visual["relations"]
            if row.get("kind") == "hairpin")}
