"""Confirmed actual-ink readability gates, not universal collision QA.

Independent beam/tremolo fill overlap and slur fill piercing a non-anchor
notehead, pedal or rest glyph are checked. Own notehead/stem/beam/ledger/chord contacts are not
candidate pairs. Bounding boxes only select candidates; they never reject.
"""
from __future__ import annotations
from score_data_generator.contracts.score_schema import score_profile

from statistics import median

from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.readability_paths import (
    FLATTEN_ERROR_PX, actual_contours, convex_overlap_area, cross, penetration_witness, has_filled_ink,
)
from score_data_generator.geometry.staff import extract_staff_surfaces
from score_data_generator.visual.ontology import GLYPHS
from score_data_generator.visual.semantic_join import codepoint, source_id

READABILITY_SCHEMA = "omr_readability_core_v2_v1"
MIN_STACK_OVERLAP_STAFF_SPACE_SQUARED = 0.01
MIN_SLUR_PENETRATION_STAFF_SPACES = 0.05
MIN_SLUR_PENETRATION_PX = 0.25


def _overlap(left, right):
    return all(max(left[i], right[i]) < min(left[i + 2], right[i + 2]) for i in (0, 1))


def _box(points):
    return (min(x for x, _ in points), min(y for _, y in points),
            max(x for x, _ in points), max(y for _, y in points))


def _convex(points):
    signs = []
    for a, b, c in zip(points, points[1:] + points[:1], points[2:] + points[:2]):
        value = cross((b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1]))
        if abs(value) > 1e-9:
            signs.append(value > 0)
    return bool(signs) and len(set(signs)) == 1


