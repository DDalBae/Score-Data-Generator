"""Portable observations of principal attacks, without generating expected music.

The input is a saved source graph. This is a measurement owner, not a substitute
for source validation. Incoming ties exclude only their exact destination leaf;
grace groups are counted separately and never enter metrical attack statistics.
"""
from fractions import Fraction


_STEPS = "cdefgab"
_SEMITONES = (0, 2, 4, 5, 7, 9, 11)


def _ratio(value):
    if (type(value) is not dict or type(value.get("numerator")) is not int
            or type(value.get("denominator")) is not int or value["denominator"] <= 0):
        raise ValueError("ATTACK_METRICS_FRACTION")
    return Fraction(value["numerator"], value["denominator"])


def _wire(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def _pitch(pitch):
    step = pitch.get("step")
    if (type(step) is not str or len(step) != 1 or step not in _STEPS or type(pitch.get("octave")) is not int
            or type(pitch.get("alter")) is not int):
        raise ValueError("ATTACK_METRICS_PITCH")
    index = _STEPS.index(step)
    return ((pitch["octave"] + 1) * 12 + _SEMITONES[index] + pitch["alter"],
            pitch["octave"] * 7 + index)


def _pairs(attacks, strict):
    pairs = []
    for first, last in zip(attacks, attacks[1:]):
        contiguous = first["end"] == last["absolute_onset"]
        if strict and not contiguous:
            continue
        pairs.append({"first_event_id": first["event_id"], "last_event_id": last["event_id"],
            "contiguous": contiguous, "equal": first["sounding_midi"] == last["sounding_midi"]})
    run = longest = int(bool(attacks))
    for first, last in zip(attacks, attacks[1:]):
        eligible = not strict or first["end"] == last["absolute_onset"]
        run = run + 1 if eligible and first["sounding_midi"] == last["sounding_midi"] else 1
        longest = max(longest, run)
    equal = sum(row["equal"] for row in pairs)
    return {"eligible_pairs": len(pairs), "equal_pairs": equal,
            "equal_pair_fraction": _wire(Fraction(equal, len(pairs))) if pairs else None,
            "longest_equal_run_attacks": longest, "pairs": pairs}


def measure_voice(source, voice_id, start_measure=1, end_measure=None):
    """Return JSON-safe counts, pitch palettes and relative attack patterns.

    Strict pairs are consecutive principal attacks whose original event end is
    exactly the next onset. Rests, gaps and intervening tie-only events break
    that chain. ``next_attack`` also compares successive attacks across those
    gaps; it does not imply uninterrupted sound. A partial tie contributes only
    its newly struck leaves. Chord sets are sorted and deduplicated for pitch
    repetition, while ``new_leaf_attack_count`` retains actual leaf multiplicity.

    ``written_midi`` follows source written_pitch, including its notated ottava
    displacement. ``unshifted_written_midi`` reverses only that displacement;
    sounding values include instrumental transposition. Display position is not
    interpreted as a new sounding pitch. Relative patterns use sounding pitches
    and sounding diatonic indices, anchored at the first attack's lowest value.
    """
    voices = [row for row in source["voices"] if row["voice_id"] == voice_id]
    if len(voices) != 1:
        raise ValueError("ATTACK_METRICS_VOICE")
    voice = voices[0]
    parts = [row for row in source["parts"] if row["part_id"] == voice["part_id"]]
    if len(parts) != 1:
        raise ValueError("ATTACK_METRICS_PART")
    part = parts[0]
    measures = source["measures"]
    end_measure = len(measures) if end_measure is None else end_measure
    if (type(start_measure) is not int or type(end_measure) is not int
            or not 1 <= start_measure <= end_measure <= len(measures)):
        raise ValueError("ATTACK_METRICS_MEASURE_RANGE")
    offsets, position = {}, Fraction(0)
    for index, measure in enumerate(measures, 1):
        offsets[index] = position
        position += _ratio(measure["duration"])
    all_events = {row["event_id"]: row for row in source["events"]}
    if len(all_events) != len(source["events"]):
        raise ValueError("ATTACK_METRICS_EVENT_IDENTITY")
    incoming = set()
    for relation in source["relations"]:
        if relation["kind"] == "tie":
            if len(relation["note_ids"]) != 2:
                raise ValueError("ATTACK_METRICS_TIE_LEAVES")
            incoming.add(relation["note_ids"][-1])
    selected = sorted((event for event in source["events"]
        if event["voice_id"] == voice_id and start_measure <= event["measure_index"] <= end_measure),
        key=lambda event: (event["measure_index"], _ratio(event["onset"]), event["event_id"]))
    attacks, continuations, rests = [], 0, 0
    for event in selected:
        if not event["notes"]:
            rests += 1
            continue
        if event.get("sound_kind", "pitched") != "pitched":
            raise ValueError("ATTACK_METRICS_UNPITCHED_VOICE")
        onset = _ratio(event["onset"])
        absolute = offsets[event["measure_index"]] + onset
        states = [state for state in source.get("state_timeline", ())
            if state["staff_id"] == event["semantic_staff_id"]
            and (state["measure_index"], _ratio(state["onset"])) <= (event["measure_index"], onset)]
        active = max(states, key=lambda state: (state["measure_index"], _ratio(state["onset"]))) if states else part
        transposition = active["transposition_semitones"]
        diatonic_transposition = active["transposition_diatonic"]
        shift = 0
        for relation in source["relations"]:
            if relation["kind"] != "ottava" or relation["staff_id"] != event["display_staff_id"]:
                continue
            first, last = (all_events[relation["event_ids"][index]] for index in (0, -1))
            if (offsets[first["measure_index"]] + _ratio(first["onset"]) <= absolute
                    <= offsets[last["measure_index"]] + _ratio(last["onset"])):
                shift += int(relation["value"])
        leaves = []
        for note in event["notes"]:
            if note["note_id"] in incoming:
                continuations += 1
                continue
            written_midi, written_diatonic = _pitch(note["written_pitch"])
            if (type(note["sounding_midi"]) is not int
                    or note["sounding_midi"] != written_midi + transposition + 12 * shift):
                raise ValueError("ATTACK_METRICS_SOUNDING_PITCH")
            leaves.append({"note_id": note["note_id"], "sounding_midi": note["sounding_midi"],
                "written_pitch": dict(note["written_pitch"]), "written_midi": written_midi,
                "written_diatonic": written_diatonic, "ottava_octaves": shift,
                "unshifted_written_midi": written_midi + 12 * shift,
                "sounding_diatonic": written_diatonic + diatonic_transposition + 7 * shift})
        if not leaves:
            continue
        attacks.append({"event_id": event["event_id"], "measure_index": event["measure_index"],
            "onset": _wire(onset), "absolute_onset": _wire(absolute),
            "end": _wire(absolute + _ratio(event["duration"])),
            "new_leaves": sorted(leaves, key=lambda note: (note["sounding_midi"], note["note_id"])),
            "sounding_midi": sorted({note["sounding_midi"] for note in leaves}),
            "sounding_diatonic": sorted({note["sounding_diatonic"] for note in leaves})})
    graces = [group for group in source.get("grace_groups", ())
        if group["anchor_event_id"] in all_events
        and all_events[group["anchor_event_id"]]["voice_id"] == voice_id
        and start_measure <= all_events[group["anchor_event_id"]]["measure_index"] <= end_measure]
    def relative(key):
        return [[pitch - attacks[0][key][0] for pitch in attack[key]] for attack in attacks] if attacks else []
    return {"definition": "principal-new-leaf-attacks-v1", "voice_id": voice_id,
        "part_id": voice["part_id"], "start_measure": start_measure, "end_measure": end_measure,
        "principal_attack_count": len(attacks),
        "new_leaf_attack_count": sum(len(attack["new_leaves"]) for attack in attacks),
        "tie_continuation_leaf_count": continuations, "rest_event_count": rests,
        "excluded_grace_group_count": len(graces),
        "excluded_grace_leaf_count": sum(len(group["notes"]) for group in graces),
        "strict_adjacent": _pairs(attacks, True), "next_attack": _pairs(attacks, False),
        "sounding_palette": sorted({pitch for attack in attacks for pitch in attack["sounding_midi"]}),
        "written_palette": sorted({note["written_midi"] for attack in attacks for note in attack["new_leaves"]}),
        "relative_sounding_pattern": relative("sounding_midi"),
        "relative_diatonic_pattern": relative("sounding_diatonic"), "attacks": attacks}
