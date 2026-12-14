"""Expanded-state/control invariants layered on the shared metrical validator."""
from __future__ import annotations

from fractions import Fraction

from score_data_generator.core.instruments import validate_instrument_pitch, validate_instrument_transposition
from score_data_generator.core.navigation import playback_traversal, validate_navigation
from score_data_generator.core.notation import active_state, notation_context
from score_data_generator.core.music_types import NotatedDuration
from score_data_generator.notation.registry import control_spec


def validate_expanded_notation(score) -> None:
    from .percussion import is_unpitched
    from .topology import is_grouped, validate_declared_pitch
    from .instruments import INSTRUMENT_TRANSPOSITIONS
    percussion = is_unpitched(score)
    grouped = is_grouped(score)
    events = {e.event_id: e for e in score.events}
    staves = {s.staff_id: s for s in score.staves}
    parts = {p.part_id: p for p in score.parts}
    for part in score.parts:
        if not percussion and (not grouped or part.instrument_id in INSTRUMENT_TRANSPOSITIONS):
            validate_instrument_transposition(part)
    notes = {n.note_id: (e, n) for e in score.events for n in e.notes}
    display_octaves = ({identity: span.octaves for span in score.piano_display_plan.ottava_spans
        for identity in span.event_ids} if score.piano_display_plan is not None else {})
    _states(score, staves, parts)
    for event in score.events:
        part = parts[staves[event.semantic_staff_id].part_id]
        if score.ensemble_context is not None:
            from .ensemble_context import effective_part
            part = effective_part(part, score.ensemble_context.as_mapping()['selection'], event.measure_index, event.onset)
        chord_eligible = (part.instrument_id == "piano" or score.profile.is_musical and score.musical.instrumentation is not None
            and (part.instrument_id == "guitar" or part.instrument_id == "drumset" and score.musical.rhythm_section is not None)) if grouped else score.family in ({"drumset"} if percussion else {"piano_grand_staff"})
        strategy = score.composition_strategy
        if (grouped and part.instrument_id == 'marimba' and strategy is not None
                and strategy.selection.policy_id == 'instrumental-section-strategy-v1'
                and strategy.selection.instrumental_polyphony is True):
            chord_eligible = event.voice_id in strategy.chord_voices and len(event.notes) == 2
        double_stops=getattr(getattr(score.musical,'instrument_techniques',None),'double_stops',None) or ()
        if any(r.event_id==event.event_id and r.part_id==part.part_id and r.note_ids==tuple(n.note_id for n in event.notes)
                for r in double_stops):
            from score_data_generator.notation.instrument_techniques import BOWED_STRINGS
            chord_eligible=part.instrument_id in BOWED_STRINGS and len(event.notes)==2
        if event.kind == "chord" and (not chord_eligible or not 2 <= len(event.notes) <= 5):
            raise ValueError("UNSUPPORTED_FAMILY_CHORD_CARDINALITY")
        instrument = part.instrument_id
        for note in event.notes:
            if grouped and getattr(note, "sound_kind", None) != "unpitched":
                original_written = note.written_pitch.midi + 12 * display_octaves.get(event.event_id, 0)
                validate_declared_pitch(part, original_written, note.sounding_midi)
                if instrument in INSTRUMENT_TRANSPOSITIONS:
                    validate_instrument_pitch(instrument, original_written, note.sounding_midi)
            elif not percussion and not grouped:
                validate_instrument_pitch(instrument, note.written_pitch.midi, note.sounding_midi)
    all_ids = [e.event_id for e in score.events] + [n.note_id for e in score.events if e.kind != "note" for n in e.notes]
    all_ids += [m.measure_id for m in score.measures] + [s.state_id for s in score.state_timeline]
    all_ids += [r.relation_id for r in score.relations]
    for control in score.notation_controls:
        all_ids.append(control.control_id)
        _control(score, control, events, notes, staves, parts)
    grace_anchors = set()
    for group in score.grace_groups:
        all_ids.append(group.group_id)
        all_ids.extend(n.note_id for n in group.notes)
        if group.anchor_event_id not in events or group.anchor_event_id in grace_anchors:
            raise ValueError("GRACE_ANCHOR_OWNERSHIP")
        grace_anchors.add(group.anchor_event_id)
        anchor = events[group.anchor_event_id]
        declared_grace = (score.musical_notation is not None and score.musical_notation.occurrence_plan is not None
            and group.group_id.startswith('occurrence_'))
        if not anchor.notes or not 1 <= len(group.notes) <= 4 or group.placement not in (
                {'before', 'on', 'after'} if declared_grace else {'before'}):
            raise ValueError("UNSUPPORTED_GRACE_GROUP")
        if type(group.slashed) is not bool or group.performance_policy != "NOT_COMPUTED_PERFORMANCE":
            raise ValueError("UNSUPPORTED_GRACE_PERFORMANCE_POLICY")
        if percussion:
            from .notation_features import UnpitchedGraceGroup, UnpitchedGraceNote
            from .percussion import validate_hit
            if type(group) is not UnpitchedGraceGroup or group.sound_kind != "unpitched":
                raise ValueError("UNPITCHED_GRACE_TYPE_REQUIRED")
            for note in group.notes:
                if type(note) is not UnpitchedGraceNote or note.notated_duration != NotatedDuration(16):
                    raise ValueError("UNPITCHED_GRACE_NOTE_TYPE_DURATION")
                validate_hit(note,score.family,score.kit_map_id)
            continue
        context = notation_context(score, anchor)
        offset = context["transposition_semitones"] + 12 * context["ottava_octaves"]
        instrument = parts[staves[anchor.semantic_staff_id].part_id].instrument_id
        for note in group.notes:
            duration = note.notated_duration
            if duration.base not in {8, 16, 32} or duration.dots or duration.tuplet_ratio:
                raise ValueError("UNSUPPORTED_GRACE_DISPLAY_DURATION")
            pitch = note.written_pitch
            if pitch.step not in "cdefgab" or pitch.alter not in {-2, -1, 0, 1, 2} or not 0 <= pitch.octave <= 9:
                raise ValueError("INVALID_GRACE_PITCH")
            if note.sounding_midi != pitch.midi + offset:
                raise ValueError("GRACE_SOUNDING_PITCH_MISMATCH")
            if grouped:
                validate_declared_pitch(parts[staves[anchor.semantic_staff_id].part_id], pitch.midi, note.sounding_midi)
            else:
                validate_instrument_pitch(instrument, pitch.midi, note.sounding_midi)
    nav = score.navigation
    all_ids += [r.repeat_id for r in nav.repeats] + [e.ending_id for e in nav.endings] + [m.mark_id for m in nav.marks]
    if len(all_ids) != len(set(all_ids)) or any(not identity for identity in all_ids):
        raise ValueError("DUPLICATE_OR_EMPTY_NOTATION_SOURCE_ID")
    validate_navigation(nav, tuple(m.number for m in score.measures))
    playback_traversal(score)  # Bounded independent score-level termination.
    if score.musical_notation is not None and score.musical_notation.policy_id == "common-pitched-notation-v1":
        from score_data_generator.notation.attachment import validate_requested_points
        source = score.as_mapping()
        if score.piano_display_plan is not None:
            from score_data_generator.notation.piano_display import origin_source
            source = origin_source(source)
        if score.fingering_plan is not None:
            from score_data_generator.notation.fingering_plan import origin_source
            source = origin_source(source)
        validate_requested_points(source)


