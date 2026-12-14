"""Transient musical values before source event and leaf identities are allocated."""
from dataclasses import dataclass
from fractions import Fraction
from score_data_generator.core.music_types import NotatedDuration


@dataclass(frozen=True, slots=True)
class MusicalEventAllocation:
    event_type: type
    note_type: type
    event_id: str
    measure_number: int
    onset: Fraction
    duration: Fraction
    notated_duration: NotatedDuration
    kind: str
    leaf_values: tuple
    staff_id: str
    voice_id: str

    def materialize(self):
        notes = tuple(self.note_type(self.event_id if self.kind == "note" else
            f"{self.event_id}_n{ordinal}", *values)
            for ordinal, values in enumerate(self.leaf_values, 1))
        return self.event_type(self.event_id, self.event_id, self.measure_number,
            self.onset, self.duration, self.notated_duration, self.kind, notes,
            self.staff_id, self.staff_id, self.voice_id)
