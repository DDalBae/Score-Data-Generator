"""Piano role/cell/pitch choices supplied to the common planned composer."""
from dataclasses import asdict, replace
from fractions import Fraction

from score_data_generator.core.polyphony import PolyphonyPolicy, PolyphonyPlan, PolyphonyVoice, PolyphonyWindow, METER_POLYPHONY_POLICY, PHRASE_POLYPHONY_POLICY, PhrasePolyphonyPlan
from score_data_generator.core.topology import EnsemblePart, PitchRange, TypedStaff, PartVoice, StaffGroup
from score_data_generator.core.music_types import NotatedDuration, Relation
from .general_grammar import Cell
from score_data_generator.core.music_types import binary_durations as durations_for
from .tonality import spelled_scale_pitch


def _melodic_domain(harmonic, state, low, high, prior, ascending):
    """Admit a harmony candidate only if its eventual scale spelling fits.

    For instance D-sharp 5 can be inside the active window while its
    diatonic D5 is below it. The entire first chord must be feasible before
    choosing a held member. Subsequent chords keep that exact pitch.
    """
    def legal(pitch):
        if not low <= pitch.midi <= high:
            return False
        up = pitch.diatonic > prior if prior is not None and pitch.diatonic != prior else ascending
        note = spelled_scale_pitch(pitch.diatonic, state.key_fifths, state.key_mode,
                                   state.minor_policy, ascending=up)
        return low <= note.midi <= high

    return tuple(pitch for pitch in harmonic if legal(pitch))


def allocate_piano_texture(intent, parts, staves, voices, measures, *, seed=None):
    from score_data_generator.notation.accompaniment_patterns import POLICIES
    if intent['polyphony']['policy_id'] in POLICIES:
        from .accompaniment_patterns import PianoAccompanimentAllocation
        return PianoAccompanimentAllocation(intent, parts, staves, voices, measures)
    return PianoTextureAllocation(intent, parts, staves, voices, measures, seed=seed)


def piano_topology(identity, intent, topology=None, *, voice_count=None):
    """One reusable piano part, with optional existing vocal topology."""
    if topology is None:
        parts = (EnsemblePart("part_1", "piano", "Piano", "Pno.", "keyboard", 0, 0,
            "pitched", PitchRange(28, 96, 28, 96), "piano"),)
        staves = (TypedStaff("staff_1", "part_1", 1), TypedStaff("staff_2", "part_1", 2))
        voices = ()
        groups = (StaffGroup("staffgrp_" + identity, None, ("staff_1", "staff_2"), (),
            "brace", True, "Piano", "Pno.", "full_score"),)
    else:
        parts, staves, voices, groups = topology
    if 'register_plan' in intent:
        from score_data_generator.notation.register_plan import bounds
        parts = tuple(replace(p, declared_range=PitchRange(*bounds(p.instrument_id))) for p in parts)
    piano = next(p for p in parts if p.instrument_id == "piano")
    upper, lower = sorted((s for s in staves if s.part_id == piano.part_id), key=lambda s: s.number)
    number = piano.part_id.split("_")[-1]
    selected = [replace(v, role="vocal_melody")
        for v in voices if v.part_id != piano.part_id]
    selected.extend((PartVoice(f"voice_{number}_melody", upper.staff_id, 1, "melody", "up", piano.part_id),
        PartVoice(f"voice_{number}_arpeggio", lower.staff_id if "piano_layout" in intent else upper.staff_id,
            2, "broken_chord", "up" if "piano_layout" in intent else "down", piano.part_id),
        PartVoice(f"voice_{number}_bass", lower.staff_id, 1, "bass", "down", piano.part_id)))
    if (intent["polyphony"]["piano_voice_count"] if voice_count is None else voice_count) == 4:
        selected.append(PartVoice(f"voice_{number}_inner", lower.staff_id, 2, "support", "up", piano.part_id))
    return parts, staves, tuple(selected), groups


