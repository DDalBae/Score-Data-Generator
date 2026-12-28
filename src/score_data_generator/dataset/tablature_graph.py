"""Independent portable tuning/fret, diagram and actual string-line joins."""
from collections import Counter
import math
from statistics import median

from .contract import require
from .grouped_graph import _geometry_projection

_TUNINGS = {"guitar": (64, 59, 55, 50, 45, 40), "electric_bass": (43, 38, 33, 28)}
_SETUP = {"part_id", "instrument_id", "open_midi", "capo_fret", "max_fret", "string_numbering", "course_numbering", "line_numbering", "rhythm_policy"}
_ASSIGNMENT = {"note_id", "event_id", "part_id", "string_number", "fret"}
_DIAGRAM = {"diagram_id", "event_id", "part_id", "string_frets", "first_fret", "barres"}


def _index(rows, key):
    require(type(rows) is list and all(type(r) is dict and type(r.get(key)) is str for r in rows), "TAB_ROWS")
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), "TAB_DUPLICATE_ID")
    return result


def _source(semantic):
    tab = semantic["tablature"]
    require(type(tab) is dict and set(tab) == ({"policy_id", "setups", "assignments", "diagrams", "view_kind"}
        | ({"techniques"} if "techniques" in tab else set()) | ({"bends"} if "bends" in tab else set())
        | ({'instruction_plan'} if 'instruction_plan' in tab else set()) | ({'instructions'} if 'instructions' in tab else set())
        | ({'harmony_chart'} if 'harmony_chart' in tab else set()))
        and tab["policy_id"] in {"modern-string-tab-v1","modern-string-tab-v2"} and tab["view_kind"] in {"standard", "tablature"}, "TAB_POLICY")
    require(tab['policy_id']=='modern-string-tab-v2' or not set(tab)&{'instruction_plan','instructions','harmony_chart'},'TAB_V1_COMPONENT_SCOPE')
    from score_data_generator.notation.guitar_chart import validate_source
    validate_source(semantic)
    setups = _index(tab["setups"], "part_id")
    require(1 <= len(setups) <= 2, "TAB_SETUP_BUDGET")
    for setup in setups.values():
        tuning = _TUNINGS.get(setup.get("instrument_id"))
        require(set(setup) == _SETUP and tuning is not None and type(setup["open_midi"]) is list
            and len(setup["open_midi"]) == len(tuning) and all(type(n) is int for n in setup["open_midi"])
            and all(abs(a - b) <= 2 for a, b in zip(setup["open_midi"], tuning))
            and all(a > b for a, b in zip(setup["open_midi"], setup["open_midi"][1:])), "TAB_TUNING")
        require(type(setup["capo_fret"]) is int and 0 <= setup["capo_fret"] <= 5
            and type(setup["max_fret"]) is int and 5 <= setup["max_fret"] <= 12, "TAB_CAPO_FRET_RANGE")
        require(setup["string_numbering"] == "highest_string_is_1" and setup["course_numbering"] == "same_as_string"
            and setup["line_numbering"] == "top_line_is_1" and setup["rhythm_policy"] == "native_tab_group_duration_stems_rests_v1", "TAB_NUMBERING_RHYTHM_POLICY")
    parts = {p["part_id"]: p for p in semantic["parts"]}
    declaration = semantic.get("instrumentation")
    require(type(declaration) is dict and type(declaration.get("parts")) is list, "TAB_INSTRUMENTATION_REQUIRED")
    declared_parts = _index(declaration["parts"], "part_id")
    require(set(setups) <= set(declared_parts)
        and all(declared_parts[key]["instrument_id"] == setup["instrument_id"] for key, setup in setups.items()),
        "TAB_SETUP_DECLARED_INSTRUMENT_MEMBERSHIP")
    if semantic.get("view_projection") is None:
        require(set(setups) <= set(parts), "TAB_FULL_SOURCE_SETUP_PART_MEMBERSHIP")
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    for part_id in set(parts) & set(setups):
        part = parts[part_id]
        require(part["instrument_id"] == setups[part_id]["instrument_id"]
            and part["transposition_semitones"] == -12 and part["transposition_diatonic"] == -7, "TAB_WRITTEN_OCTAVE_CONVENTION")
    notes = {n["note_id"]: (e, n, staves[e["semantic_staff_id"]]["part_id"]) for e in semantic["events"] for n in e["notes"]
             if staves[e["semantic_staff_id"]]["part_id"] in setups}
    assignments = _index(tab["assignments"], "note_id")
    for assignment in assignments.values():
        require(set(assignment) == _ASSIGNMENT and assignment["part_id"] in setups, "TAB_ASSIGNMENT_DECLARED_SETUP")
        setup = setups[assignment["part_id"]]
        require(type(assignment["string_number"]) is int and 1 <= assignment["string_number"] <= len(setup["open_midi"])
            and type(assignment["fret"]) is int and 0 <= assignment["fret"] <= setup["max_fret"], "TAB_ASSIGNMENT_DECLARED_RANGE")
    selected = {key: a for key, a in assignments.items() if a["part_id"] in parts}
    require(set(selected) == set(notes), "TAB_ASSIGNMENT_SOURCE_MEMBERSHIP")
    used = set()
    for identity, assignment in selected.items():
        require(set(assignment) == _ASSIGNMENT, "TAB_ASSIGNMENT_FIELDS")
        event, note, part_id = notes[identity]
        setup = setups[part_id]
        number, fret = assignment["string_number"], assignment["fret"]
        require(assignment["event_id"] == event["event_id"] and assignment["part_id"] == part_id
            and type(number) is int and 1 <= number <= len(setup["open_midi"])
            and type(fret) is int and 0 <= fret <= setup["max_fret"]
            and (event["event_id"], number) not in used, "TAB_STRING_FRET_OR_SIMULTANEITY")
        used.add((event["event_id"], number))
        sounding = setup["open_midi"][number - 1] + setup["capo_fret"] + fret
        pitch = note.get("written_pitch")
        require(type(pitch) is dict and set(pitch) == {"step", "octave", "alter"}
            and pitch["step"] in "cdefgab" and type(pitch["octave"]) is int and type(pitch["alter"]) is int, "TAB_WRITTEN_PITCH")
        written = 12 * (pitch["octave"] + 1) + dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)[pitch["step"]] + pitch["alter"]
        from score_data_generator.notation.harmonics import mapping_offset
        offset=mapping_offset(semantic,identity) if tab['policy_id']=='modern-string-tab-v2' else 0
        require(type(note.get("sounding_midi")) is int and note["sounding_midi"] == sounding+offset and sounding == written - 12,
            "TAB_TUNING_CAPO_FRET_WRITTEN_SOUNDING_PITCH")
    diagrams = _index(tab["diagrams"], "diagram_id")
    for diagram in diagrams.values():
        require(set(diagram) == _DIAGRAM and type(diagram["event_id"]) is str
            and diagram["diagram_id"] == "diagram_" + diagram["event_id"]
            and diagram["part_id"] in setups, "TAB_DIAGRAM_FIELDS")
        if diagram["part_id"] not in parts:
            continue
        members = [a for a in selected.values() if a["event_id"] == diagram["event_id"]]
        setup = setups.get(diagram["part_id"])
        require(setup is not None and len(members) >= 2, "TAB_DIAGRAM_SOURCE_CHORD")
        frets = {a["string_number"]: a["fret"] for a in members}
        require(diagram["string_frets"] == [frets.get(n) for n in range(1, len(setup["open_midi"]) + 1)]
            and type(diagram["first_fret"]) is int and 1 <= diagram["first_fret"] <= setup["max_fret"]
            and all(f is None or f == 0 or diagram["first_fret"] <= f <= diagram["first_fret"] + 4 for f in diagram["string_frets"]), "TAB_DIAGRAM_FRET_BINDING")
        require(type(diagram["barres"]) is list and len(diagram["barres"]) <= 2, "TAB_BARRE_BUDGET")
        for barre in diagram["barres"]:
            require(type(barre) is list and len(barre) == 3 and all(type(n) is int for n in barre), "TAB_BARRE_FIELDS")
            first, last, fret = barre
            require(1 <= first < last <= len(setup["open_midi"]) and fret > 0
                and all(frets.get(n) == fret for n in range(first, last + 1)), "TAB_BARRE_SOURCE_FRETS")
    from .tablature_techniques import validate_source_techniques
    validate_source_techniques(semantic)
    from .tab_bends import validate_source_bends
    validate_source_bends(semantic)
    from score_data_generator.notation.string_positions import validate as validate_positions
    from score_data_generator.notation.guitar_instructions import validate as validate_instructions
    validate_positions(semantic);validate_instructions(semantic)
    return tab, setups, selected, notes, diagrams


