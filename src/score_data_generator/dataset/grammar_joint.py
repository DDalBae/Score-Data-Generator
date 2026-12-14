"""Portable binding of planned piano conjunctions to their exact rhythm cells."""
from .contract import require
from .grouped_graph import _ratio


def validate_planned_joint(semantic):
    notation = semantic.get("musical_notation") or {}
    if not notation.get("joints"):
        return
    require(notation.get("policy_id") == "common-pitched-notation-v1", "GRAMMAR_JOINT_POLICY")
    piano = [p["part_id"] for p in semantic["parts"] if p["instrument_id"] == "piano"]
    if not piano and semantic.get("view_projection") is not None:
        return
    require(len(piano) == 1, "GRAMMAR_JOINT_PIANO_OWNER")
    staves = sorted((s for s in semantic["staves"] if s["part_id"] == piano[0]), key=lambda s: s["number"])
    require(len(staves) == 2, "GRAMMAR_JOINT_GRAND_STAFF")
    upper, lower = (s["staff_id"] for s in staves)
    require(all((s["meter_count"], s["meter_unit"]) == (4, 4) for s in semantic["state_timeline"]),
        "GRAMMAR_JOINT_4_4_WINDOW")
    voices = [v for v in semantic["voices"] if v["part_id"] == piano[0]]
    if semantic.get("polyphony") is not None:
        windows = semantic["polyphony"]["windows"]
        measures = [m for m in semantic["measures"] if m["kind"] == "complete"
            and not any(w["start_measure"] <= m["number"] <= w["end_measure"] for w in windows)][:4]
        require(len(measures) >= 2, "GRAMMAR_POLYPHONY_JOINT_TWO_RELIEF_WINDOWS")
    else:
        measures = [next(m for m in semantic["measures"] if m["kind"] == "complete")]
    for measure in measures:
        _validate_at_measure(semantic, notation, voices, upper, lower, measure)


def _validate_at_measure(semantic, notation, voices, upper, lower, measure):
    tremolo = [v for v in voices if v["semantic_staff_id"] == upper and v["role"] in {"block_chord", "broken_chord"}]
    bass = [v for v in voices if v["semantic_staff_id"] == lower and v["role"] == "bass"]
    beam = [v for v in voices if v["semantic_staff_id"] == upper and v["role"] == "cross_staff_motion"]
    if semantic.get("polyphony") is not None:
        roles = {r["role"]: r["voice_id"] for r in semantic["polyphony"]["voice_roles"]}
        tremolo = [v for v in voices if v["voice_id"] == roles["melody"]]
        bass = [v for v in voices if v["voice_id"] == roles["bass"]]
        beam = [v for v in voices if v["voice_id"] == roles["arpeggio"]]
    require(len(tremolo) == len(bass) == 1, "GRAMMAR_JOINT_VOICE_OWNERS")
    events = {e["event_id"]: e for e in semantic["events"]}

    def cell(voice, base, count):
        rows = [c for c in semantic["grammar_plan"]["cells"] if c["voice_id"] == voice["voice_id"]
            and c["measure_index"] == measure["number"] and _ratio(c["onset"]) == 0]
        require(len(rows) == 1 and rows[0]["durations"] == [{"base": base, "dots": 0, "tuplet_ratio": None}] * count,
            "GRAMMAR_JOINT_ALLOCATED_CELL")
        ids = rows[0]["event_ids"]
        require(len(ids) == count and all(i in events for i in ids), "GRAMMAR_JOINT_CELL_MEMBERS")
        return ids

    pair, slur_ids = cell(tremolo[0], 4, 2), cell(bass[0], 4, 2)
    require(all(events[i]["display_staff_id"] == lower for i in (*pair, *slur_ids)), "GRAMMAR_JOINT_DISPLAY_OWNER")
    controls = [c for c in semantic.get("notation_controls", ()) if c["kind"] == "tremolo_pair" and c["event_ids"] == pair]
    require(len(controls) == 1 and controls[0]["voice_id"] == tremolo[0]["voice_id"] and controls[0]["staff_id"] == lower
        and controls[0]["strokes"] == 2 and controls[0]["display_policy"] == "paired_tremolo_each_note_shows_combined_duration",
        "GRAMMAR_JOINT_TREMOLO_BINDING")
    slurs = [r for r in semantic["relations"] if r["kind"] == "slur" and r["event_ids"] == slur_ids]
    require(len(slurs) == 1 and slurs[0]["voice_id"] == bass[0]["voice_id"] and slurs[0]["staff_id"] == lower
        and slurs[0]["value"] == "below" and slurs[0]["note_ids"] == [events[i]["notes"][0]["note_id"] for i in slur_ids],
        "GRAMMAR_JOINT_OTHER_VOICE_SLUR_BINDING")
    if "cross_staff:beam" in notation["targets"]:
        require(len(beam) == 1, "GRAMMAR_JOINT_BEAM_VOICE")
        ids = cell(beam[0], 8, 4)
        relations = [r for r in semantic["relations"] if r["kind"] == "beam" and r["event_ids"] == ids]
        require(len(relations) == 1 and relations[0]["voice_id"] == beam[0]["voice_id"] and relations[0]["staff_id"] == upper
            and relations[0]["value"] == "mixed" and relations[0]["beam_levels"] == [1] * 4
            and all(events[i]["beam_group_id"] == relations[0]["relation_id"] for i in ids)
            and [events[i]["display_staff_id"] for i in ids] == [lower, lower, upper, upper], "GRAMMAR_JOINT_BEAM_BINDING")
    # The general cell validator binds all onsets and effective durations;
    # these equal half-bar windows therefore overlap in actual rational time.
