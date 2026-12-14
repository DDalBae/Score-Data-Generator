"""Measure actual beam levels and declared secondary breaks at native stems."""

from __future__ import annotations

from score_data_generator.rendering.svg_index import local_name
from .beam_connectivity import validate_primary_beam_connectivity


def _levels_at(polygons, x: float) -> int:
    intervals = []
    for points in polygons:
        ys = []
        for first, second in zip(points, points[1:] + points[:1]):
            left, right = sorted((first[0], second[0]))
            if not left - 1e-7 <= x <= right + 1e-7:
                continue
            if abs(second[0] - first[0]) <= 1e-9:
                if abs(x - first[0]) <= 1e-7:
                    ys.extend((first[1], second[1]))
            else:
                amount = (x - first[0]) / (second[0] - first[0])
                ys.append(first[1] + amount * (second[1] - first[1]))
        if ys:
            intervals.append((min(ys), max(ys)))
    merged = []
    for low, high in sorted(intervals):
        if merged and low <= merged[-1][1] + 1e-6:
            merged[-1] = merged[-1][0], max(high, merged[-1][1])
        else:
            merged.append((low, high))
    return len(merged)


def validate_beam_geometry(index, node, relation, joined) -> dict:
    if relation.get('fragment_policy')=='source-owned-beam-fragments-v1':
        ids=node.get('data-source-member-ids','').split()
        if len(ids)<2 or any(i not in relation['event_ids'] for i in ids):
            raise ValueError('GLOBAL_BEAM_FRAGMENT_MEMBERS')
        relation={**relation,'event_ids':ids,
            'beam_levels':[relation['beam_levels'][relation['event_ids'].index(i)] for i in ids]}
    polygon_shapes = [shape for shape in index.descendant_shapes(node)
                if local_name(shape.element) == "polygon"
                and index.ancestor(shape.element, "note") is None
                and index.ancestor(shape.element, "chord") is None]
    if not polygon_shapes:
        raise ValueError("BEAM_WITHOUT_ACTUAL_POLYGONS")
    polygons = [shape.points for shape in polygon_shapes]
    centers = []
    measured = []
    member_stems = []
    for identity, expected in zip(relation["event_ids"], relation["beam_levels"]):
        event = joined.get("tab_event_carriers", {}).get(identity)
        if event is None:
            from .harmonics import event_carrier
            event = event_carrier(index, joined, identity)
        if event is None:
            event = joined["actual"][identity]
        stems = [shape for shape in index.descendant_shapes(event)
                 if index.ancestor(shape.element, "stem") is not None]
        if len(stems) != 1:
            raise ValueError("BEAM_MEMBER_STEM_CARDINALITY")
        member_stems.append(stems[0])
        x = sum(point[0] for point in stems[0].points) / len(stems[0].points)
        count = _levels_at(polygons, x)
        if count != expected:
            raise ValueError(f"RENDERED_BEAM_LEVEL_MISMATCH:{identity}:{count}:{expected}")
        centers.append(x)
        measured.append({"event_id": identity, "observed_levels": count})
    validate_primary_beam_connectivity(polygon_shapes, member_stems)
    breaks = []
    for split in relation["breaks"]:
        ordinal = relation["event_ids"].index(split["after_event_id"])
        count = _levels_at(polygons, (centers[ordinal] + centers[ordinal + 1]) / 2)
        if count != split["remaining_levels"]:
            raise ValueError("RENDERED_SECONDARY_BEAM_BREAK_MISMATCH")
        breaks.append({**split, "observed_remaining_levels": count})
    return {"beam_level_measurements": measured, "beam_break_measurements": breaks,
            "method": "vertical_sections_of_actual_beam_polygons_at_stems_and_declared_breaks"}
