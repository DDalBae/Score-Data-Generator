"""Pre-event, bounded role-aware pitch and voicing allocation.

The existing rhythm/voice planner owns every attack, rest and beam. This owner
selects pitches once, before Note/Event construction, and records phrase intent.
"""
from fractions import Fraction
from score_data_generator.core.continuity import (ContinuityPhrase, METERED_POLICY, GROUPED_POLICY, MAX_CANDIDATES,
    phrase_variant, register_center, phrase_target, selection_key, arpeggio_target)
from .tonality import spelled_scale_pitch


def form_melody_pitch(part, state, phrase, index, lower, upper, center, *, previous=None, direction=True, cadence=None):
    """Realize an explicit ordered motif inside the existing pitch domain."""
    from score_data_generator.notation.sectional_form import motif_pitch
    from .tonality import tonic_step
    from .planned_grammar import _chord_pitches, _pc
    safe=[]
    for degree in (range(0, 70) if lower < 24 or upper > 96 else range(7, 64)):
        both=[spelled_scale_pitch(degree,state.key_fifths,state.key_mode,state.minor_policy,ascending=a) for a in (False,True)]
        if all(lower<=p.midi<=upper and part.declared_range.sounding_min<=p.midi+part.transposition_semitones<=part.declared_range.sounding_max for p in both):
            safe.append(both[0])
    nominal=motif_pitch(phrase.motive_degrees,index,tuple(safe),center,tonic_step(state.key_fifths,state.key_mode))
    ascending=nominal.diatonic>previous if previous is not None and nominal.diatonic!=previous else direction
    nominal=spelled_scale_pitch(nominal.diatonic,state.key_fifths,state.key_mode,state.minor_policy,ascending=ascending)
    if cadence is not None:
        roots=[p for p in _chord_pitches(part,cadence) if lower<=p.midi<=upper
            and (p.midi+part.transposition_semitones)%12==_pc(cadence.root_step,cadence.root_alter)]
        if not roots:raise ValueError('SECTION_FORM_CADENCE_PITCH_CAPACITY')
        nominal=min(roots,key=lambda p:(abs(p.midi-nominal.midi),abs(p.diatonic-nominal.diatonic),p.midi,p.diatonic,p.alter))
    return nominal


