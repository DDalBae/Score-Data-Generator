"""Source-side clearance for typed technique text against real adjacent ink.

Only existing outlined text is translated, at most two measured staff spaces
toward its own staff. The unchanged common hard gate must pass afterwards.
"""
from statistics import median
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.geometry.affine import numbers
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.staff import extract_staff_surfaces
from score_data_generator.rendering.svg_index import SvgIndex
from score_data_generator.visual.text_readability import audit_text_readability

POLICY = "typed-technique-source-side-clearance-v1"
RECEIPT = "data-omr-technique-text-layout"
SHIFTS = (.5, 1., 1.5, 2.)


def _failures(report):
    return {tuple(sorted(r["shape_numbers"])) for r in report["hard_failures"]}


def _envelope_obstacles(index, identity, box):
    """Replay the selected portable model, including unsupported stroke ink.

    This is an envelope test, not an exact-ink claim. Multi-segment hairpins
    can be outside the old contour auditor's scope while still obstructing
    text. Keep their conservative geometry and the reader's stronger bound.
    """
    from score_data_generator.visual.geometry import geometry_for_shape
    from score_data_generator.visual.semantic_join import nearest_source_id
    owned = {s.shape_number for n in index.source_instances(identity)
             for s in index.descendant_shapes(n)}
    result = []
    for shape in index.shapes:
        if not shape.visible or shape.bbox is None or shape.shape_number in owned:
            continue
        actual = geometry_for_shape(index, shape)['bbox_xyxy']
        if all(max(box[i], actual[i]) < min(box[i+2], actual[i+2]) for i in (0, 1)):
            result.append((shape.shape_number, nearest_source_id(index, shape.element)))
    return result


def _corridor_shifts(index, identity, box, spacing, direction):
    """Finite midpoints of obstacle-free vertical intervals within four spaces.

    Unlike the historical half-space grid, this opt-in considers narrow real
    corridors too. No obstacle envelope or maximum movement is reduced.
    """
    from score_data_generator.visual.geometry import geometry_for_shape
    owned = {s.shape_number for n in index.source_instances(identity)
             for s in index.descendant_shapes(n)}
    intervals = []
    for shape in index.shapes:
        if not shape.visible or shape.bbox is None or shape.shape_number in owned:
            continue
        b = geometry_for_shape(index, shape)['bbox_xyxy']
        if max(box[0], b[0]) >= min(box[2], b[2]):
            continue
        lo, hi = ((b[1]-box[3], b[3]-box[1]) if direction > 0
                  else (box[1]-b[3], box[3]-b[1]))
        lo, hi = max(0., lo/spacing), min(4., hi/spacing)
        if lo < hi:
            intervals.append((lo, hi))
    merged = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        else:
            merged.append((lo, hi))
    free, start = [], 0.
    for lo, hi in merged:
        if start < lo:
            free.append((start, lo))
        start = max(start, hi)
    if start < 4.:
        free.append((start, 4.))
    return tuple(sorted(set(n/2 for n in range(1, 9)) |
                        {(lo+hi)/2 for lo, hi in free}))


def direction_controls(score):
    """Use the same typed source owners for technique and ensemble directions."""
    from score_data_generator.notation.technique_presentation import direction_controls as owners
    selected = owners(score.as_mapping())
    return {control.control_id: control for control in score.time_controls
            if control.control_id in selected}


