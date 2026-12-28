"""Independent typed hit, exact beat and selected-part band checks."""
from bisect import bisect_right
from fractions import Fraction

from score_data_generator.notation.rhythm_section import (RhythmSectionPolicy, normalize_rhythm_section,
    beat_cells, role_for_part, fill_measures)
from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID, kit_mapping
from .contract import require, canonical_digest
from .percussion_graph import _fraction


_STEPS = dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)


def _chord(harmony):
    from .continuity import INTERVALS
    root = _STEPS[harmony['root_step']] + harmony['root_alter']
    return {(root+k) % 12 for k in INTERVALS[harmony['quality']]}


def _check_progression(semantic, policy):
    from score_data_generator.notation.band_development import chord_slots
    from .part_cue_overlay import _signature
    slots = chord_slots(policy)
    require(len(semantic['harmonies']) == len(slots), 'BAND_HARMONIC_CLOCK')
    pitched = {s['staff_id'] for s in semantic['staves'] if s['sound_kind'] == 'pitched'}
    keys = {s['concert_key_fifths'] for s in semantic['state_timeline'] if s['staff_id'] in pitched}
    require(not pitched or len(keys) == 1, 'BAND_CONCERT_KEY')
    for h, slot in zip(semantic['harmonies'], slots, strict=True):
        require(h['anchor']['measure_index'] == slot.bar
                and _fraction(h['anchor']['onset']) == slot.onset
                and _fraction(h['duration']) == slot.duration and h['quality'] == slot.quality
                and h['extension'] == (7 if slot.quality.endswith('7') else None)
                and (h['bass_step'] is not None) == slot.inversion, 'BAND_HARMONIC_CLOCK')
        if pitched:
            fifths, = keys
            degree = (4 * fifths + slot.degree - 1) % 7
            root = 'cdefgab'[degree]
            bass = 'cdefgab'[(degree+2) % 7] if slot.inversion else None
            require(h['root_step'] == root and h['root_alter'] == _signature(root, fifths)
                    and h['bass_step'] == bass and h['bass_alter'] == (
                        _signature(bass, fifths) if bass else 0), 'BAND_HARMONIC_DEGREE')


def _bass_pitch_check(semantic, event, connecting, policy, part, starts, by_voice):
    harmonies = semantic["harmonies"]
    time = (event["measure_index"], _fraction(event["onset"]))
    stop = bisect_right(starts, time)
    require(stop > 0, 'BAND_BASS_BEFORE_HARMONY')
    current = harmonies[stop-1]
    target = harmonies[stop] if connecting and stop < len(harmonies) else current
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
        if policy.selection_mode:
            target_time = target['anchor']['measure_index'], _fraction(target['anchor']['onset'])
            arrival = next((e for e in by_voice[event['voice_id']].get(target_time[0], ())
                            if _fraction(e['onset']) == target_time[1]), None)
            require(target_time > time and arrival and len(arrival['notes']) == 1
                    and abs(note['sounding_midi'] - arrival['notes'][0]['sounding_midi']) in (1, 2),
                    'BAND_BASS_CONNECTION_ARRIVAL')
    elif policy.selection_mode:
        from score_data_generator.notation.band_development import bass_keys
        piano = part['instrument_id'] == 'piano'
        bounds = part['declared_range']
        lo, hi = bounds['sounding_min'], bounds['sounding_max']
        center = 48 if piano else (lo + hi) // 2
        domain = [key for key in range(lo, hi+1) if key % 12 in _chord(current)]
        structural = time[1] == _fraction(current['anchor']['onset'])
        expected = bass_keys(policy, *time, 'piano' if piano else 'bass',
                             domain, center, root, structural)
        require(note['sounding_midi'] == expected and (not structural or distance == 0),
                'BAND_BASS_HARMONIC_MOTION')
    else:
        require(distance == 0,"BAND_BASS_HARMONY_ROOT")


def validate_requested_band(source, selected, request):
    plan = source.get("rhythm_section")
    require((plan is not None) == (request is not None), "SOURCE_BAND_REQUEST_REQUIRED")
    if request is not None:
        require(type(request) is dict and set(request) == {"policy", "density"}
            and plan.get("policy") == request["policy"] and plan.get("density") == request["density"]
            and selected.get("rhythm_section") == plan, "SOURCE_BAND_REQUEST_BINDING")


