"""Finite component-seeded roles, harmonic tones, motive and silence plans."""
from dataclasses import replace
from fractions import Fraction
from .grouped_events import _rng
from score_data_generator.core.musical import Harmony, PhrasePlan, PhraseVoice, QUALITY_INTERVALS
from score_data_generator.core.musical_validation import ledger_eligible
from score_data_generator.core.notation import signature_alter
from score_data_generator.core.music_types import WrittenPitch, Note, NotatedDuration
from score_data_generator.core.time_controls import TimeAnchor
from score_data_generator.core.event_types import MeasureRest, PitchedEvent, UnpitchedEvent, UnpitchedHit


def _pc(step, alter=0):
    return (WrittenPitch(step, 4, alter).midi % 12)


def make_harmonies(identity, seed, intent, staves, measures):
    tonic = {-2: ("b", -1), -1: ("f", 0), 0: ("c", 0), 1: ("g", 0), 2: ("d", 0)}[intent["concert_fifths"]]
    degree = "cdefgab".index(tonic[0])
    if intent.get('rhythm_section', {}).get('selection_mode'):
        from score_data_generator.notation.band_development import chord_slots
        from score_data_generator.notation.rhythm_section import RhythmSectionPolicy
        policy = RhythmSectionPolicy(**intent['rhythm_section'])
        harmonies = []
        for index, slot in enumerate(chord_slots(policy), 1):
            root = degree + slot.degree - 1
            step = 'cdefgab'[root % 7]
            bass = 'cdefgab'[(root + 2) % 7] if slot.inversion else None
            if (slot.quality not in intent['harmony'].get('qualities', ())
                    or bass and not intent['harmony']['slash_bass']):
                raise ValueError('BAND_HARMONIC_VOCABULARY_CONFLICT')
            harmonies.append(Harmony(f"harm_{identity}_{index:03d}",
                TimeAnchor(slot.bar, slot.onset, staves[0].part_id, staves[0].staff_id),
                slot.duration, step, signature_alter(step, intent['concert_fifths']), slot.quality,
                7 if slot.quality.endswith('7') else None, bass,
                signature_alter(bass, intent['concert_fifths']) if bass else 0,
                display=intent['harmony']['display']))
        return tuple(harmonies)
    stream = _rng(seed, "musical-harmony-v1")
    root_offsets = (0, stream.choice((1, 3, 5)), stream.choice((1, 3, 5)), 4)
    sketches = ()
    if intent.get("page_layout", {}).get("length_mode") == "auto_phrase":
        from .phrase_sketch import phrase_sketches
        sketches = phrase_sketches(seed, len(measures))
    result = []
    from score_data_generator.planning.harmony_request import structured
    modern = structured(intent["harmony"])
    for measure in measures:
        if measure.number in intent.get("measure_repeats", {}).get("measures", ()):
            previous = [h for h in result if h.anchor.measure_index == measure.number - 1]
            for harmony in previous:
                result.append(replace(harmony, harmony_id=f"harm_{identity}_{len(result) + 1:03d}",
                    anchor=replace(harmony.anchor, measure_index=measure.number)))
            continue
        # Every second bar changes harmony midway, including under held melody
        # and contextual silence. Accompaniment splits at the same interval.
        onsets = (Fraction(0), measure.duration / 2) if measure.number % 2 == 0 else (Fraction(0),)
        sketch = next((s for s in sketches if s.start <= measure.number <= s.end), None)
        if sketch and measure.number == len(measures):
            onsets = (Fraction(0),)
        for onset in onsets:
            index = len(result)
            offset = sketch.harmony_degrees[measure.number - sketch.start] if sketch else root_offsets[index % len(root_offsets)]
            step = "cdefgab"[(degree + offset) % 7]
            alter = signature_alter(step, intent["concert_fifths"])
            if modern:
                from .structured_harmony import from_recipe
                symbols = intent["harmony"]["symbols"]
                result.append(from_recipe(f"harm_{identity}_{index + 1:03d}",
                    TimeAnchor(measure.number, onset, staves[0].part_id, staves[0].staff_id),
                    measure.duration / len(onsets), step, alter, symbols[index % len(symbols)], intent["harmony"],
                    slash=intent["harmony"]["slash_bass"] and index % 3 == 1))
                continue
            quality = intent["harmony"]["qualities"][index % len(intent["harmony"]["qualities"])]
            if sketch and measure.number == len(measures) and "major" in intent["harmony"]["qualities"]:
                quality = "major"
            bass = "cdefgab"[("cdefgab".index(step) + 2) % 7] if intent["harmony"]["slash_bass"] and index % 3 == 1 else None
            if sketch and measure.number == len(measures):
                bass = None
            result.append(Harmony(f"harm_{identity}_{index + 1:03d}",
                TimeAnchor(measure.number, onset, staves[0].part_id, staves[0].staff_id),
                measure.duration / len(onsets), step, alter, quality, 7 if quality.endswith("7") else None,
                bass, signature_alter(bass, intent["concert_fifths"]) if bass else 0, display=intent["harmony"]["display"]))
    return tuple(result)


