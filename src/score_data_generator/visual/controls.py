"""Actual Core-v2 notation controls, with strict glyph/value/source gates."""
from __future__ import annotations

from score_data_generator.notation.registry import control_spec, REGISTRY_VERSION
from .geometry import envelope_for_shapes
from .semantic_join import source_id, codepoint
from .ownership import projected_staff_fields


def control_fragments(index, graph, joined, owner, *, engraving=None):
    from score_data_generator.notation.ensemble_display import control_binding
    rows = []
    declared = {row["control_id"]: row for row in graph.get("notation_controls", ())}
    classes = {control_spec(row["kind"], row["value"]).native_class for row in declared.values()
        if row['kind'] != 'editorial'}
    relation_ids = {row["relation_id"] for row in graph["relations"]}
    relation_ids.update(row["repeat_id"]+"_count" for row in graph.get("navigation",{}).get("repeats",()) if row["times"]>2)
    relation_ids.update(c["control_id"] + "_label" for c in declared.values() if c.get("span") and c["span"].get("label"))
    for node in index.elements:
        if classes.intersection(node.get("class", "").split()) and not index.hidden[node]:
            if source_id(node) not in declared and source_id(node) not in relation_ids:
                raise ValueError("UNOWNED_ACTUAL_NOTATION_CONTROL")
    for control in declared.values():
        printed_binding = control_binding(graph, control)
        rendered = control if printed_binding is None else {**control,
            'control_id': printed_binding['carrier_id'], 'event_ids': printed_binding['event_ids'],
            'note_ids': printed_binding['note_ids'], 'staff_id': printed_binding['display_staff_id']}
        selected_finger = None
        if graph.get('fingering_plan') is not None and control['kind'] == 'fingering':
            from score_data_generator.notation.fingering_plan import control_selection
            selected_finger = control_selection(graph, control['control_id'],
                (engraving or {}).get('page_layout', {}).get('fingering'))
        printed = selected_finger is None or selected_finger['printed']
        represented = joined.get('represented_event_ids', set()) if (
            graph.get('measure_repeats', {}).get('policy', {}).get('policy_id') in {'previous-measure-repeat-v2', 'previous-measure-repeat-v3'}) else ()
        if control['event_ids'] and set(control['event_ids']) <= set(represented):
            if (control['kind'] != 'articulation' or control['value'] not in
                    {'accent', 'percussion_open', 'percussion_closed'}):
                raise ValueError('MEASURE_REPEAT_HIDDEN_CONTROL_CONFLICT')
            if index.source_instances(control['control_id']):
                raise ValueError('MEASURE_REPEAT_DUPLICATE_CONTROL_INK')
            continue
        spec = control_spec(control["kind"], control["value"])
        point = None
        if selected_finger is None and (graph.get("musical_notation") or {}).get("policy_id") == "common-pitched-notation-v1":
            from score_data_generator.notation.attachment import common_point
            if common_point(control, joined['events'][control['event_ids'][0]]):
                from .point_controls import expression_owner
                point = expression_owner(graph, control)
        carrier_id = (rendered['note_ids'][0] if (control['kind'], control['value']) == ('editorial', 'notehead_parentheses')
            else rendered['control_id'])
        nodes = [node for node in index.source_instances(carrier_id)
                 if (spec.native_class in node.get("class", "").split() or
                     'dir' in node.get('class', '').split() and node.get('data-type', '').startswith('tab-point-articulation-v1-'))
                 and not index.hidden[node]]
        if selected_finger is not None:
            carriers = [node for node in index.source_instances(control['control_id'])
                if spec.native_class in node.get('class', '').split()
                and not {'bounding-box', 'content-bounding-box'}.intersection(node.get('class', '').split())]
            if any(index.hidden[node] or index.in_defs[node] for node in carriers) or not printed and carriers:
                raise ValueError('FINGERING_HIDDEN_ACTUAL_CARRIER')
        fragments = []
        for ordinal, node in enumerate(nodes):
            shapes = index.descendant_shapes(node)
            if (control['kind'], control['value']) == ('editorial', 'notehead_parentheses'):
                shapes = tuple(s for s in shapes if codepoint(s.element) in {'E26A', 'E26B'}
                    and index.ancestor(s.element, 'accid') is None)
            if control["kind"].startswith("tremolo_"):
                shapes = tuple(shape for shape in shapes if index.ancestor(shape.element, "note") is None
                               and index.ancestor(shape.element, "chord") is None)
            if not shapes:
                raise ValueError("NOTATION_CONTROL_WITHOUT_ACTUAL_INK:" + control["control_id"])
            _validate(index, node, shapes, rendered, spec, graph=graph)
            shared = printed_binding is not None and len(printed_binding['source_control_ids']) > 1
            if shared and node.get('data-corresp') != ' '.join('#'+i for i in printed_binding['source_control_ids']):
                raise ValueError('ENSEMBLE_CONTROL_ALL_SOURCE_OWNERS')
            if control["kind"] in {"fingering", "glissando"} or control.get("span"):
                staff = next(s for s in graph["staves"] if s["staff_id"] == rendered["staff_id"])
                voice = next(v for v in graph["voices"] if v["voice_id"] == control["voice_id"])
                layer = printed_binding['layer_number'] if printed_binding else voice['number']
                if node.get("data-staff") != str(staff["number"]) or node.get("data-layer") != str(layer):
                    raise ValueError("ACTUAL_SPAN_STAFF_VOICE_MISMATCH" if control.get("span")
                        else "ACTUAL_PIANO_MARK_STAFF_VOICE_MISMATCH")
            first = joined["events"][control["event_ids"][0]]
            display_staff = printed_binding['display_staff_id'] if printed_binding else first['display_staff_id']
            fragments.append({"fragment_id": f"{owner(node)['page_id']}.{control['control_id']}.fragment_{ordinal:03d}",
                "fragment_index": ordinal, "source_svg_id": carrier_id, **owner(node),
                **({'source_relation_ids': printed_binding['source_control_ids']} if shared else {}),
                "semantic_staff_id": first["semantic_staff_id"], "display_staff_id": display_staff,
                **projected_staff_fields(graph, display_staff),
                "voice_id": first["voice_id"], "geometry": envelope_for_shapes(index, shapes),
                "shape_numbers": [shape.shape_number for shape in shapes],
                "observed_glyphs": [codepoint(shape.element) for shape in shapes if codepoint(shape.element)]})
            from score_data_generator.notation.tab_controls import actual_event
            tab_event = actual_event(index, node, graph, rendered)
            if tab_event is not None:
                fragments[-1]['tab_event_anchors'] = tab_event
            if control.get("span"):
                from .spans import component_rows
                fragments[-1]["span_components"] = component_rows(index, shapes, control)
            if point is not None:
                from .point_controls import actual_point_attachment
                fragments[-1].update(actual_point_attachment(index, node, graph, control, spec, point,
                    printed_binding=printed_binding))
            if control.get('occurrence') is not None:
                from score_data_generator.notation.occurrences import native_attributes
                fragments[-1]['occurrence_attributes'] = {key: node.get('data-' + key) for key in native_attributes(control)}
                fragments[-1]['occurrence_anchor_attributes'] = {key: node.get('data-' + key)
                    for key in ('startid', 'endid', 'plist', 'tstamp', 'corresp', 'staff', 'layer')}
                if control['kind'] == 'editorial':
                    parent = node if control['value'] == 'notehead_parentheses' else index.ancestor(node, 'note')
                    fragments[-1]['occurrence_members'] = [source_id(parent)]
                elif control['kind'] == 'articulation':
                    parent = index.ancestor(node, 'note')
                    if parent is None:
                        parent = index.ancestor(node, 'chord')
                    fragments[-1]['occurrence_members'] = [source_id(parent)]
                elif control['kind'].startswith('tremolo_'):
                    fragments[-1]['occurrence_members'] = [source_id(child) for child in node.iter()
                        if source_id(child) in control['event_ids']]
            if control["kind"] == "hairpin" and (graph.get("musical_notation") or {}).get("expression_plan") is not None:
                from score_data_generator.notation.score_display import staff_numbers, voice_bindings
                staff_number = staff_numbers(graph)[display_staff]
                layer = printed_binding['layer_number'] if printed_binding else voice_bindings(graph)[first['voice_id']]['layer_number']
                attributes = {key: node.get("data-" + key)
                    for key in ("form", "place", "staff", "layer", "startid", "endid")}
                if attributes != {"form": control["value"], "place": control["placement"],
                        "staff": str(staff_number), "layer": str(layer),
                        "startid": "#" + (tab_event['anchor_ids'][0] if tab_event else rendered["event_ids"][0]),
                        "endid": "#" + (tab_event['anchor_ids'][-1] if tab_event else rendered["event_ids"][-1])}:
                    raise ValueError("ACTUAL_EXPRESSION_HAIRPIN_ATTRIBUTES")
                fragments[-1]["actual_attributes"] = attributes
        touches = any(identity in joined["page_event_ids"] for identity in control["event_ids"])
        if not fragments and touches and printed:
            raise ValueError("MISSING_RENDERED_NOTATION_CONTROL:" + control["control_id"])
        if fragments or touches and selected_finger is not None:
            rows.append({"relation_id": control["control_id"], "kind": control["kind"],
                "notation_feature_key": spec.feature_key, "registry_version": REGISTRY_VERSION,
                "event_ids": control["event_ids"], "note_ids": control["note_ids"],
                "start_event_id": control["event_ids"][0], "end_event_id": control["event_ids"][-1],
                "value": control["value"], "placement": control["placement"], "strokes": control["strokes"],
                "performance_policy": control["performance_policy"], "display_policy": control.get("display_policy", "ordinary"),
                "semantic_staff_id": (joined["events"][control["event_ids"][0]]["semantic_staff_id"]
                    if (graph.get("view_projection") or {}).get("kind") == "compact_satb" else control["staff_id"]),
                "voice_id": control["voice_id"],
                "fragments": fragments, "source_endpoint_validation": "PASSED",
                "actual_symbol_validation": "PASSED" if printed else "SOURCE_ONLY_NOT_PRINTED"})
            if selected_finger is not None:
                rows[-1].update(fingering_plan_control=selected_finger,
                    status='PRINTED' if printed else 'SOURCE_ONLY_NOT_PRINTED')
            if point is not None:
                rows[-1]["expression_owner"] = point
            if control.get('occurrence') is not None:
                rows[-1]['occurrence'] = control['occurrence']
            if not control.get("span") and not control.get('occurrence') and (control["kind"] in {"fingering", "glissando"} or (control["kind"], control["value"]) == ("arpeggio", "down")):
                first = joined["events"][control["event_ids"][0]]
                staff = next(s for s in graph["staves"] if s["staff_id"] == first["semantic_staff_id"])
                rows[-1]["piano_mark_owner"] = {"part_id": staff["part_id"],
                    **{key: first[key] for key in ("semantic_staff_id", "display_staff_id", "voice_id")},
                    "note_ids": list(control["note_ids"]), "event_ids": list(control["event_ids"]),
                    "hand": (selected_finger['hand'] if selected_finger is not None else
                        "right" if control["display_policy"] == "piano_right_hand_v1" else "left")
                        if control["kind"] == "fingering" else None}
                if control["kind"] == "arpeggio":
                    rows[-1].update(actual_direction=control["value"], actual_arrow=True)
    for group in graph.get("grace_groups", ()):
        nodes = [node for node in index.source_instances(group["group_id"])
            if 'graceGrp' in node.get('class', '').split() and not index.hidden[node]
            and not {'bounding-box', 'content-bounding-box'}.intersection(node.get('class', '').split())]
        if not nodes and group["anchor_event_id"] in joined["page_event_ids"]:
            raise ValueError("MISSING_RENDERED_GRACE_GROUP")
        fragments = []
        for ordinal, node in enumerate(nodes):
            members = [source_id(child) for child in node.iter() if child.get("class") == "note"]
            if members != [note["note_id"] for note in group["notes"]]:
                raise ValueError("ACTUAL_GRACE_ORDER_MISMATCH")
            if node.get("data-attach") != ('pre' if group['placement'] == 'after' else 'post') or node.get("data-grace") != ("unacc" if group["slashed"] else "acc"):
                raise ValueError("ACTUAL_GRACE_ATTACHMENT_MISMATCH")
            explicit = group['group_id'].startswith('occurrence_')
            if explicit and (node.get('data-type') != 'explicit-grace-' + group['placement']
                    or node.get('data-corresp') != '#' + group['anchor_event_id']):
                raise ValueError('ACTUAL_GRACE_EXPLICIT_ATTACHMENT')
            fragments.append({"fragment_id": f"{owner(node)['page_id']}.{group['group_id']}.fragment_{ordinal:03d}",
                "fragment_index": ordinal, "source_svg_id": group["group_id"], **owner(node),
                "geometry": envelope_for_shapes(index, index.descendant_shapes(node)),
                "shape_numbers": [shape.shape_number for shape in index.descendant_shapes(node)],
                **({'grace_attachment': {key: node.get('data-' + key) for key in ('attach', 'grace', 'type', 'corresp')},
                    'grace_members': members} if explicit else {})})
        if fragments:
            rows.append({"relation_id": group["group_id"], "kind": "grace_group",
                "notation_feature_key": 'grace:' + group['placement'], "registry_version": REGISTRY_VERSION,
                "event_ids": [group["anchor_event_id"]], "note_ids": [note["note_id"] for note in group["notes"]],
                "start_event_id": group["anchor_event_id"], "end_event_id": group["anchor_event_id"],
                "value": "slashed" if group["slashed"] else "unslashed", "performance_policy": group["performance_policy"],
                "fragments": fragments, "source_endpoint_validation": "PASSED", "actual_symbol_validation": "PASSED"})
    return rows


