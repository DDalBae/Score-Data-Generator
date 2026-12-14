"""Prepublication text disposition and actual source-owned notation ink."""
from dataclasses import asdict

from .quality_io import finite_geometry, require, same
from score_data_generator.geometry.register_domain import check_page_geometry


def _glissando_label(index, score, visual, region):
    notation = score.musical_notation
    require(notation is not None and notation.policy_id == "common-pitched-notation-v1",
        "GLISSANDO_LABEL_COMMON_POLICY_REQUIRED")
    controls = [c for c in score.notation_controls if c.control_id == region.get("notation_control_id")
        and c.kind == "glissando" and c.span is not None and c.span.label is not None]
    require(len(controls) == 1, "GLISSANDO_LABEL_SOURCE_CONTROL")
    control = controls[0]
    event = next(e for e in score.events if e.event_id == control.event_ids[0])
    staff = next(s for s in score.staves if s.staff_id == event.display_staff_id)
    voice = next(v for v in score.voices if v.voice_id == event.voice_id)
    owner = {"part_id": staff.part_id, "semantic_staff_id": event.semantic_staff_id,
        "display_staff_id": event.display_staff_id, "voice_id": event.voice_id}
    rows = [r for r in visual["relations"] if r["relation_id"] == control.control_id]
    require(len(rows) == 1 and rows[0].get("span") == asdict(control.span)
        and rows[0].get("label_region_ids") == [region["region_id"]]
        and sum(r.get("notation_control_id") == control.control_id and r.get("role") == "glissando_label"
            for r in visual["text_regions"]) == 1, "GLISSANDO_LABEL_ACTUAL_RELATION")
    require(region.get("source_svg_id") == control.control_id + "_label"
        and region.get("event_id") == event.event_id and region.get("note_id") == control.note_ids[0]
        and region.get("text") == control.span.label and region.get("page_id") == visual["page_id"]
        and all(region.get(k) == v for k, v in owner.items())
        and any(f.get("semantic_start_present") is True and f["page_id"] == region["page_id"]
            and f["system_id"] == region.get("system_id") for f in rows[0]["fragments"]),
        "GLISSANDO_LABEL_SOURCE_OWNER")
    nodes = [n for n in index.source_instances(control.control_id + "_label")
        if "dir" in n.get("class", "").split() and not index.hidden[n]]
    attributes = {"data-corresp": "#" + control.control_id, "data-type": "glissando-label",
        "data-startid": "#" + control.note_ids[0], "data-staff": str(staff.number), "data-layer": str(voice.number)}
    require(len(nodes) == 1 and all(nodes[0].get(k) == v for k, v in attributes.items()),
        "GLISSANDO_LABEL_ACTUAL_SOURCE_NODE")
    shapes = [s for s in index.descendant_shapes(nodes[0]) if s.visible]
    require(shapes and region.get("source_shape_numbers") == [s.shape_number for s in shapes],
        "GLISSANDO_LABEL_ACTUAL_SHAPES")
    from score_data_generator.visual.geometry import envelope_for_shapes
    same(region["geometry"], envelope_for_shapes(index, shapes), "GLISSANDO_LABEL_ACTUAL_GEOMETRY")


