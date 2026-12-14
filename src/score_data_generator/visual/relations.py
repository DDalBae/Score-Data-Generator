"""One semantic relation can own many actual page/system fragments."""

from __future__ import annotations
from score_data_generator.contracts.score_schema import score_profile
from .geometry import envelope_for_shapes
from .semantic_join import source_id, codepoint
from score_data_generator.notation.registry import control_spec
from .beams import validate_beam_geometry

NATIVE_KINDS = {"beam": "beam", "tuplet": "tuplet", "tie": "tie", "slur": "slur",
                "hairpin": "hairpin", "ottava": "octave", "dynamic": "dynam"}


def relation_fragments(index, graph: dict, joined: dict, owner, *, score=None, engraving=None) -> list[dict]:
    rows = []
    from score_data_generator.notation.tab_tie_placement import native_hints as tab_tie_hints
    from score_data_generator.notation.tab_tie_placement import contour_selection
    tie_hints = tab_tie_hints(graph, engraving)
    tie_contours = contour_selection(graph, engraving) is not None
    expanded = score_profile(graph) in {"notated", "vocal"}
    slur_hints = {}
    if expanded:
        from score_data_generator.core.score import Score
        from score_data_generator.mei.readability_hints import derive_readability_hints
        typed_score = score if score is not None else Score.from_mapping(graph)
        from score_data_generator.notation.slur_placement import merge_readability_hints
        hints = merge_readability_hints(typed_score, engraving, derive_readability_hints(typed_score))
        slur_hints = {row["relation_id"]: row for row in hints["slur_overrides"]}
    declared = {row["relation_id"]: row for row in graph["relations"]}
    extra_ids = {row["control_id"] for row in graph.get("notation_controls", ())}
    native_tokens = set(NATIVE_KINDS.values())
    for element in index.elements:
        if native_tokens.intersection(element.get("class", "").split()) and not index.hidden[element]:
            identity = source_id(element)
            if joined.get('cue_join') is not None and identity in joined['cue_join']['relations']:
                continue
            if joined.get('ossia_join') is not None and identity in joined['ossia_join']['relations']:
                continue
            if identity not in declared and identity not in extra_ids:
                raise ValueError(f"UNOWNED_RENDERED_RELATION:{identity}")
    for relation in graph["relations"]:
        if relation['relation_id'] in joined.get('sustain_plan', {}).get('represented_relation_ids', ()):
            if index.source_instances(relation['relation_id']):
                raise ValueError('SUSTAIN_DUPLICATE_REPRESENTED_RELATION_INK')
            continue
        carrier=joined.get('ensemble_relation_carriers',{}).get(relation['relation_id'])
        carrier_id=carrier['carrier_id'] if carrier else relation['relation_id']
        rendered_relation=relation
        if joined.get('ensemble_event_carriers'):
            emap=joined['ensemble_event_carriers'];nmap=joined['ensemble_note_carriers']
            rendered_relation={**relation,
                'event_ids':[emap[e]['carrier_id'] if e in emap else e for e in relation['event_ids']],
                'note_ids':[nmap[n]['carrier_id'] if n in nmap else n for n in relation['note_ids']]}
        kind = relation["kind"]
        beat_chain = graph.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2'
        represented = joined.get('represented_event_ids', set()) if (
            beat_chain or graph.get('measure_repeats', {}).get('policy', {}).get('policy_id') in {'previous-measure-repeat-v2', 'previous-measure-repeat-v3'}) else ()
        if relation['event_ids'] and set(relation['event_ids']) <= set(represented):
            prefix = 'BEAT_REPEAT' if beat_chain else 'MEASURE_REPEAT'
            if kind not in ({'beam'} if beat_chain else {'beam', 'tuplet'}):
                raise ValueError(prefix + '_HIDDEN_RELATION_CONFLICT')
            if index.source_instances(relation['relation_id']):
                raise ValueError(prefix + '_DUPLICATE_RELATION_INK')
            continue
        if kind not in NATIVE_KINDS:
            raise ValueError(f"UNSUPPORTED_REQUIRED_RELATION:{kind}")
        event_ids = relation["event_ids"]
        if not event_ids or any(identity not in joined["events"] for identity in event_ids):
            raise ValueError("RELATION_EVENT_ENDPOINT_MISSING")
        if any(identity not in joined["note_owners"] for identity in relation["note_ids"]):
            raise ValueError("RELATION_NOTE_ENDPOINT_MISSING")
        token = NATIVE_KINDS[kind]
        instances = [node for node in index.source_instances(carrier_id)
                     if token in node.get("class", "").split()]
        fragments = []
        slur_hint = slur_hints.get(relation["relation_id"], {})
        printed_curvedir = (slur_hint.get("curvedir", relation["value"] or "above")
            if expanded and kind == "slur" else None)
        for ordinal, node in enumerate(instances):
            shapes = index.descendant_shapes(node)
            if kind in {"beam", "tuplet"}:
                shapes = tuple(shape for shape in shapes
                               if index.ancestor(shape.element, "note") is None
                               and index.ancestor(shape.element, "chord") is None
                               and index.ancestor(shape.element, "rest") is None
                               and index.ancestor(shape.element, "tabGrp") is None
                               and (kind != "tuplet" or index.ancestor(shape.element, "beam") is None)
                               and (kind != "tuplet" or index.ancestor(shape.element, "tuplet") is node))
            if not shapes:
                raise ValueError(f"RELATION_WITHOUT_RENDERED_GEOMETRY:{relation['relation_id']}")
            _validate_endpoints(index, node, rendered_relation, joined)
            if carrier and node.get('data-corresp')!=' '.join('#'+i for i in carrier['source_ids']):
                raise ValueError('ENSEMBLE_RELATION_ALL_SOURCE_OWNERS')
            _validate_slur_hint_owner(node, slur_hint)
            if printed_curvedir is not None and node.get("data-curvedir") != printed_curvedir:
                raise ValueError(f"RENDERED_SLUR_VISUAL_DIRECTION_MISMATCH:{relation['relation_id']}")
            if printed_curvedir is not None:
                offset = slur_hint.get("start_ho_vu")
                if node.get("data-startho") != (f"{offset}vu" if offset is not None else None):
                    raise ValueError(f"RENDERED_SLUR_VISUAL_START_OFFSET_MISMATCH:{relation['relation_id']}")
            measurements = validate_beam_geometry(index, node, relation, joined) if kind == "beam" else {}
            if kind == 'slur':
                from score_data_generator.geometry.frames import PageFrames
                from score_data_generator.geometry.slur_ribbon import arc_shape_checks
                frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
                staffs = {joined['events'][identity].get('display_staff_id',
                    joined['events'][identity].get('semantic_staff_id')) for identity in event_ids}
                if not staffs or None in staffs:
                    raise ValueError('SLUR_CONTOUR_EVENT_STAFF')
                paths = []
                for shape in shapes:
                    if shape.element.tag.rsplit('}', 1)[-1] != 'path':
                        raise ValueError('SLUR_ACTUAL_CONTOUR_PATH_REQUIRED')
                    matrix = frame @ index.matrices[shape.element]
                    arc_shape_checks(shape.element.get('d', ''), matrix, ordinary=len(staffs) == 1)
                    paths.append({'shape_number': shape.shape_number,
                        'actual_path': shape.element.get('d', ''),
                        'final_clean_matrix': list(matrix.as_tuple())})
                measurements['slur_contour'] = {'relation_id': relation['relation_id'],
                    'native_startid': node.get('data-startid'), 'native_endid': node.get('data-endid'),
                    'path_frame': 'LOCAL_NATIVE_PATH', 'paths': paths}
            if kind == 'tie':
                from score_data_generator.rendering.tab_tie import fragment_evidence
                tie_evidence = fragment_evidence(index, node, relation, engraving,
                    native_hint=tie_hints.get(relation['relation_id']), shared_contour=tie_contours)
                if tie_evidence is not None:
                    measurements['tab_tie_contour'] = tie_evidence
            if 'fragment_policy' in relation:
                from .rational_boundaries import fragment_evidence
                measurements['global_beam_fragment']=fragment_evidence(index,node,relation,graph)
            if kind == "tuplet":
                from .tuplets import tuplet_presentation
                measurements.update(tuplet_presentation(index, node, relation, graph, shapes))
            actual_owner = owner(node)
            if kind == "ottava" and graph.get("piano_display_plan") is not None:
                actual_owner.update(_piano_ottava_owner(node, relation, graph))
            fragments.append({"fragment_id": f"{owner(node)['page_id']}.{relation['relation_id']}.fragment_{ordinal:03d}",
                              "fragment_index": ordinal, "source_svg_id": carrier_id,
                              **({'source_relation_ids':carrier['source_ids']} if carrier else {}),
                              **actual_owner, "geometry": envelope_for_shapes(index, shapes),
                              "shape_numbers": [shape.shape_number for shape in shapes], **measurements})
        touches_page = any(identity in joined["page_event_ids"] for identity in event_ids)
        if not fragments and touches_page:
            raise ValueError(f"MISSING_RENDERED_RELATION:{relation['relation_id']}")
        if fragments:
            rows.append({"relation_id": relation["relation_id"], "kind": kind,
                         "event_ids": list(event_ids), "note_ids": list(relation["note_ids"]),
                         "start_event_id": event_ids[0], "end_event_id": event_ids[-1],
                         "value": relation["value"], "ratio": relation["ratio"],
                          **({"parent_tuplet_id": relation["parent_tuplet_id"]} if "parent_tuplet_id" in relation else {}),
                         "beam_levels": relation["beam_levels"], "beam_breaks": relation["breaks"],
                         "semantic_staff_id": relation["staff_id"], "voice_id": relation["voice_id"],
                         "fragments": fragments, "source_endpoint_validation": "PASSED",
                         **({"printed_curvedir": printed_curvedir} if printed_curvedir is not None else {}),
                         **({"printed_start_ho_vu": slur_hint["start_ho_vu"],
                             "start_offset_obstacle_note_ids": slur_hint["obstacle_note_ids"]}
                            if "start_ho_vu" in slur_hint else {})})
    return rows


