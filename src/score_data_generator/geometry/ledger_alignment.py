"""Link actual final-SVG ledger strokes to independently checked displayed tones.

One physical stroke may serve several simultaneous tones.  Physical ink rows
and note-to-stroke incidences are therefore deliberately different collections.
No stroke is constructed from an expected pitch or inferred from a note count.
"""
from __future__ import annotations

from collections import Counter
import copy
import math

from score_data_generator.geometry.staff import staff_coordinate
from score_data_generator.geometry.register_domain import check_neighbor_staff_core, check_page_geometry


def ledger_steps(staff_step: float) -> tuple[int, ...]:
    """Five-line ledger levels required between the staff and a displayed tone."""
    if not math.isfinite(staff_step) or staff_step != int(staff_step):
        raise ValueError("NON_DIATONIC_EXPECTED_STAFF_STEP")
    sign = 1 if staff_step >= 0 else -1
    return tuple(sign * value for value in range(6, abs(int(staff_step)) + 1, 2))


def ledger_bin(count: int) -> str:
    return "none" if count == 0 else "1-2" if count <= 2 else "3-4" if count <= 4 else "5+"


def _rest_support(obj, objects, surface, score, tolerance):
    """A displaced whole/half rest may have its own actual support ledger.

    Require a semantic rest, direct source identity, one actual rest glyph,
    and the measured hanging/sitting edge at the actual stroke. Such a stroke
    is never counted as a pitched-note ledger or fabricated note connection.
    """
    if score is None or len(obj.get("semantic_event_ids", ())) != 1:
        return None
    event_id = obj["semantic_event_ids"][0]
    event = next((event for event in score.events if event.event_id == event_id), None)
    compact_measure_rest = (event is not None and event.kind == "mrest"
        and getattr(score.view_projection, "kind", None) == "compact_satb")
    ensemble = getattr(score.view_projection, "kind", None) == "ensemble_display"
    ensemble_measure_rest = event is not None and event.kind == "mrest" and ensemble
    ordinary_measure_rest = (event is not None and event.kind == "mrest"
        and not (compact_measure_rest or ensemble_measure_rest))
    if ordinary_measure_rest:
        from score_data_generator.core.event_types import MeasureRest
        measures = [measure for measure in score.measures if measure.number == event.measure_index]
        local = [other for other in score.events if other.measure_index == event.measure_index
            and other.voice_id == event.voice_id]
        # A whole-measure glyph describes contextual silence, including a
        # 3/4 or 6/8 bar; its nominal whole-rest shape is not a duration of 1.
        if (type(event) is not MeasureRest or len(measures) != 1
                or event.onset != 0 or event.duration != measures[0].duration
                or event.duration <= 0 or event.notes
                or event.silence_scope != "one_complete_voice_measure"
                or event.notated_duration.base != 1 or event.notated_duration.dots != 0
                or event.notated_duration.tuplet_ratio is not None
                or len(local) != 1 or local[0].event_id != event_id):
            raise ValueError("REST_LEDGER_MEASURE_REST_CONTEXT:" + event_id)
        if obj.get("measure_id") != measures[0].measure_id:
            raise ValueError("REST_LEDGER_MEASURE_OWNER_MISMATCH:" + event_id)
    if event is None or event.kind != "rest" and not (compact_measure_rest or ensemble_measure_rest or ordinary_measure_rest):
        return None
    if obj.get("source_svg_id") != event_id or event.notated_duration.base not in {1, 2}:
        raise ValueError("UNSUPPORTED_REST_LEDGER_SOURCE:" + obj["visual_id"])
    glyphs = [row for row in objects if row.get("class_key") == "rest_" + str(event.notated_duration.base)
              and row.get("semantic_event_ids") == [event_id]
              and row.get("source_svg_id") == event_id]
    if len(glyphs) != 1:
        raise ValueError("REST_LEDGER_GLYPH_OWNER_AMBIGUOUS:" + event_id)
    glyph = glyphs[0]
    if any(glyph.get(key) != obj.get(key) for key in ("page_id", "system_id", "measure_id", "display_staff_id", "voice_id")):
        raise ValueError("REST_LEDGER_PHYSICAL_OWNER_MISMATCH:" + event_id)
    display_staff = event.display_staff_id
    if ensemble:
        from score_data_generator.notation.ensemble_display import bindings_at
        display_staff = bindings_at(score.as_mapping(), event.measure_index)[event.voice_id]["display_staff_id"]
    if (glyph.get("display_staff_id") != display_staff or glyph.get("voice_id") != event.voice_id
            or ordinary_measure_rest and any(row.get("semantic_staff_id") != event.semantic_staff_id
                for row in (obj, glyph))):
        raise ValueError("REST_LEDGER_SEMANTIC_OWNER_MISMATCH:" + event_id)
    geometry = glyph["geometry"]
    if geometry.get("frame") != "CLEAN_PX" or not geometry.get("bbox_xyxy"):
        raise ValueError("REST_LEDGER_GLYPH_GEOMETRY_MISSING:" + event_id)
    box = geometry["bbox_xyxy"]
    x = (box[0] + box[2]) / 2
    points = obj["geometry"]["points"]
    if not min(p[0] for p in points) <= x <= max(p[0] for p in points):
        raise ValueError("REST_LEDGER_HORIZONTAL_SUPPORT_MISSING:" + event_id)
    # Whole rests hang below the stroke; half rests sit above it. Glyph boxes
    # are explicitly conservative, so preserve the geometric error tolerance.
    edge = box[1] if event.notated_duration.base == 1 else box[3]
    # The ledger belongs to the staff. Its supporting rest has a padded
    # glyph envelope, so compare its edge to the measured stroke below.
    stroke_y = sum(point[1] for point in points) / len(points)
    coordinate = staff_coordinate(surface, (x, stroke_y), stationary_endpoints_only=True)
    if coordinate.get("status") != "VALID":
        raise ValueError("REST_LEDGER_GLYPH_OUTSIDE_STAFF_DOMAIN:" + event_id)
    if abs(edge - stroke_y) / coordinate["local_spacing_px"] > tolerance:
        raise ValueError("REST_LEDGER_VERTICAL_SUPPORT_MISMATCH:" + event_id)
    return {"rest_event_id": event_id, "rest_visual_id": glyph["visual_id"], "notation_base": event.notated_duration.base,
            "attachment": "hangs_below" if event.notated_duration.base == 1 else "sits_above",
            "basis": "actual_rest_glyph_edge_and_direct_svg_rest_ledger_source"}


