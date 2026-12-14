"""Selected state updates and leaf obligations before event materialization."""
from dataclasses import replace
from fractions import Fraction
from score_data_generator.core.instrumentation import written_key_fifths
from score_data_generator.core.music_types import Relation


def states_for_context(identity, policy, parts, staves, measures, initial):
    from score_data_generator.notation.tonal_context import selected
    tonal = selected(policy)
    context = getattr(policy, "state_context", None)
    if context is None and not tonal:
        raise ValueError("STATE_CONTEXT_REQUIRED")
    staff_parts = {s.staff_id: next(p for p in parts if p.part_id == s.part_id) for s in staves}
    durations = {m.number: m.duration for m in measures}
    changes = {}
    for row in context.clef_changes if context is not None else ():
        onset = Fraction(*row.onset)
        if row.staff_id not in staff_parts or row.measure_index not in durations or onset >= durations[row.measure_index]:
            raise ValueError("STATE_CONTEXT_CLEF_OWNER_OR_TIME")
        changes[row.staff_id, row.measure_index, onset] = row
    result = []
    for first in initial:
        result.append(first)
        current = first
        part = staff_parts[first.staff_id]
        keys = {c.measure_index: c for c in policy.key_changes}
        timeline = getattr(policy, "meter_timeline", None) if tonal or hasattr(policy, "metric_rhythm") else None
        from score_data_generator.notation.metric_segments import selected as segmented, changes as segment_changes
        if segmented(timeline):
            from types import SimpleNamespace
            meters={(c['measure_index'],Fraction(*c['onset'])):SimpleNamespace(**c) for c in
                segment_changes(timeline,(first.meter_count,first.meter_unit),first.beat_groups)}
        else:
            meters={(c.measure_index,Fraction(0)):c for c in timeline.changes} if timeline is not None else {}
        positions = ({(m, Fraction(0)) for m in keys} | set(meters)
            | {(m, q) for staff, m, q in changes if staff == first.staff_id})
        for measure, onset in sorted(positions):
            fields = {}
            if not onset and measure in keys:
                key = keys[measure]
                # Match planned_structure's existing typed-percussion state:
                # a shared key change does not assign pitch to an unpitched part.
                unpitched = getattr(part, 'sound_kind', None) == 'unpitched'
                fields.update(key_fifths=0 if unpitched else written_key_fifths(key.concert_fifths, part),
                    concert_key_fifths=0 if unpitched else key.concert_fifths,
                    key_mode='major' if unpitched else key.mode,
                    minor_policy='natural' if unpitched else key.minor_policy)
            if (measure,onset) in meters:
                meter = meters[measure,onset]
                fields.update(meter_count=meter.meter[0], meter_unit=meter.meter[1],
                    beat_groups=tuple(getattr(meter, "beat_groups", (1,) * meter.meter[0])))
            clef = changes.get((first.staff_id, measure, onset))
            if clef is not None:
                fields.update(clef_shape=clef.shape, clef_line=clef.line)
            current = replace(current, state_id=f"state_{identity}_{first.staff_id}_m{measure:03d}_{onset.numerator}_{onset.denominator}",
                measure_index=measure, onset=onset, **fields)
            result.append(current)
    return tuple(result)


