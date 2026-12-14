"""Small SVG affine primitives; no renderer or oracle runtime dependency."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from xml.etree.ElementTree import Element

_NUMBER = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
_FUNCTION = re.compile(r"([A-Za-z]+)\s*\(([^)]*)\)")


@dataclass(frozen=True)
class Affine2D:
    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    e: float = 0.0
    f: float = 0.0

    def __post_init__(self) -> None:
        if not all(math.isfinite(value) for value in self.as_tuple()):
            raise ValueError("non-finite affine matrix")

    def as_tuple(self) -> tuple[float, ...]:
        return self.a, self.b, self.c, self.d, self.e, self.f

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f

    def compose(self, other: Affine2D) -> Affine2D:
        """Return self @ other: apply other first, then self."""
        return Affine2D(
            self.a * other.a + self.c * other.b,
            self.b * other.a + self.d * other.b,
            self.a * other.c + self.c * other.d,
            self.b * other.c + self.d * other.d,
            self.a * other.e + self.c * other.f + self.e,
            self.b * other.e + self.d * other.f + self.f,
        )

    def __matmul__(self, other: Affine2D) -> Affine2D:
        return self.compose(other)

    def inverse(self) -> Affine2D:
        determinant = self.a * self.d - self.b * self.c
        if abs(determinant) < 1e-15:
            raise ValueError("singular affine matrix")
        return Affine2D(
            self.d / determinant,
            -self.b / determinant,
            -self.c / determinant,
            self.a / determinant,
            (self.c * self.f - self.d * self.e) / determinant,
            (self.b * self.e - self.a * self.f) / determinant,
        )


def numbers(text: str) -> tuple[float, ...]:
    if re.sub(_NUMBER, "", text).strip(" ,\t\r\n"):
        raise ValueError(f"unsupported SVG numeric sequence: {text[:80]}")
    result = tuple(float(token) for token in re.findall(_NUMBER, text))
    if not all(math.isfinite(value) for value in result):
        raise ValueError("non-finite SVG number")
    return result


def parse_transform(text: str | None) -> Affine2D:
    result = Affine2D()
    remaining = text or ""
    for match in _FUNCTION.finditer(remaining):
        name, raw = match.groups()
        args = numbers(raw)
        name = name.lower()
        if name == "matrix" and len(args) == 6:
            transform = Affine2D(*args)
        elif name == "translate" and len(args) in (1, 2):
            transform = Affine2D(e=args[0], f=args[1] if len(args) == 2 else 0.0)
        elif name == "scale" and len(args) in (1, 2):
            transform = Affine2D(a=args[0], d=args[-1])
        elif name == "rotate" and len(args) in (1, 3):
            radians = math.radians(args[0])
            cosine, sine = math.cos(radians), math.sin(radians)
            transform = Affine2D(cosine, sine, -sine, cosine)
            if len(args) == 3:
                transform = (
                    Affine2D(e=args[1], f=args[2])
                    @ transform
                    @ Affine2D(e=-args[1], f=-args[2])
                )
        elif name in ("skewx", "skewy") and len(args) == 1:
            tangent = math.tan(math.radians(args[0]))
            transform = Affine2D(c=tangent) if name == "skewx" else Affine2D(b=tangent)
        else:
            raise ValueError(f"unsupported SVG transform: {name}/{len(args)}")
        result = result @ transform
    if _FUNCTION.sub("", remaining).strip(" ,\t\r\n"):
        raise ValueError("malformed SVG transform")
    return result


def _length(text: str | None, default: float, reference: float) -> float:
    if text is None:
        return default
    value = text.strip()
    if value.endswith("%"):
        return float(value[:-1]) * reference / 100.0
    if value.endswith("px"):
        value = value[:-2]
    parsed = numbers(value)
    if len(parsed) != 1:
        raise ValueError("SVG length requires one supported scalar")
    return parsed[0]


def viewport_dimensions(
    element: Element, parent_viewport: tuple[float, float]
) -> tuple[float, float]:
    width, height = parent_viewport
    result = (
        _length(element.get("width"), width, width),
        _length(element.get("height"), height, height),
    )
    if min(result) <= 0 or not all(math.isfinite(value) for value in result):
        raise ValueError("invalid nested SVG viewport")
    return result


def nested_svg_matrix(
    element: Element, parent_viewport: tuple[float, float]
) -> Affine2D:
    """Map a nested SVG viewBox into its parent's current user coordinates."""
    parent_width, parent_height = parent_viewport
    x = _length(element.get("x"), 0.0, parent_width)
    y = _length(element.get("y"), 0.0, parent_height)
    if element.get("viewBox") is None:
        return Affine2D(e=x, f=y)
    viewbox = numbers(element.get("viewBox", ""))
    if len(viewbox) != 4 or min(viewbox[2:]) <= 0:
        raise ValueError("invalid nested SVG viewBox")
    vx, vy, vw, vh = viewbox
    width, height = viewport_dimensions(element, parent_viewport)
    sx, sy = width / vw, height / vh
    aspect = element.get("preserveAspectRatio", "xMidYMid meet").split()
    if aspect and aspect[0] != "none":
        alignment = aspect[0]
        if alignment not in {
            "xMinYMin", "xMidYMin", "xMaxYMin", "xMinYMid", "xMidYMid",
            "xMaxYMid", "xMinYMax", "xMidYMax", "xMaxYMax",
        } or len(aspect) > 2 or (len(aspect) == 2 and aspect[1] not in {"meet", "slice"}):
            raise ValueError("unsupported SVG aspect ratio")
        scale = max(sx, sy) if len(aspect) == 2 and aspect[1] == "slice" else min(sx, sy)
        x += (width - vw * scale) * {"Min": 0.0, "Mid": 0.5, "Max": 1.0}[alignment[1:4]]
        y += (height - vh * scale) * {"Min": 0.0, "Mid": 0.5, "Max": 1.0}[alignment[5:8]]
        sx = sy = scale
    return Affine2D(e=x, f=y) @ Affine2D(a=sx, d=sy) @ Affine2D(e=-vx, f=-vy)
