"""Reserve actual piano cells and constrain pitches before event creation.

The planned harmony and A1 rhythm owners supply immutable intervals/cells.
This owner allocates degree obligations to those attacks and records the actual
selected leaves; it never changes a rhythm cell or a completed note/event.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from score_data_generator.notation.planned_extensions import (
    MAX_ENUMERATED_CANDIDATES, MAX_LEGAL_POOL, MAX_REQUIRED_DEGREES,
    REQUIRED_DEGREES,
    ALGORITHM, GROUPED_ALGORITHM,
)
from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY, recipe_tones


@dataclass(frozen=True, slots=True)
class ExtensionCellConstraint:
    harmony_id: str
    voice_id: str
    measure_index: int
    cell_onset: Fraction
    cell_index: int
    event_onset: Fraction
    degree: int


def _failure(reason, harmony, voice, degrees):
    return ValueError(f"{reason}:harmony={harmony.harmony_id}:voice={voice.voice_id}:"
                      f"measure={harmony.anchor.measure_index}:degrees={','.join(map(str, degrees))}")


def reserve_interval(harmony, voice, cells, *, start, cell_index, pattern,
                     algorithm=ALGORITHM, meter=None, groups=None):
    """Choose the first eligible actual attacks of one harmonic interval."""
    if (harmony.semantic_policy != EXTENSIONS_POLICY or harmony.harmony_kind != "chord"
            or voice.role != "broken_chord" or pattern not in {"broken_eighths", "offbeat_chords"}
            or start != harmony.anchor.onset or type(cell_index) is not int or cell_index < 0):
        raise _failure("PLANNED_EXTENSION_INTERVAL_CONTEXT", harmony, voice, ())
    recipe = {"kind": harmony.harmony_kind, "quality": harmony.quality,
              "degrees": [{"operation": d.operation, "degree": d.degree, "alteration": d.alteration}
                          for d in harmony.degrees]}
    degrees = tuple(degree for degree, _ in recipe_tones(recipe, policy_id=EXTENSIONS_POLICY)
                    if degree in REQUIRED_DEGREES)
    if len(degrees) > MAX_REQUIRED_DEGREES:
        raise _failure("PLANNED_EXTENSION_DEGREE_CAPACITY", harmony, voice, degrees)
    if algorithm not in {ALGORITHM, GROUPED_ALGORITHM}:
        raise _failure("PLANNED_EXTENSION_ALGORITHM", harmony, voice, degrees)
    grouped = algorithm == GROUPED_ALGORITHM
    if grouped:
        from score_data_generator.notation.accompaniment_patterns import grouped_cells
        expected = grouped_cells(meter, groups, role="accompaniment",
            measure=harmony.anchor.measure_index, start=start, duration=harmony.duration, pattern=pattern)
        actual = tuple((tuple((n.base, n.dots) for n in cell.durations), cell.beam, cell.rest_indices)
                       for cell in cells)
        if actual != tuple((c.durations, c.beam, c.rest_indices) for c in expected):
            raise _failure("PLANNED_EXTENSION_GROUPED_CELL_RHYTHM", harmony, voice, degrees)
    cursor, attacks = start, []
    end = harmony.anchor.onset + harmony.duration
    for index, cell in enumerate(cells, cell_index + 1):
        cell_onset = cursor
        for leaf, notated in enumerate(cell.durations):
            if ((not grouped and (notated.base != 8 or notated.dots)) or notated.tuplet_ratio is not None
                    or not start <= cursor < cursor + notated.effective <= end):
                raise _failure("PLANNED_EXTENSION_ACTUAL_CELL_BOUNDARY", harmony, voice, degrees)
            rest = leaf in cell.rest_indices
            expected_rest = (leaf in expected[index - cell_index - 1].rest_indices if grouped
                             else pattern == "offbeat_chords" and int(cursor * 8) % 2 == 0)
            if rest != expected_rest or (cursor * 8).denominator != 1:
                raise _failure("PLANNED_EXTENSION_ACTUAL_CELL_RHYTHM", harmony, voice, degrees)
            if not rest:
                attacks.append((cell_onset, index, cursor))
            cursor += notated.effective
    if cursor != end:
        raise _failure("PLANNED_EXTENSION_INTERVAL_CLOSURE", harmony, voice, degrees)
    needed = len(degrees) if pattern == "broken_eighths" else int(bool(degrees))
    if len(attacks) < needed:
        raise _failure("PLANNED_EXTENSION_ATTACK_CAPACITY", harmony, voice, degrees)
    rows = []
    for ordinal, degree in enumerate(degrees):
        cell_onset, index, onset = attacks[ordinal if pattern == "broken_eighths" else 0]
        rows.append(ExtensionCellConstraint(harmony.harmony_id, voice.voice_id,
            harmony.anchor.measure_index, cell_onset, index, onset, degree))
    return tuple(rows)


def degree_pools(part, state, harmony, degrees, lower, upper):
    """Exact compound spellings, clipped before candidate construction."""
    if (type(degrees) is not tuple or degrees != tuple(sorted(set(degrees)))
            or any(type(d) is not int or d not in REQUIRED_DEGREES for d in degrees)
            or len(degrees) > MAX_REQUIRED_DEGREES):
        raise ValueError("PLANNED_EXTENSION_DEGREES")
    from .structured_harmony import pitch_candidates
    result = []
    for degree in degrees:
        pitches = frozenset(p for p in pitch_candidates(part, state, harmony, degree=degree)
            if lower <= p.midi <= upper and part.declared_range.sounding_min <=
            p.midi + part.transposition_semitones <= part.declared_range.sounding_max)
        if not pitches:
            raise ValueError(f"PLANNED_EXTENSION_REGISTER_CAPACITY:harmony={harmony.harmony_id}:degree={degree}")
        result.append((degree, pitches))
    return tuple(result)


def constraint_note_indices(pitches, required):
    """Match at most two degrees to different exactly spelled leaves."""
    matches = []
    for _, pool in required:
        available = [index for index, pitch in enumerate(pitches) if pitch in pool]
        if not available:
            return None
        matches.append(available)
    if not matches:
        return ()
    if len(matches) == 1:
        return (matches[0][0],)
    for first in matches[0]:
        for second in matches[1]:
            if first != second:
                return first, second
    return None


def constrained_candidates(pool, size, required, *, offbeat):
    """Enumerate within fixed bounds and filter before the C1 scored prefix."""
    if len(pool) > MAX_LEGAL_POOL:
        raise ValueError("PLANNED_EXTENSION_LEGAL_POOL_BOUND")
    if offbeat and required:
        generated = list(combinations(pool, size))
    else:
        generated = [tuple(pool[i:i + size]) for i in range(len(pool) - size + 1)]
    if len(generated) > MAX_ENUMERATED_CANDIDATES:
        raise ValueError("PLANNED_EXTENSION_ENUMERATION_BOUND")
    legal = [c for c in generated if len({p.midi for p in c}) == size
             and (not offbeat or len({p.midi % 12 for p in c}) == 3)
             and constraint_note_indices(c, required) is not None]
    return legal, len(generated)


def bind_constraints(constraints, part, state, harmony, event_id, notes):
    """Record actual selected leaves without modifying them."""
    from score_data_generator.core.grammar import PlannedExtensionReservation
    required = degree_pools(part, state, harmony, tuple(c.degree for c in constraints),
                            part.declared_range.written_min, part.declared_range.written_max)
    indices = constraint_note_indices(tuple(n.written_pitch for n in notes), required)
    if indices is None:
        raise ValueError("PLANNED_EXTENSION_REALIZED_LEAF_MISSING")
    return tuple(PlannedExtensionReservation(c.harmony_id, c.voice_id, c.measure_index,
        c.cell_onset, c.cell_index, c.event_onset, c.degree, event_id,
        notes[index].note_id, notes[index].written_pitch, notes[index].sounding_midi)
        for c, index in zip(constraints, indices))
