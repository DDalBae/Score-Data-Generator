"""Rational polyphonic timing, ownership and relation invariants for Core-v1."""

from __future__ import annotations
from fractions import Fraction
from score_data_generator.core.notation import active_state, notation_context
from score_data_generator.core.score import Score


def _unique(values: list[str], role: str) -> None:
    if len(values) != len(set(values)) or any(not value for value in values):
        raise ValueError("DUPLICATE_OR_EMPTY_" + role)


def validate_score(score: Score, *, expanded: bool = False) -> None:
    from score_data_generator.core.percussion import is_unpitched, validate_hit, PERCUSSION_FAMILIES
    from score_data_generator.core.topology import is_grouped
    percussion = is_unpitched(score)
    grouped = is_grouped(score)
    technique_hits = {}
    if percussion and getattr(score.percussion, 'technique_plan', None) is not None:
        from score_data_generator.notation.percussion_techniques import validate_source, expected_hit_map
        source = score.as_mapping()
        validate_source(source)
        technique_hits = expected_hit_map(source)
    tuplet_ratios = {(3, 2), (5, 4), (6, 4)} if expanded else {(3, 2), (5, 4)}
    if score.musical is not None and score.musical.grammar_plan is not None:
        tuplet_ratios.update({(7, 4), (9, 8)})
        nested = getattr(score.musical.grammar_plan.policy, "nested_tuplet", None)
        if nested is not None:
            from .nested_tuplets import combined_ratio
            tuplet_ratios.add(combined_ratio(nested))
        metric = getattr(score.musical.grammar_plan.policy, "metric_rhythm", None)
        if metric is not None:
            from score_data_generator.notation.rational_tuplets import selected as rational_selected, leaf_ratios
            if rational_selected(metric):
                tuplet_ratios.update(leaf_ratios(metric))
            for window in metric.windows:
                tuplet_ratios.add(window.ratio)
                if window.inner_ratio is not None:
                    tuplet_ratios.add(tuple(a * b for a, b in zip(window.ratio, window.inner_ratio)))
    if not all(isinstance(value, str) and value for value in (score.score_id, score.document_id, score.input_plan_id)):
        raise ValueError("INVALID_SCORE_IDENTITY")
    if type(score.seed) is not int or score.split not in {"train", "validation", "test"}:
        raise ValueError("INVALID_SCORE_SEED_OR_SPLIT")
    if score.family not in {"single_staff_melodic", "piano_grand_staff", "chamber_score"} and not (
            expanded and (score.family == "vocal_solo" and score.profile.value == "vocal"
                or percussion and score.family in PERCUSSION_FAMILIES
                or grouped and score.family in {"piano_vocal", "choir_satb_open", "ensemble_score_bounded"}
                or grouped and score.family == "lead_sheet" and score.profile.is_musical)):
        raise ValueError("UNSUPPORTED_SCORE_FAMILY")
    if score.accidental_policy != "per_voice_display_staff_octave_bar_v1":
        raise ValueError("UNSUPPORTED_ACCIDENTAL_POLICY")
    for values, role in ((score.parts, "part_id"), (score.staves, "staff_id"),
        (score.voices, "voice_id"), (score.events, "event_id"), (score.relations, "relation_id"),
        (score.state_timeline, "state_id"), (score.measures, "measure_id")):
        _unique([getattr(item, role) for item in values], role.upper())
    _unique([event.source_event_id for event in score.events], "SOURCE_EVENT")
    _unique([note.note_id for event in score.events for note in event.notes], "NOTE")
    _unique([event.event_id for event in score.events]
        + [note.note_id for event in score.events if event.kind != "note" for note in event.notes]
        + [item.measure_id for item in score.measures]
        + [item.state_id for item in score.state_timeline]
        + [item.relation_id for item in score.relations], "MEI_SOURCE_ID")
    parts = {part.part_id: part for part in score.parts}
    staves = {staff.staff_id: staff for staff in score.staves}
    voices = {voice.voice_id: voice for voice in score.voices}
    measures = {measure.number: measure for measure in score.measures}
    events = {event.event_id: event for event in score.events}
    notes = {note.note_id: (event, note) for event in score.events for note in event.notes}
    if not events or not voices or tuple(measures) != tuple(range(1, len(measures) + 1)):
        raise ValueError("EMPTY_OR_UNORDERED_SCORE")
    expected_staff_count = {"single_staff_melodic": {1}, "piano_grand_staff": {2}, "chamber_score": {3, 4}, "vocal_solo": {1}, "drumset": {1}, "percussion_single_line": {1}}
    if not grouped and len(staves) not in expected_staff_count[score.family]:
        raise ValueError("FAMILY_STAFF_TOPOLOGY_MISMATCH")
    if not grouped and len(parts) != (len(staves) if score.family == "chamber_score" else 1):
        raise ValueError("FAMILY_PART_TOPOLOGY_MISMATCH")
    if any(staff.part_id not in parts for staff in score.staves):
        raise ValueError("STAFF_PART_OWNERSHIP")
    if any(voice.semantic_staff_id not in staves for voice in score.voices):
        raise ValueError("VOICE_STAFF_OWNERSHIP")
    if set(staff.part_id for staff in score.staves) != set(parts):
        raise ValueError("UNUSED_PART")
    if set(voice.semantic_staff_id for voice in score.voices) != set(staves):
        raise ValueError("STAFF_WITHOUT_VOICE")
    if any(voice.number < 1 or voice.stem_direction not in {None, "up", "down"} for voice in score.voices):
        raise ValueError("INVALID_VOICE_NOTATION")
    if tuple(staff.number for staff in score.staves) != tuple(range(1, len(staves) + 1)):
        raise ValueError("STAFF_ORDER")
    _unique([f"{voice.semantic_staff_id}:{voice.number}" for voice in score.voices], "LAYER_NUMBER")
    for staff in score.staves:
        initial = active_state(score, staff.staff_id, 1)
        if (initial.measure_index, initial.onset) != (1, Fraction(0)):
            raise ValueError("MISSING_INITIAL_STATE")
        if not grouped and staff.line_count != (1 if percussion and score.family == "percussion_single_line" else 5):
            raise ValueError("NOT_IMPLEMENTED_NON_FIVE_LINE_STAFF")
    for state in score.state_timeline:
        if state.staff_id not in staves or state.measure_index not in measures:
            raise ValueError("STATE_OWNERSHIP")
        if state.onset != 0 and not expanded:
            raise ValueError("NOT_IMPLEMENTED_MIDMEASURE_STATE_CHANGE")
        staff_unpitched = percussion or getattr(staves[state.staff_id], "sound_kind", None) == "unpitched"
        if state.clef_shape not in ({"perc"} if staff_unpitched else {"G", "F", "C"}) or not 1 <= state.clef_line <= staves[state.staff_id].line_count:
            raise ValueError("UNSUPPORTED_CLEF")
        if not -7 <= state.key_fifths <= 7 or state.meter_unit not in {2, 4, 8, 16} or state.meter_count < 1:
            raise ValueError("INVALID_NOTATION_STATE")
        part = parts[staves[state.staff_id].part_id]
        if score.ensemble_context is not None:
            from .ensemble_context import effective_part
            part = effective_part(part, score.ensemble_context.as_mapping()['selection'], state.measure_index, state.onset)
        if (state.transposition_semitones, state.transposition_diatonic) != (part.transposition_semitones, part.transposition_diatonic):
            raise ValueError("PART_STATE_TRANSPOSITION_MISMATCH")
    _unique([f"{state.staff_id}:{state.measure_index}:{state.onset}" for state in score.state_timeline], "STATE_TIME")
    for measure in score.measures:
        segmented = expanded and measure.kind == 'segmented'
        if segmented:
            from score_data_generator.notation.metric_segments import require_duration
            require_duration(score,measure)
        if measure.kind != "complete" and not (expanded and measure.kind == "pickup") and not segmented:
            raise ValueError("NOT_IMPLEMENTED_MEASURE_EXCEPTION:" + measure.kind)
        meters = {(active_state(score, staff.staff_id, measure.number).meter_count,
            active_state(score, staff.staff_id, measure.number).meter_unit) for staff in score.staves}
        if len(meters) != 1:
            raise ValueError("NOT_IMPLEMENTED_POLYMETER")
        for voice in score.voices:
            state = active_state(score, voice.semantic_staff_id, measure.number)
            nominal = Fraction(state.meter_count, state.meter_unit)
            if measure.duration != nominal and not (expanded and measure.kind == "pickup" and 0 < measure.duration < nominal) and not segmented:
                raise ValueError("METER_DURATION_MISMATCH")
            local = sorted((event for event in score.events if event.measure_index == measure.number
                and event.voice_id == voice.voice_id), key=lambda event: event.onset)
            cursor = Fraction(0)
            for event in local:
                if event.onset != cursor:
                    raise ValueError("VOICE_GAP_OR_OVERLAP:" + voice.voice_id)
                cursor += event.duration
            if cursor != measure.duration:
                raise ValueError("INCOMPLETE_VOICE_MEASURE:" + voice.voice_id)
    if percussion and any(r.kind not in {"beam", "tuplet", "dynamic", "hairpin"} for r in score.relations):
        raise ValueError("UNSUPPORTED_UNPITCHED_RELATION")
    if grouped and any(relation.kind in {"tie", "slur", "ottava"}
            and any(getattr(events.get(identity), "sound_kind", None) == "unpitched" for identity in relation.event_ids)
            for relation in score.relations):
        raise ValueError("UNPITCHED_RELATION_HAS_PITCH_SEMANTICS")
    _relations(score, events, notes, expanded=expanded)
    compact_view = getattr(score.view_projection, "kind", None) == "compact_satb"
    if compact_view:
        from .compact_satb import validate_compact_satb
        validate_compact_satb(score)
    for event in score.events:
        if event.measure_index not in measures or event.voice_id not in voices:
            raise ValueError("EVENT_TIME_OWNER")
        if event.semantic_staff_id != voices[event.voice_id].semantic_staff_id or event.display_staff_id not in staves:
            raise ValueError("EVENT_STAFF_OWNER")
        if staves[event.semantic_staff_id].part_id != staves[event.display_staff_id].part_id:
            if not compact_view:
                raise ValueError("CROSS_PART_DISPLAY_FORBIDDEN")
        duration = event.notated_duration
        if duration.base not in {1, 2, 4, 8, 16, 32, 64} or duration.dots not in {0, 1, 2}:
            raise ValueError("NOT_IMPLEMENTED_DURATION")
        if duration.tuplet_ratio not in {None, *tuplet_ratios}:
            raise ValueError("NOT_IMPLEMENTED_TUPLET_RATIO")
        contextual_rest = grouped and event.kind == "mrest"
        if contextual_rest:
            from score_data_generator.core.event_types import MeasureRest
            if (not isinstance(event, MeasureRest) or event.onset != 0 or event.duration != measures[event.measure_index].duration
                    or duration.base != 1 or duration.dots or duration.tuplet_ratio or event.beam_group_id or event.tuplet_group_id):
                raise ValueError("INVALID_CONTEXTUAL_FULL_MEASURE_REST")
        if event.duration <= 0 or not contextual_rest and event.duration != duration.effective:
            raise ValueError("NOTATED_EFFECTIVE_DURATION_MISMATCH")
        required_cardinality = {"note": 1, "rest": 0, "space": 0,
            **({'rhythm': 0} if score.rhythm_slash is not None else {}),
            **({"mrest": 0} if grouped else {})}.get(event.kind)
        if event.kind == "chord":
            if len(event.notes) < 2:
                raise ValueError("CHORD_CARDINALITY")
        elif required_cardinality is None or len(event.notes) != required_cardinality:
            raise ValueError("EVENT_NOTE_CARDINALITY")
        if event.kind == "note" and event.notes[0].note_id != event.event_id:
            raise ValueError("SINGLE_NOTE_EVENT_LEAF_ID_MISMATCH")
        if event.articulations:
            raise ValueError("NOT_IMPLEMENTED_GENERAL_ARTICULATION")
        event_unpitched = percussion or getattr(event, "sound_kind", None) == "unpitched"
        if grouped and getattr(event, "sound_kind", None) != staves[event.semantic_staff_id].sound_kind and not (
                score.rhythm_slash is not None and event.kind == 'rhythm'
                and event.sound_kind == 'unspecified' and staves[event.semantic_staff_id].sound_kind == 'pitched'):
            raise ValueError("GROUPED_EVENT_SOUND_KIND_OWNER")
        if event_unpitched:
            for hit in event.notes:
                validate_hit(hit, "percussion_single_line" if staves[event.semantic_staff_id].line_count == 1 else "drumset",
                             score.kit_map_id if score.profile.is_percussion else ("omr-bounded-drum-kit-tom-v2" if score.musical is not None and score.musical.rhythm_section is not None else "omr-bounded-drum-kit-v1"),
                             expected_hit=technique_hits.get(hit.note_id))
            continue
        if len({(n.written_pitch.step, n.written_pitch.octave) for n in event.notes}) != len(event.notes):
            raise ValueError("AMBIGUOUS_CHORD_UNISON")
        context = notation_context(score, event)
        for note in event.notes:
            pitch = note.written_pitch
            if pitch.step not in tuple("cdefgab") or not 0 <= pitch.octave <= 9 or pitch.alter not in {-2, -1, 0, 1, 2}:
                raise ValueError("INVALID_WRITTEN_PITCH")
            if note.accidental_display not in ({"auto", "force", "cautionary"} if expanded else {"auto", "force"}):
                raise ValueError("UNSUPPORTED_ACCIDENTAL_DISPLAY")
            from score_data_generator.notation.harmonics import offset as harmonic_offset
            sounding = pitch.midi + context["transposition_semitones"] + 12 * context["ottava_octaves"] + harmonic_offset(score, note.note_id)
            if note.sounding_midi != sounding or not 0 <= sounding <= 127:
                raise ValueError("SOUNDING_PITCH_STATE_MISMATCH")


