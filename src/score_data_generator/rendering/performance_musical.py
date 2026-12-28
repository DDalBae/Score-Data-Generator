"""Every selected pitched tone stays audited across navigation and multiRest.

Native printed repetition is retained as diagnostic bytes, not asserted as
authoritative playback. A source-derived linear view is loaded once into the
same toolkit for a strict ordinary metrical pitch/track/time check.
"""
import base64, hashlib
from dataclasses import replace
from score_data_generator.core.navigation import RepeatNavigation, playback_traversal
from .performed_pitch import verify_performed_pitch_evidence
from score_data_generator.core.nested_tuplets import has_nested_tuplets

SCHEMA = "omr_native_performance_musical_v1"


def _standard_projection_layout(layout):
    """Strip only TAB carrier choices from a private CMN pitch audit."""
    page = layout.layout.page_layout if layout.layout is not None else None
    names = ('tab_presentation', 'tab_tie_placement', 'tab_rest_placement')
    if page is None or not any(getattr(page, name, None) is not None for name in names):
        return layout
    return replace(layout, layout=replace(layout.layout,
        page_layout=replace(page, **dict.fromkeys(names))))


def needs_projection(score, engraving=None):
    if any(event.kind == "rhythm" for event in score.events):
        # A rhythm-only chart has no complete pitched native performance.
        return False
    from score_data_generator.core.tablature import is_tab_view
    controls = score.notation_controls
    if getattr(score, 'fingering_plan', None) is not None:
        # Printed digits add no MIDI responsibility or private native load.
        owned = {row['control_id'] for row in score.fingering_plan.as_mapping()['controls']}
        controls = tuple(control for control in controls if control.control_id not in owned)
    from score_data_generator.notation.sustain_carriers import selected as sustain_selected
    return bool(sustain_selected(engraving) or getattr(score.musical.instrument_techniques, "harmonics", ()) or score.navigation.repeats or score.navigation.endings or score.navigation.marks
        or getattr(score, 'ossia_plan', None) is not None
        or score.musical.measure_repeats is not None
        or score.musical.beat_repeats is not None
        or controls or score.grace_groups or getattr(score.view_projection, "kind", None) in {"compact_satb","ensemble_display"} or score.view_projection is not None and
        any(t.kind == "multi_rest" for t in score.view_projection.printed_tokens) or is_tab_view(score)
        or has_nested_tuplets(score))