def validate_diagram_primitives(diagram, primitives):
    expected = Counter(("string", n, None, None, None) for n in range(1, len(diagram["string_frets"]) + 1))
    expected.update(("fret", None, diagram["first_fret"] + i - 1, None, None) for i in range(6))
    for number, fret in enumerate(diagram["string_frets"], 1):
        if fret is None:
            expected[("muted", number, "muted", None, None)] += 2
        else:
            expected[("open" if fret == 0 else "finger", number, fret, None, None)] += 1
    expected.update(("barre", None, fret, first, last) for first, last, fret in diagram["barres"])
    actual = Counter((p.get("role"), p.get("string_number"), p.get("fret"), p.get("first_string"), p.get("last_string")) for p in primitives)
    require(actual == expected and len({p["shape_number"] for p in primitives}) == len(primitives), "TAB_DIAGRAM_ACTUAL_PRIMITIVES")


def validate_diagram_geometry(diagram, primitives):
    """Measure source-declared courses/frets from clean actual grid primitives.

    Captured samples retain this clean alignment and separately transport each
    primitive. A diagram has high string 1 on the right; TAB lines have it on
    top. Neither numbering convention is inferred from a fret digit's value.
    """
    validate_diagram_primitives(diagram, primitives)
    def near(a, b):
        return math.isfinite(a) and math.isfinite(b) and abs(a - b) < 1e-7
    def endpoints(primitive):
        geometry = primitive["geometry"]
        points = geometry.get("points", [])
        require(geometry.get("frame") == "CLEAN_PX" and geometry.get("kind") == "polyline"
            and len(points) >= 2, "TAB_DIAGRAM_LINEAR_GEOMETRY")
        a, b = points[0], points[-1]
        require(all(near((p[0]-a[0])*(b[1]-a[1]), (p[1]-a[1])*(b[0]-a[0])) for p in points), "TAB_DIAGRAM_STRAIGHT_PRIMITIVE")
        return a, b
    strings = {p["string_number"]: endpoints(p) for p in primitives if p["role"] == "string"}
    count = len(strings)
    right, top = strings[1][0]
    dx = right - strings[2][0][0]
    dy = (strings[1][1][1] - top) / 5
    require(dx > 0 and dy > 0, "TAB_DIAGRAM_GRID_DIRECTION")
    left = right - (count - 1) * dx
    for number, (a, b) in strings.items():
        require(near(a[0], right-(number-1)*dx) and near(a[0], b[0])
            and near(a[1], top) and near(b[1], top+5*dy), "TAB_DIAGRAM_ACTUAL_STRING_GRID")
    muted = {}
    for primitive in primitives:
        role = primitive["role"]
        if role == "string":
            continue
        if role in {"fret", "barre", "muted"}:
            a, b = endpoints(primitive)
        if role == "fret":
            y = top + (primitive["fret"]-diagram["first_fret"]+1)*dy
            require(near(a[0], left) and near(b[0], right) and near(a[1], y) and near(b[1], y), "TAB_DIAGRAM_ACTUAL_FRET_GRID")
        elif role == "barre":
            y = top + (primitive["fret"]-diagram["first_fret"]+.5)*dy
            require(near(a[0], right-(primitive["last_string"]-1)*dx)
                and near(b[0], right-(primitive["first_string"]-1)*dx)
                and near(a[1], y) and near(b[1], y), "TAB_DIAGRAM_ACTUAL_BARRE_ENDPOINTS")
        elif role == "muted":
            x, y = right-(primitive["string_number"]-1)*dx, top-.8*dy
            require(near(a[0], x-.225*dx) and near(b[0], x+.225*dx)
                and near((a[1]+b[1])/2, y) and near(abs(a[1]-b[1]), .45*dy), "TAB_DIAGRAM_ACTUAL_MUTED_CROSS")
            muted.setdefault(primitive["string_number"], []).append(a[1] < b[1])
        else:
            geometry = primitive["geometry"]
            box = geometry.get("bbox_xyxy", [])
            x = right - (primitive["string_number"]-1)*dx
            y = top-.8*dy if role == "open" else top+(primitive["fret"]-diagram["first_fret"]+.5)*dy
            require(geometry.get("frame") == "CLEAN_PX" and geometry.get("kind") == "conservative_envelope"
                and len(box) == 4 and near((box[0]+box[2])/2, x) and near((box[1]+box[3])/2, y)
                and box[0] < box[2] and box[1] < box[3], "TAB_DIAGRAM_ACTUAL_OPEN_OR_FINGER_POSITION")
    require(all(sorted(slopes) == [False, True] for slopes in muted.values()), "TAB_DIAGRAM_ACTUAL_MUTED_CROSS_PAIR")