def freeze_prepared_melody(continuity, voices, parts, measures, harmonies, phrases, schedule, *, grammar_policy=None, states=None):
    """Select the original C1 melody once, before companion pitch allocation."""
    from score_data_generator.notation.sectional_form import selected_v2
    from types import SimpleNamespace
    form=selected_v2(grammar_policy)
    ties=None
    if form:
        from .state_context import TieObligations
        ties=TieObligations(grammar_policy.state_context,voices,measures,tonal_states=states,section_form=grammar_policy.section_form)
    result = {}; prior=[]; indices={}; previous={}; directions={}; lasts={}
    if form:
        for span in schedule:
            voice=next(v for v in voices if v.voice_id==span.voice_id)
            if voice.role!='melody':continue
            phrase=next(p for p in phrases if p.voice_id==voice.voice_id and p.start_measure<=span.measure_index<=p.end_measure)
            onset=span.start
            for cell in span.cells:
                for j,d in enumerate(cell.durations):
                    if j not in cell.rest_indices and not (onset==0 and (voice.voice_id,span.measure_index) in ties.rows):
                        lasts[voice.voice_id,phrase.start_measure]=(span.measure_index,onset)
                    onset+=d.effective
    for span in schedule:
        voice = next(v for v in voices if v.voice_id == span.voice_id)
        if voice.role != 'melody':
            continue
        part = next(p for p in parts if p.part_id == voice.part_id)
        here = tuple(h for h in harmonies if h.anchor.measure_index == span.measure_index)
        phrase = next(p for p in phrases if p.voice_id == voice.voice_id
            and p.start_measure <= span.measure_index <= p.end_measure)
        onset, ordinal = span.start, span.ordinal_before
        for cell in span.cells:
            for index, notated in enumerate(cell.durations):
                if index not in cell.rest_indices:
                    harmony = max((h for h in here if h.anchor.onset <= onset), key=lambda h: h.anchor.onset)
                    key=(voice.voice_id,span.measure_index,onset)
                    required=ties.required_pitches(voice,span.measure_index,onset,prior) if ties else ()
                    phrase_key=(voice.voice_id,phrase.start_measure)
                    index_=indices.get(phrase_key,0)
                    cadence=form and phrase.cadence!='continuation' and lasts[phrase_key]==(span.measure_index,onset)
                    if continuity is not None:
                        chosen=tuple(continuity.choose(voice,part,span.state,harmony,here[-1],phrase,
                            span.measure_index,onset,notated.effective,ordinal,required_pitches=required,
                            **({'form_index':index_,'form_cadence':cadence} if form else {})))
                    else:
                        lower,upper=part.declared_range.written_min,part.declared_range.written_max
                        center=register_center(voice.role,part.instrument_id,lower,upper)
                        chosen=required or (form_melody_pitch(part,span.state,phrase,index_,lower,upper,center,
                            previous=previous.get(voice.voice_id),direction=directions.get(voice.voice_id,True),
                            cadence=here[-1] if cadence else None),)
                    if ties:
                        chosen=tuple(ties.pitches(voice,span.measure_index,onset,chosen,prior,part,None,
                            duration=notated.effective,cadence=cadence))
                        if not required:indices[phrase_key]=index_+1
                        old=previous.get(voice.voice_id);new=chosen[0].diatonic
                        if old is not None and new!=old:directions[voice.voice_id]=new>old
                        previous[voice.voice_id]=new
                        prior.append(SimpleNamespace(voice_id=voice.voice_id,measure_index=span.measure_index,onset=onset,
                            duration=notated.effective,notes=tuple(SimpleNamespace(written_pitch=p) for p in chosen)))
                        if continuity is not None:
                            continuity.previous[voice.voice_id].update(midis=tuple(p.midi for p in chosen),diatonic=new,
                                direction=directions.get(voice.voice_id,True))
                    result[key]=chosen
                onset += notated.effective
                ordinal += 1
    return result


