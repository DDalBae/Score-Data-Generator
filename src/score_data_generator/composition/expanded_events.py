"""Common independently seeded rhythm/contour/voicing over explicit intent."""
from __future__ import annotations
from dataclasses import replace
from fractions import Fraction
import hashlib, random
from score_data_generator.composition.metric_cells import allocate_metric_cells, durations_for
from score_data_generator.composition.general_grammar import Cell
from score_data_generator.composition.tonality import phrase_pitch, voiced_chord
from score_data_generator.core.music_types import BeamBreak, Event, Note, Relation, NotatedDuration


def events_for_intent(score_id, seed, family, complexity, intent, measures, voices, states):
    events, relations = [], []
    from .phrase_sketch import phrase_sketches, sketch_pitch
    automatic = intent.get("page_layout", {}).get("length_mode") == "auto_phrase"
    sketches = phrase_sketches(seed, len(measures)) if automatic else ()
    targets = intent["targets"]
    rhythm_targets = [t for t in targets if t.startswith("rhythm:tuplet_") or t == "rhythm:dots_2"]
    first_full = 2 if measures[0].kind == "pickup" else 1
    for voice_index, voice in enumerate(voices):
        rng = random.Random(int.from_bytes(hashlib.sha256(f"{seed}:grammar-v2:{voice.voice_id}".encode()).digest()[:8], "big"))
        progression = rng.choice(((0, 3, 4, 0), (0, 5, 1, 4, 0), (0, 2, 5, 3, 4), (0, 4, 5, 3), (0, 1, 4, 0)))
        ascending = bool(rng.randrange(2))
        register = next(r for r in intent["registers"] if r["voice_id"] == voice.voice_id)
        total_ordinal = 0
        for measure in measures:
            sketch = next((p for p in sketches if p.start <= measure.number <= p.end), None)
            local_states = [s for s in states if s.staff_id == voice.semantic_staff_id and s.measure_index <= measure.number]
            state = max((s for s in local_states if s.measure_index < measure.number or s.onset == 0), key=lambda s: (s.measure_index, s.onset))
            rhythm = [rhythm_targets[measure.number - first_full]] if voice_index == 0 and 0 <= measure.number - first_full < len(rhythm_targets) else []
            cross = "cross_staff:beam" in targets and voice_index == 0 and measure.number == first_full
            pair_owner = next((v for v in voices if v.role == "held"), voices[0])
            pair = "tremolo_pair:measured" in targets and voice == pair_owner and measure.number == first_full
            midbar = any(s.measure_index == measure.number and s.onset for s in local_states)
            rhythm_role = voice.role
            if intent["texture"] == "arpeggiated" and voice.role == "bass":
                rhythm_role = "melody"
            elif intent["texture"] == "held_moving" and family == "chamber_score" and voice_index == measure.number % len(voices):
                rhythm_role = "held"
            cells = allocate_metric_cells(rng, duration=measure.duration, count=state.meter_count,
                unit=state.meter_unit, groups=state.beat_groups, complexity=complexity,
                role=rhythm_role, targets=rhythm, cross_staff=cross, force_pair=pair, midbar=midbar)
            cadence = sketch is not None and measure.number == sketch.end
            if cadence and measure.number == len(measures):
                # A closing held tone is planned before event IDs and durations;
                # no produced event packet is overwritten after composition.
                cells = tuple(Cell((d,)) for d in durations_for(measure.duration))
            if "rhythm:syncopation" in targets and voice_index == 0 and measure.number == first_full + 1:
                boundary = Fraction(state.beat_groups[0], state.meter_unit)
                if boundary <= Fraction(1, 8) or boundary >= measure.duration:
                    raise ValueError("UNSATISFIED_TARGET:NO_INTERNAL_SYNCOPATION_BOUNDARY")
                prefix = boundary - Fraction(1, 8)
                suffix = measure.duration - boundary - Fraction(1, 8)
                cells = tuple(Cell((d,)) for d in (*durations_for(prefix), NotatedDuration(4), *durations_for(suffix)))
            onset = Fraction(0)
            for cell_index, cell in enumerate(cells):
                beam_id = f"beam_{score_id}_{voice.voice_id}_m{measure.number:03d}_c{cell_index:02d}" if cell.beam else None
                ratio = cell.durations[0].tuplet_ratio
                tuplet_id = f"tuplet_{score_id}_{voice.voice_id}_m{measure.number:03d}_c{cell_index:02d}" if ratio else None
                members = []
                for ordinal, duration in enumerate(cell.durations):
                    total_ordinal += 1
                    identity = f"ev_{score_id}_{voice.voice_id}_m{measure.number:03d}_c{cell_index:02d}_n{ordinal:02d}"
                    effective = max((s for s in local_states if s.measure_index < measure.number or s.onset <= onset), key=lambda s: (s.measure_index, s.onset))
                    local_register = register | {"written_min": 54, "written_max": 67} if cell.cross_staff else register
                    pitch = phrase_pitch(effective, local_register, total_ordinal, len(cell.durations), progression,
                        ascending=ascending, strong=onset == 0)
                    if sketch is not None:
                        pitch = sketch_pitch(sketch, measure.number, cell_index + ordinal,
                            effective, local_register, cadence=cadence and onset == 0, strong=onset == 0)
                    rest_trigger = (measure.number + voice_index + cell_index) % 7 == 4
                    if intent["texture"] == "alternating":
                        rest_trigger = (measure.number + voice_index) % 3 == 0
                    rest = not cell.beam and voice.role != "held" and not cell.cross_staff and rest_trigger
                    if cadence and onset == 0:
                        rest = False
                    sizes = intent["chord_sizes"]
                    chord_trigger = voice.role == "bass" or voice_index == 0 and (measure.number + cell_index) % 3 == 1
                    if intent["texture"] == "arpeggiated":
                        chord_trigger = cell_index == 0 and (measure.number + voice_index) % 3 == 1
                    elif intent["texture"] == "block_chords":
                        chord_trigger = voice.role != "held" and cell_index % 2 == 0
                    chord = bool(sizes) and not rest and not cell.cross_staff and not cell.beam and chord_trigger
                    kind = "rest" if rest else "chord" if chord else "note"
                    size = sizes[(measure.number + cell_index) % len(sizes)] if chord else 1
                    pitches = () if rest else voiced_chord(pitch, effective, register, size, ascending=ascending) if chord else (pitch,)
                    notes = tuple(Note(identity if kind == "note" else identity + f"_n{n + 1}", p,
                        p.midi + state.transposition_semitones) for n, p in enumerate(pitches))
                    display = "staff_2" if cell.cross_staff and ordinal < 2 else voice.semantic_staff_id
                    events.append(Event(identity, identity, measure.number, onset, duration.effective,
                        duration, kind, notes, voice.semantic_staff_id, display, voice.voice_id, beam_id, tuplet_id))
                    members.append(identity)
                    onset += duration.effective
                if beam_id:
                    levels = tuple(d.beam_level for d in cell.durations)
                    breaks = (BeamBreak(members[len(members) // 2 - 1], 1),) if min(levels) >= 2 and len(members) >= 4 else ()
                    relations.append(Relation(beam_id, "beam", tuple(members), staff_id=voice.semantic_staff_id,
                        voice_id=voice.voice_id, value="mixed" if cell.cross_staff else None, beam_levels=levels, breaks=breaks))
                if tuplet_id:
                    relations.append(Relation(tuplet_id, "tuplet", tuple(members), staff_id=voice.semantic_staff_id,
                        voice_id=voice.voice_id, ratio=ratio))
            if onset != measure.duration:
                raise ValueError("GRAMMAR_EXACT_VOICE_DURATION_MISMATCH")
    return tuple(events), tuple(relations)
