"""Small namespace-aware semantic projection for the R0 MEI contract."""

from __future__ import annotations

from collections.abc import Iterable
from xml.etree import ElementTree as ET

XML_ID = "{http://www.w3.org/XML/1998/namespace}id"


def _local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _int_attr(element: ET.Element, name: str, default: int) -> int:
    raw = element.attrib.get(name)
    return int(raw) if raw not in (None, "") else default


def _event_rows(measure: ET.Element, page_no: int) -> Iterable[dict[str, object]]:
    measure_id = measure.attrib.get(XML_ID, "")
    parents = {child: parent for parent in measure.iter() for child in parent}
    for event in measure.iter():
        kind = _local(event)
        if kind not in {"note", "rest", "mRest"}:
            continue
        parent = parents.get(event)
        chord = parent if parent is not None and _local(parent) == "chord" else None
        staff = next((node for node in _ancestors(event, parents) if _local(node) == "staff"), None)
        layer = next((node for node in _ancestors(event, parents) if _local(node) == "layer"), None)
        duration = event.attrib.get("dur") or (chord.attrib.get("dur") if chord is not None else None)
        dots = event.attrib.get("dots") or (chord.attrib.get("dots") if chord is not None else None)
        yield {
            "page_no": page_no,
            "event_id": event.attrib.get(XML_ID),
            "measure_id": measure_id,
            "staff_index": _int_attr(staff, "n", 1) if staff is not None else 1,
            "voice": _int_attr(layer, "n", 1) if layer is not None else 1,
            "event_kind": "rest" if kind in {"rest", "mRest"} else "note",
            "pitch_pname": event.attrib.get("pname"),
            "pitch_oct": int(event.attrib["oct"]) if event.attrib.get("oct") else None,
            "accidental": event.attrib.get("accid"),
            "duration": duration,
            "dots": int(dots or 0),
            "chord_id": chord.attrib.get(XML_ID) if chord is not None else None,
        }


def _ancestors(element: ET.Element, parents: dict[ET.Element, ET.Element]) -> Iterable[ET.Element]:
    current = parents.get(element)
    while current is not None:
        yield current
        current = parents.get(current)


def event_projection(mei_bytes: bytes) -> dict[str, object]:
    """Return ordered event identity grouped by encoded MEI page breaks."""

    root = ET.fromstring(mei_bytes)
    section = next((element for element in root.iter() if _local(element) == "section"), None)
    if section is None:
        raise ValueError("MEI section is missing")
    page_no = 1
    pages: dict[int, list[dict[str, object]]] = {}
    for child in list(section):
        kind = _local(child)
        if kind == "pb":
            page_no += 1
            continue
        if kind != "measure":
            continue
        pages.setdefault(page_no, []).extend(_event_rows(child, page_no))
    return {
        "schema_version": "omr_composition_ir_v1",
        "score_id": "score_000000",
        "seed": 920001,
        "pages": [
            {"page_no": number, "events": rows}
            for number, rows in sorted(pages.items())
        ],
    }

