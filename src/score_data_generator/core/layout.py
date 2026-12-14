"""Typed system packing and supported native readability choices."""
from dataclasses import asdict, dataclass
from .wire import _wire_value, json_value
from .layout_candidates import NativeLayoutV1
from .local_layout import NativeLocalVisualV1
from .grouped_layout import GroupedTimeLayoutV1
from .page_layout import PageLayout


@dataclass(frozen=True, slots=True)
class SystemLayout:
    system_id: str
    number: int
    page_number: int
    measure_numbers: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class LayoutFeatures:
    engraving_seed: int = 0
    layout_policy: str = "bounded_register_density_encoded_v2"
    layout_decision: "LayoutDecision | None" = None
    native_readability: "NativeReadability | None" = None
    native_layout: NativeLayoutV1 | None = None
    local_visual: NativeLocalVisualV1 | None = None
    time_control_layout: GroupedTimeLayoutV1 | None = None
    page_layout: PageLayout | None = None


@dataclass(frozen=True, slots=True)
class LayoutDecision:
    requested_measures_per_system: int
    measure_columns: tuple[int, ...]
    max_system_columns: int
    max_page_vertical_units: int
    page_format: str
    rule: str = "aligned_onsets_written_envelope_controls_v2"
    selected_measures_per_system: int = 2


@dataclass(frozen=True, slots=True)
class SlurStartOffset:
    """One tested virtual-unit departure offset, with source obstacle owners."""
    slur_id: str
    obstacle_note_ids: tuple[str, ...]
    start_ho_vu: int = 2

    def validate(self):
        if (type(self.slur_id) is not str or not self.slur_id or not self.obstacle_note_ids
                or any(type(identity) is not str or not identity for identity in self.obstacle_note_ids)
                or tuple(sorted(set(self.obstacle_note_ids))) != self.obstacle_note_ids
                or type(self.start_ho_vu) is not int or self.start_ho_vu != 2):
            raise ValueError("INVALID_NATIVE_SLUR_START_OFFSET")


@dataclass(frozen=True, slots=True)
class NativeReadability:
    """One tested, source-bound native policy, not arbitrary option overrides."""
    policy_id: str
    slur_ids: tuple[str, ...]
    slur_curve_factor: int | float = 3
    slur_endpoint_flexibility: int = 1
    slur_margin: int = 2
    start_offsets: tuple[SlurStartOffset, ...] = ()

    def validate(self):
        if (self.policy_id != "cross-staff-departure-slur-v1" or not self.slur_ids
                or tuple(sorted(set(self.slur_ids))) != self.slur_ids
                or any(type(identity) is not str or not identity for identity in self.slur_ids)):
            raise ValueError("INVALID_NATIVE_READABILITY_POLICY")
        values = (self.slur_endpoint_flexibility, self.slur_margin)
        expected_factor = 3.5 if self.start_offsets else 3
        if (any(type(value) is not int for value in values) or values != (1, 2)
                or type(self.slur_curve_factor) is not type(expected_factor)
                or self.slur_curve_factor != expected_factor):
            raise ValueError("UNSUPPORTED_NATIVE_READABILITY_PARAMETERS")
        for offset in self.start_offsets:
            if not isinstance(offset, SlurStartOffset):
                raise ValueError("INVALID_NATIVE_SLUR_START_OFFSET_TYPE")
            offset.validate()
        offset_ids = tuple(offset.slur_id for offset in self.start_offsets)
        if tuple(sorted(set(offset_ids))) != offset_ids or not set(offset_ids) <= set(self.slur_ids):
            raise ValueError("INVALID_NATIVE_SLUR_START_OFFSET_OWNERS")

    def as_mapping(self):
        payload = json_value(asdict(self))
        if not self.start_offsets:
            payload.pop("start_offsets")
        return payload

    @classmethod
    def from_mapping(cls, value):
        keys = {"policy_id", "slur_ids", "slur_curve_factor", "slur_endpoint_flexibility", "slur_margin"}
        if type(value) is not dict or set(value) not in (keys, keys | {"start_offsets"}):
            raise ValueError("INVALID_NATIVE_READABILITY_POLICY_KEYS")
        if "start_offsets" in value and value["start_offsets"] == []:
            raise ValueError("NONCANONICAL_EMPTY_NATIVE_SLUR_START_OFFSETS")
        # Decode this closed numeric choice locally; the shared score reader
        # deliberately does not admit arbitrary floating-point score fields.
        policy = cls(_wire_value(str, value["policy_id"], "native_readability.policy_id"),
            _wire_value(tuple[str, ...], value["slur_ids"], "native_readability.slur_ids"),
            value["slur_curve_factor"],
            _wire_value(int, value["slur_endpoint_flexibility"], "native_readability.slur_endpoint_flexibility"),
            _wire_value(int, value["slur_margin"], "native_readability.slur_margin"),
            _wire_value(tuple[SlurStartOffset, ...], value.get("start_offsets", []), "native_readability.start_offsets"))
        policy.validate()
        return policy
