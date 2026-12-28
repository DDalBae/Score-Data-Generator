"""Check secondary TAB breaks against the score, MEI and actual page geometry."""
from math import isfinite

from score_data_generator.geometry.beam_sections import beam_levels_at

from .contract import require


_XML_ID = "{http://www.w3.org/XML/1998/namespace}id"


def _printed_beams(source, represented):
    hidden = set(represented)
    return {r["relation_id"]: r for r in source["relations"]
            if r["kind"] == "beam" and r.get("breaks") and r["relation_id"] not in hidden}


def validate_mei_breaks(source, root, represented):
    beams = _printed_beams(source, represented)
    expected = {b["after_event_id"] + "_tab_group": str(b["remaining_levels"])
                for row in beams.values() for b in row["breaks"]}
    actual, found = {}, set()
    for node in root.iter():
        key = node.get(_XML_ID)
        if "breaksec" in node.attrib:
            require(key in expected and key not in actual, "TAB_MEI_BEAM_BREAK_OWNER")
            actual[key] = node.get("breaksec")
        if key in beams:
            members = [(n.get(_XML_ID), n.get("corresp")) for n in node.iter()
                       if n.tag.rsplit("}", 1)[-1] == "tabGrp"]
            require(key not in found and node.tag.rsplit("}", 1)[-1] == "beam"
                    and members == [(i + "_tab_group", "#" + i) for i in beams[key]["event_ids"]],
                    "TAB_MEI_BEAM_BINDING")
            found.add(key)
    require(found == beams.keys() and actual == expected, "TAB_MEI_BEAM_BREAKS")


def _check_sections(beam, fragment, objects):
    centers, polygons = {}, {}
    for obj in objects:
        geometry = obj["geometry"]
        points = geometry.get("points")
        require(geometry.get("frame") == "CLEAN_PX" and points
                and all(len(p) == 2 and all(isfinite(x) for x in p) for p in points), "TAB_BEAM_FRAME")
        if obj["class_key"] == "stem":
            owners = obj["semantic_event_ids"]
            require(geometry["kind"] == "polyline" and len(points) >= 2 and len(owners) == 1
                    and owners[0] not in centers, "TAB_BEAM_STEM_OWNER")
            centers[owners[0]] = sum(p[0] for p in points) / len(points)
        else:
            shape = obj["source_shape_number"]
            require(geometry["kind"] == "polygon" and len(points) >= 3 and shape not in polygons
                    and obj["source_svg_id"] == beam["relation_id"], "TAB_BEAM_POLYGON_OWNER")
            polygons[shape] = points
    ids = beam["event_ids"]
    shapes = fragment["shape_numbers"]
    require(len(polygons) == len(shapes) and polygons.keys() == set(shapes)
            and centers.keys() == set(ids) and all(centers[a] < centers[b] for a,b in zip(ids, ids[1:])),
            "TAB_BEAM_PRIMITIVES")
    require([beam_levels_at(polygons.values(), centers[k]) for k in ids] == beam["beam_levels"],
            "TAB_BEAM_STEM_LEVELS")
    for split in beam["breaks"]:
        left = split["after_event_id"]
        right = ids[ids.index(left) + 1]
        midpoint = (centers[left] + centers[right]) / 2
        require(beam_levels_at(polygons.values(), midpoint) == split["remaining_levels"],
                "TAB_BEAM_SPLIT_GEOMETRY")


def validate_breaks(source, visual, events, *, represented, captured):
    page = set(events)
    relevant = {i: b for i, b in _printed_beams(source, represented).items()
                if not page.isdisjoint(b["event_ids"])}
    if not relevant:
        return
    shapes = {i: [] for i in relevant}
    # Captured points need not lie on vertical lines. The parent page is
    # measured directly, and the capture reader proves its object transport.
    if not captured:
        for obj in visual["objects"]:
            if obj["class_key"] in {"stem", "beam"}:
                for identity in obj["relation_ids"]:
                    if identity in shapes:
                        shapes[identity].append(obj)
    found = set()
    for row in visual["relations"]:
        identity = row["relation_id"]
        if identity not in relevant:
            continue
        beam = relevant[identity]
        ids, levels = beam["event_ids"], beam["beam_levels"]
        require(identity not in found and page.issuperset(ids) and row["kind"] == "beam"
                and row["event_ids"] == ids and row["beam_levels"] == levels
                and row["beam_breaks"] == beam["breaks"] and len(row["fragments"]) == 1,
                "TAB_BEAM_PAGE_OWNER")
        found.add(identity)
        fragment, = row["fragments"]
        require(fragment["beam_level_measurements"] == [
                    {"event_id": i, "observed_levels": l} for i, l in zip(ids, levels, strict=True)]
                and fragment["beam_break_measurements"] == [
                    dict(b, observed_remaining_levels=b["remaining_levels"]) for b in beam["breaks"]],
                "TAB_BEAM_MEASUREMENTS")
        if not captured:
            _check_sections(beam, fragment, shapes[identity])
    require(found == relevant.keys(), "TAB_BEAM_MISSING")
