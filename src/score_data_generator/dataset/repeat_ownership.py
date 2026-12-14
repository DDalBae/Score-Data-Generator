"""Identify repeat-carrier claims without inferring ownership from an ID prefix.

The individual REP1/REP2 readers establish ownership against source relations,
fragment inventories, visual objects, and alignment links. This predicate only
ensures that an incomplete or forged claim cannot escape those readers.
"""

_CLASSES = {"measure_repeat", "measure_repeat_number", "beat_repeat"}
_OWNERS = {"printed_measure_repeat", "printed_beat_repeat"}
_ONTOLOGIES = {"omr.visual.v1/" + value for value in _CLASSES}


def claims_repeat_ink(row, source_repeat_ids=()):
    return (type(row) is dict and (
        "repeat_id" in row or row.get("class_key") in _CLASSES
        or row.get("owner_kind") in _OWNERS
        or row.get("ontology_id") in _ONTOLOGIES
        or row.get("source_svg_id") in source_repeat_ids))


def validate_captured_carrier_metadata(clean, captured, message):
    """Replay the producer's deterministic clipping label for carrier ink."""
    from .contract import require

    require("visibility" in clean and set(captured) == set(clean) | {"clean_visibility"}
        and all(captured.get(key) == value for key, value in clean.items()
            if key not in {"geometry", "visibility"}), message)
    clipping = captured.get("geometry", {}).get("clipping")
    expected = ("OUTSIDE_PAGE" if clipping == "OUTSIDE_PAGE" else
        "PARTIALLY_CLIPPED" if clipping == "CLIPPED" else clean["visibility"])
    require(captured.get("clean_visibility") == clean["visibility"]
        and captured.get("visibility") == expected, message)