def _cue_donor_label(index, score, visual, region, engraving):
    """A printed donor reference owns text ink without a performed relation."""
    from score_data_generator.visual.extraction import _owner_function
    from score_data_generator.visual.geometry import envelope_for_shapes
    from score_data_generator.visual.part_cue import _carrier, validate_carriers
    require(engraving is not None and region.get('role') == 'technical_instruction'
        and region.get('target_disposition') == 'MUSIC_NOTATION_TARGET'
        and region.get('font_source') == 'verified_bundle_Liberation_css', 'CUE_LABEL_TEXT_DISPOSITION')
    source = score.as_mapping()
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    joined = validate_carriers(index, source, mapping, visual['page_no'])
    require(joined is not None, 'CUE_LABEL_SOURCE_SELECTION')
    plan = joined['plan']
    windows = [w for w in plan['windows'] if w['cue_id'] == region.get('cue_id')
        and w['start_measure'] in joined['page_measures']]
    require(len(windows) == 1, 'CUE_LABEL_SOURCE_WINDOW')
    window = windows[0]
    identity = window['cue_id'] + '_label'
    node = _carrier(index, identity, 'dir')
    owner = _owner_function(index, source, mapping, visual['page_no'])(node)
    owner['display_staff_id'] = plan['target_staff_id']
    require(region.get('source_svg_id') == identity and region.get('text') == window['label']
        and region.get('donor_part_id') == window['donor_part_id']
        and region.get('target_part_id') == plan['target_part_id']
        and region.get('page_id') == visual['page_id']
        and all(region.get(key) == value for key, value in owner.items())
        and sum(row.get('source_svg_id') == identity for row in visual['text_regions']) == 1,
        'CUE_LABEL_SOURCE_OWNER')
    shapes = list(index.descendant_shapes(node))
    require(shapes and region.get('source_shape_numbers') == [s.shape_number for s in shapes],
        'CUE_LABEL_ACTUAL_SHAPES')
    same(region['geometry'], envelope_for_shapes(index, shapes), 'CUE_LABEL_ACTUAL_GEOMETRY')


