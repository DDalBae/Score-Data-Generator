"""Bounded SATB display projection over four immutable semantic parts."""
from dataclasses import dataclass, replace
from .score_views import ScoreView, printed_measure_tokens


@dataclass(frozen=True, slots=True)
class DisplayStaff:
    staff_id: str
    number: int
    semantic_staff_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DisplayVoice:
    voice_id: str
    display_staff_id: str
    layer_number: int
    stem_direction: str


@dataclass(frozen=True, slots=True)
class CompactScoreView(ScoreView):
    display_staves: tuple[DisplayStaff, ...] = ()
    voice_bindings: tuple[DisplayVoice, ...] = ()
    display_policy: str = "satb-two-staff-independent-layers-v1"


def project_compact_satb(source, *, page_count=2):
    source.validate()
    if (source.family != "choir_satb_open" or source.view_projection is not None
            or tuple(p.instrument_id for p in source.parts) != ("voice_soprano", "voice_alto", "voice_tenor", "voice_bass")
            or len(source.staves) != 4 or len(source.voices) != 4
            or any(v.semantic_staff_id != s.staff_id or v.part_id != p.part_id
                for v, s, p in zip(source.voices, source.staves, source.parts))
            or type(page_count) is not int or not 1 <= page_count <= 4):
        raise ValueError("COMPACT_SATB_REQUIRES_FOUR_ORDERED_SEMANTIC_VOICES")
    staves = tuple(DisplayStaff(source.staves[i].staff_id, i // 2 + 1,
        tuple(s.staff_id for s in source.staves[i:i + 2])) for i in (0, 2))
    bindings = tuple(DisplayVoice(v.voice_id, staves[i // 2].staff_id, i % 2 + 1,
        "up" if i % 2 == 0 else "down")
        for i, v in enumerate(source.voices))
    by_voice = {b.voice_id: b for b in bindings}
    projected = replace(source, events=tuple(replace(e, display_staff_id=by_voice[e.voice_id].display_staff_id)
        for e in source.events))
    if projected.notation and projected.notation.controls:
        controls = tuple(replace(control, staff_id=by_voice[control.voice_id].display_staff_id)
                         for control in projected.notation.controls)
        projected = replace(projected, notation=replace(projected.notation, controls=controls))
    view = CompactScoreView("compact_satb", source.score_id, source.semantic_sha256,
        tuple(p.part_id for p in source.parts), tuple(p.part_id for p in source.parts),
        tuple((s.staff_id, s.number) for s in source.staves),
        printed_measure_tokens(projected, "compact_satb", compress_rests=False), (), page_count,
        kind="compact_satb", multi_rest_policy="disabled", display_staves=staves, voice_bindings=bindings)
    projected = replace(projected, musical=replace(projected.musical, view_projection=view))
    validate_compact_satb(projected, source)
    projected.validate()
    return projected


def validate_compact_satb(score, source=None):
    from score_data_generator.dataset.compact_satb import validate_compact_source
    graph = score.as_mapping()
    validate_compact_source(graph, None if source is None else source.as_mapping())
    return {"status": "PASSED", "view_id": "compact_satb", "multi_rest_count": 0}


def typed_display_staves(score):
    if getattr(getattr(score, "view_projection", None), "kind", None) != "compact_satb":
        return score.staves
    from score_data_generator.notation.score_display import display_staves
    sources = {s.staff_id: s for s in score.staves}
    return tuple(replace(sources[r["staff_id"]], number=r["number"]) for r in display_staves(score.as_mapping()))


def typed_display_groups(score, *, part_label_display=None):
    project_kit = (part_label_display is not None and
                   getattr(getattr(score, 'percussion', None), 'groove', None) is not None)
    if not project_kit and getattr(getattr(score, "view_projection", None), "kind", None) != "compact_satb":
        return score.staff_groups
    from score_data_generator.notation.score_display import display_groups
    from .topology import StaffGroup
    from .wire import _wire_value
    groups = display_groups(score.as_mapping(), part_label_display=part_label_display)
    return tuple(_wire_value(StaffGroup, row, "display_group") for row in groups)
