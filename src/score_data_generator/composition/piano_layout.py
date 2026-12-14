"""Joint hand allocation from musical cells, before Note/Event construction."""
from fractions import Fraction

from score_data_generator.core.music_types import WrittenPitch
from score_data_generator.notation.piano_layout import (
    REGISTERS, allocate, role_candidates, HandCandidateSpec)
from score_data_generator.notation.phrase_continuity import phrase_target, arpeggio_target


def _hand_harmonic_pitches(part, state, harmony):
    """Retain every exact recipe spelling for the opted-in hand candidate pool."""
    from .planned_grammar import _chord_pitches
    if getattr(harmony, "semantic_policy", None) not in {
            "structured-harmony-v1", "structured-harmony-extensions-v1"}:
        return _chord_pitches(part, harmony)
    from .structured_harmony import pitch_candidates
    from score_data_generator.notation.structured_harmony import recipe_tones
    recipe = {"kind": harmony.harmony_kind, "quality": harmony.quality,
        "degrees": [{"operation": d.operation, "degree": d.degree, "alteration": d.alteration}
                    for d in harmony.degrees]}
    return sorted({pitch for degree, _ in recipe_tones(recipe, policy_id=harmony.semantic_policy)
        for pitch in pitch_candidates(part, state, harmony, degree=degree)},
        key=lambda p: (p.midi, p.diatonic, p.alter))


