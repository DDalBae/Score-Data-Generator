"""Portable replay of actual ensemble time, pitch and interaction ownership.

The reader consumes public dictionaries only.  It never creates music, calls a
native renderer, or accepts a recorded PASS as authority.  Small interval
observations are also usable without the quartet policy, so hand-written
time/pitch fixtures can test the arithmetic independently of the producer.
"""
from score_data_generator.contracts.score_schema import score_profile
from collections import Counter
from fractions import Fraction
from itertools import combinations
from math import gcd

from .contract import canonical_digest, require


ALGORITHM = "chronological-quartet-interaction-v1"
PART_IDS = ("part_1", "part_2", "part_3", "part_4")
STATIC_PARTS = (("violin", "melody", 60, 84), ("violin", "support", 60, 84),
                ("viola", "support", 48, 72), ("cello", "bass", 40, 64))
_NATURALS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}


def _ratio(value, *, positive=False):
    require(type(value) is dict and set(value) == {"numerator", "denominator"}
        and type(value["numerator"]) is int and type(value["denominator"]) is int
        and abs(value["numerator"]) <= 1_000_000_000
        and 1 <= value["denominator"] <= 1_000_000_000
        and gcd(value["numerator"], value["denominator"]) == 1,
        "INTERACTION_RATIONAL")
    result = Fraction(value["numerator"], value["denominator"])
    require(result > 0 if positive else result >= 0, "INTERACTION_RATIONAL_DOMAIN")
    return result


