"""Actual SVG -> modern visual truth -> exact semantic alignment, family-neutral."""

from __future__ import annotations
from score_data_generator.contracts.score_schema import score_profile

from hashlib import sha256
from xml.etree import ElementTree as ET
from score_data_generator.notation.text_lanes import COMPACT_POLICIES

from .geometry import geometry_for_shape
from .ontology import GLYPHS, ONTOLOGY_VERSION, ontology_id
from .relations import relation_fragments
from .semantic_join import codepoint, source_id, nearest_source_id, validate_rendered_events
from .text import text_regions
from .state import rendered_states
from .ownership import projected_staff_fields


def _actual_systems(index):
    """Printed systems only; native bbox diagnostics may also carry `system`."""
    return [node for node in index.elements
        if "system" in node.get("class", "").split()
        and not {"bounding-box", "content-bounding-box"}.intersection(node.get("class", "").split())
        and not index.hidden[node] and not index.in_defs[node]]


def _owner_function(index, graph: dict, engraving: dict, page_no: int):
    systems = _actual_systems(index)
    planned = [row for row in engraving["systems"] if row["page_number"] == page_no]
    if len(systems) != len(planned):
        raise ValueError("ACTUAL_SYSTEM_COUNT_MISMATCH")
    bindings = dict(zip(systems, enumerate(planned, 1)))
    page_id = f"{graph['score_id']}_p{page_no:03d}"
    from score_data_generator.notation.score_display import display_staves
    staff_ids = {str(s["number"]): s["staff_id"] for s in display_staves(graph)}
    from score_data_generator.notation.ossia import printed_windows
    staff_ids.update({str(s['number']):s['display_staff_id'] for row in printed_windows(graph) for s in row['staves']})

    def owner(element):
        system = index.ancestor(element, "system")
        if system not in bindings:
            raise ValueError("RENDERED_NOTATION_WITHOUT_SYSTEM")
        local_number, layout = bindings[system]
        measure = index.ancestor(element, "measure")
        if measure is not None and int(measure.get("data-n", "0")) not in layout["measure_numbers"]:
            raise ValueError("ACTUAL_SYSTEM_MEASURE_OWNERSHIP_MISMATCH")
        staff = index.ancestor(element, "staff")
        return {"page_id": page_id, "page_no": page_no,
                "system_id": f"{page_id}.system_{local_number:03d}",
                "engraving_system_id": layout["system_id"], "native_system_number": local_number,
                "measure_id": source_id(measure),
                "measure_number": int(measure.get("data-n")) if measure is not None else None,
                "display_staff_id": staff_ids.get(staff.get("data-n")) if staff is not None else None,
                **({"view_local_staff_number": int(staff.get("data-n")) if staff is not None else None}
                    if graph.get("view_projection") else {})}

    return owner


def _classify(index, shape) -> str:
    element = shape.element
    cp = codepoint(element)
    if index.ancestor(element, "beatRpt") is not None:
        # beatRpt can use native glyphs or paths. Its actual primitive inventory
        # is checked against the source-owned carrier, not a guessed REP1 glyph.
        return "beat_repeat"
    if index.ancestor(element, 'mRpt2') is not None:
        return 'measure_repeat_number' if cp == 'E082' else ('measure_repeat' if cp == 'E501' else 'barline')
    if (index.ancestor(element, "mRpt") is not None or index.ancestor(element, 'mRpt2') is not None) and cp and cp.startswith('E88'):
        return "measure_repeat_number"
    if index.ancestor(element, "multiRest") is not None:
        return "multi_rest_number" if cp and cp[:3] in {"E08", "E88"} else "multi_rest_bar"
    if cp:
        if cp not in GLYPHS:
            raise ValueError(f"UNSUPPORTED_REQUIRED_GLYPH:{cp}")
        return GLYPHS[cp]
    articulation = index.ancestor(element, "artic")
    if articulation is not None and articulation.get("data-artic") in {"fall","doit","scoop","plop"}:
        return "directional_gesture"
    if index.ancestor(element, "syl") is not None:
        return "lyrics_connector"
    for token, name in (("stem", "stem"), ("ledgerLines", "ledger_line"),
                        ("dots", "augmentation_dot"), ("slur", "slur"), ("tie", "tie"),
                        ("hairpin", "hairpin"), ("octave", "ottava_line"),
                        ("tupletBracket", "tuplet_bracket"), ("barLine", "barline"),
                        ("brace", "system_brace"), ("bracket", "system_bracket"),
                        ("grpSym", "system_bracket"), ("beam", "beam")):
        if index.ancestor(element, token) is not None:
            return name
    for token, name in (("fTrem", "tremolo_stroke"), ("pedal", "pedal_line"), ("gliss", "glissando_line"),
                        ("ending", "ending_line"), ("graceGrp", "grace_slash"), ("arpeg", "arpeggiation_bracket")):
        if index.ancestor(element, token) is not None:
            return name
    parent = index.parents.get(element)
    if index.ancestor(element,'systemDivider') is not None:
        return 'system_divider'
    if parent is not None and set(parent.get("class", "").split()) in ({"staff"}, {"staff", "ossia"}):
        return "staff_line"
    if parent is not None and parent.get("class") == "system" and shape.points:
        if len({point[0] for point in shape.points}) == 1:
            return "system_connector"
    raise ValueError(f"UNSUPPORTED_REQUIRED_PRIMITIVE:{element.tag}:{element.attrib}")


