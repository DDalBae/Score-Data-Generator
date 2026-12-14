"""Explicit part projection and ordered print tokens over immutable source music.

Semantic measures and silence events remain complete. A printed multiRest is
one token with one native carrier per selected staff, never an enlarged event.
"""
from dataclasses import dataclass, field, replace
from fractions import Fraction
from .harmony_display import POLICIES, harmony_display, is_displayed
from .part_cues import PartCueOverlay
from .ossia import OssiaDisplay
from .ensemble_context import EnsembleDisplay


@dataclass(frozen=True, slots=True)
class PrintedMeasureToken:
    token_id: str
    kind: str
    source_measure_ids: tuple[str, ...]
    source_measure_numbers: tuple[int, ...]
    source_measure_durations: tuple[Fraction, ...]
    source_event_ids: tuple[str, ...]
    staff_ids: tuple[str, ...]
    duration: Fraction

    @property
    def measure_count(self):
        return len(self.source_measure_ids)


@dataclass(frozen=True, slots=True)
class ScoreView:
    view_id: str
    source_score_id: str
    source_semantic_sha256: str
    source_part_ids: tuple[str, ...]
    selected_part_ids: tuple[str, ...]
    source_staff_numbers: tuple[tuple[str, int], ...]
    printed_tokens: tuple[PrintedMeasureToken, ...]
    inherited_control_ids: tuple[str, ...]
    page_count: int
    kind: str = "part_view"
    written_policy: str = "written"
    multi_rest_policy: str = "complete_part_silence_2_to_8_boundary_split_v1"
    harmony_policy: str = "concert_symbols_hidden_on_transposing_written_part"
    cue_overlay: PartCueOverlay | None = field(default=None, metadata={"omit_none": True})
    ossia_display: OssiaDisplay | None = field(default=None, metadata={"omit_none": True})
    ensemble_display: EnsembleDisplay | None = field(default=None, metadata={"omit_none": True})


def compression_boundaries(score):
    """A boundary measure stays individually printed on both sides of changes."""
    blocked = {s.measure_index for s in score.state_timeline if s.measure_index != 1 or s.onset}
    blocked.update(c.anchor.measure_index for c in score.time_controls)
    from score_data_generator.notation.tempo_timeline import CURVE_POLICY, validate_curve_source
    tempo = getattr(getattr(score, 'musical', None), 'tempo_timeline', None)
    if tempo is not None and tempo.policy_id == CURVE_POLICY:
        validate_curve_source(score)
        controls = {c.control_id: c for c in score.time_controls if c.kind == 'tempo'}
        for ramp in tempo.ramps:
            start = controls[ramp.start_control_id].anchor.measure_index
            end = controls[ramp.end_control_id].anchor.measure_index
            # Endpoint-free continuation fragments still need actual printed bars.
            blocked.update(range(start, end + 1))
    blocked.update(h.anchor.measure_index for h in score.harmonies if is_displayed(score, h))
    events = {e.event_id: e for e in score.events}
    for relation in (*score.relations, *score.notation_controls):
        members = [events[e] for e in relation.event_ids]
        if members:
            # Required endpoint-free fragments also prevent hiding their bars.
            blocked.update(range(min(e.measure_index for e in members), max(e.measure_index for e in members) + 1))
    blocked.update(events[g.anchor_event_id].measure_index for g in score.grace_groups)
    for repeat in score.navigation.repeats:
        blocked.update((repeat.start_measure, repeat.end_measure))
    for ending in score.navigation.endings:
        blocked.update((ending.start_measure, ending.end_measure))
    blocked.update(mark.measure_index for mark in score.navigation.marks)
    if score.ossia_plan is not None:
        for w in score.ossia_plan.windows:
            blocked.update(e.measure_index for a in w.alternatives for e in a.events)
    return blocked


