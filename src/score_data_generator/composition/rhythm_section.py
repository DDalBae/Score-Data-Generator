"""Realize bounded shared beat cells into ordinary pitched/unpitched events."""
from dataclasses import replace
from fractions import Fraction

from score_data_generator.core.event_types import MeasureRest, PitchedEvent, UnpitchedEvent, UnpitchedHit
from score_data_generator.core.music_types import Note, NotatedDuration, Relation
from score_data_generator.notation.rhythm_section import RhythmSectionPolicy, beat_cells, role_for_part
from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID, kit_mapping


def role_measure(identity, intent, part, staff, voice, measure, state, harmonies, density, *, string_setup=None):
    from .musical_grammar import _harmonic_pitches, _pc, _pitches, _string_voicing
    policy = RhythmSectionPolicy(**intent["rhythm_section"])
    role = role_for_part(part.instrument_id, voice.number)
    result = []
    bending = bool(intent.get("tablature", {}).get("bends") and role == "guitar" and string_setup and intent["tablature"].get("policy_id") != "modern-string-tab-v2")
    bend_assigned = False
    for ordinal, (onset, length, rest, hits, connecting) in enumerate(
            beat_cells(policy, density, role, measure.number), 1):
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
                selected = (_string_voicing(candidates, part, string_setup, "block_chord", center)
                            if string_setup else sorted(candidates[:3], key=lambda p: p.midi))
            else:
                pc = _pc(harmony.bass_step or harmony.root_step,
                         harmony.bass_alter if harmony.bass_step else harmony.root_alter)
                bass_pool = sorted(candidates + _pitches(part, state), key=lambda p: (abs(p.midi-center), p.midi))
                roots = [p for p in bass_pool if (p.midi + part.transposition_semitones) % 12 == pc]
                selected = (_string_voicing(roots, part, string_setup, "bass", center)
                            if string_setup else [roots[0]])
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
    """Reuse the shared beam relation and MEI owner, split at every real rest."""
    part_by_staff = {s.staff_id: next(p for p in parts if p.part_id == s.part_id) for s in staves}
    selected = {v.voice_id for v in voices if role_for_part(part_by_staff[v.semantic_staff_id].instrument_id, v.number)}
    beat = Fraction(3, 8) if intent["meter_unit"] == 8 else Fraction(1, 4)
    rows, relations = list(events), []
    for voice in sorted(selected):
        stream = sorted((e for e in events if e.voice_id == voice), key=lambda e: (e.measure_index, e.onset))
        run = []
        def finish():
            if len(run) < 2:
                return
            bid = f"beam_{identity}_band_{voice}_{len(relations)}"
            ids = tuple(e.event_id for e in run)
            relations.append(Relation(bid, "beam", ids, staff_id=run[0].semantic_staff_id,
                voice_id=voice, beam_levels=tuple(e.notated_duration.beam_level for e in run)))
            for i, event in enumerate(rows):
                if event.event_id in ids:
                    rows[i] = replace(event, beam_group_id=bid)
        for event in stream:
            if run and (not event.notes or event.notated_duration.base < 8
                    or event.measure_index != run[-1].measure_index
                    or int(event.onset / beat) != int(run[-1].onset / beat)):
                finish(); run = []
            if event.notes and event.notated_duration.base >= 8:
                run.append(event)
        finish()
    return tuple(rows), tuple(relations)