def validate_text_regions(index, score, visual, *, relation_shapes, image_size, page_policy=None, staff=None, alignment=None, engraving=None):
    expanded = score.profile.expanded_notation
    music_roles = {"navigation_instruction", "ending_number", "technical_instruction", "tempo_instruction", "rehearsal_mark", "fingering"}
    if getattr(score.musical_notation, 'occurrence_plan', None) is not None:
        music_roles.add('dynamic_modifier')
    if score.profile.is_musical:
        music_roles.update({"harmony_symbol", "multi_rest_count"})
    for region in visual["text_regions"]:
        finite_geometry(region["geometry"], frame="CLEAN_PX")
        if expanded:
            check_page_geometry(region["geometry"], image_size, region["region_id"])
        if "baseline" in region:
            finite_geometry(region["baseline"], frame="CLEAN_PX")
            if expanded and region["baseline"].get("kind") != "NOT_COMPUTED":
                check_page_geometry(region["baseline"], image_size, region["region_id"] + ":baseline")
        if region.get("role") == "tablature_fret":
            from score_data_generator.core.tablature import is_tab_view
            from score_data_generator.visual.geometry import envelope_for_shapes
            require(is_tab_view(score) and region["target_disposition"] == "MUSIC_NOTATION_TARGET", "TAB_FRET_TEXT_DISPOSITION")
            assignments = [a for a in score.musical.tablature.assignments if a.note_id == region.get("note_id")]
            require(len(assignments) == 1, "TAB_FRET_TEXT_SOURCE_ASSIGNMENT")
            assignment = assignments[0]
            nodes = [n for n in index.source_instances(assignment.note_id) if n.get("class") == "note" and not index.hidden[n]]
            require(len(nodes) == 1 and region.get("source_svg_id") == assignment.note_id
                and region.get("event_id") == assignment.event_id and region.get("part_id") == assignment.part_id
                and region.get("string_number") == assignment.string_number and region.get("fret") == assignment.fret
                and region.get("text") == str(assignment.fret), "TAB_FRET_TEXT_SOURCE_BINDING")
            shapes = [s for s in index.descendant_shapes(nodes[0]) if s.visible]
            require(region.get("source_shape_numbers") == [s.shape_number for s in shapes], "TAB_FRET_TEXT_ACTUAL_SHAPES")
            same(region["geometry"], envelope_for_shapes(index, shapes), "TAB_FRET_TEXT_ACTUAL_GEOMETRY")
        elif region.get('role') in {'guitar_chart_label','guitar_chart_fret'}:
            from score_data_generator.visual.geometry import envelope_for_shapes
            chart=score.musical.tablature.harmony_chart
            rows=[d for d in chart.diagrams if d.diagram_id==region.get('guitar_chart_id')] if chart else []
            require(len(rows)==1 and region['target_disposition']=='MUSIC_NOTATION_TARGET','GUITAR_CHART_TEXT_SOURCE')
            d=rows[0];wanted=d.printed_label if region['role']=='guitar_chart_label' else str(d.first_fret)+'fr'
            require(region['text']==wanted and region['harmony_id']==d.harmony_id and region['part_id']==d.part_id,'GUITAR_CHART_TEXT_BINDING')
            nodes=[n for n in index.source_instances(d.diagram_id) if n.get('class')=='guitar-chart-diagram' and not index.hidden[n]]
            require(len(nodes)==1,'GUITAR_CHART_TEXT_CARRIER')
            groups=[n for n in nodes[0].iter() if 'omr-text-outline' in n.get('class','').split() and n.get('data-text')==wanted and not index.hidden[n]]
            require(len(groups)==1,'GUITAR_CHART_TEXT_OUTLINE')
            shapes=[s for s in index.descendant_shapes(groups[0]) if s.visible]
            require(region['source_shape_numbers']==[s.shape_number for s in shapes],'GUITAR_CHART_TEXT_SHAPES')
            same(region['geometry'],envelope_for_shapes(index,shapes),'GUITAR_CHART_TEXT_GEOMETRY')
        elif region.get("role") == "tablature_diagram_fret":
            from score_data_generator.core.tablature import is_tab_view
            from score_data_generator.visual.geometry import envelope_for_shapes
            require(is_tab_view(score) and region["target_disposition"] == "MUSIC_NOTATION_TARGET", "TAB_DIAGRAM_TEXT_DISPOSITION")
            diagrams = [d for d in score.musical.tablature.diagrams if d.diagram_id == region.get("diagram_id")]
            require(len(diagrams) == 1, "TAB_DIAGRAM_TEXT_SOURCE")
            diagram = diagrams[0]
            nodes = [n for n in index.source_instances(diagram.diagram_id) if n.get("class") == "tab-chord-diagram" and not index.hidden[n]]
            require(len(nodes) == 1 and region.get("text") == str(diagram.first_fret) + "fr"
                and region.get("event_id") == diagram.event_id and region.get("part_id") == diagram.part_id, "TAB_DIAGRAM_TEXT_SOURCE_BINDING")
            groups = [n for n in nodes[0].iter() if "omr-text-outline" in n.get("class", "").split() and not index.hidden[n]]
            require(len(groups) == 1, "TAB_DIAGRAM_TEXT_ACTUAL_GROUP")
            shapes = [s for s in index.descendant_shapes(groups[0]) if s.visible]
            require(region.get("source_shape_numbers") == [s.shape_number for s in shapes], "TAB_DIAGRAM_TEXT_ACTUAL_SHAPES")
            same(region["geometry"], envelope_for_shapes(index, shapes), "TAB_DIAGRAM_TEXT_ACTUAL_GEOMETRY")
        elif region.get("role") == "tablature_technique":
            from score_data_generator.visual.geometry import envelope_for_shapes
            require(score.musical is not None and score.musical.tablature is not None
                and region["target_disposition"] == "MUSIC_NOTATION_TARGET", "TAB_TECHNIQUE_TEXT_DISPOSITION")
            rows = [r for r in score.musical.tablature.techniques if r.technique_id == region.get("technique_id")]
            require(len(rows) == 1, "TAB_TECHNIQUE_TEXT_SOURCE")
            row = rows[0]
            require(region.get("source_svg_id") == row.technique_id and region.get("note_ids") == list(row.note_ids)
                and region.get("event_ids") == list(row.event_ids) and region.get("part_id") == row.part_id
                and region.get("text") == {"slide": "sl.", "hammer_on": "H", "pull_off": "P"}[row.kind], "TAB_TECHNIQUE_TEXT_BINDING")
            nodes = [n for n in index.source_instances(row.technique_id) if n.get("class") == "tab-technique" and not index.hidden[n]]
            require(len(nodes) == 1, "TAB_TECHNIQUE_TEXT_NODE")
            groups = [n for n in nodes[0].iter() if "omr-text-outline" in n.get("class", "").split() and not index.hidden[n]]
            require(len(groups) == 1, "TAB_TECHNIQUE_TEXT_GROUP")
            shapes = [s for s in index.descendant_shapes(groups[0]) if s.visible]
            require(region.get("source_shape_numbers") == [s.shape_number for s in shapes], "TAB_TECHNIQUE_TEXT_SHAPES")
            same(region["geometry"], envelope_for_shapes(index, shapes), "TAB_TECHNIQUE_TEXT_GEOMETRY")
        elif region.get('role') == 'guitar_instruction':
            from score_data_generator.visual.geometry import envelope_for_shapes
            from score_data_generator.core.wire import json_value
            from score_data_generator.dataset.guitar_instructions import text as guitar_text
            rows = [r for r in score.musical.tablature.instructions if r.instruction_id==region.get('instruction_id')]
            require(len(rows)==1 and region['target_disposition']=='MUSIC_NOTATION_TARGET','GUITAR_TEXT_SOURCE')
            row=rows[0]
            require(region['text']==guitar_text(json_value(row)) and region['note_ids']==list(row.note_ids)
                and region['event_ids']==list(row.event_ids) and region['part_id']==row.part_id,'GUITAR_TEXT_OWNER')
            nodes=[n for n in index.source_instances(region['source_svg_id']) if n.get('class')=='guitar-instruction' and not index.hidden[n]]
            require(len(nodes)==1,'GUITAR_TEXT_FRAGMENT')
            groups=[n for n in nodes[0].iter() if 'omr-text-outline' in n.get('class','').split() and not index.hidden[n]]
            require(len(groups)==1,'GUITAR_TEXT_OUTLINE')
            shapes=[s for s in index.descendant_shapes(groups[0]) if s.visible]
            require(region['source_shape_numbers']==[s.shape_number for s in shapes],'GUITAR_TEXT_SHAPES')
            same(region['geometry'],envelope_for_shapes(index,shapes),'GUITAR_TEXT_GEOMETRY')
        elif region.get("role") == "tablature_bend":
            from score_data_generator.visual.geometry import envelope_for_shapes
            require(score.musical is not None and score.musical.tablature is not None
                and region["target_disposition"] == "MUSIC_NOTATION_TARGET", "TAB_BEND_TEXT_DISPOSITION")
            rows = [r for r in score.musical.tablature.bends if r.bend_id == region.get("bend_id")]
            require(len(rows) == 1, "TAB_BEND_TEXT_SOURCE")
            row = rows[0]
            require(region.get("source_svg_id") == row.bend_id and region.get("note_ids") == list(row.note_ids or (row.note_id,))
                and region.get("event_ids") == list(row.event_ids or (row.event_id,)) and region.get("part_id") == row.part_id
                and region.get("text") == ("pre " if row.kind=="prebend_release" else "") + ("1/2" if row.amount_semitones == 1 else "full"), "TAB_BEND_TEXT_BINDING")
            nodes = [n for n in index.source_instances(row.bend_id) if n.get("class") == "tab-bend" and not index.hidden[n]]
            require(len(nodes) == 1, "TAB_BEND_TEXT_NODE")
            groups = [n for n in nodes[0].iter() if "omr-text-outline" in n.get("class", "").split() and not index.hidden[n]]
            require(len(groups) == 1, "TAB_BEND_TEXT_GROUP")
            shapes = [s for s in index.descendant_shapes(groups[0]) if s.visible]
            require(region.get("source_shape_numbers") == [s.shape_number for s in shapes], "TAB_BEND_TEXT_SHAPES")
            same(region["geometry"], envelope_for_shapes(index, shapes), "TAB_BEND_TEXT_GEOMETRY")
        elif region.get("role") == "percussion_sticking":
            require(score.profile.is_percussion and score.kit_map_id == "omr-bounded-drum-kit-tom-v2"
                and region["target_disposition"] == "MUSIC_NOTATION_TARGET", "STICKING_TEXT_DISPOSITION")
            controls = [c for c in score.notation_controls if c.control_id == region.get("notation_control_id") and c.kind == "sticking"]
            require(len(controls) == 1, "STICKING_TEXT_SOURCE_CONTROL")
            control = controls[0]
            require(region.get("source_svg_id") == control.control_id and region.get("event_id") == control.event_ids[0]
                and region.get("voice_id") == control.voice_id and region.get("semantic_staff_id") == control.staff_id
                and region.get("text") == control.value, "STICKING_TEXT_SOURCE_BINDING")
            shapes = set(region.get("source_shape_numbers", ()))
            require(shapes and shapes <= relation_shapes, "STICKING_TEXT_ACTUAL_INK")
        elif region.get('owner_kind') == 'ossia_alternative':
            from fractions import Fraction
            from score_data_generator.notation.ossia import printed_windows
            from score_data_generator.visual.geometry import envelope_for_shapes
            rows=[r for r in printed_windows(score) if r['window']['window_id']==region.get('ossia_window_id')
                and r['alternative']['alternative_id']==region.get('ossia_alternative_id')]
            require(len(rows)==1,'OSSIA_LABEL_SELECTED_OWNER')
            row=rows[0];alt=row['alternative'];window=row['window']
            identity=f"ossia_{window['window_id']}_{alt['alternative_id']}_label"
            require(region['text']==alt['label'] and region['source_svg_id']==identity
                and region['target_disposition']=='MUSIC_NOTATION_TARGET','OSSIA_LABEL_SOURCE_BINDING')
            nodes=[n for n in index.source_instances(identity) if n.get('class')=='dir' and not index.hidden[n]]
            require(len(nodes)==1,'OSSIA_LABEL_NATIVE_CARRIER')
            first=min(alt['events'],key=lambda e:(e['measure_index'],Fraction(**e['onset'])))
            require(nodes[0].get('data-startid')=='#'+first['event_id'],'OSSIA_LABEL_ACTUAL_ANCHOR')
            shapes=[s for s in index.descendant_shapes(nodes[0]) if s.visible]
            require(shapes and region['source_shape_numbers']==[s.shape_number for s in shapes],
                'OSSIA_LABEL_ACTUAL_SHAPES')
            same(region['geometry'],envelope_for_shapes(index,shapes),'OSSIA_LABEL_ACTUAL_GEOMETRY')
        elif region.get('owner_kind') == 'ensemble_display':
            from score_data_generator.notation.ensemble_display import labels
            from score_data_generator.visual.geometry import envelope_for_shapes
            rows = [row for row in labels(score.as_mapping()) if row['label_id'] == region.get('ensemble_label_id')]
            require(len(rows) == 1 and region.get('target_disposition') == 'MUSIC_NOTATION_TARGET'
                and region.get('role') == 'technical_instruction', 'ENSEMBLE_LABEL_TEXT_SELECTION')
            row = rows[0]
            number = next(s.number for s in score.staves if s.staff_id == row['display_staff_id'])
            nodes = [node for node in index.source_instances(row['label_id'])
                if 'dir' in node.get('class', '').split() and not index.hidden[node]]
            require(len(nodes) == 1 and nodes[0].get('data-type') == 'ensemble_display_mode'
                and nodes[0].get('data-staff') == str(number) and nodes[0].get('data-tstamp') == '1'
                and region.get('source_svg_id') == row['label_id'] and region.get('text') == row['text']
                and region.get('display_staff_id') == row['display_staff_id']
                and region.get('measure_number') == row['measure_index'], 'ENSEMBLE_LABEL_TEXT_OWNER')
            shapes = list(index.descendant_shapes(nodes[0]))
            require(shapes and region.get('source_shape_numbers') == [s.shape_number for s in shapes],
                'ENSEMBLE_LABEL_TEXT_ACTUAL_SHAPES')
            same(region['geometry'], envelope_for_shapes(index, shapes), 'ENSEMBLE_LABEL_TEXT_ACTUAL_GEOMETRY')
        elif region.get('owner_kind') == 'printed_reference':
            require(expanded and score.profile.is_musical, 'CUE_LABEL_SOURCE_PROFILE')
            _cue_donor_label(index, score, visual, region, engraving)
        elif expanded and region.get("role") == "glissando_label":
            require(region["target_disposition"] == "MUSIC_NOTATION_TARGET", "MUSIC_TEXT_TARGET_DISPOSITION_MISMATCH")
            _glissando_label(index, score, visual, region)
        elif expanded and region.get("role") in music_roles:
            require(region["target_disposition"] == "MUSIC_NOTATION_TARGET", "MUSIC_TEXT_TARGET_DISPOSITION_MISMATCH")
            shapes = set(region.get("source_shape_numbers", ()))
            require(shapes and shapes <= relation_shapes and region["geometry"]["kind"] != "NOT_COMPUTED",
                "MUSIC_TEXT_ACTUAL_RELATION_GEOMETRY_MISSING")
            if region['role'] == 'dynamic_modifier':
                controls = [c for c in score.notation_controls if c.control_id == region.get('source_svg_id')
                    and c.kind == 'dynamic' and c.occurrence is not None and c.occurrence.modifiers]
                require(len(controls) == 1 and region['text'].strip() == ' '.join(controls[0].occurrence.modifiers),
                    'DYNAMIC_MODIFIER_SOURCE_BINDING')
        else:
            require(region["target_disposition"] == "DOCUMENTED_NON_TARGET_TEXT", "UNKNOWN_TEXT_TARGET_DISPOSITION")
    from .harmony_text_quality import validate_extension_harmony_text
    validate_extension_harmony_text(index, score, visual,page_policy=page_policy,staff=staff,alignment=alignment,engraving=engraving)
    validate_document_technique_geometry(score.as_mapping(), engraving, visual, alignment, staff)
    if "tempo_presentation" in (page_policy or {}):
        from score_data_generator.dataset.harmony_display import validate_tempo_order
        validate_tempo_order(score.as_mapping(),visual,staff,alignment,page_policy=page_policy,engraving=engraving)


def validate_document_technique_geometry(source, engraving, visual, alignment, staff):
    """Qualify document candidates against the portable moved-text contract.

    The exported geometry is an envelope, not an outline. Its additional
    clearance requirement must pass before a candidate is selected or children
    are captured. Only this exact spatial rejection can advance a packing;
    malformed receipts, owners and other integrity errors keep their meaning.
    Historical one-page selection and omission retain their existing path.
    """
    policy = (engraving or {}).get('page_layout', {})
    if policy.get('document_context') is None or policy.get('technique_text') is None:
        return
    from score_data_generator.dataset.technique_presentation import validate_clean
    from .outcomes import CandidateRejected
    try:
        validate_clean(source, policy, visual, alignment, staff, engraving=engraving)
    except ValueError as exc:
        if str(exc) != 'DATASET_TECHNIQUE_TEXT_ACTUAL_OBSTACLE_CLEARANCE':
            raise
        raise CandidateRejected('DOCUMENT_TECHNIQUE_ENVELOPE_CLEARANCE',
            'portable moved-text geometry is not qualified; actual ink collision is not inferred') from exc