def _wire(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def _relative_motion(intervals):
    """Observe changes on the joint time grid, breaking across any rest."""
    grouped = {}
    for interval in intervals:
        grouped.setdefault(tuple(interval["part_ids"]), []).append(interval)
    observations = []
    for part_ids, cells in grouped.items():
        changes, histogram = [], Counter()
        for before, after in zip(cells, cells[1:]):
            if any(pitch is None for pitch in before["sounding_midi"] + after["sounding_midi"]):
                continue
            deltas = [right - left for left, right in zip(before["sounding_midi"], after["sounding_midi"])]
            a, b = deltas
            motion = ("static" if a == b == 0 else "oblique" if a == 0 or b == 0
                else "contrary" if a * b < 0 else "parallel" if a == b else "similar")
            histogram[motion] += 1
            changes.append({"start": after["start"], "event_ids_before": before["event_ids"],
                "event_ids_after": after["event_ids"], "sounding_deltas": deltas, "motion": motion})
        observations.append({"part_ids": list(part_ids), "histogram": dict(sorted(histogram.items())),
            "changes": changes})
    return observations


def _pitch(note):
    require(type(note) is dict and type(note.get("note_id")) is str and note["note_id"]
        and type(note.get("written_pitch")) is dict, "INTERACTION_NOTE")
    p = note["written_pitch"]
    require(set(p) == {"step", "octave", "alter"} and type(p["step"]) is str and p["step"] in _NATURALS
        and type(p["octave"]) is int and 0 <= p["octave"] <= 9
        and type(p["alter"]) is int and -2 <= p["alter"] <= 2
        and type(note.get("sounding_midi")) is int, "INTERACTION_PITCH")
    midi = 12 * (p["octave"] + 1) + _NATURALS[p["step"]] + p["alter"]
    require(note["sounding_midi"] == midi and 0 <= midi <= 127,
        "INTERACTION_WRITTEN_SOUNDING")
    return midi


def _indexed(rows, key, code):
    require(type(rows) is list and bool(rows) and all(type(r) is dict
        and type(r.get(key)) is str and r[key] for r in rows), code)
    result = {row[key]: row for row in rows}
    require(len(result) == len(rows), code)
    return result


def _intervals(source):
    voices = _indexed(source.get("voices"), "voice_id", "INTERACTION_VOICES")
    parts = _indexed(source.get("parts"), "part_id", "INTERACTION_PARTS")
    staves = _indexed(source.get("staves"), "staff_id", "INTERACTION_STAVES")
    require(all(v.get("part_id") in parts and v.get("semantic_staff_id") in staves
        and staves[v["semantic_staff_id"]]["part_id"] == v["part_id"] for v in voices.values()),
        "INTERACTION_STATIC_OWNERSHIP")
    measures = source.get("measures")
    require(type(measures) is list and bool(measures) and all(type(m) is dict
        and type(m.get("number")) is int for m in measures)
        and [m["number"] for m in measures] == list(range(1, len(measures) + 1)),
        "INTERACTION_MEASURES")
    origins, lengths, total = {}, {}, Fraction(0)
    for measure in measures:
        origins[measure["number"]] = total
        lengths[measure["number"]] = _ratio(measure["duration"], positive=True)
        total += lengths[measure["number"]]
    events = _indexed(source.get("events"), "event_id", "INTERACTION_EVENT_IDS")
    note_ids, rows = set(), []
    for event in events.values():
        require({"voice_id", "semantic_staff_id", "display_staff_id", "measure_index", "onset", "duration", "kind", "notes"}
            <= set(event), "INTERACTION_EVENT_FIELDS")
        voice = voices.get(event.get("voice_id"))
        require(voice is not None and event.get("semantic_staff_id") == voice["semantic_staff_id"]
            and event.get("display_staff_id") == voice["semantic_staff_id"],
            "INTERACTION_EVENT_OWNERSHIP")
        number = event.get("measure_index")
        require(type(number) is int and number in origins, "INTERACTION_EVENT_MEASURE")
        onset, duration = _ratio(event["onset"]), _ratio(event["duration"], positive=True)
        require(onset + duration <= lengths[number], "INTERACTION_EVENT_TIME")
        require(event.get("kind") in {"note", "rest", "mrest"}
            and type(event.get("notes")) is list, "INTERACTION_MONO_EVENT")
        pitched = event["kind"] == "note"
        require(len(event["notes"]) == (1 if pitched else 0), "INTERACTION_MONO_EVENT")
        note = event["notes"][0] if pitched else None
        midi = _pitch(note) if pitched else None
        if note is not None:
            # A single note historically shares its event ID.  Uniqueness is
            # required among notes, rather than across the two typed owners.
            require(note["note_id"] not in note_ids
                and (note["note_id"] == event["event_id"] or note["note_id"] not in events), "INTERACTION_NOTE_IDS")
            note_ids.add(note["note_id"])
        rows.append({"event": event, "note": note, "part_id": voice["part_id"],
            "voice_id": voice["voice_id"], "staff_id": voice["semantic_staff_id"],
            "measure_index": number, "onset": onset, "duration": duration,
            "start": origins[number] + onset, "end": origins[number] + onset + duration,
            "midi": midi})
    for voice_id in voices:
        for number, length in lengths.items():
            selected = sorted((r for r in rows if r["voice_id"] == voice_id
                and r["measure_index"] == number), key=lambda r: r["onset"])
            cursor = Fraction(0)
            for row in selected:
                require(row["onset"] == cursor, "INTERACTION_TIME_PARTITION")
                cursor += row["duration"]
            require(cursor == length, "INTERACTION_TIME_PARTITION")
    return rows, voices, origins, lengths, total


def observe_voice_intervals(source):
    """Recompute exact mono-voice intervals and simultaneous pitch witnesses.

    ``sustain_duration`` is time in union-grid cells after a note's attack,
    rather than the length of a notehead or a playback observation.  Every
    pair row describes a positive interval, including one-sided rests.
    """
    rows, voices, _, _, total = _intervals(source)
    cuts = sorted({Fraction(0), total, *(r["start"] for r in rows), *(r["end"] for r in rows)})
    metrics = {}
    for voice_id, voice in voices.items():
        selected = sorted((r for r in rows if r["voice_id"] == voice_id), key=lambda r: r["start"])
        pitched = [r for r in selected if r["midi"] is not None]
        leaps = Counter(abs(b["midi"] - a["midi"]) for a, b in zip(pitched, pitched[1:]))
        metrics[voice_id] = {"part_id": voice["part_id"], "attack_count": len(pitched),
            "event_ids": [r["event"]["event_id"] for r in selected],
            "pitched_duration": _wire(sum((r["duration"] for r in pitched), Fraction(0))),
            "rest_duration": _wire(sum((r["duration"] for r in selected if r["midi"] is None), Fraction(0))),
            "pitch_range": [min(r["midi"] for r in pitched), max(r["midi"] for r in pitched)] if pitched else None,
            "absolute_attack_times": [_wire(r["start"]) for r in pitched],
            "leap_histogram": {str(k): v for k, v in sorted(leaps.items())},
            "sustain_duration": Fraction(0)}
    pairs = []
    for start, end in zip(cuts, cuts[1:]):
        active = {r["voice_id"]: r for r in rows if r["start"] <= start < r["end"]}
        require(set(active) == set(voices), "INTERACTION_TIME_PARTITION")
        for voice_id, row in active.items():
            if row["midi"] is not None and row["start"] < start:
                metrics[voice_id]["sustain_duration"] += end - start
        for first, second in combinations(sorted(active), 2):
            a, b = active[first], active[second]
            pairs.append({"voice_ids": [first, second], "part_ids": [a["part_id"], b["part_id"]],
                "event_ids": [a["event"]["event_id"], b["event"]["event_id"]],
                "note_ids": [a["note"]["note_id"] if a["note"] else None,
                    b["note"]["note_id"] if b["note"] else None],
                "start": _wire(start), "end": _wire(end), "duration": _wire(end - start),
                "sounding_midi": [a["midi"], b["midi"]],
                "pitch_difference": None if a["midi"] is None or b["midi"] is None else b["midi"] - a["midi"]})
    for metric in metrics.values():
        metric["sustain_duration"] = _wire(metric["sustain_duration"])
    return {"status": "ACTUAL_INTERVALS_RECOMPUTED", "time_unit": "whole_note",
        "total_duration": _wire(total), "voices": metrics, "simultaneous_intervals": pairs,
        "relative_motion": _relative_motion(pairs),
        "playback": "NOT_COMPUTED", "recognition": "NOT_COMPUTED"}


# Independently stated versioned expectation, not imported producer allocation.
_RHYTHMS = {
    "lead": ((2, True), (1, True), (1, True), (2, True), (1, True), (1, True)),
    "counterline": ((1, False), (1, True), (1, False), (1, True), (2, True), (2, True)),
    "inner": ((4, True), (4, True)), "bass": ((8, True),),
}
_CELL_FIELDS = {"part_id", "staff_id", "voice_id", "measure_index", "onset", "duration",
                "role", "kind", "event_id", "note_id", "written_pitch", "sounding_midi"}
_FEATURE_FIELDS = {"policy", "source_seed", "algorithm_id", "cells", "coupling_bindings",
    "crossing_witnesses", "projection", "max_candidates_observed", "max_beam_observed", "max_step_expansions"}


def _role(policy, part, number):
    return next(p["roles"][part] for p in policy["phrases"]
        if p["start_measure"] <= number <= p["end_measure"])


def _rhythm(policy, harmonies, part, number):
    silent = {(r["part_id"], n) for r in policy["full_bar_rests"] for n in r["measures"]}
    if (part, number) in silent:
        return [(Fraction(0), Fraction(1), "mrest")]
    role, base, cursor = _role(policy, part, number), [], Fraction(0)
    for eighths, pitched in _RHYTHMS[role]:
        end = cursor + Fraction(eighths, 8)
        base.append((cursor, end, pitched or cursor == 0 and (part, number - 1) in silent))
        cursor = end
    reserved = [(Fraction(*c["onset"]), Fraction(*c["duration"])) for c in policy["couplings"]
        if c["measure_index"] == number and part in (c["leader_part_id"], c["follower_part_id"])]
    points = {Fraction(0), Fraction(1), *(p for a, b, _ in base for p in (a, b)),
        *(p for a, d in reserved for p in (a, a + d))}
    if role == "bass":
        for harmony in harmonies:
            if harmony["anchor"]["measure_index"] == number:
                points.add(_ratio(harmony["anchor"]["onset"]))
    # Reserve one complete coupling attack, then tile each remaining original
    # rhythm/harmony segment with legal durations in descending order.
    result, cursor = [], Fraction(0)
    while cursor < 1:
        reservation = next((d for a, d in reserved if a == cursor), None)
        if reservation is not None:
            result.append((cursor, reservation, "note")); cursor += reservation
            continue
        end = min(p for p in points if p > cursor)
        pitched = next(on for a, b, on in base if a <= cursor < b)
        while cursor < end:
            duration = next(d for d in (Fraction(1), Fraction(1, 2), Fraction(1, 4), Fraction(1, 8))
                if d <= end - cursor)
            result.append((cursor, duration, "note" if pitched else "rest")); cursor += duration
    return result


def _feature(source):
    feature = source.get("ensemble_interaction")
    require(type(feature) is dict and set(feature) == _FEATURE_FIELDS
        and feature["algorithm_id"] == ALGORITHM
        and type(feature["source_seed"]) is int and 0 <= feature["source_seed"] < 2**63
        and type(source.get("seed")) is int
        and feature["source_seed"] == source.get("seed"), "INTERACTION_FEATURE_SCHEMA")
    from score_data_generator.notation.ensemble_interaction import policy_from_wire
    policy = policy_from_wire(feature["policy"])
    canonical_policy = {**policy,
        "phrases": [{**p, "roles": [{"part_id": part, "role": p["roles"][part]}
            for part in PART_IDS]} for p in policy["phrases"]],
        "couplings": [{**c, "onset": _wire(Fraction(*c["onset"])),
            "duration": _wire(Fraction(*c["duration"]))} for c in policy["couplings"]],
        "crossing_windows": [{**w, "minimum_witness_duration": _wire(Fraction(*w["minimum_witness_duration"]))}
            for w in policy["crossing_windows"]]}
    require(feature["policy"] == canonical_policy, "INTERACTION_TYPED_POLICY_CANONICAL")
    for key, high in (("max_candidates_observed", 8), ("max_beam_observed", 64), ("max_step_expansions", 4096)):
        require(type(feature[key]) is int and 1 <= feature[key] <= high, "INTERACTION_ALLOCATOR_BOUND")
    return feature, policy


def _scope(source, selected):
    require(score_profile(source) == 'musical' and source.get('family') == 'ensemble_score_bounded' and (len(source.get('measures', [])) == 8) and all((_ratio(m['duration']) == 1 for m in source['measures'])) and all(((s.get('meter_count'), s.get('meter_unit')) == (4, 4) and s.get('key_mode') == 'major' for s in source.get('state_timeline', []))), 'INTERACTION_SOURCE_SCOPE')
    require(not any(k in source for k in ('grammar_plan', 'polyphony', 'tablature', 'rhythm_section', 'pedal_timeline', 'measure_repeats', 'beat_repeats', 'instrument_techniques')), 'INTERACTION_COMPONENT_SCOPE')
    from score_data_generator.notation.view_bundles import quartet_instrumentation
    quartet_instrumentation(source.get('instrumentation'))
    from .instrumentation import validate_instrumentation
    validate_instrumentation(source)
    require([p['part_id'] for p in source['parts']] == selected and len(source['staves']) == len(source['voices']) == len(selected), 'INTERACTION_TOPOLOGY')
    for part in source['parts']:
        instrument, role, low, high = STATIC_PARTS[PART_IDS.index(part['part_id'])]
        require((part['instrument_id'], part['role']) == (instrument, role) and part['declared_range']['written_min'] == low and (part['declared_range']['written_max'] == high) and (part['transposition_semitones'] == part['transposition_diatonic'] == 0) and (sum((s['part_id'] == part['part_id'] for s in source['staves'])) == 1) and (sum((v['part_id'] == part['part_id'] for v in source['voices'])) == 1), 'INTERACTION_STATIC_TOPOLOGY')


def _validate_cells(source, feature, policy, selected, rows):
    cells = feature["cells"]
    require(type(cells) is list and len(cells) == len(rows)
        and all(type(c) is dict and set(c) == _CELL_FIELDS
            and all(type(c[k]) is str and c[k] for k in ("part_id", "staff_id", "voice_id", "role", "kind", "event_id"))
            and c["kind"] in {"note", "rest", "mrest"}
            and type(c["measure_index"]) is int
            and (c["sounding_midi"] is None or type(c["sounding_midi"]) is int)
            and (c["note_id"] is None or type(c["note_id"]) is str) for c in cells), "INTERACTION_CELL_SCHEMA")
    for cell in cells:
        _ratio(cell["onset"]); _ratio(cell["duration"], positive=True)
        if cell["kind"] == "note":
            # Dict equality alone treats False as 0 and True as 1.  Replay the
            # closed written/sounding types before comparing a cell to events.
            _pitch(cell)
        else:
            require(cell["note_id"] is None and cell["written_pitch"] is None
                and cell["sounding_midi"] is None, "INTERACTION_CELL_NOTE_SCOPE")
    by_id = {c["event_id"]: c for c in cells}
    require(len(by_id) == len(cells) and set(by_id) == {r["event"]["event_id"] for r in rows},
        "INTERACTION_CELL_MEMBERSHIP")
    for row in rows:
        event, note = row["event"], row["note"]
        expected = {"part_id": row["part_id"], "staff_id": row["staff_id"], "voice_id": row["voice_id"],
            "measure_index": row["measure_index"], "onset": _wire(row["onset"]), "duration": _wire(row["duration"]),
            "role": _role(policy, row["part_id"], row["measure_index"]), "kind": event["kind"],
            "event_id": event["event_id"], "note_id": note["note_id"] if note else None,
            "written_pitch": note["written_pitch"] if note else None, "sounding_midi": row["midi"]}
        require(by_id[event["event_id"]] == expected
            and event.get("source_event_id") == event["event_id"], "INTERACTION_PLAN_ACTUAL_BINDING")
    for part in selected:
        for number in range(1, 9):
            actual = sorted((r for r in rows if r["part_id"] == part and r["measure_index"] == number),
                key=lambda r: r["onset"])
            require([(r["onset"], r["duration"], r["event"]["kind"]) for r in actual]
                == _rhythm(policy, source["harmonies"], part, number), "INTERACTION_ROLE_RHYTHM")
    return rows


def _harmonic_attacks(source, rows):
    """The first policy has no ornamental nonharmonic attack selection.

    A held note is checked against harmony at its original attack; a later
    harmony boundary does not silently retune it or manufacture another event.
    """
    intervals = {"major": (0, 4, 7), "minor": (0, 3, 7), "dominant7": (0, 4, 7, 10)}
    harmonies = source.get("harmonies")
    require(type(harmonies) is list and bool(harmonies), "INTERACTION_HARMONY_REQUIRED")
    starts = []
    for harmony in harmonies:
        require(harmony.get("quality") in intervals and harmony.get("root_step") in _NATURALS
            and type(harmony.get("root_alter")) is int, "INTERACTION_HARMONY_SCOPE")
        anchor = harmony["anchor"]
        starts.append((Fraction(anchor["measure_index"] - 1) + _ratio(anchor["onset"]), harmony))
    for row in rows:
        if row["midi"] is None: continue
        active = [(start, harmony) for start, harmony in starts if start <= row["start"]]
        require(bool(active), "INTERACTION_HARMONY_REQUIRED")
        _, harmony = max(active, key=lambda pair: pair[0])
        root = _NATURALS[harmony["root_step"]] + harmony["root_alter"]
        require(row["midi"] % 12 in {(root + interval) % 12 for interval in intervals[harmony["quality"]]},
            "INTERACTION_NONHARMONIC_ATTACK")


def _couplings(feature, policy, rows):
    bindings = feature["coupling_bindings"]
    fields = {"coupling_id", "leader_event_id", "leader_note_id", "follower_event_id", "follower_note_id",
              "measure_index", "onset", "duration"}
    require(type(bindings) is list and all(type(b) is dict and set(b) == fields
        and all(type(b[k]) is str and b[k] for k in ("coupling_id", "leader_event_id", "leader_note_id",
            "follower_event_id", "follower_note_id"))
        and type(b["measure_index"]) is int and 1 <= b["measure_index"] <= 8 for b in bindings),
        "INTERACTION_COUPLING_BINDING_SCHEMA")
    for binding in bindings:
        _ratio(binding["onset"]); _ratio(binding["duration"], positive=True)
    indexed = {b["coupling_id"]: b for b in bindings}
    require(len(indexed) == len(bindings) == len(policy["couplings"])
        and set(indexed) == {c["coupling_id"] for c in policy["couplings"]}, "INTERACTION_COUPLING_BINDINGS")
    observed = []
    for intent in policy["couplings"]:
        selected = []
        for part in (intent["leader_part_id"], intent["follower_part_id"]):
            matches = [r for r in rows if r["part_id"] == part
                and r["measure_index"] == intent["measure_index"] and r["onset"] == Fraction(*intent["onset"])
                and r["duration"] == Fraction(*intent["duration"]) and r["midi"] is not None]
            require(len(matches) == 1, "INTERACTION_COUPLING_ACTUAL_INTERVAL")
            selected.append(matches[0])
        leader, follower = selected
        lp, fp = leader["note"]["written_pitch"], follower["note"]["written_pitch"]
        offset = 0 if intent["kind"] == "unison" else 12
        require(follower["midi"] == leader["midi"] - offset
            and fp == {**lp, "octave": lp["octave"] - (offset // 12)}
            and leader["event"]["event_id"] != follower["event"]["event_id"]
            and leader["note"]["note_id"] != follower["note"]["note_id"], "INTERACTION_COUPLING_PITCH")
        expected = {"coupling_id": intent["coupling_id"], "leader_event_id": leader["event"]["event_id"],
            "leader_note_id": leader["note"]["note_id"], "follower_event_id": follower["event"]["event_id"],
            "follower_note_id": follower["note"]["note_id"], "measure_index": intent["measure_index"],
            "onset": _wire(Fraction(*intent["onset"])), "duration": _wire(Fraction(*intent["duration"]))}
        require(indexed[intent["coupling_id"]] == expected, "INTERACTION_COUPLING_BINDING")
        observed.append({**expected, "kind": intent["kind"], "sounding_midi": [leader["midi"], follower["midi"]]})
    return observed


def _crossings(feature, policy, rows):
    witnesses = feature["crossing_witnesses"]
    fields = {"window_id", "upper_event_id", "lower_event_id", "start_measure", "start_onset", "duration",
              "upper_midi", "lower_midi"}
    require(type(witnesses) is list and all(type(w) is dict and set(w) == fields
        and all(type(w[k]) is str and w[k] for k in ("window_id", "upper_event_id", "lower_event_id"))
        and type(w["start_measure"]) is int and 1 <= w["start_measure"] <= 8
        and all(type(w[k]) is int and 0 <= w[k] <= 127 for k in ("upper_midi", "lower_midi"))
        for w in witnesses),
        "INTERACTION_CROSSING_SCHEMA")
    for witness in witnesses:
        _ratio(witness["start_onset"]); _ratio(witness["duration"], positive=True)
    indexed = {w["window_id"]: w for w in witnesses}
    require(len(indexed) == len(witnesses) == len(policy["crossing_windows"])
        and set(indexed) == {w["window_id"] for w in policy["crossing_windows"]}, "INTERACTION_CROSSING_WITNESSES")
    by_id = {r["event"]["event_id"]: r for r in rows}
    observations = []
    for window in policy["crossing_windows"]:
        positive = []
        for upper in rows:
            if upper["part_id"] != window["upper_part_id"] or upper["midi"] is None: continue
            for lower in rows:
                if lower["part_id"] != window["lower_part_id"] or lower["midi"] is None: continue
                start = max(upper["start"], lower["start"], Fraction(window["start_measure"] - 1))
                end = min(upper["end"], lower["end"], Fraction(window["end_measure"]))
                if end > start and upper["midi"] > lower["midi"]:
                    positive.append({"upper_event_id": upper["event"]["event_id"],
                        "lower_event_id": lower["event"]["event_id"], "start": _wire(start),
                        "duration": _wire(end - start), "upper_midi": upper["midi"], "lower_midi": lower["midi"]})
        require(any(_ratio(p["duration"], positive=True) >= Fraction(*window["minimum_witness_duration"])
            for p in positive), "INTERACTION_CROSSING_REQUIRED")
        stored = indexed[window["window_id"]]
        upper, lower = by_id.get(stored["upper_event_id"]), by_id.get(stored["lower_event_id"])
        require(upper is not None and lower is not None
            and (upper["part_id"], lower["part_id"]) == (window["upper_part_id"], window["lower_part_id"])
            and type(stored["start_measure"]) is int
            and window["start_measure"] <= stored["start_measure"] <= window["end_measure"],
            "INTERACTION_CROSSING_BINDING")
        start = Fraction(stored["start_measure"] - 1) + _ratio(stored["start_onset"])
        duration = _ratio(stored["duration"], positive=True)
        require(upper["midi"] == stored["upper_midi"] and lower["midi"] == stored["lower_midi"]
            and upper["midi"] is not None and lower["midi"] is not None and upper["midi"] > lower["midi"]
            and duration >= Fraction(*window["minimum_witness_duration"])
            and max(upper["start"], lower["start"], Fraction(window["start_measure"] - 1)) <= start
            and start + duration <= min(upper["end"], lower["end"], Fraction(window["end_measure"])),
            "INTERACTION_CROSSING_BINDING")
        observations.append({"window_id": window["window_id"], "stored_witness": stored,
            "actual_positive_intervals": positive})
    return observations


def _rests(policy, rows, selected):
    observations = []
    for intent in policy["full_bar_rests"]:
        if intent["part_id"] not in selected: continue
        for number in intent["measures"]:
            silent = [r for r in rows if r["part_id"] == intent["part_id"] and r["measure_index"] == number]
            reentry = [r for r in rows if r["part_id"] == intent["part_id"]
                and r["measure_index"] == number + 1 and r["onset"] == 0 and r["midi"] is not None]
            require(len(silent) == 1 and silent[0]["event"]["kind"] == "mrest"
                and silent[0]["duration"] == 1 and len(reentry) == 1, "INTERACTION_REST_REENTRY")
            observations.append({"part_id": intent["part_id"], "rest_measure": number,
                "rest_event_id": silent[0]["event"]["event_id"], "reentry_event_id": reentry[0]["event"]["event_id"],
                "absolute_reentry_time": _wire(reentry[0]["start"]), "reentry_sounding_midi": reentry[0]["midi"]})
    return observations


def _variety(policy, rows):
    observations = []
    silent = {(r["part_id"], n) for r in policy["full_bar_rests"] for n in r["measures"]}
    for first, second in combinations(PART_IDS, 2):
        selected = [r for r in rows if r["part_id"] in (first, second)]
        cuts = sorted({r["start"] for r in selected} | {r["end"] for r in selected})
        checked, differing, offsets = 0, 0, set()
        for start, end in zip(cuts, cuts[1:]):
            number = int(start) + 1
            if any((part, number) in silent for part in (first, second)): continue
            if any({first, second} & {c["leader_part_id"], c["follower_part_id"]}
                and max(start, Fraction(c["measure_index"] - 1) + Fraction(*c["onset"]))
                < min(end, Fraction(c["measure_index"] - 1) + Fraction(*c["onset"]) + Fraction(*c["duration"]))
                for c in policy["couplings"]): continue
            a = next(r for r in selected if r["part_id"] == first and r["start"] <= start < r["end"])
            b = next(r for r in selected if r["part_id"] == second and r["start"] <= start < r["end"])
            checked += 1
            differing += ((a["midi"] is None, a["start"] == start, a["duration"])
                != (b["midi"] is None, b["start"] == start, b["duration"]))
            if a["midi"] is not None and b["midi"] is not None: offsets.add(b["midi"] - a["midi"])
        require(checked > 0 and differing > 0, "INTERACTION_COPIED_RHYTHM")
        if (first, second) == PART_IDS[:2]:
            require(len(offsets) >= 2, "INTERACTION_VIOLIN_CONSTANT_OFFSET_COPY")
        observations.append({"part_ids": [first, second], "free_intervals_checked": checked,
            "different_attack_rest_intervals": differing, "actual_pitch_offsets": sorted(offsets)})
    return observations


def validate_interaction_source(source):
    """Validate current semantic/plan bytes and return recomputed observations."""
    if "ensemble_interaction" not in source: return None
    feature, policy = _feature(source)
    projection = feature["projection"]
    selected = list(PART_IDS)
    if projection is not None:
        require(type(projection) is dict and set(projection) == {"source_score_id", "source_semantic_sha256",
            "source_plan_sha256", "selected_part_ids"} and projection["source_score_id"] == source["score_id"]
            and type(projection["selected_part_ids"]) is list and len(projection["selected_part_ids"]) == 1
            and projection["selected_part_ids"][0] in PART_IDS and source.get("view_projection") is not None,
            "INTERACTION_PROJECTION_SCHEMA")
        selected = projection["selected_part_ids"]
        require(feature["coupling_bindings"] == feature["crossing_witnesses"] == [],
            "INTERACTION_PROJECTION_EXTERNAL_RELATIONS")
    else:
        require(source.get("view_projection") is None, "INTERACTION_FULL_SOURCE_REQUIRED")
    # Validate untrusted ownership before registry joins dereference staff and
    # part IDs; a foreign projected event must reject through the same reader.
    rows, _, _, _, _ = _intervals(source)
    _scope(source, selected)
    rows = _validate_cells(source, feature, policy, selected, rows)
    _harmonic_attacks(source, rows)
    result = observe_voice_intervals(source)
    result.update(status="PASSED", policy_id=policy["policy_id"], algorithm_id=ALGORITHM,
        source_semantic_sha256=canonical_digest(source), source_plan_sha256=canonical_digest(feature),
        source_seed=feature["source_seed"], selected_part_ids=selected,
        rest_reentries=_rests(policy, rows, selected), projection_authority="FULL_SOURCE_REQUIRED" if projection else "FULL_SOURCE",
        allocator_bounds="REPORTED_WITHIN_BOUNDS_NOT_INDEPENDENT_EXECUTION_MEASUREMENT")
    if projection is None:
        result.update(couplings=_couplings(feature, policy, rows), crossings=_crossings(feature, policy, rows),
            independent_voice_variety=_variety(policy, rows))
    phrases = []
    cuts = sorted({r["start"] for r in rows} | {r["end"] for r in rows})
    for phrase in policy["phrases"]:
        begin, end = Fraction(phrase["start_measure"] - 1), Fraction(phrase["end_measure"])
        phrase_pairs = [p for p in result["simultaneous_intervals"]
            if begin <= _ratio(p["start"]) and _ratio(p["end"]) <= end]
        motions = _relative_motion(phrase_pairs)
        for part in selected:
            actual = [r for r in rows if r["part_id"] == part
                and phrase["start_measure"] <= r["measure_index"] <= phrase["end_measure"]]
            pitched = sorted((r for r in actual if r["midi"] is not None), key=lambda r: r["start"])
            sustain = sum((b - a for a, b in zip(cuts, cuts[1:])
                if begin <= a < b <= end and any(r["start"] < a < r["end"] for r in pitched)), Fraction(0))
            leaps = Counter(abs(b["midi"] - a["midi"]) for a, b in zip(pitched, pitched[1:]))
            phrases.append({"phrase_id": phrase["phrase_id"], "part_id": part, "role": phrase["roles"][part],
                "event_ids": [r["event"]["event_id"] for r in actual], "attack_count": len(pitched),
                "pitched_duration": _wire(sum((r["duration"] for r in pitched), Fraction(0))),
                "rest_duration": _wire(sum((r["duration"] for r in actual if r["midi"] is None), Fraction(0))),
                "sustain_duration": _wire(sustain), "absolute_attack_times": [_wire(r["start"]) for r in pitched],
                "leap_histogram": {str(k): v for k, v in sorted(leaps.items())},
                "relative_motion": [m for m in motions if part in m["part_ids"]],
                "pitch_range": [min(r["midi"] for r in pitched), max(r["midi"] for r in pitched)] if pitched else None,
                "pitch_contour": [r["midi"] for r in pitched]})
    result["part_phrase_metrics"] = phrases
    return result


def validate_requested_interaction(source, projected=None, request=None):
    projected = source if projected is None else projected
    require(("ensemble_interaction" in source) == (request is not None)
        and ("ensemble_interaction" in projected) == (request is not None), "INTERACTION_REQUEST_REQUIRED")
    if request is None: return None
    from score_data_generator.notation.ensemble_interaction import normalize_policy, policy_from_wire
    require(normalize_policy(request) == request and policy_from_wire(source["ensemble_interaction"]["policy"]) == request,
        "INTERACTION_REQUEST_BINDING")
    full = validate_interaction_source(source)
    if projected is source or projected == source: return full
    result = validate_interaction_source(projected)
    projection = projected["ensemble_interaction"]["projection"]
    require(projection is not None and projection["source_semantic_sha256"] == canonical_digest(source)
        and projection["source_plan_sha256"] == canonical_digest(source["ensemble_interaction"]),
        "INTERACTION_PROJECTION_SOURCE_BINDING")
    selected = projection["selected_part_ids"]
    expected = {**source["ensemble_interaction"],
        "cells": [c for c in source["ensemble_interaction"]["cells"] if c["part_id"] in selected],
        "coupling_bindings": [], "crossing_witnesses": [], "projection": projection}
    require(projected["ensemble_interaction"] == expected
        and projected["events"] == [e for e in source["events"] if e["voice_id"]
            in {v["voice_id"] for v in source["voices"] if v["part_id"] in selected}],
        "INTERACTION_PROJECTION_OWNED_EVENTS")
    result["projection_authority"] = "INDEPENDENTLY_BOUND_TO_PACKAGED_FULL_SOURCE"
    return result


def validate_origin_interaction(identity, parents):
    active = [p["source_ensemble_interaction_request"] for p in parents if "source_ensemble_interaction_request" in p]
    if not active: return
    from score_data_generator.notation.ensemble_interaction import normalize_policy
    for request in active:
        require(normalize_policy(request) == request, "INTERACTION_ORIGIN_REQUEST")
    require(type(identity.get("algorithms")) is dict
        and identity["algorithms"].get("ensemble_interaction") == ALGORITHM, "INTERACTION_ALGORITHM_BINDING")
