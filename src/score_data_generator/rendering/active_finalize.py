"""Active, MEI-owned finalization of native Verovio SVG.

The initial-definition IDs use the documented frozen identity algorithm, not
stored reference bytes. Visible notation geometry is never synthesized here.
"""

from __future__ import annotations

import hashlib
import json
from xml.etree import ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"


def _identity(prefix: str, value: dict[str, object]) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode()
    return prefix + "_" + hashlib.sha256(encoded).hexdigest()[:24]


def _definition_metadata(mei: ET.Element) -> dict[str, dict[str, str]]:
    def first(name: str) -> ET.Element:
        return next(node for node in mei.iter() if node.tag.rsplit("}", 1)[-1] == name)

    scoredef, staffdef, measure = first("scoreDef"), first("staffDef"), first("measure")
    score = first("score")
    score_id = score.attrib[XML_ID].removeprefix("score_")
    if not score_id.startswith("score_"):
        score_id = score.attrib[XML_ID]
    scoredef_id, staffdef_id, measure_id = (
        node.attrib[XML_ID] for node in (scoredef, staffdef, measure)
    )
    # The scoreDef's stable ID owns the score name even when score itself has
    # the legacy MEI container spelling score_score_000000.
    score_id = scoredef_id.removeprefix("scoredef_")
    staff_index = int(staffdef.attrib["n"])
    transaction = {
        "score_id": score_id, "definition_phase": "initial",
        "measure_xml_id": measure_id, "measure_index": int(measure.attrib["n"]),
        "scoredef_xml_id": scoredef_id, "staffdef_xml_ids": [staffdef_id],
    }
    attrs = {**scoredef.attrib, **staffdef.attrib}
    payloads = {
        "clef": {key: attrs.get(key) for key in
                 ("clef.shape", "clef.line", "clef.dis", "clef.dis.place")},
        "key": {"key.sig": attrs.get("key.sig")},
        "meter": {key: attrs[key] for key in
                  ("meter.count", "meter.unit", "meter.sym") if attrs.get(key)},
    }
    result = {}
    for kind, payload in payloads.items():
        if kind == "key" and payload["key.sig"] in (None, "0"):
            continue
        if kind == "clef" and not payload["clef.shape"]:
            continue
        if not payload:
            continue
        component = {
            "definition_phase": "initial", "measure_xml_id": measure_id,
            "staff_index": staff_index, "component_kind": kind, "payload": payload,
        }
        result[{"clef": "clef", "key": "keySig", "meter": "meterSig"}[kind]] = {
            "data-v9-native-terminal-receipt-id": _identity("definition_receipt", transaction),
            "data-v9-native-terminal-kind": "definition_" + kind,
            "data-v9-native-terminal-occurrence-id": _identity("definition_component", component),
            "data-v9-source-xml-ids": json.dumps(
                [scoredef_id, staffdef_id, measure_id], separators=(",", ":")
            ),
        }
    return result


def finalize_svg(raw_svg: str, mei: ET.Element, page_no: int) -> bytes:
    """Hide diagnostics and attach identities derived from actual MEI owners."""
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    root = ET.fromstring(raw_svg)
    parents = {child: parent for parent in root.iter() for child in parent}
    for element in tuple(root.iter()):
        if element.attrib.get("data-class") in {"pgHead", "pgFoot"}:
            parent = parents.get(element)
            if parent is not None:
                parent.remove(element)
    for element in tuple(root.iter()):
        classes = set(element.attrib.get("class", "").split())
        if not classes.intersection({"bounding-box", "content-bounding-box"}):
            continue
        cursor = element
        text_owned = False
        while cursor in parents:
            cursor = parents[cursor]
            if cursor.tag.rsplit("}", 1)[-1] in {"text", "tspan"}:
                text_owned = True
        if text_owned or element.attrib.get("data-class") in {"text", "rend", "num"}:
            parent = parents.get(element)
            if parent is not None and element in parent:
                parent.remove(element)
            continue
        style = element.attrib.get("style", "")
        if "display" not in style:
            style = (style + ";" if style else "") + "display:none"
        element.set("style", style)
        element.set("visibility", "hidden")
        element.set("data-v9-finalizer-hidden-diagnostic", "true")
    if page_no == 1:
        for class_name, metadata in _definition_metadata(mei).items():
            nodes = [node for node in root.iter()
                     if node.attrib.get("class") == class_name]
            if not nodes:
                raise ValueError(f"initial definition is not rendered: {class_name}")
            nodes[0].attrib.update(metadata)
    root.set("data-v9-finalizer-engine", "omr_active_core_v0")
    root.set("data-v9-finalizer-contracts", "omr_active_finalizer_v1")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
