"""Portable full sample joins and lazy image arrays, without generation code."""
from __future__ import annotations
from score_data_generator.contracts.score_schema import score_profile

import io
import struct

from .contract import MASK_ROLES, canonical_digest, require
from .graph import validate_graph_links


def _array(payload, mode, size):
    import numpy as np
    from PIL import Image
    with Image.open(io.BytesIO(payload)) as image:
        require(image.format == "PNG" and image.mode == mode and list(image.size) == size, "RASTER_FRAME_OR_MODE")
        return np.array(image, dtype=np.uint8, copy=True)


def _validate_render(provenance, parent, view, render, view_id, source, semantic, state_engraving, mei):
    """Validate shared score/view authority, independently of any one page."""
    from .views_graph import validate_source_projection
    from .percussion_techniques import validate_requested as validate_percussion_techniques, validate_mei as validate_percussion_mei
    validate_percussion_techniques(source, parent.get('source_percussion_technique_request'))
    if semantic is not source:
        validate_percussion_techniques(semantic, parent.get('source_percussion_technique_request'))
    from .fretted_source import validate_requested as validate_fretted_request, validate_mei as validate_fretted_mei
    validate_fretted_request(source, parent.get('source_fretted_request'))
    if semantic is not source:
        validate_fretted_request(semantic, parent.get('source_fretted_request'))
    validate_percussion_mei(semantic, mei)
    from .navigation import selected as navigation_selected, traversal as navigation_traversal
    if navigation_selected(semantic.get('navigation')):
        navigation_traversal(semantic)
    from .part_cue_overlay import validate_requested as validate_cue_requested
    validate_cue_requested(source, semantic, view.get('source_cue_overlay'))
    from .page_policy import selected_page_policy
    from .piano_display import validate_requested as validate_display, validate_inner_rests
    validate_display(source, semantic, (selected_page_policy(parent, view_id) or {}).get('piano_display'))
    validate_inner_rests(semantic, mei)
    from .state_display import algorithm_version, selected as state_display_selected
    from .harmony_source_authority import identity_for_parent
    state_algorithms = identity_for_parent(provenance, parent).get('algorithms', {})
    if algorithm_version(state_algorithms):
        require('engraving' in render, 'STATE_DISPLAY_ENGRAVING_REQUIRED')
    from .sustain_carriers import validate_mei as validate_sustain_mei
    sustain_plan = validate_sustain_mei(semantic, state_engraving, mei)
    validate_fretted_mei(semantic, mei,
        represented=(sustain_plan or {}).get('represented_relation_ids', ()))
    corrected_state_display = state_display_selected(state_engraving, algorithms=state_algorithms)
    if any((k in actual for actual in (source, semantic) for k in ('composition', 'harmony_response', 'harmony_bass', 'tempo_timeline', 'voicing', 'pitch_motion'))) or any((k in parent for k in ('source_composition', 'source_harmony_response', 'source_harmony_bass', 'source_tempo_timeline', 'source_voicing', 'source_pitch_motion'))):
        from .harmony_source_authority import identity_for_parent
        from .composition_source_authority import validate_sample_authority
        validate_sample_authority(identity_for_parent(provenance, parent), parent, source, semantic)
    if semantic.get('instrument_techniques', {}).get('policy_id') == 'instrument-techniques-v2':
        from .harmonics import validate_mei as validate_harmonic_mei
        validate_harmonic_mei(semantic, mei)
    from .piano_layout import validate_requested_layout
    validate_requested_layout(source, semantic, parent.get('source_piano_layout'))
    from .voicing import validate_requested_voicing
    validate_requested_voicing(source, semantic, parent.get('source_voicing'))
    from .pitch_motion import validate_requested_pitch_motion
    validate_requested_pitch_motion(source, semantic, parent.get('source_pitch_motion'))
    from .phrase_distribution import validate_requested_phrase_distribution
    validate_requested_phrase_distribution(source, semantic, parent.get('source_phrase_distribution'))
    from .measure_repeats import validate_requested_repeats
    validate_requested_repeats(source, semantic, parent.get('source_measure_repeats'))
    if semantic.get('measure_repeats', {}).get('policy', {}).get('policy_id') in {'previous-measure-repeat-v2', 'previous-measure-repeat-v3'}:
        from .measure_repeat_mei import validate_repeat_mei
        require(state_engraving is not None, 'MEASURE_REPEAT_ENGRAVING_REQUIRED')
        validate_repeat_mei(semantic, mei, state_engraving)
    from .beat_repeats import validate_requested_repeats as validate_requested_beat_repeats
    validate_requested_beat_repeats(source, semantic, parent.get('source_beat_repeats'))
    from .rhythm_slash import validate_requested as validate_requested_rhythm_slash
    validate_requested_rhythm_slash(source, semantic, parent.get('source_rhythm_slash'))
    from .register_plan import validate_requested as validate_register
    validate_register(source, semantic, parent.get('source_register_plan'))
    from .score_variation import validate_requested as validate_variation
    validate_variation(source, semantic, parent.get('source_score_variation'))
    from .piano_hand import validate_requested as validate_hands
    validate_hands(source, semantic, parent.get('source_piano_hand_plan'))
    from .fingering import validate_requested as validate_fingers
    validate_fingers(source, semantic, parent.get('source_fingering_plan'))
    from .ossia import validate_requested as validate_ossia
    validate_ossia(source, semantic, parent.get('source_ossia_plan'))
    if 'rhythm_slash' in semantic:
        from .rhythm_slash_ink import validate_rhythm_slash_mei
        validate_rhythm_slash_mei(semantic, mei)
    if any(('logical_leaves' in r for r in semantic['relations'])):
        from .rational_boundaries import validate_mei as validate_global_tuplet_mei
        validate_global_tuplet_mei(semantic, mei)
    if semantic.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2':
        from .measure_repeat_mei import validate_repeat_mei
        require(state_engraving is not None, 'BEAT_REPEAT_ENGRAVING_REQUIRED')
        validate_repeat_mei(semantic, mei, state_engraving)
    from .meter_timeline import validate_requested_meter_timeline
    validate_requested_meter_timeline(source, semantic, parent.get('source_meter_timeline'))
    if 'source_print_allocation' in parent:
        from .print_allocation import validate_sample_allocation
        require('engraving' in render, 'PRINT_ALLOCATION_ENGRAVING_REQUIRED')
        validate_sample_allocation(parent, source, semantic, render, state_engraving, view_id)
        from .document_authority import validate_sample
        from .harmony_source_authority import identity_for_parent
        validate_sample(identity_for_parent(provenance, parent), parent, source)
    require((source.get('polyphony') is not None) == ('source_polyphony_policy' in parent), 'SOURCE_POLYPHONY_POLICY_REQUIRED')
    if 'source_polyphony_policy' in parent:
        require(source['polyphony'].get('policy') == parent['source_polyphony_policy'] and semantic.get('polyphony') == source['polyphony'], 'SOURCE_POLYPHONY_POLICY_BINDING')
    from .accompaniment_patterns import validate_requested_metered_continuity
    from score_data_generator.notation.accompaniment_patterns import METERED_POLICY
    poly = source.get('polyphony')
    metered = type(poly) is dict and type(poly.get('policy')) is dict and (poly['policy'].get('policy_id') == METERED_POLICY)
    require(metered == ('source_metered_continuity' in parent), 'SOURCE_METERED_CONTINUITY_REQUIRED')
    validate_requested_metered_continuity(source, semantic, parent.get('source_metered_continuity'))
    from .rhythm_section import validate_requested_band
    validate_requested_band(source, semantic, parent.get('source_rhythm_section_request'))
    from .pedal_timeline import validate_requested_pedal
    validate_requested_pedal(source, semantic, parent.get('source_pedal_request'))
    from .structured_harmony import validate_requested_harmony
    harmony_observation = validate_requested_harmony(source, semantic, parent.get('source_structured_harmony'))
    from .harmony_response import validate_response_source
    validate_response_source(source)
    if semantic is not source:
        validate_response_source(semantic)
    harmony_mei_observation = None
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
    if (source.get('structured_harmony') or {}).get('policy', {}).get('policy_id') == EXTENSIONS_POLICY:
        from .harmony_source_authority import identity_for_parent, validate_sample_authority
        validate_sample_authority(identity_for_parent(provenance, parent), parent, source, semantic)
        from .harmony_mei import validate_harmony_mei
        harmony_mei_observation = validate_harmony_mei(semantic, mei, engraving=state_engraving)
    elif 'harmony_response' in source or 'harmony_bass' in source or (source.get('structured_harmony') or {}).get('policy', {}).get('policy_id') == 'structured-harmony-timeline-v1':
        from .harmony_mei import validate_harmony_mei
        harmony_mei_observation = validate_harmony_mei(semantic, mei, engraving=state_engraving)
    from .ensemble_interaction import validate_requested_interaction
    interaction_observation = validate_requested_interaction(source, semantic, parent.get('source_ensemble_interaction_request'))
    if interaction_observation is not None:
        from .quartet_authority import identity_for_parent, validate_sample_authority
        validate_sample_authority(identity_for_parent(provenance, parent), parent, source, semantic)
    if 'source_view_bundle_policy' in parent:
        from score_data_generator.notation.view_bundles import validate_manifest_selection
        validate_manifest_selection(parent, source)
        from .instrumental_authority import identity_for_parent, validate_sample_authority
        validate_sample_authority(identity_for_parent(provenance, parent), parent, source, semantic)
    if view is not parent:
        projection = validate_source_projection(source, semantic)
        require(view_id == projection['view_id'], 'VIEW_SAMPLE_SOURCE_BINDING')
    return corrected_state_display, interaction_observation, harmony_observation, harmony_mei_observation