def printed_measure_tokens(score, view_id, *, compress_rests=True, cue_overlay=None):
    blocked = compression_boundaries(score)
    if cue_overlay is not None or getattr(score.view_projection, 'cue_overlay', None) is not None:
        from score_data_generator.notation.part_cue_overlay import blocked_measures
        plan = cue_overlay if cue_overlay is not None else score.view_projection.cue_overlay
        blocked.update(blocked_measures(plan))
    local = {m.number: tuple(e for e in score.events if e.measure_index == m.number) for m in score.measures}
    silent = {m.number for m in score.measures if m.kind == "complete" and m.number not in blocked
        and len(local[m.number]) == len(score.voices)
        and {e.voice_id for e in local[m.number]} == {v.voice_id for v in score.voices}
        and all(e.kind == "mrest" and not e.notes and e.onset == 0 and e.duration == m.duration
            for e in local[m.number])}
    tokens, cursor = [], 0
    while cursor < len(score.measures):
        end = cursor + 1
        if compress_rests and score.measures[cursor].number in silent:
            while end < min(cursor + 8, len(score.measures)) and score.measures[end].number in silent:
                end += 1
        measures = score.measures[cursor:end]
        numbers = tuple(m.number for m in measures)
        tokens.append(PrintedMeasureToken(f"print_{score.score_id}_{view_id}_{numbers[0]:03d}",
            "multi_rest" if len(measures) > 1 else "measure", tuple(m.measure_id for m in measures),
            numbers, tuple(m.duration for m in measures),
            tuple(e.event_id for m in measures for e in local[m.number]),
            tuple(s.staff_id for s in score.staves), sum((m.duration for m in measures), Fraction(0))))
        cursor = end
    return tuple(tokens)


def _project_groups(source, selected):
    """Retain source group IDs and the full piano subtree; prune empty branches."""
    groups = {g.group_id: g for g in source.staff_groups}
    result = []
    def visit(group):
        members = tuple(s for s in group.staff_ids if s in selected)
        children = tuple(c for c in group.child_group_ids if visit(groups[c]))
        if not members and not children:
            return False
        result.append(replace(group, staff_ids=members, child_group_ids=children,
            symbol=group.symbol if len(members) > 1 or len(children) > 1 else "none"))
        return True
    visit(next(g for g in groups.values() if g.parent_group_id is None))
    by_id = {g.group_id: g for g in result}
    return tuple(by_id[g.group_id] for g in source.staff_groups if g.group_id in by_id)


def _projection_changes(source, part_index, harmony_policy="concert_symbols_hidden_on_transposing_written_part"):
    part = source.parts[part_index - 1]
    staves = tuple(replace(s, number=n) for n, s in enumerate(
        (s for s in source.staves if s.part_id == part.part_id), 1))
    staff_ids = {s.staff_id for s in staves}
    voices = tuple(v for v in source.voices if v.part_id == part.part_id)
    events = tuple(e for e in source.events if e.voice_id in {v.voice_id for v in voices})
    event_ids = {e.event_id for e in events}
    def selected_relation(row):
        ids = set(row.event_ids)
        if ids & event_ids and not ids <= event_ids:
            raise ValueError("VIEW_CROSS_PART_RELATION_NOT_SUPPORTED")
        return ids <= event_ids and row.staff_id in staff_ids
    inherited, controls, harmonies = [], [], []
    for control in source.time_controls:
        if control.scope == "global" or control.anchor.part_id == part.part_id:
            if control.anchor.staff_id not in staff_ids:
                inherited.append(control.control_id)
                control = replace(control, anchor=replace(control.anchor,
                    part_id=part.part_id, staff_id=staves[0].staff_id))
            controls.append(control)
    for harmony in source.harmonies:
        if harmony.scope == "global" or harmony.anchor.part_id == part.part_id:
            if harmony.anchor.staff_id not in staff_ids:
                harmony = replace(harmony, anchor=replace(harmony.anchor,
                    part_id=part.part_id, staff_id=staves[0].staff_id))
            if part.transposition_semitones and harmony_policy not in POLICIES:
                harmony = replace(harmony, display=False)
            harmonies.append(harmony)
    techniques = source.musical.instrument_techniques
    if techniques is not None:
        selected_controls = {c.control_id for c in source.notation_controls if selected_relation(c)}
        techniques = replace(techniques, states=tuple(c for c in techniques.states if c.anchor.part_id == part.part_id),
            bowing_control_ids=tuple(i for i in techniques.bowing_control_ids if i in selected_controls))
        if hasattr(techniques, "harmonics"):
            techniques = replace(techniques, harmonics=tuple(h for h in techniques.harmonics if h.part_id == part.part_id))
        if getattr(techniques,"double_stops",None) is not None:
            techniques=replace(techniques,double_stops=tuple(d for d in techniques.double_stops if d.part_id==part.part_id))
    interaction = source.musical.ensemble_interaction
    if interaction is not None:
        from .ensemble_interaction import project_feature
        interaction = project_feature(interaction, source.score_id, source.semantic_sha256, (part.part_id,))
    repeats = source.musical.measure_repeats
    if repeats is not None and repeats.policy.policy_id == 'previous-measure-repeat-v2':
        repeats = replace(repeats, repeats=tuple(r for r in repeats.repeats if r.part_id == part.part_id))
    beat_repeats = source.musical.beat_repeats
    if beat_repeats is not None and beat_repeats.policy.policy_id == 'previous-beat-repeat-v2':
        beat_repeats = replace(beat_repeats,
            repeats=tuple(r for r in beat_repeats.repeats if r.part_id == part.part_id))
    return dict(parts=(part,), staves=staves, voices=voices, events=events,
        state_timeline=tuple(s for s in source.state_timeline if s.staff_id in staff_ids),
        relations=tuple(r for r in source.relations if selected_relation(r)),
        notation=replace(source.notation,
            controls=tuple(c for c in source.notation_controls if selected_relation(c)),
            graces=tuple(g for g in source.grace_groups if g.anchor_event_id in event_ids)),
        grouping=replace(source.grouping, staff_groups=_project_groups(source, staff_ids),
            time_controls=tuple(controls)),
        musical=replace(source.musical, harmonies=tuple(harmonies), instrument_techniques=techniques,
            measure_repeats=repeats, beat_repeats=beat_repeats,
            ensemble_interaction=interaction,
            harmony_displays=tuple(harmony_display(h, part, harmony_policy) for h in harmonies)
                if harmony_policy in POLICIES else ())), tuple(inherited)


