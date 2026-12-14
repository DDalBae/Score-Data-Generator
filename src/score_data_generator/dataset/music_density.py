"""Exact source-time density observations without generator or image imports.

Onsets count notated pitched events. Attacks require a fresh untied leaf; a
partially tied chord can have one event attack and several continuing leaves.
Chord leaves never add metrical duration. Grace notes have no metrical density.
"""
from collections import Counter, defaultdict
from fractions import Fraction

from .contract import require
from .grouped_graph import _index, _ratio

MEASUREMENT_POLICY = "source-rational-attack-overlap-v1"
FAST_MAX_DURATION = Fraction(1, 16)


def requested(semantic):
    """Historical polyphony, or the explicit common phrase-observation scope."""
    from score_data_generator.notation.phrase_texture import selected
    return semantic.get('polyphony') is not None or selected(semantic.get('score_variation'))


def rational(value):
    value = Fraction(value)
    return {"numerator": value.numerator, "denominator": value.denominator}


def _union(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _length(intervals):
    return sum((end - start for start, end in _union(intervals)), Fraction(0))


def _intersections(first, second):
    first, second = _union(first), _union(second)
    found, i, j = [], 0, 0
    while i < len(first) and j < len(second):
        start, end = max(first[i][0], second[j][0]), min(first[i][1], second[j][1])
        if start < end:
            found.append((start, end))
        if first[i][1] <= second[j][1]:
            i += 1
        else:
            j += 1
    return found


def _longest_run(events):
    longest = current = None
    for event in events:
        if not event["fast"]:
            current = None
            continue
        if current is None or current["end"] != event["start"]:
            current = {"start": event["start"], "end": event["end"], "event_count": 1,
                "start_measure": event["measure"], "end_measure": event["measure"]}
        else:
            current = {**current, "end": event["end"], "event_count": current["event_count"] + 1,
                "end_measure": event["measure"]}
        if longest is None or current["end"] - current["start"] > longest["end"] - longest["start"]:
            longest = current
    if longest is None:
        return {"event_count": 0, "duration": rational(0), "start_measure": None, "end_measure": None}
    return {"event_count": longest["event_count"], "duration": rational(longest["end"] - longest["start"]),
        "start_measure": longest["start_measure"], "end_measure": longest["end_measure"],
        "source_start": rational(longest["start"]), "source_end": rational(longest["end"])}


def measure_source_density(semantic, *, measure_numbers=None, voice_ids=None):
    """Measure actual serialized music over exact selected source measures.

    Durations use whole-note units; rates use four quarter lengths per whole
    note. Noncontiguous selections never bridge a gap into a continuous run.
    """
    events = _index(semantic["events"], "event_id", "DENSITY_EVENT_IDS")
    voices = _index(semantic["voices"], "voice_id", "DENSITY_VOICE_IDS")
    measures = {m["number"]: m for m in semantic["measures"]}
    require(len(measures) == len(semantic["measures"]) and list(measures) == sorted(measures), "DENSITY_MEASURE_ORDER")
    chosen = list(measures) if measure_numbers is None else list(measure_numbers)
    selected_voices = list(voices) if voice_ids is None else list(voice_ids)
    require(chosen and chosen == sorted(set(chosen)) and set(chosen) <= set(measures), "DENSITY_MEASURE_SELECTION")
    require(selected_voices and len(set(selected_voices)) == len(selected_voices)
        and set(selected_voices) <= set(voices), "DENSITY_VOICE_SELECTION")
    starts, ends, elapsed = {}, {}, Fraction(0)
    for number, measure in measures.items():
        duration = _ratio(measure["duration"])
        require(duration > 0, "DENSITY_MEASURE_DURATION")
        starts[number], ends[number] = elapsed, elapsed + duration
        elapsed += duration
    notes = {}
    for identity, event in events.items():
        require(event["voice_id"] in voices and event["measure_index"] in measures, "DENSITY_EVENT_OWNER")
        start, duration = _ratio(event["onset"]), _ratio(event["duration"])
        require(start >= 0 and duration > 0 and start + duration <= _ratio(measures[event["measure_index"]]["duration"]),
            "DENSITY_EVENT_TIME")
        for note in event["notes"]:
            require(note["note_id"] not in notes, "DENSITY_NOTE_IDS")
            notes[note["note_id"]] = (event, note)
    incoming = set()
    for relation in semantic.get("relations", []):
        if relation["kind"] != "tie":
            continue
        ids = relation["note_ids"]
        require(len(ids) == 2 and all(identity in notes for identity in ids) and ids[1] not in incoming,
            "DENSITY_TIE_ENDPOINTS")
        (first, a), (second, b) = (notes[identity] for identity in ids)
        require(first["voice_id"] == second["voice_id"]
            and starts[first["measure_index"]] + _ratio(first["onset"]) + _ratio(first["duration"])
                == starts[second["measure_index"]] + _ratio(second["onset"])
            and a.get("written_pitch") == b.get("written_pitch") and a.get("sounding_midi") == b.get("sounding_midi")
            and relation["event_ids"] == [first["event_id"], second["event_id"]], "DENSITY_TIE_TIME_PITCH_VOICE")
        incoming.add(ids[1])
    by_voice = {identity: [] for identity in selected_voices}
    for event in events.values():
        if event["voice_id"] not in by_voice or event["measure_index"] not in chosen:
            continue
        duration = _ratio(event["duration"])
        fresh = sum(note["note_id"] not in incoming for note in event["notes"])
        start = starts[event["measure_index"]] + _ratio(event["onset"])
        by_voice[event["voice_id"]].append({"id": event["event_id"], "measure": event["measure_index"],
            "start": start, "end": start + duration, "duration": duration, "notes": len(event["notes"]),
            "fresh": fresh, "fast": fresh > 0 and duration <= FAST_MAX_DURATION,
            "base": event["notated_duration"]["base"]})
    window_duration = sum((ends[n] - starts[n] for n in chosen), Fraction(0))
    per_voice, active_intervals, by_bar = [], {}, {}
    by_staff = {s["staff_id"]: s["part_id"] for s in semantic["staves"]}
    parts = {identity: v.get("part_id", by_staff[v["semantic_staff_id"]]) for identity, v in voices.items()}
    for identity, local in by_voice.items():
        local.sort(key=lambda event: event["start"])
        require(all(a["end"] <= b["start"] for a, b in zip(local, local[1:])), "DENSITY_VOICE_OVERLAP")
        active_intervals[identity] = _union([(e["start"], e["end"]) for e in local if e["notes"]])
        by_bar[identity] = defaultdict(list)
        for event in local:
            by_bar[identity][event["measure"]].append(event)
    for identity, local in by_voice.items():
        pitched = [e for e in local if e["notes"]]
        attacks = sum(e["fresh"] > 0 for e in pitched)
        bases = Counter(e["base"] for e in pitched)
        fast = [(e["start"], e["end"]) for e in local if e["fast"]]
        bars = []
        for number in chosen:
            here = by_bar[identity][number]
            pattern = [(e["start"] - starts[number], e["duration"], bool(e["notes"])) for e in here]
            other = []
            for other_id in by_voice:
                if other_id == identity or parts[other_id] != parts[identity]:
                    continue
                other_here = by_bar[other_id][number]
                other_pattern = [(e["start"] - starts[number], e["duration"], bool(e["notes"])) for e in other_here]
                if other_pattern != pattern:
                    other.extend((e["start"], e["end"]) for e in other_here if e["notes"])
            local_fast = [(e["start"], e["end"]) for e in here if e["fast"]]
            duration = ends[number] - starts[number]
            bars.append({"measure_number": number, "measure_kind": measures[number].get("kind", "complete"),
                "duration": rational(duration), "onsets": sum(bool(e["notes"]) for e in here),
                "event_attacks": sum(e["fresh"] > 0 for e in here), "fresh_leaf_attacks": sum(e["fresh"] for e in here),
                "fast_duration": rational(_length(local_fast)), "fast_fraction": rational(_length(local_fast) / duration),
                "fast_overlap_other_rhythm_same_part": rational(_length(_intersections(local_fast, other))),
                "active_duration": rational(_length([(e["start"], e["end"]) for e in here if e["notes"]]))})
        per_voice.append({"voice_id": identity, "part_id": parts[identity], "role": voices[identity].get("role"),
            "pitched_onsets": len(pitched), "event_attacks": attacks,
            "fresh_leaf_attacks": sum(e["fresh"] for e in pitched),
            "tied_continuation_leaves": sum(e["notes"] - e["fresh"] for e in pitched),
            "onsets_per_quarter": rational(Fraction(len(pitched), 1) / (4 * window_duration)),
            "attacks_per_quarter": rational(Fraction(attacks, 1) / (4 * window_duration)),
            "notated_base_counts": {str(k): v for k, v in sorted(bases.items())},
            "notated_fast_base_shares": {str(base): rational(Fraction(bases[base], len(pitched))) if pitched else rational(0)
                for base in (16, 32, 64)},
            "chord_cardinality_counts": {str(k): v for k, v in sorted(Counter(e["notes"] for e in pitched).items())},
            "active_duration": rational(_length(active_intervals[identity])), "fast_duration": rational(_length(fast)),
            "longest_fast_run": _longest_run(local), "measures": bars})
    boundaries = defaultdict(list)
    for identity, intervals in active_intervals.items():
        for start, end in intervals:
            boundaries[start].append((identity, 1))
            boundaries[end].append((identity, -1))
    for number in chosen:
        boundaries[starts[number]]
        boundaries[ends[number]]
    active, duration_by_count = set(), defaultdict(Fraction)
    points = sorted(boundaries)
    selected_ranges = _union([(starts[n], ends[n]) for n in chosen])
    range_index = 0
    for index, point in enumerate(points[:-1]):
        for identity, delta in sorted(boundaries[point], key=lambda row: row[1]):
            active.discard(identity) if delta < 0 else active.add(identity)
        end = points[index + 1]
        while range_index < len(selected_ranges) and selected_ranges[range_index][1] <= point:
            range_index += 1
        if range_index < len(selected_ranges) and selected_ranges[range_index][0] <= point and end <= selected_ranges[range_index][1]:
            duration_by_count[len(active)] += end - point
    require(sum(duration_by_count.values(), Fraction(0)) == window_duration, "DENSITY_OVERLAP_PARTITION")
    selected_events = {e["id"] for values in by_voice.values() for e in values}
    tuplets = [r for r in semantic.get("relations", []) if r["kind"] == "tuplet" and set(r["event_ids"]) <= selected_events]
    return {"schema_version": "omr_source_music_density_v1", "measurement_policy": MEASUREMENT_POLICY,
        "score_id": semantic["score_id"], "measure_numbers": chosen, "voice_ids": selected_voices,
        "window_scope": "WHOLE_SELECTED_SEMANTIC_SCORE" if measure_numbers is None else "EXPLICIT_SOURCE_MEASURE_WINDOW",
        "metrical_duration": rational(window_duration), "quarter_lengths": rational(4 * window_duration),
        "voices": per_voice, "max_simultaneously_active_voices": max(duration_by_count, default=0),
        "duration_by_active_voice_count": {str(k): rational(v) for k, v in sorted(duration_by_count.items())},
        "complete_tuplet_ratio_counts": dict(sorted(Counter(':'.join(map(str, r["ratio"])) for r in tuplets).items())),
        "fast_definition": {"maximum_actual_duration": rational(FAST_MAX_DURATION), "requires_fresh_untied_leaf": True,
            "grace_notes_included": False},
        "scope": "actual_source_rational_time; chord_leaves_do_not_add_time; sustained_ties_remain_active; not_performance_or_ink_density"}


def validate_polyphony_density(semantic):
    """Qualify every declared sustained window from actual untied event time."""
    profile = semantic.get("polyphony")
    if profile is None:
        return None
    from .accompaniment_patterns import is_accompaniment, validate_accompaniment_source
    if is_accompaniment(profile):
        return validate_accompaniment_source(semantic)
    varied = (type(profile) is dict and type(profile.get("policy")) is dict
        and profile["policy"].get("policy_id") == "sustained-piano-polyphony-v3")
    require(type(profile) is dict and set(profile) == {"policy", "part_id", "voice_roles", "windows"}
        | ({"phrase_variation"} if varied else set()), "POLYPHONY_DENSITY_PROFILE")
    policy = profile["policy"]
    require(type(policy) is dict and policy.get("policy_id") in {"sustained-piano-polyphony-v1", "sustained-piano-polyphony-v2", "sustained-piano-polyphony-v3"}
        and all(type(policy.get(k)) is int and 1 <= policy[k] <= 1000 for k in ("min_fast_per_mille", "min_overlap_per_mille")),
        "POLYPHONY_DENSITY_THRESHOLDS")
    part_ids = {p["part_id"] for p in semantic["parts"]}
    if profile["part_id"] not in part_ids and semantic.get("view_projection") is not None:
        require(profile["part_id"] in semantic["view_projection"]["source_part_ids"], "POLYPHONY_DENSITY_VIEW_SOURCE")
        return {"status": "NOT_APPLICABLE_SELECTED_VIEW_EXCLUDES_PIANO", "part_id": profile["part_id"]}
    require(profile["part_id"] in part_ids, "POLYPHONY_DENSITY_PART")
    roles = _index(profile["voice_roles"], "voice_id", "POLYPHONY_DENSITY_ROLES")
    voice_map = _index(semantic["voices"], "voice_id", "POLYPHONY_DENSITY_VOICES")
    staves = {s["staff_id"]: s["part_id"] for s in semantic["staves"]}
    require(roles and set(roles) <= set(voice_map)
        and all(voice_map[v].get("part_id", staves[voice_map[v]["semantic_staff_id"]]) == profile["part_id"] for v in roles),
        "POLYPHONY_DENSITY_ROLE_PART")
    require(type(profile["windows"]) is list and profile["windows"], "POLYPHONY_DENSITY_WINDOWS")
    if varied:
        require(1 <= len(profile["windows"]) <= 2, "POLYPHONY_V3_WINDOW_COUNT")
    windows, observed_numbers = [], set()
    for window in profile["windows"]:
        require(type(window) is dict and set(window) == {"start_measure", "end_measure", "fast_voice_id", "support_voice_ids"}
            and type(window["start_measure"]) is int and type(window["end_measure"]) is int
            and (1 <= window["end_measure"] - window["start_measure"] + 1 <= 3 if varied else
                window["end_measure"] - window["start_measure"] + 1 >= 4), "POLYPHONY_DENSITY_SUSTAINED_WINDOW")
        fast, support = window["fast_voice_id"], window["support_voice_ids"]
        require(fast in roles and type(support) is list and support and len(set(support)) == len(support)
            and fast not in support and set(support) <= set(roles), "POLYPHONY_DENSITY_SUPPORT_VOICES")
        numbers = list(range(window["start_measure"], window["end_measure"] + 1))
        if varied:
            require(not observed_numbers.intersection(numbers), "POLYPHONY_V3_WINDOW_OVERLAP")
        actual = measure_source_density(semantic, measure_numbers=numbers, voice_ids=[fast, *support])
        row = next(v for v in actual["voices"] if v["voice_id"] == fast)
        bars = []
        for bar in row["measures"]:
            duration, fast_duration = _ratio(bar["duration"]), _ratio(bar["fast_duration"])
            overlap = _ratio(bar["fast_overlap_other_rhythm_same_part"])
            require(bar["measure_kind"] == "complete" and fast_duration * 1000 >= duration * policy["min_fast_per_mille"],
                "POLYPHONY_DENSITY_FAST_PHRASE_COVERAGE")
            require(fast_duration > 0 and overlap * 1000 >= fast_duration * policy["min_overlap_per_mille"],
                "POLYPHONY_DENSITY_INDEPENDENT_OVERLAP")
            bars.append({"measure_number": bar["measure_number"], "fast_fraction": bar["fast_fraction"],
                "overlap_fraction_of_fast_time": rational(overlap / fast_duration),
                "event_attacks": bar["event_attacks"], "fresh_leaf_attacks": bar["fresh_leaf_attacks"]})
        observed_numbers.update(numbers)
        windows.append({**window, "status": "PASSED", "measures": bars,
            "longest_fast_run": row["longest_fast_run"], "quarter_lengths": actual["quarter_lengths"]})
    all_duration = sum((_ratio(m["duration"]) for m in semantic["measures"]), Fraction(0))
    window_duration = sum((_ratio(m["duration"]) for m in semantic["measures"] if m["number"] in observed_numbers), Fraction(0))
    return {"status": "PASSED", "measurement_policy": MEASUREMENT_POLICY, "part_id": profile["part_id"],
        "windows": windows, "observed_fast_phrase_measure_numbers": sorted(observed_numbers),
        "declared_phrase_fraction_of_source_time": rational(window_duration / all_duration),
        "thresholds": {key: policy[key] for key in ("min_fast_per_mille", "min_overlap_per_mille")}}
