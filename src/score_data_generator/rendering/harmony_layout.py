"""Small horizontal clearance for outlined planned full-page chord labels.

Envelopes reserve a readable label boundary; they are not ink-collision proofs.
The common final actual-ink gate still runs after these translations. Native
musical-time owners, glyph outlines, font size and all notation stay unchanged.
"""
from collections import defaultdict
from statistics import median
from xml.etree import ElementTree as ET

from score_data_generator.notation.planned_harmony import POLICY


def _positions(boxes, gap):
    """Least squared movement with ordered minimum gaps (isotonic regression)."""
    blocks, offsets = [], []
    offset = 0.
    for i, box in enumerate(boxes):
        offsets.append(offset)
        blocks.append([i, i + 1, box[0] - offset])
        while len(blocks) > 1 and blocks[-2][2] > blocks[-1][2]:
            a, b = blocks[-2:]
            mean = (a[2] * (a[1] - a[0]) + b[2] * (b[1] - b[0])) / (b[1] - a[0])
            blocks[-2:] = [[a[0], b[1], mean]]
        offset += box[2] - box[0] + gap
    result = [0.] * len(boxes)
    for start, end, mean in blocks:
        for i in range(start, end):
            result[i] = mean + offsets[i]
    return result


def finalize_harmony_spacing(payload, score, engraving, raster_size=None):
    plan = getattr(getattr(score, "musical", None), "structured_harmony", None)
    if (getattr(plan, "schedule_policy", None) != POLICY
            or (engraving.get("page_layout") or {}).get("profile") != "full_printable"):
        return payload
    from score_data_generator.core.harmony_display import is_displayed
    from score_data_generator.geometry.affine import numbers
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.geometry.staff import extract_staff_surfaces
    from .svg_index import SvgIndex

    root = ET.fromstring(payload)
    viewport = numbers(root.get("viewBox", ""))
    size = raster_size or tuple(round(v) for v in viewport[2:])
    index = SvgIndex(payload, size)
    frame = PageFrames(index.root_viewbox, size).svg_to_raster
    surfaces = extract_staff_surfaces(index, "harmony_spacing", sample_step_staff_spaces=8, native_unit=9.)
    spacing = median(v for surface in surfaces for _, v in surface.local_spacing_px)
    lanes = defaultdict(list)
    for harmony in score.harmonies:
        if not is_displayed(score, harmony):
            continue
        for node in index.source_instances(harmony.harmony_id):
            if index.hidden[node] or "harm" not in node.get("class", "").split():
                continue
            texts = [n for n in node.iter() if "omr-text-outline" in n.get("class", "").split()]
            if len(texts) != 1:
                raise ValueError("HARMONY_SPACING_SINGLE_OUTLINED_LABEL")
            text = texts[0]
            matrix = frame @ index.matrices[text]
            if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.a <= 0:
                raise ValueError("HARMONY_SPACING_HORIZONTAL_AXIS")
            boxes = [(*frame.apply(*s.bbox[:2]), *frame.apply(*s.bbox[2:]))
                for s in index.descendant_shapes(text) if s.visible and s.bbox is not None]
            if not boxes:
                raise ValueError("HARMONY_SPACING_OUTLINED_INK_REQUIRED")
            box = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                   max(b[2] for b in boxes), max(b[3] for b in boxes))
            baseline = numbers(text.get("data-baseline", ""))
            if len(baseline) != 4:
                raise ValueError("HARMONY_SPACING_BASELINE_REQUIRED")
            lane = (index.ancestor(node, "system"), node.get("data-staff"),
                    round(matrix.apply(*baseline[:2])[1], 6))
            lanes[lane].append((text, matrix, box))
    changed = False
    for rows in lanes.values():
        boxes = [r[2] for r in rows]  # Source harmonic-time order, not nearest notes.
        for (text, matrix, box), left in zip(rows, _positions(boxes, .5 * spacing)):
            shift = left - box[0]
            if abs(shift) <= 1e-8:
                continue
            if abs(shift) > spacing or left < 0 or box[2] + shift > size[0]:
                raise ValueError("HARMONY_SPACING_LOCAL_CAPACITY")
            original = text.get("transform")
            text.set("transform", (original + " " if original else "") + f"translate({shift / matrix.a:.12g},0)")
            changed = True
    return ET.tostring(index.root, encoding="utf-8", xml_declaration=True) if changed else payload