def audit_readability(index, score):
    """Deterministic, JSON-safe evidence from the shared actual final SVG index.

    Thresholds separate clearly resolved fill intrusion from antialiasing-scale
    contact: beam area>=0.01 staff-space²; slur depth>=max(0.25px,0.05space).
    Curve approximation error is explicitly subtracted from witness depth.
    No musical group, voice, seed, font, or expected output changes this rule.
    """
    graph = score.as_mapping() if hasattr(score, "as_mapping") else score
    page_id = graph["score_id"] + ":readability"
    one_line_view = (score_profile(graph) == "musical"
        and graph.get("view_projection") is not None and graph.get("staves")
        and all(s.get("line_count") == 1 and s.get("sound_kind") == "unpitched" for s in graph["staves"]))
    surfaces = extract_staff_surfaces(index, page_id, sample_step_staff_spaces=8,
        native_unit=9.0 if graph.get("sound_kind") == "unpitched" or one_line_view else None,
        split_tab_strokes=(graph.get("tablature") or {}).get("view_kind") == "tablature")
    spacing = median(value for surface in surfaces for _, value in surface.local_spacing_px)
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    stacks, slurs, heads = [], [], []
    unpainted = 0
    for shape in index.shapes:
        if not shape.visible:
            continue
        element = shape.element
        tag = element.tag.rsplit("}", 1)[-1]
        relation = index.ancestor(element, "fTrem")
        if relation is None:
            relation = index.ancestor(element, "beam")
        if (relation is not None and tag == "polygon" and index.ancestor(element, "note") is None
                and index.ancestor(element, "chord") is None):
            if not has_filled_ink(index, element):
                unpainted += 1
                continue
            points = tuple(matrix.apply(*point) for point in shape.points)
            if not _convex(points):
                raise ValueError("UNSUPPORTED_READABILITY_NONCONVEX_BEAM")
            stacks.append((shape, source_id(relation), points, _box(points)))
        slur = index.ancestor(element, "slur")
        if slur is not None and tag == "path":
            if has_filled_ink(index, element):
                slurs.append((shape, source_id(slur)))
            else:
                unpainted += 1
        cp = codepoint(element)
        kind = GLYPHS.get(cp, "") if cp else ""
        if kind.startswith(("notehead_", "rhythm_slash_", "rest_")) or kind in {"pedal_down", "pedal_up"}:
            owner_class = "note" if kind.startswith(("notehead_", "rhythm_slash_")) else "rest" if kind.startswith("rest_") else "pedal"
            owner = index.ancestor(element, owner_class)
            if owner is None and owner_class == "rest":
                owner = index.ancestor(element, "mRest")
            if owner is None:
                raise ValueError("UNOWNED_READABILITY_TARGET:" + kind)
            heads.append((shape, source_id(owner), kind))
    failures = []
    stack_candidates = slur_candidates = 0
    for ordinal, (left, owner, points, box) in enumerate(stacks):
        for right, other, polygon, other_box in stacks[ordinal + 1:]:
            if owner == other or not _overlap(box, other_box):
                continue
            stack_candidates += 1
            area = convex_overlap_area(points, polygon)
            if area >= MIN_STACK_OVERLAP_STAFF_SPACE_SQUARED * spacing ** 2:
                failures.append({"failure_class": "FOREIGN_BEAM_STACK_FILL_OVERLAP", "owner_ids": [owner, other],
                    "shape_numbers": [left.shape_number, right.shape_number], "overlap_area_px2": area,
                    "overlap_area_staff_space2": area / spacing ** 2})
    semantic_slurs = {row["relation_id"]: row for row in graph["relations"] if row["kind"] == "slur"}
    if graph.get('ossia_plan') is not None:
        from score_data_generator.notation.ossia import validate_source, printed_windows
        validate_source(graph)
        semantic_slurs.update((r['relation_id'],r) for row in printed_windows(graph)
            for r in row['alternative']['relations'] if r['kind']=='slur')
    contour_cache = {}
    def contours(shape):
        if shape.shape_number not in contour_cache:
            contour_cache[shape.shape_number] = actual_contours(index, shape)
        return contour_cache[shape.shape_number]
    for slur, owner in slurs:
        if owner not in semantic_slurs:
            raise ValueError("UNOWNED_READABILITY_SLUR")
        relation = semantic_slurs[owner]
        anchors = relation["note_ids"] or relation["event_ids"]
        for head, tone_id, kind in heads:
            own_endpoint = kind.startswith(("notehead_", "rhythm_slash_")) and tone_id in {anchors[0], anchors[-1]}
            if own_endpoint or not _overlap(slur.bbox, head.bbox):
                continue
            slur_candidates += 1
            margin = max(MIN_SLUR_PENETRATION_PX, spacing * MIN_SLUR_PENETRATION_STAFF_SPACES)
            witness = penetration_witness(contours(slur), contours(head), margin)
            if witness is None:
                witness = penetration_witness(contours(head), contours(slur), margin)
            if witness:
                failure_class = ("SLUR_NONANCHOR_NOTEHEAD_FILL_INTRUSION" if kind.startswith(("notehead_", "rhythm_slash_"))
                    else "SLUR_REST_FILL_INTRUSION" if kind.startswith("rest_") else "SLUR_PEDAL_FILL_INTRUSION")
                failures.append({"failure_class": failure_class, "owner_ids": [owner, tone_id],
                    "shape_numbers": [slur.shape_number, head.shape_number], **witness,
                    "interior_depth_staff_spaces": witness["interior_depth_px"] / spacing})
    return {"schema_version": READABILITY_SCHEMA, "status": "REJECTED" if failures else "PASSED",
        "coordinate_frame": "CLEAN_PX", "method": "actual_convex_stack_fill_and_bounded_native_path_fill_witness",
        "staff_space_px": spacing,
        "thresholds": {"minimum_foreign_stack_overlap_staff_space2": MIN_STACK_OVERLAP_STAFF_SPACE_SQUARED,
            "minimum_slur_penetration_staff_spaces": MIN_SLUR_PENETRATION_STAFF_SPACES,
            "minimum_slur_penetration_px": MIN_SLUR_PENETRATION_PX, "curve_flatten_error_px": FLATTEN_ERROR_PX},
        "checked_counts": {"stack_polygons": len(stacks), "foreign_stack_candidate_pairs": stack_candidates,
            "slur_paths": len(slurs), "noteheads": sum(kind.startswith("notehead_") for _, _, kind in heads),
            "pedal_glyphs": sum(kind in {"pedal_down", "pedal_up"} for _, _, kind in heads),
            "rest_glyphs": sum(kind.startswith("rest_") for _, _, kind in heads),
            "slur_target_candidate_pairs": slur_candidates, "known_unpainted_shapes_excluded": unpainted},
        "hard_failures": failures,
        "unchecked_scope": ["stroke_only_contact", "slur_tuplet_digit", "other_symbol_pairs", "universal_collision_freedom"]}