def _states(score, staves, parts):
    for state in score.state_timeline:
        if state.key_mode not in {"major", "minor"} or state.minor_policy not in {"natural", "harmonic", "melodic"}:
            raise ValueError("UNSUPPORTED_TONAL_POLICY")
        if state.key_mode == "major" and state.minor_policy != "natural":
            raise ValueError("MINOR_POLICY_WITH_MAJOR_MODE")
        if not -7 <= state.concert_key_fifths <= 7 or any(type(n) is not int or n < 1 for n in state.beat_groups) or sum(state.beat_groups) != state.meter_count:
            raise ValueError("INVALID_TONAL_OR_BEAT_GROUP_STATE")
        expected = state.concert_key_fifths + (2 if parts[staves[state.staff_id].part_id].instrument_id == "clarinet_bb" else 0)
        if score.profile.is_musical and score.musical.instrumentation is not None:
            from .instrumentation import written_key_fifths
            part = parts[staves[state.staff_id].part_id]
            if score.ensemble_context is not None:
                from .ensemble_context import effective_part
                part = effective_part(part, score.ensemble_context.as_mapping()['selection'], state.measure_index, state.onset)
            expected = written_key_fifths(state.concert_key_fifths, part)
        if state.key_fifths != expected or not -7 <= expected <= 7:
            raise ValueError("WRITTEN_CONCERT_KEY_MISMATCH")
        if state.meter_display not in {"numeric", "common", "cut", "additive"}:
            raise ValueError("UNSUPPORTED_METER_DISPLAY")
        if state.meter_display in {"common", "cut"} and (state.meter_count, state.meter_unit) != {"common": (4, 4), "cut": (2, 2)}[state.meter_display]:
            raise ValueError("METER_SYMBOL_VALUE_MISMATCH")
        if state.onset:
            measure = next(m for m in score.measures if m.number == state.measure_index)
            if not 0 < state.onset < measure.duration:
                raise ValueError("MIDBAR_CLEF_OUTSIDE_MEASURE")
            prior = max((s for s in score.state_timeline if s.staff_id == state.staff_id
                and (s.measure_index, s.onset) < (state.measure_index, state.onset)),
                key=lambda s: (s.measure_index, s.onset))
            unchanged = ("key_fifths", "concert_key_fifths", "key_mode", "minor_policy", "meter_count", "meter_unit", "beat_groups", "meter_display", "transposition_semitones", "transposition_diatonic")
            if score.ensemble_context is not None:
                unchanged = tuple(k for k in unchanged if k not in {'key_fifths','transposition_semitones','transposition_diatonic'})
            from score_data_generator.notation.metric_segments import selected as segmented, require_duration
            if segmented(getattr(getattr(score.musical,'grammar_plan',None),'policy',None)):
                require_duration(score,measure)
                unchanged=tuple(k for k in unchanged if k not in {'meter_count','meter_unit','beat_groups','meter_display'})
            if any(getattr(prior, key) != getattr(state, key) for key in unchanged):
                raise ValueError("NOT_IMPLEMENTED_MIDBAR_KEY_OR_METER_CHANGE")
            if score.piano_display_plan is not None:
                from score_data_generator.notation.piano_display import clef_carrier
                clef_carrier(score, state)
            else:
                for voice in (v for v in score.voices if v.semantic_staff_id == state.staff_id):
                    if not any(e.voice_id == voice.voice_id and e.measure_index == state.measure_index and e.onset == state.onset for e in score.events):
                        raise ValueError("MIDBAR_CLEF_NOT_SHARED_EVENT_BOUNDARY")
    pickups = [m for m in score.measures if m.kind == "pickup"]
    if len(pickups) > 1 or pickups and pickups[0].number != 1:
        raise ValueError("UNSUPPORTED_PICKUP_LOCATION")
    for measure in score.measures:
        state = active_state(score, score.staves[0].staff_id, measure.number)
        if measure.nominal_duration != Fraction(state.meter_count, state.meter_unit):
            raise ValueError("NOMINAL_METER_DURATION_MISMATCH")
        expected = str(measure.number - int(bool(pickups)))
        if measure.display_number != expected:
            raise ValueError("DISPLAY_MEASURE_NUMBER_MISMATCH")


