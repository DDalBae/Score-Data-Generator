"""Key-aware finite pitch choices and genuinely different minor policies."""
from __future__ import annotations
from score_data_generator.core.notation import signature_alter
from score_data_generator.core.music_types import WrittenPitch


def tonic_step(fifths: int, mode: str) -> int:
    return (4 * fifths + (5 if mode == "minor" else 0)) % 7


def spelled_scale_pitch(diatonic: int, fifths: int, mode: str, minor_policy: str,
                        *, ascending: bool) -> WrittenPitch:
    step = "cdefgab"[diatonic % 7]
    degree = (diatonic - tonic_step(fifths, mode)) % 7
    alter = signature_alter(step, fifths)
    if mode == "minor" and (minor_policy == "harmonic" and degree == 6
        or minor_policy == "melodic" and ascending and degree in {5, 6}):
        alter += 1
    return WrittenPitch(step, diatonic // 7, alter)


def pitch_pool(state, register: dict, *, ascending: bool) -> tuple[WrittenPitch, ...]:
    pitches = tuple(spelled_scale_pitch(index, state.key_fifths, state.key_mode,
        state.minor_policy, ascending=ascending) for index in range(7, 64))
    pitches = tuple(p for p in pitches if register["written_min"] <= p.midi <= register["written_max"])
    if not pitches:
        raise ValueError("UNSATISFIED_TARGET:EMPTY_TONAL_REGISTER")
    return pitches


def phrase_pitch(state, register, ordinal, phrase_length, progression, *, ascending=True, strong=False):
    pool = pitch_pool(state, register, ascending=False)
    if len(pool) == 1:
        return pool[0]
    period = 2 * (len(pool) - 1)
    phase = ordinal % period
    index = phase if phase < len(pool) else period - phase
    if not ascending:
        index = len(pool) - 1 - index
    target = pool[index]
    travelling_up = (phase < len(pool)) == ascending
    if state.key_mode == "minor" and state.minor_policy == "melodic":
        pool = pitch_pool(state, register, ascending=travelling_up)
        target = min(pool, key=lambda p: (abs(p.diatonic - target.diatonic), p.diatonic))
    if strong and register["ledger_direction"] == "none":
        root = (tonic_step(state.key_fifths, state.key_mode) + progression[(ordinal // max(1, phrase_length)) % len(progression)]) % 7
        candidates = [p for p in pool if (p.diatonic - root) % 7 in {0, 2, 4}]
        if candidates:
            target = min(candidates, key=lambda p: (abs(p.diatonic - target.diatonic), p.diatonic))
    return target


def voiced_chord(root, state, register, size: int, *, ascending=True):
    pool = pitch_pool(state, register, ascending=ascending)
    # Prefer root/third/fifth/seventh, then bounded diatonic extensions. A
    # requested five-tone melody chord need not span an impossible tenth.
    selected = sorted(pool, key=lambda p: ((p.diatonic - root.diatonic) % 7 not in {0, 2, 4, 6},
        abs(p.diatonic - root.diatonic), p.diatonic))[:size]
    if len(selected) != size:
        raise ValueError("UNSATISFIED_TARGET:CHORD_REGISTER_TOO_NARROW")
    return tuple(sorted(selected, key=lambda p: p.diatonic))
