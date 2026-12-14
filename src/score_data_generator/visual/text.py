"""Explicit negative text regions, distinct from music glyph and lyric targets."""

from __future__ import annotations

from .geometry import envelope_for_shapes
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.affine import numbers
from .semantic_join import source_id
from .ownership import projected_staff_fields

TEXT_ROLES = {'fing': 'fingering', 'multiRest': 'multi_rest_count', 'harm': 'harmony_symbol', 'label': 'instrument_label', 'labelAbbr': 'instrument_label', 'mNum': 'measure_number', 'pgHead': 'page_text', 'pgFoot': 'page_text', 'repeatMark': 'navigation_instruction', 'ending': 'ending_number', 'dir': 'technical_instruction', 'tempo': 'tempo_instruction', 'reh': 'rehearsal_mark', 'dynam': 'dynamic_modifier'}


def text_regions(index, owner) -> list[dict]:
    rows = []
    for node in index.elements:
        outlined = "omr-text-outline" in node.get("class", "").split()
        if (node.tag.rsplit("}", 1)[-1] != "text" and not outlined) or index.hidden[node]:
            continue
        role_node = None
        role = None
        if index.ancestor(node,'guitar-chart-diagram') is not None:
            role_node=index.ancestor(node,'guitar-chart-diagram')
            role='guitar_chart_label' if index.ancestor(node,'guitar-chart-label') is not None else 'guitar_chart_fret'
        elif index.ancestor(node,'guitar-instruction') is not None:
            role_node,role=index.ancestor(node,'guitar-instruction'),'guitar_instruction'
        elif index.ancestor(node, "tabGrp") is not None and index.ancestor(node, "note") is not None:
            role_node, role = index.ancestor(node, "note"), "tablature_fret"
        elif index.ancestor(node, "tab-chord-diagram") is not None:
            role_node, role = index.ancestor(node, "tab-chord-diagram"), "tablature_diagram_fret"
        elif index.ancestor(node, "tab-technique") is not None:
            role_node, role = index.ancestor(node, "tab-technique"), "tablature_technique"
        elif index.ancestor(node, "tab-bend") is not None:
            role_node, role = index.ancestor(node, "tab-bend"), "tablature_bend"
        for token, candidate in TEXT_ROLES.items():
            if role is not None:
                break
            match = index.ancestor(node, token)
            if match is not None:
                role_node, role = match, candidate
                break
        if role is None:
            # Music-symbol <use> inside dynamics/tuplets is labeled by the
            # glyph path. Ordinary character text in an unknown role rejects.
            if index.ancestor(node, "dynam") is not None or index.ancestor(node, "tupletNum") is not None:
                if not "".join(node.itertext()).strip():
                    continue
            raise ValueError("UNSUPPORTED_REQUIRED_TEXT_ROLE:" + "".join(node.itertext()).strip())
        boxes = [shape for shape in index.shapes if shape.bbox is not None
                 and shape.element in set(node.iter() if outlined else role_node.iter())
                 and (shape.visible or not outlined)]
        geometry = envelope_for_shapes(index, boxes)
        baseline = {"kind": "NOT_COMPUTED", "frame": "CLEAN_PX"}
        if outlined:
            coords = numbers(node.get("data-baseline", ""))
            if len(coords) != 4:
                raise ValueError("OUTLINED_TEXT_BASELINE_MISSING")
            matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
            points = [list(matrix.apply(*coords[:2])), list(matrix.apply(*coords[2:]))]
            baseline = {"kind": "polyline", "frame": "CLEAN_PX", "points": points,
                        "bbox_xyxy": [min(point[0] for point in points), min(point[1] for point in points),
                                      max(point[0] for point in points), max(point[1] for point in points)],
                        "scope": "native_anchor_and_bundled_hmtx_advance"}
        rows.append({"region_id": f"text_{index.node_numbers[node]:05d}", "role": role,
                     "target_disposition": "LYRICS_REGION_TARGET" if role == "lyrics" else "MUSIC_NOTATION_TARGET" if role in {"guitar_chart_label", "guitar_chart_fret", "guitar_instruction", "dynamic_modifier", "tablature_bend", "tablature_technique", "tablature_diagram_fret", "tablature_fret", "fingering", "multi_rest_count", "harmony_symbol", "navigation_instruction", "ending_number", "technical_instruction", "tempo_instruction", "rehearsal_mark"} else "DOCUMENTED_NON_TARGET_TEXT",
                     "geometry": geometry, "text": node.get("data-text") if outlined else "".join(node.itertext()).strip(),
                     "source_shape_numbers": [shape.shape_number for shape in boxes],
                     "font_source": "verified_bundle_Liberation_css" if outlined else "historical_native_text",
                     "baseline": baseline,
                     **owner(role_node)})
        if rows[-1]["target_disposition"] in {"MUSIC_NOTATION_TARGET", "LYRICS_REGION_TARGET"}:
            rows[-1]["source_svg_id"] = source_id(role_node)
    return rows


def bind_fingering_regions(regions, graph, relations):
    """Join actual outlined digits to validated leaf-note controls, not position."""
    controls = {row["control_id"]: row for row in graph.get("notation_controls", ()) if row["kind"] == "fingering"}
    actual = {row["relation_id"]: row for row in relations if row["kind"] == "fingering"}
    for region in regions:
        if region["role"] != "fingering":
            continue
        identity = region.get("source_svg_id")
        if identity not in controls or identity not in actual:
            raise ValueError("FINGERING_TEXT_WITHOUT_ACTUAL_CONTROL")
        control, relation = controls[identity], actual[identity]
        shapes = {n for f in relation["fragments"] for n in f["shape_numbers"]}
        if region["text"] != control["value"] or not set(region["source_shape_numbers"]) <= shapes:
            raise ValueError("FINGERING_TEXT_VALUE_OR_ACTUAL_SHAPE_MISMATCH")
        owner = relation["piano_mark_owner"]
        region.update({key: owner[key] for key in ("part_id", "semantic_staff_id", "display_staff_id", "voice_id", "hand")})
        region.update(projected_staff_fields(graph, owner["display_staff_id"]))
        region.update(notation_control_id=identity, event_id=control["event_ids"][0], note_id=control["note_ids"][0])