def _validate(index, node, shapes, control, spec, *, graph=None):
    from score_data_generator.notation.tab_controls import actual as tab_actual
    tab_point = tab_actual(index, node, graph, control) if graph is not None else None
    if control.get("span"):
        from .spans import validate_span_ink
        validate_span_ink(index, node, shapes, control)
        return
    identity = control["control_id"]
    if spec.geometry_role == "directional_gesture":
        from score_data_generator.geometry.directional_gesture import validate_native
        validate_native(index,node,shapes,control)
    from score_data_generator.notation.tab_controls import event_binding
    tab_event = event_binding(graph, control)
    anchors = tab_event['anchor_ids'] if tab_event else control["note_ids"] or control["event_ids"]
    if control['kind'] == 'editorial':
        parent = node if control['value'] == 'notehead_parentheses' else index.ancestor(node, 'note')
        if source_id(parent) != anchors[0]:
            raise ValueError('ACTUAL_EDITORIAL_LEAF_OWNER')
    elif control["kind"] == "articulation":
        if tab_point is None:
            note, chord = index.ancestor(node, "note"), index.ancestor(node, "chord")
            parent = note if note is not None else chord
            if (source_id(parent) != anchors[0] or control["note_ids"]
                    and (chord is None or source_id(chord) != control["event_ids"][0])):
                raise ValueError("ACTUAL_ARTICULATION_ANCHOR_MISMATCH")
    elif control["kind"].startswith("tremolo_"):
        members = [source_id(child) for child in node.iter()
                   if source_id(child) in control["event_ids"]]
        if members != control["event_ids"]:
            raise ValueError("ACTUAL_TREMOLO_MEMBERSHIP_MISMATCH")
        if control["kind"] == "tremolo_pair":
            if node.get("data-beams") != str(control["strokes"]) or len(shapes) != control["strokes"]:
                raise ValueError("ACTUAL_TREMOLO_STROKE_COUNT_MISMATCH")
    else:
        boundary = (control.get('occurrence') or {}).get('attachment') == 'boundary'
        if boundary and (node.get('data-corresp') != '#' + control['event_ids'][0] or not node.get('data-tstamp')):
            raise ValueError('ACTUAL_OCCURRENCE_BOUNDARY_ANCHOR')
        if not boundary and node.get("data-startid") != "#" + anchors[0]:
            raise ValueError("ACTUAL_CONTROL_START_ANCHOR_MISMATCH:" + identity)
        if len(control["event_ids"]) > 1 and control['kind'] != 'arpeggio' and node.get("data-endid") != "#" + anchors[-1]:
            raise ValueError("ACTUAL_CONTROL_END_ANCHOR_MISMATCH:" + identity)
        if control["kind"] == "arpeggio" and node.get("data-plist", "").split() != ["#" + value for value in control["note_ids"]]:
            raise ValueError("ACTUAL_ARPEGGIO_CHORD_MEMBERSHIP_MISMATCH")
    actual = tuple(codepoint(shape.element) for shape in shapes if codepoint(shape.element))
    expected = spec.glyphs(control["placement"], control.get("strokes"))
    if control.get('occurrence') is not None:
        from score_data_generator.notation.occurrences import required_glyphs
        expected = tuple(required_glyphs(control))
    if spec.geometry_role == "text":
        text=[n.get("data-text") for n in node.iter() if "omr-text-outline" in n.get("class","").split()]
        from score_data_generator.notation.occurrences import text as control_text
        if text != [control_text(control)]:
            raise ValueError("ACTUAL_CONTROL_TEXT_MISMATCH:" + identity)
    if spec.geometry_role == "repeated_glyph":
        if not actual or actual.count(expected[0]) < 1 or len(expected) > 1 and actual.count(expected[1]) != 1 or set(actual) != set(expected):
            raise ValueError("ACTUAL_ARPEGGIO_GLYPH_MISMATCH")
    elif (sorted(actual) != sorted(expected) if control.get('occurrence') else actual != expected):
        raise ValueError(f"ACTUAL_CONTROL_GLYPH_MISMATCH:{identity}:{actual}:{expected}")
    if spec.geometry_role == 'bracket':
        if not shapes or any(codepoint(shape.element) for shape in shapes):
            raise ValueError('ACTUAL_NONARPEGGIATION_BRACKET_REQUIRED')
        xs = [p[0] for shape in shapes for p in (shape.points or ())]
        ys = [p[1] for shape in shapes for p in (shape.points or ())]
        if not xs or max(xs) <= min(xs) or not ys or max(ys) <= min(ys):
            raise ValueError('ACTUAL_NONARPEGGIATION_BRACKET_EXTENT')
    if control.get('occurrence') is not None:
        from score_data_generator.notation.occurrences import native_attributes
        mismatched = [key for key, value in native_attributes(control).items() if node.get('data-' + key) != value]
        if mismatched:
            raise ValueError('ACTUAL_OCCURRENCE_FORM:' + control['control_id'] + ':' + ','.join(mismatched))
    for key, value in spec.mei_attributes:
        required = {"artic", "form", "dir", "lform"}
        if (control["kind"], control["value"]) == ("arpeggio", "down"):
            required.update({"order", "arrow"})
        if key in required and not (tab_point is not None and key == 'artic') and node.get("data-" + key) != value:
            raise ValueError("ACTUAL_CONTROL_FORM_MISMATCH:" + identity)
    if control["kind"] == "glissando":
        if not shapes or any(s.element.tag.rsplit("}", 1)[-1] != "path" or len(s.points or ()) < 2 for s in shapes):
            raise ValueError("ACTUAL_GLISSANDO_LINE_MISSING")
        if any(max(p[0] for p in s.points) <= min(p[0] for p in s.points) for s in shapes):
            raise ValueError("ACTUAL_GLISSANDO_LINE_WITHOUT_POSITIVE_EXTENT")
    if control["kind"] in {"articulation", "fermata", "breath", "ornament", "dynamic", "pedal", "tempo", "rehearsal", "technique", "fingering"}:
        if node.get("data-place") != control["placement"]:
            raise ValueError("ACTUAL_CONTROL_PLACEMENT_MISMATCH:" + identity)
