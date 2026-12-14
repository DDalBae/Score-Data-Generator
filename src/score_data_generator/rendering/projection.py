"""Stable SVG and decoded-pixel comparators."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

NON_GEOMETRY_ROOT_ATTRIBUTES = {
    "data-v9-finalized-at",
    "data-v9-finalizer-engine",
    "data-v9-finalizer-contracts",
}


def _local(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def structural_svg_digest(payload: bytes) -> str:
    """Normalize generated IDs while retaining the complete ordered SVG tree."""

    root = ET.fromstring(payload)
    elements = list(root.iter())
    identities: list[str] = []
    for element in elements:
        for key in ("id", "data-id"):
            value = element.attrib.get(key)
            if value and value not in identities:
                identities.append(value)
    mapping = {value: f"v{index:06d}" for index, value in enumerate(identities)}
    pattern = re.compile("|".join(re.escape(key) for key in sorted(mapping, key=len, reverse=True)))

    def normalize(value: str) -> str:
        return pattern.sub(lambda match: mapping[match.group(0)], value) if mapping else value

    rows: list[object] = []
    for element in elements:
        attrs = []
        for name, value in sorted(element.attrib.items()):
            local = _local(name)
            if element is root and local in NON_GEOMETRY_ROOT_ATTRIBUTES:
                continue
            attrs.append((local, normalize(value)))
        rows.append((_local(element.tag), attrs, normalize((element.text or "").strip()), normalize((element.tail or "").strip())))
    encoded = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def pixel_digest(path: Path) -> dict[str, object]:
    from PIL import Image

    image = Image.open(path).convert("RGB")
    return {
        "width": image.width,
        "height": image.height,
        "mode": image.mode,
        "pixel_sha256": hashlib.sha256(image.tobytes()).hexdigest(),
    }