def _compact_outline_inventory(index, regions):
    """Actual final visible outlined primitives, separate from layout claims.

    Text regions retain their historical union envelopes.  The compact style
    additionally needs every real outlined primitive for an independent
    package reader to check rigid glyph membership and collision constraints.
    The inventory is derived from the final SVG index, never from its receipt.
    """
    outlined = {}
    for region in regions:
        if region["font_source"] != "verified_bundle_Liberation_css":
            continue
        for number in region["source_shape_numbers"]:
            if number in outlined:
                raise ValueError("COMPACT_TEXT_DUPLICATE_OUTLINE_MEMBERSHIP")
            outlined[number] = region
    actual = {shape.shape_number: shape for shape in index.shapes
        if shape.visible and index.ancestor(shape.element, "omr-text-outline") is not None}
    if set(actual) != set(outlined):
        raise ValueError("COMPACT_TEXT_OUTLINE_INVENTORY_INCOMPLETE")
    return [{"source_shape_number": number, "source_node_number": shape.node_number,
        "region_id": outlined[number]["region_id"], "role": outlined[number]["role"],
        "source_svg_id": outlined[number].get("source_svg_id"),
        "native_obstacle_owner_id": nearest_source_id(index,
            index.ancestor(shape.element, "omr-text-outline")),
        "system_id": outlined[number]["system_id"],
        "display_staff_id": outlined[number]["display_staff_id"],
        "primitive_sha256": sha256(ET.tostring(shape.element, encoding="utf-8")).hexdigest(),
        "geometry": geometry_for_shape(index, shape)}
        for number, shape in sorted(actual.items())]


