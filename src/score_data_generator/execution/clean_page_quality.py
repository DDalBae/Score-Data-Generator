"""Check stored clean truth against the shared actual SVG index and semantics."""

from __future__ import annotations

from dataclasses import asdict
import hashlib
import re

from score_data_generator.core.notation import notation_context
from score_data_generator.execution.quality_io import finite_geometry, payload, png, record, require, same
from score_data_generator.geometry.pitch_alignment import PITCH_TOLERANCE_STAFF_SPACES, expected_staff_step, staff_truth
from score_data_generator.geometry.staff import StaffSurface, staff_coordinate
from score_data_generator.geometry.register_domain import check_page_geometry
from score_data_generator.rendering.font_audit import glyph_fingerprint
from score_data_generator.rendering.general_finalize import finalize_general_svg
from score_data_generator.rendering.raster import RASTER_RENDERER, RASTER_SCHEMA
from score_data_generator.visual.ontology import ONTOLOGY_VERSION, ontology_id


def check_provider(index, audit: dict, font_id: str, family: str, *, score=None, engraving=None, page_no=None) -> None:
    require(audit.get("primary_font_id") == font_id and audit.get("effective_font") == family, "ACTUAL_FONT_BINDING_MISMATCH")
    for key in ("provider_use_count", "non_provider_use_count", "undeclared_use_count", "unresolved_reference_count", "ambiguous_use_count"):
        require(audit.get(key) == 0, "NON_SELECTED_OR_UNRESOLVED_FONT_USE", key)
    observed = set()
    count = 0
    for node in index.elements:
        if node.tag.rsplit("}", 1)[-1] != "use" or index.in_defs[node] or index.hidden[node]:
            continue
        href = node.get("href") or node.get("{http://www.w3.org/1999/xlink}href", "")
        match = re.fullmatch(r"#(E[0-9A-Fa-f]{3,5})(?:-[A-Za-z0-9_-]+)?", href)
        require(match is not None and href[1:] in index.by_id, "UNRESOLVED_ACTUAL_FONT_USE")
        observed.add((match[1].upper(), glyph_fingerprint(index.by_id[href[1:]])))
        count += 1
    from score_data_generator.rendering.font_audit import text_only_tab_page
    empty_scope=text_only_tab_page(index,score,engraving,page_no) if count==0 else None
    require((count>0 and 'empty_music_scope' not in audit or empty_scope is not None and audit.get('empty_music_scope')==empty_scope)
        and audit.get("referenced_use_count") == count == audit.get("primary_use_count"), "ACTUAL_FONT_USE_COUNT_MISMATCH")
    declared = audit.get("fingerprints", [])
    require({(row["codepoint"], row["sha256"]) for row in declared} == observed, "ACTUAL_FONT_OUTLINE_MISMATCH")
    require(len(declared) == len(observed) == audit.get("unique_glyph_fingerprint_count"), "ACTUAL_FONT_FINGERPRINT_COUNT_MISMATCH")
    require(all(family in row["matching_resource_families"] for row in declared), "ACTUAL_FONT_RESOURCE_CORROBORATION_MISSING")