def _band_beam_groups(semantic, by_voice, policy):
    """Reconstruct each contiguous run from actual written events and meter."""
    from itertools import groupby
    pulse = Fraction(3,8) if policy.groove=='compound_backbeat' else Fraction(1,4)
    actual = [r for r in semantic['relations'] if r['kind']=='beam']
    declared = {tuple(r['event_ids']): r for r in actual}
    require(len(declared)==len(actual), 'BAND_BEAM_DUPLICATE')
    bound = {}

    def interval(e):
        note = e['notated_duration']
        if (not e['notes'] or note['base']<8 or e.get('tuplet_group_id')
                or e['semantic_staff_id']!=e['display_staff_id']):
            return None
        at = _fraction(e['onset'])
        i = at // pulse
        if at+_fraction(e['duration']) <= (i+1)*pulse:
            return i, e['semantic_staff_id']
        return None

    for voice, bars in by_voice.items():
        for events in bars.values():
            ordered = sorted(events,key=lambda e:_fraction(e['onset']))
            for group, it in groupby(ordered,interval):
                run = list(it)
                if group is None or len(run)<2:
                    continue
                ids = tuple(e['event_id'] for e in run)
                require(all(_fraction(a['onset'])+_fraction(a['duration'])==_fraction(b['onset'])
                            for a,b in zip(run,run[1:])), 'BAND_BEAM_CONTINUITY')
                relation = declared.pop(ids,None)
                levels = [e['notated_duration']['base'].bit_length()-3 for e in run]
                require(relation and relation['voice_id']==voice and relation['staff_id']==group[1]
                        and relation['beam_levels']==levels and not relation['breaks']
                        and all(type(n) is int for n in relation['beam_levels']), 'BAND_BEAM_RUN')
                bound.update(dict.fromkeys(ids, relation['relation_id']))
    require(not declared and all(e.get('beam_group_id')==bound.get(e['event_id'])
                                for e in semantic['events']), 'BAND_BEAM_MEMBERSHIP')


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
    if policy.selection_mode:
        _check_progression(semantic, policy)
    require(plan["fill_measures"] == list(fill_measures(policy, len(measures)))
        and all(type(n) is int for n in plan["fill_measures"]), "BAND_FILL_PLAN")
    parts = {p["part_id"]: p for p in semantic["parts"]}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    from .tab_bends import validate_source_bends
    bends = validate_source_bends(semantic)
    bend_events = {r["event_id"] for r in bends.values()}
    actual_hit_count = 0
    starts = [(h['anchor']['measure_index'], _fraction(h['anchor']['onset']))
              for h in semantic['harmonies']]
    require(all(a < b for a, b in zip(starts, starts[1:])), 'BAND_HARMONIC_ORDER')
    by_voice = {v['voice_id']: {} for v in semantic['voices']}
    for event in semantic['events']:
        require(event['voice_id'] in by_voice, 'BAND_VOICE_OWNER')
        by_voice[event['voice_id']].setdefault(event['measure_index'], []).append(event)
    for voice in semantic["voices"]:
        part = parts[voice["part_id"]]
        role = role_for_part(part["instrument_id"], voice["number"])
        if role is None:
            if policy.melody_strategy is not None:
                _check_band_line(semantic, policy, plan['density'], part, voice, starts, by_voice)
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
            rows = sorted(by_voice[voice['voice_id']].get(measure['number'], ()),
                          key=lambda e: _fraction(e["onset"]))
            require(len(rows) == len(expected), "BAND_ACTUAL_CELL_COUNT")
            guitar = {}
            if role=='guitar' and policy.selection_mode and policy.form=='auto':
                from score_data_generator.notation.band_development import guitar_members
                for h in semantic['harmonies']:
                    if h['anchor']['measure_index'] != measure['number']:
                        continue
                    at = _fraction(h['anchor']['onset'])
                    end = at + _fraction(h['duration'])
                    local = [e for e in rows if e['notes'] and e['event_id'] not in bend_events
                             and at <= _fraction(e['onset']) < end]
                    if not local:
                        continue
                    base = tuple(n['sounding_midi'] for n in local[0]['notes'])
                    require(len(base)==3 and tuple(sorted(set(base))) == base, 'BAND_GUITAR_GRIP')
                    members = guitar_members(policy,plan['density'],measure['number'],at,
                                             [_fraction(e['onset']) for e in local])
                    for e, subset in zip(local,members,strict=True):
                        signature = tuple(base[lane] for lane in subset)
                        require(tuple(n['sounding_midi'] for n in e['notes']) == signature and
                                e['kind']==('chord' if len(signature)>1 else 'note'),
                                'BAND_GUITAR_MEMBER_PROJECTION')
                        guitar[e['event_id']] = len(signature)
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
                    expected_size = (0 if rest else guitar.get(event['event_id'],3)
                        if role=='guitar' and event['event_id'] not in bend_events else 1)
                    require(event["sound_kind"] == "pitched" and len(event["notes"]) == expected_size,
                            "BAND_PITCHED_ROLE_CARDINALITY")
                    if role == "bass" and not rest:
                        _bass_pitch_check(semantic, event, connecting, policy, part, starts, by_voice)
                    if policy.selection_mode and role == 'guitar' and not rest:
                        idx = bisect_right(starts, (measure['number'], onset)) - 1
                        require(idx >= 0 and starts[idx][0] == measure['number'], 'BAND_GUITAR_ANCHOR')
                        h = semantic['harmonies'][idx]
                        require(onset < starts[idx][1] + _fraction(h['duration']), 'BAND_GUITAR_DURATION')
                        require(all(n['sounding_midi'] % 12 in _chord(h) for n in event['notes']),
                                'BAND_GUITAR_HARMONY')
            require(sum((_fraction(e["duration"]) for e in rows), Fraction()) == _fraction(measure["duration"]), "BAND_MEASURE_TIME")
    if policy.selection_mode and policy.form=='auto':
        _band_beam_groups(semantic, by_voice, policy)
    return {"status": "PASSED", "actual_typed_hits": actual_hit_count,
            "scope": "selected source parts; native glyph ownership is checked by common visual joins"}