def extract_visual(index, score, engraving, page_no: int) -> dict:
    if score.temporal_domain is not None:
        from .temporal import extract
        return extract(index, score, engraving, page_no)
    graph = score.as_mapping()
    hits = {n['note_id']: n for e in graph['events'] for n in e['notes'] if n.get('sound_kind') == 'unpitched'}
    hits.update({n['note_id']: n for g in graph.get('grace_groups', ()) for n in g['notes'] if n.get('sound_kind') == 'unpitched'})
    engraving = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    from score_data_generator.rendering.staff_gap_replay import restore_input_index
    receipt_index = restore_input_index(index, graph, engraving)
    from score_data_generator.rendering.text_lane_layout import validate_text_lanes
    text_lane_receipt = validate_text_lanes(receipt_index, score, engraving)
    if receipt_index is not index:
        from score_data_generator.notation.music_features import presentation_for_view
        from score_data_generator.rendering.text_lane_layout import _assert_composable_final
        _assert_composable_final(index, graph, engraving, presentation_for_view(graph))
    from score_data_generator.rendering.page_centering import validate_page_centering
    validate_page_centering(receipt_index, score, engraving, page_no)
    joined = validate_rendered_events(index, score, engraving, page_no)
    from score_data_generator.rendering.repeat_layout import validate_repeat_boundaries
    from score_data_generator.rendering.tab_system_reflow import restore_input_index as tab_input
    validate_repeat_boundaries(tab_input(index, graph, engraving), score, engraving)
    owner = _owner_function(index, graph, engraving, page_no)
    states = rendered_states(index, score, owner, engraving=engraving, receipt_index=receipt_index)
    regions = text_regions(index, owner)
    state_sources = {row['source_svg_id']: row['state_id'] for row in states if 'display_policy' not in row}
    state_shapes = {number: row['state_id'] for row in states if 'display_policy' in row for number in row['source_shape_numbers']}
    semantic_relations = {row['relation_id'] for row in graph['relations']} | {row['control_id'] for row in graph.get('notation_controls', ())} | {row['group_id'] for row in graph.get('grace_groups', ())}
    semantic_relations.update((a['control_id'] for a in (graph.get('pedal_timeline') or {}).get('actions', ())))
    objects, links, noteheads = ([], [], [])
    source_measures = {m['number']: m['measure_id'] for m in graph['measures']}
    from score_data_generator.notation.ensemble_display import bindings_at
    for shape in index.shapes:
        if not shape.visible:
            continue
        if joined.get('cue_join') is not None and shape.shape_number in joined['cue_join']['shape_owners']:
            continue
        if joined.get('ossia_join') is not None and shape.shape_number in joined['ossia_join']['shape_owners']:
            continue
        if index.ancestor(shape.element, 'omr-text-outline') is not None:
            continue
        if index.ancestor(shape.element, 'tab-chord-diagram') is not None or index.ancestor(shape.element, 'guitar-chart-diagram') is not None:
            continue
        if index.ancestor(shape.element, 'guitar-instruction') is not None or index.ancestor(shape.element, 'tab-technique') is not None or index.ancestor(shape.element, 'tab-bend') is not None:
            continue
        if index.ancestor(shape.element, 'omr-tempo-curve-fragment') is not None:
            continue
        if index.ancestor(shape.element, 'omr-piano-hand-fragment') is not None:
            continue
        if index.ancestor(shape.element, 'omr-fingering-subset') is not None:
            continue
        name = 'augmentation_dot' if shape.shape_number in joined.get('tab_augmentation_dots', ()) else _classify(index, shape)
        element = shape.element
        note_node = index.ancestor(element, 'note')
        leaf_id = source_id(note_node)
        event = joined['note_owners'].get(leaf_id)
        harmonic = joined.get('harmonic_join', {}).get(leaf_id)
        if harmonic is not None:
            event = harmonic['event']
        if event is None and leaf_id in joined['rhythm_carriers']:
            event = joined['events'][leaf_id]
        if event is None:
            for token in ('chord', 'rest', 'mRest', 'tabGrp'):
                identity = source_id(index.ancestor(element, token))
                event = joined['events'].get(identity.removesuffix('_tab_group') if token == 'tabGrp' and identity else identity)
                if event is not None:
                    break
        ownership = owner(element)
        if event is not None:
            semantic_measure = source_measures[event['measure_index']]
            if ownership['measure_id'] != semantic_measure:
                ownership.update(native_measure_id=ownership['measure_id'], native_measure_number=ownership['measure_number'], measure_id=semantic_measure, measure_number=event['measure_index'])
            ownership.update({key: event[key] for key in ('semantic_staff_id', 'display_staff_id', 'voice_id')})
            dynamic = bindings_at(graph, event['measure_index'])
            if dynamic:
                ownership['display_staff_id'] = dynamic[event['voice_id']]['display_staff_id']
            ownership.update(projected_staff_fields(graph, ownership['display_staff_id']))
        identity = f"{ownership['page_id']}.visual_{shape.shape_number:05d}"
        geometry = geometry_for_shape(index, shape)
        ancestor = element
        related = []
        state_id = state_shapes.get(shape.shape_number)
        while ancestor is not None:
            source = source_id(ancestor)
            if source in semantic_relations and source not in related:
                related.append(source)
            if source in state_sources:
                state_id = state_sources[source]
            ancestor = index.parents.get(ancestor)
        state_display_owner = {}
        if shape.shape_number in state_shapes:
            carrier = next((index.ancestor(element, token) for token in ('clef', 'keySig', 'meterSig') if index.ancestor(element, token) is not None), None)
            if carrier is None:
                raise ValueError('STATE_DISPLAY_ACTUAL_CARRIER_REQUIRED')
            state_display_owner['state_display_source_carrier_id'] = source_id(carrier)
        row = {'visual_id': identity, 'ontology_id': ontology_id(name), 'class_key': name, 'source_svg_id': leaf_id or nearest_source_id(index, element), 'source_shape_number': shape.shape_number, 'geometry': geometry, 'visibility': 'VISIBLE', 'semantic_event_ids': [event['event_id']] if event else [], 'tone_ids': [leaf_id] if leaf_id in joined['note_owners'] else [], 'relation_ids': related, 'state_id': state_id, **ownership, **state_display_owner}
        ensemble_leaf = joined.get('ensemble_note_carriers', {}).get(leaf_id)
        ensemble_event = joined.get('ensemble_event_carriers', {}).get(event['event_id']) if event else None
        if ensemble_leaf or ensemble_event:
            row['tone_ids'] = list(ensemble_leaf['note_ids']) if ensemble_leaf else []
            row['semantic_event_ids'] = list(dict.fromkeys((joined['note_owners'][n]['event_id'] for n in row['tone_ids']))) if ensemble_leaf else list(ensemble_event['event_ids'])
            row['source_owner_bindings'] = [{k: joined['events'][e][k] for k in ('event_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')} for e in row['semantic_event_ids']]
        elif event is not None and bindings_at(graph, event['measure_index']):
            row['source_owner_bindings'] = [{k: event[k] for k in ('event_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')}]
        for related_id in list(related):
            carrier = joined.get('ensemble_relation_carriers', {}).get(related_id)
            if carrier:
                related[:] = list(dict.fromkeys([*related, *carrier['source_ids']]))
        if harmonic is not None or 'occurrence_plan' in (graph.get('musical_notation') or {}):
            row['music_glyph_codepoint'] = codepoint(element)
        if text_lane_receipt is not None and text_lane_receipt['policy']['policy_id'] in COMPACT_POLICIES:
            row['source_node_number'] = shape.node_number
            parent = index.parents.get(shape.element)
            row['source_parent_class'] = parent.get('class', '') if parent is not None else ''
            row['native_obstacle_owner_id'] = nearest_source_id(index, shape.element)
            row['primitive_sha256'] = sha256(ET.tostring(shape.element, encoding='utf-8')).hexdigest()
        if 'notation_controls' in graph:
            cp = codepoint(element)
            role = None
            if index.ancestor(element, 'keySig') is not None and cp in {'E260', 'E261', 'E262'}:
                role = 'key_cancellation' if cp == 'E261' else 'key_signature'
            elif index.ancestor(element, 'accid') is not None:
                role = 'local_accidental'
            elif name in {'repeat_dot', 'repeat_dots'}:
                role = 'repeat_dot'
            elif name == 'augmentation_dot':
                role = 'augmentation_dot'
            elif name.startswith('articulation_staccato'):
                role = 'staccato'
            row['notation_role'] = role or 'unspecified'
        objects.append(row)
        links.append({'visual_id': identity, 'event_ids': row['semantic_event_ids'], 'note_ids': row['tone_ids'], 'source_svg_id': row['source_svg_id'], 'relation_ids': related, 'state_id': state_id, 'ownership_validation': 'PASSED', **ownership, **state_display_owner})
        if 'source_owner_bindings' in row:
            links[-1]['source_owner_bindings'] = row['source_owner_bindings']
        if harmonic is not None:
            fields = {'owner_kind': 'harmonic_touch_reference', 'harmonic_control_id': harmonic['source']['control_id'], 'harmonic_note_id': harmonic['source']['note_id'], 'performed_attack': False}
            row.update(fields)
            links[-1].update(fields)
        if leaf_id in hits:
            hit = hits[leaf_id]
            fields = {key: hit[key] for key in ('sound_kind', 'instrument_id', 'display_staff_step', 'notehead_kind', 'technique')}
            row.update(fields)
            links[-1].update(fields)
        if name.startswith('notehead_'):
            if event is None or leaf_id not in joined['note_owners']:
                raise ValueError('NOTEHEAD_WITHOUT_SINGLE_TONE_OWNER')
            box = geometry['bbox_xyxy']
            noteheads.append({'tone_id': leaf_id, 'note_id': leaf_id, 'event_id': event['event_id'], 'source_event_id': event['source_event_id'], 'visual_id': identity, 'center_px': [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], **ownership})
            if 'grace_group_id' in event:
                noteheads[-1].update(grace_group_id=event['grace_group_id'], grace_order=event['grace_order'])
            if ensemble_leaf:
                base = noteheads.pop()
                for note_id in ensemble_leaf['note_ids']:
                    original = joined['note_owners'][note_id]
                    noteheads.append({**base, 'tone_id': note_id, 'note_id': note_id, 'event_id': original['event_id'], 'source_event_id': original['source_event_id'], 'semantic_staff_id': original['semantic_staff_id'], 'voice_id': original['voice_id'], 'shared_native_carrier_id': ensemble_leaf['carrier_id']})
    from .tablature import add_tablature_frets, add_tablature_diagrams
    tab_frets = add_tablature_frets(index, graph, joined, owner, regions, objects, links, noteheads)
    tab_diagrams = add_tablature_diagrams(index, graph, owner, regions, objects, links)
    from .tablature_techniques import add_tab_techniques
    tab_techniques = add_tab_techniques(index, graph, owner, regions, objects, links)
    from .tab_bends import add_tab_bends
    tab_bends = add_tab_bends(index, graph, owner, regions, objects, links)
    from .guitar_instructions import add as add_guitar_instructions
    guitar_instructions = add_guitar_instructions(index, graph, owner, regions, objects, links)
    from .guitar_chart import add as add_guitar_chart
    guitar_chart = add_guitar_chart(index, graph, owner, regions, objects, links)
    expected_notes = {note['note_id'] for event in graph['events'] if event['event_id'] in joined['page_event_ids'] and event['event_id'] not in joined['represented_event_ids'] for note in event['notes']}
    expected_notes.update((note['note_id'] for group in graph.get('grace_groups', ()) if group['anchor_event_id'] in joined['page_event_ids'] for note in group['notes']))
    if {row['tone_id'] for row in noteheads} != expected_notes or len(noteheads) != len(expected_notes):
        raise ValueError('ACTUAL_NOTEHEAD_CARDINALITY_MISMATCH')
    relations = relation_fragments(index, graph, joined, owner, score=score, engraving=engraving)
    if graph.get('pedal_timeline') is not None:
        from .pedal_timeline import pedal_fragments
        relations.extend(pedal_fragments(index, score, engraving, page_no, owner))
    if 'notation_controls' in graph:
        from .controls import control_fragments
        from .navigation import navigation_fragments
        relations.extend(control_fragments(index, graph, joined, owner, engraving=engraving))
        relations.extend(navigation_fragments(index, score, owner))
        by_shape = {}
        for relation in relations:
            for fragment in relation['fragments']:
                for number in fragment['shape_numbers']:
                    by_shape.setdefault(number, []).append(relation)
        for obj, link in zip(objects, links):
            actual_relations = by_shape.get(obj['source_shape_number'], ())
            for relation in actual_relations:
                identity = relation['relation_id']
                if identity not in obj['relation_ids']:
                    obj['relation_ids'].append(identity)
            obj['notation_feature_keys'] = sorted({row['notation_feature_key'] for row in actual_relations if 'notation_feature_key' in row})
            link['relation_ids'] = list(obj['relation_ids'])
            _bind_v2_control_owner(obj, link, actual_relations, graph)
            if any((row.get('span') for row in graph.get('notation_controls', ()))):
                from .spans import bind_auxiliary_object
                bind_auxiliary_object(obj, link, actual_relations, graph)
    page_id = f"{graph['score_id']}_p{page_no:03d}"
    truth = {'schema_version': 'omr_visual_truth_core_v1', 'ontology_version': ONTOLOGY_VERSION, 'score_id': graph['score_id'], 'page_id': page_id, 'page_no': page_no, 'source': 'actual_final_svg', 'coordinate_space': 'CLEAN_PX', 'raster_size': list(index.raster_size), 'svg_viewbox': list(index.root_viewbox), 'objects': objects, 'relations': relations, 'text_regions': regions, 'notation_states': states, 'visible_staff_ink': {'status': 'NOT_COMPUTED'}}
    if any((row['kind'] == 'fingering' for row in graph.get('notation_controls', ()))):
        from .text import bind_fingering_regions
        bind_fingering_regions(truth['text_regions'], graph, relations)
    if any((row['kind'] == 'sticking' for row in graph.get('notation_controls', ()))):
        from .percussion import bind_sticking_regions
        bind_sticking_regions(truth['text_regions'], graph, relations)
    if any((row.get('span') for row in graph.get('notation_controls', ()))):
        from .spans import bind_span_relations
        bind_span_relations(index, score, graph, engraving, page_no, relations, truth['text_regions'])
    alignment = {'schema_version': 'omr_visual_semantic_alignment_core_v1', 'score_id': graph['score_id'], 'page_id': page_id, 'semantic_sha256': score.semantic_sha256, 'links': links, 'event_ids': joined['page_event_ids'], 'relations': relations, 'notation_validation': 'PASSED', 'training_admitted': False}
    if score_profile(graph) == 'notated':
        truth['schema_version'] = 'omr_visual_truth_core_v2'
        alignment['schema_version'] = 'omr_visual_semantic_alignment_core_v2'
    if score_profile(graph) in {'grouped', 'musical'}:
        from .grouped import grouped_fragments
        groups, times = grouped_fragments(index, score, owner, truth['text_regions'], engraving=engraving, objects=objects)
        truth.update(schema_version='omr_visual_truth_core_v5', staff_groups=groups, time_controls=times)
        alignment.update(schema_version='omr_visual_semantic_alignment_core_v5', staff_groups=groups, time_controls=times, score_kind='grouped_score')
        policy = engraving.get('page_layout', {}).get('part_labels')
        if policy is not None:
            from score_data_generator.notation.part_labels import part_label_binding
            binding = part_label_binding(policy, score)
            truth['part_label_binding'] = binding
            alignment['part_label_binding'] = binding
    if score_profile(graph) == 'musical':
        from .ensemble_display import bind as bind_ensemble_display
        bind_ensemble_display(index, graph, engraving, owner, truth, alignment)
        from .sustain_carriers import bind as bind_sustain_carriers
        bind_sustain_carriers(index, graph, engraving, truth, alignment)
        from .musical import musical_fragments
        from .score_views import multirest_fragments, bind_multirest_objects
        harmonies = musical_fragments(index, score, owner, truth['text_regions'])
        tokens = multirest_fragments(index, score, owner)
        view_id = score.view_projection.view_id if score.view_projection else 'full_score'
        truth.update(schema_version='omr_visual_truth_core_v6', harmonies=harmonies, printed_tokens=tokens, view_id=view_id)
        alignment.update(schema_version='omr_visual_semantic_alignment_core_v6', harmonies=harmonies, printed_tokens=tokens, view_id=view_id)
        bind_multirest_objects(index, score, truth, alignment)
        from .measure_repeats import bind_repeat_ink
        bind_repeat_ink(index, score, joined['repeat_carriers'], owner, truth, alignment, engraving=engraving)
        from .beat_repeats import bind_beat_repeat_ink
        bind_beat_repeat_ink(index, score, joined['beat_repeat_carriers'], owner, truth, alignment)
    if score_profile(graph) == 'unpitched':
        truth['schema_version'] = 'omr_visual_truth_core_v4'
        alignment['schema_version'] = 'omr_visual_semantic_alignment_core_v4'
        alignment['sound_kind'] = 'unpitched'
        alignment['kit_map_id'] = score.kit_map_id
        if graph.get('percussion_groove') is not None:
            from .grouped import grouped_fragments
            groups, times = grouped_fragments(index, score, owner, truth['text_regions'], engraving=engraving, objects=objects)
            if 'part_label_display' in engraving.get('page_layout', {}):
                if len(groups) != 1:
                    raise ValueError('GROOVE_LABEL_DISPLAY_GROUP')
                truth['staff_groups'] = groups
                alignment['staff_groups'] = groups
            elif groups:
                raise ValueError('GROOVE_UNREQUESTED_GROUPS')
            truth['time_controls'] = times
            alignment['time_controls'] = times
        if score.measure_repeats is not None:
            from .measure_repeats import bind_repeat_ink
            bind_repeat_ink(index, score, joined['repeat_carriers'], owner, truth, alignment, engraving=engraving)
    if graph.get('rhythm_slash') is not None:
        from .rhythm_slash import bind_rhythm_slash_ink
        bind_rhythm_slash_ink(index, score, joined['rhythm_carriers'], owner, truth, alignment)
    if graph.get('tablature') is not None:
        tab = {'policy_id': graph['tablature']['policy_id'], 'view_kind': graph['tablature']['view_kind'], 'fret_symbols': tab_frets, 'diagrams': tab_diagrams, 'state_display_policy': 'tab_meter_printed_source_clef_key_preserved_without_symbols' if graph['tablature']['view_kind'] == 'tablature' else 'standard_written_notation', 'pitch_truth': 'source_tuning_capo_fret_sound_and_written_pitch_preserved'}
        truth['tablature'] = tab
        alignment['tablature'] = tab
        if graph['tablature'].get('techniques'):
            tab['techniques'] = tab_techniques
        if graph['tablature'].get('bends'):
            tab['bends'] = tab_bends
        if graph['tablature'].get('instructions'):
            tab['instructions'] = guitar_instructions
        if graph['tablature'].get('harmony_chart') is not None:
            tab['harmony_chart'] = guitar_chart
    if graph.get('instrument_techniques') is not None:
        from score_data_generator.dataset.instrument_techniques import technique_page_semantics
        techniques = technique_page_semantics(graph, alignment['event_ids'])
        truth['instrument_techniques'] = techniques
        alignment['instrument_techniques'] = techniques
    from .piano_hand import bind_piano_hands
    from .part_cue import bind_cues
    bind_cues(index, graph, engraving, page_no, owner, truth, alignment, joined.get('cue_join'), compact=text_lane_receipt is not None and text_lane_receipt['policy']['policy_id'] in COMPACT_POLICIES)
    from .ossia import bind_ossias
    bind_ossias(index, graph, owner, truth, alignment, joined.get('ossia_join'), compact=text_lane_receipt is not None and text_lane_receipt['policy']['policy_id'] in COMPACT_POLICIES)
    bind_piano_hands(index, graph, engraving, page_no, owner, truth, alignment, compact=text_lane_receipt is not None and text_lane_receipt['policy']['policy_id'] in COMPACT_POLICIES)
    from .fingering import bind_fingering_subsets
    bind_fingering_subsets(index, graph, engraving, page_no, owner, truth, alignment, compact=text_lane_receipt is not None and text_lane_receipt['policy']['policy_id'] in COMPACT_POLICIES)
    if engraving is not None and 'technique_text' in engraving.get('page_layout', {}):
        import json
        from score_data_generator.rendering.tab_system_reflow import technique_receipts
        receipts = technique_receipts(index)
        if any((r['policy_id'] != engraving['page_layout']['technique_text']['policy_id'] for r in receipts)):
            raise ValueError('TECHNIQUE_TEXT_SELECTION_RECEIPT')
        truth['technique_text_layout'] = receipts
        alignment['technique_text_layout'] = receipts
    if text_lane_receipt is not None:
        truth['text_lanes'] = text_lane_receipt
        alignment['text_lanes'] = text_lane_receipt
        if text_lane_receipt['policy']['policy_id'] in COMPACT_POLICIES:
            truth['compact_text_lane_shapes'] = _compact_outline_inventory(index, truth['text_regions'])
            actual_systems = _actual_systems(index)
            planned_systems = [row for row in engraving['systems'] if row['page_number'] == page_no]
            page_measures = {number for row in planned_systems for number in row['measure_numbers']}
            if len(actual_systems) != len(planned_systems):
                raise ValueError('COMPACT_TEXT_SYSTEM_INVENTORY')
            truth['compact_text_lane_systems'] = [{'native_system_id': node.get('data-id'), 'native_system_number': ordinal, 'system_id': f"{truth['page_id']}.system_{ordinal:03d}", 'engraving_system_id': layout['system_id']} for ordinal, (node, layout) in enumerate(zip(actual_systems, planned_systems), 1)]
            carriers = [{'kind': 'system', 'source_svg_id': node.get('data-id'), 'system_id': f"{truth['page_id']}.system_{ordinal:03d}", 'source_node_number': index.node_numbers[node], 'final_transform': node.get('transform')} for ordinal, node in enumerate(actual_systems, 1)]
            for row in graph['harmonies']:
                if not row['display'] or row['anchor']['measure_index'] not in page_measures:
                    continue
                nodes = [node for node in index.source_instances(row['harmony_id']) if 'harm' in node.get('class', '').split()]
                if len(nodes) != 1:
                    raise ValueError('COMPACT_TEXT_HARMONY_CARRIER_INVENTORY')
                node = nodes[0]
                carriers.append({'kind': 'harmony', 'source_svg_id': row['harmony_id'], 'system_id': owner(node)['system_id'], 'source_node_number': index.node_numbers[node], 'final_transform': node.get('transform')})
            for row in graph['time_controls']:
                if row['kind'] != 'tempo' or row['anchor']['measure_index'] not in page_measures:
                    continue
                nodes = [node for node in index.source_instances(row['control_id']) if 'tempo' in node.get('class', '').split()]
                if len(nodes) != 1:
                    raise ValueError('COMPACT_TEXT_TEMPO_CARRIER_INVENTORY')
                node = nodes[0]
                carriers.append({'kind': 'tempo', 'source_svg_id': row['control_id'], 'system_id': owner(node)['system_id'], 'source_node_number': index.node_numbers[node], 'final_transform': node.get('transform')})
            truth['compact_text_lane_carriers'] = carriers
    from score_data_generator.notation.document_presentation import binding as presentation_binding
    document_binding = presentation_binding(graph, engraving)
    if document_binding is not None:
        truth['document_presentation'] = document_binding
        alignment['document_presentation'] = document_binding
    from .tempo_curve import tempo_curve_fragments
    curves = tempo_curve_fragments(index, score, engraving, page_no, truth['text_regions'])
    if curves is not None:
        truth['tempo_curves'] = curves
        alignment['tempo_curves'] = curves
    from score_data_generator.notation.piano_engraving import selected as piano_clearance_selected
    if piano_clearance_selected(engraving):
        from .piano_clearance import build_inventory
        from score_data_generator.dataset.piano_clearance import geometry_rows
        evidence = build_inventory(index, graph, engraving, page_no)
        truth['piano_clearance'] = alignment['piano_clearance'] = evidence
        truth['piano_clearance_shapes'] = geometry_rows(evidence['inventory'])
    from score_data_generator.notation.adaptive_staff_gap import selected as adaptive_gap_selected
    if adaptive_gap_selected(engraving):
        import json
        from .staff_gap_inventory import extract as gap_inventory
        from score_data_generator.geometry.adaptive_staff_gap import pack_bundle
        from score_data_generator.dataset.adaptive_staff_gap import geometry_rows as gap_shapes
        receipt = json.loads(index.root.get('data-omr-adaptive-staff-gap', 'null'))
        if not isinstance(receipt, dict):
            raise ValueError('ADAPTIVE_STAFF_GAP_FINAL_RECEIPT_REQUIRED')
        inventory = gap_inventory(index, graph, engraving, page_no)
        payload = {'inventory': pack_bundle(inventory), 'receipt': receipt}
        truth['adaptive_staff_gap'] = alignment['adaptive_staff_gap'] = payload
        truth['adaptive_staff_gap_shapes'] = gap_shapes(inventory)
    return {'visual_truth': truth, 'alignment': alignment, 'noteheads': noteheads}


