"""Finite planned-register domains, separate from pitch-error acceptance."""
from __future__ import annotations
from dataclasses import replace
from functools import lru_cache
import math
from score_data_generator.geometry.curves import nearest_curve_frame, y_at_x


def register_rows(score, intent):
    if score.profile.is_grouped:
        parts = {p.part_id: p for p in score.parts}
        return {v.voice_id: {"voice_id": v.voice_id,
            **{key: getattr(parts[v.part_id].declared_range, key)
                for key in ("written_min", "written_max", "sounding_min", "sounding_max")},
            "ledger_direction": "none", "target_min_notes": 0}
            for v in score.voices if parts[v.part_id].sound_kind == "pitched"}
    required = {"voice_id", "written_min", "written_max", "sounding_min", "sounding_max", "ledger_direction", "target_min_notes"}
    if not isinstance(intent, (list, tuple)):
        raise ValueError("REGISTER_GEOMETRY_INTENT_REQUIRED")
    rows = {}
    for row in intent:
        if not isinstance(row, dict) or set(row) != required or row["voice_id"] in rows:
            raise ValueError("INVALID_REGISTER_GEOMETRY_INTENT")
        if any(type(row[key]) is not int or not 0 <= row[key] <= 127 for key in ("written_min", "written_max", "sounding_min", "sounding_max")):
            raise ValueError("INVALID_REGISTER_GEOMETRY_BOUNDS")
        if row["written_min"] > row["written_max"] or row["sounding_min"] > row["sounding_max"]:
            raise ValueError("INVALID_REGISTER_GEOMETRY_BOUNDS")
        if row["ledger_direction"] not in {"none", "upper", "lower"} or type(row["target_min_notes"]) is not int or row["target_min_notes"] < 0:
            raise ValueError("INVALID_LEDGER_GEOMETRY_INTENT")
        rows[row["voice_id"]] = row
    if set(rows) != {voice.voice_id for voice in score.voices}:
        raise ValueError("REGISTER_GEOMETRY_VOICE_MEMBERSHIP_MISMATCH")
    return rows


def display_ottava_shifts(score):
    """Only the new display component displaces the original written register."""
    plan = getattr(score, "piano_display_plan", None)
    if plan is None:
        return {}
    mapping = plan.as_mapping() if hasattr(plan, "as_mapping") else plan
    result = {}
    for span in mapping["ottava_spans"]:
        for identity in span["event_ids"]:
            if identity in result or type(span["octaves"]) is not int or span["octaves"] not in {-1, 1}:
                raise ValueError("PIANO_DISPLAY_REGISTER_OTTAVA_OWNER")
            result[identity] = span["octaves"]
    return result


def event_register(score, event, registers):
    """Use the selected instrument at this attack, retaining the Part identity."""
    row = registers[event.voice_id]
    selected = getattr(score, "ensemble_context", None)
    if selected is None:
        return row
    from score_data_generator.core.ensemble_context import effective_part
    voice = next(v for v in score.voices if v.voice_id == event.voice_id)
    part = next(p for p in score.parts if p.part_id == voice.part_id)
    active = effective_part(part, selected.as_mapping()['selection'], event.measure_index, event.onset)
    return {**row, **{key: getattr(active.declared_range, key)
        for key in ("written_min", "written_max", "sounding_min", "sounding_max")}}


def check_note_register(event, note, registers, *, display_octaves=0, score=None):
    row = event_register(score, event, registers)
    p = note.written_pitch
    if type(display_octaves) is not int or display_octaves not in {-1, 0, 1}:
        raise ValueError("PIANO_DISPLAY_REGISTER_OTTAVA_OWNER")
    written = 12 * (p.octave + 1 + display_octaves) + dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)[p.step] + p.alter
    if not row["written_min"] <= written <= row["written_max"]:
        raise ValueError("WRITTEN_REGISTER_GEOMETRY_CONSTRAINT_VIOLATION:" + note.note_id)
    if not row["sounding_min"] <= note.sounding_midi <= row["sounding_max"]:
        raise ValueError("SOUNDING_REGISTER_GEOMETRY_CONSTRAINT_VIOLATION:" + note.note_id)


