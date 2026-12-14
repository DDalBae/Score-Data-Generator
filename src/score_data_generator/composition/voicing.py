"""Four-note realization over the common actual cells, before Event creation."""
from dataclasses import dataclass
from fractions import Fraction

from score_data_generator.core.music_types import WrittenPitch
from score_data_generator.core.voicing import (VoicingDegreePitch, VoicingPlan,
    VoicingRealization, typed_policy)
from score_data_generator.notation.voicing import (MAX_CANDIDATES, REGISTERS,
    bass_candidates, candidates, normalize_policy, validate_intervals)
from score_data_generator.notation.phrase_continuity import phrase_target, selection_key


@dataclass(frozen=True, slots=True)
class _Slot:
    key: tuple
    start: Fraction
    end: Fraction
    role: str
    harmony: object
    recipe_index: int
    window: object
    target: int
    gap: Fraction | None
    domain: tuple
    candidate_lookup: dict
    chord_pcs: frozenset
    motion_preference: int | None = None


def _continuous(prior, current):
    return prior.end == current.start or (current.role == "accompaniment"
        and prior.window.start_measure == current.window.start_measure
        and current.gap is not None and current.start - prior.end == current.gap)


def _previous(slot, selected, slots_by_key):
    """Rebuild only the actual partial path's C1 voice-local pitch history."""
    history = sorted((slots_by_key[key] for key in selected if key[0] == slot.key[0]),
        key=lambda row: (row.start, row.end, row.key))
    prior, motion = None, 0
    for row in history:
        if prior is not None and _continuous(prior, row):
            old = selected[prior.key]
            current = selected[row.key]
            motion = sum(p[0] for p in current) // len(current) - sum(p[0] for p in old) // len(old)
        else:
            motion = 0
        prior = row
    if prior is None or not _continuous(prior, slot):
        return (), 0
    return tuple(p[0] for p in selected[prior.key]), motion


