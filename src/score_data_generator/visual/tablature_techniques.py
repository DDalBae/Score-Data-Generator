"""Actual qualified connector, label and endpoint ownership in either view."""
from score_data_generator.geometry.affine import numbers
from score_data_generator.geometry.frames import PageFrames
from .geometry import geometry_for_shape, envelope_for_shapes
from .semantic_join import source_id
from .ontology import ontology_id
from .ownership import projected_staff_fields


def add_tab_techniques(index, graph, owner, regions, objects, links):
    source = {t["technique_id"]: t for t in (graph.get("tablature") or {}).get("techniques", ())}
    if not source:
        return []
    events = {e["event_id"]: e for e in graph["events"]}
    rows = []
    for node in index.elements:
        if node.get("class") != "tab-technique" or index.hidden[node]:
            continue
        identity = source_id(node)
        row = source.get(identity)
        if row is None or node.get("data-note-ids") != " ".join(row["note_ids"]) or node.get("data-kind") != row["kind"]:
            raise ValueError("TAB_TECHNIQUE_ACTUAL_SOURCE")
        if node.get("data-backend") != row["display_policy"] or node.get("data-geometry-policy") != "native_note_x_staff_outside_lane_v1":
            raise ValueError("TAB_TECHNIQUE_ACTUAL_POLICY")
        shapes = [s for s in index.descendant_shapes(node) if s.visible]
        connectors = [s for s in shapes if s.element.get("data-tab-technique-role") == "connector"]
        labels = [r for r in regions if r["role"] == "tablature_technique" and r.get("source_svg_id") == identity]
        expected = {"slide": "sl.", "hammer_on": "H", "pull_off": "P"}[row["kind"]]
        if len(connectors) != 1 or len(labels) != 1 or labels[0]["text"] != expected:
            raise ValueError("TAB_TECHNIQUE_ACTUAL_CONNECTOR_LABEL")
        anchor = numbers(node.get("data-native-anchors", ""))
        if len(anchor) != 4:
            raise ValueError("TAB_TECHNIQUE_NATIVE_ANCHORS")
        matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
        points = [list(matrix.apply(*anchor[:2])), list(matrix.apply(*anchor[2:]))]
        event = events[row["event_ids"][0]]
        ownership = owner(node)
        ownership.update({k: event[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        ownership.update(projected_staff_fields(graph, event["display_staff_id"]))
        visual_id = f"{ownership['page_id']}.visual_tab_technique_{index.node_numbers[node]:05d}"
        geometry = envelope_for_shapes(index, shapes)
        obj = {"visual_id": visual_id, "ontology_id": ontology_id("tablature_" + row["kind"]),
            "class_key": "tablature_" + row["kind"], "source_svg_id": identity,
            "source_shape_number": shapes[0].shape_number, "source_shape_numbers": [s.shape_number for s in shapes],
            "geometry": geometry, "visibility": "VISIBLE", "semantic_event_ids": row["event_ids"],
            "tone_ids": row["note_ids"], "relation_ids": [], "state_id": None,
            "notation_role": "tablature_technique", "technique_id": identity, **ownership}
        objects.append(obj)
        links.append({"visual_id": visual_id, "event_ids": row["event_ids"], "note_ids": row["note_ids"],
            "source_svg_id": identity, "relation_ids": [], "state_id": None, "technique_id": identity,
            "ownership_validation": "PASSED", **ownership})
        labels[0].update(technique_id=identity, event_ids=row["event_ids"], note_ids=row["note_ids"], part_id=row["part_id"],
            **{k: ownership[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        rows.append({**row, "visual_id": visual_id, "region_id": labels[0]["region_id"],
            "source_shape_numbers": obj["source_shape_numbers"], "actual_label": expected,
            "geometry_policy": node.get("data-geometry-policy"), "source_endpoint_validation": "PASSED",
            "connector_geometry": geometry_for_shape(index, connectors[0]),
            "native_anchor_geometry": {"kind": "polyline", "frame": "CLEAN_PX", "points": points,
                "bbox_xyxy": [min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)]}})
    return rows
