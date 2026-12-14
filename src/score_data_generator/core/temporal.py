"""Explicit local time over the common Score; no synthetic global measures.

Local bars own musical time. Render windows merely reference their membership.
The old Event/Measure wire is intentionally not widened with sentinel values.
"""
from dataclasses import dataclass
from fractions import Fraction
from .music_types import Note, NotatedDuration


@dataclass(frozen=True, slots=True)
class LocalBarAnchor:
    local_bar_id: str
    onset: Fraction
    kind: str = "local_bar_onset"


@dataclass(frozen=True, slots=True)
class LocalEvent:
    event_id: str
    source_event_id: str
    anchor: LocalBarAnchor
    duration: Fraction
    notated_duration: NotatedDuration
    kind: str
    notes: tuple[Note, ...]
    semantic_staff_id: str
    display_staff_id: str
    voice_id: str
    beam_group_id: str | None = None
    tuplet_group_id: str | None = None
    articulations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FreeRegionAnchor:
    region_id: str
    sequence_index: int
    kind: str = "free_region_sequence"


@dataclass(frozen=True, slots=True)
class FreeEvent:
    event_id: str
    source_event_id: str
    anchor: FreeRegionAnchor
    nominal_duration: Fraction
    notated_duration: NotatedDuration
    kind: str
    notes: tuple[Note, ...]
    semantic_staff_id: str
    display_staff_id: str
    voice_id: str
    beam_group_id: str | None = None
    tuplet_group_id: str | None = None
    articulations: tuple[str, ...] = ()

    @property
    def duration(self):
        """Notational weight for the common MEI writer, never elapsed time."""
        return self.nominal_duration


@dataclass(frozen=True, slots=True)
class LocalBar:
    local_bar_id: str
    part_id: str
    local_number: int
    region_id: str
    start: Fraction
    duration: Fraction
    meter_count: int
    meter_unit: int
    beat_groups: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class MetricalRegion:
    region_id: str
    start_sync_id: str
    end_sync_id: str
    duration: Fraction
    kind: str = "metrical"


@dataclass(frozen=True, slots=True)
class FreeRegion:
    region_id: str
    start_sync_id: str
    end_sync_id: str
    solo_voice_id: str
    accidental_context: str = "reset_entry_sequence_memory_reset_reentry_v1"
    kind: str = "free"


@dataclass(frozen=True, slots=True)
class WaitUntilSync:
    instruction_id: str
    region_id: str
    voice_id: str
    staff_id: str
    end_sync_id: str
    kind: str = "wait_until_sync"


@dataclass(frozen=True, slots=True)
class LocalState:
    state_id: str
    anchor: LocalBarAnchor
    staff_id: str
    clef_shape: str
    clef_line: int
    key_fifths: int
    transposition_semitones: int
    transposition_diatonic: int


@dataclass(frozen=True, slots=True)
class LocalTimeDomain:
    policy_id: str
    regions: tuple[MetricalRegion, ...]
    local_bars: tuple[LocalBar, ...]
    sync_ids: tuple[str, ...]
    quarter_bpm: int


@dataclass(frozen=True, slots=True)
class CadenzaTimeDomain:
    policy_id: str
    regions: tuple[MetricalRegion | FreeRegion, ...]
    local_bars: tuple[LocalBar, ...]
    sync_ids: tuple[str, ...]
    quarter_bpm: int
    waits: tuple[WaitUntilSync, ...]
    tempo_beat_unit: int
    tempo_beat_dots: int


@dataclass(frozen=True, slots=True)
class PartTempoPoint:
    control_id: str
    part_id: str
    region_id: str
    quarter_offset: Fraction
    quarter_bpm: int
    return_to_control_id: str | None = None


@dataclass(frozen=True, slots=True)
class PartTempoRamp:
    transition_id: str
    start_control_id: str
    end_control_id: str
    law: str


@dataclass(frozen=True, slots=True)
class TemporalOrigin:
    source_sha256: str
    score_id: str
    document_id: str
    input_plan_id: str
    prior_quarter_bpm: int