def _check_band_line(semantic, policy, density, part, voice, starts, by_voice):
    from score_data_generator.notation.rhythm_section import band_line_bar, line_pitch_ranks
    from .part_cue_overlay import _signature
    scale = dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)
    bounds = part['declared_range']
    if bounds is None:
        return
    states = [s for s in semantic['state_timeline'] if s['staff_id'] == voice['semantic_staff_id']]
    events = by_voice[voice['voice_id']]
    for measure in semantic['measures']:
        bar = measure['number']
        if policy.selection_mode and part['instrument_id'] == 'piano' and voice['role'] == 'bass':
            from score_data_generator.notation.band_development import keyboard_slots
            slots = keyboard_slots(policy, bar)
            rows = sorted(events.get(bar, ()), key=lambda e: _fraction(e['onset']))
            require(len(rows) == len(slots), 'BAND_KEYBOARD_SLOT_COUNT')
            for event, (onset, length) in zip(rows, slots, strict=True):
                require(_fraction(event['onset']) == onset and _fraction(event['duration']) == length
                        and len(event['notes']) == 1 and event['kind'] == 'note', 'BAND_KEYBOARD_SLOT')
                _bass_pitch_check(semantic, event, False, policy, part, starts, by_voice)
            continue
        atoms = band_line_bar(policy, density, part['instrument_id'], voice['role'], bar)
        if not atoms:
            continue
        state = max((s for s in states if (s['measure_index'], _fraction(s['onset'])) <= (bar, 0)),
                    key=lambda s: (s['measure_index'], _fraction(s['onset'])))
        lo, hi = bounds['written_min'], bounds['written_max']
        midi = (12 * (octave + 1) + pc + _signature(step, state['key_fifths'])
                for octave in range(1, 8) for step, pc in scale.items())
        domain = [key for key in midi if lo <= key <= hi]
        if policy.selection_mode:
            from score_data_generator.notation.band_development import line_keys
            first = next(h for h in semantic['harmonies'] if h['anchor']['measure_index'] == bar)
            center = 67 if part['instrument_id'] == 'piano' else (lo + hi) // 2
            keys = line_keys(policy, bar, atoms, domain, center, _chord(first),
                             keyboard=part['instrument_id'] == 'piano')
        else:
            keys = line_pitch_ranks(atoms, domain, (lo + hi) // 2)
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