def project_score(source, part_index, *, page_count=1, compress_rests=True, written_policy="written", harmony_policy=None,
                  notation_representation="standard", uncompressed_control=False, repeat_expanded_control=False, cue_overlay=None,
                  ossia_display=None):
    """Select one complete part; source IDs/pitches/time/navigation stay intact."""
    form = getattr(getattr(source.musical.grammar_plan, 'policy', None), 'section_form', None)
    page_limit = 16 if getattr(form, 'policy_id', None) == 'sectional-form-plan-v2' else 6 if form is not None else 4
    if (source.view_projection is not None or not source.profile.is_musical
            or type(part_index) is not int or not 1 <= part_index <= len(source.parts)
            or type(page_count) is not int or not 1 <= page_count <= page_limit
            or type(compress_rests) is not bool or written_policy != "written"
            or harmony_policy is not None and (source.musical_notation is None or harmony_policy not in POLICIES)
            or notation_representation not in {"standard", "tablature"} or type(uncompressed_control) is not bool
            or type(repeat_expanded_control) is not bool):
        raise ValueError("UNSUPPORTED_SCORE_VIEW_REQUEST")
    source.validate()
    policy = (harmony_policy or "written") if source.musical_notation else "concert_symbols_hidden_on_transposing_written_part"
    changes, inherited = _projection_changes(source, part_index, policy)
    view_id = f"part_{part_index:03d}"
    cue_plan = None
    if cue_overlay is not None:
        from score_data_generator.notation.part_cue_overlay import normalize, resolve, multi_page_context
        selection = normalize(cue_overlay)
        if (selection['target_part_index'] != part_index or notation_representation != 'standard'
                or uncompressed_control or repeat_expanded_control or page_count != 1 and not multi_page_context(source)):
            raise ValueError('PART_CUE_VIEW_REQUEST')
        view_id += '_cue'
        cue_plan = PartCueOverlay.from_mapping(resolve(source.as_mapping(), selection, view_id))
    if uncompressed_control:
        from score_data_generator.notation.part_silence import require_control_view
        if notation_representation!='standard':raise ValueError('PART_SILENCE_CONTROL_STANDARD_ONLY')
        view_id=require_control_view(source.as_mapping(),part_index,compressed=compress_rests)
    if repeat_expanded_control:
        from score_data_generator.notation.part_rhythm import require_repeat_control_view
        if uncompressed_control or notation_representation!='standard' or page_count!=1:
            raise ValueError('REPEAT_CONTROL_STANDARD_SINGLE_PAGE_ONLY')
        view_id=require_repeat_control_view(source.as_mapping(),part_index,compressed=compress_rests)
    if notation_representation == "tablature":
        if compress_rests:
            raise ValueError("TAB_MULTIREST_NOT_IMPLEMENTED")
        changes = _tab_projection_changes(changes)
        view_id = f"tab_{part_index:03d}"
    selected = replace(source, **changes)
    from score_data_generator.notation.ossia import projected_plan, view_id as ossia_view_id
    display = None if ossia_display is None else OssiaDisplay.from_mapping(ossia_display)
    if display is not None:
        if cue_overlay is not None or uncompressed_control or repeat_expanded_control or notation_representation!='standard':
            raise ValueError('OSSIA_VIEW_ALTERNATE_CONTROL_COLLISION')
        view_id = ossia_view_id(part_index,display.as_mapping())
    selected = replace(selected,ossia_plan=projected_plan(source,selected,ossia_display))
    projection = ScoreView(view_id, source.score_id, source.semantic_sha256,
        tuple(p.part_id for p in source.parts), tuple(p.part_id for p in selected.parts),
        tuple((s.staff_id, s.number) for s in source.staves if s.part_id == selected.parts[0].part_id),
        printed_measure_tokens(selected, view_id, compress_rests=compress_rests, cue_overlay=cue_plan), inherited, page_count,
        multi_rest_policy="complete_part_silence_2_to_8_boundary_split_v1" if compress_rests else "disabled",
        harmony_policy=policy, cue_overlay=cue_plan,ossia_display=display)
    selected = replace(selected, musical=replace(selected.musical, view_projection=projection))
    validate_view_projection(selected, source)
    selected.validate()
    return selected


