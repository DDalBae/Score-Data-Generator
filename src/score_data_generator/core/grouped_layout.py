"""Fixed source-owned visual lanes for new grouped musical-time text.

Offsets are MEI visual units, separate from time/notes/words. They are planned
before native execution and are not an after-the-fact source mutation.
"""
from dataclasses import asdict, dataclass


def _offset(score, control):
    from score_data_generator.notation.pedal_policy import is_axis_label
    timeline = getattr(getattr(score, "musical", None), "pedal_timeline", None)
    if is_axis_label(control, timeline):
        # These source-owned below-staff labels use the native collision lane.
        # Positive @vo raises below text back into the staff.
        return 0
    projection = getattr(score, 'view_projection', None)
    context = getattr(score, 'ensemble_context', None)
    if getattr(projection, 'ensemble_display', None) is not None and context is not None:
        from score_data_generator.notation.ensemble_context import context_labels
        labels = context_labels(context.as_mapping(), [asdict(s) for s in score.staves])
        if control.control_id in {row['control_id'] for row in labels}:
            # Condensing changes the physical neighbours of section/instance
            # directions. Reserve the same source-side lane as shared technique
            # text, then apply the ordinary bounded ink-clearance check. The
            # global expression lane can raise a cello label into the flute.
            return 6
    strategy = getattr(score, 'composition_strategy', None)
    selection = getattr(strategy, 'selection', None)
    from score_data_generator.notation.instrument_techniques import SHARED_STATE_POLICY
    if getattr(selection, 'technique_state_plan', None) == SHARED_STATE_POLICY:
        feature = getattr(getattr(score, 'musical', None), 'instrument_techniques', None)
        if feature is not None and any(s.control_id == control.control_id for s in feature.states):
            # Use the existing six-vu lane with native reservation and the
            # selected bounded clearance repair. The eight-vu global lane can
            # cross the preceding staff; zero leaves only native padding.
            return 6
    if (control.kind == 'expression' and getattr(control, 'scope', None) == 'part'
            and control.placement == 'above' and any(
                other.kind == 'tempo' and getattr(other, 'scope', None) == 'global'
                and other.placement == control.placement and other.anchor == control.anchor
                for other in score.time_controls)):
        # The tempo and part's direction occupy the same musical time and staff.
        # Let the direction use its native above-staff spacing below the tempo.
        return 0
    if (score.profile.is_musical and control.kind == 'expression'
            and getattr(control, 'scope', None) == 'part' and control.placement == 'above'):
        from .grouped_time_v2 import internal_time_lanes
        if internal_time_lanes(score, (control,)):
            # The native engraver already reserves the space above the staff.
            # An extra positive visual offset can move the text up through
            # the preceding staff's lines and stems without reserving any room.
            return 0
    return {"tempo": 6, "expression": 8, "rehearsal": 12}[control.kind]


@dataclass(frozen=True, slots=True)
class TimeControlPlacementV5:
    control_id: str
    vertical_offset_vu: int


@dataclass(frozen=True, slots=True)
class GroupedTimeLayoutV1:
    placements: tuple[TimeControlPlacementV5, ...]
    policy_id: str = "grouped-time-text-visual-lanes-v1"
    system_spacing_vu: int = 18

    def validate(self, score=None):
        if (self.policy_id != "grouped-time-text-visual-lanes-v1" or not isinstance(self.placements, tuple)
                or type(self.system_spacing_vu) is not int or self.system_spacing_vu != 18):
            raise ValueError("UNSUPPORTED_GROUPED_TIME_LAYOUT")
        ids = []
        for row in self.placements:
            if (not isinstance(row, TimeControlPlacementV5) or type(row.control_id) is not str or not row.control_id
                    or type(row.vertical_offset_vu) is not int or row.vertical_offset_vu not in {0, 6, 8, 12}):
                raise ValueError("INVALID_TIME_CONTROL_VISUAL_PLACEMENT")
            ids.append(row.control_id)
        if ids != sorted(set(ids)):
            raise ValueError("TIME_CONTROL_VISUAL_PLACEMENT_ORDER_OR_DUPLICATE")
        if score is not None:
            if not (score.profile.is_grouped or score.percussion is not None and score.percussion.groove is not None) or set(ids) != {c.control_id for c in score.time_controls}:
                raise ValueError("TIME_CONTROL_VISUAL_SOURCE_MEMBERSHIP")
            expected = {c.control_id: _offset(score, c) for c in score.time_controls}
            if {r.control_id: r.vertical_offset_vu for r in self.placements} != expected:
                raise ValueError("TIME_CONTROL_PLANNED_LANE_MISMATCH")

    def as_mapping(self):
        self.validate()
        return {"policy_id": self.policy_id, "placements": [asdict(r) for r in self.placements],
            "system_spacing_vu": self.system_spacing_vu}

    def native_options(self):
        self.validate()
        # Native visual @vo does not reserve page-top space. Reserve its
        # bounded 12vu lane explicitly, using the unchanged native page units.
        return {"spacingSystem": self.system_spacing_vu, "pageMarginTop": 200}

    @classmethod
    def from_mapping(cls, value):
        if cls is GroupedTimeLayoutV1 and type(value) is dict and value.get("policy_id") == "grouped-time-text-internal-lanes-v2":
            from .grouped_time_v2 import GroupedTimeLayoutV2
            return GroupedTimeLayoutV2.from_mapping(value)
        if type(value) is not dict or set(value) != {"policy_id", "placements", "system_spacing_vu"} or type(value["placements"]) is not list:
            raise ValueError("INVALID_TIME_CONTROL_LAYOUT_KEYS")
        if any(type(row) is not dict or set(row) != {"control_id", "vertical_offset_vu"} for row in value["placements"]):
            raise ValueError("INVALID_TIME_CONTROL_PLACEMENT_KEYS")
        result = cls(tuple(TimeControlPlacementV5(**r) for r in value["placements"]), value["policy_id"], value["system_spacing_vu"])
        result.validate()
        return result


def grouped_time_layout(score):
    value = GroupedTimeLayoutV1(tuple(TimeControlPlacementV5(c.control_id,
        _offset(score, c)) for c in sorted(score.time_controls, key=lambda c: c.control_id)))
    value.validate(score)
    if score.profile.is_musical:
        from .grouped_time_v2 import GroupedTimeLayoutV2, internal_time_lanes
        lanes = internal_time_lanes(score)
        if lanes:
            value = GroupedTimeLayoutV2(value.placements, internal_lanes=lanes)
            value.validate(score)
    return value


def apply_time_control_layout(root, score, engraving):
    value = getattr(engraving, "time_control_layout", None)
    if value is None:
        return
    value.validate(score)
    nodes = {n.get("xml:id"): n for n in root.iter() if n.get("xml:id")}
    for row in value.placements:
        node = nodes.get(row.control_id)
        if node is None or node.tag not in {"tempo", "dir", "reh"}:
            raise ValueError("TIME_CONTROL_VISUAL_SOURCE_NOT_SERIALIZED")
        node.set("vo", str(row.vertical_offset_vu) + "vu")
