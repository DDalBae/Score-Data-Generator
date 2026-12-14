"""Independent portable joins for harmony, phrase and actual metronome ink.

No composer, generator dataclass, native renderer or resource access is used.
"""
from score_data_generator.contracts.score_schema import score_profile
from .contract import require
from .grouped_graph import _index, _ratio, _paired_rows, _fragments
from .harmony_display import validate_displays, display_text

_SUFFIX = {"major": "", "minor": "m", "dominant7": "7", "major7": "maj7", "minor7": "m7",
    "diminished": "dim", "sus4": "sus4"}
_HARMONY_FIELDS = {"harmony_id", "anchor", "duration", "root_step", "root_alter", "quality", "extension",
    "bass_step", "bass_alter", "scope", "display", "spelling_policy"}


def validate_musical_links(semantic, visual, alignment, *, engraving=None):
    from .rhythm_slash import validate_source as validate_rhythm_source
    validate_rhythm_source(semantic)
    from .rhythm_slash_ink import validate_rhythm_slash_links
    validate_rhythm_slash_links(semantic, visual, alignment, engraving=engraving)
    from .piano_layout import validate_layout_source
    validate_layout_source(semantic)
    from .measure_repeat_ink import validate_repeat_links
    validate_repeat_links(semantic, visual, alignment, engraving=engraving)
    from .beat_repeat_ink import validate_beat_repeat_links
    validate_beat_repeat_links(semantic, visual, alignment, engraving=engraving)
    from .rhythm_section import validate_rhythm_section
    validate_rhythm_section(semantic)
    from .pedal_timeline import validate_pedal_links
    validate_pedal_links(semantic,visual,alignment)
    from .polyphony import validate_polyphony_source
    validate_polyphony_source(semantic)
    from .instrument_techniques import validate_technique_links
    validate_technique_links(semantic, visual, alignment, engraving=engraving)
    if "instrumentation" in semantic:
        from .instrumentation import validate_instrumentation
        validate_instrumentation(semantic)
    if "grammar_plan" in semantic:
        from .grammar_plan import validate_grammar_links
        validate_grammar_links(semantic, visual, alignment, engraving=engraving)
    require(score_profile(semantic) == "musical", "MUSICAL_SOURCE_SCHEMA")
    from .structured_harmony import validate_structured_source, FIELDS as STRUCTURED_FIELDS
    extended_policy = validate_structured_source(semantic)
    harmonies = _index(semantic.get("harmonies"), "harmony_id", "MUSICAL_HARMONY_IDS")
    displays = validate_displays(semantic)
    events = _index(semantic["events"], "event_id", "MUSICAL_EVENT_IDS")
    staves = _index(semantic["staves"], "staff_id", "MUSICAL_STAFF_IDS")
    voices = _index(semantic["voices"], "voice_id", "MUSICAL_VOICE_IDS")
    measures = {m["number"]: m for m in semantic["measures"]}
    source_ids = set(events) | set(staves) | set(voices) | {p["part_id"] for p in semantic["parts"]}
    source_ids.update(n["note_id"] for e in events.values() for n in e["notes"])
    for key, field in (("measures", "measure_id"), ("relations", "relation_id"), ("state_timeline", "state_id"),
            ("time_controls", "control_id"), ("notation_controls", "control_id"), ("staff_groups", "group_id"),
            ("grace_groups", "group_id")):
        source_ids.update(row[field] for row in semantic[key])
    source_ids.update(n["note_id"] for g in semantic["grace_groups"] for n in g["notes"])
    for key, field in (("repeats", "repeat_id"), ("endings", "ending_id"), ("marks", "mark_id")):
        source_ids.update(row[field] for row in semantic["navigation"][key])
    require(not set(harmonies) & source_ids, "MUSICAL_HARMONY_SOURCE_ID_COLLISION")
    for harmony in harmonies.values():
        require(set(harmony) == (STRUCTURED_FIELDS if extended_policy else _HARMONY_FIELDS), "MUSICAL_HARMONY_FIELDS")
        anchor = harmony["anchor"]
        require(set(anchor) == {"kind", "staff_id", "part_id", "measure_index", "onset"}
            and anchor["kind"] == "musical_time" and anchor["staff_id"] in staves
            and anchor["part_id"] == staves[anchor["staff_id"]]["part_id"] and anchor["measure_index"] in measures,
            "MUSICAL_HARMONY_TIME_OWNER")
        measure = measures[anchor["measure_index"]]
        require(0 <= _ratio(anchor["onset"]) < _ratio(measure["duration"])
            and 0 < _ratio(harmony["duration"]) <= _ratio(measure["duration"]) - _ratio(anchor["onset"]), "MUSICAL_HARMONY_INTERVAL")
        if extended_policy is not None:
            continue  # Full extended source checked independently before visual joins.
        symbol_ok = harmony["quality"] in _SUFFIX and harmony["root_alter"] in {-1, 0, 1}
        if not symbol_ok:
            from score_data_generator.notation.authority_boundaries import matches_section_harmony
            symbol_ok = matches_section_harmony(harmony, (semantic.get('composition_strategy') or {}).get('harmonic_intervals'))
        require(harmony["root_step"] in tuple("cdefgab") and type(harmony["root_alter"]) is int and symbol_ok
            and harmony["extension"] == (7 if harmony["quality"].endswith("7") else None)
            and harmony["bass_step"] in (None, *tuple("cdefgab")) and type(harmony["bass_alter"]) is int
            and harmony["bass_alter"] in {-1, 0, 1} and (harmony["bass_step"] is not None or harmony["bass_alter"] == 0)
            and harmony["scope"] in {"global", "part"} and type(harmony["display"]) is bool
            and harmony["spelling_policy"] == "concert_basic_latin_v1", "MUSICAL_HARMONY_QUALIFIER")
    plan = semantic.get("phrase_plan")
    require(type(plan) is dict and set(plan) == {"component_seed", "texture", "motive_id", "motive_degrees", "harmony_ids", "voices", "grammar_version", "ledger_policy"}
        and plan["grammar_version"] == "musical-role-phrase-v1" and plan["component_seed"] == semantic["seed"], "MUSICAL_PHRASE_PLAN")
    phrases = _index(plan["voices"], "voice_id", "MUSICAL_PHRASE_VOICE_IDS")
    require(set(voices) <= set(phrases) and (semantic.get("view_projection") is not None or set(voices) == set(phrases)), "MUSICAL_PHRASE_VOICE_MEMBERSHIP")
    require(set(harmonies) <= set(plan["harmony_ids"]), "MUSICAL_PHRASE_HARMONY_MEMBERSHIP")
    for identity, voice in voices.items():
        row = phrases[identity]
        local = sorted((e for e in events.values() if e["voice_id"] == identity), key=lambda e: (e["measure_index"], _ratio(e["onset"])))
        active = [e for e in local if e["notes"]]
        require(active and row["role"] == voice["role"] and row["motive_id"] == plan["motive_id"]
            and row["entry_measure"] == active[0]["measure_index"] and _ratio(row["entry_onset"]) == _ratio(active[0]["onset"]), "MUSICAL_PHRASE_ENTRY_OWNER")
        rests = [e["measure_index"] for e in local if e["kind"] == "mrest"]
        require(row["rest_measures"] == rests and row["reentry_measures"] == [n for n in measures if n > 1 and n - 1 in rests and n not in rests],
            "MUSICAL_PHRASE_SILENCE_REENTRY")
    if semantic.get("musical_notation") is not None:
        from .musical_notation import validate_notation_links
        validate_notation_links(semantic, visual, alignment, engraving=engraving)
    page_events = set(alignment["event_ids"])
    require(page_events <= set(events), "MUSICAL_PAGE_EVENT_MEMBERSHIP")
    page_numbers = {events[e]["measure_index"] for e in page_events}
    expected = {k: h for k, h in harmonies.items() if displays.get(k, h)["display"] and h["anchor"]["measure_index"] in page_numbers}
    rows = _paired_rows(visual, alignment, "harmonies", "harmony_id", expected)
    fragment_ids = set()
    for row in rows.values():
        source = expected[row["harmony_id"]]
        overlay = displays.get(source["harmony_id"])
        require(all(row.get(k) == v for k, v in source.items()) and row.get("displayed_text") == display_text(source, overlay)
            and row.get("display_spelling") == overlay
            and row.get("source_alignment") == "PASSED", "MUSICAL_HARMONY_SOURCE_BINDING")
        for fragment in _fragments(row, visual, fragment_ids):
            require(fragment["source_svg_id"] == source["harmony_id"] and fragment["measure_id"] == measures[source["anchor"]["measure_index"]]["measure_id"]
                and fragment["geometry"]["kind"] != "NOT_COMPUTED" and fragment.get("shape_numbers"), "MUSICAL_HARMONY_ACTUAL_INK")
    from .metronome import validate_metronomes
    validate_metronomes(semantic, visual, page_policy=(engraving or {}).get("page_layout",{}))
    return {"status": "PASSED", "harmony_count": len(rows), "phrase_plan": "VALIDATED_PORTABLE_SOURCE"}