def _clean_line_frame(metadata, surface_id):
    lines = {}
    for stroke in metadata["source_strokes"]:
        if stroke["surface_id"] != surface_id:
            continue
        a, b, c, d, e, f = stroke["local_to_clean_px"]
        points = [(a*x + c*y + e, b*x + d*y + f) for x, y in stroke["local_endpoints"]]
        require(abs(points[0][1] - points[1][1]) < 1e-7, "TAB_PORTABLE_NATIVE_LINE_HORIZONTAL")
        lines.setdefault(stroke["line_rank"], []).extend(points)
    require(len(lines) in {4, 6} and set(lines) == set(range(1, len(lines) + 1)), "TAB_PORTABLE_STRING_LINE_COUNT")
    ys = []
    for rank in sorted(lines):
        points = lines[rank]
        require(max(y for _, y in points) - min(y for _, y in points) < 1e-7, "TAB_PORTABLE_NATIVE_LINE_COLLINEAR")
        ys.append(points[0][1])
    spacing = median(b - a for a, b in zip(ys, ys[1:]))
    require(spacing > 0 and max(abs((b-a)-spacing) for a, b in zip(ys, ys[1:])) < 1e-7, "TAB_PORTABLE_STRING_SPACING")
    return lines, (ys[0] + ys[-1]) / 2, spacing


