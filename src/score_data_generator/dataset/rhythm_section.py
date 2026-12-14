"""Independent typed hit, exact beat and selected-part band checks."""
from fractions import Fraction

from score_data_generator.notation.rhythm_section import (RhythmSectionPolicy, normalize_rhythm_section,
    beat_cells, role_for_part, fill_measures)
from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID, kit_mapping
from .contract import require, canonical_digest
from .percussion_graph import _fraction


def _bass_pitch_check(semantic, event, connecting):
    harmonies = semantic["harmonies"]
    time = (event["measure_index"], _fraction(event["onset"]))
    current = max((h for h in harmonies if (h["anchor"]["measure_index"], _fraction(h["anchor"]["onset"])) <= time),
                  key=lambda h:(h["anchor"]["measure_index"], _fraction(h["anchor"]["onset"])))
    future = [h for h in harmonies if (h["anchor"]["measure_index"], _fraction(h["anchor"]["onset"])) > time]
    target = future[0] if connecting and future else current
    steps = {"c":0,"d":2,"e":4,"f":5,"g":7,"a":9,"b":11}
    step = target["bass_step"] or target["root_step"]
    alter = target["bass_alter"] if target["bass_step"] else target["root_alter"]
    root = (steps[step]+alter)%12
    note = event["notes"][0]
    distance = (note["sounding_midi"]-root)%12
    if connecting:
        state = max((s for s in semantic["state_timeline"] if s["staff_id"] == event["semantic_staff_id"]
            and (s["measure_index"],_fraction(s["onset"])) <= time),key=lambda s:(s["measure_index"],_fraction(s["onset"])))
        pitch = note["written_pitch"]
        require(distance in {1,2,10,11} and pitch["alter"] == ((1 if state["key_fifths"] > 0 else -1) if pitch["step"] in ("fcgdaeb" if state["key_fifths"] > 0 else "beadgcf")[:abs(state["key_fifths"])] else 0),
                "BAND_BASS_DIATONIC_CONNECTION")
    else:
        require(distance == 0,"BAND_BASS_HARMONY_ROOT")


def validate_requested_band(source, selected, request):
    plan = source.get("rhythm_section")
    require((plan is not None) == (request is not None), "SOURCE_BAND_REQUEST_REQUIRED")
    if request is not None:
        require(type(request) is dict and set(request) == {"policy", "density"}
            and plan.get("policy") == request["policy"] and plan.get("density") == request["density"]
            and selected.get("rhythm_section") == plan, "SOURCE_BAND_REQUEST_BINDING")


