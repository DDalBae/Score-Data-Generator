"""Portable source/time checks for explicitly scoped modern TAB techniques."""
from fractions import Fraction
from .contract import require

FIELDS = {"technique_id", "kind", "part_id", "voice_id", "note_ids", "event_ids", "string_number", "frets", "policy_id", "display_policy"}
DISPLAY = "source-native-endpoints-tab-technique-svg-v1"


def validate_source_techniques(semantic):
    tab = semantic["tablature"]
    rows = tab.get("techniques", [])
    require(type(rows) is list and ("techniques" not in tab or 1 <= len(rows) <= 384), "TAB_TECHNIQUE_BUDGET")
    if not rows:
        return rows
    require(all(type(r) is dict and set(r) == FIELDS for r in rows), "TAB_TECHNIQUE_FIELDS")
    require(len({r["technique_id"] for r in rows}) == len(rows), "TAB_TECHNIQUE_UNIQUE_ID")
    notes = {n["note_id"]: (e, n) for e in semantic["events"] for n in e["notes"]}
    assigned = {a["note_id"]: a for a in tab["assignments"]}
    parts = {p["part_id"] for p in semantic["parts"]}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    source_ids = set(notes) | {e["event_id"] for e in semantic["events"]} | {r["relation_id"] for r in semantic["relations"]}
    adjacent_rows=[r for r in rows if r['policy_id']=='same-string-legato-v2']
    if adjacent_rows:
        require(len(adjacent_rows)==len(rows)<=3, 'TAB_ADJACENT_SOURCE_SPAN_CAP')
        occupied=set()
        for r in adjacent_rows:
            require(all(n in notes for n in r['note_ids']), 'TAB_ADJACENT_SOURCE_NOTES')
            bars={notes[n][0]['measure_index'] for n in r['note_ids']}
            require(not occupied & bars, 'TAB_ADJACENT_SOURCE_DISJOINT_BARS')
            occupied.update(bars)
    for row in rows:
        require(type(row["technique_id"]) is str and row["technique_id"] not in source_ids
            and type(row["kind"]) is str and row["kind"] in {"slide", "hammer_on", "pull_off"} and row["policy_id"] in {"same-string-legato-v1","same-string-legato-v2"}
            and row["display_policy"] == DISPLAY and type(row["string_number"]) is int
            and type(row["note_ids"]) is list and len(row["note_ids"]) == 2
            and len(set(row["note_ids"])) == 2 and type(row["event_ids"]) is list and len(row["event_ids"]) == 2
            and type(row["frets"]) is list and len(row["frets"]) == 2
            and all(type(f) is int and f >= 0 for f in row["frets"]), "TAB_TECHNIQUE_DECLARATION")
        require(all(type(identity) is str for identity in row["note_ids"] + row["event_ids"])
            and row["technique_id"] == "tabtech_" + row["event_ids"][0], "TAB_TECHNIQUE_ID_BINDING")
        endpoints = [assigned.get(identity) for identity in row["note_ids"]]
        require(all(a is not None and a["part_id"] == row["part_id"] and a["string_number"] == row["string_number"] for a in endpoints)
            and [a["event_id"] for a in endpoints] == row["event_ids"]
            and [a["fret"] for a in endpoints] == row["frets"], "TAB_TECHNIQUE_SAME_STRING_ENDPOINTS")
        a, b = row["frets"]
        require(a != b and (row["kind"] != "hammer_on" or a < b)
            and (row["kind"] != "pull_off" or a > b)
            and (row["kind"] != "slide" or min(a, b) > 0), "TAB_TECHNIQUE_FRET_DIRECTION")
        if row["part_id"] not in parts:
            require(semantic.get("view_projection") is not None, "TAB_TECHNIQUE_FOREIGN_PART")
            continue
        require(all(identity in notes for identity in row["note_ids"]), "TAB_TECHNIQUE_SOURCE_NOTES")
        ea, eb = [notes[identity][0] for identity in row["note_ids"]]
        adjacent=row['policy_id']=='same-string-legato-v2'
        measures={m['number']:m for m in semantic['measures']}
        time_ok=(eb['measure_index']==ea['measure_index']+1
            and Fraction(**ea['onset'])+Fraction(**ea['duration'])==Fraction(**measures[ea['measure_index']]['duration'])
            and Fraction(**eb['onset'])==0) if adjacent else (ea['measure_index']==eb['measure_index']
            and Fraction(**ea['onset'])+Fraction(**ea['duration'])==Fraction(**eb['onset']))
        require(ea["voice_id"] == eb["voice_id"] == row["voice_id"]
            and ea["semantic_staff_id"] == eb["semantic_staff_id"]
            and staves[ea["semantic_staff_id"]]["part_id"] == row["part_id"]
            and len(ea["notes"]) == len(eb["notes"]) == 1
            and time_ok,
            "TAB_TECHNIQUE_ADJACENT_MONOPHONIC_TIME")
        if adjacent:
            require(not any(r['kind']=='tie' and any(n in r.get('note_ids',[])[1:] for n in row['note_ids']) for r in semantic['relations']), 'TAB_ADJACENT_FRESH_ATTACKS')
            require(not any(e['voice_id']==ea['voice_id'] and e['event_id'] not in row['event_ids'] and
                (ea['measure_index'],Fraction(**ea['onset'])) <= (e['measure_index'],Fraction(**e['onset'])) <= (eb['measure_index'],Fraction(**eb['onset']))
                for e in semantic['events']), 'TAB_ADJACENT_NO_INTERVENING_ATTACK_OR_REST')
    return rows