class PianoTextureAllocation:
    def __init__(self, intent, parts, staves, voices, measures, *, seed=None):
        self.policy = PolyphonyPolicy(**intent["polyphony"])
        self.varied = self.policy.policy_id == PHRASE_POLYPHONY_POLICY
        self.controlled = intent.get('score_variation')
        self.meter = (intent['meter_count'],intent['meter_unit'])
        self.meter_aware = self.policy.policy_id in {METER_POLYPHONY_POLICY, PHRASE_POLYPHONY_POLICY}
        self.variation = None
        if self.varied:
            from score_data_generator.notation.phrase_variation import resolve
            self.variation = resolve(seed, intent["grammar"]["phrase_variation"], controlled=intent.get('score_variation'))
        self.measure_durations = {m.number: m.duration for m in measures}
        self.part = next(p for p in parts if p.instrument_id == "piano")
        self.upper, self.lower = sorted((s for s in staves if s.part_id == self.part.part_id), key=lambda s: s.number)
        self.voices = {v.voice_id: v.voice_id.rsplit("_", 1)[1] for v in voices if v.part_id == self.part.part_id}
        if self.varied:
            from score_data_generator.notation.phrase_variation import pulse_rows
            self.pulses = pulse_rows(self.controlled, self.meter, self.voices.values())
        fast = next(v for v, role in self.voices.items() if role == "arpeggio")
        supports = tuple(v for v in self.voices if v != fast)
        self.windows = (tuple(PolyphonyWindow(w["start_measure"], w["end_measure"], fast, supports)
            for w in self.variation["rapid_windows"]) if self.varied else
            tuple(PolyphonyWindow(start, start + 3, fast, supports)
                for start in range(1, len(measures) - 2, 6)))
        self.plan = PolyphonyPlan(self.policy, self.part.part_id,
            tuple(PolyphonyVoice(v, role) for v, role in self.voices.items()), self.windows)
        if self.varied:
            from score_data_generator.core.phrase_variation import typed_plan
            self.plan = PhrasePolyphonyPlan(self.policy, self.part.part_id,
                self.plan.voice_roles, self.windows, typed_plan(self.variation))
        self.tie_pitches = {}
        self.previous_melody = {}
        self.melody_directions = {}
        self.register_plan = None
        self.arpeggio_domains = {}
        self.arpeggio_path = {}
        self.melody_intervals = {}
        self.bass_domains, self.bass_path = {}, {}
        self.chord_release = {}
        self.attack_history = {}
        self.sample_chords = self.policy.partial_ties and 'state_context' not in intent.get('grammar', {})

    def bind_arpeggio_domains(self, chords, harmonies, phrases):
        from score_data_generator.notation.register_plan import window_for
        lane = next(v for v, role in self.voices.items() if role == 'arpeggio')
        for number, tones in chords.items():
            window = window_for(self.register_plan, lane, number)
            if window is None:
                raise ValueError('SUSTAINED_MISSING_REGISTER')
            allowed = tuple(sorted({p.midi for p in tones
                if window['written_min'] <= p.midi <= window['written_max']}))
            if len(allowed) < 2:
                raise ValueError('SUSTAINED_ARPEGGIO_CAPACITY')
            self.arpeggio_domains[number] = (allowed, window['center_midi'])

        from score_data_generator.notation.phrase_variation import moving_pedal
        if moving_pedal(self.controlled):
            from .musical_grammar import _pc
            bass = next(v for v, role in self.voices.items() if role == 'bass')
            endings = {p.end_measure for p in phrases if p.voice_id==bass and p.cadence!='continuation'}
            roots = {h.anchor.measure_index: _pc(h.bass_step or h.root_step,
                     h.bass_alter if h.bass_step else h.root_alter) for h in harmonies}
            for h in harmonies:
                if h.bass_step is not None:
                    continue
                n = h.anchor.measure_index
                band = window_for(self.register_plan, bass, n)
                values = [p.midi for p in chords[n] if band['written_min'] <= p.midi <= band['written_max']]
                self.bass_domains[n] = values, band['center_midi'], roots[n], None if n in endings else roots.get(n+1)

    def bind_melody(self, events):
        """Attach whole sounded intervals, including all chord and tie leaves."""
        from score_data_generator.notation.phrase_texture import automatic_sustained_register
        if not automatic_sustained_register(self.controlled):
            return
        lead = next(v for v, role in self.voices.items() if role == 'melody')
        for event in events:
            if event.voice_id == lead and event.notes:
                self.melody_intervals.setdefault(event.measure_index, []).append((
                    event.onset, event.onset + event.duration,
                    min(n.sounding_midi for n in event.notes)))
        if not self.melody_intervals:
            raise ValueError('SUSTAINED_MELODY_BEFORE_ARPEGGIO')

    def entry(self, voice_id):
        if self.controlled is None:
            return Fraction(0)
        from score_data_generator.notation.phrase_variation import planned_cells
        cursor=Fraction(0)
        for durations,rests,_ in planned_cells(self.voices[voice_id],1,self.meter,asdict(self.policy),self.variation,controlled=self.controlled,rows=self.pulses):
            for i,(base,dots,ratio) in enumerate(durations):
                if i not in rests:
                    return cursor
                cursor+=NotatedDuration(base,dots,ratio).effective
        raise ValueError('POLYPHONY_CONTROLLED_ENTRY_ABSENT')

    def fast(self, measure):
        return any(w.start_measure <= measure <= w.end_measure for w in self.windows)

    def cells(self, voice, measure, start, duration, target, state, fallback):
        role = self.voices.get(voice.voice_id)
        if self.varied and role is not None:
            from score_data_generator.notation.phrase_variation import planned_cells, cell_duration
            rows = planned_cells(role, measure, (state.meter_count, state.meter_unit),
                asdict(self.policy), self.variation, target=target, controlled=self.controlled,rows=self.pulses)
            if role == 'arpeggio' and self.arpeggio_domains:
                from score_data_generator.notation.phrase_variation import arpeggio_motion
                path = arpeggio_motion(self.controlled, self.variation, measure, rows,
                                       *self.arpeggio_domains[measure],
                                       melody=self.melody_intervals.get(measure, ()))
                self.arpeggio_path.update({(measure, time): midi for time, midi in path.items()})
            if role == 'bass' and measure in self.bass_domains:
                from score_data_generator.notation.phrase_variation import low_figure
                times, t = [], Fraction()
                for values, rests, _ in rows:
                    for k, atom in enumerate(values):
                        if k not in rests:
                            times.append(t)
                        t += cell_duration(((atom,), (), False))
                path = low_figure(self.controlled, measure, times, *self.bass_domains[measure])
                self.bass_path.update({(measure,t): midi for t,midi in path.items()})
            chosen, cursor = [], Fraction(0)
            for row in rows:
                end = cursor + cell_duration(row)
                if start <= cursor and end <= start + duration:
                    values, rests, beam = row
                    chosen.append(Cell(tuple(NotatedDuration(base, dots, ratio)
                        for base, dots, ratio in values), beam=beam, rest_indices=rests))
                elif cursor < start + duration and end > start:
                    raise ValueError("POLYPHONY_V3_HARMONY_CUTS_PACKET")
                cursor = end
            if sum((d.effective for cell in chosen for d in cell.durations), Fraction(0)) != duration:
                raise ValueError("POLYPHONY_V3_EXACT_SPAN_CLOSURE")
            return tuple(chosen)
        if role is None or target:
            return fallback()
        if role == "arpeggio":
            base = self.policy.fast_base if self.fast(measure) else 8
            # A short, explicit transition occupies one beat, never a whole
            # page of indiscriminate 64ths. All cells precede event identities.
            if self.policy.climax_64 and any(measure == w.end_measure for w in self.windows) and start == 0:
                climax = Fraction(1, 8) if self.meter_aware else Fraction(1, 4)
                prefix = (Cell((NotatedDuration(64),) * int(64 * climax), True),)
                remaining = duration - climax
                return prefix + (self._grouped_run(remaining, base, start + climax, state)
                    if self.meter_aware else self._run(remaining, base))
            return self._grouped_run(duration, base, start, state) if self.meter_aware else self._run(duration, base)
        if role == "melody":
            if self.meter_aware:
                # Three real attacks (and potential partial chord ties), with
                # a dotted beat in compound time and distinct simple-time motion.
                values = ((NotatedDuration(4, 1), NotatedDuration(4), NotatedDuration(8))
                    if state.meter_unit == 8 else (NotatedDuration(4, 1), NotatedDuration(8), NotatedDuration(4)))
                if measure % 2 == 0: values = tuple(reversed(values))
                return tuple(Cell((d,)) for d in values)
            # Different temporal columns from the arpeggio and from the bass.
            values = (NotatedDuration(2), NotatedDuration(4, 1), NotatedDuration(8)) if measure % 2 else (
                NotatedDuration(4, 1), NotatedDuration(8), NotatedDuration(2))
            return tuple(Cell((d,)) for d in values) if duration == 1 else tuple(Cell((d,)) for d in durations_for(duration))
        if role == "inner":
            return tuple(Cell((d,)) for d in durations_for(duration))
        return tuple(Cell((d,)) for d in durations_for(duration))

    @staticmethod
    def _grouped_run(duration, base, start, state):
        result, cursor = [], Fraction(0)
        end = start + duration
        for group in state.beat_groups:
            boundary = cursor + Fraction(group, state.meter_unit)
            span = min(end, boundary) - max(start, cursor)
            if span > 0:
                if (span * base).denominator != 1:
                    raise ValueError("POLYPHONY_BINARY_CELL_BOUNDARY")
                result.append(Cell((NotatedDuration(base),) * int(span * base), True))
            cursor = boundary
        if sum((d.effective for cell in result for d in cell.durations), Fraction(0)) != duration:
            raise ValueError("POLYPHONY_GROUPED_CELL_DURATION")
        return tuple(result)

    @staticmethod
    def _run(duration, base):
        result = []
        while duration:
            span = min(Fraction(1, 4), duration)
            if (span * base).denominator != 1:
                raise ValueError("POLYPHONY_BINARY_CELL_BOUNDARY")
            result.append(Cell((NotatedDuration(base),) * int(span * base), True))
            duration -= span
        return tuple(result)

    def display(self, voice, measure, onset, original):
        if (self.voices.get(voice) == "arpeggio" and self.policy.texture == "cross_staff_run"
                and self.fast(measure) and int(onset * 8) % 2 == 0):
            return self.lower.staff_id
        return original

    def center(self, voice, display):
        role = self.voices.get(voice)
        return {"melody": 79, "bass": 40, "inner": 53}.get(role,
            57 if display == self.lower.staff_id else 67)

    def pitches(self, voice, measure, onset, duration, selected, harmonic, phrase, state):
        role = self.voices.get(voice.voice_id)
        if role == "melody":
            # Motif motion around a stable melodic register; strong cadence
            # remains a root supplied by the ordinary tonal owner below.
            from score_data_generator.notation.register_plan import window_for
            window=window_for(self.register_plan,voice.voice_id,measure)
            center=window['center_midi'] if window is not None else 79
            low=window['written_min'] if window is not None else self.part.declared_range.written_min
            high=window['written_max'] if window is not None else self.part.declared_range.written_max
            cadence = phrase.cadence != "continuation" and measure == phrase.end_measure and onset + duration == (
                self.measure_durations[measure] if self.meter_aware else 1)
            key = (voice.voice_id, measure)
            if self.arpeggio_domains and self.sample_chords and not cadence and key in self.chord_release:
                release, prior = self.chord_release[key]
                if release == onset:
                    from score_data_generator.notation.phrase_variation import held_chord
                    domain = {}
                    for p in harmonic:
                        tone = spelled_scale_pitch(p.diatonic, state.key_fifths, state.key_mode,
                                                   state.minor_policy, ascending=True)
                        if low <= tone.midi <= high:
                            domain[tone.midi] = tone
                    held = self.tie_pitches[key]
                    domain[held.midi] = held
                    direction = phrase.motive_degrees[int(onset * 4) % 4]
                    memory = self.attack_history.get(key, ())
                    shape = held_chord(self.controlled, measure, onset, domain, held.midi, prior,
                                       direction, preceding=memory[:-1])
                    self.attack_history[key] = (*memory[-2:], shape)
                    chord = [domain[midi] for midi in shape]
                    self.previous_melody[voice.voice_id] = chord[-1].diatonic
                    self.chord_release[key] = (onset + duration, shape)
                    return chord
            from score_data_generator.notation.rule_sampling import selected as rule_selected, address
            sampled = rule_selected(self.controlled)
            prior = self.previous_melody.get(voice.voice_id)
            if sampled:
                harmonic = _melodic_domain(harmonic, state, low, high, prior,
                                           self.melody_directions.get(voice.voice_id, True))
                if not harmonic:
                    raise ValueError('POLYPHONY_SPELLED_REGISTER_CAPACITY')
            candidates = sorted(harmonic, key=lambda p: (abs(p.midi - center), p.midi))
            root = candidates[phrase.motive_degrees[int(onset * 4) % 4] % min(3, len(candidates))]
            if sampled:
                legal = sorted(harmonic, key=lambda p: (p.midi, p.diatonic))
                # Keep the declared register and its full legal domain. Price
                # a distant outer line against the moving lane's actual
                # chord members, rather than its nominal staff or clef.
                contact = None
                if self.arpeggio_domains and self.controlled.get('register_style') == 'balanced':
                    domain, _ = self.arpeggio_domains[measure]
                    contact = domain[-1]
                last = prior
                from score_data_generator.notation.selection_law import draw, episode
                memory = self.attack_history.get(key, ())
                if (self.arpeggio_domains and self.controlled['sampling'].get('selection_mode')
                        and self.policy.texture != 'chordal_melody' and not self.policy.partial_ties
                        and not cadence and last is not None and memory and len(legal)>1):
                    # Condition free selection on an actual phrase intention.
                    # A deliberately static line and a moving line remain
                    # distinct. A moving line keeps every feasible direction.
                    episode_law = episode(self.controlled, 'melodic_motion', measure)
                    develop = draw(episode_law, address(self.controlled, 'motive',
                        voice.voice_id, measure, 'progress'), (True, False), weights=(6, 1))
                    if develop:
                        moving = [p for p in legal if p.diatonic != last]
                        candidate = [p for p in moving if not (len(memory) == 3 and
                                     memory[0] == memory[2] and memory[1] == (p.midi,))]
                        legal = candidate or moving or legal
                def line_cost(p):
                    cost = abs(p.midi-root.midi) + abs(p.midi-center)
                    if len(memory) == 3 and memory[0] == memory[2] != memory[1] == (p.midi,):
                        cost += 24
                    if contact is not None:
                        cost += 3*max(0, p.midi-contact-9)
                        cost += 9*int(last == p.diatonic)
                    return cost
                root = draw(episode(self.controlled, 'melodic_motion', measure),
                    address(self.controlled, 'pitch', voice.voice_id, measure,
                    onset.numerator, onset.denominator), legal,
                    costs=[line_cost(p) for p in legal])
            cadence_pitch = min((replace(selected[0], octave=octave) for octave in range(1, 8)
                if low <= replace(selected[0], octave=octave).midi
                    <= high), key=lambda p: abs(p.midi - center)) if cadence else None
            selected = [cadence_pitch or root]
            chordal = self.policy.texture == "chordal_melody" or self.policy.partial_ties
            if chordal:
                pool = sorted((p for p in harmonic if (low <= p.midi <= high if window is not None else 65 <= p.midi <= 88)), key=lambda p: (abs(p.midi - root.midi), p.midi))
                selected = sorted(pool[:self.policy.chord_size], key=lambda p: p.midi)
                if len(selected) != self.policy.chord_size:
                    raise ValueError("POLYPHONY_CHORD_REGISTER_CAPACITY")
            # The harmonic owner proposes chord/register candidates; melody
            # spelling follows the common active scale and actual contour.
            # Resolve every leaf before IDs and any retained partial tie.
            spelled = []
            for pitch in selected:
                if prior is not None and pitch.diatonic != prior:
                    self.melody_directions[voice.voice_id] = pitch.diatonic > prior
                spelled.append(spelled_scale_pitch(pitch.diatonic, state.key_fifths,
                    state.key_mode, state.minor_policy,
                    ascending=self.melody_directions.get(voice.voice_id, True)))
            selected = spelled
            if self.policy.partial_ties:
                # The first chord leaf persists, while other leaves articulate.
                # Choose it before the next event/leaf IDs exist.
                if onset and key in self.tie_pitches:
                    retained = self.tie_pitches[key]
                    selected = [retained, *(p for p in selected if p != retained)][:self.policy.chord_size]
                    selected.sort(key=lambda p: p.midi)
                else:
                    self.tie_pitches[key] = selected[0]
            if cadence_pitch is not None and not any(p.midi % 12 == cadence_pitch.midi % 12 for p in selected):
                root_pitch = cadence_pitch
                retained = self.tie_pitches.get((voice.voice_id, measure))
                replace_index = next(i for i in reversed(range(len(selected))) if selected[i] != retained)
                selected[replace_index] = root_pitch
                selected.sort(key=lambda p: p.midi)
            self.previous_melody[voice.voice_id] = selected[-1].diatonic
            if self.arpeggio_domains:
                self.attack_history[key] = (*self.attack_history.get(key, ())[-2:],
                                            tuple(p.midi for p in selected))
            if self.arpeggio_domains and self.sample_chords:
                self.chord_release[key] = (onset + duration, tuple(p.midi for p in selected))
        return selected

    def relations(self, identity, events):
        rows = []
        for window in self.windows:
            melody = next(v for v, role in self.voices.items() if role == "melody")
            local = [e for e in events if e.voice_id == melody and window.start_measure <= e.measure_index <= window.end_measure and e.notes]
            first, last = local[0], local[-1]
            rows.append(Relation(f"slur_{identity}_polyphony_{window.start_measure:03d}", "slur",
                (first.event_id, last.event_id), (first.notes[-1].note_id, last.notes[-1].note_id),
                first.semantic_staff_id, melody, "above"))
        if self.policy.partial_ties:
            for voice, role in self.voices.items():
                if role != "melody":
                    continue
                local = sorted((e for e in events if e.voice_id == voice and e.notes), key=lambda e: (e.measure_index, e.onset))
                for first, last in zip(local, local[1:]):
                    if first.measure_index != last.measure_index or first.onset + first.duration != last.onset:
                        continue
                    leaf = self.tie_pitches.get((voice, first.measure_index))
                    if first.kind != "chord" or last.kind != "chord" or not all(
                            any(n.written_pitch == leaf for n in e.notes) for e in (first, last)):
                        continue
                    a = next(n for n in first.notes if n.written_pitch == leaf)
                    b = next(n for n in last.notes if n.written_pitch == leaf)
                    rows.append(Relation(f"tie_{identity}_partial_{last.event_id}", "tie", (first.event_id, last.event_id),
                        (a.note_id, b.note_id), first.semantic_staff_id, voice))
        return tuple(rows)