def _relations(score, events, notes, *, expanded=False) -> None:
    tuplet_ratios = {(3, 2), (5, 4), (6, 4)} if expanded else {(3, 2), (5, 4)}
    if score.musical is not None and score.musical.grammar_plan is not None:
        tuplet_ratios.update({(7, 4), (9, 8)})
        nested = getattr(score.musical.grammar_plan.policy, "nested_tuplet", None)
        if nested is not None:
            from .nested_tuplets import combined_ratio
            tuplet_ratios.add(combined_ratio(nested))
        metric = getattr(score.musical.grammar_plan.policy, "metric_rhythm", None)
        if metric is not None:
            from score_data_generator.notation.rational_tuplets import selected as rational_selected, leaf_ratios
            if rational_selected(metric):
                tuplet_ratios.update(leaf_ratios(metric))
            for window in metric.windows:
                tuplet_ratios.add(window.ratio)
                if window.inner_ratio is not None:
                    tuplet_ratios.add(tuple(a * b for a, b in zip(window.ratio, window.inner_ratio)))
    membership = {"beam": {}, "tuplet": {}}
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    metric_context = metric_selected(getattr(score.musical, "grammar_plan", None).policy) if score.musical is not None and score.musical.grammar_plan is not None else False
    nested_ids = {r.relation_id for r in score.relations if hasattr(r, "parent_tuplet_id") or metric_context and r.kind == "tuplet"}
    if nested_ids or getattr(getattr(getattr(score.musical, "grammar_plan", None), "policy", None), "nested_tuplet", None) is not None:
        from score_data_generator.dataset.nested_tuplets import validate_nested_tuplets_source
        membership["tuplet"] = validate_nested_tuplets_source(score.as_mapping())
    for relation in score.relations:
        if relation.kind not in {"beam", "tuplet", "tie", "slur", "hairpin", "ottava", "dynamic"}:
            raise ValueError("UNSUPPORTED_RELATION:" + relation.kind)
        if not relation.event_ids or any(identity not in events for identity in relation.event_ids):
            raise ValueError("ORPHAN_RELATION")
        members = tuple(events[identity] for identity in relation.event_ids)
        if len(set(relation.event_ids)) != len(relation.event_ids):
            raise ValueError("DUPLICATE_RELATION_MEMBER")
        if relation.note_ids and any(identity not in notes for identity in relation.note_ids):
            raise ValueError("ORPHAN_NOTE_RELATION")
        if relation.staff_id not in {staff.staff_id for staff in score.staves}:
            raise ValueError("RELATION_STAFF_OWNERSHIP")
        if relation.voice_id is not None and relation.voice_id not in {voice.voice_id for voice in score.voices}:
            raise ValueError("RELATION_VOICE_OWNERSHIP")
        if relation.kind != "beam" and (relation.beam_levels or relation.breaks):
            raise ValueError("INAPPLICABLE_BEAM_RELATION_FIELDS")
        if relation.kind != "tuplet" and relation.ratio is not None:
            raise ValueError("INAPPLICABLE_TUPLET_RELATION_FIELDS")
        if relation.kind in {"beam", "tuplet"}:
            if len(members) < 2 or len({event.voice_id for event in members}) != 1:
                raise ValueError("STRUCTURAL_GROUP_VOICE_OWNER")
            if relation.voice_id != members[0].voice_id or relation.staff_id != members[0].semantic_staff_id or relation.note_ids:
                raise ValueError("STRUCTURAL_GROUP_DECLARED_OWNER")
            global_tuplet=relation.kind=='tuplet' and hasattr(relation,'logical_leaves')
            global_beam=relation.kind=='beam' and getattr(relation,'fragment_policy',None)=='source-owned-beam-fragments-v1'
            if hasattr(relation,'fragment_policy') and not global_beam:
                raise ValueError('GLOBAL_BEAM_POLICY')
            if len({event.measure_index for event in members}) != 1 and not (global_tuplet or global_beam):
                raise ValueError("NOT_IMPLEMENTED_CROSS_BAR_STRUCTURAL_GROUP")
            prefix={m.number:sum((p.duration for p in score.measures if p.number<m.number),Fraction(0)) for m in score.measures} if global_tuplet or global_beam else {}
            for a, b in zip(members, members[1:]):
                if prefix.get(a.measure_index,0)+a.onset + a.duration != prefix.get(b.measure_index,0)+b.onset:
                    raise ValueError("NONCONTIGUOUS_STRUCTURAL_GROUP")
            if relation.relation_id in nested_ids:
                continue  # Independently validated hierarchy above; deepest membership is prebound.
            for event in members:
                if event.event_id in membership[relation.kind]:
                    raise ValueError("NESTED_OR_DUPLICATE_STRUCTURAL_GROUP")
                membership[relation.kind][event.event_id] = relation.relation_id
            if relation.kind == "beam":
                is_cross_staff = any(event.display_staff_id != event.semantic_staff_id for event in members)
                if (getattr(score.view_projection, "kind", None) == "compact_satb"
                        or score.piano_display_plan is not None):
                    is_cross_staff = len({e.display_staff_id for e in members}) > 1
                if relation.value != ("mixed" if is_cross_staff else None):
                    raise ValueError("BEAM_CROSS_STAFF_INTENT_MISMATCH")
                if any(event.notated_duration.beam_level < 1 or not event.notes and not (
                        score.rhythm_slash is not None and event.kind == 'rhythm') for event in members):
                    raise ValueError("INVALID_BEAM_MEMBER")
                if relation.beam_levels != tuple(event.notated_duration.beam_level for event in members):
                    raise ValueError("BEAM_LEVEL_MISMATCH")
                _unique([split.after_event_id for split in relation.breaks], "BEAM_BREAK")
                for split in relation.breaks:
                    if split.after_event_id not in relation.event_ids[:-1] or split.remaining_levels < 1:
                        raise ValueError("INVALID_SECONDARY_BEAM_BREAK")
                    index = relation.event_ids.index(split.after_event_id)
                    if split.remaining_levels >= min(relation.beam_levels[index:index + 2]):
                        raise ValueError("SECONDARY_BREAK_HAS_NO_SECONDARY_BEAM")
            elif relation.ratio not in tuplet_ratios or any(event.notated_duration.tuplet_ratio != relation.ratio for event in members):
                raise ValueError("TUPLET_RATIO_MEMBERSHIP_MISMATCH")
            elif relation.value is not None:
                raise ValueError("INAPPLICABLE_TUPLET_VALUE")
        elif relation.kind == "tie":
            if len(relation.note_ids) != 2 or len(members) != 2:
                raise ValueError("TIE_ENDPOINT_CARDINALITY")
            (first_event, first), (last_event, last) = (notes[identity] for identity in relation.note_ids)
            if first_event != members[0] or last_event != members[1] or first_event.voice_id != last_event.voice_id:
                raise ValueError("TIE_ENDPOINT_OWNERSHIP")
            if relation.voice_id != first_event.voice_id or relation.staff_id != first_event.semantic_staff_id or relation.value is not None:
                raise ValueError("TIE_DECLARED_OWNER_OR_VALUE")
            if first.written_pitch != last.written_pitch or first.sounding_midi != last.sounding_midi:
                raise ValueError("TIE_PITCH_MISMATCH")
            absolute = {measure.number: sum((prior.duration for prior in score.measures if prior.number < measure.number), Fraction(0))
                for measure in score.measures}
            if absolute[first_event.measure_index] + first_event.onset + first_event.duration != absolute[last_event.measure_index] + last_event.onset:
                raise ValueError("NONCONTIGUOUS_TIE")
        elif relation.kind == "ottava":
            if relation.value not in {"1", "-1"}:
                raise ValueError("NOT_IMPLEMENTED_OTTAVA_DISPLACEMENT")
            if relation.staff_id not in {staff.staff_id for staff in score.staves}:
                raise ValueError("OTTAVA_STAFF_OWNERSHIP")
            if relation.note_ids or relation.voice_id is not None or any(event.display_staff_id != relation.staff_id for event in members):
                raise ValueError("OTTAVA_ENDPOINT_OWNERSHIP")
        elif relation.kind == "slur":
            if len(members) != 2 or len(relation.note_ids) != 2 or relation.value not in {None, "above", "below"}:
                raise ValueError("SLUR_ENDPOINT_CARDINALITY_OR_VALUE")
            if any(notes[note_id][0] != event for note_id, event in zip(relation.note_ids, members)):
                raise ValueError("SLUR_NOTE_ENDPOINT_OWNERSHIP")
        elif relation.kind == "hairpin":
            if len(members) != 2 or relation.note_ids or relation.value not in {"cres", "dim"}:
                raise ValueError("HAIRPIN_ENDPOINT_CARDINALITY_OR_VALUE")
        elif relation.kind == "dynamic":
            if len(members) != 1 or relation.note_ids or relation.value not in {"pp", "p", "mp", "mf", "f", "ff", "sfz"}:
                raise ValueError("DYNAMIC_CARDINALITY_OR_VALUE")
        if relation.kind in {"slur", "hairpin", "dynamic"}:
            # Compact SATB preserves each source relation; its two printed staff
            # numbers are resolved from the four declared voice bindings in MEI.
            owner_staff = (members[0].semantic_staff_id if getattr(score.view_projection, 'kind', None) == 'compact_satb'
                           else members[0].display_staff_id)
            if relation.staff_id != owner_staff or relation.voice_id != members[0].voice_id:
                raise ValueError("CONTROL_DECLARED_OWNER")
            if any(event.voice_id != relation.voice_id for event in members):
                raise ValueError("NOT_IMPLEMENTED_CROSS_VOICE_CONTROL")
        if relation.kind not in {"beam", "tuplet", "dynamic"}:
            first, last = members[0], members[-1]
            if (first.measure_index, first.onset) >= (last.measure_index, last.onset):
                raise ValueError("REVERSED_OR_EMPTY_SPANNER")
    for event in score.events:
        if event.beam_group_id != membership["beam"].get(event.event_id):
            raise ValueError("BEAM_MEMBERSHIP_MISMATCH")
        if event.tuplet_group_id != membership["tuplet"].get(event.event_id):
            raise ValueError("TUPLET_MEMBERSHIP_MISMATCH")
        if bool(event.notated_duration.tuplet_ratio) != bool(event.tuplet_group_id):
            raise ValueError("TUPLET_DURATION_WITHOUT_GROUP")
