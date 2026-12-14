"""Attach declared techniques after composing music, without changing events."""
from dataclasses import replace
from fractions import Fraction
from score_data_generator.core.instrument_techniques import TechniqueChange, InstrumentTechniques, ExtendedInstrumentTechniques, HarmonicTouch
from score_data_generator.core.musical import ScopedTimeControl
from score_data_generator.core.notation_features import NotationControl
from score_data_generator.core.time_controls import TimeAnchor
from score_data_generator.notation.instrument_techniques import POLICY, POLICY_V2, state_text


def add_instrument_techniques(score, intent):
    request = intent.get("techniques")
    shared = intent.get('composition_strategy', {}).get('technique_state_plan') is not None
    if shared:
        if request is not None:
            raise ValueError('SHARED_TECHNIQUE_STATE_DUAL_AUTHORITY')
        from score_data_generator.contracts.composition_strategy import plan_mapping
        from score_data_generator.notation.instrument_techniques import shared_state_request
        request = shared_state_request(plan_mapping(score.composition_strategy))
    if request is None:
        return score
    vocabulary = state_text(request["policy_id"])
    changes, times, bows = [], list(score.time_controls), ([c.control_id for c in score.notation_controls
        if c.kind == 'articulation' and c.value in {'upbow','downbow'}] if shared else [])
    controls = list(score.notation_controls)
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    grammar = getattr(score.musical.grammar_plan, 'policy', None)
    explicit_time = (score.musical_notation is not None
        or grouped_meter_selected(grammar) or hasattr(grammar, 'part_rhythm_plan'))
    for ordinal, row in enumerate(request["states"], 1):
        staff = next(s for s in score.staves if s.part_id == row["part_id"])
        anchor = TimeAnchor(row["measure_index"], Fraction(*row["onset"]), row["part_id"], staff.staff_id)
        identity = f"technique_{score.score_id}_{ordinal:03d}"
        changes.append(TechniqueChange(identity, anchor, row["axis"], row["value"]))
        # The typed component, not the text string, makes this a state change.
        # Reusing the normal time-anchored ink carrier keeps all existing lane,
        # glyph-outline, capture and portable geometry checks in force.
        from score_data_generator.core.metronome import DISPLAY_POLICY
        times.append(ScopedTimeControl(identity, "expression", vocabulary[(row["axis"], row["value"])], anchor,
            scope="part", display_policy=DISPLAY_POLICY if explicit_time else "native_metrend_quarter_glyph_v1"))
    for ordinal, row in enumerate(request["bowings"], 1):
        staffs = {s.staff_id for s in score.staves if s.part_id == row["part_id"]}
        events = sorted((e for e in score.events if e.semantic_staff_id in staffs
            and e.measure_index == row["measure_index"] and e.notes), key=lambda e: (e.onset, e.voice_id))
        if row["event_index"] >= len(events):
            raise ValueError("BOWING_REQUESTED_PITCHED_EVENT_MISSING")
        event = events[row["event_index"]]
        identity = f"bowing_{score.score_id}_{ordinal:03d}"
        controls.append(NotationControl(identity, "articulation", row["direction"] + "bow",
            (event.event_id,), (), event.display_staff_id, event.voice_id,
            performance_policy="ordinary_metrical"))
        bows.append(identity)
    feature = InstrumentTechniques(POLICY, tuple(changes), tuple(bows))
    if request["policy_id"] == POLICY_V2:
        from .harmonics import attach_harmonics
        score, harmonics = attach_harmonics(score, request["harmonics"])
        feature = ExtendedInstrumentTechniques(POLICY_V2, tuple(changes), tuple(bows), harmonics)
        if "double_stops" in request:
            from score_data_generator.core.instrument_techniques import DoubleStop
            voices={v.voice_id:v for v in score.voices};rows=[]
            for i,row in enumerate(request["double_stops"],1):
                events=[e for e in score.events if voices[e.voice_id].part_id==row['part_id']
                    and voices[e.voice_id].number==row['voice_index'] and e.measure_index==row['measure_index']
                    and e.onset==Fraction(*row['onset'])]
                if len(events)!=1 or events[0].kind!='chord' or len(events[0].notes)!=2:
                    raise ValueError('DOUBLE_STOP_PLANNED_ATTACK_NOT_REALIZED')
                event=events[0]
                if {(n.written_pitch.step,n.written_pitch.octave,n.written_pitch.alter) for n in event.notes}!={
                        (p['step'],p['octave'],p['alter']) for p in row['pitches']}:
                    raise ValueError('DOUBLE_STOP_PLANNED_PITCHES_CHANGED')
                rows.append(DoubleStop(f"double_stop_{score.score_id}_{i:03d}",row['part_id'],
                    event.event_id,tuple(n.note_id for n in event.notes)))
            feature=replace(feature,double_stops=tuple(rows))
    return replace(score, musical=replace(score.musical, instrument_techniques=feature),
        grouping=replace(score.grouping, time_controls=tuple(times)), notation=replace(score.notation, controls=tuple(controls)))