def _bind_v2_control_owner(obj, link, actual_relations, graph):
    """Resolve validated actual control ink to its semantic anchor, not its bbox."""
    controls = {row["control_id"]: row for row in graph.get("notation_controls", ())}
    matches = [row for row in actual_relations if row["relation_id"] in controls]
    navigation = [row for row in actual_relations if row["kind"].startswith("navigation_")]
    if matches and navigation:
        raise ValueError("CONFLICTING_CONTROL_AND_SCORE_NAVIGATION_OWNER")
    if navigation:
        obj["owner_kind"] = link["owner_kind"] = "score_navigation"
        if obj["semantic_event_ids"] or obj["tone_ids"]:
            raise ValueError("SCORE_NAVIGATION_WITH_FAKE_EVENT_OWNER")
        return
    if not matches:
        return
    events = {event["event_id"]: event for event in graph["events"]}
    owners = []
    anchor_ids = []
    note_ids = []
    for relation in matches:
        if relation.get("source_endpoint_validation") != "PASSED" or relation.get("actual_symbol_validation") != "PASSED":
            raise ValueError("UNVALIDATED_CONTROL_INK_OWNER")
        control = controls[relation["relation_id"]]
        first = events.get(control["event_ids"][0])
        if first is None or (first["display_staff_id"], first["voice_id"]) != (control["staff_id"], control["voice_id"]):
            raise ValueError("CONTROL_ANCHOR_OWNERSHIP_MISMATCH")
        owners.append(tuple(first[key] for key in ("semantic_staff_id", "display_staff_id", "voice_id")))
        anchor_ids.extend(control["event_ids"])
        note_ids.extend(control["note_ids"])
    from score_data_generator.notation.ensemble_display import control_binding
    printed = [control_binding(graph, controls[r['relation_id']]) for r in matches]
    if printed[0] is not None:
        ids = {r['relation_id'] for r in matches}
        if (any(p is None or p['carrier_id'] != printed[0]['carrier_id']
                or (p['display_staff_id'], p['layer_number']) !=
                    (printed[0]['display_staff_id'], printed[0]['layer_number'])
                or set(p['source_control_ids']) != ids for p in printed)):
            raise ValueError('ENSEMBLE_CONTROL_AMBIGUOUS_PRINT_OWNER')
        primary = controls[printed[0]['carrier_id']]
        first = events[primary['event_ids'][0]]
        fields = {k: first[k] for k in ('semantic_staff_id', 'display_staff_id', 'voice_id')}
        fields['display_staff_id'] = printed[0]['display_staff_id']
    else:
        if len(set(owners)) != 1:
            raise ValueError("AMBIGUOUS_ACTUAL_CONTROL_STAFF_OWNER")
        fields = dict(zip(("semantic_staff_id", "display_staff_id", "voice_id"), owners[0]))
    fields.update(projected_staff_fields(graph, fields["display_staff_id"]))
    fields["owner_kind"] = "event_anchored_notation_control"
    obj.update(fields)
    link.update(fields)
    # These are validated source endpoints; page/system/measure geometry owners
    # remain untouched, including a continuation on another system or page.
    obj["semantic_event_ids"] = sorted(set(anchor_ids if printed[0] is not None else obj["semantic_event_ids"] + anchor_ids))
    obj["tone_ids"] = sorted(set(note_ids if printed[0] is not None else obj["tone_ids"] + note_ids))
    link["event_ids"] = list(obj["semantic_event_ids"])
    link["note_ids"] = list(obj["tone_ids"])
    if printed[0] is not None:
        fields = [{k: events[i][k] for k in ('event_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')}
            for i in obj['semantic_event_ids']]
        obj['source_owner_bindings'] = link['source_owner_bindings'] = fields
