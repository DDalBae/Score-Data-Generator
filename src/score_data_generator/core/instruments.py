"""Conservative bounded instrument profiles, middle C = C4 (MIDI 60).

The flute profile intentionally uses a C foot and stops below extended tones.
Ranges are profile choices within the cited instrument descriptions, not a
claim that every performer or sampled library supports an identical compass.
"""
from score_data_generator.notation.instrument_profiles import (
    INSTRUMENT_RANGES, INSTRUMENT_TRANSPOSITIONS, RANGE_SOURCES)


def validate_instrument_pitch(instrument_id, written, sounding):
    if instrument_id not in INSTRUMENT_RANGES:
        raise ValueError("UNSUPPORTED_INSTRUMENT_REGISTER")
    wlow, whigh, slow, shigh = INSTRUMENT_RANGES[instrument_id]
    if not wlow <= written <= whigh or not slow <= sounding <= shigh:
        raise ValueError("INSTRUMENT_REGISTER_EXCEEDED:" + instrument_id)


def validate_instrument_transposition(part):
    declared = (part.transposition_semitones, part.transposition_diatonic)
    if INSTRUMENT_TRANSPOSITIONS.get(part.instrument_id) != declared:
        raise ValueError("INSTRUMENT_TRANSPOSITION_MISMATCH:" + part.instrument_id)
