"""Small read-only primitives for prepublication sample quality checks."""

from __future__ import annotations

import io
import math
from pathlib import Path

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.contracts.json_codec import parse_json_strict
from score_data_generator.execution.outcomes import CandidateRejected
from score_data_generator.filesystem.safety import read_regular


def require(condition: bool, reason: str, detail: str = "") -> None:
    if not condition:
        raise CandidateRejected(reason, detail)


def same(actual, expected, reason: str) -> None:
    require(canonical_json_bytes(actual) == canonical_json_bytes(expected), reason)


def payload(path: Path) -> bytes:
    require(path.exists() or path.is_symlink(), "MISSING_REQUIRED_ROLE", str(path.name))
    return read_regular(path, "candidate role")[0]


def record(path: Path):
    return parse_json_strict(payload(path))


def png(path: Path, size=None, *, mode: str = "RGB"):
    from PIL import Image

    with Image.open(io.BytesIO(payload(path))) as image:
        require(image.format == "PNG" and image.mode == mode, "IMAGE_FORMAT_OR_MODE_MISMATCH", str(path.name))
        require(size is None or image.size == tuple(size), "IMAGE_FRAME_MISMATCH", str(path.name))
        require(image.width * image.height <= 16_000_000, "IMAGE_BUDGET_EXCEEDED")
        image.load()
        return image.copy()


def finite_geometry(value, *, frame: str) -> None:
    from score_data_generator.degradation.geometry_v1 import GEOMETRY_KINDS

    require(isinstance(value, dict) and value.get("kind") in GEOMETRY_KINDS, "UNKNOWN_GEOMETRY_KIND")
    require(value.get("frame") == frame, "GEOMETRY_FRAME_MISMATCH")
    if value["kind"] == "NOT_COMPUTED":
        return
    box = value.get("bbox_xyxy")
    require(isinstance(box, (list, tuple)) and len(box) == 4
            and all(type(x) in {int, float} and math.isfinite(x) for x in box), "INVALID_GEOMETRY_BBOX")
    require(box[0] <= box[2] and box[1] <= box[3], "INVALID_GEOMETRY_BBOX")
    if value["kind"] == "conservative_envelope":
        require(value.get("outline_status", "NOT_COMPUTED") == "NOT_COMPUTED", "ENVELOPE_MISLABELED_AS_OUTLINE")
    for point in value.get("points", []):
        require(len(point) == 2 and all(type(x) in {int, float} and math.isfinite(x) for x in point), "INVALID_GEOMETRY_POINT")