@lru_cache(maxsize=256)
def _step_range(low, high, shape, line):
    from score_data_generator.geometry.pitch_alignment import expected_staff_step

    context = {"clef_shape": shape, "clef_line": line, "written_pitch_is_display_pitch": True}
    steps = []
    # Include every bounded enharmonic spelling, not a sharp-only MIDI decode.
    for octave in range(10):
        for step, offset in dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11).items():
            for alter in range(-2, 3):
                if low <= 12 * (octave + 1) + offset + alter <= high:
                    steps.append(expected_staff_step({"step": step, "octave": octave}, context))
    if not steps:
        raise ValueError("UNREPRESENTABLE_REGISTER_GEOMETRY_BOUND")
    return min(steps), max(steps)


def planned_surface_domains(surfaces, score, registers):
    from score_data_generator.core.notation import notation_context
    measures = {measure.number: measure.measure_id for measure in score.measures}
    shifts = display_ottava_shifts(score)
    piano_display = getattr(score, "piano_display_plan", None) is not None
    from score_data_generator.notation.ensemble_display import bindings_at, selected
    graph = score.as_mapping() if getattr(score, "ensemble_context", None) is not None else None
    routed = ({m.number: bindings_at(graph, m.number) for m in score.measures}
        if graph is not None and selected(graph) is not None else {})
    def display_staff(event):
        return (routed[event.measure_index][event.voice_id]['display_staff_id']
            if routed else event.display_staff_id)
    result, evidence = [], []
    for surface in surfaces:
        if score.profile.is_grouped and next(s for s in score.staves if s.staff_id == surface.display_staff_id).sound_kind == "unpitched":
            result.append(surface)
            evidence.append({"surface_id": surface.surface_id, "basis": "typed_unpitched_display_domain_not_pitch_register",
                "max_staff_spaces": 8, "radius_px": surface.valid_normal_distance_px})
            continue
        ranges = []
        events = [event for event in score.events if display_staff(event) == surface.display_staff_id
                  and measures[event.measure_index] in surface.source_measure_ids]
        if not events:
            # A completely cross-staff measure can still print the vacated staff.
            # Its finite empty domain comes from its own voice/register and clef,
            # never from a nearest observed note or a fabricated staff surface.
            events = [replace(event, display_staff_id=surface.display_staff_id) for event in score.events
                      if event.semantic_staff_id == surface.display_staff_id
                      and measures[event.measure_index] in surface.source_measure_ids]
        for event in events:
            context = notation_context(score, event)
            row = event_register(score, event, registers)
            displacement = shifts.get(event.event_id, 0)
            low, high = _step_range(row["written_min"] - 12 * displacement,
                row["written_max"] - 12 * displacement, context["clef_shape"], context["clef_line"])
            item = (event.voice_id, context["clef_shape"], context["clef_line"], low, high, displacement)
            if item not in ranges:
                ranges.append(item)
        if not ranges:
            raise ValueError("STAFF_REGISTER_CONTEXT_MISSING")
        spaces = max(3.0, max(max(abs(row[3]), abs(row[4])) for row in ranges) / 2 + 1)
        if not math.isfinite(spaces) or spaces > 32:
            raise ValueError("UNSUPPORTED_FINITE_STAFF_REGISTER_DOMAIN")
        # Minimum spacing retains the conservative finite-radius convention.
        radius = spaces * min(value for _, value in surface.local_spacing_px)
        result.append(replace(surface, valid_normal_distance_px=radius))
        evidence.append({"surface_id": surface.surface_id, "max_staff_spaces": spaces,
            "radius_px": radius, "margin_staff_spaces": 1.0,
            "basis": ("planned_original_chromatic_bounds_display_ottava_and_effective_clefs" if piano_display
                else "planned_chromatic_bounds_all_supported_spellings_effective_display_clefs"),
            "voice_clef_step_bounds": [{"voice_id": row[0], "clef_shape": row[1], "clef_line": row[2],
                "minimum_staff_step": row[3], "maximum_staff_step": row[4],
                **({"display_octaves": row[5]} if piano_display else {})} for row in ranges]})
    return result, evidence