def _paper_diagram_transport(clean, captured, mapping):
    """Keep historical diagram tolerances in the shared typed replay owner."""
    from .primitive_transport import PrimitiveTransport
    PrimitiveTransport(mapping, legacy_paper=True).validate(clean, captured, prefix="TAB_PAPER_DIAGRAM")


def validate_tablature_sample(semantic, visual, alignment, staff, metadata, transform, *, _capture_map=None, engraving=None):
    from .sustain_carriers import validate_links as validate_sustain_links
    from score_data_generator.notation.sustain_carriers import carrier_maps
    sustain = validate_sustain_links(semantic, engraving, visual, alignment)
    sustain_events, sustain_notes = carrier_maps(sustain) if sustain is not None else ({}, {})
    tab, setups, assignments, notes, diagrams = _source(semantic)
    actual, clean = visual.get("tablature"), alignment.get("tablature")
    require(type(actual) is dict and type(clean) is dict and actual.get("policy_id") == tab["policy_id"]
        and actual.get("view_kind") == tab["view_kind"], "TAB_ACTUAL_POLICY")
    require(actual.get("state_display_policy") == ("tab_meter_printed_source_clef_key_preserved_without_symbols"
        if tab["view_kind"] == "tablature" else "standard_written_notation")
        and actual.get("pitch_truth") == "source_tuning_capo_fret_sound_and_written_pitch_preserved", "TAB_ACTUAL_DISPLAY_POLICY")
    require(_geometry_projection(actual, visual["coordinate_space"]) == _geometry_projection(clean, "CLEAN_PX"), "TAB_ACTUAL_ALIGNMENT")
    if transform is None:
        require(actual == clean, "TAB_CLEAN_ACTUAL_ALIGNMENT_GEOMETRY")
    objects = {o["visual_id"]: o for o in visual["objects"]}
    regions = {r["region_id"]: r for r in visual["text_regions"]}
    page_notes = {n for n, (e, _, _) in notes.items() if e["event_id"] in alignment["event_ids"]}
    fret_rows = _index(actual["fret_symbols"], "note_id")
    require(set(fret_rows) == (page_notes if tab["view_kind"] == "tablature" else set()), "TAB_PAGE_FRET_MEMBERSHIP")
    if tab["view_kind"] == "tablature":
        from .tab_beams import validate_breaks
        validate_breaks(semantic, visual, alignment['event_ids'],
                        represented=(sustain or {}).get('represented_relation_ids', ()),
                        captured=transform is not None)
        require(staff.get("staff_line_policy") == "native_tab_gap_segments_latent_collinear_completion"
            and staff.get("tablature_geometry_gate") == {"status": "PASSED", "checked_fret_symbols": len(page_notes)}, "TAB_ACTUAL_STAFF_POLICY")
        require(len(semantic["staves"]) == 1 and semantic["staves"][0]["coordinate_policy"] == "tablature_string_lines"
            and semantic["staves"][0]["line_count"] == len(setups[semantic["staves"][0]["part_id"]]["open_midi"]), "TAB_SOURCE_STAFF_TYPE")
        aligned = _index(staff["notehead_staff_alignment"], "tone_id")
        surfaces = _index(staff["surfaces"], "surface_id")
        require(set(aligned) == page_notes, "TAB_STAFF_FRET_MEMBERSHIP")
        frames = {}
        for identity, row in fret_rows.items():
            assignment = assignments[identity]
            event, note, _ = notes[identity]
            require(all(row.get(k) == assignment[k] for k in _ASSIGNMENT)
                and row.get("course_number") == row.get("line_number_from_top") == assignment["string_number"]
                and row.get("actual_text") == str(assignment["fret"]) and row.get("source_endpoint_validation") == "PASSED", "TAB_ACTUAL_FRET_SOURCE")
            obj, region, joined = objects.get(row["visual_id"]), regions.get(row["region_id"]), aligned[identity]
            carrier=sustain_notes.get(identity)
            member_ids=carrier['note_ids'] if carrier else [identity]
            event_ids=[notes[i][0]['event_id'] for i in member_ids]
            primary=assignments[member_ids[0]]
            require(obj is not None and obj["class_key"] == "tablature_fret" and obj["tone_ids"] == member_ids
                and obj["semantic_event_ids"] == event_ids and obj.get("tablature_assignment") == primary
                and obj.get("source_shape_numbers") == row["source_shape_numbers"], "TAB_ACTUAL_FRET_OBJECT")
            if carrier:
                require(row.get('shared_native_carrier_id')==carrier['carrier_id'] and
                    obj.get('source_assignments')==[assignments[i] for i in member_ids] and
                    region.get('source_note_ids')==member_ids and region.get('source_event_ids')==event_ids,
                    'TAB_SUSTAIN_ALL_SOURCE_ASSIGNMENTS')
            require(region is not None and region["role"] == "tablature_fret" and region["text"] == str(assignment["fret"])
                and region.get("note_id") == member_ids[0] and region.get("event_id") == event_ids[0]
                and region.get("string_number") == assignment["string_number"] and region.get("fret") == assignment["fret"]
                and region["geometry"] == obj["geometry"], "TAB_ACTUAL_FRET_TEXT")
            require(joined["visual_id"] == row["visual_id"] and joined["event_id"] == event["event_id"]
                and joined["semantic_staff_id"] == event["semantic_staff_id"] and joined["display_staff_id"] == event["display_staff_id"]
                and joined["voice_id"] == event["voice_id"] and joined.get("notation_kind") == "tablature_fret", "TAB_STAFF_SOURCE_OWNER")
            point = joined["clean_center_px"] if transform else joined["center_px"]
            coordinate = joined["clean_staff_coordinate"] if transform else joined["staff_coordinate"]
            surface_id = coordinate["staff_surface_id"]
            surface = surfaces.get(surface_id)
            require(surface is not None and surface["display_staff_id"] == event["display_staff_id"]
                and joined["measure_id"] in surface["source_measure_ids"]
                and joined["system_id"] == joined["physical_system_id"] == surface["system_id"], "TAB_PORTABLE_PHYSICAL_STAFF_OWNER")
            if surface_id not in frames:
                frames[surface_id] = _clean_line_frame(metadata, surface_id)
            lines, center, spacing = frames[surface_id]
            require(len(lines) == surface["line_count"]
                and max(min(x for x, _ in points) for points in lines.values()) <= point[0]
                <= min(max(x for x, _ in points) for points in lines.values()), "TAB_PORTABLE_STAFF_DOMAIN")
            expected = len(lines) + 1 - 2 * assignment["string_number"]
            observed = 2 * (center - point[1]) / spacing
            error = abs(expected - observed) / 2
            check = joined["tablature_geometry"]
            harmonic = next((h for h in (semantic.get('instrument_techniques') or {}).get('harmonics',[])
                if h['note_id']==identity),None) if tab['policy_id']=='modern-string-tab-v2' else None
            if harmonic is not None:
                setup = setups[assignment['part_id']]
                base = setup['open_midi'][assignment['string_number']-1]+setup['capo_fret']+assignment['fret']
                require(check.get('fretted_base_midi') == base == harmonic['base_sounding_midi']
                    and check.get('harmonic_control_id') == harmonic['control_id'], 'TAB_PORTABLE_HARMONIC_BASE_OWNER')
            else:
                require('fretted_base_midi' not in check and 'harmonic_control_id' not in check,
                    'TAB_PORTABLE_UNSELECTED_HARMONIC')
            require(check.get("status") == "PASSED" and check.get("string_number") == check.get("course_number")
                == check.get("line_number_from_top") == assignment["string_number"] and check.get("fret") == assignment["fret"]
                and check.get("sounding_midi") == note["sounding_midi"] and check.get("expected_staff_step") == expected
                and check.get("tolerance_staff_spaces") == .15 and error <= .15
                and abs(check["observed_staff_step"] - observed) < 1e-7 and abs(check["error_staff_spaces"] - error) < 1e-7
                and abs(coordinate["continuous_staff_step_above_center"] - observed) < 1e-7
                and abs(coordinate["local_spacing_px"] - spacing) < 1e-7, "TAB_PORTABLE_ACTUAL_STRING_POSITION")
            if transform is None:
                box = obj["geometry"]["bbox_xyxy"]
                require(point == [(box[0]+box[2])/2, (box[1]+box[3])/2], "TAB_PORTABLE_FRET_CENTER")
    actual_diagrams = _index(actual["diagrams"], "diagram_id")
    expected_diagrams = {key for key, d in diagrams.items() if d["event_id"] in alignment["event_ids"]} if tab["view_kind"] == "tablature" else set()
    require(set(actual_diagrams) == expected_diagrams, "TAB_ACTUAL_DIAGRAM_MEMBERSHIP")
    for identity, row in actual_diagrams.items():
        require(all(row.get(k) == diagrams[identity][k] for k in _DIAGRAM)
            and row.get("backend") == "source-chord-grid-svg-v1" and row.get("actual_first_fret_label") == str(row["first_fret"]) + "fr", "TAB_ACTUAL_DIAGRAM_SOURCE")
        validate_diagram_primitives(diagrams[identity], row["primitives"])
        clean_diagram = next(d for d in clean["diagrams"] if d["diagram_id"] == identity)
        validate_diagram_geometry(diagrams[identity], clean_diagram["primitives"])
        if transform is not None and transform["transform"]["kind"] in {"paper_uv_spline_capture_v1", "paper_uv_projected_spline_capture_v2", "paper_uv_deep_residual_spline_v1"}:
            for before, after in zip(clean_diagram["primitives"], row["primitives"], strict=True):
                _paper_diagram_transport(before["geometry"], after["geometry"], transform["transform"])
        obj, region = objects.get(row["visual_id"]), regions.get(row["region_id"])
        require(obj is not None and obj["class_key"] == "tablature_chord_diagram" and obj.get("diagram_id") == identity
            and obj["semantic_event_ids"] == [row["event_id"]] and obj.get("source_shape_numbers") == row["source_shape_numbers"], "TAB_DIAGRAM_OBJECT")
        require(region is not None and region.get("role") == "tablature_diagram_fret" and region.get("diagram_id") == identity
            and region["text"] == row["actual_first_fret_label"], "TAB_DIAGRAM_FIRST_FRET_TEXT")
    from .tablature_techniques import validate_actual_techniques
    from .guitar_instructions import validate_actual as validate_guitar_instructions
    validate_guitar_instructions(semantic,visual,alignment,transform,_capture_map=_capture_map)
    from .guitar_chart import validate_actual as validate_chart
    validate_chart(semantic,visual,alignment,transform,_capture_map=_capture_map)
    validate_actual_techniques(semantic, visual, alignment, transform)
    from .tab_bends import validate_actual_bends
    validate_actual_bends(semantic, visual, alignment, transform, _capture_map=_capture_map)
    return {"semantic": tab, "actual": actual, "staff_alignment": staff["notehead_staff_alignment"] if tab["view_kind"] == "tablature" else [],
        "geometry_scope": "source_pitch_and_actual_string_line_fret_ink_distinct", "performance": "NOT_COMPUTED"}
