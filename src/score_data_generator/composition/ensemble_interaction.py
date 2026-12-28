"""Chronological quartet allocation before Event/Note construction.

Harmony, role rhythms and exact coupling reservations are immutable inputs.
Sustained voices stay fixed while new attacks are expanded in bounded beams.
"""
from dataclasses import dataclass, replace
from fractions import Fraction

from score_data_generator.core.ensemble_interaction import (
    EnsembleInteractionPlan, InteractionCell, CouplingBinding, CrossingWitness)
from score_data_generator.core.event_types import MeasureRest, PitchedEvent
from score_data_generator.core.music_types import Note, NotatedDuration, WrittenPitch, Relation
from score_data_generator.notation.ensemble_interaction import (
    ALGORITHM, MAX_CANDIDATES, BEAM_WIDTH, MAX_STEP_EXPANSIONS,
    ROLE_CELLS, typed_policy, role_for_measure)
from .musical_allocation import MusicalEventAllocation
from .musical_grammar import _harmonic_pitches
from .grouped_events import _rng


@dataclass(frozen=True, slots=True)
class _Cell:
    part_id: str
    staff_id: str
    voice_id: str
    measure_index: int
    onset: Fraction
    duration: Fraction
    role: str
    kind: str
    event_id: str

    @property
    def start(self):
        return Fraction(self.measure_index - 1) + self.onset

    @property
    def end(self):
        return self.start + self.duration


@dataclass(frozen=True, slots=True)
class InteractionAllocation:
    allocations: tuple[MusicalEventAllocation, ...]
    feature: EnsembleInteractionPlan
    phrase_plan: object

    def bind(self, events):
        """Check one materialization against the already allocated musical values."""
        by_id = {event.event_id: event for event in events}
        if len(by_id) != len(self.feature.cells) or set(by_id) != {c.event_id for c in self.feature.cells}:
            raise ValueError("ENSEMBLE_INTERACTION_EVENT_MATERIALIZATION")
        for cell in self.feature.cells:
            event = by_id[cell.event_id]
            expected_notes = () if cell.note_id is None else (Note(cell.note_id, cell.written_pitch, cell.sounding_midi),)
            if (event.notes != expected_notes or event.kind != cell.kind
                    or (event.measure_index, event.onset, event.duration, event.semantic_staff_id,
                        event.display_staff_id, event.voice_id) != (cell.measure_index, cell.onset,
                        cell.duration, cell.staff_id, cell.staff_id, cell.voice_id)
                    or event.source_event_id != event.event_id):
                raise ValueError("ENSEMBLE_INTERACTION_EVENT_MATERIALIZATION")
        return self.feature


def _rhythm(policy, harmonies, part_id, number):
    if any(row.part_id == part_id and number in row.measures for row in policy.full_bar_rests):
        return ((Fraction(0), Fraction(1), "mrest"),)
    role = role_for_measure(policy, part_id, number)
    reentry = any(row.part_id == part_id and number - 1 in row.measures for row in policy.full_bar_rests)
    base, cursor = [], Fraction(0)
    for duration, pitched in ROLE_CELLS[role]:
        base.append((cursor, cursor + duration, pitched or reentry and cursor == 0))
        cursor += duration
    reservations = [c for c in policy.couplings if c.measure_index == number
                    and part_id in (c.leader_part_id, c.follower_part_id)]
    cuts = {Fraction(0), Fraction(1)}
    cuts.update(point for start, end, _ in base for point in (start, end))
    cuts.update(point for c in reservations for point in (c.onset, c.onset + c.duration))
    if role == "bass":
        cuts.update(h.anchor.onset for h in harmonies if h.anchor.measure_index == number)
    cuts = sorted(cuts)
    result, cursor = [], Fraction(0)
    while cursor < 1:
        coupling = next((c for c in reservations if c.onset == cursor), None)
        if coupling is not None:
            result.append((cursor, coupling.duration, "note"))
            cursor += coupling.duration
            continue
        end = next(point for point in cuts if point > cursor)
        pitched = next(pitched for start, stop, pitched in base if start <= cursor < stop)
        remaining = end - cursor
        while remaining:
            duration = next(d for d in (Fraction(1), Fraction(1, 2), Fraction(1, 4), Fraction(1, 8)) if d <= remaining)
            result.append((cursor, duration, "note" if pitched else "rest"))
            cursor += duration
            remaining -= duration
    return tuple(result)


