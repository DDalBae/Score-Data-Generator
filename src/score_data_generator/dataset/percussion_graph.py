"""Independent exact-time/kit/sticking joins for the opt-in metered drum policy."""
from fractions import Fraction
from .contract import require
from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID, kit_mapping

def validate_grace_source(source):
    """Exact declaration/kit/anchor checks independent of typed producer classes."""
    plan=source.get("percussion_grace_plan");groups=source.get("grace_groups",[])
    if plan is None:
        require(not groups,"UNPITCHED_GRACE_WITHOUT_SELECTION")
        return
    from score_data_generator.notation.percussion_grace import anchors
    try:expected=anchors(plan,source["events"])
    except (ValueError,KeyError,TypeError) as exc:raise ValueError("DATASET_UNPITCHED_GRACE_PLAN") from exc
    require(source.get("sound_kind")=="unpitched" and len(groups)==len(expected),"UNPITCHED_GRACE_COUNT")
    kit=kit_mapping(source["kit_map_id"])["snare"]
    for group,(occurrence,anchor) in zip(groups,expected):
        require(set(group)=={"group_id","anchor_event_id","notes","placement","slashed","performance_policy","sound_kind"}
            and group["sound_kind"]=="unpitched" and group["group_id"]=="grace_"+anchor["event_id"]
            and group["anchor_event_id"]==anchor["event_id"] and group["placement"]=="before"
            and group["slashed"] is True and group["performance_policy"]=="NOT_COMPUTED_PERFORMANCE"
            and len(group["notes"])==(1 if occurrence["kind"]=="flam" else 2),"UNPITCHED_GRACE_OWNER_STYLE")
        for order,note in enumerate(group["notes"],1):
            require(set(note)=={"note_id","instrument_id","display_staff_step","notehead_kind","technique","playback_midi_key","sound_kind","notated_duration"}
                and note["note_id"]==group["group_id"]+"_"+str(order) and note["sound_kind"]=="unpitched"
                and note["instrument_id"]=="snare" and tuple(note[k] for k in ("display_staff_step","notehead_kind","technique","playback_midi_key"))==kit
                and note["notated_duration"]=={"base":16,"dots":0,"tuplet_ratio":None},"UNPITCHED_GRACE_NOTE_LOCATOR")


def _fraction(value):
    require(type(value) is dict and set(value) == {"numerator", "denominator"}
            and all(type(n) is int for n in value.values()) and value["denominator"] > 0,
            "PERCUSSION_RATIONAL_TIME")
    result = Fraction(value["numerator"], value["denominator"])
    require((result.numerator, result.denominator) == (value["numerator"], value["denominator"]),
            "PERCUSSION_CANONICAL_RATIONAL_TIME")
    return result


def validate_beam_marks(visual):
    """Independently read actual clean primitives, before any capture warp."""
    if visual['coordinate_space'] != 'CLEAN_PX':
        return
    from score_data_generator.geometry.beam_marks import intersects
    beams = [o['geometry'] for o in visual['objects'] if o['class_key'] == 'beam']
    for obj in visual['objects']:
        if obj['class_key'] in ('articulation_accent_above', 'articulation_accent_below',
                                'percussion_closed', 'percussion_open'):
            require(not any(intersects(obj['geometry']['bbox_xyxy'], beam) for beam in beams),
                    'PERCUSSION_MARK_BEAM_OVERLAP')


