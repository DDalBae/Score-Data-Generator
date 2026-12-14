"""Precomposed phrase sketches for opt-in, automatically sized general scores."""
from dataclasses import dataclass
import hashlib
import random

from .tonality import pitch_pool, tonic_step


@dataclass(frozen=True, slots=True)
class PhraseSketch:
    start: int
    end: int
    motive: tuple[int, ...]
    harmony_degrees: tuple[int, ...]
    cadence_degree: int


def phrase_sketches(seed, measure_count):
    """Plan shared harmony, transformed motives and final tonic before events."""
    rng = random.Random(int.from_bytes(hashlib.sha256(f"{seed}:printable-phrases-v1".encode()).digest()[:8], "big"))
    motive = rng.choice(((0, 1, 2, 0), (0, 2, 1, -1), (0, -1, 1, 2), (0, 2, 3, 1)))
    sketches = []
    for start in range(1, measure_count + 1, 4):
        end = min(start + 3, measure_count)
        transform = rng.randrange(3) if start > 1 else 0
        local = tuple(reversed(motive)) if transform == 1 else tuple(-n for n in motive) if transform == 2 else motive
        degree = 0 if end == measure_count else 4
        progression = rng.choice(((0, 3, 1, degree), (0, 5, 4, degree), (0, 2, 4, degree)))
        sketches.append(PhraseSketch(start, end, local, progression[:end - start + 1], degree))
    return tuple(sketches)


def sketch_pitch(sketch, measure_number, ordinal, state, register, *, cadence=False, strong=False):
    pool = pitch_pool(state, register, ascending=True)
    tonic = tonic_step(state.key_fifths, state.key_mode)
    degree = sketch.cadence_degree if cadence else sketch.harmony_degrees[measure_number - sketch.start]
    roots = [p for p in pool if (p.diatonic - tonic) % 7 == degree]
    pivot = min(roots or pool, key=lambda p: (abs(p.midi - (register["written_min"] + register["written_max"]) / 2), p.midi))
    if cadence:
        return pivot
    target = pivot.diatonic + sketch.motive[ordinal % len(sketch.motive)]
    candidates = [p for p in pool if (p.diatonic - tonic - degree) % 7 in {0, 2, 4}] if strong else pool
    return min(candidates or pool, key=lambda p: (abs(p.diatonic - target), p.diatonic))


def variation_phrases(source_seed, selection, voices, motive, *, controlled=None):
    """Bind a selected form to the existing typed motive/phrase representation."""
    from score_data_generator.core.grammar import GrammarPhrase
    from score_data_generator.notation.phrase_variation import resolve
    realized = resolve(source_seed, selection, controlled=controlled)
    rows = []
    for voice in voices:
        for section in realized["sections"]:
            transform = section["transform"]
            local = (tuple(-n for n in motive) if transform == "inversion" else
                tuple(reversed(motive)) if transform == "retrograde" else
                tuple(n + 1 for n in motive) if transform == "sequence" else tuple(motive))
            rows.append(GrammarPhrase(voice.voice_id, section["start_measure"], section["end_measure"],
                transform, "tonic" if section["end_measure"] == 8 else "dominant", local))
    return tuple(rows)