def projection(score, engraving):
    if any(event.kind == "rhythm" for event in score.events):
        raise ValueError("UNRESOLVED_PITCH_REALIZATION")
    from score_data_generator.core.score_views import printed_measure_tokens
    from score_data_generator.core.engraving import EngravingPlan
    from score_data_generator.mei.general import write_general_mei
    layout = EngravingPlan.from_mapping(engraving) if type(engraving) is dict else engraving
    if layout.layout is not None and layout.layout.page_layout is not None and layout.layout.page_layout.sustain_notation is not None:
        layout = replace(layout, layout=replace(layout.layout,
            page_layout=replace(layout.layout.page_layout, sustain_notation=None)))
    # A single-guitar TAB sibling shows the complete unchanged source on a
    # six-line surface. Validate that public inverse before any private control
    # filtering; an ordinary part_001 relabel would invent an unsupported view.
    from score_data_generator.core.tablature import is_tab_view
    strategy = getattr(score, 'composition_strategy', None)
    if (is_tab_view(score) and strategy is not None
            and strategy.selection.policy_id == 'instrumental-section-strategy-v1'):
        score.validate()
        expected_source = score.view_projection.source_semantic_sha256
        restored = replace(score,
            staves=tuple(replace(staff, number=1, line_count=5,
                coordinate_policy='clef_diatonic_display_steps') for staff in score.staves),
            musical=replace(score.musical,
                tablature=replace(score.musical.tablature, view_kind='standard'),
                harmony_displays=(), view_projection=None))
        if restored.semantic_sha256 != expected_source:
            raise ValueError('PROCEDURAL_TAB_PRIVATE_SOURCE_BINDING')
        score = restored
        layout = _standard_projection_layout(layout)
    if getattr(score.view_projection, 'kind', None) == 'compact_satb':
        from score_data_generator.core.score import Score
        from score_data_generator.core.grouped_layout import grouped_time_layout
        from score_data_generator.dataset.compact_satb import validate_compact_source
        # Rebind the full original expression graph before private filtering.
        score = Score.from_mapping(validate_compact_source(score.as_mapping()))
        layout = replace(layout, layout=replace(layout.layout, time_control_layout=grouped_time_layout(score)))
    if getattr(score.view_projection,'kind',None)=='ensemble_display':
        from score_data_generator.dataset.ensemble_display import validate_projection
        validate_projection(score.as_mapping())
        score=replace(score,musical=replace(score.musical,view_projection=None))
        # Printed condensed neighbours no longer apply to this ordinary
        # performance audit. Reconstruct its source-owned text lanes too.
        from score_data_generator.core.grouped_layout import grouped_time_layout
        layout=replace(layout,layout=replace(layout.layout,time_control_layout=grouped_time_layout(score)))
    if getattr(score.view_projection, 'cue_overlay', None) is not None:
        # The public source contains references, never performed donor events.
        # Restore its ordinary sibling view before this private input removes
        # expression controls or changes rest compression.
        from score_data_generator.notation.part_cue_overlay import validate_view
        validate_view(score.as_mapping())
        selection = score.view_projection.cue_overlay.as_mapping()['selection']
        view = replace(score.view_projection, cue_overlay=None,
            view_id=f"part_{selection['target_part_index']:03d}")
        score = replace(score, musical=replace(score.musical, view_projection=view))
        view = replace(view, printed_tokens=printed_measure_tokens(score, view.view_id,
            compress_rests=view.multi_rest_policy != 'disabled'))
        score = replace(score, musical=replace(score.musical, view_projection=view))
    if getattr(score, 'piano_display_plan', None) is not None:
        # Restore the verified musical display before peeling the unchanged
        # fingering/hand annotations. The public printed graph stays intact.
        from score_data_generator.core.score import Score
        from score_data_generator.notation.piano_display import origin_source
        score = Score.from_mapping(origin_source(score.as_mapping()))
        page = layout.layout.page_layout if layout.layout is not None else None
        if page is not None:
            layout = replace(layout, layout=replace(layout.layout,
                page_layout=replace(page, piano_display=None)))
        layout = replace(layout, score_id=score.score_id)
    if getattr(score, 'fingering_plan', None) is not None:
        from score_data_generator.core.score import Score
        from score_data_generator.notation.fingering_plan import origin_source
        score = Score.from_mapping(origin_source(score.as_mapping()))
        page = layout.layout.page_layout if layout.layout is not None else None
        if page is not None:
            layout = replace(layout, layout=replace(layout.layout,
                page_layout=replace(page, fingering=None)))
        layout = replace(layout, score_id=score.score_id)
    if getattr(score, 'piano_hand_plan', None) is not None:
        # Hand annotations do not change this existing metrical projection or
        # cause a new native load. Peel their validated identity before the
        # ordinary projection changes any expression controls.
        from score_data_generator.core.score import Score
        from score_data_generator.notation.piano_hand_plan import origin_source
        score = Score.from_mapping(origin_source(score.as_mapping()))
        page = layout.layout.page_layout if layout.layout is not None else None
        if page is not None:
            layout = replace(layout, layout=replace(layout.layout,
                page_layout=replace(page, piano_hands=None)))
        layout = replace(layout, score_id=score.score_id)
    if score.ossia_plan is not None:
        # Printed alternatives are not simultaneous performers. The private
        # diagnostic projects the unchanged default body only.
        from dataclasses import asdict
        from score_data_generator.contracts import canonical_sha256
        from score_data_generator.notation.ossia import STAGE, validate_source
        validate_source(score.as_mapping())
        if score.musical.composition is not None:
            composition=score.musical.composition
            stages=composition.resolved_music.stages
            if not stages or asdict(stages[-1]) != {**STAGE,
                    'requires':tuple(STAGE['requires']),'produces':tuple(STAGE['produces'])}:
                raise ValueError('OSSIA_PRIVATE_PROJECTION_STAGE')
            score=replace(score,musical=replace(score.musical,composition=replace(composition,
                resolved_music=replace(composition.resolved_music,stages=stages[:-1],
                    binding_sha256=canonical_sha256([asdict(stage) for stage in stages[:-1]])),
                resolved_presentation=replace(composition.resolved_presentation,ossia=None))))
        score = replace(score, ossia_plan=None)
        if score.family=='piano_grand_staff' and score.view_projection is not None:
            # This complete one-part view is the identical piano body. Its
            # ossia-only display selector has no private performance meaning.
            score=replace(score,musical=replace(score.musical,view_projection=None))
        elif getattr(score.view_projection, 'ossia_display', None) is not None:
            index=score.view_projection.source_part_ids.index(score.view_projection.selected_part_ids[0])+1
            view=replace(score.view_projection,ossia_display=None,view_id=f'part_{index:03d}')
            score=replace(score,musical=replace(score.musical,view_projection=view))
            view=replace(view,printed_tokens=printed_measure_tokens(score,view.view_id,
                compress_rests=view.multi_rest_policy!='disabled'))
            score=replace(score,musical=replace(score.musical,view_projection=view))
    value = replace(score, notation=replace(score.notation, navigation=RepeatNavigation(), controls=(), graces=()))
    distribution = score.musical.phrase_distribution is not None
    from score_data_generator.notation.sectional_form import selected_v2 as form_v2
    retained_expression = (score.composition_strategy is not None or distribution
        or form_v2(score.musical.grammar_plan.policy if score.musical.grammar_plan else None)
        or score.musical.beat_repeats is not None and score.musical.beat_repeats.policy.policy_id == 'previous-beat-repeat-v2')
    if retained_expression:
        # Its compiled expression plan is a required source responsibility.
        # Keep that validated typed graph; omit only its printed controls from
        # the private metrical XML below, never from the public source.
        score.validate()
        value = replace(value, notation=replace(value.notation, controls=score.notation_controls))
    from score_data_generator.core.polyphony import METER_POLYPHONY_POLICY
    polyphony=getattr(value.musical,"polyphony",None)
    meter_policy=polyphony is not None and polyphony.policy.policy_id in {METER_POLYPHONY_POLICY, "sustained-piano-polyphony-v3"}
    context_symbols = getattr(score.musical_notation, 'symbol_plan', None) is not None
    if meter_policy or context_symbols:
        # Retain the full verified source receipt in this typed audit graph.
        # Only the private MIDI input omits its explicitly unmeasured graces.
        score.validate()
        value=replace(value,notation=replace(value.notation,graces=score.grace_groups))
    if score.musical.instrument_techniques is not None and not retained_expression:
        # Technique ink and state remain on the original source. The private
        # ordinary metrical projection deliberately makes no bowing claims.
        # A retained expression graph must retain its matching typed bow IDs
        # until exact control IDs are omitted from the private XML below.
        value = replace(value, musical=replace(value.musical,
            instrument_techniques=replace(value.musical.instrument_techniques, bowing_control_ids=())))
    from score_data_generator.core.tablature import is_tab_view
    if is_tab_view(score):
        # Pinned TAB playback is not the source pitch authority. Reuse the
        # established independent CMN projection and audit every source leaf.
        part_index = score.view_projection.source_part_ids.index(score.parts[0].part_id) + 1
        view = replace(score.view_projection, view_id=f"part_{part_index:03d}")
        value = replace(value, staves=tuple(replace(s, line_count=5, coordinate_policy="clef_diatonic_display_steps") for s in value.staves),
            musical=replace(value.musical, tablature=replace(value.musical.tablature, view_kind="standard"), view_projection=view))
        layout = _standard_projection_layout(layout)
    if not retained_expression and score.musical_notation is not None and score.musical_notation.policy_id == "common-pitched-notation-v1":
        # The internal metrical projection deliberately has no expression
        # controls. Retaining their request would assert missing attachments;
        # the original source remains the authority for those printed marks.
        if score.musical.composition is not None:
            # A selected composable declaration is intentionally nonempty.
            # Validate its real source, then remove only that printed layer
            # and its causal stage from this private ordinary-MIDI input.
            # No public request, source control, event or time is rewritten.
            from dataclasses import asdict
            from score_data_generator.contracts import canonical_sha256
            score.validate()
            composition = value.musical.composition
            stages = tuple(stage for stage in composition.resolved_music.stages
                if stage.stage_id != "expressions")
            resolved = replace(composition.resolved_music, stages=stages,
                binding_sha256=canonical_sha256([asdict(stage) for stage in stages]))
            value = replace(value, musical=replace(value.musical, notation=None,
                composition=replace(composition, resolved_music=resolved)))
            if score.musical_notation.grace_selection is not None:
                # Only the private metrical audit drops this explicitly printed
                # annotation with its declaration. The base phrase plan is unchanged.
                value = replace(value, notation=replace(value.notation, graces=()))
            if polyphony is not None and polyphony.policy.policy_id == "sustained-piano-polyphony-v3":
                # This private graph no longer selects common printed notation.
                # Its fixed quarter tempo uses the existing ordinary display
                # contract; IDs, anchors, BPM and metrical music are unchanged.
                # The original public source retains its explicit glyph policy.
                from score_data_generator.core.metronome import DISPLAY_POLICY
                if any((c.beat_unit, c.beat_dots) != (4, 0)
                       or c.display_policy != DISPLAY_POLICY
                       or c.metronome_quarter_bpm != c.metronome_bpm
                       for c in value.time_controls):
                    raise ValueError("PHRASE_PIANO_PRIVATE_QUARTER_TEMPO_REQUIRED")
                value = replace(value, grouping=replace(value.grouping,
                    time_controls=tuple(replace(c, display_policy="native_metrend_quarter_glyph_v1")
                        for c in value.time_controls)))
            part_plan = getattr(getattr(score.musical.grammar_plan, "policy", None), "part_rhythm_plan", None)
            form = getattr(getattr(score.musical.grammar_plan, "policy", None), "section_form", None)
            if (part_plan is not None or form is not None) and value.view_projection is not None:
                # The original written part keeps its expression/display graph.
                # This private expression-free MIDI view uses the existing
                # hidden-symbol view policy; all pitches and times stay intact.
                if any(h.display for h in score.harmonies):
                    raise ValueError("PART_RHYTHM_PRIVATE_PROJECTION_REQUIRES_HIDDEN_HARMONY")
                value = replace(value, musical=replace(value.musical, harmony_displays=(),
                    view_projection=replace(value.view_projection,
                        harmony_policy="concert_symbols_hidden_on_transposing_written_part")))
        else:
            request = replace(score.musical_notation, targets=(), joints=(), spans=(), fingering=None, attachments=(), occurrence_plan=None)
            value = replace(value, musical=replace(value.musical, notation=request))
    if value.view_projection is not None:
        value = replace(value, musical=replace(value.musical, view_projection=replace(value.view_projection, multi_rest_policy='disabled', printed_tokens=printed_measure_tokens(value, value.view_projection.view_id, compress_rests=False))))
    layout = replace(layout, semantic_sha256=value.semantic_sha256)
    mei=write_general_mei(value, layout, expand_measure_repeats=True, expand_beat_repeats=True,
                          metrical_playback=True)
    if retained_expression:
        mei = _omit_private_expression_controls(mei, value.notation_controls,
            contextual=getattr(getattr(value.musical_notation,'expression_plan',None),'policy_id',None) in ('strategy-context-expression-v1','strategy-context-expression-v2','strategy-capability-expression-v1'),
            resources=getattr(getattr(value.musical_notation,'expression_plan',None),'policy_id',None)=='strategy-capability-expression-v1', symbols=context_symbols)
    if meter_policy or context_symbols:
        from .performance_graces import omit_private_grace_groups
        mei=omit_private_grace_groups(mei,value.grace_groups)
    from score_data_generator.mei.nested_tuplets import metrical_tuplet_projection
    mei = metrical_tuplet_projection(mei, value)
    from score_data_generator.mei.harmonics import omit_touch_references
    mei = omit_touch_references(value, mei)
    return value, mei


