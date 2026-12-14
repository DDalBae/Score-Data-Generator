"""Bind actual printed bend paths, arrow tips and outlined amount text."""
from score_data_generator.geometry.affine import numbers
from score_data_generator.geometry.frames import PageFrames
from .geometry import geometry_for_shape, envelope_for_shapes
from .semantic_join import source_id
from .ontology import ontology_id
from .ownership import projected_staff_fields


def add_tab_bends(index, graph, owner, regions, objects, links):
    source = {b["bend_id"]: b for b in (graph.get("tablature") or {}).get("bends", ())}
    if not source:
        return []
    events = {e["event_id"]: e for e in graph["events"]}
    rows = []
    for node in index.elements:
        if node.get("class") != "tab-bend" or index.hidden[node]:
            continue
        identity = source_id(node); row = source.get(identity)
        if (row is None or node.get("data-note-id") != row["note_id"] or node.get("data-kind") != row["kind"]
                or node.get("data-backend") != row["display_policy"]
                or node.get("data-geometry-policy") != "native-note-measure-bend-lane-v1"):
            raise ValueError("TAB_BEND_ACTUAL_SOURCE_POLICY")
        shapes = [s for s in index.descendant_shapes(node) if s.visible]
        primitives = [s for s in shapes if s.element.get("data-bend-role")]
        expected_roles = {"contour", "prebend_arrow" if row["kind"]=="prebend_release" else "rise_arrow"} | ({"release_arrow"} if row["kind"].endswith("release") else set())
        if len(primitives) != len(expected_roles) or {s.element.get("data-bend-role") for s in primitives} != expected_roles:
            raise ValueError("TAB_BEND_ACTUAL_PRIMITIVES")
        label = ("pre " if row["kind"]=="prebend_release" else "") + ("1/2" if row["amount_semitones"] == 1 else "full")
        labels = [r for r in regions if r["role"] == "tablature_bend" and r.get("source_svg_id") == identity]
        if len(labels) != 1 or labels[0]["text"] != label:
            raise ValueError("TAB_BEND_ACTUAL_AMOUNT")
        anchor = numbers(node.get("data-native-anchor", ""))
        if len(anchor) != 2:
            raise ValueError("TAB_BEND_NATIVE_ANCHOR")
        matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
        point = list(matrix.apply(*anchor))
        event = events[row["event_id"]]
        ownership = owner(node)
        ownership.update({k: event[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        ownership.update(projected_staff_fields(graph, event["display_staff_id"]))
        visual_id = f"{ownership['page_id']}.visual_tab_bend_{index.node_numbers[node]:05d}"
        obj = {"visual_id":visual_id, "ontology_id":ontology_id("tablature_"+row["kind"]),
            "class_key":"tablature_"+row["kind"], "source_svg_id":identity,
            "source_shape_number":shapes[0].shape_number, "source_shape_numbers":[s.shape_number for s in shapes],
            "geometry":envelope_for_shapes(index, shapes), "visibility":"VISIBLE",
            "semantic_event_ids":row.get("event_ids", [row["event_id"]]), "tone_ids":row.get("note_ids", [row["note_id"]]), "relation_ids":[], "state_id":None,
            "notation_role":"tablature_bend", "bend_id":identity, **ownership}
        objects.append(obj)
        links.append({"visual_id":visual_id, "event_ids":row.get("event_ids", [row["event_id"]]), "note_ids":row.get("note_ids", [row["note_id"]]),
            "source_svg_id":identity, "relation_ids":[], "state_id":None, "bend_id":identity,
            "ownership_validation":"PASSED", **ownership})
        labels[0].update(bend_id=identity, event_ids=row.get("event_ids", [row["event_id"]]), note_ids=row.get("note_ids", [row["note_id"]]), part_id=row["part_id"],
            **{k:ownership[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        rows.append({**row, "visual_id":visual_id, "region_id":labels[0]["region_id"],
            "actual_label":label, "source_shape_numbers":obj["source_shape_numbers"],
            "geometry_policy":"native-note-measure-bend-lane-v1", "source_endpoint_validation":"PASSED",
            "primitives":[{"role":s.element.get("data-bend-role"), "shape_number":s.shape_number,
                "geometry":geometry_for_shape(index, s)} for s in primitives],
            "native_anchor_geometry":{"kind":"point", "frame":"CLEAN_PX", "points":[point],
                "bbox_xyxy":[point[0],point[1],point[0],point[1]]}})
    return rows