def _slot_cells(identity, policy, harmonies, voices):
    result = []
    for voice in voices:
        for number in range(1, 9):
            for ordinal, (onset, duration, kind) in enumerate(_rhythm(policy, harmonies, voice.part_id, number), 1):
                result.append(_Cell(voice.part_id, voice.semantic_staff_id, voice.voice_id, number,
                    onset, duration, role_for_measure(policy, voice.part_id, number), kind,
                    f"e_{identity}_m{number:03d}_{voice.voice_id}_{ordinal:03d}"))
    return tuple(result)


def _coupling_cells(policy, cells):
    bindings = {}
    for intent in policy.couplings:
        selected = {}
        for part in (intent.leader_part_id, intent.follower_part_id):
            matches = [c for c in cells if c.part_id == part and c.measure_index == intent.measure_index
                       and c.onset == intent.onset and c.duration == intent.duration and c.kind == "note"]
            if len(matches) != 1:
                raise ValueError("ENSEMBLE_INTERACTION_COUPLING_RESERVATION")
            selected[part] = matches[0]
        bindings[selected[intent.follower_part_id].event_id] = (selected[intent.leader_part_id].event_id, intent)
    return bindings


def _crossing_constraints(policy, cells):
    """Pick the earliest available sufficient simultaneous interval before pitches."""
    constraints = []
    for window in policy.crossing_windows:
        pairs = []
        uppers = [c for c in cells if c.part_id == window.upper_part_id and c.kind == "note"
                  and window.start_measure <= c.measure_index <= window.end_measure]
        lowers = [c for c in cells if c.part_id == window.lower_part_id and c.kind == "note"
                  and window.start_measure <= c.measure_index <= window.end_measure]
        for upper in uppers:
            for lower in lowers:
                start, end = max(upper.start, lower.start), min(upper.end, lower.end)
                if end - start >= window.minimum_witness_duration:
                    pairs.append((start, upper.event_id, lower.event_id, end - start))
        if not pairs:
            raise ValueError("ENSEMBLE_INTERACTION_CROSSING_RHYTHM_CONFLICT")
        start, upper, lower, duration = min(pairs)
        constraints.append((window, start, duration, upper, lower))
    return tuple(constraints)


def _center(seed, cell, part, crossing):
    low, high = part.declared_range.written_min, part.declared_range.written_max
    offsets = {"lead": 4, "counterline": 0, "inner": -5, "bass": -8}
    center = (low + high) // 2 + offsets[cell.role]
    center += _rng(seed, ALGORITHM, "role-register", cell.part_id, cell.measure_index).randrange(-1, 2)
    for _, _, _, upper, lower in crossing:
        if cell.event_id == upper:
            center = high - 2
        elif cell.event_id == lower:
            center = low + 2
    # A shared lead contour is applied at allocation, with original role and
    # instrument ownership retained even when the cello carries the motive.
    if cell.role == "lead":
        contour = (0, 2, 1, -1, 1, 0)
        center += contour[int(cell.onset * 8) % len(contour)]
    return min(high, max(low, center))