def ranked_choices(slot, overlaps, selected, slots_by_key):
    """Actual bass compatibility precedes the historical C1 rank/top12."""
    legal = []
    for choice in slot.domain:
        try:
            validate_intervals((*overlaps, (slot.start, slot.end, slot.role, choice)))
        except ValueError:
            continue
        legal.append(choice)
    previous, motion = _previous(slot, selected, slots_by_key)
    pivot = sum(previous) // len(previous) if previous else slot.target
    stable = None
    if slot.motion_preference is not None:
        previous_region = sorted((slots_by_key[key] for key in selected
            if key[0] == slot.key[0] and slots_by_key[key].harmony.harmony_id == slot.harmony.harmony_id
            and slots_by_key[key].window.start_measure == slot.window.start_measure),
            key=lambda row: (row.start, row.key))
        if previous_region:
            stable = selected[previous_region[0].key]
    def preference(choice):
        if slot.motion_preference is None:
            return ()
        from score_data_generator.notation.pitch_motion import voicing_selection_key
        return voicing_selection_key(choice, slot.candidate_lookup[choice].close_precursor[0][0],
            slot.motion_preference, stable)
    legal.sort(key=lambda choice: (*preference(choice), abs(sum(p[0] for p in choice) // len(choice) - pivot),
        abs(sum(p[0] for p in choice) // len(choice) - slot.target), choice))
    retained = legal[:MAX_CANDIDATES]
    retained.sort(key=lambda choice: (*preference(choice), *selection_key(tuple(p[0] for p in choice), slot.target,
        previous, motion, "support" if slot.role == "accompaniment" else "bass",
        slot.chord_pcs, slot.key[2].denominator <= 4), tuple((p[1], p[2]) for p in choice)))
    return tuple(retained), {"candidate_count": len(slot.domain),
        "compatible_count": len(legal), "retained_count": len(retained)}


@dataclass(frozen=True, slots=True)
class _SelectedRealization:
    slot: _Slot
    candidate: object
    counts: dict


@dataclass(frozen=True, slots=True)
class VoicingAllocation:
    policy: object
    pitches: dict
    realizations: tuple[_SelectedRealization, ...]
    search_statistics: dict

    def bind(self, events):
        """Join exact selected leaves to actual events without editing them."""
        by_key = {(e.voice_id, e.measure_index, e.onset): e for e in events}
        if len(by_key) != len(events):
            raise ValueError("VOICING_EVENT_KEY_MEMBERSHIP")
        rows = []
        def leaf(degree, value):
            return VoicingDegreePitch(degree,
                WrittenPitch("cdefgab"[value[1] % 7], value[1] // 7, value[2]), value[0])
        for selected in self.realizations:
            slot, candidate = selected.slot, selected.candidate
            event = by_key.get(slot.key)
            if (event is None or event.kind != "chord" or len(event.notes) != 4
                    or event.duration != slot.end - slot.start
                    or tuple((n.written_pitch.midi, n.written_pitch.diatonic,
                        n.written_pitch.alter) for n in event.notes) != candidate.pitches
                    or tuple(n.sounding_midi for n in event.notes) != tuple(p[0] for p in candidate.pitches)):
                raise ValueError("VOICING_REALIZED_EVENT_BINDING")
            note_ids = tuple(n.note_id for n in event.notes)
            if len(set(note_ids)) != 4:
                raise ValueError("VOICING_REALIZED_NOTE_MEMBERSHIP")
            rows.append(VoicingRealization(slot.harmony.harmony_id, slot.recipe_index,
                slot.key[0], slot.key[1], slot.key[2], slot.key[2] + event.duration,
                event.event_id, note_ids, tuple(leaf(d, p) for d, p in candidate.close_precursor),
                tuple(leaf(d, p) for d, p in candidate.final_leaves), candidate.moved_degree,
                **selected.counts))
        return VoicingPlan(self.policy, tuple(rows))


def allocate_voicings(voicing_policy, harmony_policy, texture, continuity, voices, parts,
                     measures, states, harmonies, phrases, *, prepared_schedule,
                     frozen_pitches, observer=None):
    """Allocate bass/comping with the common excerpt-wide bounded DFS.

    The caller's unchanged C1 melody is frozen authority. Each prepared cell is
    used once for both allocation and materialization, including N.C. rests.
    """
    policy = normalize_policy(voicing_policy, harmony_policy)
    if (type(prepared_schedule) is not tuple or not prepared_schedule
            or type(frozen_pitches) is not dict or continuity is None
            or continuity.policy.register_radius != 12
            or texture.policy.policy_id != "grouped-piano-accompaniment-v2"
            or texture.policy.chord_size != 4 or texture.policy.piano_voice_count != 3
            or len(parts) != 1 or len(voices) != 3
            or {v.role for v in voices} != {"melody", "bass", "broken_chord"}):
        raise ValueError("VOICING_PREPARED_PIANO_CONTEXT")
    part = parts[0]
    if (part.instrument_id != "piano" or part.transposition_semitones != 0
            or part.transposition_diatonic != 0):
        raise ValueError("VOICING_PIANO_TRANSPOSE_CONTEXT")
    from .planned_grammar import _state
    spans = {(s.voice_id, s.measure_index, s.start): s for s in prepared_schedule}
    if len(spans) != len(prepared_schedule):
        raise ValueError("VOICING_PREPARED_SPAN_MEMBERSHIP")
    starts, prefix = {}, Fraction(0)
    for measure in measures:
        starts[measure.number] = prefix
        prefix += measure.duration
    starts[len(measures) + 1] = prefix
    harmony_indices = {h.harmony_id: i for i, h in enumerate(harmonies)}
    if len(harmony_indices) != len(harmonies):
        raise ValueError("VOICING_HARMONY_MEMBERSHIP")
    slots, melody, required_frozen = [], [], set()
    for voice in voices:
        role = {"broken_chord": "accompaniment"}.get(voice.role, voice.role)
        ordinal = 0
        for measure in measures:
            here = tuple(h for h in harmonies if h.anchor.measure_index == measure.number)
            segments = ((Fraction(0), measure.duration),) if role == "melody" else tuple(
                (h.anchor.onset, h.duration) for h in here)
            cell_index, span_end = 0, Fraction(0)
            for start, duration in segments:
                span = spans.get((voice.voice_id, measure.number, start))
                if (span is None or span.duration != duration or span.ordinal_before != ordinal
                        or span.cell_index_before != cell_index or start != span_end
                        or span.state != _state(states, voice.semantic_staff_id, measure.number, start)
                        or sum((d.effective for c in span.cells for d in c.durations), Fraction(0)) != duration):
                    raise ValueError("VOICING_PREPARED_CELL_BINDING")
                if role == "accompaniment" and texture.pattern(measure.number) != "offbeat_chords":
                    raise ValueError("VOICING_OFFBEAT_REQUIRED")
                phrase = next(p for p in phrases if p.voice_id == voice.voice_id
                    and p.start_measure <= measure.number <= p.end_measure)
                window = next(w for w in continuity.phrases if w.voice_id == voice.voice_id
                    and w.start_measure == phrase.start_measure)
                onset = start
                for cell in span.cells:
                    for leaf_index, notated in enumerate(cell.durations):
                        key = (voice.voice_id, measure.number, onset)
                        absolute = starts[measure.number] + onset
                        if leaf_index not in cell.rest_indices:
                            if role == "melody":
                                required_frozen.add(key)
                                chosen = frozen_pitches.get(key)
                                if (type(chosen) is not tuple or len(chosen) != 1
                                        or any(type(p) is not WrittenPitch for p in chosen)):
                                    raise ValueError("VOICING_FROZEN_MELODY_MEMBERSHIP")
                                melody.append((absolute, absolute + notated.effective, role,
                                    tuple((p.midi, p.diatonic, p.alter) for p in chosen)))
                            else:
                                harmony = max((h for h in here if h.anchor.onset <= onset),
                                    key=lambda h: h.anchor.onset)
                                if harmony.harmony_kind == "no_chord":
                                    raise ValueError("VOICING_NC_SOUNDING_CELL")
                                from score_data_generator.notation.harmony_timeline import recipe_index as recipe_at, structural_pitch
                                harmony_index = harmony_indices[harmony.harmony_id]
                                recipe_index = recipe_at(harmony_policy, harmony_index)
                                recipe = harmony_policy["symbols"][recipe_index]
                                if (recipe["kind"] != harmony.harmony_kind or recipe["quality"] != harmony.quality
                                        or recipe["degrees"] != [{"operation": d.operation, "degree": d.degree,
                                            "alteration": d.alteration} for d in harmony.degrees]):
                                    raise ValueError("VOICING_ACTUAL_RECIPE_SEQUENCE")
                                low, high = REGISTERS[role]
                                bounds = part.declared_range
                                lower = max(low, bounds.written_min, bounds.sounding_min,
                                    window.center_midi - continuity.policy.register_radius)
                                upper = min(high, bounds.written_max, bounds.sounding_max,
                                    window.center_midi + continuity.policy.register_radius)
                                phase = (absolute - starts[window.start_measure]) / (
                                    starts[window.end_measure + 1] - starts[window.start_measure])
                                target = phrase_target(window.gesture, window.center_midi, phase,
                                    (0 if phrase.transform == 'harmonic_owner' and not phrase.motive_degrees else phrase.motive_degrees[ordinal % len(phrase.motive_degrees)]))
                                lookup = {}
                                if role == "accompaniment":
                                    degrees = tuple(policy["degree_sets"][recipe_index])
                                    obligations = {c.degree for c in span.constraints if c.event_onset == onset}
                                    if not obligations <= set(degrees):
                                        raise ValueError("VOICING_REQUIRED_DEGREE_NOT_SELECTED")
                                    domain = candidates(harmony.root_step, harmony.root_alter, recipe,
                                        harmony_policy["policy_id"], degrees, policy["placement"], lower, upper)
                                    lookup = {c.pitches: c for c in domain}
                                    choices = tuple(lookup)
                                    from score_data_generator.notation.accompaniment_patterns import grouped_offbeat_rest
                                    gap = grouped_offbeat_rest((span.state.meter_count, span.state.meter_unit),
                                        span.state.beat_groups, onset, notated.effective)
                                else:
                                    choices = bass_candidates(harmony.bass_step or harmony.root_step,
                                        harmony.bass_alter if harmony.bass_step else harmony.root_alter, lower, upper)
                                    anchor = structural_pitch(harmony_policy, harmony_index, harmony)
                                    if anchor is not None:
                                        choices = tuple(choice for choice in choices if choice == (anchor,))
                                    gap = None
                                if not choices:
                                    raise ValueError("VOICING_REGISTER_CAPACITY")
                                from score_data_generator.notation.structured_harmony import recipe_tones
                                from score_data_generator.notation.voicing import NATURAL
                                root = NATURAL[harmony.root_step] + harmony.root_alter
                                chord_pcs = frozenset((root + interval) % 12 for _, interval in
                                    recipe_tones(recipe, policy_id=harmony_policy["policy_id"]))
                                motion_preference = None
                                from score_data_generator.notation.pitch_motion import behavior_for, voicing_descriptor
                                if (role == "accompaniment" and behavior_for(getattr(continuity, "pitch_motion", None),
                                        voice.part_id, voice.voice_id) == "phrase_voicing"):
                                    motion_preference = voicing_descriptor(continuity.source_seed,
                                        continuity.pitch_motion, voice.voice_id, window.start_measure,
                                        harmony_indices[harmony.harmony_id], degrees)["preferred_degree"]
                                slots.append(_Slot(key, absolute, absolute + notated.effective, role,
                                    harmony, recipe_index, window, target, gap, choices, lookup, chord_pcs,
                                    motion_preference))
                        ordinal += 1
                        onset += notated.effective
                    cell_index += 1
                if onset != start + duration:
                    raise ValueError("VOICING_PREPARED_CELL_BINDING")
                span_end = start + duration
            if span_end != measure.duration:
                raise ValueError("VOICING_PREPARED_CELL_BINDING")
    if set(frozen_pitches) != required_frozen or set(spans) != {
            (v.voice_id, m.number, start) for v in voices for m in measures
            for start in ([Fraction(0)] if v.role == "melody" else
                [h.anchor.onset for h in harmonies if h.anchor.measure_index == m.number])}:
        raise ValueError("VOICING_FROZEN_OR_PREPARED_MEMBERSHIP")
    validate_intervals(tuple(melody))
    slots_by_key = {slot.key: slot for slot in slots}
    if len(slots_by_key) != len(slots):
        raise ValueError("VOICING_SLOT_MEMBERSHIP")
    final_counts, statistics = {}, {}
    metrics = {"domain_builds": len(slots), "conditional_evaluations": 0, "compatibility_checks": 0}
    def provider(raw_slot, overlaps, selected):
        slot = slots_by_key[raw_slot[0]]
        metrics["conditional_evaluations"] += 1
        metrics["compatibility_checks"] += len(slot.domain)
        choices, counts = ranked_choices(slot, overlaps, selected, slots_by_key)
        final_counts[slot.key] = counts
        return choices
    def observed(row):
        statistics.update({**row, **metrics})
        if observer is not None:
            observer(dict(statistics))
    from score_data_generator.notation.piano_layout import allocate
    chosen = allocate([(s.key, s.start, s.end, s.role, s.domain) for s in slots], tuple(melody),
        candidate_provider=provider, interval_validator=validate_intervals, observer=observed)
    result = dict(frozen_pitches)
    result.update({key: tuple(WrittenPitch("cdefgab"[p[1] % 7], p[1] // 7, p[2]) for p in values)
        for key, values in chosen.items()})
    realized = tuple(_SelectedRealization(slot, slot.candidate_lookup[chosen[slot.key]],
        dict(final_counts[slot.key])) for slot in slots if slot.role == "accompaniment")
    return VoicingAllocation(typed_policy(policy, harmony_policy), result, realized, dict(statistics))
