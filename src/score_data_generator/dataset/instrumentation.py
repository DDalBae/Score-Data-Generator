"""Independent declared ensemble and exact written/sounding spelling joins."""
from score_data_generator.notation.instrument_registry import POLICY, POLICY_V2, INSTRUMENTS, PRESETS, MAX_ENSEMBLE_PARTS
import re
from .contract import require
from score_data_generator.notation.register_plan import INSTRUMENTATION as REGISTER_POLICY, bounds as register_bounds
STRING_VOICES_POLICY = 'declarative-string-voices-v1'
from score_data_generator.notation.instrumental_strategy import VOICES as INSTRUMENTAL_VOICES_POLICY


def validate_declaration(spec):
    """Validate canonical request data without importing typed producer code."""
    require(type(spec) is dict and set(spec) - {'range_profile'} == {"policy_id", "preset", "parts"}
        and spec["policy_id"] in {POLICY, POLICY_V2, REGISTER_POLICY, STRING_VOICES_POLICY, INSTRUMENTAL_VOICES_POLICY} and spec["preset"] in (*PRESETS, "custom"), "INSTRUMENTATION_SCHEMA")
    from score_data_generator.notation.instrument_profiles import selected_resource_profile, resource_bounds
    resource_profile = selected_resource_profile(spec)
    require(spec['policy_id'] != REGISTER_POLICY or spec['preset'] == 'custom', 'REGISTER_PLAN_CUSTOM_DECLARATION')
    fields = {"part_id", "instrument_id", "role", "written_range", "sounding_range", "chromatic_transposition",
        "diatonic_transposition", "octave_transposition", "staff_type", "line_count", "voice_count",  "section"}
    rows = spec["parts"]
    require(spec['policy_id']!=STRING_VOICES_POLICY or spec['preset']=='custom' and len(rows)==1
        and rows[0]['instrument_id']=='guitar','STRING_VOICES_SOLO_GUITAR_SCOPE')
    limit = MAX_ENSEMBLE_PARTS if resource_profile else 8
    require(type(rows) is list and 1 <= len(rows) <= limit and all(type(r) is dict and set(r) == fields for r in rows),
        "INSTRUMENTATION_PART_SCHEMA")
    require(spec['policy_id'] != INSTRUMENTAL_VOICES_POLICY or spec['preset'] == 'custom'
        and len(rows) == 1 and rows[0]['instrument_id'] in {'guitar', 'marimba'},
        'INSTRUMENTAL_VOICES_CAPABILITY')
    require(spec["policy_id"] != POLICY or (spec["preset"] != "rock_pop_fullkit" and all(r["instrument_id"] != "drumset" for r in rows)), "FULL_KIT_REQUIRES_V2")
    require(spec["policy_id"] != POLICY_V2 or spec["preset"] == "rock_pop_fullkit", "INSTRUMENTATION_V2_SCOPE")
    declared = {r["part_id"]: r for r in rows}
    require(len(declared) == len(rows) and all(type(r["part_id"]) is str
        and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,39}", r["part_id"]) for r in rows), "INSTRUMENTATION_PART_IDS")
    if spec["preset"] != "custom":
        require(tuple(r["instrument_id"] for r in rows) == PRESETS[spec["preset"]], "INSTRUMENTATION_PRESET_MEMBERSHIP")
    for r in rows:
        require(r["instrument_id"] in INSTRUMENTS, "INSTRUMENTATION_INSTRUMENT")
        _, _, section, bounds, chromatic, diatonic, octave, _ = INSTRUMENTS[r["instrument_id"]]
        if spec['policy_id'] == REGISTER_POLICY:
            bounds = register_bounds(r['instrument_id'])[:2]
        elif resource_profile:
            resource = resource_bounds(r['instrument_id'], instrumental=True)
            bounds = resource[:2] if resource else None
        require(r["role"] in {"melody", "support", "bass", "block_chord", "broken_chord", "vocal_melody", "rhythm"}
            and (r["role"] not in {"block_chord", "broken_chord"} or r["instrument_id"] in {"guitar", "piano"})
            and (r["role"] != "vocal_melody" or section == "vocal")
            and (r["role"] == "rhythm") == (bounds is None), "INSTRUMENTATION_ROLE")
        require(all(type(r[k]) is int for k in ("chromatic_transposition", "diatonic_transposition", "octave_transposition", "line_count", "voice_count"))
            and (r["chromatic_transposition"], r["diatonic_transposition"], r["octave_transposition"]) == (chromatic, diatonic, octave)
            and r["section"] == section and (r['voice_count'] in (1,2) if spec['policy_id'] in (STRING_VOICES_POLICY, INSTRUMENTAL_VOICES_POLICY) else r["voice_count"] == (2 if r["instrument_id"] == "drumset" else 1)) and r["staff_type"] == ("standard" if bounds else "unpitched")
            and r["line_count"] == (5 if bounds or r["instrument_id"] == "drumset" else 1),
            "INSTRUMENTATION_TYPED_DECLARATION")
        w, s = r["written_range"], r["sounding_range"]
        require(w is None and s is None if bounds is None else type(w) is list and type(s) is list and len(w) == len(s) == 2
            and all(type(n) is int for n in w + s) and bounds[0] <= w[0] <= w[1] <= bounds[1]
            and s == [n + chromatic + 12 * octave for n in w], "INSTRUMENTATION_RANGE")
    require(rows[0]["written_range"] is not None and sum(2 if r["instrument_id"] == "piano" else 1 for r in rows) <= limit,
        "INSTRUMENTATION_STAFF_BUDGET")
    return declared


def validate_instrumentation(semantic):
    spec = semantic.get("instrumentation")
    if spec is None:
        return
    declared = validate_declaration(spec)
    parts = {p["part_id"]: p for p in semantic["parts"]}
    require(set(parts) <= set(declared) and (semantic.get("view_projection") is not None or set(parts) == set(declared)),
        "INSTRUMENTATION_SOURCE_MEMBERSHIP")
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    ensemble = semantic.get('ensemble_context', {}).get('selection')
    if ensemble is not None:
        from .ensemble_context import validate_source
        validate_source(semantic)
    for part_id, part in parts.items():
        r = declared[part_id]
        require(part["instrument_id"] == r["instrument_id"] and part["family"] == r["section"] and part["role"] == r["role"]
            and part["transposition_semitones"] == r["chromatic_transposition"] + 12 * r["octave_transposition"]
            and part["transposition_diatonic"] == r["diatonic_transposition"] + 7 * r["octave_transposition"], "INSTRUMENTATION_PART_BINDING")
        bounds = part["declared_range"]
        require(bounds is None if r["written_range"] is None else type(bounds) is dict
            and [bounds["written_min"], bounds["written_max"]] == r["written_range"]
            and [bounds["sounding_min"], bounds["sounding_max"]] == r["sounding_range"], "INSTRUMENTATION_DECLARED_RANGE_BINDING")
        owned = [s for s in semantic["staves"] if s["part_id"] == part_id]
        count = 2 if r['instrument_id'] == 'piano' else 1
        if ensemble is not None:
            from score_data_generator.notation.ensemble_context import player_for
            count = len(player_for(ensemble, part_id)['subgroups']) or 1
        require(len(owned) == count
            and all(len([v for v in semantic["voices"] if v["semantic_staff_id"] == s["staff_id"]]) == r["voice_count"] for s in owned),
            "INSTRUMENTATION_STAFF_VOICE_BINDING")
    for state in semantic["state_timeline"]:
        part = parts[staves[state["staff_id"]]["part_id"]]
        if ensemble is not None:
            continue  # Active instance/key checked independently above.
        require(state["transposition_semitones"] == part["transposition_semitones"]
            and state["transposition_diatonic"] == part["transposition_diatonic"]
            and state["key_fifths"] == state["concert_key_fifths"] - (7 * part["transposition_semitones"] - 12 * part["transposition_diatonic"]),
            "INSTRUMENTATION_WRITTEN_KEY_BINDING")
    for event in semantic["events"]:
        part = parts[staves[event["semantic_staff_id"]]["part_id"]]
        if ensemble is not None:
            continue  # Active instance/range checked independently above.
        if part["sound_kind"] == "unpitched":
            continue
        bounds = part["declared_range"]
        for note in event["notes"]:
            pitch = note["written_pitch"]
            require(pitch["step"] in tuple("cdefgab") and type(pitch["octave"]) is int and type(pitch["alter"]) is int,
                "INSTRUMENTATION_PITCH_SPELLING")
            written = 12 * (pitch["octave"] + 1) + {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[pitch["step"]] + pitch["alter"]
            from score_data_generator.notation.harmonics import mapping_offset
            require(note["sounding_midi"] == written + part["transposition_semitones"] + mapping_offset(semantic, note["note_id"])
                and bounds["written_min"] <= written <= bounds["written_max"]
                and bounds["sounding_min"] <= note["sounding_midi"] <= bounds["sounding_max"], "INSTRUMENTATION_PITCH_RANGE_BINDING")