def _omit_private_expression_controls(payload, controls, *, contextual=False, resources=False, symbols=False):
    """Strip exact source control IDs from a private MIDI input, not its notes."""
    from xml.etree import ElementTree as ET
    from score_data_generator.notation.registry import control_spec
    key = "{http://www.w3.org/XML/1998/namespace}id"
    expected = {c.control_id: control_spec(c.kind, c.value).mei_tag for c in controls}
    rolls = {c.control_id:c for c in controls if (c.kind,c.value)==('tremolo_single','unmeasured')
        or resources and (c.kind,c.value)==('tremolo_single','measured')}
    if len(expected) != len(controls) or any(c.kind not in {"dynamic", "hairpin", "articulation"}
            and c.control_id not in rolls and not (contextual and (c.kind,c.value) in
                {('breath','comma'),('pedal','span')}) and not (resources and (c.kind,c.value) in
                {('fermata','normal'),('ornament','trill'),('ornament','turn'),('ornament','mordent')}) and not (symbols and (c.kind,c.value) in {('glissando','straight'),('arpeggio','up'),('arpeggio','down')} and (c.control_id.startswith('auto_symbol_') or c.occurrence and c.occurrence.occurrence_id.startswith('auto_symbol_'))) for c in controls):
        raise ValueError("PRIVATE_EXPRESSION_SOURCE_IDS")
    root = ET.fromstring(payload)
    found = set()
    for parent in root.iter():
        for child in list(parent):
            identity = child.get(key)
            if identity not in expected:
                continue
            if identity in found or child.tag.rsplit("}", 1)[-1] != expected[identity]:
                raise ValueError("PRIVATE_EXPRESSION_XML_SOURCE_IDS")
            if identity in rolls:
                # An unmeasured roll wraps one unchanged metrical event. Keep
                # its exact note/chord subtree; do not synthesize extra attacks.
                members = list(child)
                if (len(members) != 1 or members[0].tag.rsplit('}',1)[-1] not in {'note','chord'}
                        or (members[0].get(key),) != rolls[identity].event_ids):
                    raise ValueError('PRIVATE_ROLL_EVENT_OWNER')
                parent.insert(list(parent).index(child),members[0])
            elif list(child):
                raise ValueError("PRIVATE_EXPRESSION_XML_SOURCE_IDS")
            found.add(identity)
            parent.remove(child)
    if found != set(expected):
        raise ValueError("PRIVATE_EXPRESSION_XML_SOURCE_IDS")
    # The pinned native importer requires the original default MEI namespace,
    # not ElementTree's equivalent ns0-prefixed serialization.
    ET.register_namespace("", "http://www.music-encoding.org/ns/mei")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def audit_musical_performance(toolkit, score, engraving, load_data):
    from .performance_grouped import _scope, _unpitched
    scope = _scope(score)
    printed = toolkit.renderToMIDI()
    projected, mei = projection(score, engraving)
    if load_data(mei.decode("utf-8")) is False:
        raise ValueError("NATIVE_MUSICAL_METRICAL_PROJECTION_LOAD_FAILED")
    midi = toolkit.renderToMIDI()
    values = {n.note_id: toolkit.getMIDIValuesForElement(n.note_id)
        for e in score.events if e.semantic_staff_id in scope for n in e.notes}
    strict = verify_performed_pitch_evidence(projected, base64.b64decode(midi, validate=True), values, pitched_staff_scope=scope)
    report = {"schema_version": SCHEMA, "passed": True, "pitched": strict, "pitched_staff_ids": sorted(scope),
        "unpitched": _unpitched(score), "midi_base64": midi, "element_values": values,
        "printed_midi_base64": printed, "projection_mei_sha256": hashlib.sha256(mei).hexdigest(),
        "projection_score_sha256": projected.semantic_sha256, "traversal": playback_traversal(score),
        "navigation_realization": "NOT_COMPUTED_NATIVE_JUMP_AND_REPEAT_REALIZATION",
        "expressive_timing": {"status": "NOT_COMPUTED", "time_control_ids": [c.control_id for c in score.time_controls]}}
    from score_data_generator.core.tablature import is_tab_view
    if score.musical.measure_repeats is not None:
        report["measure_repeat_playback"] = "NOT_COMPUTED_PRINTED_MRPT_SOURCE_EVENTS_AUDITED_BY_EXPANDED_METRICAL_PROJECTION"
    if score.musical.beat_repeats is not None:
        report["beat_repeat_playback"] = "NOT_COMPUTED_PRINTED_BEATRPT_SOURCE_EVENTS_AUDITED_BY_EXPANDED_METRICAL_PROJECTION"
    if is_tab_view(score):
        report["tablature_playback"] = "NOT_COMPUTED_NATIVE_TAB_PLAYBACK_SOURCE_PITCH_AUDITED_WITH_STANDARD_PROJECTION"
    if has_nested_tuplets(score):
        report["nested_tuplet_playback"] = "NOT_COMPUTED_PRINTED_NESTING_SOURCE_TIMING_AUDITED_BY_FLAT_METRICAL_PROJECTION"
    return verify_musical_performance(score, engraving, report)