def validate_view_projection(score, source=None):
    projection = score.view_projection
    if getattr(projection, 'kind', None)=='ensemble_display':
        from score_data_generator.dataset.ensemble_display import validate_projection
        validate_projection(score.as_mapping(),None if source is None else source.as_mapping())
        return {'status':'PASSED','view_id':projection.view_id,'multi_rest_count':0}
    form = getattr(getattr(score.musical.grammar_plan, 'policy', None), 'section_form', None)
    page_limit = 16 if getattr(form, 'policy_id', None) == 'sectional-form-plan-v2' else 6 if form is not None else 4
    if getattr(projection, "kind", None) == "compact_satb":
        from .compact_satb import validate_compact_satb
        return validate_compact_satb(score, source)
    if not isinstance(projection, ScoreView):
        raise ValueError("VIEW_PROJECTION_REQUIRED")
    if (projection.kind != "part_view" or projection.source_score_id != score.score_id
            or len(projection.source_semantic_sha256) != 64 or any(c not in "0123456789abcdef" for c in projection.source_semantic_sha256)
            or projection.written_policy != "written"
            or projection.harmony_policy not in (POLICIES if score.musical_notation else {"concert_symbols_hidden_on_transposing_written_part"})
            or type(projection.page_count) is not int or not 1 <= projection.page_count <= page_limit
            or projection.multi_rest_policy not in {"disabled", "complete_part_silence_2_to_8_boundary_split_v1"}
            or len(score.parts) != 1 or not 1 <= len(score.staves) <= (3 if score.ensemble_context is not None else 2)
            or projection.selected_part_ids != tuple(p.part_id for p in score.parts)
            or not set(projection.selected_part_ids) <= set(projection.source_part_ids)
            or len(set(projection.source_part_ids)) != len(projection.source_part_ids)):
        raise ValueError("INVALID_SCORE_VIEW_PROJECTION")
    part_index = projection.source_part_ids.index(score.parts[0].part_id) + 1
    from .tablature import is_tab_view
    tab_view = is_tab_view(score)
    expected_id=f"tab_{part_index:03d}" if tab_view else f"part_{part_index:03d}"
    if projection.ossia_display is not None:
        from score_data_generator.notation.ossia import view_id as ossia_view_id
        if tab_view or projection.cue_overlay is not None or score.ossia_plan is None:
            raise ValueError('OSSIA_VIEW_CONTEXT')
        if score.ossia_plan.display!=projection.ossia_display:
            raise ValueError('OSSIA_VIEW_DISPLAY_BINDING')
        expected_id=ossia_view_id(part_index,projection.ossia_display.as_mapping())
    if projection.cue_overlay is not None:
        from score_data_generator.notation.part_cue_overlay import validate_view, multi_page_context
        if type(projection.cue_overlay) is not PartCueOverlay:
            raise ValueError('PART_CUE_COMPONENT_TYPE')
        if tab_view or projection.page_count != 1 and not multi_page_context(score):
            raise ValueError('PART_CUE_VIEW_REQUEST')
        expected_id += '_cue'
        validate_view(score.as_mapping(), None if source is None else source.as_mapping())
    if projection.view_id.endswith('_uncompressed'):
        from score_data_generator.notation.part_silence import require_control_view
        if tab_view:raise ValueError('PART_SILENCE_CONTROL_STANDARD_ONLY')
        expected_id=require_control_view(score.as_mapping(),part_index,compressed=projection.multi_rest_policy!='disabled')
    if projection.view_id.endswith('_repeat_expanded'):
        from score_data_generator.notation.part_rhythm import require_repeat_control_view
        if tab_view or projection.page_count!=1:raise ValueError('REPEAT_CONTROL_STANDARD_SINGLE_PAGE_ONLY')
        expected_id=require_repeat_control_view(score.as_mapping(),part_index,compressed=projection.multi_rest_policy!='disabled')
    if (projection.view_id != expected_id
            or tuple(s for s, _ in projection.source_staff_numbers) != tuple(s.staff_id for s in score.staves)
            or any(type(n) is not int or n < 1 for _, n in projection.source_staff_numbers)
            or len(score.staves) > 1 and score.parts[0].instrument_id != "piano" and score.ensemble_context is None):
        raise ValueError("VIEW_SELECTED_PART_TOPOLOGY")
    expected = printed_measure_tokens(score, projection.view_id,
        compress_rests=projection.multi_rest_policy != "disabled")
    if projection.printed_tokens != expected:
        raise ValueError("VIEW_PRINT_TOKEN_SOURCE_TIME_OR_SILENCE_MISMATCH")
    if source is not None:
        if projection.source_semantic_sha256 != source.semantic_sha256 or projection.source_part_ids != tuple(p.part_id for p in source.parts):
            raise ValueError("VIEW_SOURCE_BINDING")
        changes, inherited = _projection_changes(source, part_index, projection.harmony_policy)
        if tab_view:
            changes = _tab_projection_changes(changes)
        from score_data_generator.notation.ossia import projected_plan
        changes['ossia_plan']=projected_plan(source,replace(source,**changes),
            None if projection.ossia_display is None else projection.ossia_display.as_mapping())
        if replace(score, musical=replace(score.musical, view_projection=None)) != replace(source, **changes) or projection.inherited_control_ids != inherited:
            raise ValueError("VIEW_REQUIRED_SOURCE_PROJECTION_MISMATCH")
    return {"status": "PASSED", "view_id": projection.view_id,
        "multi_rest_count": sum(t.kind == "multi_rest" for t in projection.printed_tokens)}