def validate_metered_percussion(semantic, visual, alignment):
    if semantic.get("kit_map_id") != METERED_KIT_MAP_ID:
        return
    validate_grace_source(semantic)
    validate_grace_links(semantic, visual, alignment)
    from score_data_generator.notation.percussion_techniques import validate_source, expected_hit_map
    validate_source(semantic)
    technique_hits=expected_hit_map(semantic)
    from .percussion_techniques import validate_links
    validate_links(semantic,visual,alignment)
    require(semantic.get("sound_kind") == "unpitched", "PERCUSSION_SOURCE_SOUND_TYPE")
    kit = kit_mapping(METERED_KIT_MAP_ID)
    events = {event["event_id"]: event for event in semantic["events"]}
    measures = {measure["number"]: measure for measure in semantic["measures"]}
    voices = {voice["voice_id"]: voice for voice in semantic["voices"]}
    for state in semantic["state_timeline"]:
        require((state["meter_count"], state["meter_unit"]) in {(3, 4), (4, 4), (6, 8)}
            and sum(state["beat_groups"]) == state["meter_count"] and state["clef_shape"] == "perc"
            and state["key_fifths"] == state["transposition_semitones"] == state["transposition_diatonic"] == 0,
            "PERCUSSION_METER_STATE")
    for measure in measures.values():
        for voice in voices.values():
            cursor = Fraction()
            rows = sorted((e for e in events.values() if e["measure_index"] == measure["number"]
                           and e["voice_id"] == voice["voice_id"]), key=lambda e: _fraction(e["onset"]))
            for event in rows:
                require(_fraction(event["onset"]) == cursor, "PERCUSSION_VOICE_TIME_COVERAGE")
                duration = _fraction(event["duration"])
                notated = event["notated_duration"]
                expected = Fraction(1, notated["base"]) * sum((Fraction(1, 2**i) for i in range(notated["dots"] + 1)), Fraction())
                require(notated["tuplet_ratio"] is None and duration == expected, "PERCUSSION_EVENT_DURATION")
                cursor += duration  # Once per simultaneous event, never once per hit.
                require(len({n["instrument_id"] for n in event["notes"]}) == len(event["notes"]), "PERCUSSION_DUPLICATE_SIMULTANEOUS_HIT")
                for note in event["notes"]:
                    require(note["instrument_id"] in kit and note["sound_kind"] == "unpitched"
                        and "written_pitch" not in note and "sounding_midi" not in note, "PERCUSSION_KIT_IDENTITY")
                    expected_hit = technique_hits.get(note['note_id'],kit[note["instrument_id"]])
                    require(tuple(note[key] for key in ("display_staff_step", "notehead_kind", "technique")) == expected_hit[:3]
                        and note["playback_midi_key"] in {None, expected_hit[3]}, "PERCUSSION_KIT_MAPPING")
            require(cursor == _fraction(measure["duration"]), "PERCUSSION_MEASURE_DURATION")
    controls = {c["control_id"]: c for c in semantic.get("notation_controls", ()) if c["kind"] == "sticking"}
    actual = {r["relation_id"]: r for r in visual["relations"] if r["kind"] == "sticking"}
    aligned = {r["relation_id"]: r for r in alignment["relations"] if r["kind"] == "sticking"}
    expected_ids = {i for i, c in controls.items() if set(c["event_ids"]) & set(alignment["event_ids"])}
    require(set(actual) == set(aligned) == expected_ids, "STICKING_ACTUAL_MEMBERSHIP")
    regions = {r.get("notation_control_id"): r for r in visual.get("text_regions", ()) if r["role"] == "percussion_sticking"}
    require(set(regions) == expected_ids, "STICKING_TEXT_MEMBERSHIP")
    for identity, control in controls.items():
        require(control["value"] in {"R", "L"} and len(control["event_ids"]) == 1
            and not control["note_ids"] and control["event_ids"][0] in events, "STICKING_SOURCE_FIELDS")
        event = events[control["event_ids"][0]]
        require(event["notes"] and event["voice_id"] == control["voice_id"]
            and event["semantic_staff_id"] == control["staff_id"], "STICKING_SOURCE_OWNER")
        if identity not in actual:
            continue
        for target in (actual[identity], aligned[identity]):
            require(all(target[key] == control[key] for key in ("kind", "value", "event_ids", "note_ids", "placement", "voice_id"))
                and target["semantic_staff_id"] == control["staff_id"] and target["fragments"], "STICKING_SOURCE_ACTUAL_FIELDS")
        region = regions[identity]
        require(region["text"] == control["value"] and region["event_id"] == event["event_id"]
            and region["voice_id"] == control["voice_id"] and region["source_svg_id"] == identity,
            "STICKING_TEXT_OWNER")


