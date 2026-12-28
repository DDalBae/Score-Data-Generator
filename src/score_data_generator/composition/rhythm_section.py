"""Realize bounded shared beat cells into ordinary pitched/unpitched events."""
from fractions import Fraction

from score_data_generator.core.event_types import MeasureRest, PitchedEvent, UnpitchedEvent, UnpitchedHit
from score_data_generator.core.music_types import Note, NotatedDuration
from score_data_generator.notation.rhythm_section import RhythmSectionPolicy, beat_cells, role_for_part
from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID, kit_mapping


def role_measure(identity, intent, part, staff, voice, measure, state, harmonies, density, *, string_setup=None):
    from .musical_grammar import _harmonic_pitches, _pc, _pitches, _string_voicing
    policy = RhythmSectionPolicy(**intent["rhythm_section"])
    role = role_for_part(part.instrument_id, voice.number)
    result = []
    bending = bool(intent.get("tablature", {}).get("bends") and role == "guitar" and string_setup and intent["tablature"].get("policy_id") != "modern-string-tab-v2")
    bend_assigned = False
    cells = beat_cells(policy, density, role, measure.number)
    grip_members = {}
    grips = {}
    if role=='guitar' and policy.selection_mode and policy.form=='auto':
        from score_data_generator.notation.band_development import guitar_members
        # Reserve a bend first. A later first ordinary attack establishes
        # the physical grip for any remaining answering notes.
        bend_at = next((t for t,d,rest,_,_ in cells if bending and not rest
                        and d>=Fraction(1,8)),None)
        for h in harmonies:
            if h.anchor.measure_index != measure.number:
                continue
            a = h.anchor.onset
            local = [t for t,_,rest,_,_ in cells if not rest and t != bend_at and a<=t<a+h.duration]
            members = guitar_members(policy, density, measure.number, a, local)
            grip_members.update(zip(local, members, strict=True))
    for ordinal, (onset, length, rest, hits, connecting) in enumerate(cells, 1):
        duration = next((NotatedDuration(base, dots) for base in (1, 2, 4, 8, 16)
                         for dots in (0, 1) if NotatedDuration(base, dots).effective == length), None)
        if duration is None:
            raise ValueError("BAND_UNREPRESENTABLE_RHYTHM_CELL")
        eid = f"e_{identity}_m{measure.number:03d}_{voice.voice_id}_{ordinal:03d}"
        if rest and length == measure.duration:
            result.append(MeasureRest(eid, eid, measure.number, onset, length,
                NotatedDuration(1), "mrest", (), staff.staff_id, staff.staff_id,
                voice.voice_id, sound_kind=part.sound_kind))
            continue
        notes = ()
        kind = "rest" if rest else "chord" if len(hits) > 1 else "note"
        extras = {}
        cls = UnpitchedEvent if hits or part.sound_kind == "unpitched" else PitchedEvent
        if not rest and part.sound_kind == "unpitched":
            notes = tuple(UnpitchedHit(eid if len(hits) == 1 else f"{eid}_n{i+1}",
                instrument, *kit_mapping(METERED_KIT_MAP_ID)[instrument])
                for i, instrument in enumerate(hits))
            extras["simultaneous_hit_group_id"] = f"hitgroup_{identity}_{part.part_id}_m{measure.number}_{onset.numerator}_{onset.denominator}"
        elif not rest:
            harmony = max((h for h in harmonies if h.anchor.measure_index == measure.number
                           and h.anchor.onset <= onset), key=lambda h: h.anchor.onset)
            candidates = _harmonic_pitches(part, state, harmony)
            center = (part.declared_range.written_min + part.declared_range.written_max) // 2
            candidates.sort(key=lambda p: (abs(p.midi-center), p.midi))
            if bending and not bend_assigned and length >= Fraction(1, 8):
                from .tab_bend_phrase import bend_pitch
                selected = [bend_pitch(intent, part, state, string_setup, measure.number)]
                bend_assigned = True
            elif role == "guitar":
                at = harmony.anchor.onset
                if at not in grips:
                    grips[at] = (_string_voicing(candidates, part, string_setup, "block_chord", center)
                                 if string_setup else sorted(candidates[:3], key=lambda p: p.midi))
                selected = [grips[at][i] for i in grip_members.get(onset, (0,1,2))]
            else:
                pc = _pc(harmony.bass_step or harmony.root_step,
                         harmony.bass_alter if harmony.bass_step else harmony.root_alter)
                bass_pool = sorted(candidates + _pitches(part, state), key=lambda p: (abs(p.midi-center), p.midi))
                roots = [p for p in bass_pool if (p.midi + part.transposition_semitones) % 12 == pc]
                selected = (_string_voicing(roots, part, string_setup, "bass", center)
                            if string_setup else [roots[0]])
                if policy.selection_mode:
                    from score_data_generator.notation.band_development import bass_keys
                    shift = part.transposition_semitones
                    by_key = {p.midi + shift: p for p in candidates}
                    key = bass_keys(policy, measure.number, onset, role, by_key, center + shift, pc,
                                    onset == harmony.anchor.onset)
                    selected = [by_key[key]]
                if connecting:
                    # A diatonic neighbour in the active written range approaches
                    # the next harmony's bass; it is neither fake pitch nor a tie.
                    later = [h for h in harmonies if (h.anchor.measure_index, h.anchor.onset) > (measure.number, onset)]
                    target = later[0] if later else harmony
                    pc = _pc(target.bass_step or target.root_step,
                             target.bass_alter if target.bass_step else target.root_alter)
                    roots = [p for p in _harmonic_pitches(part, state, target) + _pitches(part, state)
                             if (p.midi + part.transposition_semitones) % 12 == pc]
                    target_pitch = min(roots, key=lambda p: abs(p.midi-selected[0].midi))
                    if policy.selection_mode:
                        next_keys = {p.midi + shift: p for p in roots}
                        key = bass_keys(policy, target.anchor.measure_index, target.anchor.onset,
                                        role, next_keys, center + shift, pc, True)
                        target_pitch = next_keys[key]
                    neighbours = [p for p in _pitches(part, state) if 1 <= abs(p.midi-target_pitch.midi) <= 2]
                    selected = (_string_voicing(neighbours, part, string_setup, "bass", selected[0].midi)
                                if string_setup else [min(neighbours, key=lambda p: (abs(p.midi-selected[0].midi), p.midi))])
            kind = "chord" if len(selected) > 1 else "note"
            notes = tuple(Note(eid if kind == "note" else f"{eid}_n{i+1}", p,
                               p.midi + part.transposition_semitones) for i, p in enumerate(selected))
        result.append(cls(eid, eid, measure.number, onset, length, duration, kind, notes,
                          staff.staff_id, staff.staff_id, voice.voice_id, **extras))
    return tuple(result)


def beam_band_events(identity, events, parts, staves, voices, intent):
    """Route answering lines and the rhythm section through one metric pass."""
    from .ensemble_interaction import beam_interaction_events
    part_by_staff = {s.staff_id: next(p for p in parts if p.part_id == s.part_id) for s in staves}
    selected = {v.voice_id for v in voices if role_for_part(part_by_staff[v.semantic_staff_id].instrument_id, v.number)}
    policy = intent["rhythm_section"]
    if policy.get("selection_mode") and policy.get("form")=="auto":
        selected.update(v.voice_id for v in voices)
    beat = Fraction(3, 8) if intent["meter_unit"] == 8 else Fraction(1, 4)
    count = Fraction(intent["meter_count"], intent["meter_unit"]) // beat
    return beam_interaction_events(identity, events,
        metric_groups=tuple((i*beat,(i+1)*beat) for i in range(count)),
        ordinary_only=True, protected_events=(e.event_id for e in events if e.voice_id not in selected),
        beam_identity=lambda first,n: f"beam_{identity}_band_{first.voice_id}_{n}")
