"""Native modern TAB fret position and interrupted physical string lines."""
from dataclasses import replace
import math

from .frames import PageFrames
from .staff import extract_staff_surfaces, staff_coordinate

TAB_STAFF_LINE_POLICY = "native_tab_gap_segments_latent_collinear_completion"
TAB_POSITION_TOLERANCE = .15


def join_tab_line_segments(curves):
    """Complete collinear latent lines; never claim ink inside native gaps."""
    groups, points = {}, []
    for curve in curves:
        if (len(curve) != 2 or not all(math.isfinite(value) for point in curve for value in point)
                or abs(curve[0][1] - curve[1][1]) > 1e-7 or curve[1][0] < curve[0][0]):
            raise ValueError("TAB_STAFF_REQUIRES_HORIZONTAL_NATIVE_SEGMENTS")
        if curve[1][0] == curve[0][0]:
            if curve[0][1] != curve[1][1]:
                raise ValueError("TAB_STAFF_REQUIRES_HORIZONTAL_NATIVE_SEGMENTS")
            # Native fret gaps can meet at a zero-length path. Preserve its
            # source paint, but do not invent a latent line or extend its domain.
            points.append(curve[0])
            continue
        groups.setdefault(curve[0][1], []).append(curve)
    if len(groups) not in {4, 6}:
        raise ValueError("TAB_STAFF_REQUIRES_FOUR_OR_SIX_STRING_LINES")
    result = []
    for y, segments in sorted(groups.items()):
        ordered = sorted(segments)
        if any(b[0][0] < a[-1][0] - 1e-7 for a, b in zip(ordered, ordered[1:])):
            raise ValueError("TAB_NATIVE_STAFF_SEGMENTS_OVERLAP")
        result.append(((ordered[0][0][0], y), (ordered[-1][-1][0], y)))
    domains = {line[0][1]: (line[0][0], line[-1][0]) for line in result}
    if any(y not in domains or not domains[y][0] <= x <= domains[y][1] for x, y in points):
        raise ValueError("TAB_ZERO_LENGTH_SEGMENT_OUTSIDE_POSITIVE_ROW")
    return result