def validate_rhythm_section(semantic):
    plan = semantic.get("rhythm_section")
    declaration = semantic.get("instrumentation") or {}
    required = declaration.get("policy_id") == "declarative-instruments-v2"
    require((plan is not None) == required, "BAND_POLICY_REQUIRED")
    if plan is None:
        return None
    require(type(plan) is dict and set(plan) == {"policy", "density", "guitar_part_id",
        "bass_part_id", "drum_part_id", "fill_measures"}, "BAND_PLAN_FIELDS")
    policy = normalize_rhythm_section(plan["policy"], instrumentation=declaration)
    require(canonical_digest(policy) == canonical_digest(plan["policy"]), "BAND_POLICY_CANONICAL")
    policy = RhythmSectionPolicy(**policy)
    require(plan["density"] in {"sparse", "medium", "dense"}, "BAND_DENSITY")
    declared = {p["instrument_id"]: p["part_id"] for p in declaration["parts"]}
    require([plan[k] for k in ("guitar_part_id", "bass_part_id", "drum_part_id")] ==
        [declared[k] for k in ("guitar", "electric_bass", "drumset")], "BAND_PART_ROLES")
    measures = semantic["measures"]
    require(policy.form is None or policy.form_measures == len(measures), "BAND_FORM_MEASURES")
    require(plan["fill_measures"] == list(fill_measures(policy, len(measures)))
        and all(type(n) is int for n in plan["fill_measures"]), "BAND_FILL_PLAN")
    parts = {p["part_id"]: p for p in semantic["parts"]}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    from .tab_bends import validate_source_bends
    bends = validate_source_bends(semantic)
    bend_events = {r["event_id"] for r in bends.values()}
    actual_hit_count = 0
    for voice in semantic["voices"]:
        part = parts[voice["part_id"]]
        role = role_for_part(part["instrument_id"], voice["number"])
        if role is None:
            if policy.melody_strategy is not None:
                _check_band_line(semantic, policy, plan['density'], part, voice)
            continue
        staff = staves[voice["semantic_staff_id"]]
        if role.startswith("kit_"):
            require(staff["line_count"] == 5 and staff["sound_kind"] == "unpitched"
                and voice["stem_direction"] == ("up" if role == "kit_upper" else "down"), "BAND_KIT_TOPOLOGY")
        for state in (s for s in semantic["state_timeline"] if s["staff_id"] == staff["staff_id"]):
            normalize_rhythm_section(plan["policy"], meter=(state["meter_count"], state["meter_unit"]))
            if role.startswith("kit_"):
                require(state["clef_shape"] == "perc" and state["clef_line"] == 3
                    and state["key_fifths"] == state["transposition_semitones"] == state["transposition_diatonic"] == 0,
                    "BAND_KIT_STATE")
        for measure in measures:
            expected = beat_cells(policy, plan["density"], role, measure["number"])
            rows = sorted((e for e in semantic["events"] if e["voice_id"] == voice["voice_id"]
                and e["measure_index"] == measure["number"]), key=lambda e: _fraction(e["onset"]))
            require(len(rows) == len(expected), "BAND_ACTUAL_CELL_COUNT")
            for event, (onset, duration, rest, hits, connecting) in zip(rows, expected):
                require(_fraction(event["onset"]) == onset and _fraction(event["duration"]) == duration
                    and event["semantic_staff_id"] == staff["staff_id"]
                    and (event["kind"] in {"rest", "mrest"}) == rest
                    and (event["kind"] == "mrest") == (rest and duration == _fraction(measure["duration"])),
                    "BAND_ACTUAL_RHYTHM_BINDING")
                nd = event["notated_duration"]
                require(nd == {"base": 1, "dots": 0, "tuplet_ratio": None} if event["kind"] == "mrest" else
                    nd["tuplet_ratio"] is None and Fraction(1, nd["base"])*sum(
                    (Fraction(1,2**i) for i in range(nd["dots"]+1)),Fraction()) == duration, "BAND_NOTATED_TIME")
                if role.startswith("kit_"):
                    require(event["sound_kind"] == "unpitched" and tuple(n["instrument_id"] for n in event["notes"]) == hits,
                            "BAND_ACTUAL_HIT_MEMBERSHIP")
                    group = None if rest else f"hitgroup_{semantic['score_id']}_{part['part_id']}_m{measure['number']}_{onset.numerator}_{onset.denominator}"
                    require(("simultaneous_hit_group_id" not in event) if event["kind"] == "mrest" else
                            event["simultaneous_hit_group_id"] == group, "BAND_SIMULTANEOUS_GROUP")
                    for note in event["notes"]:
                        require(note["sound_kind"] == "unpitched" and "written_pitch" not in note and "sounding_midi" not in note,
                                "BAND_UNPITCHED_FAKE_PITCH")
                        require(tuple(note[k] for k in ("display_staff_step", "notehead_kind", "technique", "playback_midi_key")) ==
                                kit_mapping(METERED_KIT_MAP_ID)[note["instrument_id"]], "BAND_KIT_MAP")
                        actual_hit_count += 1
                else:
                    require(event["sound_kind"] == "pitched" and len(event["notes"]) == (0 if rest else 3 if role == "guitar" and event["event_id"] not in bend_events else 1),
                            "BAND_PITCHED_ROLE_CARDINALITY")
                    if role == "bass" and not rest:
                        _bass_pitch_check(semantic,event,connecting)
            require(sum((_fraction(e["duration"]) for e in rows), Fraction()) == _fraction(measure["duration"]), "BAND_MEASURE_TIME")
    return {"status": "PASSED", "actual_typed_hits": actual_hit_count,
            "scope": "selected source parts; native glyph ownership is checked by common visual joins"}


def _check_band_line(semantic, policy, density, part, voice):
    from score_data_generator.notation.rhythm_section import band_line_bar, line_pitch_ranks
    from .part_cue_overlay import _signature
    scale = dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)
    bounds = part['declared_range']
    if bounds is None:
        return
    states = [s for s in semantic['state_timeline'] if s['staff_id'] == voice['semantic_staff_id']]
    events = {}
    for event in semantic['events']:
        if event['voice_id'] == voice['voice_id']:
            events.setdefault(event['measure_index'], []).append(event)
    for measure in semantic['measures']:
        bar = measure['number']
        atoms = band_line_bar(policy, density, part['instrument_id'], voice['role'], bar)
        if not atoms:
            continue
        state = max((s for s in states if (s['measure_index'], _fraction(s['onset'])) <= (bar, 0)),
                    key=lambda s: (s['measure_index'], _fraction(s['onset'])))
        lo, hi = bounds['written_min'], bounds['written_max']
        midi = (12 * (octave + 1) + pc + _signature(step, state['key_fifths'])
                for octave in range(1, 8) for step, pc in scale.items())
        keys = line_pitch_ranks(atoms, [key for key in midi if lo <= key <= hi], (lo + hi) // 2)
        rows = sorted(events.get(bar, ()), key=lambda e: _fraction(e['onset']))
        require(len(rows) == len(atoms), 'BAND_PHRASE_LINE_ATOMS')
        cursor = Fraction()
        for event, atom, key in zip(rows, atoms, keys, strict=True):
            require(_fraction(event['onset']) == cursor and _fraction(event['duration']) == atom.duration,
                    'BAND_PHRASE_LINE_TIME')
            if key is None:
                require(event['kind'] == 'rest' and not event['notes'], 'BAND_PHRASE_LINE_REST')
            else:
                require(event['kind'] == 'note' and len(event['notes']) == 1
                        and event['notes'][0]['sounding_midi'] == key + part['transposition_semitones'],
                        'BAND_PHRASE_LINE_PITCH')
            cursor += atom.duration
