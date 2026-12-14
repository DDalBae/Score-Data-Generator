"""Opt-in declarative synthetic ensembles; historical instrument tables stay intact.

Chromatic and diatonic offsets map written to sounding pitch. Octave is
explicit in the request, and is combined exactly once at the Score boundary.
"""
from dataclasses import dataclass, field
import re

from score_data_generator.notation.instrument_registry import POLICY, POLICY_V2, INSTRUMENTS, PRESETS, valid_role
from score_data_generator.notation.register_plan import INSTRUMENTATION as REGISTER_POLICY, bounds as register_bounds
STRING_VOICES_POLICY = 'declarative-string-voices-v1'


@dataclass(frozen=True, slots=True)
class InstrumentPart:
    part_id: str
    instrument_id: str
    role: str
    written_range: tuple[int, int] | None
    sounding_range: tuple[int, int] | None
    chromatic_transposition: int
    diatonic_transposition: int
    octave_transposition: int
    staff_type: str
    line_count: int
    voice_count: int
    section: str


@dataclass(frozen=True, slots=True)
class Instrumentation:
    policy_id: str
    preset: str
    parts: tuple[InstrumentPart, ...]
    range_profile: str | None = field(default=None, metadata={'omit_none': True})


def normalize_instrumentation(value):
    from score_data_generator.notation.instrumentation import normalize_declaration
    return normalize_declaration(value)


def typed_instrumentation(value):
    from .wire import _wire_value
    return _wire_value(Instrumentation, normalize_instrumentation(value), "instrumentation")


def written_key_fifths(concert, part):
    # Circle-of-fifths displacement corresponding to the *spelled* interval.
    return concert - (7 * part.transposition_semitones - 12 * part.transposition_diatonic)


def validate_instrumentation(score):
    spec = score.musical.instrumentation
    from .wire import json_value
    if json_value(spec) != normalize_instrumentation(json_value(spec)):
        raise ValueError("INSTRUMENTATION_NONCANONICAL")
    declared = {p.part_id: p for p in spec.parts}
    if not set(p.part_id for p in score.parts) <= set(declared) or score.view_projection is None and len(score.parts) != len(declared):
        raise ValueError("INSTRUMENTATION_SCORE_MEMBERSHIP")
    for part in score.parts:
        row = declared[part.part_id]
        bounds = part.declared_range
        if (part.instrument_id != row.instrument_id or part.family != row.section or part.role != row.role
                or part.transposition_semitones != row.chromatic_transposition + 12 * row.octave_transposition
                or part.transposition_diatonic != row.diatonic_transposition + 7 * row.octave_transposition
                or ((bounds.written_min, bounds.written_max) if bounds else None) != row.written_range
                or ((bounds.sounding_min, bounds.sounding_max) if bounds else None) != row.sounding_range):
            raise ValueError("INSTRUMENTATION_SCORE_PART_BINDING")
        owned = [s for s in score.staves if s.part_id == part.part_id]
        count = 2 if row.instrument_id == 'piano' else 1
        if score.ensemble_context is not None:
            player = next(p for p in score.ensemble_context.selection.players if p.part_id == part.part_id)
            count = len(player.subgroups) or 1
        if (len(owned) != count
                or any(len([v for v in score.voices if v.semantic_staff_id == s.staff_id]) != row.voice_count for s in owned)):
            raise ValueError("INSTRUMENTATION_SCORE_STAFF_VOICE_BINDING")