def phrase_plan(identity, seed, intent, parts, staves, voices, states, harmonies, *, density=None):
    stream = _rng(seed, 'musical-role-phrase-v1')
    motive = (0, stream.randrange(-2, 3), stream.randrange(-2, 3), stream.randrange(-2, 3))
    direction = {'normal': 'none', 'low': 'lower', 'high': 'upper'}[intent['register_profile']]
    target = None
    if direction != 'none':
        for voice in voices:
            part = next((p for p in parts if p.part_id == voice.part_id))
            state = next((s for s in states if s.staff_id == voice.semantic_staff_id))
            if part.sound_kind == 'pitched' and _pitches(part, state, direction):
                target = voice.voice_id
                break
        if target is None:
            raise ValueError('COMPOSITION_REGISTER_CONSTRAINT_RANGE_CONFLICT')
    band = None
    if 'rhythm_section' in intent:
        from score_data_generator.notation.rhythm_section import RhythmSectionPolicy, phrase_section, entry_offset
        band = RhythmSectionPolicy(**intent['rhythm_section'])
    rows = []
    for i, voice in enumerate(voices):
        part = next((p for p in parts if p.part_id == voice.part_id))
        rest = ()
        if intent['rest_plan'] == 'planned':
            ordinal = next((n for n, p in enumerate(parts, 1) if p.part_id == part.part_id)) if 'instrumentation' in intent else int(part.part_id.split('_')[-1])
            start = 2 if ordinal % 2 else 4 if intent['measure_count'] >= 6 else 1
            rest = (start, start + 1)
        if band and part.instrument_id in {'guitar', 'electric_bass', 'drumset'}:
            rest = tuple((n for n in range(1, intent['measure_count'] + 1) if phrase_section(band, n) == 'break'))
        entry = next((n for n in range(1, intent['measure_count'] + 1) if n not in rest))
        reentry = tuple((n for n in range(2, intent['measure_count'] + 1) if n - 1 in rest and n not in rest))
        rhythm = 'diminution' if intent['texture'] == 'imitative' and i % 2 else 'original'
        entrance = Fraction(i % 3, 8) if intent['texture'] == 'imitative' else Fraction()
        if band and band.selection_mode and band.form == 'auto' and band.melody_strategy == 'line_first':
            if density is None:
                raise ValueError('BAND_ENTRY_DENSITY_REQUIRED')
            entrance = entry_offset(band, density, part.instrument_id, voice.role, voice.number, entry)
        rows.append(PhraseVoice(voice.voice_id, voice.role, 'motive_' + identity, entry, rest, reentry,
                                rhythm, direction if voice.voice_id == target else 'none',
                                4 if voice.voice_id == target else 0, entrance))
    return PhrasePlan(seed, intent['texture'], 'motive_' + identity, motive, tuple((h.harmony_id for h in harmonies)), tuple(rows))


def _pitches(part, state, direction="none"):
    result = [WrittenPitch(step, octave, signature_alter(step, state.key_fifths))
        for octave in range(1, 8) for step in "cdefgab"
        if part.declared_range.written_min <= WrittenPitch(step, octave, signature_alter(step, state.key_fifths)).midi <= part.declared_range.written_max]
    if direction != "none":
        result = [p for p in result if ledger_eligible(p, state, direction)]
    return result