def allocate_pitches(texture, continuity, voices, parts, measures, states, harmonies, phrases, *,
                     prepared_schedule=None, candidate_rows=None, observer=None, register_window=None):
    from .planned_grammar import _state, _chord_pitches
    prepared = None
    if prepared_schedule is not None:
        if type(prepared_schedule) is not tuple or not prepared_schedule or candidate_rows is None:
            raise ValueError("PIANO_LAYOUT_PREPARED_SCHEDULE_REQUIRED")
        prepared = {(s.voice_id, s.measure_index, s.start): s for s in prepared_schedule}
        if len(prepared) != len(prepared_schedule) or texture.meter_aware and not getattr(texture, "grouped", False):
            raise ValueError("PIANO_LAYOUT_PREPARED_SCHEDULE_CONTEXT")
    slots, melody, result, candidate_metadata = [], [], {}, []
    adaptive = register_window is not None
    maximum = register_window['max_center_shift_semitones'] if adaptive else 0
    deltas = tuple(d for d in (0, 1, -1, 2, -2, 3, -3, 4, -4) if abs(d) <= maximum)
    comp_windows = { (w.voice_id, w.start_measure, w.end_measure): w for w in continuity.phrases
        if w.role == 'broken_chord'} if adaptive else {}
    dynamic_specs, phrase_keys = {}, {}
    def comp_key(measure):
        return next(k for k, w in comp_windows.items() if w.start_measure <= measure <= w.end_measure)
    starts, prefix = {}, Fraction(0)
    for measure in measures:
        starts[measure.number] = prefix
        prefix += measure.duration
    starts[len(measures) + 1] = prefix
    for voice in voices:
        ordinal = 0
        part = next(p for p in parts if p.part_id == voice.part_id)
        role = texture.voices[voice.voice_id]
        for measure in measures:
            hs = [h for h in harmonies if h.anchor.measure_index == measure.number]
            segments = [(Fraction(0), measure.duration)] if role == 'melody' else [(h.anchor.onset, h.duration) for h in hs]
            state = _state(states, voice.semantic_staff_id, measure.number)
            phrase = next(p for p in phrases if p.voice_id == voice.voice_id and p.start_measure <= measure.number <= p.end_measure)
            window = next(p for p in continuity.phrases if p.voice_id == voice.voice_id and p.start_measure == phrase.start_measure)
            for start, duration in segments:
                span = prepared[(voice.voice_id, measure.number, start)] if prepared is not None else None
                if span is not None:
                    if span.duration != duration or span.ordinal_before != ordinal or span.state != state:
                        raise ValueError("PIANO_LAYOUT_PREPARED_SCHEDULE_BINDING")
                    cells = span.cells
                else:
                    cells = texture.cells(voice, measure.number, start, duration, None, state, None)
                onset = start
                for cell in cells:
                    for j, notated in enumerate(cell.durations):
                        if j not in cell.rest_indices:
                            harmony = max((h for h in hs if h.anchor.onset <= onset), key=lambda h: h.anchor.onset)
                            key = (voice.voice_id, measure.number, onset)
                            absolute = starts[measure.number] + onset
                            if role == 'melody':
                                pitches = continuity.choose(voice, part, state, harmony, hs[-1], phrase,
                                    measure.number, onset, notated.effective, ordinal)
                                result[key] = tuple(pitches)
                                melody.append((absolute, absolute + notated.effective, role,
                                    tuple((p.midi, p.diatonic, p.alter) for p in pitches)))
                            else:
                                harmonic = (_hand_harmonic_pitches(part, state, harmony) if span is not None
                                            else _chord_pitches(part, harmony))
                                if role == 'bass':
                                    step = harmony.bass_step or harmony.root_step
                                    alter = harmony.bass_alter if harmony.bass_step else harmony.root_alter
                                    harmonic = [p for p in harmonic if (p.step, p.alter) == (step, alter)]
                                pool = [(p.midi, p.diatonic, p.alter) for p in harmonic]
                                full_pool = tuple(pool)
                                low, high, center = REGISTERS[role]
                                if span is not None:
                                    lower = max(part.declared_range.written_min,
                                        part.declared_range.sounding_min - part.transposition_semitones,
                                        low, window.center_midi - continuity.policy.register_radius)
                                    upper = min(part.declared_range.written_max,
                                        part.declared_range.sounding_max - part.transposition_semitones,
                                        high, window.center_midi + continuity.policy.register_radius)
                                    pool = [p for p in pool if lower <= p[0] <= upper]
                                phase = ((absolute - starts[window.start_measure]) /
                                    (starts[window.end_measure + 1] - starts[window.start_measure]))
                                target = phrase_target(window.gesture, window.center_midi, phase,
                                    (0 if phrase.transform == 'harmonic_owner' and not phrase.motive_degrees else phrase.motive_degrees[ordinal % len(phrase.motive_degrees)]))
                                pattern = texture.pattern(measure.number)
                                size = 3 if role == 'accompaniment' and pattern == 'offbeat_chords' else 1
                                if role == 'accompaniment' and size == 1 and not (adaptive and maximum > 0):
                                    target = arpeggio_target(sorted({p[0] for p in pool if low <= p[0] <= high}), center, ordinal)
                                if span is not None:
                                    from .planned_extensions import degree_pools
                                    degrees = tuple(c.degree for c in span.constraints if c.event_onset == onset)
                                    spelled = (() if adaptive and maximum > 0 and role == 'accompaniment' else
                                        degree_pools(part, state, harmony, degrees, lower, upper))
                                    required = tuple((degree, frozenset((p.midi, p.diatonic, p.alter)
                                        for p in pitches)) for degree, pitches in spelled)
                                    pool = sorted(set(pool).union(*(pitches for _, pitches in required)))
                                    choices = HandCandidateSpec(tuple(pool), size, target, required)
                                    candidate_metadata.append((key, onset + notated.effective, role, degrees))
                                    if adaptive:
                                        pkey = comp_key(measure.number)
                                        phrase_keys[key] = pkey
                                        alternatives = {0: choices}
                                        if maximum > 0 and role == 'accompaniment':
                                            alternatives = {}
                                            for delta in deltas:
                                                realized = window.center_midi + delta
                                                lo = max(part.declared_range.written_min,
                                                    part.declared_range.sounding_min - part.transposition_semitones,
                                                    low, realized - continuity.policy.register_radius)
                                                hi = min(part.declared_range.written_max,
                                                    part.declared_range.sounding_max - part.transposition_semitones,
                                                    high, realized + continuity.policy.register_radius)
                                                legal = tuple(p for p in full_pool if lo <= p[0] <= hi)
                                                try:
                                                    spelled = degree_pools(part, state, harmony, degrees, lo, hi)
                                                    obligation = tuple((d, frozenset((p.midi, p.diatonic, p.alter)
                                                        for p in values)) for d, values in spelled)
                                                    legal = tuple(sorted(set(legal).union(*(ps for _, ps in obligation))))
                                                    objective = phrase_target(window.gesture, realized, phase,
                                                        (0 if phrase.transform == 'harmonic_owner' and not phrase.motive_degrees else phrase.motive_degrees[ordinal % len(phrase.motive_degrees)]))
                                                    if size == 1:
                                                        objective = arpeggio_target(sorted({p[0] for p in legal}), realized, ordinal)
                                                    alternatives[delta] = HandCandidateSpec(legal, size, objective, obligation)
                                                except ValueError as error:
                                                    reason = str(error)
                                                    if not (reason == 'PLANNED_EXTENSION_REGISTER_CAPACITY'
                                                            or reason.startswith('PLANNED_EXTENSION_REGISTER_CAPACITY:')
                                                            or reason == 'CONTINUITY_ARPEGGIO_VOICING_CAPACITY'):
                                                        raise
                                                    # This exact slot/window lacks local support. Other
                                                    # centers still use their full unclipped spelled pool.
                                                    alternatives[delta] = None
                                        elif role == 'bass':
                                            alternatives = {d: choices for d in deltas}
                                        dynamic_specs[key] = alternatives
                                else:
                                    choices = role_candidates(pool, role, size, target)
                                slots.append((key, absolute, absolute + notated.effective, role, choices))
                        if not texture.meter_aware or getattr(texture, "grouped", False) or j not in cell.rest_indices:
                            ordinal += 1
                        onset += notated.effective
    final_counts = {}
    if adaptive:
        if prepared is None or not 1 <= len(comp_windows) <= 4:
            raise ValueError('PIANO_LAYOUT_REGISTER_WINDOW_PREPARED_REQUIRED')
        from score_data_generator.notation.piano_layout import allocate_windows, WINDOW_POLICY
        from score_data_generator.core.grammar import (RegisterPhraseWindow, RegisterWindowReceipt,
            RegisterSearchStatistics)
        active = {phrase_keys[s[0]] for s in slots if s[3] == 'accompaniment'}
        if maximum == 0:
            measured = []
            selected = allocate(slots, melody, conditional=True, candidate_counts=final_counts,
                observer=lambda r: (measured.append(r), observer(r) if observer is not None else None))
            old = measured[-1]
            centers = {k: 0 for k in comp_windows}
            stats = dict(pitch_candidate_visits=old['candidate_visits'], center_trials=0,
                complete_center_vectors=1, domain_builds=len(slots), compatibility_checks=old['hand_compatibility_checks'],
                conditional_evaluations=old['conditional_candidate_evaluations'], domain_cache_hits=0,
                failed_state_cache_hits=0, search_bound=old['search_bound'])
        else:
            selected, centers, stats = allocate_windows(
                [(k, a, b, r, dynamic_specs[k]) for k, a, b, r, _ in slots], melody,
                phrase_keys, {k: deltas if k in active else (0,) for k in comp_windows},
                candidate_counts=final_counts, observer=observer)
        from dataclasses import replace
        part = next(p for p in parts if p.part_id == next(v.part_id for v in voices if v.role == 'broken_chord'))
        receipt_rows = []
        for key, w in comp_windows.items():
            delta = centers[key];realized = w.center_midi + delta
            receipt_rows.append(RegisterPhraseWindow(w.voice_id, w.start_measure, w.end_measure,
                'accompaniment', w.center_midi, delta, realized,
                max(48, part.declared_range.written_min, part.declared_range.sounding_min - part.transposition_semitones, realized - 12),
                min(67, part.declared_range.written_max, part.declared_range.sounding_max - part.transposition_semitones, realized + 12),
                key not in active))
        continuity.register_window_receipt = RegisterWindowReceipt(WINDOW_POLICY, maximum,
            'legacy_strict' if maximum == 0 else 'realized_center', tuple(receipt_rows), RegisterSearchStatistics(**stats))
        continuity.phrases = tuple(replace(w, center_midi=w.center_midi + centers[(w.voice_id, w.start_measure, w.end_measure)])
            if w.role == 'broken_chord' else w for w in continuity.phrases)
    else:
        selected = allocate(slots, melody,
            **({"conditional": True, "candidate_counts": final_counts} if prepared is not None else {}),
            **({"observer": observer} if observer is not None else {}))
    if prepared is not None:
        from score_data_generator.core.grammar import HandCandidateRow
        # Only the successful final bass/LH context may enter source receipts;
        # failed backtracking branches never append or overwrite these rows.
        for key, end, role, degrees in candidate_metadata:
            candidate_rows.append(HandCandidateRow(key[0], key[1], key[2], end,
                role, degrees, **final_counts[key]))
    result.update({key: tuple(WrittenPitch('cdefgab'[p[1] % 7], p[1] // 7, p[2]) for p in pitches)
                   for key, pitches in selected.items()})
    return result
