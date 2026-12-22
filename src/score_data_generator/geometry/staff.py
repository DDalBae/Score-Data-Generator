"""Clean latent staff surfaces extracted from the shared final SVG index."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from statistics import median
from typing import Any, Mapping, Protocol, Sequence
from xml.etree.ElementTree import Element

from .affine import Affine2D, numbers
from .curves import Point, nearest_curve_frame, sample_polyline, tangent_at_x, y_at_x
from .frames import PageFrames


class StaffIndex(Protocol):
    elements: tuple[Element, ...]
    matrices: Mapping[Element, Affine2D]
    root_viewbox: tuple[float, float, float, float]
    raster_size: tuple[int, int]

    def ancestor(self, element: Element, class_name: str) -> Element | None: ...


def declared_native_staff_space(index: StaffIndex, element: Element, native_unit: float) -> float:
    """Transform the provider's declared unit, without inventing a second line."""
    if not math.isfinite(native_unit) or native_unit <= 0:
        raise ValueError('INVALID_DECLARED_NATIVE_STAFF_UNIT')
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[element]
    a, b = matrix.apply(0, 0), matrix.apply(0, native_unit * 20)
    return math.dist(a, b)


@dataclass(frozen=True)
class StaffSurface:
    surface_id: str
    page_id: str
    system_id: str
    display_staff_id: str
    line_count: int
    ordered_line_curves_px: tuple[tuple[Point, ...], ...]
    centerline_px: tuple[Point, ...]
    local_spacing_px: tuple[tuple[float, float], ...]
    local_direction_unit: tuple[tuple[float, float, float], ...]
    source_staff_group_ids: tuple[str, ...]
    source_measure_ids: tuple[str, ...]
    valid_x: tuple[float, float]
    valid_normal_distance_px: float
    spacing_status: str

    def as_mapping(self) -> dict[str, Any]:
        return asdict(self)


def _classes(element: Element) -> set[str]:
    return set(element.get("class", "").split())


def _identity(element: Element | None) -> str:
    return "" if element is None else element.get("data-id", element.get("id", ""))