def _render_observations(session, provenance, parent, view, render, view_id, source, semantic, engraving, mei):
    def validate():
        return _validate_render(provenance, parent, view, render, view_id, source, semantic, engraving, mei)

    if session is None:
        return validate()
    # Include every actual argument. In particular a projected view with
    # identical JSON is not the parent, and has extra projection checks.
    inputs = dict(provenance=provenance, parent=parent, render=render, view_id=view_id,
                  source=source, engraving=engraving)
    if view is not parent:
        inputs['view'] = view
    if semantic is not source:
        inputs['semantic'] = semantic
    return session.render_observations(inputs, mei, validate)


def load_sample(dataset, row, *, requested_targets=(), decode_images=True):
    if getattr(dataset, 'temporal_package', False):
        from .temporal_product import load_sample as load_temporal
        return load_temporal(dataset, row, requested_targets=requested_targets, decode_images=decode_images)
    if 'capture_kind' in row:
        from .fold_contract import CAPTURE_KIND
        require(row['capture_kind'] == CAPTURE_KIND, 'UNSUPPORTED_CAPTURE_KIND')
        from .fold_capture import load_fold_sample
        return load_fold_sample(dataset, row, requested_targets=requested_targets, decode_images=decode_images)
    roles = row['roles']
    parent = dataset.parents[row['parent_id']]
    from .views_graph import selected_view
    view = selected_view(parent, row.get('view_id'))
    render = dataset.index.render(row) if hasattr(dataset, 'index') else next((r for r in view['renders'] if r['font_id'] == row['font_id']))
    decoded = {}

    def json(path):
        if path not in decoded:
            decoded[path] = dataset.json(path)
        return decoded[path]
    source = json(parent['semantic'])
    semantic, document = (json(view['semantic']), json(render['document']))
    from .meter_timeline import timeline_policy
    state_engraving = json(render['engraving']) if 'engraving' in render else None
    mei = dataset.payload(render['mei'])
    (corrected_state_display, interaction_observation, harmony_observation,
     harmony_mei_observation) = _render_observations(
        getattr(dataset, 'render_session', getattr(dataset, 'session', None)),
        dataset.manifest['source'], parent, view, render,
        row.get('view_id'), source, semantic, state_engraving, mei)
    if score_profile(semantic) == 'musical':
        require(row.get('view_id') == (semantic['view_projection']['view_id'] if semantic['view_projection'] else 'full_score'), 'VIEW_SAMPLE_IDENTITY')
    else:
        require('view_id' not in row, 'VIEW_REQUIRES_VERSIONED_SOURCE')
    visual_payload, staff_payload = (json(roles['visual']), json(roles['staff_truth']))
    visual = visual_payload.get('visual_truth', visual_payload)
    staff = staff_payload.get('staff_truth', staff_payload)
    alignment, metadata = (json(roles['alignment']), json(roles['staff_metadata']))
    transform = json(roles['transform']) if roles['transform'] else None
    if 'rhythm_slash' in semantic:
        from .rhythm_slash_ink import validate_rhythm_slash_staff
        if transform:
            clean = dataset.by_id[row['clean_parent_id']]
            clean_visual = json(clean['roles']['visual'])
            clean_staff = json(clean['roles']['staff_truth'])
            validate_rhythm_slash_staff(semantic, clean_visual.get('visual_truth', clean_visual), clean_staff.get('staff_truth', clean_staff))
        else:
            validate_rhythm_slash_staff(semantic, visual, staff)
    from .page_policy import selected_page_policy
    selected_page = selected_page_policy(parent, row.get('view_id')) or {}
    if selected_page.get('tab_rest_placement') is not None:
        from .tab_rest import validate_lanes
        require('engraving' in render, 'TAB_REST_ENGRAVING_REQUIRED')
        if transform:
            clean = dataset.by_id[row['clean_parent_id']]
            clean_visual = json(clean['roles']['visual'])
            clean_staff = json(clean['roles']['staff_truth'])
            validate_lanes(semantic, json(render['engraving']), clean_visual.get('visual_truth', clean_visual), clean_staff.get('staff_truth', clean_staff), json(clean['roles']['alignment']))
        else:
            validate_lanes(semantic, json(render['engraving']), visual, staff, alignment)
    if 'tab_tie_repair_markers' in metadata or selected_page.get('tab_rest_placement') is not None:
        from .tab_tie import validate_repair_inventory
        if transform:
            require('tab_tie_repair_markers' not in metadata, 'TAB_TIE_CHILD_USES_CLEAN_MARKERS')
            clean = dataset.by_id[row['clean_parent_id']]
            cv, cs = json(clean['roles']['visual']), json(clean['roles']['staff_truth'])
            validate_repair_inventory(semantic, json(render['engraving']), cv.get('visual_truth', cv),
                json(clean['roles']['staff_metadata']), cs.get('staff_truth', cs))
        else:
            validate_repair_inventory(semantic, json(render['engraving']), visual, metadata, staff)
    part_policy = selected_page.get('part_labels')
    part_engraving = state_engraving if corrected_state_display else None
    if part_policy is not None or any((key in selected_page for key in ('part_label_display', 'tempo_presentation', 'tempo_curve_presentation', 'document_context', 'repeat_display', 'piano_hands'))) or 'piano_hand_plan' in semantic or (semantic.get('measure_repeats', {}).get('policy', {}).get('policy_id') in {'previous-measure-repeat-v2', 'previous-measure-repeat-v3'}) or ((semantic.get('tempo_timeline') or {}).get('policy_id') in {'anchored-tempo-curve-v1', 'anchored-tempo-curve-v2'}) or ('expression_plan' in (semantic.get('musical_notation') or {})):
        require('engraving' in render, 'PART_LABELS_ENGRAVING_REQUIRED')
        part_engraving = json(render['engraving'])
    from .capture_source import validate_capture_sample
    validate_capture_sample(getattr(dataset, 'manifest', {}).get('source', {}), parent, row, transform, index=getattr(dataset, 'capture_index', None))
    validate_graph_links(semantic, visual, alignment, document, row, render['page_order'], _session=getattr(dataset, 'session', None), _engraving=part_engraving, _staff=staff, _content_keys=(dataset.files[view['semantic']]['sha256'], dataset.files[render['document']]['sha256']))
    if transform and {'state_context', 'tonal_context'}.intersection((semantic.get('grammar_plan') or {}).get('policy', {})):
        from .state_context import validate_state_context_capture
        clean = dataset.by_id[row['clean_parent_id']]
        validate_state_context_capture(visual, json(clean['roles']['visual']), engraving=part_engraving, transform=transform)
    from score_data_generator.notation.tab_presentation import printed_tuplet_selection
    if transform and printed_tuplet_selection(semantic) is not None:
        from .tuplets import validate_tuplet_capture_parent
        clean = dataset.by_id[row['clean_parent_id']]
        validate_tuplet_capture_parent(semantic, visual, alignment, json(clean['roles']['visual']), transform=transform)
    if transform and timeline_policy(semantic) is not None:
        from .meter_timeline_ink import validate_meter_timeline_capture_parent
        clean = dataset.by_id[row['clean_parent_id']]
        validate_meter_timeline_capture_parent(semantic, visual, alignment, json(clean['roles']['visual']), engraving=part_engraving, transform=transform)
    if transform and 'measure_repeats' in semantic:
        from .measure_repeat_ink import validate_repeat_capture_parent
        clean = dataset.by_id[row['clean_parent_id']]
        validate_repeat_capture_parent(semantic, visual, alignment, json(clean['roles']['visual']), transform, engraving=part_engraving)
    if transform and 'beat_repeats' in semantic:
        from .beat_repeat_ink import validate_beat_repeat_capture_parent
        clean = dataset.by_id[row['clean_parent_id']]
        validate_beat_repeat_capture_parent(semantic, visual, alignment, json(clean['roles']['visual']), transform, engraving=part_engraving)
    if transform and 'rhythm_slash' in semantic:
        from .rhythm_slash_ink import validate_rhythm_slash_capture_parent
        clean = dataset.by_id[row['clean_parent_id']]
        validate_rhythm_slash_capture_parent(semantic, visual, alignment, json(clean['roles']['visual']), transform, engraving=part_engraving)
    if transform and 'sustain_carriers' in visual:
        from .sustain_carriers import validate_capture as validate_sustain_capture
        clean = dataset.by_id[row['clean_parent_id']]
        validate_sustain_capture(visual, alignment, json(clean['roles']['visual']), transform)
    if transform and semantic.get('instrument_techniques', {}).get('harmonics'):
        from .harmonics import validate_capture as validate_harmonic_capture
        clean = dataset.by_id[row['clean_parent_id']]
        validate_harmonic_capture(semantic, visual, json(clean['roles']['visual']), transform)
    if transform and semantic.get('pedal_timeline') is not None:
        from .pedal_timeline import validate_pedal_capture_parent
        clean = dataset.by_id[row['clean_parent_id']]
        validate_pedal_capture_parent(semantic, visual, alignment, json(clean['roles']['visual']), transform)
    if transform and semantic.get('percussion_technique_plan') is not None:
        from .percussion_techniques import validate_capture
        clean = dataset.by_id[row['clean_parent_id']]
        validate_capture(semantic, visual, json(clean['roles']['visual']), transform)
    if transform and any((c.get('kind') == 'articulation' and c.get('value') in {'fall', 'doit', 'scoop', 'plop'} for c in semantic.get('notation_controls', ()))):
        from score_data_generator.geometry.directional_gesture import validate_capture as validate_gesture_capture
        clean = dataset.by_id[row['clean_parent_id']]
        validate_gesture_capture(visual, json(clean['roles']['visual']), transform)
    if transform and (semantic.get('tablature') or {}).get('instructions'):
        from .guitar_instructions import validate_capture as validate_guitar_capture
        clean = dataset.by_id[row['clean_parent_id']]
        validate_guitar_capture(semantic, visual, alignment, json(clean['roles']['visual']), transform)
    if transform and (semantic.get('tablature') or {}).get('harmony_chart') is not None:
        from .guitar_chart import validate_capture as validate_chart_capture
        clean = dataset.by_id[row['clean_parent_id']]
        validate_chart_capture(semantic, visual, alignment, json(clean['roles']['visual']), transform)
    if transform and (semantic.get('tablature') or {}).get('bends'):
        from .tab_bends import validate_bend_capture_parent
        clean = dataset.by_id[row['clean_parent_id']]
        validate_bend_capture_parent(semantic, visual, alignment, json(clean['roles']['visual']))
    require(parent['document_id'] == semantic['document_id'] and view['part_order'] == [p['part_id'] for p in semantic['parts']], 'DOCUMENT_PART_ORDER')
    require(metadata.get('schema_version') == 'omr_staff_targets_v3' and metadata['coordinate_space'] == row['coordinate_frame'], 'TARGET_SCHEMA_OR_FRAME')
    require(metadata['page_id'] == row['page_id'] and metadata['raster_size'] == row['raster_size'], 'TARGET_PAGE_OR_SIZE')
    require(metadata.get('training_admitted') is False and metadata.get('recognition_prediction') is False, 'TARGET_SCOPE')
    require(visual['raster_size'] == row['raster_size'] and visual['coordinate_space'] == row['coordinate_frame'], 'VISUAL_FRAME')
    expected = 'RASTER_PIXEL' if transform is None else 'DEGRADED_RASTER_PIXEL'
    require(staff['page_id'] == row['page_id'] and staff['coordinate_space'] == expected, 'LATENT_STAFF_FRAME')
    require(staff.get('surfaces') and len(staff['surfaces']) == metadata['staff_instance_count'], 'STAFF_INSTANCE_MEMBERSHIP')
    if transform:
        if score_profile(semantic) == 'musical':
            from .views_graph import validate_view_capture_lineage
            validate_view_capture_lineage(row, transform, visual_payload)
        require(all((transform[key] == row[key] for key in ('split', 'split_family', 'clean_parent_id'))), 'TRANSFORM_LINEAGE')
        require(canonical_digest(transform['transform']) == canonical_digest(metadata['clean_to_degraded_frame']) == canonical_digest(staff['clean_to_degraded_frame']) == canonical_digest(visual['clean_to_degraded_frame']), 'TRANSFORM_TARGET_BINDING')
    from .paper_capture import PAPER_ALGORITHM, validate_paper_capture
    from .sheet_capture import SHEET_ALGORITHM, validate_sheet_capture, validate_sheet_arrays
    from .optical_capture import ALGORITHM as OPTICAL_ALGORITHM, validate_optical_capture, validate_optical_arrays
    optical = transform is not None and transform.get('algorithm_id') == OPTICAL_ALGORITHM
    sheet = transform is not None and transform.get('algorithm_id') == SHEET_ALGORITHM
    paper = transform is not None and transform.get('algorithm_id') in {PAPER_ALGORITHM, 'paper_uv_dried_fiber_material_v2', 'paper_uv_deep_residual_material_v1'}
    require(('paper_appearance' in row) == (paper or sheet or optical), 'PAPER_APPEARANCE_REQUIRED_BY_POLICY')
    if paper:
        validate_paper_capture(transform, staff)
    if sheet:
        validate_sheet_capture(transform, staff)
    optical_transform = None
    corner_binding = None
    if optical:
        if transform.get('preset') == 'local_corner_curl':
            from .local_corner import validate_child_source
            corner_binding = validate_child_source(dataset, row, transform)
        optical_transform = validate_optical_capture(transform, staff, return_transform=True, _session=getattr(dataset, 'session', None), _source_binding={'source_sha256': dataset.files[parent['semantic']]['sha256'], 'view_sha256': dataset.files[view['semantic']]['sha256'], 'clean_parent_id': row['clean_parent_id'], 'view_id': row.get('view_id'), 'font_id': row['font_id'], 'page_id': row['page_id'], 'clean_image_sha256': transform['clean_image_sha256']})
        require(set(row['paper_appearance']) == set(transform['appearance_support']), 'OPTICAL_ARRAY_ROLES')
        if transform['optics']['appearance'].get('show_through') is not None:
            from .show_through import validate_metadata_binding
            validate_metadata_binding(dataset, row, transform)
        if 'composition' in transform['optics']:
            from .paper_material import validate_metadata_binding
            validate_metadata_binding(dataset, row, transform)
        elif transform['optics']['appearance'].get('paper_aging') is not None:
            from .paper_aging import validate_metadata_binding
            validate_metadata_binding(dataset, row, transform)
    from score_data_generator.notation.capability_routing import mixed_selected
    from score_data_generator.notation.musical_variety import selected as varied_music
    mixed = mixed_selected(semantic.get('score_variation'))
    varied = varied_music(semantic.get('score_variation'))
    strategy = semantic.get('composition_strategy') is not None
    replay = clean_payload = None
    if transform and (mixed or varied or strategy):
        from .primitive_transport import PrimitiveTransport, validate_object_transport
        clean_payload = json(dataset.by_id[row['clean_parent_id']]['roles']['visual'])
        replay = PrimitiveTransport(transform['transform'], page_map=optical_transform, conservative_clean_bbox=True)
        validate_object_transport(clean_payload.get('visual_truth', clean_payload), visual, replay, prefix='MIXED_ENSEMBLE_CAPTURE_OBJECT' if mixed else 'STRATEGY_MUSIC_CAPTURE_OBJECT' if strategy else 'VARIED_MUSIC_CAPTURE_OBJECT')
    if transform and any(r['kind'] == 'slur' for r in semantic['relations']):
        from .slur_contour import validate_capture as validate_slur_capture
        clean_row = dataset.by_id[row['clean_parent_id']]
        if clean_payload is None:
            clean_payload = json(clean_row['roles']['visual'])
        if replay is None:
            from .primitive_transport import PrimitiveTransport
            replay = PrimitiveTransport(transform['transform'], page_map=optical_transform, conservative_clean_bbox=True)
        validate_slur_capture(semantic, visual, alignment, clean_payload.get('visual_truth', clean_payload),
            json(clean_row['roles']['alignment']), replay)
    if transform and any(r['kind'] == 'tie' for r in semantic['relations']):
        from .primitive_transport import PrimitiveTransport, validate_tie_transport
        if clean_payload is None:
            clean_payload = json(dataset.by_id[row['clean_parent_id']]['roles']['visual'])
        if replay is None:
            replay = PrimitiveTransport(transform['transform'], page_map=optical_transform, conservative_clean_bbox=True)
        validate_tie_transport(clean_payload.get('visual_truth', clean_payload), visual, replay)
    from .harmony_display import load_tempo_order
    harmony_tempo_observation = load_tempo_order(dataset, row, semantic, visual, alignment, transform, json, capture_map=optical_transform, engraving=json(render['engraving']) if 'engraving' in render else None)
    from .expression_graph import load_expression_points
    expression_observation = load_expression_points(dataset, row, semantic, visual, alignment, transform, json, capture_map=optical_transform, engraving=json(render['engraving']) if 'engraving' in render else None)
    from .tempo_curve_geometry import load_tempo_curves
    tempo_curve_observation = load_tempo_curves(dataset, row, semantic, visual, alignment, transform, json, capture_map=optical_transform, engraving=part_engraving, staff=staff, document=document)
    from .state_display import load_state_display
    state_display_observation = load_state_display(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform, engraving=state_engraving)
    payloads = {role: dataset.payload(roles[role]) for role in ('image', *MASK_ROLES)}
    for role, payload in payloads.items():
        require(payload[:16] == b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' and len(payload) >= 33, 'PNG_HEADER')
        width, height, depth, color, compression, filtering, interlace = struct.unpack('>IIBBBBB', payload[16:29])
        require([width, height] == row['raster_size'] and depth == 8 and (color == (2 if role == 'image' else 0)) and ((compression, filtering, interlace) == (0, 0, 0)), 'PNG_HEADER_FRAME_OR_MODE')
    for role in MASK_ROLES:
        require(dataset.files[roles[role]]['sha256'] == metadata['payload_sha256'][role], 'TARGET_CONTENT_BINDING')
    arrays = payloads
    if decode_images:
        import numpy as np
        arrays = {role: _array(payload, 'RGB' if role == 'image' else 'L', row['raster_size']) for role, payload in payloads.items()}
        for role in MASK_ROLES[1:]:
            require(not np.any((arrays[role] != 0) & (arrays[role] != 255)), 'NONBINARY_MASK')
            arrays[role] = arrays[role] != 0
        require(not np.any(arrays['overlap_ignore'] & (arrays['amodal_staff_coverage'] == 0)), 'IGNORE_OUTSIDE_STAFF')
        require(np.any(arrays['amodal_staff_coverage']) and (not np.any((arrays['amodal_staff_coverage'] != 0) & ~arrays['sampling_valid_mask'])), 'UNDEFINED_STAFF_SUPPORT')
    paper_arrays = {}
    if paper or sheet or optical:
        for name, path in row['paper_appearance'].items():
            payload = dataset.payload(path)
            require(payload[:16] == b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR' and len(payload) >= 33, 'PAPER_PNG_HEADER')
            header = struct.unpack('>IIBBBBB', payload[16:29])
            require(list(header[:2]) == row['raster_size'] and header[2:] == (8, 0, 0, 0, 0), 'PAPER_PNG_HEADER_FRAME')
            paper_arrays[name] = _array(payload, 'L', row['raster_size']) if decode_images else payload
        if decode_images:
            if optical:
                validate_optical_arrays(transform, paper_arrays, arrays['sampling_valid_mask'], _transform=optical_transform)
            elif sheet:
                validate_sheet_arrays(transform, paper_arrays, arrays['sampling_valid_mask'])
            else:
                validate_paper_capture(transform, staff, paper_arrays, arrays['sampling_valid_mask'])
    show_through_result = None
    if optical and decode_images and (transform['optics']['appearance'].get('show_through') is not None):
        from .show_through import replay_show_through
        show_through_result = replay_show_through(dataset, row, transform, paper_arrays['show_through_attenuation'], optical_transform)
    feature_result = None
    aging_result = None
    material_result = None
    if optical and 'composition' in transform['optics']:
        material_result = {'status': 'METADATA_VALIDATED_PIXEL_REPLAY_NOT_RUN', 'final_rgb_status': 'NOT_RUN_METADATA_ONLY'}
        if decode_images:
            from .paper_material import replay_material
            material_result = replay_material(dataset, row, transform, paper_arrays, arrays['image'], optical_transform)
    elif optical and transform['optics']['appearance'].get('paper_aging') is not None:
        aging_result = {'status': 'METADATA_VALIDATED_PIXEL_REPLAY_NOT_RUN', 'final_rgb_status': 'NOT_RUN_METADATA_ONLY'}
        if decode_images:
            from .paper_aging import replay_paper_aging
            aging_result = replay_paper_aging(dataset, row, transform, paper_arrays, arrays['image'], optical_transform)
    if optical:
        from .feature_capture import load_feature_capture
        feature_result = load_feature_capture(dataset, row, transform, json, output_rgb=arrays['image'] if decode_images else None, _transform=optical_transform)
    corner_result = None
    if corner_binding is not None:
        corner_result = {'status': 'SOURCE_FRAME_VALIDATED_PIXEL_REPLAY_NOT_RUN', 'final_rgb_status': 'NOT_RUN_METADATA_ONLY', 'clean_sample_id': corner_binding['clean_sample_id'], 'exact_visible_glyph_ink': 'NOT_COMPUTED', 'calibrated_camera': 'NOT_COMPUTED'}
        if decode_images:
            from score_data_generator.optics.paper_material_policy import POLICY_SHOW_THROUGH_CORNER
            if transform['optics'].get('composition', {}).get('policy_id') == POLICY_SHOW_THROUGH_CORNER:
                require(material_result is not None and material_result['final_rgb_status'] == 'FINAL_RGB_PROXY_REPLAYED', 'LOCAL_CORNER_MATERIAL_REPLAY_REQUIRED')
                corner_result = {'status': 'SOURCE_FRAME_AND_MATERIAL_REPLAYED', 'final_rgb_status': material_result['final_rgb_status'], 'clean_sample_id': corner_binding['clean_sample_id'], 'rgb_pixels_compared': material_result['rgb_pixels_compared'], 'rgb_max_error_lsb_per_channel': material_result['rgb_max_error_lsb_per_channel'], 'scalar_max_error_lsb': material_result['scalar_max_error_lsb'], 'exact_visible_glyph_ink': 'NOT_COMPUTED', 'calibrated_camera': 'NOT_COMPUTED'}
            else:
                from .local_corner import replay_pixels
                corner_result = replay_pixels(dataset, row, transform, optical_transform, paper_arrays, arrays['image'], corner_binding)
    result = {**{k: row[k] for k in ('sample_id', 'parent_id', 'clean_parent_id', 'split_family', 'split', 'font_id', 'page_id', 'page_no', 'coordinate_frame')}, **arrays, 'image_sha256': dataset.files[roles['image']]['sha256'], 'semantic': semantic, 'mei': mei, 'visual': visual, 'alignment': alignment, 'alignment_coordinate_frame': 'CLEAN_PX', 'staff_truth': staff, 'staff_metadata': metadata, 'transform': transform, 'document': document, 'document_fragments': visual_payload.get('document_fragments', []), 'part_order': list(view['part_order']), 'page_order': list(render['page_order']), 'visible_staff_ink': {'status': 'NOT_COMPUTED', 'reason': 'not rendered contribution or segmentation prediction'}, 'rendered_staff_contribution': {'status': 'NOT_COMPUTED'}, 'target_diagnostics': {}, 'training_admitted': False, 'recognition_prediction': False}
    if paper or sheet or optical:
        result['paper_appearance'] = paper_arrays
    if feature_result is not None:
        result['small_features'] = feature_result
    if corner_result is not None:
        result['local_corner'] = corner_result
    if show_through_result is not None:
        result['show_through'] = show_through_result
    if aging_result is not None:
        result['paper_aging'] = aging_result
    if material_result is not None:
        result['paper_material'] = material_result
    from .clean_observation_inputs import sample_clean_inputs
    clean_inputs = sample_clean_inputs(dataset, row, render, semantic, json)
    from .page_layout import load_page_occupancy
    occupancy = load_page_occupancy(dataset, row, render, semantic, json, _inputs=clean_inputs)
    if occupancy is not None:
        result['page_occupancy'] = occupancy
    from .document_presentation import load_document_presentation
    document_presentation = load_document_presentation(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if document_presentation is not None:
        result['document_presentation'] = document_presentation
    from .part_labels import load_part_labels
    part_labels = load_part_labels(dataset, row, render, source, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if part_labels is not None:
        result['part_labels'] = part_labels
    if interaction_observation is not None:
        result['ensemble_interaction'] = interaction_observation
    if harmony_observation is not None:
        result['harmony_extensions'] = harmony_observation
    if harmony_mei_observation is not None:
        result['harmony_mei'] = harmony_mei_observation
    if state_display_observation is not None:
        result['state_display'] = state_display_observation
    if harmony_tempo_observation is not None:
        result['harmony_tempo_order'] = harmony_tempo_observation
    if tempo_curve_observation is not None:
        result['tempo_curves'] = tempo_curve_observation
    if expression_observation is not None:
        result['expression_points'] = expression_observation
    from .text_lanes import load_text_lanes
    from .technique_presentation import load as load_technique_presentation
    load_technique_presentation(dataset, row, render, semantic, visual, alignment, json)
    text_lanes = load_text_lanes(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if text_lanes is not None:
        result['text_lanes'] = text_lanes
    from .printed_density import load_printed_density
    density = load_printed_density(dataset, row, render, semantic, json, _inputs=clean_inputs)
    if density is not None:
        result['music_density'] = density
    if score_profile(semantic) == 'musical':
        result.update(source_semantic=source, view_id=row['view_id'], score_view=semantic['view_projection'], printed_tokens={'semantic': (semantic['view_projection'] or {}).get('printed_tokens', []), 'actual': visual['printed_tokens']}, harmony={'semantic': semantic['harmonies'], 'actual': visual['harmonies']})
        if semantic.get('musical_notation') is not None and semantic.get('sound_kind', 'pitched') == 'pitched':
            result['harmony']['display_spelling'] = semantic['harmony_displays']
    if semantic.get('tablature') is not None:
        from .tablature_graph import validate_tablature_sample
        result['tablature'] = validate_tablature_sample(semantic, visual, alignment, staff, metadata, transform, engraving=state_engraving, _capture_map=optical_transform)
    from .piano_layout_ink import validate_layout_sample
    if semantic.get('percussion_grace_plan') is not None:
        from .percussion_graph import validate_grace_staff
        validate_grace_staff(semantic, staff)
    validate_layout_sample(dataset, row, semantic, visual, staff, transform, json, capture_map=optical_transform)
    from .piano_hand import load as load_piano_hands
    hand_observation = load_piano_hands(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if hand_observation is not None:
        result['piano_hands'] = hand_observation
    from .fingering import load as load_fingering
    fingering_observation = load_fingering(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if fingering_observation is not None:
        result['fingering'] = fingering_observation
    from .piano_clearance import load as load_piano_clearance
    clearance = load_piano_clearance(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if clearance is not None:
        result['piano_clearance'] = clearance
    from .adaptive_staff_gap import load as load_adaptive_gap
    spacing = load_adaptive_gap(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if spacing is not None:
        result['adaptive_staff_gap'] = spacing
    from .piano_display import load as load_piano_display
    display = load_piano_display(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform)
    if display is not None:
        result['piano_display'] = display
    from .cue_geometry import load as load_cues
    cues = load_cues(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform, staff=staff)
    if cues is not None:
        result['cues'] = cues
    from .ossia_geometry import load as load_ossias
    ossias = load_ossias(dataset, row, render, semantic, visual, alignment, transform, json, capture_map=optical_transform, staff=staff)
    if ossias is not None:
        result['ossias'] = ossias
    for target in requested_targets:
        value = result.get(target)
        result['target_diagnostics'][target] = {'status': 'NOT_COMPUTED', 'reason': 'requested target is not provided'} if target not in result else value if isinstance(value, dict) and value.get('status') == 'NOT_COMPUTED' else {'status': 'AVAILABLE'}
    return result