def _harmonic_pitches(part, state, harmony):
    from score_data_generator.notation.structured_harmony import SUPPORTED_POLICIES
    if getattr(harmony, "semantic_policy", None) in SUPPORTED_POLICIES:
        from .structured_harmony import pitch_candidates
        return pitch_candidates(part, state, harmony)
    root = _pc(harmony.root_step, harmony.root_alter)
    sounding = {(root + interval) % 12 for interval in QUALITY_INTERVALS[harmony.quality]}
    result = []
    for octave in range(1, 8):
        for step in "cdefgab":
            for alter in (-1, 0, 1):
                pitch = WrittenPitch(step, octave, alter)
                if (part.declared_range.written_min <= pitch.midi <= part.declared_range.written_max
                        and (pitch.midi + part.transposition_semitones) % 12 in sounding):
                    result.append(pitch)
    # Prefer the written key spelling, then single-flat/sharp alternatives.
    by_midi = {}
    for pitch in sorted(result, key=lambda p: (p.alter != signature_alter(p.step, state.key_fifths), abs(p.alter), p.step)):
        by_midi.setdefault(pitch.midi, pitch)
    return [by_midi[n] for n in sorted(by_midi)]


def _durations(total, unit):
    choices = [NotatedDuration(base, dots) for base in (1, 2, 4, 8, 16) for dots in (0, 1)]
    choices.sort(key=lambda d: d.effective, reverse=True)
    result = []
    while total:
        value = next((d for d in choices if d.effective <= min(total, unit)), None)
        if value is None:
            raise ValueError("MUSICAL_RHYTHM_UNREPRESENTABLE")
        result.append(value)
        total -= value.effective
    return result


def _beat_repeat_slots(targets, measure, unit, harmonies):
    """Plan complete beat cells before any event/note identities are allocated."""
    rows = [row for row in targets if row["measure_index"] == measure.number]
    cells = {}
    for row in rows:
        beat = row["beat_index"]
        antecedent_onset, target_end = Fraction(beat - 2, 4), Fraction(beat, 4)
        covering = [h for h in harmonies if h.anchor.onset <= antecedent_onset
            and h.anchor.onset + h.duration >= target_end]
        if len(covering) != 1 or any(antecedent_onset < h.anchor.onset < target_end
                for h in harmonies):
            raise ValueError("BEAT_REPEAT_HARMONY_BOUNDARY")
        cells[beat - 1] = (row["source_cell"], False)
        cells[beat] = (row["source_cell"], True)
    slots = []
    for beat in range(1, 5):
        onset = Fraction(beat - 1, 4)
        cell, target = cells.get(beat, (None, False))
        durations = (NotatedDuration(4),) if cell == "quarter_note" else (
            (NotatedDuration(8), NotatedDuration(8)) if cell == "eighth_rest_note"
            else tuple(_durations(Fraction(1, 4), unit)))
        for index, duration in enumerate(durations):
            slots.append((onset, duration, cell == "eighth_rest_note" and index == 0,
                (beat - 1, index) if target else None, beat if cell and not target else None))
            onset += duration.effective
    if sum((duration.effective for _, duration, _, _, _ in slots), Fraction(0)) != measure.duration:
        raise ValueError("BEAT_REPEAT_MEASURE_PARTITION")
    return slots


