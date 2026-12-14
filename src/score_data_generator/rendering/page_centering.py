"""Center a qualified, sufficient score body without stretching its music."""
import json
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.affine import numbers
from score_data_generator.geometry.frames import PageFrames
from .svg_index import SvgIndex

RECEIPT = "data-omr-page-body-centering"
POLICY = "capped-polyphony-common-band-centering-v1"
TAB_POLICY = "phrase-band-tab-common-band-centering-v1"
BAND_POLICY = "capped-phrase-band-common-band-centering-v1"


def _policy(score, engraving):
    policy = engraving.get("page_layout", {})
    if policy.get("profile") != "full_printable":
        return None
    musical = getattr(score, "musical", None)
    if (getattr(musical, "polyphony", None) is not None
            and policy.get("max_vertical_justification_per_mille") is not None):
        return POLICY
    rhythm = getattr(getattr(musical, "rhythm_section", None), "policy", None)
    tab = getattr(musical, "tablature", None)
    if (getattr(rhythm, "policy_id", None) == "band-rhythm-section-v2"
            and getattr(tab, "view_kind", None) == "tablature"):
        return TAB_POLICY
    if (getattr(rhythm, "policy_id", None) == "band-rhythm-section-v2"
            and getattr(score, "view_projection", None) is None
            and policy.get("max_vertical_justification_per_mille") is not None):
        return BAND_POLICY
    return None


def _index(payload, raster_size):
    box = numbers(ET.fromstring(payload).get("viewBox", ""))
    return SvgIndex(payload, raster_size or (round(box[2]), round(box[3])))


def _page(index, engraving, *, source=None):
    actual = {int(n.get("data-n")) for n in index.elements if n.get("class") == "measure"}
    pages = {s["page_number"] for s in engraving["systems"] if actual.intersection(s["measure_numbers"])}
    if len(pages) != 1:
        raise ValueError("PAGE_CENTERING_ACTUAL_SOURCE_PAGE")
    page = pages.pop()
    expected = {n for s in engraving["systems"] if s["page_number"] == page for n in s["measure_numbers"]}
    if source is not None:
        from score_data_generator.notation.document_context import printed_measure_starts
        expected=set(printed_measure_starts(source,sorted(expected),engraving))
    if actual != expected:
        raise ValueError("PAGE_CENTERING_ACTUAL_SOURCE_MEASURES")
    return page


def _observe(index, score, engraving):
    # One shared observer determines the band definition and all fill limits.
    # The unmodified page has no centering receipt, so extraction validation
    # cannot recursively request another centering decision.
    from score_data_generator.visual.extraction import extract_visual
    from score_data_generator.geometry.pitch_alignment import staff_truth
    from score_data_generator.geometry.page_occupancy import measure_page_occupancy
    page = _page(index, engraving, source=score.as_mapping() if hasattr(score,'as_mapping') else score)
    truth = extract_visual(index, score, engraving, page)
    visual = truth["visual_truth"]
    staff = staff_truth(index, visual["page_id"], score, truth["noteheads"], visual_truth=visual, engraving=engraving)
    actual = measure_page_occupancy(score.as_mapping(), engraving, visual, staff)
    return page, actual


def _proposal(index, score, engraving):
    page, actual = _observe(index, score, engraving)
    if actual["debt_reasons"] != ["EXCESSIVE_TRAILING_BLANK_STRIP"]:
        return None
    vertical = actual["vertical"]
    delta = (vertical["trailing_blank_px"] - vertical["leading_blank_px"]) / 2
    rectangle = actual["printable_rectangle_px"]
    systems = [n for n in index.elements if n.get("class") == "system"]
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    transforms = []
    for ordinal, node in enumerate(systems, 1):
        matrix = frame @ index.matrices[node]
        if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.d <= 0:
            raise ValueError("PAGE_CENTERING_AXIS_ALIGNED_NATIVE_SYSTEM_REQUIRED")
        # Move the full system, including labels, but make the decision from
        # source-owned music. All visible system ink must still fit the page.
        shapes = [s for s in index.descendant_shapes(node) if s.visible]
        if not shapes or any(frame.apply(0, s.bbox[1])[1] + delta < rectangle[1] - 1e-7
                or frame.apply(0, s.bbox[3])[1] + delta > rectangle[3] + 1e-7 for s in shapes):
            return None
        transforms.append({"native_system_number": ordinal, "original_transform": node.get("transform"),
            "local_dy": delta / matrix.d})
    if delta <= 0 or not transforms:
        return None
    return {"policy_id": _policy(score, engraving), "score_sha256": canonical_sha256(score.as_mapping()),
        "engraving_sha256": canonical_sha256(engraving), "page_no": page,
        "measurement_policy": actual["measurement_policy"], "original_vertical": vertical,
        "printable_rectangle_px": rectangle, "dy_clean_px": delta, "systems": transforms}


def _apply(index, receipt):
    systems = [n for n in index.elements if n.get("class") == "system"]
    for node, row in zip(systems, receipt["systems"]):
        original = row["original_transform"]
        node.set("transform", ((original + " ") if original else "") + f"translate(0,{row['local_dy']:.12g})")
    index.root.set(RECEIPT, json.dumps(receipt, sort_keys=True, separators=(",", ":")))


def finalize_page_centering(payload, score, engraving, raster_size=None):
    if _policy(score, engraving) is None:
        return payload
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        raise ValueError("PAGE_CENTERING_REQUIRES_NATIVE_INPUT")
    receipt = _proposal(index, score, engraving)
    if receipt is None:
        return payload
    _apply(index, receipt)
    return ET.tostring(index.root, encoding="utf-8", xml_declaration=True)


def validate_page_centering(index, score, engraving, page_no):
    raw = index.root.get(RECEIPT)
    if raw is None:
        return
    if _policy(score, engraving) is None:
        raise ValueError("PAGE_CENTERING_RECEIPT_SCOPE")
    try:
        receipt = json.loads(raw)
        root = ET.fromstring(ET.tostring(index.root))
        del root.attrib[RECEIPT]
        systems = [n for n in root.iter() if n.get("class") == "system"]
        if receipt["page_no"] != page_no or len(systems) != len(receipt["systems"]):
            raise ValueError("PAGE_CENTERING_RECEIPT_PAGE_OR_SYSTEMS")
        actual_transforms = [n.get("transform") for n in systems]
        for node, row in zip(systems, receipt["systems"]):
            original = row["original_transform"]
            if original is None:
                node.attrib.pop("transform", None)
            else:
                node.set("transform", original)
        native = _index(ET.tostring(root), index.raster_size)
        expected = _proposal(native, score, engraving)
        if expected != receipt:
            raise ValueError("PAGE_CENTERING_RECEIPT_ACTUAL_RECOMPUTATION")
        _apply(native, expected)
        if actual_transforms != [n.get("transform") for n in native.elements if n.get("class") == "system"]:
            raise ValueError("PAGE_CENTERING_RECEIPT_SYSTEM_TRANSFORMS")
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("PAGE_CENTERING_INVALID_RECEIPT") from exc