def finalize_technique_text(payload, score, raster_size=None, *, page_policy=None, engraving=None):
    selected = (page_policy or {}).get('technique_text')
    if selected is not None:
        from score_data_generator.notation.technique_presentation import TechniqueText
        selected = TechniqueText.from_mapping(selected).as_mapping()
    declared = direction_controls(score)
    document = (page_policy or {}).get('document_context') is not None
    if not declared:
        if selected is not None and not (document and score.view_projection is not None):
            raise ValueError('TECHNIQUE_TEXT_SOURCE_REQUIRED')
        return payload
    root = ET.fromstring(payload)
    viewport = numbers(root.get("viewBox", ""))
    size = raster_size or tuple(round(n) for n in viewport[2:])
    index = SvgIndex(payload, size)
    if any(n.get(RECEIPT) is not None for n in index.elements):
        raise ValueError("TECHNIQUE_LAYOUT_REQUIRES_UNREPAIRED_INPUT")
    report = audit_text_readability(index)
    if document:
        from .page_centering import _page
        from score_data_generator.notation.document_context import page_measures
        local = page_measures(engraving, _page(index, engraving))
        declared = {i:s for i,s in declared.items() if s.anchor.measure_index in local}
    elif selected:
        # Ordinary multi-page exact-break documents also contain only their
        # own measures. Missing a local carrier still fails below; a control
        # belonging to another page must not be required on this page.
        local = {m.number for m in score.measures if any(
            n.get('class') == 'measure' for n in index.source_instances(m.measure_id))}
        if not local:
            raise ValueError('TECHNIQUE_LAYOUT_PAGE_MEASURES_REQUIRED')
        declared = {i:s for i,s in declared.items() if s.anchor.measure_index in local}
    targets = sorted({identity for row in report["hard_failures"] for identity in row["source_ids"]
        if identity in declared})
    if selected:
        targets = sorted(declared)
    result = payload
    for identity in targets:
        index = SvgIndex(result, size)
        report = audit_text_readability(index)
        conflicts = [r for r in report["hard_failures"] if identity in r["source_ids"]]
        if not conflicts and selected is None:
            continue
        actual = _owned_corridor(index, score, declared[identity])
        if actual is None:
            continue  # Retain the actual collision for ordinary rejection.
        node, text_box, edge, spacing, direction = actual
        envelopes = _envelope_obstacles(index, identity, text_box) if selected else []
        if not conflicts and not envelopes:
            continue
        matrix = PageFrames(index.root_viewbox, size).svg_to_raster @ index.matrices[node]
        if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.d <= 0:
            continue
        original_transform = node.get("transform")
        from score_data_generator.notation.technique_presentation import CORRIDOR_POLICY
        shifts = (_corridor_shifts(index, identity, text_box, spacing, direction)
            if selected and selected['policy_id'] == CORRIDOR_POLICY else
            tuple(n/2 for n in range(1,9)) if selected else SHIFTS)
        for spaces in shifts:
            shift = direction * spacing * spaces
            top, bottom = text_box[1] + shift, text_box[3] + shift
            margin = page_policy['margin_mm']*size[0]/210 if selected else 0
            if not (0 <= top < bottom <= size[1]) or (
                    bottom > edge - .5 * spacing if direction > 0 else top < edge + .5 * spacing):
                continue
            if selected and (text_box[0]<margin or text_box[2]>size[0]-margin or top<margin or bottom>size[1]-margin):
                continue
            node.set("transform", (original_transform + " " if original_transform else "")
                + f"translate(0,{shift / matrix.d:.12g})")
            trial = ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
            checked = audit_text_readability(SvgIndex(trial, size))
            if any(identity in r["source_ids"] for r in checked["hard_failures"]) or not _failures(checked) <= _failures(report):
                continue
            moved_box = [text_box[0], top, text_box[2], bottom]
            if selected and _envelope_obstacles(index, identity, moved_box):
                continue
            state = declared[identity]
            receipt={"policy_id": selected['policy_id'] if selected else POLICY, "control_id": identity,
                "part_id": state.anchor.part_id, "staff_id": state.anchor.staff_id,
                "measure_index": state.anchor.measure_index, "original_transform": original_transform,
                "shift_staff_spaces": spaces, "shift_px": shift, "direction": "toward_owned_staff",
                "obstacle_source_ids": sorted({i for r in conflicts for i in r["source_ids"] if i != identity}
                    | {i for _, i in envelopes if i is not None}),
                "source_time_and_music": "UNCHANGED", "common_hard_gate": "NO_NEW_INTRUSIONS"}
            if selected:
                receipt.update(original_bbox_clean_px=list(text_box),final_bbox_clean_px=[text_box[0],top,text_box[2],bottom],
                    staff_space_px=spacing,own_edge_clean_px=edge,margin_px=margin)
            node.set(RECEIPT, canonical_json_bytes(receipt).decode())
            result = ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
            break
    if selected:
        # Account for every source carrier, including text needing no motion.
        # Otherwise removing the moved-only receipt could look like a no-op.
        index = SvgIndex(result, size)
        for identity, state in declared.items():
            actual = _owned_corridor(index, score, state)
            if actual is None:raise ValueError('TECHNIQUE_LAYOUT_CARRIER_GEOMETRY_REQUIRED')
            node, box, edge, spacing, direction = actual
            if node.get(RECEIPT) is not None:continue
            node.set(RECEIPT, canonical_json_bytes({
                'policy_id':selected['policy_id'],'control_id':identity,
                'part_id':state.anchor.part_id,'staff_id':state.anchor.staff_id,
                'measure_index':state.anchor.measure_index,'original_transform':node.get('transform'),
                'shift_staff_spaces':0.,'shift_px':0.,'direction':'toward_owned_staff',
                'obstacle_source_ids':[],'source_time_and_music':'UNCHANGED',
                'common_hard_gate':'NO_NEW_INTRUSIONS','original_bbox_clean_px':list(box),
                'final_bbox_clean_px':list(box),'staff_space_px':spacing,
                'own_edge_clean_px':edge,'margin_px':page_policy['margin_mm']*size[0]/210}).decode())
        result = ET.tostring(index.root, encoding='utf-8', xml_declaration=True)
    return result


def _owned_corridor(index, score, state):
    nodes = [n for n in index.source_instances(state.control_id) if n.get("class") == "dir" and not index.hidden[n]]
    if len(nodes) != 1:
        raise ValueError("TECHNIQUE_LAYOUT_ACTUAL_SOURCE_CONTROL")
    node = nodes[0]
    staff = next(s for s in score.staves if s.staff_id == state.anchor.staff_id)
    measure = next(m for m in score.measures if m.number == state.anchor.measure_index)
    owner = index.ancestor(node, "measure")
    from score_data_generator.visual.semantic_join import source_id
    if owner is None or source_id(owner) != measure.measure_id or node.get("data-staff") != str(staff.number):
        raise ValueError("TECHNIQUE_LAYOUT_NATIVE_TIME_STAFF_BINDING")
    placement = next(c.placement for c in score.time_controls if c.control_id == state.control_id)
    if node.get("data-place") != placement:
        raise ValueError("TECHNIQUE_LAYOUT_NATIVE_PLACEMENT_BINDING")
    surfaces = [s for s in extract_staff_surfaces(index, "technique_layout", sample_step_staff_spaces=8, native_unit=9.)
        if s.display_staff_id == f"staff_{staff.number}" and measure.measure_id in s.source_measure_ids]
    text = [s for s in index.descendant_shapes(node) if s.visible and s.bbox is not None
        and index.ancestor(s.element, "omr-text-outline") is not None]
    if len(surfaces) != 1 or not text:
        return None
    surface = surfaces[0]
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    boxes = [(*matrix.apply(*shape.bbox[:2]), *matrix.apply(*shape.bbox[2:])) for shape in text]
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    edge = (min if placement == "above" else max)(p[1] for line in surface.ordered_line_curves_px for p in line)
    spacing = median(value for _, value in surface.local_spacing_px)
    return node, box, edge, spacing, 1 if placement == "above" else -1