def _v2_staff_from_actual(index, page_id, score, visual, register_intent, engraving=None):
    """Rebuild only the staff join from the existing index and actual visual rows."""
    from score_data_generator.mei.part_cue import overlay
    cue_heads = {}
    ossia_join = None
    if score.ossia_plan is not None:
        from score_data_generator.visual.ossia import validate_carriers as validate_ossia_carriers
        require(engraving is not None, 'OSSIA_STAFF_ENGRAVING_REQUIRED')
        mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
        ossia_join = validate_ossia_carriers(index, score, mapping, visual['page_no'])
    cue_join = None
    if overlay(score) is not None:
        from score_data_generator.visual.part_cue import validate_carriers
        require(engraving is not None, 'CUE_STAFF_ENGRAVING_REQUIRED')
        mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
        cue_join = validate_carriers(index, score.as_mapping(), mapping, visual['page_no'])
        for shape in index.shapes:
            owner = cue_join['shape_owners'].get(shape.shape_number)
            if owner is not None and owner[0] == 'event' and index.ancestor(shape.element, 'notehead') is not None:
                cue_heads[shape.shape_number] = (cue_join['events'][owner[1]], shape)
    tones = {note.note_id: (event, None, None) for event in score.events for note in event.notes}
    events = {event.event_id: event for event in score.events}
    from score_data_generator.notation.ensemble_display import carrier_maps
    _, ensemble_notes, _ = carrier_maps(score.as_mapping())
    from score_data_generator.notation.sustain_carriers import allocate as sustain_allocate, carrier_maps as sustain_maps
    ensemble_notes = {**ensemble_notes, **sustain_maps(sustain_allocate(score, engraving))[1]}
    for group in score.grace_groups:
        for order, note in enumerate(group.notes):
            tones[note.note_id] = (events[group.anchor_event_id], group.group_id, order)
    rows = []
    owner_keys = ("page_id", "page_no", "system_id", "engraving_system_id", "native_system_number",
                  "measure_id", "measure_number", "display_staff_id", "semantic_staff_id", "voice_id", "view_local_staff_number")
    for obj in visual["objects"]:
        if not obj["class_key"].startswith("notehead_") and obj["class_key"] != "tablature_fret":
            continue
        if obj.get('owner_kind') == 'ossia_alternative':
            from score_data_generator.visual.geometry import geometry_for_shape
            matched = None if ossia_join is None else ossia_join['shape_owners'].get(obj.get('source_shape_number'))
            require(matched is not None and matched[5] == obj.get('alternative_note_id')
                and matched[4] == obj.get('alternative_event_id')
                and obj['semantic_event_ids'] == obj['tone_ids'] == [], 'OSSIA_STAFF_ACTUAL_LEAF_OWNER')
            shape = next(s for s in index.shapes if s.shape_number == obj['source_shape_number'])
            same(obj['geometry'], geometry_for_shape(index,shape), 'OSSIA_STAFF_ACTUAL_LEAF_GEOMETRY')
            continue
        if obj.get('owner_kind') == 'printed_reference':
            from score_data_generator.visual.extraction import _classify
            from score_data_generator.visual.geometry import geometry_for_shape
            matched = cue_heads.get(obj.get('source_shape_number'))
            require(matched is not None, 'CUE_STAFF_ACTUAL_HEAD_OWNER')
            event, shape = matched
            require(len(event['notes']) == 1 and obj.get('cue_event_id') == event['cue_event_id']
                and obj.get('cue_note_id') == event['notes'][0]['cue_note_id']
                and obj.get('source_svg_id') == event['cue_event_id']
                and obj.get('display_staff_id') == cue_join['plan']['target_staff_id']
                and obj.get('target_part_id') == cue_join['plan']['target_part_id']
                and obj.get('tone_ids') == obj.get('semantic_event_ids') == []
                and obj['class_key'] == _classify(index, shape), 'CUE_STAFF_REFERENCE_BINDING')
            same(obj['geometry'], geometry_for_shape(index, shape), 'CUE_STAFF_ACTUAL_HEAD_GEOMETRY')
            continue
        require(bool(obj["tone_ids"]) and all(tone in tones for tone in obj["tone_ids"]),
            "NOTEHEAD_ACTUAL_TONE_IDENTITY_MISSING")
        carrier = ensemble_notes.get(obj["tone_ids"][0])
        same(obj["tone_ids"], carrier['note_ids'] if carrier else [obj["tone_ids"][0]],
            "NOTEHEAD_ACTUAL_TONE_IDENTITY_MISSING")
        box = obj["geometry"]["bbox_xyxy"]
        for tone in obj["tone_ids"]:
            event, group, order = tones[tone]
            row = {key: obj[key] for key in owner_keys if key in obj}
            row.update(tone_id=tone, note_id=tone, event_id=event.event_id,
                source_event_id=event.source_event_id, visual_id=obj["visual_id"],
                center_px=[(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])
            if carrier is not None:
                row.update(semantic_staff_id=event.semantic_staff_id, voice_id=event.voice_id,
                    shared_native_carrier_id=carrier['carrier_id'])
            if group is not None:
                row.update(grace_group_id=group, grace_order=order)
            rows.append(row)
    return staff_truth(index, page_id, score, rows, visual_truth=visual, register_intent=register_intent, engraving=engraving)


def validate_page(output, page_no: int, score, engraving, context: dict, page_meta: dict, audit: dict, *, register_intent=None) -> tuple[dict, dict, list[str], list[str]]:
    prefix = f'page_{page_no:03d}'
    page_id = f'{score.score_id}_p{page_no:03d}'
    expanded = score.profile.expanded_notation
    index = context['index']
    final = payload(output / 'render' / (prefix + '.svg'))
    require(hashlib.sha256(final).hexdigest() == index.payload_sha256, 'FINAL_SVG_SHARED_INDEX_IDENTITY_MISMATCH')
    raw = payload(output / 'render' / (prefix + '.raw.svg'))
    require(raw.lstrip().startswith((b'<svg', b'<?xml')) and b'<!ENTITY' not in raw.upper(), 'INVALID_RAW_SVG')
    from score_data_generator.rendering.validation_context import FinalizedPageContext
    computed = context.get('finalized_context')
    if computed is not None:
        require(isinstance(computed, FinalizedPageContext), 'INVALID_IN_PROCESS_PAGE_CONTEXT')
        computed.verify_inputs(raw=raw, final=final, score=score, engraving=engraving, text_qualification=context['text_qualification'], raster_evidence=context['raster_evidence'], index=index)
    if expanded:
        from score_data_generator.execution.readability_quality import validate_clean_readability
        readability = None if computed is None else computed.readability_evidence()
        if readability is None:
            readability = validate_clean_readability(index, score)
        same(page_meta.get('readability'), readability, 'ACTUAL_READABILITY_EVIDENCE_MISMATCH')
    if computed is None:
        replayed = finalize_general_svg(raw.decode('utf-8'), context['text_outliner'], context['text_qualification'], score=score, engraving=engraving, raster_size=index.raster_size)
        if replayed != final:
            from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
            from score_data_generator.notation.part_silence import selection as selected_silence
            from score_data_generator.rendering.general_finalize import same_svg_namespace_serialization, replay_compact_namespace
            from score_data_generator.rendering.state_display_layout import same_namespace_replay
            require((grouped_meter_selected(score.as_mapping()) or selected_silence(score.as_mapping()) is not None) and same_svg_namespace_serialization(replayed, final) or same_namespace_replay(replayed, final, score, engraving.as_mapping(), index.raster_size) or replay_compact_namespace(raw, final, context['text_outliner'], context['text_qualification'], score=score, engraving=engraving, raster_size=index.raster_size), 'RAW_FINAL_SVG_RELATION_MISMATCH')
    same(context['text_outliner'].audit(index), context['text_page_audit'], 'ACTUAL_TEXT_PROVIDER_EVIDENCE_MISMATCH')
    image = png(output / 'raster' / (prefix + '.png'), index.raster_size)
    raster_evidence = context['raster_evidence']
    same(page_meta['raster_evidence'], raster_evidence, 'RASTER_EVIDENCE_CONTEXT_MISMATCH')
    require(raster_evidence['schema_version'] == RASTER_SCHEMA and raster_evidence['renderer'] == RASTER_RENDERER and (raster_evidence['normalization'] == 'Pillow_RGB_PNG_default_encoder'), 'UNSUPPORTED_RASTER_EVIDENCE_VERSION')
    require(raster_evidence['final_svg_sha256'] == hashlib.sha256(final).hexdigest(), 'RASTER_FINAL_SVG_BINDING_MISMATCH')
    require(raster_evidence['png_sha256'] == hashlib.sha256(payload(output / 'raster' / (prefix + '.png'))).hexdigest(), 'CLEAN_RASTER_CONTENT_MISMATCH')
    same(raster_evidence['raster_size'], list(index.raster_size), 'RASTER_EVIDENCE_FRAME_MISMATCH')
    require(raster_evidence['pixel_mode'] == 'RGB' and raster_evidence['background'] == '#ffffff' and (raster_evidence['dpi'] == 180) and (raster_evidence['system_fonts'] == 'FORBID'), 'UNSUPPORTED_RASTER_EVIDENCE_POLICY')
    visual, alignment, staff = (record(output / f'{prefix}.{kind}.json') for kind in ('visual', 'alignment', 'staff'))
    for actual, key in ((visual, 'visual_truth'), (alignment, 'alignment'), (staff, 'staff_truth')):
        same(actual, context[key], 'STORED_ACTUAL_TRUTH_CONTEXT_MISMATCH')
        require(actual.get('page_id') == page_id, 'ACTUAL_PAGE_IDENTITY_MISMATCH')
    require(visual.get('source') == 'actual_final_svg' and visual.get('coordinate_space') == 'CLEAN_PX', 'ACTUAL_VISUAL_FRAME_MISMATCH')
    require(visual.get('raster_size') == list(image.size) and visual.get('ontology_version') == ONTOLOGY_VERSION, 'VISUAL_FRAME_OR_ONTOLOGY_MISMATCH')
    require(alignment.get('semantic_sha256') == score.semantic_sha256 and alignment.get('training_admitted') is False, 'ALIGNMENT_SEMANTIC_IDENTITY_MISMATCH')
    from score_data_generator.dataset.piano_clearance import validate_clean as validate_piano_clearance
    validate_piano_clearance(score.as_mapping(), engraving.as_mapping(), visual, alignment, staff, final_svg_sha256=index.payload_sha256)
    from score_data_generator.dataset.adaptive_staff_gap import validate_clean as validate_adaptive_gap
    validate_adaptive_gap(score.as_mapping(), engraving.as_mapping(), visual, alignment, staff, final_svg_sha256=index.payload_sha256)
    from score_data_generator.dataset.cue_geometry import validate_clean as validate_cues
    validate_cues(score.as_mapping(), engraving.as_mapping(), visual, alignment, staff)
    from score_data_generator.dataset.ossia_geometry import validate_clean as validate_ossias
    validate_ossias(score.as_mapping(), engraving.as_mapping(), visual, alignment, staff)
    from score_data_generator.dataset.ensemble_display import validate_links as validate_ensemble_links
    validate_ensemble_links(score.as_mapping(), visual, alignment, engraving.as_mapping())
    if getattr(score.musical, 'piano_layout', None) is not None:
        from score_data_generator.dataset.piano_layout_ink import validate_clean_layout
        validate_clean_layout(score.as_mapping(), visual, staff)
    objects = {row['visual_id']: row for row in visual['objects']}
    require(len(objects) == len(visual['objects']), 'DUPLICATE_VISUAL_ID')
    for obj in objects.values():
        require(obj['ontology_id'] == ontology_id(obj['class_key']), 'UNKNOWN_VISUAL_ONTOLOGY')
        require(obj['page_id'] == page_id, 'VISUAL_OBJECT_PAGE_MISMATCH')
        finite_geometry(obj['geometry'], frame='CLEAN_PX')
        if expanded:
            check_page_geometry(obj['geometry'], image.size, obj['visual_id'])
    links = alignment['links']
    require({row['visual_id'] for row in links} == set(objects) and len(links) == len(objects), 'VISUAL_ALIGNMENT_CARDINALITY_MISMATCH')
    for link in links:
        obj = objects[link['visual_id']]
        same(link['event_ids'], obj['semantic_event_ids'], 'VISUAL_ALIGNMENT_EVENT_MISMATCH')
        same(link['note_ids'], obj['tone_ids'], 'VISUAL_ALIGNMENT_TONE_MISMATCH')
    relation_shapes = {number for relation in visual['relations'] for fragment in relation['fragments'] for number in fragment.get('shape_numbers', ())}
    if getattr(score, 'fingering_plan', None) is not None:
        from score_data_generator.dataset.fingering_geometry import validate_clean as validate_fingering
        validate_fingering(score.as_mapping(), engraving.as_mapping(), visual, alignment, staff)
        relation_shapes.update((number for row in visual['fingering_subsets'] for fragment in row['fragments'] for number in fragment['shape_numbers']))
    if getattr(score, 'piano_hand_plan', None) is not None:
        from score_data_generator.dataset.piano_hand_geometry import validate_clean as validate_piano_hands
        validate_piano_hands(score.as_mapping(), engraving.as_mapping(), visual, alignment, staff)
        relation_shapes.update((number for row in visual['piano_hands'] for fragment in row['fragments'] for label in fragment['labels'] for number in label['shape_numbers']))
        relation_shapes.update((number for row in visual['piano_hands'] for label in row['return_labels'] for number in label['shape_numbers']))
    if score.profile.is_percussion and score.measure_repeats is not None:
        from score_data_generator.visual.extraction import _owner_function
        from score_data_generator.visual.measure_repeats import validate_actual_repeat_ink
        page_measures = {n for s in engraving.systems if s.page_number == page_no for n in s.measure_numbers}
        validate_actual_repeat_ink(index, score, page_measures, _owner_function(index, score.as_mapping(), engraving.as_mapping(), page_no), visual, alignment, engraving=engraving)
    if score.profile.is_grouped or (score.profile.is_percussion and score.time_controls):
        from score_data_generator.execution.grouped_quality import validate_grouped_page
        validate_grouped_page(index, score, engraving, page_no, visual, alignment)
        if getattr(getattr(score.musical, 'tempo_timeline', None), 'policy_id', None) in {'anchored-tempo-curve-v1', 'anchored-tempo-curve-v2'}:
            from score_data_generator.dataset.tempo_curve_geometry import validate_clean
            validate_clean(score.as_mapping(), engraving.as_mapping(), visual, alignment, staff=staff)
        relation_shapes.update((number for control in visual['time_controls'] for fragment in control['fragments'] for number in fragment.get('shape_numbers', ())))
        relation_shapes.update((number for curve in visual.get('tempo_curves', ()) for fragment in curve['fragments'] for label in fragment['labels'] for number in label['shape_numbers']))
        if score.profile.is_musical:
            relation_shapes.update((number for key in ('harmonies', 'printed_tokens') for row in visual[key] for fragment in row['fragments'] for number in fragment.get('shape_numbers', ())))
    from .text_quality import validate_text_regions
    validate_text_regions(index, score, visual, relation_shapes=relation_shapes, image_size=image.size, page_policy=engraving.as_mapping().get('page_layout', {}), staff=staff, alignment=alignment, engraving=engraving.as_mapping())
    for relation in visual['relations']:
        for fragment in relation['fragments']:
            finite_geometry(fragment['geometry'], frame='CLEAN_PX')
            require(fragment['page_id'] == page_id, 'RELATION_FRAGMENT_PAGE_MISMATCH')
            if expanded:
                check_page_geometry(fragment['geometry'], image.size, fragment['fragment_id'])
    same(alignment['relations'], visual['relations'], 'RELATION_ALIGNMENT_MISMATCH')
    require(page_meta['relation_fragment_count'] == sum((len(row['fragments']) for row in visual['relations'])), 'RELATION_FRAGMENT_COUNT_MISMATCH')
    tones = {note.note_id: (event, note) for event in score.events for note in event.notes}
    if expanded:
        events = {event.event_id: event for event in score.events}
        for group in score.grace_groups:
            tones.update({note.note_id: (events[group.anchor_event_id], note) for note in group.notes})
        rebuilt = _v2_staff_from_actual(index, page_id, score, visual, register_intent, engraving=engraving)
        same(staff, rebuilt, 'ACTUAL_REGISTER_LEDGER_OR_GRACE_GEOMETRY_MISMATCH')
    surfaces = {row['surface_id']: StaffSurface(**row) for row in staff['surfaces']}
    require(staff['coordinate_space'] == 'RASTER_PIXEL' and staff['latent_geometry_status'] == 'FINAL_SVG_DERIVED', 'STAFF_FRAME_MISMATCH')
    same(staff['visible_staff_ink'], {'status': 'NOT_COMPUTED'}, 'UNMEASURED_VISIBLE_INK_CLAIM')
    checked = []
    from score_data_generator.notation.ensemble_display import carrier_maps, bindings_at
    ensemble_graph = score.as_mapping()
    _, ensemble_notes, _ = carrier_maps(ensemble_graph)
    from score_data_generator.notation.sustain_carriers import allocate as sustain_allocate, carrier_maps as sustain_maps
    ensemble_notes = {**ensemble_notes, **sustain_maps(sustain_allocate(ensemble_graph, engraving))[1]}
    for row in staff['notehead_staff_alignment']:
        require(row['tone_id'] in tones and row['visual_id'] in objects, 'NOTEHEAD_TONE_OR_VISUAL_OWNER_MISSING')
        event, note = tones[row['tone_id']]
        obj = objects[row['visual_id']]
        box = obj['geometry']['bbox_xyxy']
        same(row['center_px'], [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], 'NOTEHEAD_CENTER_GEOMETRY_MISMATCH')
        carrier = ensemble_notes.get(row['tone_id'])
        expected_owners = carrier['note_ids'] if carrier else [row['tone_id']]
        bindings = bindings_at(ensemble_graph, event.measure_index)
        printed_staff = bindings[event.voice_id]['display_staff_id'] if bindings else event.display_staff_id
        require(obj['tone_ids'] == expected_owners and row['display_staff_id'] == printed_staff, 'NOTEHEAD_DISPLAY_OWNERSHIP_MISMATCH')
        surface = surfaces[row['staff_coordinate']['staff_surface_id']]
        require(surface.display_staff_id == printed_staff and row['measure_id'] in surface.source_measure_ids, 'NOTEHEAD_PHYSICAL_OWNER_MISMATCH')
        actual = staff_coordinate(surface, tuple(row['center_px']), stationary_endpoints_only=expanded)
        require(actual['status'] == 'VALID', 'NOTEHEAD_COORDINATE_INVALID')
        unpitched = getattr(note, 'sound_kind', None) == 'unpitched'
        from score_data_generator.core.tablature import is_tab_view
        tab = is_tab_view(score)
        if tab:
            assigned = next((a for a in score.musical.tablature.assignments if a.note_id == note.note_id))
            expected = surface.line_count + 1 - 2 * assigned.string_number
        else:
            expected = note.display_staff_step if unpitched else expected_staff_step(asdict(note.written_pitch), notation_context(score, event), line_count=surface.line_count)
        observed = actual['continuous_staff_step_above_center']
        error = abs(expected - observed) / 2
        require(error <= PITCH_TOLERANCE_STAFF_SPACES, 'NOTEHEAD_PITCH_GEOMETRY_MISMATCH')
        same(row['staff_coordinate'], actual, 'STAFF_COORDINATE_RECORD_MISMATCH')
        check = row['tablature_geometry' if tab else 'unpitched_geometry' if unpitched else 'pitch_geometry']
        require(check['status'] == 'PASSED' and check['expected_staff_step'] == expected and (check['observed_staff_step'] == observed) and (check['error_staff_spaces'] == error), 'PITCH_GEOMETRY_RECORD_MISMATCH')
        checked.append(row['tone_id'])
    require(len(checked) == len(set(checked)) == page_meta['noteheads'], 'NOTEHEAD_CARDINALITY_MISMATCH')
    from score_data_generator.notation.measure_repeats import individually_printed_note_ids
    from score_data_generator.notation.beat_repeats import represented_event_ids as beat_represented_event_ids
    graph = score.as_mapping()
    beat_targets = beat_represented_event_ids(graph, engraving)
    beat_notes = {note['note_id'] for event in graph['events'] if event['event_id'] in beat_targets for note in event['notes']}
    expected_notes = [identity for identity in individually_printed_note_ids(graph, alignment['event_ids'], engraving=engraving) if identity not in beat_notes]
    same(sorted(checked), sorted(expected_notes), 'PAGE_TONE_MEMBERSHIP_MISMATCH')
    require(page_meta['page_id'] == page_id and page_meta['page_no'] == page_no, 'PAGE_METADATA_MISMATCH')
    same(page_meta['raster_size'], list(image.size), 'PAGE_METADATA_FRAME_MISMATCH')
    if engraving.layout is not None and engraving.layout.page_layout is not None:
        from score_data_generator.geometry.page_occupancy import measure_page_occupancy
        occupancy = measure_page_occupancy(score.as_mapping(), engraving.as_mapping(), visual, staff, collision_status=page_meta.get('readability', {}).get('status', 'NOT_COMPUTED'))
        same(page_meta.get('page_occupancy'), occupancy, 'ACTUAL_PAGE_OCCUPANCY_MISMATCH')
        require(occupancy['status'] == 'PASSED', 'PAGE_LAYOUT_DEBT', repr(occupancy['debt_reasons']))
    else:
        require('page_occupancy' not in page_meta, 'UNREQUESTED_PAGE_OCCUPANCY_POLICY')
    from score_data_generator.dataset.music_density import requested as density_requested
    if density_requested(score.as_mapping()):
        from score_data_generator.dataset.printed_density import measure_printed_density
        density = measure_printed_density(score.as_mapping(), engraving.as_mapping(), visual, staff)
        same(page_meta.get('music_density'), density, 'ACTUAL_PRINTED_DENSITY_MISMATCH')
    else:
        require('music_density' not in page_meta, 'UNREQUESTED_PRINTED_DENSITY')
    check_provider(index, audit, engraving.font_id, engraving.font_family, score=score, engraving=engraving, page_no=page_no)
    return (visual, staff, alignment['event_ids'], checked)
