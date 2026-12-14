"""Time-anchored score instructions; geometry and playback are separate."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class TimeAnchor:
    measure_index: int
    onset: Fraction
    part_id: str
    staff_id: str
    kind: str = "musical_time"


@dataclass(frozen=True, slots=True)
class TimeControl:
    control_id: str
    kind: str
    text: str
    anchor: TimeAnchor
    placement: str = "above"
    metronome_quarter_bpm: int | None = None
    performance_policy: str = "NOT_COMPUTED_EXPRESSIVE_TIMING"
