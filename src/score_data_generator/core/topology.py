"""Declared grouped-score ownership; instrument ranges are synthetic profiles."""
from dataclasses import dataclass
from score_data_generator.core.music_types import Part, Staff, Voice


@dataclass(frozen=True, slots=True)
class PitchRange:
    written_min: int
    written_max: int
    sounding_min: int
    sounding_max: int
    policy: str = "conservative_synthetic_profile_not_universal_instrument_range"


@dataclass(frozen=True, slots=True)
class EnsemblePart(Part):
    sound_kind: str = "pitched"
    declared_range: PitchRange | None = None
    role: str = "independent_part"


@dataclass(frozen=True, slots=True)
class TypedStaff(Staff):
    sound_kind: str = "pitched"
    coordinate_policy: str = "clef_diatonic_display_steps"


@dataclass(frozen=True, slots=True)
class PartVoice(Voice):
    part_id: str = ""


@dataclass(frozen=True, slots=True)
class StaffGroup:
    group_id: str
    parent_group_id: str | None
    staff_ids: tuple[str, ...]
    child_group_ids: tuple[str, ...]
    symbol: str
    bar_thru: bool
    label: str
    abbreviation: str
    role: str


def is_grouped(score):
    return score.profile.is_grouped


def validate_topology(score):
    parts = {p.part_id: p for p in score.parts}
    staves = {s.staff_id: s for s in score.staves}
    groups = {g.group_id: g for g in score.staff_groups}
    if not groups or len(groups) != len(score.staff_groups):
        raise ValueError("GROUPED_TOPOLOGY_IDS")
    roots = [g for g in score.staff_groups if g.parent_group_id is None]
    if len(roots) != 1:
        raise ValueError("GROUPED_TOPOLOGY_ROOT")
    visited, ordered = set(), []
    def visit(group, parent=None):
        if group.group_id in visited or group.parent_group_id != parent:
            raise ValueError("GROUPED_TOPOLOGY_CYCLE_OR_PARENT")
        visited.add(group.group_id)
        if (group.symbol not in {"none", "brace", "bracket"} or type(group.bar_thru) is not bool
                or bool(group.staff_ids) == bool(group.child_group_ids)):
            raise ValueError("GROUPED_TOPOLOGY_NODE_KIND")
        if group.staff_ids:
            if any(s not in staves for s in group.staff_ids):
                raise ValueError("GROUPED_TOPOLOGY_STAFF_MEMBER")
            ordered.extend(group.staff_ids)
        for child in group.child_group_ids:
            if child not in groups:
                raise ValueError("GROUPED_TOPOLOGY_ORPHAN_CHILD")
            visit(groups[child], group.group_id)
    visit(roots[0])
    if visited != set(groups) or ordered != [s.staff_id for s in score.staves]:
        raise ValueError("GROUPED_TOPOLOGY_ORDER_OR_MEMBERSHIP")
    for part in score.parts:
        if not isinstance(part, EnsemblePart) or part.sound_kind not in {"pitched", "unpitched"}:
            raise ValueError("GROUPED_PART_TYPE")
        if part.sound_kind == "unpitched":
            if part.declared_range is not None or part.transposition_semitones or part.transposition_diatonic:
                raise ValueError("UNPITCHED_PART_HAS_FAKE_PITCH")
        else:
            bounds = part.declared_range
            if (not isinstance(bounds, PitchRange) or bounds.policy != PitchRange.__dataclass_fields__["policy"].default
                    or any(type(getattr(bounds, key)) is not int for key in ("written_min", "written_max", "sounding_min", "sounding_max"))
                    or not 0 <= bounds.written_min <= bounds.written_max <= 127
                    or not 0 <= bounds.sounding_min <= bounds.sounding_max <= 127
                    or bounds.sounding_min != bounds.written_min + part.transposition_semitones
                    or bounds.sounding_max != bounds.written_max + part.transposition_semitones):
                raise ValueError("GROUPED_DECLARED_RANGE")
    for staff in score.staves:
        part = parts.get(staff.part_id)
        if not isinstance(staff, TypedStaff) or part is None or staff.sound_kind != part.sound_kind:
            raise ValueError("GROUPED_STAFF_SOUND_OWNER")
        expected = "unpitched_display_steps" if staff.sound_kind == "unpitched" else "clef_diatonic_display_steps"
        from .tablature import is_tab_view
        lines = {1, 5} if staff.sound_kind == "unpitched" else {5}
        if is_tab_view(score):
            expected, lines = "tablature_string_lines", {4, 6}
        if staff.coordinate_policy != expected or staff.line_count not in lines:
            raise ValueError("GROUPED_STAFF_COORDINATE_POLICY")
    for voice in score.voices:
        if not isinstance(voice, PartVoice) or voice.semantic_staff_id not in staves or voice.part_id != staves[voice.semantic_staff_id].part_id:
            raise ValueError("GROUPED_VOICE_PART_OWNER")


def validate_declared_pitch(part, written, sounding):
    bounds = part.declared_range
    if bounds is None or not bounds.written_min <= written <= bounds.written_max or not bounds.sounding_min <= sounding <= bounds.sounding_max:
        raise ValueError("GROUPED_PITCH_OUTSIDE_DECLARED_SYNTHETIC_RANGE")
