"""Check actual notehead staff position against displayed notation, not ownership alone.

MEI clef lines count upward from the bottom staff line (MEI v5 att.lineLoc).
The G/F/C clefs anchor G4/F3/C4 respectively. The current core defines written
pitch as displayed pitch; ottava and instrument transposition affect sounding
pitch only and must not be applied again to this geometric expectation.
"""

from __future__ import annotations
from dataclasses import asdict, replace
import math
from typing import TYPE_CHECKING, Any, Mapping, Sequence
if TYPE_CHECKING:
    from score_data_generator.core.score import Score
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.staff import StaffIndex, extract_staff_surfaces, staff_coordinate

PITCH_TOLERANCE_STAFF_SPACES = 0.15


def expected_staff_step(pitch: Mapping[str, Any], context: Mapping[str, Any], *, line_count: int = 5) -> float:
    """Diatonic steps above the physical staff center; no rounding or pitch guessing."""
    anchors = {"G": ("g", 4), "F": ("f", 3), "C": ("c", 4)}
    shape, line = context.get("clef_shape"), context.get("clef_line")
    if shape not in anchors or type(line) is not int or not 1 <= line <= line_count:
        raise ValueError("UNSUPPORTED_PITCH_GEOMETRY_CLEF")
    if line_count != 5:
        raise ValueError("UNSUPPORTED_PITCH_GEOMETRY_LINE_COUNT")
    if context.get("written_pitch_is_display_pitch") is not True:
        raise ValueError("UNDECLARED_DISPLAY_PITCH_CONVENTION")
    step, octave = pitch.get("step"), pitch.get("octave")
    if step not in tuple("cdefgab") or type(octave) is not int or not 0 <= octave <= 9:
        raise ValueError("INVALID_DISPLAY_PITCH")
    anchor_step, anchor_octave = anchors[shape]
    anchor_diatonic = anchor_octave * 7 + "cdefgab".index(anchor_step)
    center_diatonic = anchor_diatonic + (line_count - 1) - 2 * (line - 1)
    return float(octave * 7 + "cdefgab".index(step) - center_diatonic)


