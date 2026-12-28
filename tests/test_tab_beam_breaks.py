"""A TAB split must survive both conversion and independent page inspection."""
from copy import deepcopy
from types import SimpleNamespace as NS
from xml.etree import ElementTree as ET

import pytest

from score_data_generator.dataset.tab_beams import validate_breaks, validate_mei_breaks
from score_data_generator.mei.general import _node
from score_data_generator.mei.tablature import tab_event


def _source():
    return {"relations": [{"kind": "beam", "relation_id": "b", "event_ids": ["a", "b_evt", "c", "d"],
            "beam_levels": [2, 2, 2, 2],
            "breaks": [{"after_event_id": "b_evt", "remaining_levels": 1}]}]}


def _document():
    root = ET.Element("music")
    beam = _node(root, "beam", "b")
    score = NS(musical=NS(tablature=NS(assignments=[])))
    for identity in _source()["relations"][0]["event_ids"]:
        event = NS(kind="note", event_id=identity, notes=[], notated_duration=NS(base=16, dots=0))
        tab_event(beam, score, event, _node, breaksec=1 if identity == "b_evt" else None)
    return ET.fromstring(ET.tostring(root))


def test_tab_group_owns_the_declared_break_even_when_grouped():
    source = _source()
    doc = _document()
    validate_mei_breaks(source, doc, ())
    marked, = doc.findall(".//tabGrp[@breaksec]")
    assert marked.get("corresp") == "#b_evt" and marked.get("breaksec") == "1"
    marked.attrib.pop("breaksec")
    with pytest.raises(ValueError, match="TAB_MEI_BEAM_BREAKS"):
        validate_mei_breaks(source, doc, ())
    doc.find(".//tabGrp").set("breaksec", "1")
    with pytest.raises(ValueError, match="TAB_MEI_BEAM_BREAK_OWNER"):
        validate_mei_breaks(source, doc, ())
    corrupt = _document()
    corrupt.find(".//tabGrp").set("corresp", "#b_evt")
    with pytest.raises(ValueError, match="TAB_MEI_BEAM_BINDING"):
        validate_mei_breaks(source, corrupt, ())
    validate_mei_breaks(source, ET.Element("music"), ["b"])


def _visual(source):
    beam, = source["relations"]
    ids = beam["event_ids"]
    fragment = {"shape_numbers": [0, 1, 2], "beam_level_measurements":
        [{"event_id": i, "observed_levels": 2} for i in ids],
        "beam_break_measurements": [dict(beam["breaks"][0], observed_remaining_levels=1)]}
    row = {"relation_id": "b", "kind": "beam", "event_ids": ids, "beam_levels": beam["beam_levels"],
           "beam_breaks": beam["breaks"], "fragments": [fragment]}
    bars = [{"class_key": "beam", "source_svg_id": "b", "relation_ids": ["b"],
             "source_shape_number": number, "geometry": {"kind": "polygon", "frame": "CLEAN_PX",
             "points": [[x, y], [u, y], [u, y + 1], [x, y + 1]]}}
            for number, (x, u, y) in enumerate([(-1, 31, 0), (-1, 11, 3), (19, 31, 3)])]
    stems = [{"class_key": "stem", "semantic_event_ids": [identity], "relation_ids": ["b"],
              "geometry": {"kind": "polyline", "frame": "CLEAN_PX", "points": [[x, 0], [x, 10]]}}
             for identity, x in zip(ids, range(0, 40, 10), strict=True)]
    return {"objects": bars + stems, "relations": [row]}


def test_tab_beam_reader_uses_geometry_not_just_counts_or_a_pass_record():
    source = _source()
    page = source["relations"][0]["event_ids"]
    visual = _visual(source)
    validate_breaks(source, visual, page, represented=(), captured=False)
    validate_breaks(source, {"objects": [], "relations": []}, ["other"], represented=(), captured=False)
    validate_breaks(source, {"objects": [], "relations": []}, page, represented=["b"], captured=False)
    joined = deepcopy(visual)
    for p in joined["objects"][1]["geometry"]["points"]:
        if p[0] == 11:
            p[0] = 19
    with pytest.raises(ValueError, match="TAB_BEAM_SPLIT_GEOMETRY"):
        validate_breaks(source, joined, page, represented=(), captured=False)
    missing = deepcopy(visual)
    missing["objects"][-1]["geometry"]["points"] = [[34, 0], [34, 10]]
    with pytest.raises(ValueError, match="TAB_BEAM_STEM_LEVELS"):
        validate_breaks(source, missing, page, represented=(), captured=False)
    swapped = deepcopy(visual)
    swapped["objects"][-1]["semantic_event_ids"] = ["a"]
    with pytest.raises(ValueError, match="TAB_BEAM_STEM_OWNER"):
        validate_breaks(source, swapped, page, represented=(), captured=False)
    stale = deepcopy(visual)
    stale["relations"][0]["fragments"][0]["beam_break_measurements"] = []
    with pytest.raises(ValueError, match="TAB_BEAM_MEASUREMENTS"):
        validate_breaks(source, stale, page, represented=(), captured=True)
