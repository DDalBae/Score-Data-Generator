"""Additive typed hit branch within the common staff/neighbor geometry gate."""
from .pitch_alignment import PITCH_TOLERANCE_STAFF_SPACES
from .register_domain import check_neighbor_staff_core, check_page_geometry


def aligned_hit(row, event, hit, surface, surfaces, coordinate, objects, raster_size, *, kit_map_id=None):
    from score_data_generator.core.percussion import KIT_MAP_ID, validate_hit
    kit_map_id = KIT_MAP_ID if kit_map_id is None else kit_map_id
    validate_hit(hit, "percussion_single_line" if surface.line_count == 1 else "drumset", kit_map_id)
    obj = objects.get(row["visual_id"])
    if obj is None or not obj["class_key"].startswith("notehead_") or obj["tone_ids"] != [hit.note_id]:
        raise ValueError("HIT_ACTUAL_VISUAL_GEOMETRY_LINK_MISMATCH")
    if obj["geometry"].get("frame") != "CLEAN_PX":
        raise ValueError("HIT_ACTUAL_VISUAL_FRAME_MISMATCH")
    check_page_geometry(obj["geometry"], raster_size, hit.note_id)
    box = obj["geometry"]["bbox_xyxy"]
    if tuple(row["center_px"]) != ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2):
        raise ValueError("HIT_ACTUAL_VISUAL_CENTER_MISMATCH")
    observed = coordinate["continuous_staff_step_above_center"]
    error = abs(observed - hit.display_staff_step) / 2
    if error > PITCH_TOLERANCE_STAFF_SPACES:
        raise ValueError("UNPITCHED_POSITION_GEOMETRY_MISMATCH:" + hit.note_id)
    return {**row, "sound_kind": "unpitched", "instrument_id": hit.instrument_id,
        "notehead_kind": hit.notehead_kind, "technique": hit.technique,
        "simultaneous_hit_group_id": event.simultaneous_hit_group_id,
        "physical_system_id": surface.system_id, "staff_coordinate": coordinate,
        "ownership_geometry": check_neighbor_staff_core(tuple(row["center_px"]), surface, surfaces, identity=hit.note_id),
        "unpitched_geometry": {"status": "PASSED", "expected_staff_step": hit.display_staff_step,
            "observed_staff_step": observed, "error_staff_spaces": error,
            "tolerance_staff_spaces": PITCH_TOLERANCE_STAFF_SPACES,
            "basis": "actual_notehead_center_and_declared_kit_display_position",
            "spacing_basis": surface.spacing_status, "kit_map_id": kit_map_id}}