def validate_grace_links(source, visual, alignment):
    """Bind ordered nonmetrical leaves to their declared principal, independently."""
    events = {e["event_id"]: e for e in source["events"]}
    measures = {m["number"]: m["measure_id"] for m in source["measures"]}
    expected = {g["group_id"]: g for g in source.get("grace_groups", [])
        if g["anchor_event_id"] in alignment["event_ids"]}
    for graph in (visual, alignment):
        rows = [r for r in graph["relations"] if r["kind"] == "grace_group"]
        require(len(rows) == len(expected) and {r["relation_id"] for r in rows} == set(expected),
            "UNPITCHED_GRACE_ACTUAL_MEMBERSHIP")
        for row in rows:
            group = expected[row["relation_id"]]
            anchor = events[group["anchor_event_id"]]
            require(row["event_ids"] == [anchor["event_id"]]
                and row["start_event_id"] == row["end_event_id"] == anchor["event_id"]
                and row["note_ids"] == [n["note_id"] for n in group["notes"]]
                and row["value"] == "slashed"
                and row["performance_policy"] == group["performance_policy"],
                "UNPITCHED_GRACE_ACTUAL_ANCHOR_ORDER")
            require(len(row["fragments"]) == 1, "UNPITCHED_GRACE_FRAGMENT_COUNT")
            fragment = row["fragments"][0]
            require(fragment["source_svg_id"] == group["group_id"]
                and fragment["display_staff_id"] == anchor["display_staff_id"]
                and fragment["measure_id"] == measures[anchor["measure_index"]]
                and fragment["page_id"] == visual["page_id"], "UNPITCHED_GRACE_FRAGMENT_OWNER")


def validate_grace_staff(source, staff):
    """Grace has an anchor but no metrical simultaneous-hit membership."""
    if source.get("percussion_grace_plan") is None:
        return
    events = {e["event_id"]: e for e in source["events"]}
    owners = {n["note_id"]: (g, order) for g in source["grace_groups"]
        for order, n in enumerate(g["notes"])}
    page_measures = {m for s in staff["surfaces"] for m in s["source_measure_ids"]}
    measures = {m["number"]: m["measure_id"] for m in source["measures"]}
    expected = {n for n, (g, _) in owners.items()
        if measures[events[g["anchor_event_id"]]["measure_index"]] in page_measures}
    seen = set()
    for row in staff["notehead_staff_alignment"]:
        identity = row["tone_id"]
        if identity not in owners:
            require(row.get("grace_group_id") is None and row.get("grace_order") is None,
                "UNPITCHED_GRACE_STAFF_UNDECLARED")
            continue
        group, order = owners[identity]
        anchor = events[group["anchor_event_id"]]
        require(identity not in seen and row["note_id"] == identity
            and row.get("grace_group_id") == group["group_id"] and row.get("grace_order") == order
            and row["event_id"] == row["source_event_id"] == anchor["event_id"]
            and all(row[k] == anchor[k] for k in ("voice_id", "semantic_staff_id", "display_staff_id"))
            and row["simultaneous_hit_group_id"] is None, "UNPITCHED_GRACE_STAFF_OWNER_ORDER")
        measure = measures[anchor["measure_index"]]
        surfaces = [s for s in staff["surfaces"] if measure in s["source_measure_ids"]
            and s["display_staff_id"] == anchor["display_staff_id"]]
        require(len(surfaces) == 1, "UNPITCHED_GRACE_STAFF_SURFACE")
        surface = surfaces[0]
        coordinate = row['staff_coordinate']
        if staff.get('coordinate_space') == 'DEGRADED_RASTER_PIXEL':
            require(coordinate.get('status') == 'INVERSE_PULLBACK_TO_CLEAN_STAFF_FRAME'
                and type(row.get('clean_staff_coordinate')) is dict
                and coordinate.get('coordinate') == row['clean_staff_coordinate'],
                'UNPITCHED_GRACE_STAFF_PULLBACK')
            coordinate = row['clean_staff_coordinate']
        require(row["measure_id"] == measure and row["page_id"] == staff["page_id"] == surface["page_id"]
            and row["system_id"] == row["physical_system_id"] == surface["system_id"]
            and coordinate.get("staff_surface_id") == surface["surface_id"],
            "UNPITCHED_GRACE_PHYSICAL_ANCHOR")
        seen.add(identity)
    require(seen == expected, "UNPITCHED_GRACE_STAFF_MEMBERSHIP")
