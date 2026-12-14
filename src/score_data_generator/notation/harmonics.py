"""Conventional integer harmonic intervals, separate from performed attacks."""
POLICY = "instrument-techniques-v2"
TARGET_POLICY = "first-eligible-untied-leaf-v1"
KINDS = {"natural_octave": (12, 7, 12), "artificial_fourth": (5, 3, 24)}
INSTRUMENTS = frozenset({"violin", "viola", "cello", "guitar"})


def bindings(score):
    feature = getattr(getattr(score, "musical", None), "instrument_techniques", None)
    return getattr(feature, "harmonics", ())


def offset(score, note_id):
    rows = [r for r in bindings(score) if r.note_id == note_id]
    if len(rows) > 1:
        raise ValueError("HARMONIC_DUPLICATE_LEAF")
    return KINDS[rows[0].kind][2] if rows else 0


def mapping_offset(source, note_id):
    rows = [r for r in source.get("instrument_techniques", {}).get("harmonics", ()) if r["note_id"] == note_id]
    if len(rows) > 1:
        raise ValueError("HARMONIC_DUPLICATE_LEAF")
    return KINDS[rows[0]["kind"]][2] if rows else 0


def normalize_harmonics(rows, parts, measure_count):
    if type(rows) is not list or len(rows) > 24:
        raise ValueError("HARMONIC_REQUEST_BUDGET")
    result, seen, automatic_bars = [], set(), set()
    for original in rows:
        if type(original) is dict and "target_policy" in original:
            if (set(original) != {"part_id", "measure_index", "kind", "target_policy"}
                    or original["target_policy"] != TARGET_POLICY
                    or parts.get(original["part_id"]) not in INSTRUMENTS
                    or original["kind"] not in KINDS
                    or type(original["measure_index"]) is not int
                    or not 1 <= original["measure_index"] <= measure_count):
                raise ValueError("HARMONIC_SELECTOR_FIELDS_OR_AUTHORITY")
            bar = original["part_id"], original["measure_index"]
            if bar in automatic_bars or any(k[:2] == bar for k in seen):
                raise ValueError("HARMONIC_SELECTOR_DUPLICATE_BAR_AUTHORITY")
            automatic_bars.add(bar)
            result.append(dict(original))
            continue
        if type(original) is not dict or set(original) - {"part_id", "measure_index", "event_index", "note_index", "kind"}:
            raise ValueError("HARMONIC_REQUEST_FIELDS")
        row = {"event_index": 0, "note_index": 0, **original}
        if (set(row) != {"part_id", "measure_index", "event_index", "note_index", "kind"}
                or parts.get(row["part_id"]) not in INSTRUMENTS or row["kind"] not in KINDS
                or type(row["measure_index"]) is not int or not 1 <= row["measure_index"] <= measure_count
                or type(row["event_index"]) is not int or not 0 <= row["event_index"] <= 63
                or type(row["note_index"]) is not int or not 0 <= row["note_index"] <= 4):
            raise ValueError("HARMONIC_REQUEST_TARGET_OR_CONVENTION")
        key = row["part_id"], row["measure_index"], row["event_index"], row["note_index"]
        if key[:2] in automatic_bars:
            raise ValueError("HARMONIC_SELECTOR_DUPLICATE_BAR_AUTHORITY")
        if key in seen:
            raise ValueError("HARMONIC_DUPLICATE_TARGET")
        seen.add(key);result.append(row)
    return sorted(result, key=lambda r:(r["part_id"],r["measure_index"],r.get("event_index",-1),r.get("note_index",-1)))
