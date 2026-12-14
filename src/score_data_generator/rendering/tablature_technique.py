"""Qualified source-owned TAB-technique adapter in native note coordinates.

Both views preserve the exact pitched source and use a below-staff technique
lane, separated from native stems and above-staff phrase slurs. H/P arches and
signed slide strokes are separate from native phrase slurs. Only adjacent
monophonic endpoints in one measure are admitted by this policy.
"""
from xml.etree import ElementTree as ET
import re
from score_data_generator.core.tablature_techniques import DISPLAY
from score_data_generator.geometry.affine import parse_transform

SVG = "{http://www.w3.org/2000/svg}"
GEOMETRY = "native_note_x_staff_outside_lane_v1"
LABELS = {"slide": "sl.", "hammer_on": "H", "pull_off": "P"}


def add_tab_techniques(root, score):
    tab = getattr(getattr(score, "musical", None), "tablature", None)
    if tab is None or not getattr(tab, "techniques", ()):
        return
    parents = {child: node for node in root.iter() for child in node}
    def ancestor(node, cls):
        while node is not None:
            if node.get("class") == cls:
                return node
            node = parents.get(node)
    nodes = {n.get("data-id"): n for n in root.iter() if n.get("class") == "note"}
    selected = {p.part_id for p in score.parts}
    for technique in tab.techniques:
        if technique.part_id not in selected:
            continue
        pair = [nodes.get(identity) for identity in technique.note_ids]
        if all(n is None for n in pair):
            continue
        if any(n is None for n in pair):
            raise ValueError("TAB_TECHNIQUE_NATIVE_ENDPOINT_PAGE")
        staff, measure = ancestor(pair[0], "staff"), ancestor(pair[0], "measure")
        adjacent=technique.policy_id=='same-string-legato-v2'
        second_staff=ancestor(pair[1],'staff')
        container=measure
        if (staff is None or measure is None or second_staff is None or container is None or
            (ancestor(pair[0],'system') is None or ancestor(pair[1],'system') is not ancestor(pair[0],'system') or second_staff.get('data-n')!=staff.get('data-n')
             if adjacent else second_staff is not staff or ancestor(pair[1],'measure') is not measure)):
            raise ValueError("TAB_TECHNIQUE_NATIVE_STAFF_MEASURE")
        def point_in_container(node,point):
            from score_data_generator.geometry.affine import Affine2D
            def matrix(current):
                result=Affine2D()
                while current is not None:
                    result=parse_transform(current.get('transform'))@result;current=parents.get(current)
                return result
            return (matrix(container).inverse()@matrix(node)).apply(*point)
        anchors = []
        for node in pair:
            if tab.view_kind == "tablature":
                texts = list(node.iter(SVG + "text"))
                if len(texts) != 1:
                    raise ValueError("TAB_TECHNIQUE_NATIVE_FRET_CARRIER")
                point=(float(texts[0].get("x")), float(texts[0].get("y")))
                anchors.append(point_in_container(texts[0],point) if adjacent else point)
            else:
                heads = [u for group in node.iter() if group.get("class") == "notehead" for u in group.iter(SVG + "use")]
                if len(heads) != 1:
                    raise ValueError("TAB_TECHNIQUE_NATIVE_NOTEHEAD_CARRIER")
                anchors.append(point_in_container(heads[0],(0,0)) if adjacent else parse_transform(heads[0].get("transform")).apply(0, 0))
        lines = [re.fullmatch(r"M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)", n.get("d", ""))
            for n in staff if n.tag == SVG + "path"]
        ys = sorted({float(m[2]) for m in lines if m and m[2] == m[4]})
        if adjacent:ys=sorted({point_in_container(staff,(0,y))[1] for y in ys})
        if len(ys) < 4 or anchors[1][0] - anchors[0][0] < 420:
            raise ValueError("TAB_TECHNIQUE_NATIVE_SPACE")
        spacing = ys[1] - ys[0]
        y = max(ys[-1], *(p[1] for p in anchors)) + 2 * spacing
        x0, x1 = anchors[0][0] + 140, anchors[1][0] - 80
        group = ET.SubElement(container, SVG + "g", {"class": "tab-technique", "data-id": technique.technique_id,
            "data-note-ids": " ".join(technique.note_ids), "data-kind": technique.kind,
            "data-backend": DISPLAY, "data-geometry-policy": GEOMETRY,
            "data-native-anchors": " ".join(f"{v:.12g}" for p in anchors for v in p),
            "stroke": "black", "fill": "none"})
        if technique.kind == "slide":
            sign = 1 if technique.frets[1] < technique.frets[0] else -1
            path = f"M{x0:.12g} {y-sign*spacing*.3:.12g} L{x1:.12g} {y+sign*spacing*.3:.12g}"
        else:
            # This explicit 32-segment printed arch is itself the actual
            # geometric target. No curved bbox is called a centerline.
            points = [(x0 + (x1-x0)*i/32, y - 2.4*spacing*(i/32)*(1-i/32)) for i in range(33)]
            path = " ".join(("M" if i == 0 else "L") + f"{x:.12g} {yy:.12g}" for i, (x, yy) in enumerate(points))
        ET.SubElement(group, SVG + "path", {"d": path, "stroke-width": "16", "data-tab-technique-role": "connector"})
        label = ET.SubElement(group, SVG + "text", {"x": f"{(x0+x1)/2:.12g}", "y": f"{y-spacing*.9:.12g}",
            "font-size": "220px", "font-family": "Liberation", "font-style": "italic", "text-anchor": "middle", "stroke": "none"})
        label.text = LABELS[technique.kind]
