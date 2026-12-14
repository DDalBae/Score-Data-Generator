"""Actual hit position and staff-unit provenance, with no pitch inference."""
from dataclasses import replace
import math

from score_data_generator.core.percussion import validate_hit
from .frames import PageFrames
from .pitch_alignment import PITCH_TOLERANCE_STAFF_SPACES
from .staff import extract_staff_surfaces, staff_coordinate


def percussion_staff_truth(index, page_id, score, noteheads, *, visual_truth=None, engraving=None):
    by_staff = {s.number: s for s in score.staves}
    surfaces = [replace(row, display_staff_id=by_staff[int(row.display_staff_id.removeprefix("staff_"))].staff_id)
        for row in extract_staff_surfaces(index, page_id, sample_step_staff_spaces=8,
            valid_tube_staff_spaces=8, native_unit=9.0)]
    if any(s.line_count != next(st.line_count for st in score.staves if st.staff_id == s.display_staff_id) for s in surfaces):
        raise ValueError("ACTUAL_STAFF_DEFINITION_MISMATCH")
    hits = {n.note_id: (e, n) for e in score.events for n in e.notes}
    events={e.event_id:e for e in score.events}
    grace_owners = {n.note_id: (g.group_id, order)
        for g in score.grace_groups for order, n in enumerate(g.notes)}
    hits.update({n.note_id:(events[g.anchor_event_id],n) for g in score.grace_groups for n in g.notes})
    from score_data_generator.notation.percussion_techniques import expected_hit_map
    technique_hits = expected_hit_map(score.as_mapping())
    measure_ids = {m.number: m.measure_id for m in score.measures}
    from score_data_generator.notation.repeat_display import printed_measure_ids
    printed_measures = printed_measure_ids(score, engraving)
    page_measures = {m for s in surfaces for m in s.source_measure_ids}
    from score_data_generator.notation.measure_repeats import represented_event_ids
    represented = represented_event_ids(score.as_mapping(), engraving=engraving)
    expected = {identity for identity, (event, _) in hits.items() if printed_measures[measure_ids[event.measure_index]] in page_measures
        and event.event_id not in represented}
    seen, aligned = set(), []
    for row in noteheads:
        identity = row.get("tone_id")
        if identity not in hits or identity in seen:
            raise ValueError("DUPLICATE_OR_UNKNOWN_ACTUAL_HIT")
        seen.add(identity)
        event, hit = hits[identity]
        if (row.get("grace_group_id"), row.get("grace_order")) != grace_owners.get(identity, (None, None)):
            raise ValueError("GRACE_NOTEHEAD_ANCHOR_OR_ORDER_MISMATCH")
        validate_hit(hit, score.family, score.kit_map_id, expected_hit=technique_hits.get(hit.note_id))
        if any(row.get(key) != getattr(event, key) for key in ("event_id", "voice_id", "semantic_staff_id", "display_staff_id")) or row.get("measure_id") != measure_ids[event.measure_index]:
            raise ValueError("HIT_ACTUAL_SEMANTIC_OWNERSHIP_MISMATCH")
        candidates = [s for s in surfaces if s.display_staff_id == event.display_staff_id and printed_measures[row["measure_id"]] in s.source_measure_ids]
        if len(candidates) != 1:
            raise ValueError("HIT_PHYSICAL_STAFF_OWNERSHIP_MISMATCH")
        surface = candidates[0]
        if row.get("page_id", page_id) != page_id or row.get("system_id", surface.system_id) != surface.system_id:
            raise ValueError("HIT_PAGE_SYSTEM_OWNER_MISMATCH")
        point = tuple(row["center_px"])
        if len(point) != 2 or not all(math.isfinite(v) for v in point):
            raise ValueError("INVALID_HIT_CENTER")
        coordinate = staff_coordinate(surface, point, stationary_endpoints_only=True)
        if coordinate.get("status") != "VALID":
            raise ValueError("UNPITCHED_STAFF_COORDINATE_INVALID")
        observed = coordinate["continuous_staff_step_above_center"]
        error = abs(observed - hit.display_staff_step) / 2
        if error > PITCH_TOLERANCE_STAFF_SPACES:
            raise ValueError(f"UNPITCHED_POSITION_GEOMETRY_MISMATCH:{identity}:{hit.display_staff_step}:{observed}")
        aligned.append({**row, "sound_kind": "unpitched", "instrument_id": hit.instrument_id,
            "notehead_kind": hit.notehead_kind, "technique": hit.technique,
            "simultaneous_hit_group_id": None if identity in grace_owners else event.simultaneous_hit_group_id,
            "physical_system_id": surface.system_id, "staff_coordinate": coordinate,
            "unpitched_geometry": {"status": "PASSED", "expected_staff_step": hit.display_staff_step,
                "observed_staff_step": observed, "error_staff_spaces": error,
                "tolerance_staff_spaces": PITCH_TOLERANCE_STAFF_SPACES,
                "basis": "actual_notehead_center_and_declared_kit_display_position",
                "spacing_basis": surface.spacing_status, "kit_map_id": score.kit_map_id}})
    if seen != expected:
        raise ValueError("MISSING_OR_EXTRANEOUS_ACTUAL_HIT_HEADS")
    return {"schema_version": "omr_staff_truth_core_v4", "page_id": page_id,
        "coordinate_space": "RASTER_PIXEL", "frames": PageFrames(index.root_viewbox, index.raster_size).as_mapping(),
        "latent_geometry_status": "FINAL_SVG_DERIVED", "visible_staff_ink": {"status": "NOT_COMPUTED"},
        "surfaces": [s.as_mapping() for s in surfaces], "notehead_staff_alignment": aligned,
        "pitch_geometry_gate": {"status": "NOT_APPLICABLE_UNPITCHED"},
        "unpitched_geometry_gate": {"status": "PASSED", "checked_hit_heads": len(aligned)},
        "staff_unit_provenance": {"native_runtime": "Verovio 6.2.1", "declared_unit": 9.0,
            "svg_user_units_per_native_unit": 10, "staff_space_in_native_units": 2,
            "scale_application": "actual_native_staff_group_matrix_then_page_svg_to_raster",
            "single_line_interline_spacing": "NOT_MEASURABLE_SINGLE_LINE",
            "five_line_spacing": "MEASURED_ACTUAL_INTERLINE"},
        "scope": "declared_kit_unpitched_display_position_not_melodic_pitch"}
