"""Bar-anchored piano accompaniment chosen before source events exist."""
from score_data_generator.notation.variation_context import form_graph
from dataclasses import replace
from fractions import Fraction

from score_data_generator.core.accompaniment_patterns import (
    AccompanimentPolicy, AccompanimentPlan, AccompanimentPhrase, AccompanimentIntervalPattern)
from score_data_generator.core.polyphony import PolyphonyVoice
from score_data_generator.core.music_types import NotatedDuration
from score_data_generator.notation.accompaniment_patterns import (METERED_POLICY, GROUPED_POLICY, GROUPED_POLICIES,
    pattern_for_measure, grouped_cells)
from .general_grammar import Cell
from score_data_generator.core.music_types import binary_durations as durations_for


class PianoAccompanimentAllocation:
    """Separate rhythm plan; no sustained fast-window evidence is synthesized."""
    def __init__(self, intent, parts, staves, voices, measures):
        row = intent['polyphony']
        self.policy = AccompanimentPolicy(**{**row, 'patterns': tuple(row['patterns'])})
        self.planned_textures = self.policy.policy_id in {'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'}
        self.grouped = self.policy.policy_id in GROUPED_POLICIES
        self.meter_aware = self.policy.policy_id in (METERED_POLICY, *GROUPED_POLICIES)
        if self.grouped:
            self.initial_meter = (intent["meter_count"], intent["meter_unit"])
            self.initial_groups = tuple(intent["grammar"]["beat_groups"])
        self.measure_durations = {m.number: m.duration for m in measures}
        from score_data_generator.notation.metric_rhythm import pickup_selected, metric_context_from_grammar
        self.pickup = pickup_selected(intent)
        self.metric_phases = ({row.measure_index: row.metric_phase for row in metric_context_from_grammar(
            intent['grammar'], self.initial_meter, self.initial_groups, len(measures))} if self.pickup else {})
        self.controlled = None
        if form_graph(intent.get('score_variation')):
            from score_data_generator.notation.score_variation import plan
            self.controlled = plan(intent['score_variation'], 'grouped', len(measures),
                (intent['meter_count'], intent['meter_unit']), [(v.voice_id, v.role) for v in voices],
                pickup=self.pickup, music_context=intent)
        self.harmony_policy = intent['harmony']
        from score_data_generator.notation.accompaniment_patterns import local_texture_selected
        self.local_textures = self.planned_textures and local_texture_selected(self.controlled)
        self.interval_patterns = {}
        self.phrase_measures = intent['grammar']['continuity']['phrase_measures']
        self.part = next(p for p in parts if p.instrument_id == 'piano')
        self.upper, self.lower = sorted(staves, key=lambda s: s.number)
        self.voices = {v.voice_id: {'broken_chord': 'accompaniment'}.get(v.role, v.role) for v in voices}
        self.accompaniment_voice = next(v for v, role in self.voices.items() if role == 'accompaniment')
        self.accompaniment_staff = next(v.semantic_staff_id for v in voices
            if v.voice_id == self.accompaniment_voice)
        self.plan = AccompanimentPlan(self.policy, self.part.part_id,
            tuple(PolyphonyVoice(v, role) for v, role in self.voices.items()),
            tuple(AccompanimentPhrase(start, min(start + self.phrase_measures - 1, len(measures)),
                self.pattern(start), ()) for start in range(1, len(measures) + 1, self.phrase_measures)),
            interval_patterns=() if self.local_textures else None)

    def pattern(self, measure):
        return pattern_for_measure(self.policy.patterns, self.phrase_measures, measure, policy_id=self.policy.policy_id)

    def pattern_for_voice(self, voice_id, measure):
        return self.pattern(measure) if voice_id == self.accompaniment_voice else None

    def pattern_at(self, measure, onset):
        from score_data_generator.notation.accompaniment_patterns import interval_pattern_at
        return interval_pattern_at(self.pattern(measure), self.interval_patterns.values(), measure, onset)

    def entry(self, voice_id):
        from score_data_generator.notation.functional_dialogue import binding
        owned = binding(self.controlled, voice_id, 1)
        if owned is not None and voice_id == owned['responder']:
            return (Fraction(0) if owned['mode'] == 'ostinato' or owned['responder_role'] == 'bass'
                    else Fraction(*owned['response_onset']))
        if self.pickup and self.pattern_for_voice(voice_id, 1) == 'offbeat_chords':
            cells = grouped_cells(self.initial_meter, self.initial_groups, role='accompaniment',
                measure=1, start=Fraction(0), duration=self.measure_durations[1], pattern='offbeat_chords',
                texture_selected=self.planned_textures, pickup_phase=self.metric_phases[1])
            cursor = Fraction(0)
            for cell in cells:
                for index, (base, dots) in enumerate(cell.durations):
                    if index not in cell.rest_indices:
                        return cursor
                    cursor += NotatedDuration(base, dots).effective
            raise ValueError('GROUPED_ACCOMPANIMENT_PICKUP_ENTRY')
        if self.grouped and self.pattern_for_voice(voice_id, 1) == 'offbeat_chords':
            return Fraction(1, 4) if Fraction(self.initial_groups[0], self.initial_meter[1]) == Fraction(1, 2) else Fraction(1, 8)
        return Fraction(1, 8) if self.pattern_for_voice(voice_id, 1) == 'offbeat_chords' else Fraction(0)

    def cells(self, voice, measure, start, duration, target, state, fallback, *, virtual=False):
        if self.grouped:
            if target:
                raise ValueError("GROUPED_ACCOMPANIMENT_RHYTHM_TARGET_SCOPE")
            role = self.voices[voice.voice_id]
            if role == 'support':
                from score_data_generator.notation.phrase_texture import PIANO_POLICY, inner_cells
                if self.policy.policy_id != PIANO_POLICY:
                    raise ValueError('PHRASE_INNER_TEXTURE_SCOPE')
                return tuple(Cell((NotatedDuration(b,d),),rest_indices=(0,) if rest else ())
                    for b,d,rest in inner_cells(self.controlled,voice.voice_id,measure,duration,start=start))
            if role == "bass":
                from score_data_generator.notation.developed_bass import selected, rhythm
                if selected(self.controlled):
                    fixed = any('octave' in (r['bass'] or {}) for r in self.harmony_policy.get('events', [])
                        if r['measure_index'] == measure and Fraction(*r['onset']) == start)
                    return tuple(Cell((NotatedDuration(b, d),),rest_indices=(0,) if rest else ()) for b, d, rest in
                        rhythm(self.controlled, voice.voice_id, measure, duration, fixed=fixed, onset=start))
                return tuple(Cell((d,)) for d in durations_for(duration))
            if role == 'accompaniment' and self.local_textures:
                from score_data_generator.notation.accompaniment_patterns import interval_texture_choice
                covered = any(row['measure_index'] == measure and row['onset'] <= start
                    and start+duration <= row['onset']+row['duration'] for row in self.interval_patterns.values())
                if not covered:
                    row = interval_texture_choice(self.controlled, (state.meter_count,state.meter_unit),
                        state.beat_groups, measure, start, duration, self.pattern(measure))
                    self.interval_patterns[measure,start] = row
            if role == 'accompaniment' and self.pattern_at(measure, start) == 'motivic_chords':
                from score_data_generator.notation.functional_dialogue import binding, voice_durations
                owned = binding(self.controlled, voice.voice_id, measure)
                return tuple(Cell((NotatedDuration(*d),), rest_indices=(0,) if rest else ())
                    for d, rest in voice_durations(owned, voice.voice_id, duration))
            from score_data_generator.notation.phrase_figures import figure
            carry = (figure(self.controlled, voice.voice_id, measure, start, duration,
                            self.pattern_at(measure,start), state.beat_groups, virtual=virtual)
                     if role=='accompaniment' and self.local_textures else None)
            specs = carry or grouped_cells((state.meter_count, state.meter_unit), state.beat_groups,
                role=role, measure=measure, start=start, duration=duration,
                pattern=self.pattern_at(measure,start) if role == "accompaniment" else None,
                texture_selected=self.planned_textures, virtual=virtual,
                **({'pickup_phase': self.metric_phases[measure]} if self.metric_phases.get(measure) else {}))
            return tuple(Cell(tuple(NotatedDuration(base, dots) for base, dots in row.durations),
                row.beam, rest_indices=row.rest_indices) for row in specs)
        if voice.voice_id != self.accompaniment_voice:
            if target:
                return fallback()
            if self.voices[voice.voice_id] == 'melody' and duration == 1:
                values = ((NotatedDuration(2), NotatedDuration(4, 1), NotatedDuration(8))
                    if measure % 2 else (NotatedDuration(4, 1), NotatedDuration(8), NotatedDuration(2)))
                return tuple(Cell((d,)) for d in values)
            if (self.meter_aware and self.voices[voice.voice_id] == 'melody'
                    and start == 0 and duration == Fraction(3, 4)):
                values = ((NotatedDuration(4), NotatedDuration(4, 1), NotatedDuration(8))
                    if measure % 2 else (NotatedDuration(4, 1), NotatedDuration(8), NotatedDuration(4)))
                return tuple(Cell((d,)) for d in values)
            return tuple(Cell((d,)) for d in durations_for(duration))
        if target or (start * 8).denominator != 1 or (duration * 8).denominator != 1:
            raise ValueError('ACCOMPANIMENT_EIGHTH_GRID_BOUNDARY')
        if self.meter_aware and ((start * 4).denominator != 1 or (duration * 4).denominator != 1):
            raise ValueError('METERED_ACCOMPANIMENT_QUARTER_GRID_BOUNDARY')
        pattern = self.pattern(measure)
        slot, end = int(start * 8), int((start + duration) * 8)
        slots = self.measure_durations[measure] * 8 if self.meter_aware else Fraction(8)
        if slots.denominator != 1 or not 0 <= slot < end <= slots:
            raise ValueError('ACCOMPANIMENT_BAR_GRID')
        result = []
        while slot < end:
            if pattern == 'broken_eighths':
                # A harmonic boundary may divide a beat; singleton notes stay
                # unbeamed, and a span never restarts the absolute bar phase.
                count = min(2 - slot % 2, end - slot)
                result.append(Cell((NotatedDuration(8),) * count, count == 2))
                slot += count
            else:
                result.append(Cell((NotatedDuration(8),), rest_indices=(0,) if slot % 2 == 0 else ()))
                slot += 1
        return tuple(result)

    @staticmethod
    def display(voice, measure, onset, original):
        return original

    def center(self, voice, display):
        return {'melody': 79, 'bass': 40, 'accompaniment': 67, 'support':54}[self.voices[voice]]

    @staticmethod
    def relations(identity, events):
        return ()

    def bind(self, events, *, harmonies=(), states=()):
        if self.local_textures:
            # Cross-check the pre-event choices against the actual harmonic
            # and metric schedule before binding the emitted events.
            from score_data_generator.notation.accompaniment_patterns import interval_texture_choice
            if not harmonies or not states:
                raise ValueError('LOCAL_TEXTURE_INTERVAL_BINDING_CONTEXT')
            intervals = {}
            for harmony in sorted(harmonies, key=lambda h: (h.anchor.measure_index, h.anchor.onset)):
                measure, start = harmony.anchor.measure_index, harmony.anchor.onset
                state = max((s for s in states if s.staff_id == self.accompaniment_staff
                    and (s.measure_index,s.onset) <= (measure,start)),
                    key=lambda s: (s.measure_index,s.onset))
                intervals[measure,start] = interval_texture_choice(self.controlled,
                    (state.meter_count,state.meter_unit),state.beat_groups,
                    measure,start,harmony.duration,self.pattern(measure))
            if self.interval_patterns and self.interval_patterns != intervals:
                raise ValueError('LOCAL_TEXTURE_INTERVAL_BINDING')
            self.interval_patterns = intervals
        return replace(self.plan, phrases=tuple(replace(phrase, event_ids=tuple(e.event_id
            for e in sorted(events, key=lambda e: (e.measure_index, e.onset))
            if e.voice_id == self.accompaniment_voice and phrase.start_measure <= e.measure_index <= phrase.end_measure))
            for phrase in self.plan.phrases), interval_patterns=tuple(AccompanimentIntervalPattern(**row)
                for _,row in sorted(self.interval_patterns.items())) if self.local_textures else None)