def _control(score, control, events, notes, staves, parts):
    if control.occurrence is not None:
        # Reconstruct the complete plan independently of these stored controls.
        from score_data_generator.notation.occurrences import validate_source
        validate_source(score)
        return
    spec = control_spec(control.kind, control.value)
    if control.kind == "sticking" and (not score.profile.is_percussion or score.kit_map_id != "omr-bounded-drum-kit-tom-v2"):
        raise ValueError("STICKING_REQUIRES_METERED_PERCUSSION_POLICY")
    if control.span is not None:
        from score_data_generator.notation.spans import validate_pitched_span
        validate_pitched_span(score, control)
    elif (control.kind, control.value) in {("glissando", "wavy"), ("ornament", "trill_extender")}:
        raise ValueError("PITCHED_SPAN_METADATA_REQUIRED")
    if not spec.min_events <= len(control.event_ids) <= spec.max_events or len(set(control.event_ids)) != len(control.event_ids):
        raise ValueError("CONTROL_ANCHOR_CARDINALITY")
    if any(identity not in events for identity in control.event_ids) or any(identity not in notes for identity in control.note_ids) or len(set(control.note_ids)) != len(control.note_ids):
        raise ValueError("ORPHAN_NOTATION_CONTROL")
    members = [events[identity] for identity in control.event_ids]
    if control.placement not in {"above", "below"} or control.performance_policy != spec.performance_policy:
        raise ValueError("UNSUPPORTED_CONTROL_DISPLAY_OR_PERFORMANCE_POLICY")
    if control.staff_id != members[0].display_staff_id or any(e.voice_id != control.voice_id for e in members):
        raise ValueError("NOTATION_CONTROL_OWNER_MISMATCH")
    if control.kind == "articulation" and control.value in {"upbow", "downbow"}:
        from score_data_generator.notation.instrument_techniques import BOW_DIRECTION_INSTRUMENTS
        from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT
        resource_bow = (getattr(getattr(score.musical_notation, "expression_plan", None), "policy_id", None) == RESOURCE_CONTEXT
            and score.composition_strategy is not None and score.composition_strategy.instrument_resources is not None)
        event = members[0]
        active_part = parts[staves[event.semantic_staff_id].part_id]
        if score.ensemble_context is not None:
            from .ensemble_context import effective_part
            active_part = effective_part(active_part, score.ensemble_context.as_mapping()['selection'],
                                         event.measure_index, event.onset)
        if (not score.profile.is_musical or score.musical.instrument_techniques is None and not resource_bow
                or active_part.instrument_id not in BOW_DIRECTION_INSTRUMENTS):
            raise ValueError("BOWING_REQUIRES_TYPED_BOWED_STRING_SOURCE")
    if any(notes[identity][0].event_id not in control.event_ids for identity in control.note_ids):
        raise ValueError("NOTATION_CONTROL_NOTE_MEMBERSHIP")
    if control.kind == "articulation" and control.note_ids:
        if (score.musical_notation is None or score.musical_notation.policy_id != "common-pitched-notation-v1"
                or "chord_leaf" not in spec.attachments or len(control.note_ids) != 1
                or len(members) != 1 or members[0].kind != "chord"):
            raise ValueError("NOT_IMPLEMENTED_CHORD_LEAF_ARTICULATION")
    if len(members) > 1 and any((a.measure_index, a.onset) >= (b.measure_index, b.onset) for a, b in zip(members, members[1:])):
        raise ValueError("REVERSED_NOTATION_CONTROL_SPAN")
    if control.kind not in {"fermata", "pedal", "dynamic", "hairpin"} and any(not e.notes for e in members):
        raise ValueError("CONTROL_REQUIRES_PITCHED_ANCHOR")
    if control.kind == "arpeggio":
        if members[0].kind != "chord" or set(control.note_ids) != {n.note_id for n in members[0].notes}:
            raise ValueError("ARPEGGIO_CHORD_MEMBERSHIP")
    if control.kind in {"fingering", "glissando"} and control.span is None:
        part = parts[staves[members[0].semantic_staff_id].part_id]
        piano_staves = sorted((s for s in score.staves if s.part_id == part.part_id), key=lambda s: s.number)
        if part.instrument_id != "piano" or len(piano_staves) != 2:
            raise ValueError("PIANO_MARK_REQUIRES_GRAND_STAFF")
        if len(control.note_ids) != len(members) or any(notes[n][0] != e for n, e in zip(control.note_ids, members)):
            raise ValueError("PIANO_MARK_LEAF_ENDPOINT_MEMBERSHIP")
        if control.kind == "glissando" and (members[-1].measure_index - members[0].measure_index > 1
                or notes[control.note_ids[0]][1].written_pitch == notes[control.note_ids[-1]][1].written_pitch):
            raise ValueError("GLISSANDO_BOUNDED_DISTINCT_PITCH_ENDPOINTS")
    if control.kind == "pedal" and parts[staves[control.staff_id].part_id].instrument_id != "piano":
        raise ValueError("PEDAL_REQUIRES_PIANO")
    if control.kind in {"tremolo_single", "tremolo_pair"}:
        if type(control.strokes) is not int or not 1 <= control.strokes <= 3:
            raise ValueError("UNSUPPORTED_TREMOLO_STROKES")
        if any(e.beam_group_id or e.tuplet_group_id for e in members):
            raise ValueError("NOT_IMPLEMENTED_NESTED_TREMOLO")
        if control.kind == "tremolo_pair" and (members[0].measure_index != members[1].measure_index
            or members[0].onset + members[0].duration != members[1].onset or members[0].duration != members[1].duration
            or members[0].notated_duration != members[1].notated_duration or members[0].notated_duration.base < 2):
            raise ValueError("TREMOLO_PAIR_TIME_MEMBERSHIP")
    elif control.strokes is not None:
        raise ValueError("INAPPLICABLE_TREMOLO_STROKES")
    expected_display = "paired_tremolo_each_note_shows_combined_duration" if control.kind == "tremolo_pair" else "ordinary"
    if control.kind == "articulation" and control.note_ids:
        expected_display = "chord_leaf_articulation_v1"
    if control.kind == "fingering":
        if control.display_policy == 'explicit_hand_fingering_v1':
            from score_data_generator.notation.fingering_plan import control_selection
            row = control_selection(score, control.control_id)
            if (row is None or control.note_ids != (row['note_id'],) or control.event_ids != (row['event_id'],)
                    or control.value != str(row['digit']) or control.placement != row['placement']
                    or row['hand'] not in ('left', 'right')):
                raise ValueError('FINGERING_EXPLICIT_CONTROL_OWNER')
            expected_display = 'explicit_hand_fingering_v1'
        else:
            expected_display = "piano_right_hand_v1" if members[0].semantic_staff_id == piano_staves[0].staff_id else "piano_left_hand_v1"
    if control.display_policy != expected_display:
        raise ValueError("UNSUPPORTED_CONTROL_DISPLAY_POLICY")