@dataclass(frozen=True, slots=True)
class PartClockDomain:
    policy_id: str
    regions: tuple[MetricalRegion, ...]
    local_bars: tuple[LocalBar, ...]
    sync_ids: tuple[str, ...]
    time_controls: tuple[PartTempoPoint, ...]
    ramps: tuple[PartTempoRamp, ...]
    sync_seconds: tuple[Fraction, ...]
    origin: TemporalOrigin


def is_part_clock(score):
    return score.temporal_domain.policy_id == 'part-clock-local-bars-v1'


def is_free(score):
    return score.temporal_domain.policy_id == "metrical-free-metrical-v1"


def event_region(score, event):
    if isinstance(event.anchor, FreeRegionAnchor):
        identity = event.anchor.region_id
    else:
        identity = next(b.region_id for b in score.temporal_domain.local_bars if b.local_bar_id == event.anchor.local_bar_id)
    return next(r for r in score.temporal_domain.regions if r.region_id == identity)


def event_part(score, event):
    return next(s.part_id for s in score.staves if s.staff_id == event.semantic_staff_id)


def notation_position(score, event):
    """Ordered region plus within-region notation offset; not a global clock."""
    region = event_region(score, event)
    if isinstance(event.anchor, FreeRegionAnchor):
        offset = sum((e.nominal_duration for e in score.events if isinstance(e, FreeEvent)
            and e.anchor.region_id == region.region_id and e.anchor.sequence_index < event.anchor.sequence_index), Fraction(0))
    else:
        bar = next(b for b in score.temporal_domain.local_bars if b.local_bar_id == event.anchor.local_bar_id)
        offset = bar.start + event.anchor.onset
    return score.temporal_domain.regions.index(region), offset


def region_notation_length(score, region):
    if region.kind == "metrical":
        return region.duration
    return sum((e.nominal_duration for e in score.events if isinstance(e, FreeEvent)
        and e.anchor.region_id == region.region_id), Fraction(0))


def bar_display_id(score, bar, staff):
    return bar.local_bar_id + ('_'+staff.staff_id if sum(s.part_id==bar.part_id for s in score.staves)>1 else '')


@dataclass(frozen=True, slots=True)
class RenderWindow:
    window_id: str
    region_id: str
    local_bar_ids: tuple[str, ...]
    page_number: int
    system_number: int


@dataclass(frozen=True, slots=True)
class TemporalDocument:
    policy_id: str
    selected_part_ids: tuple[str, ...]
    windows: tuple[RenderWindow, ...]
    column_semantics: str = "shared_nominal_pulse"


def event_position(score, event):
    domain = score.temporal_domain
    if is_free(score):
        ordinal, position = notation_position(score, event)
        if ordinal > 0:
            raise ValueError("UNRESOLVED_FREE_TIME")
        return position
    bar = next(b for b in domain.local_bars if b.local_bar_id == event.anchor.local_bar_id)
    preceding = Fraction(0)
    for region in domain.regions:
        if region.region_id == bar.region_id:
            return preceding + bar.start + event.anchor.onset
        preceding += region.duration
    raise ValueError("TEMPORAL_UNKNOWN_REGION")


def event_state(score, event):
    bar = (next(b for b in score.temporal_domain.local_bars if b.part_id == event_part(score, event))
        if isinstance(event.anchor, FreeRegionAnchor) else
        next(b for b in score.temporal_domain.local_bars if b.local_bar_id == event.anchor.local_bar_id))
    # Initial-only states are an explicit first-version contract, not a reset
    # at another instrument's barline, render window or page boundary.
    state = next(s for s in score.state_timeline if s.staff_id == event.display_staff_id)
    return state, bar


def notation_context(score, event):
    state, bar = event_state(score, event)
    return {"display_staff_id": event.display_staff_id, "clef_shape": state.clef_shape,
        "clef_line": state.clef_line, "key_fifths": state.key_fifths,
        "meter_count": bar.meter_count, "meter_unit": bar.meter_unit,
        "ottava_octaves": 0, "transposition_semitones": state.transposition_semitones,
        "transposition_diatonic": state.transposition_diatonic,
        "written_pitch_is_display_pitch": True}