def _piano_ottava_owner(node, relation, graph):
    """The native staff attribute binds an octave span outside staff groups."""
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    number = staff_numbers(graph)[relation["staff_id"]]
    voice_id = relation["voice_id"]
    layer = voice_bindings(graph)[voice_id]["layer_number"] if voice_id is not None else None
    if (node.get("data-staff") != str(number)
            or node.get("data-layer") != (str(layer) if layer is not None else None)):
        raise ValueError("PIANO_DISPLAY_ACTUAL_OTTAVA_STAFF_OWNER")
    return {"display_staff_id": relation["staff_id"],
        "display_staff_ownership_basis": "native_octave_staff_attribute",
        "native_staff_number": number, "native_layer_number": layer}


def _validate_endpoints(index, node, relation, joined) -> None:
    if relation["kind"] == "dynamic":
        actual = tuple(codepoint(shape.element) for shape in index.descendant_shapes(node)
                       if codepoint(shape.element))
        if actual != control_spec("dynamic", relation["value"]).glyphs():
            raise ValueError("RENDERED_DYNAMIC_VALUE_MISMATCH")
    elif relation["kind"] in {"beam", "tuplet"}:
        native_members = []
        carriers = {source_id(node): identity for identity, node in joined.get("tab_event_carriers", {}).items()}
        from .harmonics import event_carrier
        for identity in relation["event_ids"]:
            carrier = event_carrier(index, joined, identity)
            if carrier is not None:
                carriers[source_id(carrier)] = identity
        for child in node.iter():
            identity = source_id(child)
            identity = carriers.get(identity, identity)
            if identity in relation["event_ids"] and identity not in native_members:
                native_members.append(identity)
        if native_members != relation["event_ids"]:
            if not ('logical_leaves' in relation or 'fragment_policy' in relation) or native_members != node.get('data-source-member-ids','').split():
                raise ValueError(f"RENDERED_RELATION_MEMBERSHIP_MISMATCH:{relation['relation_id']}")
    elif relation["kind"] != "dynamic":
        # A slur may deliberately end on a chord leaf. Match the explicitly
        # serialized source anchor exactly, not the encompassing chord event.
        anchors = relation["note_ids"] or relation["event_ids"]
        actual = [node.get("data-startid"), node.get("data-endid")]
        expected = ["#" + anchors[0], "#" + anchors[-1]]
        if actual != expected:
            raise ValueError(f"RENDERED_RELATION_ENDPOINT_MISMATCH:{relation['relation_id']}:{actual}:{expected}")
        if relation["kind"] == "hairpin" and node.get("data-form") != relation["value"]:
            raise ValueError("RENDERED_HAIRPIN_DIRECTION_MISMATCH")
        if relation["kind"] == "ottava":
            place = "above" if int(relation["value"]) > 0 else "below"
            if node.get("data-dis") != "8" or node.get("data-dis.place") != place:
                raise ValueError("RENDERED_OTTAVA_DIRECTION_MISMATCH")


def _validate_slur_hint_owner(node, hint):
    """Selected native hints must retain their exact source-derived provenance."""
    native_type = hint.get("native_type")
    if native_type is None:
        return
    expected = " ".join("#" + identity for identity in hint["native_corresp_ids"])
    if node.get("data-type") != native_type or node.get("data-corresp") != expected:
        raise ValueError("RENDERED_SLUR_HINT_OWNER_MISMATCH")