def validate_actual_techniques(semantic, visual, alignment, transform):
    source = {r["technique_id"]: r for r in validate_source_techniques(semantic)}
    actual = visual["tablature"].get("techniques", [])
    clean = alignment["tablature"].get("techniques", [])
    expected = {k for k, r in source.items() if r["event_ids"][0] in alignment["event_ids"]}
    require(type(actual) is list and type(clean) is list and len(actual) == len(clean) == len(expected)
        and {r.get("technique_id") for r in actual} == {r.get("technique_id") for r in clean} == expected,
        "TAB_TECHNIQUE_ACTUAL_PAGE_MEMBERSHIP")
    if not source:
        return
    objects = {o["visual_id"]: o for o in visual["objects"]}
    regions = {r["region_id"]: r for r in visual["text_regions"]}
    clean_objects = {o["visual_id"]: o for o in alignment["links"]}
    for row in actual:
        identity = row["technique_id"]
        declared = source[identity]
        before = next(r for r in clean if r["technique_id"] == identity)
        label = {"slide": "sl.", "hammer_on": "H", "pull_off": "P"}[declared["kind"]]
        require(all(row.get(k) == declared[k] for k in FIELDS)
            and row.get("source_endpoint_validation") == "PASSED"
            and row.get("geometry_policy") == "native_note_x_staff_outside_lane_v1"
            and row.get("actual_label") == label and all(e in alignment["event_ids"] for e in row["event_ids"]),
            "TAB_TECHNIQUE_ACTUAL_SOURCE_POLICY")
        obj, region, link = objects.get(row["visual_id"]), regions.get(row["region_id"]), clean_objects.get(row["visual_id"])
        require(obj is not None and obj.get("class_key") == "tablature_" + declared["kind"]
            and obj.get("technique_id") == identity and obj.get("source_svg_id") == identity
            and obj.get("semantic_event_ids") == declared["event_ids"] and obj.get("tone_ids") == declared["note_ids"]
            and obj.get("relation_ids") == [] and obj.get("source_shape_numbers") == row["source_shape_numbers"]
            and link is not None and link.get("technique_id") == identity and link.get("event_ids") == declared["event_ids"]
            and link.get("note_ids") == declared["note_ids"] and link.get("relation_ids") == [], "TAB_TECHNIQUE_ACTUAL_OBJECT_LINK")
        require(region is not None and region.get("role") == "tablature_technique" and region.get("text") == label
            and region.get("technique_id") == identity and region.get("source_svg_id") == identity
            and region.get("note_ids") == declared["note_ids"] and region.get("event_ids") == declared["event_ids"]
            and set(region["source_shape_numbers"]) < set(row["source_shape_numbers"]), "TAB_TECHNIQUE_LABEL_BINDING")
        anchors, connector = before["native_anchor_geometry"], before["connector_geometry"]
        require(anchors.get("kind") == connector.get("kind") == "polyline"
            and anchors.get("frame") == connector.get("frame") == "CLEAN_PX"
            and len(anchors.get("points", [])) == 2 and len(connector.get("points", [])) >= 2, "TAB_TECHNIQUE_CLEAN_GEOMETRY")
        a, b = anchors["points"]
        points = connector["points"]
        require(a[0] < points[0][0] < points[-1][0] < b[0]
            and all(points[i][0] <= points[i+1][0] for i in range(len(points)-1)), "TAB_TECHNIQUE_CONNECTOR_HORIZONTAL_ENDPOINTS")
        if declared["kind"] == "slide":
            require((points[-1][1]-points[0][1])*(declared["frets"][1]-declared["frets"][0]) < 0,
                "TAB_TECHNIQUE_SLIDE_PRINTED_DIRECTION")
        else:
            require(abs(points[0][1]-points[-1][1]) < 1e-7 and min(p[1] for p in points) < points[0][1],
                "TAB_TECHNIQUE_LEGATO_PRINTED_ARCH")
        if transform is None:
            for point, note in zip(anchors["points"], declared["note_ids"]):
                carriers = [o for o in visual["objects"] if o.get("tone_ids") == [note]
                    and (o["class_key"].startswith("notehead_") or o["class_key"] == "tablature_fret")]
                require(len(carriers) == 1, "TAB_TECHNIQUE_NATIVE_NOTE_CARRIER")
                box = carriers[0]["geometry"]["bbox_xyxy"]
                require(box[0]-1 <= point[0] <= box[2]+1, "TAB_TECHNIQUE_NATIVE_ANCHOR_POSITION")
        elif transform["transform"]["kind"] in {"paper_uv_spline_capture_v1", "paper_uv_projected_spline_capture_v2", "paper_uv_deep_residual_spline_v1"}:
            from .tablature_graph import _paper_diagram_transport
            for key in ("connector_geometry", "native_anchor_geometry"):
                _paper_diagram_transport(before[key], row[key], transform["transform"])
        else:
            from .primitive_transport import PrimitiveTransport
            replay=PrimitiveTransport(transform['transform'])
            for key in ('connector_geometry','native_anchor_geometry'):
                replay.validate(before[key],row[key],prefix='TAB_TECHNIQUE_TRANSPORT')