def accidental_decisions(score):
    from .notation import signature_alter
    tied = {r.note_ids[-1] for r in score.relations if r.kind == "tie"}
    memory, result = {}, {}
    for event in sorted(score.events, key=lambda e: (notation_position(score, e), e.voice_id, e.event_id)):
        state, bar = event_state(score, event)
        for note in event.notes:
            pitch = note.written_pitch
            context = event.anchor.region_id if isinstance(event.anchor, FreeRegionAnchor) else bar.local_bar_id
            key = (context, event.voice_id, event.display_staff_id, pitch.step, pitch.octave)
            prior = memory.get(key, signature_alter(pitch.step, state.key_fifths))
            visible = note.accidental_display in {"force", "cautionary"} or (note.note_id not in tied and prior != pitch.alter)
            result[note.note_id] = {-2: "ff", -1: "f", 0: "n", 1: "s", 2: "ss"}[pitch.alter] if visible else None
            if note.note_id not in tied:
                memory[key] = pitch.alter
    return result


def validate_document(score, engraving):
    document = engraving.temporal_document
    if (type(document) is not TemporalDocument or document.policy_id != "region-sync-document-v1"
            or document.column_semantics != ('nominal_time_columns_not_wall_time' if is_part_clock(score) else "shared_nominal_pulse") or engraving.systems
            or engraving.layout is not None or engraving.state_display is not None
            or engraving.profile != "modern_full_score_core_v1"
            or engraving.last_system_justification != "force_full_width"
            or (engraving.page_width, engraving.page_height) != (2100, 2970)
            or (engraving.font_id, engraving.font_family) != ("bravura", "Bravura")
            or engraving.score_id != score.score_id or engraving.semantic_sha256 != score.semantic_sha256):
        raise ValueError("TEMPORAL_DOCUMENT_BINDING")
    parts = tuple(p.part_id for p in score.parts)
    if document.selected_part_ids != parts and (len(document.selected_part_ids) != 1 or document.selected_part_ids[0] not in parts):
        raise ValueError("TEMPORAL_DOCUMENT_PARTS")
    if (len(document.windows) != len(score.temporal_domain.regions)
            or len({w.window_id for w in document.windows}) != len(document.windows)):
        raise ValueError("TEMPORAL_DOCUMENT_WINDOWS")
    full = document.selected_part_ids == parts
    for n, (window, region) in enumerate(zip(document.windows, score.temporal_domain.regions), 1):
        expected = tuple(b.local_bar_id for b in score.temporal_domain.local_bars
            if b.region_id == region.region_id and b.part_id in document.selected_part_ids)
        if (window.region_id != region.region_id or window.local_bar_ids != expected
                or window.system_number != n or window.page_number !=
                ((1 if n == 1 else 2) if is_free(score) and full else (n if full and not is_free(score) else 1))):
            raise ValueError("TEMPORAL_DOCUMENT_REGION_MEMBERSHIP")


def document_for(score, selected_part_ids=None):
    from .engraving import EngravingPlan
    parts = tuple(selected_part_ids or (p.part_id for p in score.parts))
    windows = tuple(RenderWindow(f"window_{score.score_id}_{n}", region.region_id,
        tuple(b.local_bar_id for b in score.temporal_domain.local_bars if b.region_id == region.region_id and b.part_id in parts),
        ((1 if n == 1 else 2) if is_free(score) and len(parts) == len(score.parts)
            else n if not is_free(score) and len(parts) > 1 else 1), n)
        for n, region in enumerate(score.temporal_domain.regions, 1))
    result = EngravingPlan(score.score_id, score.semantic_sha256, "bravura", "Bravura", (),
        temporal_document=TemporalDocument("region-sync-document-v1", parts, windows,
            'nominal_time_columns_not_wall_time' if is_part_clock(score) else 'shared_nominal_pulse'))
    result.validate(score)
    return result
