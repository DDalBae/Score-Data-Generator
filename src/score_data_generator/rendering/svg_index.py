"""One final-SVG parse shared by active visual and staff extractors."""

from __future__ import annotations

import math
import re
import hashlib
from dataclasses import dataclass
from functools import lru_cache
from xml.etree import ElementTree as ET

from score_data_generator.geometry.affine import Affine2D, nested_svg_matrix, numbers, parse_transform

GEOMETRY_TAGS = frozenset({"path", "rect", "line", "polyline", "polygon", "circle", "ellipse", "use", "text", "tspan"})


def local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def box_points(box: tuple[float, float, float, float]) -> tuple[tuple[float, float], ...]:
    x1, y1, x2, y2 = box
    return (x1, y1), (x2, y1), (x2, y2), (x1, y2)


def points_box(points: tuple[tuple[float, float], ...]) -> tuple[float, float, float, float]:
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


@lru_cache(maxsize=8192)
def path_points(data: str) -> tuple[tuple[float, float], ...]:
    if not re.search("[CcQqSsTtAa]", data):
        return _line_path_points(data)
    from svgpathtools import parse_path

    path = parse_path(data)
    if not path:
        return ()
    x1, x2, y1, y2 = path.bbox()
    return box_points((float(x1), float(y1), float(x2), float(y2)))


def _line_path_points(data: str) -> tuple[tuple[float, float], ...]:
    """Parse exact linear SVG commands without any optional dependency."""
    token_pattern = r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
    if re.sub(token_pattern, "", data).strip(" ,\t\r\n"):
        raise ValueError("malformed linear SVG path")
    tokens = re.findall(token_pattern, data)
    cursor, start = (0.0, 0.0), (0.0, 0.0)
    command = None
    result = []
    position = 0
    while position < len(tokens):
        if tokens[position].isalpha():
            command = tokens[position]
            position += 1
        if command is None or command.lower() not in {"m", "l", "h", "v", "z"}:
            raise ValueError("unsupported linear SVG command")
        kind = command.lower()
        if kind == "z":
            result.extend((cursor, start))
            cursor = start
            command = None
            continue
        count = 2 if kind in {"m", "l"} else 1
        raw = tokens[position:position + count]
        if len(raw) != count or any(value.isalpha() for value in raw):
            raise ValueError("incomplete linear SVG path command")
        values = tuple(float(value) for value in raw)
        position += count
        relative = command.islower()
        if kind in {"m", "l"}:
            point = (cursor[0] + values[0], cursor[1] + values[1]) if relative else values
        elif kind == "h":
            point = (cursor[0] + values[0] if relative else values[0], cursor[1])
        else:
            point = (cursor[0], cursor[1] + values[0] if relative else values[0])
        if kind == "m":
            result.append(point)
            start = point
            command = "l" if relative else "L"
        else:
            result.extend((cursor, point))
        cursor = point
    return tuple(result)


def local_points(element: ET.Element) -> tuple[tuple[float, float], ...]:
    tag, attr = local_name(element), element.attrib
    if tag == "path":
        return path_points(attr.get("d", ""))
    if tag == "rect":
        x, y = float(attr.get("x", 0)), float(attr.get("y", 0))
        return box_points((x, y, x + float(attr.get("width", 0)), y + float(attr.get("height", 0))))
    if tag == "line":
        return ((float(attr.get("x1", 0)), float(attr.get("y1", 0))),
                (float(attr.get("x2", 0)), float(attr.get("y2", 0))))
    if tag in {"polyline", "polygon"}:
        values = numbers(attr.get("points", ""))
        if len(values) % 2:
            raise ValueError("SVG point list has an odd scalar count")
        return tuple(zip(values[::2], values[1::2]))
    if tag in {"circle", "ellipse"}:
        x, y = float(attr.get("cx", 0)), float(attr.get("cy", 0))
        rx, ry = float(attr.get("rx", attr.get("r", 0))), float(attr.get("ry", attr.get("r", 0)))
        return box_points((x - rx, y - ry, x + rx, y + ry))
    return ()


@dataclass(frozen=True)
class SvgShape:
    element: ET.Element
    node_number: int
    shape_number: int
    points: tuple[tuple[float, float], ...]
    bbox: tuple[float, float, float, float] | None
    visible: bool