def _tab_projection_changes(changes):
    musical = changes["musical"]
    part = changes["parts"][0]
    if musical.tablature is None:
        raise ValueError("TAB_VIEW_REQUIRES_SOURCE_ASSIGNMENTS")
    setup = next((s for s in musical.tablature.setups if s.part_id == part.part_id), None)
    if setup is None or len(changes["staves"]) != 1:
        raise ValueError("TAB_VIEW_REQUIRES_ONE_STRING_STAFF")
    return {**changes, "staves": tuple(replace(s, line_count=len(setup.open_midi), coordinate_policy="tablature_string_lines") for s in changes["staves"]),
        "musical": replace(musical, tablature=replace(musical.tablature, view_kind="tablature"))}


def engraving_for_view(source_engraving, score, page_count=None, *, page_layout=None):
    from score_data_generator.core.layout import SystemLayout
    from .grouped_layout import grouped_time_layout
    from score_data_generator.mei.readability_hints import native_policy_for_score
    projection = score.view_projection
    validate_view_projection(score)
    pages = projection.page_count if page_count is None else page_count
    tokens = projection.printed_tokens
    if pages != projection.page_count or pages > len(tokens):
        raise ValueError("VIEW_PRINTED_PAGE_BUDGET")
    inherited = source_engraving.layout.page_layout if source_engraving.layout is not None else None
    if page_layout is not None:
        from .page_layout import PageLayout
        explicit = page_layout if isinstance(page_layout, PageLayout) else PageLayout.from_mapping(page_layout)
        # Repeated-instrument identity is inherited; layout and label visibility
        # are independently selected per view. A family tag is not authority to
        # rename a part, nor a reason to reject a typed page/visibility choice.
        if ((inherited is not None and inherited.part_labels is not None or explicit.part_labels is not None)
                and (inherited is None or explicit.part_labels != inherited.part_labels)):
            raise ValueError("PART_LABELS_VIEW_POLICY_MISMATCH")
        page_layout = explicit
    if page_layout is not None or inherited is not None:
        from .printable_layout import printable_engraving
        return printable_engraving(score, page_layout if page_layout is not None else inherited,
            pages, source_engraving.engraving_seed, source=source_engraving)
    systems = []
    per_system = 2 if projection.kind == "compact_satb" else 4
    for page in range(pages):
        local = tokens[len(tokens) * page // pages:len(tokens) * (page + 1) // pages]
        for offset in range(0, len(local), per_system):
            ordinal = len(systems) + 1
            systems.append(SystemLayout(f"sys_{score.score_id}_{projection.view_id}_{ordinal:03d}", ordinal,
                page + 1, tuple(n for token in local[offset:offset + per_system] for n in token.source_measure_numbers)))
    engraving = replace(source_engraving, semantic_sha256=score.semantic_sha256, systems=tuple(systems), layout=replace(source_engraving.layout, layout_decision=None, native_layout=None, local_visual=None, native_readability=native_policy_for_score(score), time_control_layout=grouped_time_layout(score)))
    engraving.validate(score)
    return engraving
