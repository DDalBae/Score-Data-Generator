"""Pre-event allocation for one bounded parent/child tuplet cell."""
from dataclasses import dataclass
from .general_grammar import Cell
from score_data_generator.core.nested_tuplets import nested_durations


@dataclass(frozen=True, slots=True)
class NestedCell(Cell):
    outer_ratio: tuple[int, int] = (3, 2)
    inner_range: tuple[int, int] = (1, 4)


def nested_cell(policy):
    start, count = policy.inner_slot, policy.inner_ratio[0]
    rests = (start + count - 1,) if policy.pattern == "inner_last_rest" else ()
    return NestedCell(nested_durations(policy), rest_indices=rests,
                      outer_ratio=policy.outer_ratio, inner_range=(start, start + count))