def align_ledger_ink(visual_truth, noteheads, surfaces, raster_size, *, score=None, tolerance_staff_spaces=0.15):
    """Return explicit ink/link evidence, rejecting absent or ambiguous strokes."""
    if visual_truth.get("coordinate_space") != "CLEAN_PX":
        raise ValueError("LEDGER_ALIGNMENT_REQUIRES_CLEAN_FRAME")
    actual, by_level, used, rest_links = [], {}, set(), []
    for obj in visual_truth.get("objects", ()):
        if obj.get("class_key") != "ledger_line":
            continue
        identity = obj["visual_id"]
        if identity in used:
            raise ValueError("DUPLICATE_ACTUAL_LEDGER_INK")
        used.add(identity)
        owners = [surface for surface in surfaces
                  if surface.display_staff_id == obj.get("display_staff_id")
                  and surface.system_id == obj.get("system_id")
                  and obj.get("measure_id") in surface.source_measure_ids]
        if len(owners) != 1 or obj.get("page_id") != owners[0].page_id:
            raise ValueError("LEDGER_PHYSICAL_STAFF_OWNERSHIP_AMBIGUOUS:" + identity)
        surface = owners[0]
        geometry = obj.get("geometry", {})
        if geometry.get("frame") != "CLEAN_PX" or geometry.get("kind") not in {"polyline", "centerline"}:
            raise ValueError("LEDGER_REQUIRES_ACTUAL_STROKE_CENTERLINE:" + identity)
        points = geometry.get("points")
        if not isinstance(points, (tuple, list)) or len(points) < 2:
            raise ValueError("LEDGER_REQUIRES_ACTUAL_STROKE_POINTS:" + identity)
        if any(len(point) != 2 or any(type(x) not in (int, float) or not math.isfinite(x) for x in point) for point in points):
            raise ValueError("INVALID_LEDGER_STROKE_POINTS:" + identity)
        check_page_geometry(geometry, raster_size, identity)
        x0, x1 = min(p[0] for p in points), max(p[0] for p in points)
        if x1 <= x0:
            raise ValueError("ZERO_EXTENT_LEDGER_STROKE:" + identity)
        measured = [staff_coordinate(surface, tuple(point), stationary_endpoints_only=True) for point in points]
        if any(row.get("status") != "VALID" for row in measured):
            raise ValueError("LEDGER_OUTSIDE_PLANNED_STAFF_DOMAIN:" + identity)
        steps = [float(row["continuous_staff_step_above_center"]) for row in measured]
        mean = sum(steps) / len(steps)
        level = round(mean / 2) * 2
        if abs(level) < 6 or any(abs(value - level) / 2 > tolerance_staff_spaces for value in steps):
            raise ValueError("LEDGER_STROKE_OFF_EXPECTED_STAFF_LEVEL:" + identity)
        middle = ((x0 + x1) / 2, sum(p[1] for p in points) / len(points))
        ownership = check_neighbor_staff_core(middle, surface, surfaces, identity=identity)
        rest = _rest_support(obj, visual_truth["objects"], surface, score, tolerance_staff_spaces)
        row = {"visual_id": identity, "source_shape_number": obj.get("source_shape_number"),
            "page_id": surface.page_id, "system_id": surface.system_id,
            "surface_id": surface.surface_id, "measure_id": obj["measure_id"],
            "display_staff_id": surface.display_staff_id, "geometry": copy.deepcopy(geometry),
            "side": "upper" if level > 0 else "lower", "ledger_depth": (abs(level) - 4) // 2,
            "measured_staff_step": mean, "staff_step": level, "x_extent_px": [x0, x1],
            "tone_ids": [], "event_ids": [rest["rest_event_id"]] if rest else [],
            "ink_role": "rest_support" if rest else "pitched_note_ledger", "ownership_geometry": ownership}
        actual.append(row)
        if rest:
            if any(link["rest_event_id"] == rest["rest_event_id"] for link in rest_links):
                raise ValueError("AMBIGUOUS_REST_LEDGER_SUPPORT:" + rest["rest_event_id"])
            rest_links.append({**rest, "ink_id": identity, "surface_id": surface.surface_id,
                "page_id": surface.page_id, "system_id": surface.system_id, "measure_id": obj["measure_id"],
                "display_staff_id": surface.display_staff_id, "staff_step": level, "status": "PASSED"})
        else:
            by_level.setdefault((surface.surface_id, obj["measure_id"], level), []).append(row)
    links, expected_bins, observed_bins = [], Counter(), Counter()
    for note in noteheads:
        unpitched = "unpitched_geometry" in note
        expected = ledger_steps(note["unpitched_geometry" if unpitched else "pitch_geometry"]["expected_staff_step"])
        surface_id = note["staff_coordinate"]["staff_surface_id"]
        ink_ids = []
        for level in expected:
            matches = [row for row in by_level.get((surface_id, note["measure_id"], level), ())
                       if row["x_extent_px"][0] <= note["center_px"][0] <= row["x_extent_px"][1]]
            if len(matches) != 1:
                reason = "MISSING" if not matches else "AMBIGUOUS"
                raise ValueError(f"{reason}_ACTUAL_LEDGER_NOTE_LINK:{note['tone_id']}:{level}")
            row = matches[0]
            if unpitched:
                if row["tone_ids"] and row["ink_role"] != "unpitched_note_ledger":
                    raise ValueError("LEDGER_SOUND_KIND_OWNER_CONFLICT")
                row["ink_role"] = "unpitched_note_ledger"
            ink_ids.append(row["visual_id"])
            row["tone_ids"].append(note["tone_id"])
            if note["event_id"] not in row["event_ids"]:
                row["event_ids"].append(note["event_id"])
        side = "none" if not expected else "upper" if expected[0] > 0 else "lower"
        key = side + ":" + ledger_bin(len(expected))
        expected_bins[key] += 1
        observed_bins[side + ":" + ledger_bin(len(ink_ids))] += 1
        links.append({"tone_id": note["tone_id"], "event_id": note["event_id"],
            "voice_id": note["voice_id"], "page_id": note["page_id"],
            "system_id": note["system_id"], "measure_id": note["measure_id"],
            "display_staff_id": note["display_staff_id"], "surface_id": surface_id,
            "expected_staff_steps": list(expected), "observed_ink_ids": ink_ids,
            "side": side, "expected_bin": ledger_bin(len(expected)),
            "observed_bin": ledger_bin(len(ink_ids)), "status": "PASSED",
            **({"sound_kind": "unpitched", "instrument_id": note["instrument_id"]} if unpitched else {}),
            **({"grace_group_id": note["grace_group_id"], "grace_order": note["grace_order"]}
               if "grace_group_id" in note else {})})
    orphan = [row["visual_id"] for row in actual if not row["tone_ids"] and row["ink_role"] != "rest_support"]
    if orphan:
        raise ValueError("UNOWNED_ACTUAL_LEDGER_INK:" + ",".join(orphan))
    incidences = sum(len(row["observed_ink_ids"]) for row in links)
    return {"schema_version": "omr_ledger_alignment_core_v2", "coordinate_space": "CLEAN_PX",
        "basis": "actual_final_svg_stroke_centerlines_and_verified_displayed_pitch",
        "unique_ink": actual, "note_links": links, "rest_links": rest_links,
        "summary": {"status": "PASSED", "unique_ink_count": len(actual),
            "note_row_count": len(links), "ledger_note_count": sum(bool(row["observed_ink_ids"]) for row in links),
            "note_link_count": incidences, "shared_ink_count": sum(len(row["tone_ids"]) > 1 for row in actual),
            "unique_note_ink_count": sum(row["ink_role"] == "pitched_note_ledger" for row in actual),
            **({"unique_unpitched_ink_count": sum(row["ink_role"] == "unpitched_note_ledger" for row in actual)}
               if any("unpitched_geometry" in note for note in noteheads) else {}),
            "unique_rest_support_ink_count": len(rest_links), "rest_link_count": len(rest_links),
            "unique_ink_by_side": dict(sorted(Counter(row["side"] for row in actual).items())),
            "expected_note_bins": dict(sorted(expected_bins.items())),
            "observed_note_bins": dict(sorted(observed_bins.items())), "missing": 0, "unowned": 0},
        "visible_ink_measurement": "NOT_COMPUTED; SVG latent ink centerline identity only"}
