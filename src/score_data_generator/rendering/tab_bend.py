"""Source-owned bend adapter, measured from native note and staff carriers.

This is not native Verovio bend support. The final SVG paths are the actual
printed primitives and are subsequently outlined, measured and qualified.
"""
from xml.etree import ElementTree as ET
from fractions import Fraction
import re
from score_data_generator.core.tab_bends import DISPLAY
from score_data_generator.geometry.affine import parse_transform

SVG = "{http://www.w3.org/2000/svg}"
GEOMETRY = "native-note-measure-bend-lane-v1"


def add_tab_bends(root, score):
    tab = getattr(getattr(score, "musical", None), "tablature", None)
    if tab is None or not tab.bends:
        return
    parents = {child: node for node in root.iter() for child in node}
    def ancestor(node, cls):
        while node is not None:
            if cls in node.get("class", "").split():
                return node
            node = parents.get(node)
    nodes = {n.get("data-id"): n for n in root.iter() if n.get("class") == "note"}
    parts = {p.part_id for p in score.parts}
    events = {e.event_id: e for e in score.events}
    for bend in tab.bends:
        if bend.part_id not in parts or bend.note_id not in nodes:
            continue
        node = nodes[bend.note_id]
        staff, measure = ancestor(node, "staff"), ancestor(node, "measure")
        if staff is None or measure is None:
            raise ValueError("TAB_BEND_NATIVE_STAFF_MEASURE")
        def anchor(note):
            if tab.view_kind == "tablature":
                texts = list(note.iter(SVG+"text"))
                if len(texts) != 1:
                    raise ValueError("TAB_BEND_NATIVE_FRET")
                return float(texts[0].get("x")), float(texts[0].get("y"))
            heads = [u for g in note.iter() if g.get("class") == "notehead" for u in g.iter(SVG+"use")]
            if len(heads) != 1:
                raise ValueError("TAB_BEND_NATIVE_NOTEHEAD")
            return parse_transform(heads[0].get("transform")).apply(0, 0)
        a = anchor(node)
        lines = [re.fullmatch(r"M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)", n.get("d", ""))
            for n in staff if n.tag == SVG+"path"]
        lines = [m for m in lines if m and m[2] == m[4]]
        ys = sorted({float(m[2]) for m in lines})
        if len(ys) < 4:
            raise ValueError("TAB_BEND_NATIVE_STAFF_LINES")
        spacing = ys[1]-ys[0]
        right = max(float(m[3]) for m in lines)
        event = events[bend.event_id]
        last_event = events[bend.event_ids[-1]] if bend.event_ids else event
        duration = bend.knots[-1].time
        later = []
        for other in score.events:
            if (other.voice_id == event.voice_id and other.measure_index == event.measure_index
                    and other.onset >= last_event.onset+last_event.duration and other.notes):
                candidate = nodes.get(other.notes[0].note_id)
                if candidate is not None and ancestor(candidate, "staff") is staff:
                    later.append(anchor(candidate)[0])
        end = min(later, default=right)
        x0, x1 = a[0]+.35*spacing, end-.6*spacing
        if x1-x0 < 1.8*spacing:
            raise ValueError("TAB_BEND_NATIVE_LANE_SPACE")
        # A below-staff lane is separate from the native above-staff slur lane.
        baseline = max(ys[-1], a[1])+4*spacing
        rise = 1.35*spacing
        points = [(x0+(x1-x0)*float(k.time/duration), baseline-rise*k.offset_semitones/bend.amount_semitones)
            for k in bend.knots]
        group = ET.SubElement(measure, SVG+"g", {"class": "tab-bend", "data-id": bend.bend_id,
            "data-note-id": bend.note_id, "data-kind": bend.kind, "data-backend": bend.display_policy,
            "data-geometry-policy": GEOMETRY, "data-native-anchor": f"{a[0]:.12g} {a[1]:.12g}",
            "stroke": "black", "fill": "none"})
        path = " ".join(("M" if i == 0 else "L")+f"{x:.12g} {y:.12g}" for i,(x,y) in enumerate(points))
        ET.SubElement(group, SVG+"path", {"d":path, "stroke-width":"16", "data-bend-role":"contour"})
        for role, point, direction in [("prebend_arrow" if bend.kind=="prebend_release" else "rise_arrow", points[0] if bend.kind=="prebend_release" else points[1], -1), *(
                [("release_arrow", points[-1], 1)] if bend.kind.endswith("release") else [])]:
            x, y = point
            arrow = ((x,y), (x-.20*spacing,y-direction*.36*spacing), (x+.20*spacing,y-direction*.36*spacing))
            ET.SubElement(group, SVG+"polygon", {"points":" ".join(f"{xx:.12g},{yy:.12g}" for xx,yy in arrow),
                "fill":"black", "stroke":"none", "data-bend-role":role})
        label = ET.SubElement(group, SVG+"text", {"x":f"{points[1][0]:.12g}", "y":f"{baseline-rise-.45*spacing:.12g}",
            "font-size":"180px", "font-family":"Liberation", "font-style":"normal",
            "text-anchor":"middle", "stroke":"none"})
        label.text = ("pre " if bend.kind=="prebend_release" else "") + ("1/2" if bend.amount_semitones == 1 else "full")
