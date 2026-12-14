"""Explicit source-owned chord-grid adapter alongside native modern TAB.

Pinned Verovio 6.2.1 ignores chordTable. This adapter creates only the declared
diagram in reserved space above its native event; native notes/staff ink are
untouched. General finalization replays it from raw SVG and the exact source.
"""
from xml.etree import ElementTree as ET
import re

POLICY = "source-chord-grid-svg-v1"
SVG = "{http://www.w3.org/2000/svg}"


def add_chord_diagrams(root, score):
    from score_data_generator.core.tablature import is_tab_view
    if not is_tab_view(score):
        return
    tab = score.musical.tablature
    selected = {p.part_id for p in score.parts}
    parents = {child: node for node in root.iter() for child in node}
    def ancestor(node, cls):
        while node is not None:
            if node.get("class") == cls:
                return node
            node = parents.get(node)
        return None
    added = 0
    for diagram in tab.diagrams:
        if diagram.part_id not in selected:
            continue
        event = next((n for n in root.iter() if n.get("data-id") == diagram.event_id + "_tab_group"
            and n.get("class") == "tabGrp"), None)
        if event is None:
            continue  # Another printed page owns this exact event.
        staff, measure = ancestor(event, "staff"), ancestor(event, "measure")
        texts = list(event.iter(SVG + "text"))
        if staff is None or measure is None or not texts:
            raise ValueError("TAB_DIAGRAM_ACTUAL_EVENT_ANCHOR")
        lines = [re.fullmatch(r"M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)", n.get("d", ""))
            for n in staff if n.tag == SVG + "path"]
        lines = [m for m in lines if m and m[2] == m[4]]
        if not lines:
            raise ValueError("TAB_DIAGRAM_ACTUAL_STAFF_ANCHOR")
        top = min(float(m[2]) for m in lines)
        x = float(texts[0].get("x"))
        count = len(diagram.string_frets)
        spacing = 160.0
        left, y = x - (count - 1) * spacing / 2, top - 1800
        group = ET.SubElement(measure, SVG + "g", {"class": "tab-chord-diagram", "data-id": diagram.diagram_id,
            "data-event-id": diagram.event_id, "data-part-id": diagram.part_id,
            "data-first-fret": str(diagram.first_fret), "data-backend": POLICY,
            "data-geometry-policy": "native_event_x_staff_top_minus_1800_grid_160_v1",
            "stroke": "black", "fill": "none"})
        draw_grid(group, diagram, left, y)
        added += 1
    if added:
        root.set("data-omr-diagram-backend", POLICY)
        root.set("data-omr-diagram-count", str(added))


def draw_grid(group, diagram, left, y):
    """Shared deterministic grid; public numbering is high string 1 on the right."""
    count=len(diagram.string_frets)
    spacing=160.0
    def line(a, b, role, **attrs):
        return ET.SubElement(group, SVG + "path", {"d": f"M{a[0]:.12g} {a[1]:.12g} L{b[0]:.12g} {b[1]:.12g}",
            "stroke-width": "12", "data-tab-diagram-role": role, **{k: str(v) for k, v in attrs.items()}})
    for number in range(1, count + 1):
        xx = left + (count - number) * spacing  # Thin/high string 1 is rightmost in a chord diagram.
        line((xx, y), (xx, y + 800), "string", **{"data-string-number": number})
        fret = diagram.string_frets[number - 1]
        common = {"data-string-number": str(number), "data-fret": "muted" if fret is None else str(fret)}
        if fret is None:
            line((xx - 36, y - 164), (xx + 36, y - 92), "muted", **common)
            line((xx - 36, y - 92), (xx + 36, y - 164), "muted", **common)
        else:
            yy = y - 128 if fret == 0 else y + (fret - diagram.first_fret + .5) * spacing
            ET.SubElement(group, SVG + "ellipse", {"cx": f"{xx:.12g}", "cy": f"{yy:.12g}", "rx": "40", "ry": "40",
                "stroke-width": "12", "fill": "none" if fret == 0 else "black",
                "data-tab-diagram-role": "open" if fret == 0 else "finger", **common})
    for index in range(6):
        line((left, y + index * spacing), (left + (count - 1) * spacing, y + index * spacing), "fret",
            **{"data-fret": diagram.first_fret + index - 1})
    for first, last, fret in diagram.barres:
        yy = y + (fret - diagram.first_fret + .5) * spacing
        bar = line((left + (count - last) * spacing, yy), (left + (count - first) * spacing, yy), "barre",
            **{"data-first-string": first, "data-last-string": last, "data-fret": fret})
        bar.set("stroke-width", "70")
        bar.set("stroke-linecap", "round")
    text = ET.SubElement(group, SVG + "text", {"x": f"{left - 120:.12g}", "y": f"{y + 180:.12g}",
        "font-size": "200px", "font-family": "Liberation", "text-anchor": "end", "stroke": "none"})
    text.text = str(diagram.first_fret) + "fr"