def tablature_staff_truth(index, page_id, score, noteheads, *, visual_truth, engraving=None):
    tab = score.musical.tablature
    if tab is None or tab.view_kind != "tablature" or visual_truth is None:
        raise ValueError("TAB_STAFF_REQUIRES_EXPLICIT_SOURCE_AND_ACTUAL_VISUAL")
    by_staff = {s.number: s for s in score.staves}
    surfaces = []
    for surface in extract_staff_surfaces(index, page_id, sample_step_staff_spaces=8,
            valid_tube_staff_spaces=8, split_tab_strokes=True):
        staff = by_staff.get(int(surface.display_staff_id.removeprefix("staff_")))
        if staff is None or staff.coordinate_policy != "tablature_string_lines" or staff.line_count != surface.line_count:
            raise ValueError("TAB_ACTUAL_STAFF_DEFINITION_MISMATCH")
        surfaces.append(replace(surface, display_staff_id=staff.staff_id))
    leaves = {n.note_id: (e, n) for e in score.events for n in e.notes}
    assignments = {a.note_id: a for a in tab.assignments}
    setups = {s.part_id: s for s in tab.setups}
    harmonics = {h.note_id:h for h in getattr(score.musical.instrument_techniques,'harmonics',())} if tab.policy_id=='modern-string-tab-v2' else {}
    objects = {obj["visual_id"]: obj for obj in visual_truth["objects"]}
    from score_data_generator.notation.sustain_carriers import allocate, carrier_maps
    _, carriers = carrier_maps(allocate(score, engraving or {}))
    measure_ids = {m.number: m.measure_id for m in score.measures}
    page_measures = {m for s in surfaces for m in s.source_measure_ids}
    expected = {n for n, (e, _) in leaves.items() if measure_ids[e.measure_index] in page_measures}
    aligned, seen = [], set()
    for row in noteheads:
        identity = row.get("tone_id")
        if identity not in leaves or identity in seen or identity not in assignments:
            raise ValueError("TAB_DUPLICATE_OR_UNASSIGNED_ACTUAL_FRET")
        seen.add(identity)
        event, note = leaves[identity]
        assignment = assignments[identity]
        setup = setups[assignment.part_id]
        if any(row.get(k) != getattr(event, k) for k in ("event_id", "voice_id", "semantic_staff_id", "display_staff_id")) or row.get("measure_id") != measure_ids[event.measure_index]:
            raise ValueError("TAB_FRET_SOURCE_OWNERSHIP_MISMATCH")
        candidates = [s for s in surfaces if s.display_staff_id == event.display_staff_id and row["measure_id"] in s.source_measure_ids]
        if len(candidates) != 1:
            raise ValueError("TAB_FRET_PHYSICAL_STAFF_OWNERSHIP")
        surface = candidates[0]
        obj = objects.get(row.get("visual_id"))
        expected_owners = carriers[identity]['note_ids'] if identity in carriers else [identity]
        if obj is None or obj.get("class_key") != "tablature_fret" or obj.get("tone_ids") != expected_owners:
            raise ValueError("TAB_FRET_ACTUAL_VISUAL_BINDING")
        box = obj["geometry"]["bbox_xyxy"]
        point = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        if tuple(row["center_px"]) != point or not all(math.isfinite(v) for v in point):
            raise ValueError("TAB_FRET_ACTUAL_CENTER_MISMATCH")
        if row.get("page_id") != page_id or row.get("system_id") != surface.system_id:
            raise ValueError("TAB_FRET_PAGE_SYSTEM_MISMATCH")
        coordinate = staff_coordinate(surface, point, stationary_endpoints_only=True)
        if coordinate.get("status") != "VALID":
            raise ValueError("TAB_FRET_OUTSIDE_FINITE_STAFF_DOMAIN")
        expected_step = surface.line_count + 1 - 2 * assignment.string_number
        observed = coordinate["continuous_staff_step_above_center"]
        error = abs(observed - expected_step) / 2
        if error > TAB_POSITION_TOLERANCE:
            raise ValueError(f"TAB_FRET_STRING_POSITION_MISMATCH:{identity}:{expected_step}:{observed}")
        base = setup.open_midi[assignment.string_number - 1] + setup.capo_fret + assignment.fret
        harmonic = harmonics.get(identity)
        if harmonic is not None and harmonic.base_sounding_midi != base:
            raise ValueError("TAB_HARMONIC_FRET_BASE_MISMATCH")
        sounding = harmonic.sounding_midi if harmonic is not None else base
        if sounding != note.sounding_midi:
            raise ValueError("TAB_FRET_TUNING_CAPO_SOUNDING_PITCH_MISMATCH")
        aligned.append({**row, "notation_kind": "tablature_fret", "staff_coordinate": coordinate,
            "physical_system_id": surface.system_id,
            "tablature_geometry": {"status": "PASSED", "string_number": assignment.string_number,
                "course_number": assignment.string_number, "line_number_from_top": assignment.string_number,
                "fret": assignment.fret, "sounding_midi": sounding, "expected_staff_step": expected_step,
                **({'fretted_base_midi':base,'harmonic_control_id':harmonic.control_id} if harmonic is not None else {}),
                "observed_staff_step": observed, "error_staff_spaces": error,
                "tolerance_staff_spaces": TAB_POSITION_TOLERANCE,
                "basis": "actual_qualified_fret_ink_center_and_source_owned_string_line"}})
    if seen != expected:
        raise ValueError("TAB_MISSING_OR_EXTRANEOUS_ACTUAL_FRETS")
    return {"schema_version": "omr_staff_truth_core_v6", "page_id": page_id,
        "coordinate_space": "RASTER_PIXEL", "frames": PageFrames(index.root_viewbox, index.raster_size).as_mapping(),
        "latent_geometry_status": "FINAL_SVG_DERIVED", "visible_staff_ink": {"status": "NOT_COMPUTED"},
        "surfaces": [s.as_mapping() for s in surfaces], "notehead_staff_alignment": aligned,
        "pitch_geometry_gate": {"status": "NOT_APPLICABLE_TAB_STRING_COORDINATES"},
        "tablature_geometry_gate": {"status": "PASSED", "checked_fret_symbols": len(aligned)},
        "staff_line_policy": TAB_STAFF_LINE_POLICY,
        "scope": "typed_four_or_six_line_tab_frets_with_source_written_and_sounding_pitch"}