def _allocation_pitches(seed, policy, cells, parts, states, harmonies):
    pitched = {c.event_id: c for c in cells if c.kind == "note"}
    part_by_id = {p.part_id: p for p in parts}
    state_by_staff = {s.staff_id: s for s in states}
    couplings = _coupling_cells(policy, cells)
    crossing = _crossing_constraints(policy, cells)
    grid = {c.start for c in cells} | {c.end for c in cells}
    grid.update(Fraction(h.anchor.measure_index - 1) + h.anchor.onset for h in harmonies)
    beams = [(0, {}, {})]
    maxima = [0, 1, 0]
    for time in sorted(grid):
        attacking = [c for c in cells if c.start == time and c.kind == "note"]
        if not attacking:
            continue
        # Coupling leaders precede their dependent followers at this attack.
        ordered, remaining = [], sorted(attacking, key=lambda c: (c.part_id, c.event_id))
        while remaining:
            available = [c for c in remaining if c.event_id not in couplings
                         or couplings[c.event_id][0] not in {r.event_id for r in remaining}]
            if not available:
                raise ValueError("ENSEMBLE_INTERACTION_CYCLIC_COUPLING")
            chosen = available[0]
            ordered.append(chosen)
            remaining.remove(chosen)
        expansions = 0
        for cell in ordered:
            part = part_by_id[cell.part_id]
            harmony = max((h for h in harmonies if h.anchor.measure_index == cell.measure_index
                           and h.anchor.onset <= cell.onset), key=lambda h: h.anchor.onset)
            center = _center(seed, cell, part, crossing)
            # Only harmonic spelled candidates in this first policy. No new
            # ornamental, tuplet, tie or altered-instrument-range policy.
            candidates = sorted(_harmonic_pitches(part, state_by_staff[cell.staff_id], harmony),
                key=lambda p: (abs(p.midi - center), p.midi, p.step, p.octave, p.alter))[:MAX_CANDIDATES]
            if not candidates:
                raise ValueError("ENSEMBLE_INTERACTION_NO_PITCH_CANDIDATE")
            maxima[0] = max(maxima[0], len(candidates))
            expanded = []
            for cost, assigned, last in beams:
                selected = candidates
                if cell.event_id in couplings:
                    leader_id, coupling = couplings[cell.event_id]
                    if leader_id not in assigned:
                        raise ValueError("ENSEMBLE_INTERACTION_COUPLING_CHRONOLOGY")
                    leader = assigned[leader_id]
                    follower = replace(leader, octave=leader.octave - (coupling.kind == "octave_below"))
                    selected = [follower] if (part.declared_range.written_min <= follower.midi <= part.declared_range.written_max
                        and part.declared_range.sounding_min <= follower.midi + part.transposition_semitones <= part.declared_range.sounding_max
                        and any(p == follower for p in _harmonic_pitches(part, state_by_staff[cell.staff_id], harmony))) else []
                for pitch in selected:
                    expansions += 1
                    if expansions > MAX_STEP_EXPANSIONS:
                        raise ValueError("ENSEMBLE_INTERACTION_EXPANSION_BUDGET")
                    updated = {**assigned, cell.event_id: pitch}
                    if any(upper in updated and lower in updated and updated[upper].midi <= updated[lower].midi
                           for _, _, _, upper, lower in crossing):
                        continue
                    # New attacks compare against all currently sustained
                    # notes. Sustained assignments are never reconsidered.
                    active = [other for other in pitched.values() if other.event_id in assigned
                              and other.start <= time < other.end and other.part_id != cell.part_id]
                    duplicate = sum(assigned[other.event_id].midi == pitch.midi for other in active)
                    previous = last.get(cell.part_id)
                    movement = 0 if previous is None else abs(pitch.midi - previous.midi)
                    score = cost + 2 * abs(pitch.midi - center) + movement + duplicate
                    expanded.append((score, updated, {**last, cell.part_id: pitch}))
            if not expanded:
                raise ValueError("ENSEMBLE_INTERACTION_JOINT_CONSTRAINT_UNSATISFIED")
            def stable(row):
                return (row[0], tuple((identity, pitch.midi, pitch.step, pitch.octave, pitch.alter)
                    for identity, pitch in sorted(row[1].items())))
            beams = sorted(expanded, key=stable)[:BEAM_WIDTH]
            maxima[1] = max(maxima[1], len(beams))
        maxima[2] = max(maxima[2], expansions)
    selected = beams[0][1]
    if set(selected) != set(pitched):
        raise ValueError("ENSEMBLE_INTERACTION_INCOMPLETE_ALLOCATION")
    return selected, maxima, crossing


def plan_interaction(identity, seed, intent, parts, staves, voices, measures, states, harmonies, phrase_plan):
    """Reserve the complete musical schedule and pitches before any source IDs materialize."""
    policy = typed_policy(intent["ensemble_interaction"])
    if (len(parts) != 4 or len(staves) != 4 or len(voices) != 4 or len(measures) != 8
            or any(m.duration != 1 for m in measures)):
        raise ValueError("ENSEMBLE_INTERACTION_ALLOCATION_TOPOLOGY")
    cells = _slot_cells(identity, policy, harmonies, voices)
    pitches, maxima, crossings = _allocation_pitches(seed, policy, cells, parts, states, harmonies)
    part_by_id = {p.part_id: p for p in parts}
    allocations, bound = [], []
    for cell in cells:
        pitch = pitches.get(cell.event_id)
        sounding = None if pitch is None else pitch.midi + part_by_id[cell.part_id].transposition_semitones
        duration = NotatedDuration(cell.duration.denominator)
        if duration.effective != cell.duration:
            raise ValueError("ENSEMBLE_INTERACTION_NOTATED_DURATION")
        allocations.append(MusicalEventAllocation(MeasureRest if cell.kind == "mrest" else PitchedEvent,
            Note, cell.event_id, cell.measure_index, cell.onset, cell.duration, duration, cell.kind,
            () if pitch is None else ((pitch, sounding),), cell.staff_id, cell.voice_id))
        bound.append(InteractionCell(cell.part_id, cell.staff_id, cell.voice_id, cell.measure_index,
            cell.onset, cell.duration, cell.role, cell.kind, cell.event_id,
            cell.event_id if pitch is not None else None, pitch, sounding))
    binding = []
    for coupling in policy.couplings:
        leader = next(c for c in bound if c.part_id == coupling.leader_part_id
            and c.measure_index == coupling.measure_index and c.onset == coupling.onset)
        follower = next(c for c in bound if c.part_id == coupling.follower_part_id
            and c.measure_index == coupling.measure_index and c.onset == coupling.onset)
        binding.append(CouplingBinding(coupling.coupling_id, leader.event_id, leader.note_id,
            follower.event_id, follower.note_id, coupling.measure_index, coupling.onset, coupling.duration))
    witnesses = []
    for window, start, duration, upper, lower in crossings:
        witnesses.append(CrossingWitness(window.window_id, upper, lower, int(start) + 1,
            start - int(start), duration, pitches[upper].midi, pitches[lower].midi))
    feature = EnsembleInteractionPlan(policy, seed, ALGORITHM, tuple(bound), tuple(binding),
        tuple(witnesses), None, *maxima)
    phrases = []
    for row in phrase_plan.voices:
        local = [c for c in bound if c.voice_id == row.voice_id]
        first = next(c for c in local if c.kind == "note")
        rests = tuple(c.measure_index for c in local if c.kind == "mrest")
        reentries = tuple(n for n in range(2, 9) if n - 1 in rests and n not in rests)
        phrases.append(replace(row, entry_measure=first.measure_index, entry_onset=first.onset,
            rest_measures=rests, reentry_measures=reentries))
    return InteractionAllocation(tuple(allocations), feature, replace(phrase_plan, voices=tuple(phrases)))