class ContinuityAllocation:
    def __init__(self, seed, policy, voices, parts, phrases, *, measure_durations=None, piano_layout=None,
                 planned_extensions=False, harmony_response=False, exact_slash=False, pitch_motion=None, register_plan=None,
                 metric_context=None, rule_sampling=None):
        self.policy = policy
        self.rule_sampling = rule_sampling
        if rule_sampling is not None:
            from score_data_generator.notation.rule_sampling import address, integer
            seed = integer(address(rule_sampling, 'pitch', 'continuity_gestures'), 2**63)
        self.register_plan = register_plan
        self.source_seed = seed
        self.pitch_motion = pitch_motion
        self.motion_history = {}
        self.motion_decisions = []
        self.planned_extensions = planned_extensions
        self.harmony_response = harmony_response
        self.exact_slash = exact_slash
        self.candidate_counts = []
        if planned_extensions and (policy.policy_id not in {"role-aware-phrase-continuity-v1", GROUPED_POLICY}
                                   or policy.register_radius != 12):
            raise ValueError("PLANNED_EXTENSION_CONTINUITY_CONTEXT")
        self.measure_durations = None
        self.metric_context = None
        if metric_context is not None:
            from score_data_generator.notation.meter_timeline import MetricMeasure
            if (policy.policy_id != GROUPED_POLICY or type(metric_context) not in (tuple, list)
                    or not metric_context or any(type(row) is not MetricMeasure for row in metric_context)
                    or type(measure_durations) not in (tuple, list)
                    or tuple(measure_durations) != tuple(row.duration for row in metric_context)):
                raise ValueError('CONTINUITY_PICKUP_METRIC_CONTEXT')
            cursor = Fraction(0)
            for number, row in enumerate(metric_context, 1):
                phase = row.nominal_duration - row.duration
                if (row.measure_index != number or row.absolute_start != cursor
                        or row.nominal_duration != Fraction(*row.meter)
                        or type(row.duration) is not Fraction or row.duration <= 0
                        or row.metric_phase != phase or (number > 1 and phase != 0)
                        or number == 1 and (phase <= 0 or row.duration not in
                            {Fraction(1, 8), Fraction(1, 4), Fraction(3, 8)})):
                    raise ValueError('CONTINUITY_PICKUP_METRIC_CONTEXT')
                cursor += row.duration
            self.metric_context = tuple(metric_context)
        if policy.policy_id in {METERED_POLICY, GROUPED_POLICY}:
            from score_data_generator.notation.meter_timeline import GROUPED_METERS
            allowed = {Fraction(*meter) for meter in GROUPED_METERS} if policy.policy_id == GROUPED_POLICY else {Fraction(3, 4), Fraction(1)}
            if (type(measure_durations) not in (tuple, list) or not measure_durations
                    or any(type(d) is not Fraction or (self.metric_context[number].nominal_duration
                           if self.metric_context is not None else d) not in allowed
                           for number, d in enumerate(measure_durations))):
                raise ValueError("CONTINUITY_METERED_DURATIONS_REQUIRED")
            self.measure_durations = tuple(measure_durations)
            starts = [Fraction(0)]
            for duration in self.measure_durations:
                starts.append(starts[-1] + duration)
            self.measure_starts = tuple(starts)
        self.phrases = []
        for ordinal, voice in enumerate(voices):
            part = next(p for p in parts if p.part_id == voice.part_id)
            lower, upper = part.declared_range.written_min, part.declared_range.written_max
            nominal = register_center(voice.role, part.instrument_id, lower, upper)
            if piano_layout is not None and voice.role in {"bass", "broken_chord"}:
                from score_data_generator.notation.piano_layout import REGISTERS
                nominal = REGISTERS["accompaniment" if voice.role == "broken_chord" else "bass"][2]
            for phrase in (p for p in phrases if p.voice_id == voice.voice_id):
                gesture, shift = phrase_variant(seed, ordinal, phrase.start_measure)
                from score_data_generator.notation.register_plan import window_for
                selected = window_for(register_plan, voice.voice_id, phrase.start_measure)
                center = selected['center_midi'] if selected else max(lower, min(upper, nominal + shift))
                self.phrases.append(ContinuityPhrase(voice.voice_id, phrase.start_measure,
                    phrase.end_measure, voice.role, center, gesture))
        self.phrases = tuple(self.phrases)
        self.previous = {}

    def interrupt(self, voice_id):
        self.previous.pop(voice_id, None)
        self.motion_history.pop(voice_id, None)

    def _time_context(self, measure, onset, duration, window):
        if self.measure_durations is None:
            phase = ((Fraction(measure - window.start_measure) + onset)
                     / (window.end_measure - window.start_measure + 1))
            return Fraction(measure - 1) + onset, phase, onset + duration == 1
        absolute = self.measure_starts[measure - 1] + onset
        phrase_start = self.measure_starts[window.start_measure - 1]
        phrase_duration = self.measure_starts[window.end_measure] - phrase_start
        phase = (absolute - phrase_start) / phrase_duration
        return absolute, phase, onset + duration == self.measure_durations[measure - 1]

    def choose(self, voice, part, state, harmony, cadence_harmony, phrase,
                 measure, onset, duration, ordinal, *, accompaniment_pattern=None, extension_degrees=(), required_pitches=(), form_index=None, form_cadence=False):
        from .planned_grammar import _chord_pitches, _pc
        window = next(w for w in self.phrases if w.voice_id == voice.voice_id
                      and w.start_measure <= measure <= w.end_measure)
        lower = max(part.declared_range.written_min, window.center_midi - self.policy.register_radius)
        upper = min(part.declared_range.written_max, window.center_midi + self.policy.register_radius)
        from score_data_generator.notation.register_plan import window_for
        selected_window = window_for(self.register_plan, voice.voice_id, measure)
        if selected_window is not None:
            lower = max(lower, selected_window['written_min'])
            upper = min(upper, selected_window['written_max'])
        absolute, phase, at_bar_end = self._time_context(measure, onset, duration, window)
        metric_phase = self.metric_context[measure - 1].metric_phase if self.metric_context is not None else Fraction(0)
        metric_onset = onset + metric_phase
        target = phrase_target(window.gesture, window.center_midi, phase,
                               (0 if phrase.transform == 'harmonic_owner' and not phrase.motive_degrees else phrase.motive_degrees[ordinal % len(phrase.motive_degrees)]))
        prior = self.previous.get(voice.voice_id)
        offbeat = voice.role == 'broken_chord' and accompaniment_pattern == 'offbeat_chords'
        rule_chord = (self.rule_sampling is not None and voice.role == 'broken_chord'
            and accompaniment_pattern == 'sustained_chords')
        if self.policy.policy_id == GROUPED_POLICY:
            from score_data_generator.notation.accompaniment_patterns import grouped_offbeat_rest
            gap = grouped_offbeat_rest((state.meter_count, state.meter_unit), state.beat_groups,
                onset, duration, **({'pickup_phase': metric_phase} if metric_phase else {})) if offbeat else None
            continuous = prior is not None and (prior["end"] == absolute or offbeat
                and prior.get('phrase_start') == window.start_measure and gap is not None
                and absolute - prior['end'] == gap)
        else:
            continuous = prior is not None and (prior["end"] == absolute or offbeat
                and prior.get('phrase_start') == window.start_measure
                and 0 <= absolute - prior['end'] <= Fraction(1, 8))
        previous = prior["midis"] if continuous else ()
        motion = prior["motion"] if continuous else 0
        from score_data_generator.notation.pitch_motion import (
            behavior_for, melody_descriptor, melody_selection_key)
        selected_motion = behavior_for(self.pitch_motion, voice.part_id, voice.voice_id) == "motivic_melody"
        history = self.motion_history.get(voice.voice_id, ()) if continuous else ()
        descriptor = None
        if selected_motion:
            descriptor = melody_descriptor(self.source_seed, self.pitch_motion, voice.voice_id,
                window.start_measure, ordinal, window.center_midi)
            target = descriptor["target_midi"]
        diatonic = prior["diatonic"] if prior else None
        direction = prior["direction"] if prior else True
        nc = self.harmony_response and getattr(harmony, "harmony_kind", None) == "no_chord"
        if nc and (voice.role != "melody" or extension_degrees):
            raise ValueError("HARMONY_RESPONSE_SOUNDING_ROLE_OR_OBLIGATION")
        cadence = voice.role == "melody" and phrase.cadence != "continuation" and measure == phrase.end_measure and at_bar_end and not nc
        if form_index is not None:
            cadence=form_cadence and not nc
            if not required_pitches:
                required_pitches=(form_melody_pitch(part,state,phrase,form_index,lower,upper,window.center_midi,
                    previous=diatonic,direction=direction,cadence=cadence_harmony if cadence else None),)
        active_harmony = cadence_harmony if cadence else harmony
        harmonic = [] if nc else _chord_pitches(part, active_harmony)
        root = None if nc else _pc(active_harmony.root_step, active_harmony.root_alter)
        chord_pcs = {p.midi % 12 for p in harmonic}
        if voice.role == "melody":
            pool = []
            for degree in (range(0, 70) if selected_window is not None else range(7, 56)):
                ascending = degree > diatonic if diatonic is not None and degree != diatonic else direction
                pitch = spelled_scale_pitch(degree, state.key_fifths, state.key_mode,
                                             state.minor_policy, ascending=ascending)
                if lower <= pitch.midi <= upper and (not cadence or pitch.midi % 12 == root):
                    pool.append(pitch)
        else:
            pool = [p for p in harmonic if lower <= p.midi <= upper]
            if voice.role == "bass":
                bass = _pc(active_harmony.bass_step or active_harmony.root_step,
                           active_harmony.bass_alter if active_harmony.bass_step else active_harmony.root_alter)
                pool = [p for p in pool if p.midi % 12 == bass]
                if self.exact_slash:
                    step = active_harmony.bass_step or active_harmony.root_step
                    alter = active_harmony.bass_alter if active_harmony.bass_step else active_harmony.root_alter
                    pool = [p for p in pool if (p.step, p.alter) == (step, alter)]
        if self.planned_extensions:
            pool = [p for p in pool if part.declared_range.sounding_min <=
                    p.midi + part.transposition_semitones <= part.declared_range.sounding_max]
        pool = sorted(set(pool), key=lambda p: (p.midi, p.diatonic, p.alter))
        if voice.role == "broken_chord" and not offbeat and not rule_chord:
            target = arpeggio_target([p.midi for p in pool], window.center_midi, ordinal)
        size = 3 if offbeat or rule_chord or voice.role == "support" and part.instrument_id == "piano" else 1
        if self.planned_extensions:
            from .planned_extensions import degree_pools, constrained_candidates
            required = degree_pools(part, state, harmony, extension_degrees, lower, upper)
            candidates, enumerated_count = constrained_candidates(pool, size, required, offbeat=offbeat)
            legal_count = len(candidates)
        else:
            if extension_degrees:
                raise ValueError("PLANNED_EXTENSION_MODE_REQUIRED")
            candidates = [tuple(pool[i:i + size]) for i in range(len(pool) - size + 1)]
            candidates = [c for c in candidates if len({p.midi for p in c}) == size]
            if offbeat or rule_chord:
                candidates = [c for c in candidates if len({p.midi % 12 for p in c}) == 3]
        if required_pitches:
            candidates = [c for c in candidates if all(p in c for p in required_pitches)]
        pivot = sum(previous) // len(previous) if previous else target
        if selected_motion:
            candidates.sort(key=lambda c: (*melody_selection_key(tuple(p.midi for p in c), target,
                previous, motion, chord_pcs, metric_onset.denominator <= 4 and not nc, history),
                tuple((p.diatonic, p.alter) for p in c)))
        else:
            candidates.sort(key=lambda c: (abs(sum(p.midi for p in c) // len(c) - pivot),
                abs(sum(p.midi for p in c) // len(c) - target), tuple((p.midi, p.diatonic, p.alter) for p in c)))
        candidates = candidates[:MAX_CANDIDATES]
        if not candidates:
            if extension_degrees:
                raise ValueError(f"PLANNED_EXTENSION_NO_LEGAL_CANDIDATE:harmony={harmony.harmony_id}:"
                    f"voice={voice.voice_id}:measure={measure}:degrees={','.join(map(str, extension_degrees))}")
            raise ValueError("CONTINUITY_NO_LEGAL_CANDIDATE")
        if self.planned_extensions:
            from score_data_generator.core.grammar import PlannedCandidateCount
            self.candidate_counts.append(PlannedCandidateCount(voice.voice_id, measure, onset,
                len(pool), enumerated_count, legal_count, len(candidates)))
        if self.rule_sampling is not None and not selected_motion and voice.role != 'melody':
            from score_data_generator.notation.rule_sampling import address, choose
            selected = choose(address(self.rule_sampling, 'pitch', voice.part_id, voice.voice_id,
                window.start_measure, measure, [onset.numerator, onset.denominator], ordinal), candidates,
                costs=[selection_key(tuple(p.midi for p in c), target, previous, motion,
                    'support' if offbeat or rule_chord else voice.role, chord_pcs, metric_onset.denominator <= 4 and not nc)[0]
                    for c in candidates])
        elif selected_motion:
            selected = min(candidates, key=lambda c: (*melody_selection_key(tuple(p.midi for p in c), target,
                previous, motion, chord_pcs, metric_onset.denominator <= 4 and not nc, history),
                tuple((p.diatonic, p.alter) for p in c)))
        else:
            selected = min(candidates, key=lambda c: (*selection_key(tuple(p.midi for p in c), target,
                previous, motion, 'support' if offbeat else voice.role, chord_pcs, metric_onset.denominator <= 4 and not nc),
                tuple((p.diatonic, p.alter) for p in c)))
        midis = tuple(p.midi for p in selected)
        new_diatonic = selected[-1].diatonic
        if diatonic is not None and new_diatonic != diatonic:
            direction = new_diatonic > diatonic
        self.previous[voice.voice_id] = {"midis": midis, "diatonic": new_diatonic,
            "direction": direction, "motion": (sum(midis) // len(midis) - pivot) if previous else 0,
            "end": absolute + duration, "phrase_start": window.start_measure}
        if selected_motion:
            self.motion_history[voice.voice_id] = (*history, midis)[-4:]
            self.motion_decisions.append({"voice_id": voice.voice_id, "measure_index": measure,
                "onset": onset, "ordinal": ordinal, "behavior": "motivic_melody",
                **descriptor, "history": history, "selected_midis": midis})
        return list(selected)