def verify_musical_performance(score, engraving, report):
    from .performance_grouped import _scope, _unpitched
    from .performed_pitch import midi_note_events
    expected_keys = {"schema_version", "passed", "pitched", "pitched_staff_ids", "unpitched", "midi_base64", "element_values",
        "printed_midi_base64", "projection_mei_sha256", "projection_score_sha256", "traversal", "navigation_realization", "expressive_timing"}
    from score_data_generator.core.tablature import is_tab_view
    if score.musical.measure_repeats is not None:
        expected_keys.add("measure_repeat_playback")
        if report.get("measure_repeat_playback") != "NOT_COMPUTED_PRINTED_MRPT_SOURCE_EVENTS_AUDITED_BY_EXPANDED_METRICAL_PROJECTION":
            raise ValueError("MEASURE_REPEAT_PLAYBACK_SCOPE_MISMATCH")
    if score.musical.beat_repeats is not None:
        expected_keys.add("beat_repeat_playback")
        if report.get("beat_repeat_playback") != "NOT_COMPUTED_PRINTED_BEATRPT_SOURCE_EVENTS_AUDITED_BY_EXPANDED_METRICAL_PROJECTION":
            raise ValueError("BEAT_REPEAT_PLAYBACK_SCOPE_MISMATCH")
    if is_tab_view(score):
        expected_keys.add("tablature_playback")
        if report.get("tablature_playback") != "NOT_COMPUTED_NATIVE_TAB_PLAYBACK_SOURCE_PITCH_AUDITED_WITH_STANDARD_PROJECTION":
            raise ValueError("TAB_PLAYBACK_SCOPE_MISMATCH")
    if has_nested_tuplets(score):
        expected_keys.add("nested_tuplet_playback")
        if report.get("nested_tuplet_playback") != "NOT_COMPUTED_PRINTED_NESTING_SOURCE_TIMING_AUDITED_BY_FLAT_METRICAL_PROJECTION":
            raise ValueError("NESTED_PLAYBACK_SCOPE_MISMATCH")
    if set(report) != expected_keys or report["schema_version"] != SCHEMA or report["passed"] is not True:
        raise ValueError("INVALID_MUSICAL_NATIVE_PERFORMANCE_REPORT")
    projected, mei = projection(score, engraving)
    scope = _scope(score)
    expected = verify_performed_pitch_evidence(projected, base64.b64decode(report["midi_base64"], validate=True),
        report["element_values"], pitched_staff_scope=scope)
    printed = base64.b64decode(report["printed_midi_base64"], validate=True)
    if getattr(score.view_projection, 'cue_overlay', None) is not None:
        # The selected ordinary, linear reference view also proves the native
        # midiNoCue request from its actual retained note-on stream. Donor
        # references are absent from this source's performed events.
        verify_performed_pitch_evidence(score, printed, report['element_values'], pitched_staff_scope=scope,
            printed_ossia=score.ossia_plan is not None)
    else:
        midi_note_events(printed)
    if (report["pitched"] != expected or report["pitched_staff_ids"] != sorted(scope) or report["unpitched"] != _unpitched(score)
            or report["projection_mei_sha256"] != hashlib.sha256(mei).hexdigest()
            or report["projection_score_sha256"] != projected.semantic_sha256 or report["traversal"] != playback_traversal(score)
            or report["navigation_realization"] != "NOT_COMPUTED_NATIVE_JUMP_AND_REPEAT_REALIZATION"
            or report["expressive_timing"] != {"status": "NOT_COMPUTED", "time_control_ids": [c.control_id for c in score.time_controls]}):
        raise ValueError("MUSICAL_NATIVE_PERFORMANCE_EVIDENCE_MISMATCH")
    return report