def _line_points(element: Element) -> tuple[Point, ...] | None:
    tag = element.tag.rsplit("}", 1)[-1]
    if tag == "line":
        return ((float(element.get("x1", "0")), float(element.get("y1", "0"))),
                (float(element.get("x2", "0")), float(element.get("y2", "0"))))
    if tag == "polyline":
        values = numbers(element.get("points", ""))
        if len(values) < 4 or len(values) % 2:
            raise ValueError("invalid staff polyline")
        return tuple(zip(values[::2], values[1::2]))
    if tag != "path":
        return None
    path = element.get("d", "")
    tokens = re.findall(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?", path)
    if len(tokens) == 6 and tokens[0] == "M" and tokens[3] == "L":
        return ((float(tokens[1]), float(tokens[2])), (float(tokens[4]), float(tokens[5])))
    raise ValueError("UNSUPPORTED clean staff path: expected one explicit M/L segment")


def _merge_line_segments(segments: Sequence[tuple[Point, ...]]) -> tuple[Point, ...]:
    ordered = sorted(segments, key=lambda row: row[0][0])
    points = list(ordered[0])
    for segment in ordered[1:]:
        if math.dist(points[-1], segment[0]) > 1e-4:
            raise ValueError("staff line segments are not contiguous")
        points.extend(segment[1:])
    if any(second[0] <= first[0] for first, second in zip(points, points[1:])):
        raise ValueError("clean staff is not a uniquely parameterized left-to-right curve")
    return tuple(points)


def _tab_member_domains(members):
    """Complete a TAB boundary gap only inside touching actual staff domains."""
    ordered = sorted(members, key=lambda rows: min(curve[0][0] for curve in rows))
    if not any(math.dist(a[-1], b[0]) > 1e-4
            for previous, following in zip(ordered, ordered[1:])
            for a, b in zip(previous, following)):
        # Preserve the existing vertex arrays for every already-contiguous
        # surface. A shorter terminal paint segment alone is not a repair.
        return members
    ys = tuple(curve[0][1] for curve in ordered[0])
    if len(ys) not in {4, 6} or any(
            len(rows) != len(ys) or any(len(curve) != 2
                or not all(math.isfinite(value) for point in curve for value in point)
                or curve[0][1] != y or curve[-1][1] != y
                or curve[-1][0] <= curve[0][0]
                for curve, y in zip(rows, ys)) for rows in ordered):
        raise ValueError("TAB_BOUNDARY_REQUIRES_SAME_HORIZONTAL_STRING_ROWS")
    domains = [(min(curve[0][0] for curve in rows), max(curve[-1][0] for curve in rows))
        for rows in ordered]
    if any(abs(previous[1] - following[0]) > 1e-4
            for previous, following in zip(domains, domains[1:])):
        raise ValueError("TAB_BOUNDARY_REQUIRES_TOUCHING_STAFF_DOMAINS")
    # Native fret gaps can cover a bar boundary or a terminal line segment.
    # Other actual rows establish the finite staff-group domain. This only
    # completes latent geometry; original staff-paint paths remain untouched.
    return [[((left, y), (right, y)) for y in ys] for left, right in domains]


def extract_staff_surfaces(
    index: StaffIndex, page_id: str, *, sample_step_staff_spaces: float = 0.5,
    valid_tube_staff_spaces: float = 5.0,
    native_unit: float | None = None,
    split_tab_strokes: bool = False,
    auxiliary_staff_numbers: frozenset[int] = frozenset(),
    visible_staves_only: bool = False,
) -> tuple[StaffSurface, ...]:
    """Use native system/staff ownership; never infer a semantic voice from pixels."""
    if not (0 < sample_step_staff_spaces <= 8 and 0 < valid_tube_staff_spaces <= 12):
        raise ValueError("staff sampling and validity tube must be finite and bounded")
    systems = [element for element in index.elements if "system" in _classes(element)
               and "bounding-box" not in _classes(element) and "content-bounding-box" not in _classes(element)]
    system_order = {element: ordinal for ordinal, element in enumerate(systems, 1)}
    groups: dict[tuple[int, str], list[tuple[Element, list[tuple[Point, ...]]]]] = defaultdict(list)
    frames = PageFrames(index.root_viewbox, index.raster_size)
    for element in index.elements:
        classes = _classes(element)
        if classes != {"staff"} and not (classes == {"staff", "ossia"}
                and element.get('data-n', '').isdigit() and int(element.get('data-n')) in auxiliary_staff_numbers):
            continue
        if (visible_staves_only or classes == {'staff', 'ossia'}) and getattr(index, 'hidden', {}).get(element, False):
            continue
        system = index.ancestor(element, "system")
        if system not in system_order:
            raise ValueError("staff lacks native system ownership")
        staff_number = element.get("data-n", element.get("n", ""))
        if not staff_number.isdigit() or int(staff_number) < 1:
            raise ValueError("staff lacks explicit display staff number")
        curves = []
        for child in element:
            points = _line_points(child)
            if points is not None:
                matrix = frames.svg_to_raster @ index.matrices[child]
                transformed = tuple(matrix.apply(*point) for point in points)
                if transformed[-1][0] < transformed[0][0]:
                    transformed = tuple(reversed(transformed))
                curves.append(transformed)
        if not curves:
            raise ValueError("staff group has no actual line geometry")
        if split_tab_strokes:
            # Native modern TAB leaves gaps around fret digits. Only its
            # straight collinear segments complete a latent string line;
            # isolated staff-paint targets retain the original gaps.
            from .tablature_alignment import join_tab_line_segments
            curves = join_tab_line_segments(curves)
        curves.sort(key=lambda row: sum(point[1] for point in row) / len(row))
        groups[(system_order[system], staff_number)].append((element, curves))
    surfaces = []
    for (system_number, staff_number), members in sorted(groups.items()):
        counts = {len(curves) for _, curves in members}
        if len(counts) != 1:
            raise ValueError("staff line-count changes inside a physical system")
        line_count = counts.pop()
        line_members = [member[1] for member in members]
        if split_tab_strokes:
            line_members = _tab_member_domains(line_members)
        curves = tuple(_merge_line_segments([rows[rank] for rows in line_members]) for rank in range(line_count))
        left = max(curve[0][0] for curve in curves)
        right = min(curve[-1][0] for curve in curves)
        if right <= left:
            raise ValueError("staff curves have no common valid interval")
        spacing = median([y_at_x(curves[rank + 1], left) - y_at_x(curves[rank], left)
                          for rank in range(line_count - 1)]) if line_count > 1 else None
        declared_spacing = None
        if line_count == 1 and native_unit is not None:
            if not math.isfinite(native_unit) or native_unit <= 0:
                raise ValueError("INVALID_DECLARED_NATIVE_STAFF_UNIT")
            # Pinned Verovio coordinates use 10 SVG user units per unit.
            # Transform the declared two-unit distance, do not fabricate lines
            # or claim that the distance was measured from one source stroke.
            declared = []
            for element, _ in members:
                declared.append(declared_native_staff_space(index, element, native_unit))
            if max(declared) - min(declared) > 1e-8:
                raise ValueError("SINGLE_LINE_NATIVE_SCALE_CHANGES_INSIDE_SYSTEM")
            declared_spacing = declared[0]
            spacing = declared_spacing
        if spacing is not None and spacing <= 0:
            raise ValueError("staff line ordering or spacing is invalid")
        sample_step = max(0.5, spacing * sample_step_staff_spaces) if spacing is not None else 2.0
        count = max(1, math.ceil((right - left) / sample_step))
        xs = [left + (right - left) * ordinal / count for ordinal in range(count + 1)]
        if sample_step_staff_spaces != 0.5:
            xs = sorted(set(xs) | {x for curve in curves for x, _ in curve if left <= x <= right})
        centerline = tuple((x, (y_at_x(curves[0], x) + y_at_x(curves[-1], x)) / 2) for x in xs)
        directions = tuple((x, *tangent_at_x(centerline, x)) for x in xs)
        local_spacing = tuple((x, median([y_at_x(curves[rank + 1], x) - y_at_x(curves[rank], x)
                                         for rank in range(line_count - 1)]) * tangent_at_x(centerline, x)[0])
                              for x in xs) if line_count > 1 else tuple((x, declared_spacing) for x in xs) if declared_spacing else ()
        surfaces.append(StaffSurface(
            f"{page_id}.system_{system_number:03d}.staff_{staff_number}", page_id,
            f"{page_id}.system_{system_number:03d}", f"staff_{staff_number}", line_count,
            tuple(sample_polyline(curve, sample_step) for curve in curves), centerline,
            local_spacing, directions, tuple(_identity(element) for element, _ in members),
            tuple(_identity(index.ancestor(element, "measure")) for element, _ in members),
            # Include the supported ledger-note range while keeping a finite
            # tube; nonlinear descendants separately check curvature/radius.
            (left, right), min(value for _, value in local_spacing) * valid_tube_staff_spaces if local_spacing else 0.0,
            "NATIVE_DECLARED_UNIT" if declared_spacing is not None else "MEASURED" if spacing is not None else "NOT_COMPUTED_SINGLE_LINE",
        ))
    if not surfaces:
        raise ValueError("final SVG contains no supported staff surfaces")
    return tuple(surfaces)


def staff_coordinate(
    surface: StaffSurface, center_px: Point, *, stationary_endpoints_only: bool = False,
) -> dict[str, object]:
    if not surface.valid_x[0] <= center_px[0] <= surface.valid_x[1]:
        return {"status": "INVALID_OUTSIDE_STAFF_DOMAIN"}
    if not surface.local_spacing_px:
        return {"status": "NOT_COMPUTED_SINGLE_LINE"}
    frame = nearest_curve_frame(surface.centerline_px, center_px,
        stationary_endpoints_only=stationary_endpoints_only)
    if frame["status"] != "VALID":
        return frame
    spacing = y_at_x(surface.local_spacing_px, center_px[0])
    displacement = float(frame["signed_distance_px"])
    # Subtracting two frame coordinates and deriving spacing from adjacent
    # lines can round opposite ways on a closed boundary. Account only for
    # floating point roundoff, never a fraction of a pixel or a staff space.
    radius = surface.valid_normal_distance_px
    rounding = 16 * math.ulp(max(1., abs(center_px[1]), abs(displacement), radius))
    if abs(displacement) > radius + rounding:
        return {**frame, "status": "INVALID_OUTSIDE_VALID_TUBE"}
    return {
        **frame, "staff_surface_id": surface.surface_id,
        "display_staff_id": surface.display_staff_id, "local_spacing_px": spacing,
        "continuous_staff_spaces_above_center": displacement / spacing,
        "continuous_staff_step_above_center": 2 * displacement / spacing,
        "nearest_staff_step_above_center": round(2 * displacement / spacing),
        "step_is_geometric_not_pitch_inference": True,
    }


def staff_truth(
    index: StaffIndex, page_id: str, noteheads: Sequence[Mapping[str, Any]] = ()
) -> dict[str, Any]:
    surfaces = extract_staff_surfaces(index, page_id)
    aligned = []
    for notehead in noteheads:
        candidates = [surface for surface in surfaces
                      if surface.display_staff_id == notehead["display_staff_id"]
                      and notehead["measure_id"] in surface.source_measure_ids]
        if len(candidates) != 1:
            raise ValueError("notehead has ambiguous or missing displayed staff ownership")
        aligned.append({**notehead, "staff_coordinate": staff_coordinate(candidates[0], tuple(notehead["center_px"]))})
    return {
        "schema_version": "omr_staff_truth_core_v0", "page_id": page_id,
        "coordinate_space": "RASTER_PIXEL", "frames": PageFrames(index.root_viewbox, index.raster_size).as_mapping(),
        "latent_geometry_status": "FINAL_SVG_DERIVED", "visible_staff_ink": {"status": "NOT_COMPUTED"},
        "surfaces": [surface.as_mapping() for surface in surfaces], "notehead_staff_alignment": aligned,
        "scope": "variable_line_count_type_not_TAB_or_percussion_support",
    }