def staff_truth(
    index: StaffIndex, page_id: str, score: Score, noteheads: Sequence[Mapping[str, Any]],
    *, visual_truth: Mapping[str, Any] | None = None, register_intent=None, engraving=None,
) -> dict[str, Any]:
    """Join measured surfaces, actual notehead rows and effective notation context.

    8-space finite tubes support the declared ledger stress range; they do not
    claim arbitrary nearest-curve uniqueness or support for non-five-line music.
    Sampling retains the actual source polyline vertices and is independent of
    the acceptance tolerance (0.15 staff spaces, under half a diatonic step).
    """
    from score_data_generator.core.notation import notation_context
    from score_data_generator.core.percussion import is_unpitched
    if getattr(getattr(score, "musical", None), "tablature", None) is not None and score.musical.tablature.view_kind == "tablature":
        from .tablature_alignment import tablature_staff_truth
        return tablature_staff_truth(index, page_id, score, noteheads, visual_truth=visual_truth, engraving=engraving)
    if is_unpitched(score):
        from .percussion_alignment import percussion_staff_truth
        return percussion_staff_truth(index, page_id, score, noteheads, visual_truth=visual_truth, engraving=engraving)
    expanded = score.profile.expanded_notation
    grouped = score.profile.is_grouped
    if expanded:
        from score_data_generator.geometry.register_domain import (
            register_rows, planned_surface_domains, check_note_register,
            check_page_geometry, check_neighbor_staff_core, display_ottava_shifts,
        )
        from score_data_generator.geometry.ledger_alignment import align_ledger_ink

        registers = register_rows(score, register_intent)
        display_shifts = display_ottava_shifts(score)
        if not isinstance(visual_truth, Mapping) or visual_truth.get("page_id") != page_id:
            raise ValueError("REGISTER_GEOMETRY_ACTUAL_VISUAL_TRUTH_REQUIRED")
        visual_objects = {obj["visual_id"]: obj for obj in visual_truth["objects"]}
        if len(visual_objects) != len(visual_truth["objects"]):
            raise ValueError("DUPLICATE_REGISTER_GEOMETRY_VISUAL_ID")
    from score_data_generator.core.compact_satb import typed_display_staves
    by_number = {staff.number: staff for staff in typed_display_staves(score)}
    from score_data_generator.notation.ossia import printed_windows
    aux_by_number = {s['number']:s for row in printed_windows(score) for s in row['staves']}
    auxiliary_surfaces = []
    surfaces = []
    from score_data_generator.notation.ensemble_display import selected as ensemble_selected
    for surface in extract_staff_surfaces(index, page_id, sample_step_staff_spaces=8, valid_tube_staff_spaces=8,
            auxiliary_staff_numbers=frozenset(aux_by_number),
            visible_staves_only=ensemble_selected(score.as_mapping()) is not None,
            **({"native_unit": 9.0} if grouped else {})):
        number = int(surface.display_staff_id.removeprefix("staff_"))
        if number in aux_by_number:
            if surface.line_count != 5:
                raise ValueError('OSSIA_ACTUAL_FIVE_LINE_STAFF_REQUIRED')
            auxiliary_surfaces.append(replace(surface, display_staff_id=aux_by_number[number]['display_staff_id']))
            continue
        if number not in by_number or by_number[number].line_count != surface.line_count:
            raise ValueError("ACTUAL_STAFF_DEFINITION_MISMATCH")
        surfaces.append(replace(surface, display_staff_id=by_number[number].staff_id))
    if expanded:
        surfaces, register_domains = planned_surface_domains(surfaces, score, registers)
    surfaces = [*surfaces, *auxiliary_surfaces]
    by_tone = {note.note_id: (event, note) for event in score.events for note in event.notes}
    grace_owners = {}
    if expanded:
        events = {event.event_id: event for event in score.events}
        for group in score.grace_groups:
            for order, note in enumerate(group.notes):
                if note.note_id in by_tone:
                    raise ValueError("DUPLICATE_GRACE_OR_METRICAL_TONE_ID")
                by_tone[note.note_id] = (events[group.anchor_event_id], note)
                grace_owners[note.note_id] = (group.group_id, order)
    measure_ids = {measure.number: measure.measure_id for measure in score.measures}
    from score_data_generator.notation.repeat_display import printed_measure_ids
    printed_measures = printed_measure_ids(score, engraving)
    page_measures = {measure for surface in surfaces for measure in surface.source_measure_ids}
    from score_data_generator.notation.measure_repeats import represented_event_ids
    represented = set(represented_event_ids(score.as_mapping(), engraving=engraving))
    beat_repeats = getattr(score.musical, "beat_repeats", None)
    if beat_repeats is not None:
        from score_data_generator.notation.beat_repeats import represented_event_ids as beat_represented_event_ids
        represented.update(beat_represented_event_ids(score.as_mapping(), engraving))
    expected = {tone for tone, (event, _) in by_tone.items() if printed_measures[measure_ids[event.measure_index]] in page_measures
        and event.event_id not in represented}
    seen: set[str] = set()
    aligned = []
    from score_data_generator.notation.ensemble_display import bindings_at, carrier_maps
    ensemble_graph=score.as_mapping()
    ensemble_event_carriers,ensemble_note_carriers,_=carrier_maps(ensemble_graph)
    from score_data_generator.notation.sustain_carriers import allocate, carrier_maps as sustain_maps
    _, sustain_notes = sustain_maps(allocate(ensemble_graph, engraving or {}))
    ensemble_note_carriers = {**ensemble_note_carriers, **sustain_notes}
    for row in noteheads:
        tone_id = row.get("tone_id")
        if tone_id not in by_tone or tone_id in seen:
            raise ValueError("DUPLICATE_OR_UNKNOWN_ACTUAL_NOTEHEAD")
        event, note = by_tone[tone_id]
        dynamic=bindings_at(ensemble_graph,event.measure_index)
        printed_staff=dynamic[event.voice_id]['display_staff_id'] if dynamic else event.display_staff_id
        seen.add(tone_id)
        if expanded and (row.get("grace_group_id"), row.get("grace_order")) != grace_owners.get(tone_id, (None, None)):
            raise ValueError("GRACE_NOTEHEAD_ANCHOR_OR_ORDER_MISMATCH")
        if (row.get("event_id") != event.event_id or row.get("display_staff_id") != printed_staff
            or row.get("semantic_staff_id") != event.semantic_staff_id or row.get("voice_id") != event.voice_id
            or row.get("measure_id") != measure_ids[event.measure_index]):
            raise ValueError("NOTEHEAD_SEMANTIC_OWNERSHIP_MISMATCH")
        if row.get("page_id", page_id) != page_id:
            raise ValueError("NOTEHEAD_PAGE_OWNERSHIP_MISMATCH")
        candidates = [surface for surface in surfaces if surface.display_staff_id == printed_staff
                      and printed_measures[row["measure_id"]] in surface.source_measure_ids]
        if len(candidates) != 1:
            raise ValueError("NOTEHEAD_PHYSICAL_STAFF_OWNERSHIP_AMBIGUOUS")
        surface = candidates[0]
        if row.get("system_id", surface.system_id) != surface.system_id:
            raise ValueError("NOTEHEAD_SYSTEM_OWNERSHIP_MISMATCH")
        center = tuple(row["center_px"])
        if len(center) != 2 or not all(math.isfinite(value) for value in center):
            raise ValueError("INVALID_NOTEHEAD_CENTER")
        coordinate = staff_coordinate(surface, center, stationary_endpoints_only=expanded)
        if coordinate.get("status") != "VALID":
            raise ValueError("NOTEHEAD_STAFF_COORDINATE_" + str(coordinate.get("status")))
        context = notation_context(score, event)
        if grouped and getattr(note, "sound_kind", "pitched") == "unpitched":
            from .grouped_alignment import aligned_hit
            from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID
            aligned.append(aligned_hit(row, event, note, surface, surfaces, coordinate, visual_objects,
                index.raster_size, **({"kit_map_id": METERED_KIT_MAP_ID}
                    if getattr(getattr(score, "musical", None), "rhythm_section", None) is not None else {})))
            continue
        expected_step = expected_staff_step(asdict(note.written_pitch), context, line_count=surface.line_count)
        observed_step = float(coordinate["continuous_staff_step_above_center"])
        error_spaces = abs(observed_step - expected_step) / 2
        if error_spaces > PITCH_TOLERANCE_STAFF_SPACES:
            raise ValueError(f"NOTEHEAD_PITCH_GEOMETRY_MISMATCH:{tone_id}:expected={expected_step}:observed={observed_step}")
        extra = {}
        if expanded:
            check_note_register(event, note, registers,
                display_octaves=display_shifts.get(event.event_id, 0), score=score)
            obj = visual_objects.get(row.get("visual_id"))
            expected_owners=ensemble_note_carriers[tone_id]['note_ids'] if tone_id in ensemble_note_carriers else [tone_id]
            if obj is None or not obj.get("class_key", "").startswith("notehead_") or obj.get("tone_ids") != expected_owners:
                raise ValueError("NOTEHEAD_ACTUAL_VISUAL_GEOMETRY_LINK_MISMATCH")
            if obj["geometry"].get("frame") != "CLEAN_PX":
                raise ValueError("NOTEHEAD_REGISTER_GEOMETRY_FRAME_MISMATCH")
            check_page_geometry(obj["geometry"], index.raster_size, tone_id, surface=surface)
            box = obj["geometry"]["bbox_xyxy"]
            if center != ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2):
                raise ValueError("NOTEHEAD_ACTUAL_VISUAL_CENTER_MISMATCH")
            extra["ownership_geometry"] = check_neighbor_staff_core(center, surface, surfaces, identity=tone_id)
        aligned.append({**row, "staff_coordinate": coordinate, "physical_system_id": surface.system_id,
            **extra,
            "pitch_geometry": {"status": "PASSED", "expected_staff_step": expected_step,
                "observed_staff_step": observed_step, "error_staff_spaces": error_spaces,
                "tolerance_staff_spaces": PITCH_TOLERANCE_STAFF_SPACES,
                "basis": "actual_notehead_center_and_effective_display_clef",
                "written_pitch": asdict(note.written_pitch), "notation_context": context}})
    if seen != expected:
        raise ValueError("MISSING_OR_EXTRANEOUS_ACTUAL_NOTEHEADS")
    cue_truth = None
    if getattr(score.view_projection, 'cue_overlay', None) is not None:
        from .part_cue_alignment import align_cue_ink
        cue_truth = align_cue_ink(score, visual_truth, surfaces, index.raster_size)
    result = {"schema_version": "omr_staff_truth_core_v1", "page_id": page_id,
        "coordinate_space": "RASTER_PIXEL", "frames": PageFrames(index.root_viewbox, index.raster_size).as_mapping(),
        "latent_geometry_status": "FINAL_SVG_DERIVED", "visible_staff_ink": {"status": "NOT_COMPUTED"},
        "surfaces": [surface.as_mapping() for surface in surfaces], "notehead_staff_alignment": aligned,
        "pitch_geometry_gate": {"status": "PASSED", "checked_noteheads": len(aligned)},
        "scope": "five_line_pitched_notation_with_variable_line_count_type"}
    if expanded:
        ledger_visual = visual_truth
        if score.ossia_plan is not None:
            ledger_visual = {**visual_truth, 'objects': [obj for obj in visual_truth['objects']
                if obj.get('owner_kind') != 'ossia_alternative']}
        if cue_truth is not None:
            cue_ledgers = {row['visual_id'] for row in cue_truth['cue_ledger_alignment']['unique_ink']}
            ledger_visual = {**ledger_visual, 'objects': [obj for obj in ledger_visual['objects']
                if obj['visual_id'] not in cue_ledgers]}
        if getattr(score.musical, "instrument_techniques", None) is not None:
            from .harmonic_reference import touch_ledger_ownership
            references = touch_ledger_ownership(score.as_mapping(), visual_truth)
            ledger_visual = {**ledger_visual, "objects": [obj for obj in ledger_visual["objects"]
                if obj["visual_id"] not in references]}
        result.update(schema_version="omr_staff_truth_core_v2", register_domains=register_domains,
            ledger_alignment=align_ledger_ink(ledger_visual, [row for row in aligned if "pitch_geometry" in row
                or getattr(getattr(score, "musical", None), "rhythm_section", None) is not None], surfaces, index.raster_size,
                score=score, tolerance_staff_spaces=PITCH_TOLERANCE_STAFF_SPACES))
        result["pitch_geometry_gate"].update(
            checked_metrical_noteheads=sum("grace_group_id" not in row for row in aligned),
            checked_grace_noteheads=sum("grace_group_id" in row for row in aligned),
            planned_register_and_page_geometry="PASSED")
    if grouped:
        pitched = [row for row in aligned if "pitch_geometry" in row]
        result.update(schema_version="omr_staff_truth_core_v5", scope="typed_pitched_and_unpitched_leaf_geometry",
            unpitched_geometry_gate={"status": "PASSED", "checked_hit_heads": len(aligned) - len(pitched)},
            staff_unit_provenance={"native_runtime": "Verovio 6.2.1", "declared_unit": 9.0,
                "single_line_interline_spacing": "NOT_MEASURABLE_SINGLE_LINE",
                "one_line_basis": "explicit_native_unit_transformed_through_actual_staff_and_page_matrices"})
        result["pitch_geometry_gate"].update(checked_noteheads=len(pitched), checked_metrical_noteheads=len(pitched),
            scope="every_actual_pitched_leaf_no_unpitched_bypass")
    if cue_truth is not None:
        result.update(cue_truth)
    if score.ossia_plan is not None:
        from .ossia_alignment import align_ossia_ink
        result.update(align_ossia_ink(score, visual_truth, surfaces, index.raster_size))
    return result
