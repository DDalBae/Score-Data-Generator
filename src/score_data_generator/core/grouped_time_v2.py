"""V6 internal text corridors reserve native staff spacing, preserving MEI.

The R7 offsets move text without reserving room toward a neighbouring staff.
This additive layout binds each internal corridor to its source time control
and uses the existing bounded 20vu native staff/group spacing option.
"""
from dataclasses import asdict, dataclass
from .grouped_layout import GroupedTimeLayoutV1, TimeControlPlacementV5

POLICY = "grouped-time-text-internal-lanes-v2"


@dataclass(frozen=True, slots=True)
class InternalTimeLaneV2:
    control_id: str
    anchor_staff_id: str
    adjacent_staff_id: str
    placement: str


def internal_time_lanes(score, controls=None):
    # Use the physical staff order that prints the time direction. Compact
    # SATB retains four semantic staves on two vertical display surfaces.
    projected = getattr(getattr(score, 'view_projection', None), 'display_staves', ())
    staves = sorted(projected or score.staves, key=lambda staff: staff.number)
    ordinals = {identity: n for n, staff in enumerate(staves)
        for identity in getattr(staff, 'semantic_staff_ids', (staff.staff_id,))}
    rows = []
    for control in sorted(score.time_controls if controls is None else controls, key=lambda c: c.control_id):
        ordinal = ordinals[control.anchor.staff_id]
        adjacent = ordinal + (-1 if control.placement == "above" else 1)
        if 0 <= adjacent < len(staves):
            rows.append(InternalTimeLaneV2(control.control_id, control.anchor.staff_id,
                staves[adjacent].staff_id, control.placement))
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class GroupedTimeLayoutV2(GroupedTimeLayoutV1):
    policy_id: str = POLICY
    internal_lanes: tuple[InternalTimeLaneV2, ...] = ()
    internal_spacing_vu: int = 20

    def validate(self, score=None):
        if self.policy_id != POLICY or type(self.internal_spacing_vu) is not int or self.internal_spacing_vu != 20:
            raise ValueError("UNSUPPORTED_INTERNAL_TIME_LAYOUT")
        GroupedTimeLayoutV1(self.placements, system_spacing_vu=self.system_spacing_vu).validate(score)
        if not isinstance(self.internal_lanes, tuple) or not self.internal_lanes:
            raise ValueError("INTERNAL_TIME_LANES_REQUIRED")
        ids = []
        for row in self.internal_lanes:
            if (type(row) is not InternalTimeLaneV2
                    or any(type(value) is not str or not value for value in (
                        row.control_id, row.anchor_staff_id, row.adjacent_staff_id))
                    or row.anchor_staff_id == row.adjacent_staff_id or row.placement not in {"above", "below"}):
                raise ValueError("INVALID_INTERNAL_TIME_LANE")
            ids.append(row.control_id)
        if ids != sorted(set(ids)) or not set(ids) <= {p.control_id for p in self.placements}:
            raise ValueError("INTERNAL_TIME_LANE_CONTROL_MEMBERSHIP")
        if score is not None and (not score.profile.is_musical or self.internal_lanes != internal_time_lanes(score)):
            raise ValueError("INTERNAL_TIME_LANE_SOURCE_OWNERSHIP")

    def as_mapping(self):
        return {**GroupedTimeLayoutV1.as_mapping(self),
            "internal_lanes": [asdict(row) for row in self.internal_lanes],
            "internal_spacing_vu": self.internal_spacing_vu}

    def native_options(self):
        return {**GroupedTimeLayoutV1.native_options(self), "spacingStaff": self.internal_spacing_vu,
            "spacingBraceGroup": self.internal_spacing_vu, "spacingBracketGroup": self.internal_spacing_vu}

    @classmethod
    def from_mapping(cls, value):
        if (type(value) is not dict or set(value) != {"policy_id", "placements", "system_spacing_vu",
                "internal_lanes", "internal_spacing_vu"} or type(value["placements"]) is not list
                or type(value["internal_lanes"]) is not list):
            raise ValueError("INVALID_INTERNAL_TIME_LAYOUT_KEYS")
        if any(type(row) is not dict or set(row) != {"control_id", "vertical_offset_vu"} for row in value["placements"]):
            raise ValueError("INVALID_TIME_CONTROL_PLACEMENT_KEYS")
        if any(type(row) is not dict or set(row) != {"control_id", "anchor_staff_id", "adjacent_staff_id", "placement"}
                for row in value["internal_lanes"]):
            raise ValueError("INVALID_INTERNAL_TIME_LANE_KEYS")
        result = cls(tuple(TimeControlPlacementV5(**r) for r in value["placements"]), value["policy_id"],
            value["system_spacing_vu"], tuple(InternalTimeLaneV2(**r) for r in value["internal_lanes"]),
            value["internal_spacing_vu"])
        result.validate()
        return result
