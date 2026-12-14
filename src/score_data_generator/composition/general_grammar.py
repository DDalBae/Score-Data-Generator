"""Small reusable rhythmic cells and tonal roles, not stored musical examples."""

from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction
import random
from score_data_generator.core.notation import signature_alter
from score_data_generator.core.music_types import NotatedDuration, WrittenPitch


@dataclass(frozen=True, slots=True)
class Cell:
    durations: tuple[NotatedDuration, ...]
    beam: bool = False
    cross_staff: bool = False
    rest_indices: tuple[int, ...] = ()


def quarter_cell(subdivision: int, ratio: tuple[int, int] | None = None,
                 *, cross_staff: bool = False) -> Cell:
    count = ratio[0] if ratio else subdivision // 4
    return Cell(tuple(NotatedDuration(subdivision, tuplet_ratio=ratio) for _ in range(count)),
                subdivision >= 8, cross_staff)


def rhythm_cells(rng: random.Random, beats: int, complexity: str, role: str,
                 *, cross_staff: bool = False, accidental_cycle: bool = False) -> tuple[Cell, ...]:
    if role == "held":
        return (Cell((NotatedDuration(1),)),) if beats == 4 else (Cell((NotatedDuration(2, dots=1),)),)
    if role == "bass":
        if cross_staff:
            return rhythm_cells(rng, beats, complexity, "held")
        return tuple(Cell((NotatedDuration(4),)) for _ in range(beats))
    if accidental_cycle:
        return tuple(Cell((NotatedDuration(4),)) for _ in range(beats))
    if complexity == "sparse" and not cross_staff:
        if beats == 4:
            return (Cell((NotatedDuration(2),)), Cell((NotatedDuration(2),)))
        return (Cell((NotatedDuration(2),)), Cell((NotatedDuration(4),)))
    cells = []
    for beat in range(beats):
        if cross_staff and beat == 0:
            cells.append(quarter_cell(16, (5, 4), cross_staff=True))
        elif complexity == "dense":
            choices = ((8, (3, 2)), (16, (5, 4)), (32, None), (64, None))
            subdivision, ratio = choices[beat % len(choices)]
            cells.append(quarter_cell(subdivision, ratio))
        elif beat == 0:
            cells.append(Cell((NotatedDuration(8, 1), NotatedDuration(16)), True))
        elif beat == 1:
            cells.append(quarter_cell(4))
        elif beat == 2:
            cells.append(quarter_cell(8, (3, 2)))
        else:
            cells.append(quarter_cell(rng.choice((4, 8))))
    return tuple(cells)


def tonal_pitch(rng: random.Random, *, fifths: int, center: int, ordinal: int,
                measure: int, strong: bool, contour: int) -> WrittenPitch:
    tonic = (4 * fifths) % 7
    # Functional tonic/subdominant/dominant/relative-minor progression,
    # selected with a seeded rotation rather than sampled independent notes.
    degree = (0, 3, 4, 5)[(measure - 1) % 4]
    target = center + contour * ((ordinal % 7) - 3)
    if strong:
        allowed = {(tonic + degree + offset) % 7 for offset in (0, 2, 4)}
        target = min((candidate for candidate in range(target - 3, target + 4)
                      if candidate % 7 in allowed), key=lambda value: (abs(value - target), value))
    # The composition stream changes registral inflection without destroying
    # the phrase's stepwise/harmonic skeleton.
    elif ordinal % 7 == 0:
        target += rng.choice((-1, 0, 1))
    step = "cdefgab"[target % 7]
    return WrittenPitch(step, target // 7, signature_alter(step, fifths))


def chord_pitches(root: WrittenPitch, fifths: int, count: int = 3) -> tuple[WrittenPitch, ...]:
    values = []
    for interval in range(0, count * 2, 2):
        index = root.diatonic + interval
        step = "cdefgab"[index % 7]
        values.append(WrittenPitch(step, index // 7, signature_alter(step, fifths)))
    return tuple(values)


def rhythm_total(cells: tuple[Cell, ...]) -> Fraction:
    return sum((duration.effective for cell in cells for duration in cell.durations), Fraction(0))
