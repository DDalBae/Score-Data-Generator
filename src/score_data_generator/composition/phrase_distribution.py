"""Realize wind motive choices using the shared pitch and relation owners."""
from fractions import Fraction
from score_data_generator.core.music_types import Relation
from score_data_generator.notation.phrase_distribution import melody_choice


class WindMotion:
    def __init__(self, seed, selection, harmonies=()):
        self.seed, self.selection, self.harmonies = seed, selection, harmonies
        self.history = {}

    def active(self, voice):
        return self.selection is not None and voice.role in {'melody', 'support'}

    def choose(self, voice, part, state, harmony, cadence_harmony, phrase,
               measure, onset, duration, ordinal, measure_duration):
        from .planned_grammar import _chord_pitches, _pc
        from .tonality import pitch_pool
        bounds = part.declared_range
        cadence = (voice.role == 'melody' and phrase.cadence != 'continuation'
            and measure == phrase.end_measure and onset + duration == measure_duration)
        active_harmony = cadence_harmony if cadence else harmony
        harmonic = _chord_pitches(part, active_harmony)
        candidates = (pitch_pool(state, {'written_min': bounds.written_min,
            'written_max': bounds.written_max}, ascending=False) if voice.role == 'melody' else harmonic)
        candidates = [p for p in candidates if bounds.sounding_min <= p.midi + part.transposition_semitones <= bounds.sounding_max]
        if cadence:
            root = _pc(active_harmony.root_step, active_harmony.root_alter)
            candidates = [p for p in candidates if (p.midi + part.transposition_semitones) % 12 == root]
        if voice.role == 'support' and measure == 6 and onset + duration == measure_duration:
            following = next(h for h in self.harmonies if h.anchor.measure_index == 7 and not h.anchor.onset)
            common = set(_chord_pitches(part, following))
            candidates = [p for p in candidates if p in common]
        history = self.history.get(voice.voice_id, ())
        previous = history[-1] if history else ()
        motion = previous[0] - history[-2][0] if len(history) > 1 else 0
        chosen = melody_choice(self.seed, self.selection, part.part_id, voice.voice_id,
            phrase.start_measure, ordinal, (bounds.written_min + bounds.written_max) // 2,
            [(p.midi, p.diatonic, p.alter) for p in candidates], previous, motion,
            {p.midi % 12 for p in harmonic}, onset.denominator <= 4, history)
        return next(p for p in candidates if (p.midi, p.diatonic, p.alter) == chosen)

    def observe(self, voice, selected):
        if self.active(voice):
            self.history.setdefault(voice.voice_id, []).append(tuple(p.midi for p in selected))


def phrase_slurs(identity, events, voices):
    result = []
    for voice in voices:
        if voice.role not in {'melody', 'support'}:
            continue
        members = sorted((e for e in events if e.voice_id == voice.voice_id
            and e.measure_index == 5 and e.notes), key=lambda e: e.onset)
        if len(members) < 2:
            raise ValueError('PHRASE_DISTRIBUTION_SLUR_ATTACK_CAPACITY')
        first, last = members[0], members[-1]
        result.append(Relation(f'slur_{identity}_distribution_{voice.voice_id}', 'slur',
            (first.event_id, last.event_id), (first.notes[0].note_id, last.notes[0].note_id),
            first.semantic_staff_id, voice.voice_id, 'above'))
    return tuple(result)