def beam_interaction_events(identity, events, *, metric_groups=None, metric_groups_by_measure=None,
                            separate_tuplets=False, ordinary_only=False, protected_events=(),
                            syncopated_tail=False, beam_identity=None):
    """Bind consecutive stems in one metric group after event IDs are fixed."""
    if metric_groups is not None and metric_groups_by_measure is not None:
        raise ValueError('BEAM_METRIC_GROUPS_DUAL_AUTHORITY')
    if ordinary_only and metric_groups is None and metric_groups_by_measure is None:
        raise ValueError('ORDINARY_BEAM_METRIC_GROUPS_REQUIRED')
    replacements, relations = {}, []
    if syncopated_tail and not ordinary_only:
        raise ValueError('SYNCOPATED_TAIL_NEEDS_ORDINARY_RUN')
    def group(event, prior=None):
        intervals = (metric_groups_by_measure[event.measure_index]
            if metric_groups_by_measure is not None else metric_groups)
        if intervals is None:
            return int(event.onset * 4)
        for index, (start, end) in enumerate(intervals):
            if start <= event.onset < end:
                release = event.onset + event.duration
                if not ordinary_only or release <= end:
                    return index
                # No attack crosses the accent. A short, late-starting
                # figure may release after it, within half a pulse, when
                # the entire figure fits one beat. Never open a new group
                # on this overhang or carry it into the following attack.
                if (syncopated_tail and prior and prior[0].measure_index == event.measure_index
                        and start < prior[0].onset and release-prior[0].onset <= end-start
                        and 2*(release-end) <= end-start):
                    return index
                return None
        raise ValueError('BEAM_ONSET_OUTSIDE_METRIC_GROUPS')
    protected = set(protected_events)
    for voice in sorted({event.voice_id for event in events}):
        run = []
        def finish():
            if len(run) >= 2:
                beam_id = (f"metric_beam_{run[0].event_id}" if ordinary_only
                    else f"beam_{identity}_interaction_{voice}_{len(relations):03d}")
                if beam_identity is not None:
                    beam_id = beam_identity(run[0],len(relations))
                relations.append(Relation(beam_id, "beam", tuple(e.event_id for e in run),
                    staff_id=run[0].semantic_staff_id, voice_id=voice,
                    beam_levels=tuple(e.notated_duration.beam_level for e in run)))
                replacements.update((e.event_id, replace(e, beam_group_id=beam_id)) for e in run)
        for event in sorted((e for e in events if e.voice_id == voice), key=lambda e: (e.measure_index, e.onset)):
            eligible = bool(event.notes) and event.notated_duration.base >= 8
            if ordinary_only:
                eligible = (eligible and not event.beam_group_id and not event.tuplet_group_id
                    and event.semantic_staff_id == event.display_staff_id and event.event_id not in protected
                    and group(event, run) is not None)
            if run and (not eligible
                        or event.measure_index != run[-1].measure_index
                        or group(event, run) != group(run[-1], run)
                        or ordinary_only and event.display_staff_id != run[-1].display_staff_id
                        or separate_tuplets and event.tuplet_group_id != run[-1].tuplet_group_id
                        or event.onset != run[-1].onset + run[-1].duration):
                finish()
                run = []
            if eligible:
                run.append(event)
        finish()
    return tuple(replacements.get(e.event_id, e) for e in events), tuple(relations)