class SvgIndex:
    def __init__(self, payload: bytes, raster_size: tuple[int, int]):
        if b"<!doctype" in payload.lower() or b"<!entity" in payload.lower():
            raise ValueError("SVG external declarations are forbidden")
        self.root = ET.fromstring(payload)
        self.payload_sha256 = hashlib.sha256(payload).hexdigest()
        self.elements = tuple(self.root.iter())
        self.parents = {child: parent for parent in self.elements for child in parent}
        self.by_id: dict[str, ET.Element] = {}
        source_rows: dict[str, list[ET.Element]] = {}
        self.node_numbers = {element: i + 1 for i, element in enumerate(self.elements)}
        declared_ids: set[str] = set()
        for element in self.elements:
            declared = element.get("id")
            if declared:
                if declared in declared_ids:
                    raise ValueError("duplicate SVG definition identity")
                declared_ids.add(declared)
            for attr in ("id", "data-id"):
                identity = element.get(attr)
                if identity:
                    # Spanning controls can repeat data-id across systems.
                    self.by_id.setdefault(identity, element)
            source_id = element.get("data-id")
            if source_id:
                source_rows.setdefault(source_id, []).append(element)
        # XML definitions are unique; semantic controls may have many rendered
        # instances. Modern consumers must use all instances, not by_id's
        # historical first-instance compatibility lookup.
        self.by_source_id = {key: tuple(rows) for key, rows in source_rows.items()}
        self.root_viewbox = numbers(self.root.get("viewBox", ""))
        if len(self.root_viewbox) != 4 or min(self.root_viewbox[2:]) <= 0:
            raise ValueError("final SVG requires a positive explicit viewBox")
        self.raster_size = raster_size
        self.matrices: dict[ET.Element, Affine2D] = {}
        self.hidden: dict[ET.Element, bool] = {}
        self.in_defs: dict[ET.Element, bool] = {}
        self._walk(self.root, Affine2D(), self.root_viewbox[2:], False, False)
        self._definition_cache: dict[ET.Element, tuple[tuple[float, float], ...]] = {}
        shapes = []
        for element in self.elements:
            if local_name(element) not in GEOMETRY_TAGS:
                continue
            points = self._shape_points(element)
            box = points_box(points) if points else None
            if box is not None and (box[2] <= box[0] or box[3] <= box[1]):
                matrix = self.matrices[element]
                stroke = float(element.get("stroke-width", 1))
                scale = max(math.hypot(matrix.a, matrix.b), math.hypot(matrix.c, matrix.d))
                margin = max(1e-6, stroke * scale / 2)
                box = box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin
            shapes.append(SvgShape(element, self.node_numbers[element], len(shapes) + 1,
                                   points, box, bool(points) and not self.hidden[element] and not self.in_defs[element]))
        self.shapes = tuple(shapes)
        self.shape_by_element = {shape.element: shape for shape in shapes}

    def _walk(self, element: ET.Element, parent_matrix: Affine2D,
              viewport: tuple[float, float], hidden: bool, in_defs: bool) -> None:
        matrix = parse_transform(element.get("transform"))
        child_viewport = viewport
        if local_name(element) == "svg" and element is not self.root:
            matrix = matrix @ nested_svg_matrix(element, viewport)
            if element.get("viewBox"):
                child_viewport = numbers(element.get("viewBox", ""))[2:]
        self.matrices[element] = parent_matrix @ matrix
        hidden = hidden or element.get("visibility") == "hidden" or "display:none" in element.get("style", "").replace(" ", "")
        in_defs = in_defs or local_name(element) in {"defs", "symbol"}
        self.hidden[element], self.in_defs[element] = hidden, in_defs
        for child in element:
            self._walk(child, self.matrices[element], child_viewport, hidden, in_defs)

    def _definition_points(self, element: ET.Element, matrix: Affine2D,
                           seen: frozenset[ET.Element]) -> tuple[tuple[float, float], ...]:
        if element in seen:
            raise ValueError("cyclic SVG definition")
        matrix = matrix @ parse_transform(element.get("transform"))
        points = tuple(matrix.apply(*point) for point in local_points(element))
        for child in element:
            points += self._definition_points(child, matrix, seen | {element})
        return points

    def _shape_points(self, element: ET.Element) -> tuple[tuple[float, float], ...]:
        matrix = self.matrices[element]
        if local_name(element) == "use":
            href = element.get("href") or element.get("{http://www.w3.org/1999/xlink}href", "")
            if not href.startswith("#") or href[1:] not in self.by_id:
                raise ValueError("SVG use has no local definition")
            definition = self.by_id[href[1:]]
            if definition not in self._definition_cache:
                self._definition_cache[definition] = self._definition_points(definition, Affine2D(), frozenset())
            points = self._definition_cache[definition]
            matrix = matrix @ Affine2D(e=float(element.get("x", 0)), f=float(element.get("y", 0)))
        else:
            points = local_points(element)
        return tuple(matrix.apply(*point) for point in points)

    def ancestor(self, element: ET.Element, class_name: str) -> ET.Element | None:
        cursor: ET.Element | None = element
        while cursor is not None:
            if class_name in cursor.get("class", "").split() or class_name in cursor.get("data-class", "").split():
                return cursor
            cursor = self.parents.get(cursor)
        return None

    def descendant_shapes(self, element: ET.Element) -> tuple[SvgShape, ...]:
        descendants = set(element.iter())
        return tuple(shape for shape in self.shapes if shape.visible and shape.element in descendants)

    def source_instances(self, identity: str) -> tuple[ET.Element, ...]:
        """All non-diagnostic native fragments for one semantic source ID."""
        return tuple(element for element in self.by_source_id.get(identity, ())
                     if not self.hidden[element] and not self.in_defs[element])