class TieObligations:
    def __init__(self, context, voices, measures, *, tonal_states=None, phrase_distribution=None, section_form=None, prepared_leaves=None):
        self.rows = {(r.voice_id, r.from_measure + 1): r for r in context.ties}
        self.outgoing = {(r.voice_id, r.from_measure): r for r in context.ties}
        self.durations = {m.number: m.duration for m in measures}
        self.bound = {}
        self.tonal_states = tonal_states
        self.prepared_leaves = prepared_leaves or {}
        selected = {(r.voice_id, r.from_measure) for r in context.ties if getattr(r, 'leaf_selection', None)}
        if selected != set(self.prepared_leaves):
            raise ValueError('STATE_CONTEXT_PREPARED_LEAF_AUTHORITY')
        if any(r.voice_id not in {v.voice_id for v in voices if v.role in ({"melody", "support"} if phrase_distribution is not None else {"melody"})} for r in context.ties):
            raise ValueError("STATE_CONTEXT_TIE_MELODY_SCOPE")
        from score_data_generator.notation.sectional_form import selected_v2
        if tonal_states is not None and not selected_v2(section_form):
            voice_map = {v.voice_id: v for v in voices}
            for row in context.ties:
                voice = voice_map[row.voice_id]
                before = self._state(voice.semantic_staff_id, row.from_measure,
                    self.durations[row.from_measure])
                after = self._state(voice.semantic_staff_id, row.from_measure + 1, Fraction(0))
                if (before.concert_key_fifths, before.key_mode, before.minor_policy) == (
                        after.concert_key_fifths, after.key_mode, after.minor_policy):
                    raise ValueError("TONAL_CONTEXT_TIE_CHANGE_REQUIRED")

    def _state(self, staff, measure, onset):
        return max((s for s in self.tonal_states if s.staff_id == staff
            and (s.measure_index, s.onset) <= (measure, onset)),
            key=lambda s: (s.measure_index, s.onset))

    def required_pitches(self, voice, measure, onset, events):
        """Incoming continuation constrains candidates before C1 selection."""
        row = self.rows.get((voice.voice_id, measure)) if not onset else None
        if row is None:
            return ()
        if getattr(row, 'leaf_selection', None):
            return (self.prepared_leaves[row.voice_id, row.from_measure],)
        prior = next((e for e in reversed(events) if e.voice_id == voice.voice_id), None)
        if (prior is None or prior.measure_index != row.from_measure
                or prior.onset + prior.duration != self.durations[row.from_measure]
                or len(prior.notes) <= row.leaf_index):
            raise ValueError("STATE_CONTEXT_TIE_ADJACENT_ATTACK_REQUIRED")
        return (prior.notes[row.leaf_index].written_pitch,)

    def _outgoing_pitches(self, row, voice, measure, onset, selected, prior_events, part, cadence):
        from .tonality import spelled_scale_pitch
        from score_data_generator.notation.tonal_context import common_spelled_pitches
        if len(selected) <= row.leaf_index:
            raise ValueError("TONAL_CONTEXT_TIE_LEAF_CAPACITY")
        before = self._state(voice.semantic_staff_id, measure, onset)
        after = self._state(voice.semantic_staff_id, measure + 1, Fraction(0))
        nominal = selected[row.leaf_index]
        candidates = {}
        domains = [[], []]
        for index in range(7, 64):
            ascending = incoming_direction(prior_events, voice.voice_id, index)
            for side, state in enumerate((before, after)):
                pitch = spelled_scale_pitch(index, state.key_fifths, state.key_mode,
                    state.minor_policy, ascending=ascending)
                sounding = pitch.midi + part.transposition_semitones
                if (part.declared_range.written_min <= pitch.midi <= part.declared_range.written_max
                        and part.declared_range.sounding_min <= sounding <= part.declared_range.sounding_max
                        and (not cadence or pitch.midi % 12 == nominal.midi % 12)):
                    key = (pitch.midi, pitch.diatonic, pitch.alter, sounding)
                    domains[side].append(key)
                    if side == 0:
                        candidates[key] = pitch
        legal = common_spelled_pitches(*domains)
        # A one-note bar may continue an incoming tie and begin the next one.
        # That fixed continuation cannot be changed to a new common candidate.
        incoming = self.bound.get((voice.voice_id, measure)) if not onset else None
        if incoming is not None:
            retained = incoming[2]
            legal = tuple(k for k in legal if candidates[k] == retained)
        if not legal:
            raise ValueError("TONAL_CONTEXT_TIE_COMMON_SPELLING_CAPACITY")
        key = min(legal, key=lambda k: (abs(k[0] - nominal.midi),
            abs(k[1] - nominal.diatonic), k[0], k[1], k[2]))
        chosen = list(selected)
        chosen[row.leaf_index] = candidates[key]
        if len(set(chosen)) != len(chosen):
            raise ValueError("TONAL_CONTEXT_TIE_LEAF_CAPACITY")
        return sorted(chosen, key=lambda p: p.midi)

    def pitches(self, voice, measure, onset, selected, prior_events, part, texture, *, duration=None, cadence=False):
        row = self.rows.get((voice.voice_id, measure))
        outgoing = self.outgoing.get((voice.voice_id, measure)) if self.tonal_states is not None else None
        completes_bar = duration is not None and onset + duration == self.durations[measure]
        # The selected surface owner allocated all chord leaves before events.
        # Bind the exact prepared leaf; never insert/replace a chord tone here.
        selected_row = row if row is not None and not onset else outgoing if completes_bar else None
        if selected_row is not None and getattr(selected_row, 'leaf_selection', None):
            retained = self.prepared_leaves[selected_row.voice_id, selected_row.from_measure]
            if sum(p == retained for p in selected) != 1:
                raise ValueError('STATE_CONTEXT_PREPARED_LEAF_MISSING')
            if row is not None and not onset:
                previous = next((e for e in reversed(prior_events) if e.voice_id == voice.voice_id), None)
                leaves = [] if previous is None else [n for n in previous.notes if n.written_pitch == retained]
                if (previous is None or previous.measure_index != row.from_measure
                        or previous.onset + previous.duration != self.durations[row.from_measure] or len(leaves) != 1):
                    raise ValueError('STATE_CONTEXT_TIE_ADJACENT_ATTACK_REQUIRED')
                self.bound[voice.voice_id, measure] = (previous, leaves[0], retained)
            return selected
        if row is None or onset:
            if outgoing is not None and completes_bar:
                return self._outgoing_pitches(outgoing, voice, measure, onset,
                    selected, prior_events, part, cadence)
            return selected
        previous = next((e for e in reversed(prior_events) if e.voice_id == voice.voice_id), None)
        if (previous is None or previous.measure_index != row.from_measure
                or previous.onset + previous.duration != self.durations[row.from_measure]
                or len(previous.notes) <= row.leaf_index):
            raise ValueError("STATE_CONTEXT_TIE_ADJACENT_ATTACK_REQUIRED")
        leaf = previous.notes[row.leaf_index]
        retained = leaf.written_pitch
        if not part.declared_range.written_min <= retained.midi <= part.declared_range.written_max:
            raise ValueError("STATE_CONTEXT_TIE_REGISTER")
        # Constrain the pitch candidates before creating any target Note/Event.
        chosen = sorted([retained, *(p for p in selected if p != retained)][:len(selected)], key=lambda p: p.midi)
        if len(chosen) != len(selected):
            raise ValueError("STATE_CONTEXT_TIE_LEAF_CAPACITY")
        self.bound[voice.voice_id, measure] = (previous, leaf, retained)
        if outgoing is not None and completes_bar:
            chosen = self._outgoing_pitches(outgoing, voice, measure, onset,
                chosen, prior_events, part, cadence)
        if texture and getattr(texture.policy, "partial_ties", False):
            texture.tie_pitches[voice.voice_id, measure] = retained
            texture.previous_melody[voice.voice_id] = chosen[-1].diatonic
        return chosen

    def relations(self, identity, events):
        result = []
        for key, row in self.rows.items():
            if key not in self.bound:
                raise ValueError("STATE_CONTEXT_TIE_UNBOUND")
            previous, leaf, retained = self.bound[key]
            target = next(e for e in events if (e.voice_id, e.measure_index, e.onset) == (*key, Fraction(0)))
            note = next(n for n in target.notes if n.written_pitch == retained)
            result.append(Relation(f"tie_{identity}_context_{row.voice_id}_{row.from_measure:03d}", "tie",
                (previous.event_id, target.event_id), (leaf.note_id, note.note_id), previous.semantic_staff_id, row.voice_id))
        return result