class OffPageStaffNote(ValueError):
    """A source/pitch-confirmed note and one whole physical staff line exceed the page."""


def check_page_geometry(geometry, raster_size, identity, *, surface=None):
    box = geometry.get("bbox_xyxy")
    if not isinstance(box, (list, tuple)) or len(box) != 4 or not all(type(x) in (int, float) and math.isfinite(x) for x in box):
        raise ValueError("REQUIRED_GEOMETRY_ENVELOPE_MISSING:" + identity)
    if box[0] > box[2] or box[1] > box[3]:
        raise ValueError("UNORDERED_REQUIRED_GEOMETRY_ENVELOPE:" + identity)
    width, height = raster_size
    if box[0] < 0 or box[1] < 0 or box[2] > width or box[3] > height:
        if (surface is not None and surface.line_count == 5 and len(surface.ordered_line_curves_px) == 5
                and geometry.get("frame") == "CLEAN_PX" and 0 <= box[0] < box[2] <= width
                and 0 <= box[1] < box[3] and box[3] > height):
            for line in surface.ordered_line_curves_px:
                if (len(line) >= 2 and line[0][0] < line[-1][0]
                        and all(0 <= x <= width and math.isfinite(y) and y > height for x, y in line)):
                    raise OffPageStaffNote(f"REQUIRED_NOTATION_CLIPPED:{identity}:"
                                           f"staff={surface.display_staff_id}:"
                                           f"height={height}:line_min_y={min(y for _, y in line)}:"
                                           f"note_max_y={box[3]}")
        raise ValueError("REQUIRED_NOTATION_CLIPPED:" + identity)


def check_neighbor_staff_core(center, own_surface, surfaces, *, identity):
    """Reject actual ink inside another staff's core, not mere tube overlap.

    Cross-staff notation uses its declared actual display surface as the owner;
    a closer but non-intersecting neighbor is not used to reassign it.
    """
    neighbors = []
    for neighbor in surfaces:
        if neighbor.surface_id == own_surface.surface_id or not neighbor.valid_x[0] <= center[0] <= neighbor.valid_x[1]:
            continue
        spacing = y_at_x(neighbor.local_spacing_px, center[0])
        ys = [point[1] for curve in neighbor.ordered_line_curves_px for point in curve]
        margin = max(value for _, value in neighbor.local_spacing_px) * 0.25
        if center[1] < min(ys) - margin or center[1] > max(ys) + margin:
            # A distant polyline segment junction can have numerically almost
            # equal projections without any possible staff-core overlap. Prove
            # exclusion by the whole actual line envelope before asking for a
            # unique nearest frame; never enlarge the pitch-error tolerance.
            neighbors.append({"surface_id": neighbor.surface_id,
                "vertical_distance_staff_spaces": abs(y_at_x(neighbor.centerline_px, center[0]) - center[1]) / spacing,
                "status": "OUTSIDE_ACTUAL_NEIGHBOR_CORE_ENVELOPE"})
            continue
        frame = nearest_curve_frame(neighbor.centerline_px, center, stationary_endpoints_only=True)
        if frame["status"] != "VALID":
            raise ValueError("NEIGHBOR_STAFF_COORDINATE_AMBIGUOUS:" + identity)
        distance = abs(frame["signed_distance_px"]) / spacing
        neighbors.append({"surface_id": neighbor.surface_id, "distance_staff_spaces": distance})
        if distance <= (neighbor.line_count - 1) / 2 + 0.25:
            raise ValueError("NOTATION_INTERSECTS_NEIGHBOR_STAFF_CORE:" + identity)
    return {"status": "EXPLICIT_SVG_OWNER_OUTSIDE_NEIGHBOR_CORES", "neighbors": neighbors}