def add_meter_graces(score):
    """V2 phrase entry: one bounded, nonmetrical group on the real melody."""
    plan=score.musical.polyphony
    if plan is None or plan.policy.policy_id not in {METER_POLYPHONY_POLICY, PHRASE_POLYPHONY_POLICY}:
        return score
    from score_data_generator.core.notation import active_state,notation_context
    from score_data_generator.core.notation_features import GraceGroup,GraceNote
    melody=next(row.voice_id for row in plan.voice_roles if row.role=="melody")
    graces=[]
    measures = ([plan.phrase_variation.grace_measure] if plan.phrase_variation.grace_measure is not None else []) if (
        plan.policy.policy_id == PHRASE_POLYPHONY_POLICY) else [w.start_measure for w in plan.windows]
    explicit = getattr(score.musical.notation, "grace_selection", None)
    if explicit is not None:
        explicit.validate()
        if plan.policy.policy_id != PHRASE_POLYPHONY_POLICY or measures:
            raise ValueError("PHRASE_GRACE_DUAL_AUTHORITY")
        measures = [explicit.measure_index]
    for measure in measures:
        anchor=next((e for e in score.events if e.voice_id==melody
            and e.measure_index==measure and e.onset==0 and e.notes), None)
        if anchor is None:
            raise ValueError("PHRASE_GRACE_PITCHED_ONSET_ZERO_REQUIRED")
        if explicit is not None:
            incoming = {r.note_ids[-1] for r in score.relations if r.kind == "tie"}
            if anchor.notes[0].note_id in incoming or anchor.display_staff_id != anchor.semantic_staff_id:
                raise ValueError("PHRASE_GRACE_FRESH_HOME_STAFF_ANCHOR_REQUIRED")
        state=active_state(score,anchor.display_staff_id,anchor.measure_index,anchor.onset)
        pitch=anchor.notes[0].written_pitch
        approach=spelled_scale_pitch(pitch.diatonic-1,state.key_fifths,state.key_mode,state.minor_policy,ascending=True)
        context=notation_context(score,anchor)
        offset=context["transposition_semitones"]+12*context["ottava_octaves"]
        prefix=f"grace_{score.score_id}_polyphony_{measure:03d}"
        notes=tuple(GraceNote(f"{prefix}_{i}",p,p.midi+offset,NotatedDuration(16)) for i,p in enumerate((approach,pitch),1))
        graces.append(GraceGroup(prefix,anchor.event_id,notes,slashed=True))
    return replace(score,notation=replace(score.notation,graces=tuple(graces)))
