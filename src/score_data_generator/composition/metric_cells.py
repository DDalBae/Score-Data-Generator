"""Exact grouped-meter cells selected by constraints, not a quarter cycle."""
from __future__ import annotations
from fractions import Fraction
from score_data_generator.composition.general_grammar import Cell
from score_data_generator.core.music_types import NotatedDuration, binary_durations as durations_for


def allocate_metric_cells(rng, *, duration, count, unit, groups, complexity, role,
                    targets=(), cross_staff=False, force_pair=False, midbar=False,
                    align_tuplets_to_groups=False, mixed_tuplet=None, nested_tuplet=None):
    cells = []
    remaining = duration
    if force_pair:
        cells.extend((Cell((NotatedDuration(8),)), Cell((NotatedDuration(8),))))
        remaining -= Fraction(1, 4)
    requested = [(name, ratio) for name, ratio in (("rhythm:tuplet_3_2", (3, 2)),
        ("rhythm:tuplet_5_4", (5, 4)), ("rhythm:tuplet_6_4", (6, 4)),
        ("rhythm:tuplet_9_8", (9, 8)), ("rhythm:tuplet_7_4", (7, 4))) if name in targets]
    if cross_staff and not any(ratio == (5, 4) for _, ratio in requested):
        requested.insert(0, ("cross_staff:beam", (5, 4)))
    for _, ratio in requested:
        span = mixed_tuplet.span if mixed_tuplet is not None else Fraction(1, 4)
        if align_tuplets_to_groups:
            cursor = duration - remaining
            boundary = Fraction(0)
            for group in groups:
                boundary += Fraction(group, unit)
                if boundary > cursor: break
            available = boundary - cursor
            if available < span:
                cells.extend(Cell((value,)) for value in durations_for(available))
                remaining -= available
        if remaining < span:
            raise ValueError("UNSATISFIED_TARGET:TUPLET_DOES_NOT_FIT")
        if nested_tuplet is not None:
            from .nested_tuplets import nested_cell
            if mixed_tuplet is not None or cross_staff or ratio != nested_tuplet.outer_ratio:
                raise ValueError("NESTED_TUPLET_CELL_SCOPE")
            cells.append(nested_cell(nested_tuplet))
        elif mixed_tuplet is not None:
            from score_data_generator.core.mixed_tuplets import mixed_durations
            values = mixed_durations(ratio, mixed_tuplet)
            rests = (len(values)-1,) if mixed_tuplet.pattern == "long_short_rest" else ()
            cells.append(Cell(values, False, False, rests))
        else:
            base = ratio[1] * 4
            cells.append(Cell(tuple(NotatedDuration(base, tuplet_ratio=ratio) for _ in range(ratio[0])),
                True, cross_staff and ratio == (5, 4)))
        remaining -= span
    if "rhythm:dots_2" in targets:
        if remaining < Fraction(1, 4):
            raise ValueError("UNSATISFIED_TARGET:DOUBLE_DOT_DOES_NOT_FIT")
        cells.append(Cell((NotatedDuration(8, 2), NotatedDuration(32)), True))
        remaining -= Fraction(1, 4)
    if remaining < 0:
        raise ValueError("UNSATISFIED_TARGET:NOTATION_PACKET_EXCEEDS_MEASURE")
    # Held voices use larger exact durations but expose a shared half-bar clef
    # boundary when requested. Pickup duration is the actual remaining value.
    if role == "held" and not midbar:
        cells.extend(Cell((value,)) for value in durations_for(remaining))
        return tuple(cells)
    boundaries = []
    cursor = Fraction(0)
    for group in groups:
        cursor += Fraction(group, unit)
        if cursor < duration:
            boundaries.append(cursor)
    if midbar and duration / 2 not in boundaries:
        boundaries.append(duration / 2)
    boundaries = sorted(set(boundaries + [duration]))
    cursor = duration - remaining
    for boundary in boundaries:
        if boundary <= cursor:
            continue
        span = boundary - cursor
        # Compound groups produce ternary divisions. Asymmetric group order
        # controls this exact boundary sequence, accent and beam membership.
        available = [base for base in (8, 16, 32, 64) if (span * base).denominator == 1
            and 2 <= span * base <= (12 if complexity == "dense" else 6)]
        if complexity == "sparse" or role == "bass" and rng.random() < .55:
            chosen = None
        elif available:
            chosen = rng.choice(available[-2:] if complexity == "dense" else available[:2])
        else:
            chosen = None
        values = tuple(NotatedDuration(chosen) for _ in range(int(span * chosen))) if chosen else durations_for(span)
        cells.append(Cell(values, bool(chosen)))
        cursor = boundary
    return tuple(cells)
