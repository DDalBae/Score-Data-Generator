"""Runtime-neutral grouped meter timeline wire contracts."""
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class GroupedMeterChange:
    measure_index: int
    meter: tuple[int, int]
    beat_groups: tuple[int, ...]
    onset: tuple[int, int] | None = field(default=None, metadata={'omit_none': True})
    duration: tuple[int, int] | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class GroupedMeterTimelinePolicy:
    policy_id: str
    changes: tuple[GroupedMeterChange, ...]