def musical_events(identity, seed, intent, parts, staves, voices, measures, states, harmonies, plan, density,
                   *, interaction=None):
    from .musical_allocation import MusicalEventAllocation
    if interaction is not None:
        # Every rhythm/pitch value was jointly allocated before construction.
        # The historical voice-major generator below retains its old meaning.
        return tuple(row.materialize() for row in interaction.allocations)
    from .structured_harmony import extension_attack_reservations
    attack_rows = extension_attack_reservations(seed, intent, parts, staves, voices,
        measures, states, harmonies, plan)
    reserved_attacks = {(row.voice_id, row.measure_number, row.onset): row for row in attack_rows}
    if len(reserved_attacks) != len(attack_rows):
        raise ValueError("HARMONY_EXTENSION_DUPLICATE_ATTACK")
    consumed_attacks = set()
    from score_data_generator.core.tablature import setups_for_intent
    string_setups = {s.part_id: s for s in setups_for_intent(intent)}
    sketches = ()
    if intent.get("page_layout", {}).get("length_mode") == "auto_phrase":
        from .phrase_sketch import phrase_sketches
        sketches = phrase_sketches(seed, len(measures))
    events = []
    repeat_targets = intent.get("beat_repeats", {}).get("targets", ())
    from score_data_generator.notation.rhythm_section import RhythmSectionPolicy, band_line_bar, line_pitch_ranks
    band_policy = RhythmSectionPolicy(**intent['rhythm_section']) if 'rhythm_section' in intent else None
    for index, voice in enumerate(voices):
        staff = next(s for s in staves if s.staff_id == voice.semantic_staff_id)
        part = next(p for p in parts if p.part_id == voice.part_id)
        state = next(s for s in states if s.staff_id == staff.staff_id)
        phrase = next(v for v in plan.voices if v.voice_id == voice.voice_id)
        for measure in measures:
            if "rhythm_section" in intent and part.instrument_id in {"guitar", "electric_bass", "drumset"}:
                from .rhythm_section import role_measure
                events.extend(role_measure(identity, intent, part, staff, voice, measure, state, harmonies, density,
                                           string_setup=string_setups.get(part.part_id)))
                continue
            prefix = f"e_{identity}_m{measure.number:03d}_{voice.voice_id}"
            if measure.number in intent.get("measure_repeats", {}).get("measures", ()):
                previous = [row for row in events if isinstance(row, MusicalEventAllocation)
                    and row.measure_number == measure.number - 1 and row.voice_id == voice.voice_id]
                if not previous or not any(row.leaf_values for row in previous):
                    raise ValueError("MEASURE_REPEAT_ALL_REST_ANTECEDENT")
                events.extend(replace(row, event_id=prefix + f"_{ordinal:03d}",
                    measure_number=measure.number) for ordinal, row in enumerate(previous, 1))
                continue
            if measure.number in phrase.rest_measures:
                if any(row["measure_index"] == measure.number for row in repeat_targets):
                    raise ValueError("BEAT_REPEAT_PLANNED_SILENCE_CONFLICT")
                events.append(MeasureRest(prefix + "_001", prefix + "_001", measure.number, Fraction(0),
                    measure.duration, NotatedDuration(1), "mrest", (), staff.staff_id, staff.staff_id, voice.voice_id, sound_kind=staff.sound_kind))
                continue
            harmonies_here = [h for h in harmonies if h.anchor.measure_index == measure.number]
            independent = voice.role in {"melody", "vocal_melody"}
            unit = Fraction(1, 8) if phrase.rhythm_transform == "diminution" or density == "dense" else Fraction(1, 4)
            if voice.role in {"bass", "support", "block_chord"} or independent and density == "sparse":
                unit = measure.duration
            if voice.role == "broken_chord":
                unit = Fraction(1, 8)
            if phrase.minimum_consecutive_ledger_events:
                unit = min(unit, Fraction(1, 8))
            if phrase.entry_onset and measure.number == phrase.entry_measure:
                unit = min(unit, Fraction(1, 8))
            tab_bend = bool(intent.get("tablature", {}).get("bends") and part.instrument_id == "guitar"
                and intent['tablature']['policy_id'] != 'modern-string-tab-v2')
            tab_technique = intent.get("tablature", {}).get("techniques") if part.part_id in string_setups else None
            if tab_technique and tab_technique.get('policy_id')=='same-string-legato-v2':
                if (intent['meter_count'],intent['meter_unit'],intent['measure_count'])!=(4,4,8) or phrase.rest_measures:
                    raise ValueError('TAB_ADJACENT_EIGHT_BAR_QUARTER_FRAME')
                tab_bend=tab_bend and measure.number in tab_technique['bend_measures']
            if tab_technique:
                unit = Fraction(1, 8) if intent["meter_unit"] == 8 else Fraction(1, 4)
            segments = [(Fraction(0), measure.duration)] if independent else [(h.anchor.onset, h.duration) for h in harmonies_here]
            developed = band_policy is not None and band_policy.selection_mode is not None
            if developed and voice.role == 'bass' and part.instrument_id == 'piano':
                from score_data_generator.notation.band_development import keyboard_slots
                segments = keyboard_slots(band_policy, measure.number)
            if tab_bend:
                unit = measure.duration
                segments = [(Fraction(0), measure.duration)]
            ordinal = 0
            repeat_here = any(row["measure_index"] == measure.number for row in repeat_targets)
            atoms = band_line_bar(band_policy, density, part.instrument_id, voice.role,
                                  measure.number) if band_policy else ()
            if atoms:
                if repeat_here or tab_bend or measure.number in phrase.rest_measures:
                    raise ValueError('BAND_LINE_DUPLICATE_EVENT_AUTHORITY')
                by_pitch = {p.midi: p for p in _pitches(part, state)}
                center = (part.declared_range.written_min + part.declared_range.written_max) // 2
                if developed:
                    from score_data_generator.notation.band_development import line_keys as place_line
                    initial = harmonies_here[0]
                    chord = {(_pc(initial.root_step, initial.root_alter) + k) % 12
                             for k in QUALITY_INTERVALS[initial.quality]}
                    line_keys = place_line(band_policy, measure.number, atoms, by_pitch,
                                           67 if part.instrument_id == 'piano' else center, chord,
                                           keyboard=part.instrument_id == 'piano')
                else:
                    line_keys = line_pitch_ranks(atoms, by_pitch, center)
                slots = []
                cursor = Fraction()
                for atom in atoms:
                    duration, = _durations(atom.duration, atom.duration)
                    slots.append((cursor, duration, atom.rank_offset is None, None, None))
                    cursor += atom.duration
                if cursor != measure.duration:
                    raise ValueError('BAND_LINE_MEASURE_DURATION')
            elif repeat_here:
                if not independent or phrase.entry_onset or measure.duration != Fraction(1):
                    raise ValueError("BEAT_REPEAT_ALLOCATION_SCOPE")
                slots = _beat_repeat_slots(repeat_targets, measure, unit, harmonies_here)
            else:
                slots = []
                for start, total in segments:
                    cursor = start
                    for duration in _durations(total, unit):
                        slots.append((cursor, duration, False, None, None))
                        cursor += duration.effective
            source_cells = {}
            for cursor, duration, forced_rest, copy_from, source_beat in slots:
                    ordinal += 1
                    event_id = prefix + f"_{ordinal:03d}"
                    if copy_from is not None:
                        try:
                            original = source_cells[copy_from]
                        except KeyError as exc:
                            raise ValueError("BEAT_REPEAT_MISSING_ANTECEDENT") from exc
                        events.append(replace(original, event_id=event_id, onset=cursor))
                        continue
                    harmony = max((h for h in harmonies_here if h.anchor.onset <= cursor), key=lambda h: h.anchor.onset)
                    delayed = measure.number == phrase.entry_measure and cursor < phrase.entry_onset
                    if staff.sound_kind == "unpitched":
                        notes = (("snare", 0, "normal", "ordinary", 38),)
                        note_type = UnpitchedHit
                        cls, kind = UnpitchedEvent, "note"
                    else:
                        center = 48 if state.clef_shape == "F" and part.instrument_id == "piano" else 67 if part.instrument_id == "piano" else (part.declared_range.written_min + part.declared_range.written_max) // 2
                        center += _rng(seed, "musical-register-center-v1", voice.voice_id).randrange(-2, 3)
                        candidates = _harmonic_pitches(part, state, harmony)
                        if phrase.register_direction != "none":
                            candidates = _pitches(part, state, phrase.register_direction)
                        elif independent:
                            # Strong phrase starts resolve into shared harmony;
                            # inner motion uses the declared diatonic motive.
                            if ordinal > 1:
                                candidates = _pitches(part, state)
                            candidates = [p for p in candidates if abs(p.midi - center) <= 7] or candidates
                        else:
                            candidates = [p for p in candidates if abs(p.midi - center) <= 9] or candidates
                        if "notation" in intent:
                            from .piano_notation import ottava_displacement
                            offset = 12 * ottava_displacement(intent, staff, part, staves) + part.transposition_semitones
                            candidates = [p for p in candidates if part.declared_range.sounding_min <= p.midi + offset <= part.declared_range.sounding_max]
                            if not candidates:
                                raise ValueError("PIANO_NOTATION_HARMONIC_REGISTER_CONFLICT")
                        motive_index = plan.motive_degrees[(ordinal - 1) % len(plan.motive_degrees)]
                        if sketches:
                            sketch = next(s for s in sketches if s.start <= measure.number <= s.end)
                            motive_index = sketch.motive[(ordinal - 1) % len(sketch.motive)]
                        ordered = sorted(candidates, key=lambda p: (abs(p.midi - center), p.midi))
                        if voice.role == "block_chord":
                            selected = sorted(ordered[:3], key=lambda p: p.midi)
                        elif voice.role == "bass":
                            bass_pc = _pc(harmony.bass_step or harmony.root_step, harmony.bass_alter if harmony.bass_step else harmony.root_alter)
                            roots = [p for p in ordered if (p.midi + part.transposition_semitones) % 12 == bass_pc]
                            if developed and part.instrument_id == 'piano':
                                from score_data_generator.notation.band_development import bass_keys
                                pool = {p.midi: p for p in _harmonic_pitches(part, state, harmony)}
                                key = bass_keys(band_policy, measure.number, cursor, 'piano',
                                                pool, 48, bass_pc, cursor == harmony.anchor.onset)
                                selected = [pool[key]]
                            else:
                                selected = [(roots or ordered)[0]]
                        else:
                            selected = [sorted(ordered[:min(5, len(ordered))], key=lambda p: p.midi)[motive_index % min(5, len(ordered))]]
                        if atoms:
                            key = line_keys[ordinal - 1]
                            selected = [] if key is None else [by_pitch[key]]
                        if part.part_id in string_setups:
                            if tab_bend:
                                from .tab_bend_phrase import bend_pitch
                                selected = [bend_pitch(intent, part, state, string_setups[part.part_id], measure.number)]
                            elif tab_technique:
                                from .tablature_phrase import technique_pitch
                                selected = [technique_pitch(intent, part, state, string_setups[part.part_id],
                                    phrase, measure.number, ordinal, seed)]
                            else:
                                selected = _string_voicing(candidates, part, string_setups[part.part_id], voice.role, center)
                        reservation_key = (voice.voice_id, measure.number, cursor)
                        reservation = reserved_attacks.get(reservation_key)
                        if reservation is not None:
                            if (harmony.harmony_id != reservation.harmony_id or duration.effective != Fraction(1, 8)
                                    or delayed or forced_rest or copy_from is not None
                                    or voice.role != "broken_chord"):
                                raise ValueError("HARMONY_EXTENSION_RESERVED_CELL_CHANGED")
                            selected = [reservation.written_pitch]
                            if selected[0].midi + part.transposition_semitones != reservation.sounding_midi:
                                raise ValueError("HARMONY_EXTENSION_RESERVED_PITCH_CHANGED")
                            consumed_attacks.add(reservation_key)
                        from score_data_generator.notation.double_stops import selected_pitches
                        double_stop=selected_pitches(intent,part,voice,measure.number,cursor)
                        if double_stop is not None:
                            if delayed or forced_rest or copy_from is not None or reservation is not None:
                                raise ValueError("DOUBLE_STOP_ATTACK_AUTHORITY_CONFLICT")
                            selected=double_stop
                        kind = "chord" if len(selected) > 1 else "note"
                        notes = tuple((p, p.midi + part.transposition_semitones) for p in selected)
                        note_type = Note
                        cls = PitchedEvent
                    if delayed or forced_rest:
                        notes, kind = (), "rest"
                    allocation = MusicalEventAllocation(cls, note_type, event_id, measure.number,
                        cursor, duration.effective, duration, kind, notes, staff.staff_id, voice.voice_id)
                    events.append(allocation)
                    if source_beat is not None:
                        source_cells[(source_beat, len([s for s in source_cells if s[0] == source_beat]))] = allocation
    if consumed_attacks != set(reserved_attacks):
        raise ValueError("HARMONY_EXTENSION_UNREALIZED_RESERVED_ATTACK")
    return tuple(row.materialize() if isinstance(row, MusicalEventAllocation) else row for row in events)


def _string_voicing(candidates, part, setup, role, center):
    from itertools import combinations
    from score_data_generator.core.tablature import assign_chord
    count = 3 if role == "block_chord" else 1
    choices = []
    for notes in combinations(sorted(candidates, key=lambda p: p.midi), count):
        try:
            assignment = assign_chord([p.midi + part.transposition_semitones for p in notes], setup)
        except ValueError:
            continue
        frets = [f for _, f in assignment]
        if count > 1 and max(frets) - min((f for f in frets if f), default=0) > 4:
            continue
        cost = (sum(frets), sum(abs(p.midi - center) for p in notes), tuple(p.midi for p in notes))
        choices.append((cost, notes))
    if not choices:
        raise ValueError("TAB_PLANNED_HARMONY_NO_PLAYABLE_VOICING")
    return list(min(choices, key=lambda row: row[0])[1])