def incoming_direction(events, voice_id, diatonic):
    """Actual prior pitched attacks; rests retain direction, tied repeats add none."""
    previous, ascending = None, True
    for event in events:
        if event.voice_id != voice_id or not event.notes:
            continue
        current = event.notes[0].written_pitch.diatonic
        if previous is not None and current != previous:
            ascending = current > previous
        previous = current
    if previous is not None and diatonic != previous:
        ascending = diatonic > previous
    return ascending


def grouped_metric_structure(identity, measures, initial, metric, timeline):
    """Apply the shared bar metric plan without resetting another state axis.

    Callers own selection and metric validation. This helper owns only frame
    durations and the same grouped bar-state rows used by planned grammar.
    """
    if len(measures) != len(metric):
        raise ValueError('GROUPED_METRIC_FRAME_COUNT')
    measures = tuple(replace(m, duration=row.duration, nominal_duration=row.nominal_duration)
        for m, row in zip(measures, metric, strict=True))
    states = list(initial)
    for change in timeline.changes:
        for first in initial:
            current = max((s for s in states if s.staff_id == first.staff_id
                and (s.measure_index, s.onset) <= (change.measure_index, Fraction(0))),
                key=lambda s: (s.measure_index, s.onset))
            states.append(replace(current,
                state_id=f"state_{identity}_{first.staff_id}_m{change.measure_index:03d}",
                measure_index=change.measure_index, onset=Fraction(0),
                meter_count=change.meter[0], meter_unit=change.meter[1],
                beat_groups=change.beat_groups))
    return measures, tuple(states)
