"""Typed unpitched leaves and a declared, versioned kit (not melodic pitch).

Positions count diatonic half-spaces above the physical staff center. MIDI kit
keys are optional playback locators only; native drum performance is not yet
verified. The common Event still owns duration once, including simultaneous hits.
"""
from .event_types import UnpitchedHit, UnpitchedEvent
from score_data_generator.notation.percussion_registry import KIT_MAP_ID, KIT, PERCUSSION_FAMILIES


def is_unpitched(score):
    return score.profile.is_percussion


def validate_hit(hit, family, kit_map_id=KIT_MAP_ID, *, expected_hit=None):
    from score_data_generator.notation.percussion_registry import kit_mapping
    mapping = kit_mapping(kit_map_id)
    if not isinstance(hit, UnpitchedHit) or hit.sound_kind != "unpitched":
        raise ValueError("UNPITCHED_HIT_TYPE_REQUIRED")
    if hit.instrument_id not in mapping or (family == "percussion_single_line" and hit.instrument_id != "snare"):
        raise ValueError("UNDECLARED_PERCUSSION_INSTRUMENT")
    expected = mapping[hit.instrument_id] if expected_hit is None else expected_hit
    if (type(hit.display_staff_step) is not int or
            (hit.display_staff_step, hit.notehead_kind, hit.technique) != expected[:3] or
            hit.playback_midi_key is not None and
            (type(hit.playback_midi_key) is not int or hit.playback_midi_key != expected[3])):
        raise ValueError("DECLARED_KIT_MAPPING_MISMATCH")


def validate_percussion(score):
    from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID
    metered = score.kit_map_id == METERED_KIT_MAP_ID
    from score_data_generator.notation.percussion_techniques import validate_source, expected_hit_map
    technique_controls = validate_source(score.as_mapping())
    technique_hits = expected_hit_map(score.as_mapping())
    if score.musical_notation is not None:
        from .musical_notation import MusicalNotation
        from score_data_generator.notation.occurrences import PERCUSSION_TARGETS, validate_source
        notation = score.musical_notation
        if (type(notation) is not MusicalNotation or notation.occurrence_plan is None
                or not set(notation.targets) <= PERCUSSION_TARGETS or notation.spans):
            raise ValueError('PERCUSSION_OCCURRENCE_CAPABILITY_REQUIRED')
        notation.validate(measure_count=len(score.measures))
        validate_source(score)
    if score.sound_kind != "unpitched" or score.kit_map_id not in {KIT_MAP_ID, METERED_KIT_MAP_ID} or score.family not in PERCUSSION_FAMILIES:
        raise ValueError("UNSUPPORTED_PERCUSSION_POLICY")
    if (score.grace_groups and score.percussion.grace_plan is None) or score.navigation.repeats or score.navigation.endings or score.navigation.marks:
        raise ValueError("UNSUPPORTED_PERCUSSION_GRACE_OR_NAVIGATION")
    if score.percussion.grace_plan is not None:
        from score_data_generator.notation.percussion_grace import UnpitchedGracePlan, anchors
        from .wire import json_value
        if type(score.percussion.grace_plan) is not UnpitchedGracePlan:raise ValueError("UNPITCHED_GRACE_TYPED_PLAN")
        expected=anchors(json_value(score.percussion.grace_plan),json_value(score.events))
        if len(expected)!=len(score.grace_groups):raise ValueError("UNPITCHED_GRACE_COUNT")
        for group,(row,event) in zip(score.grace_groups,expected):
            if (group.anchor_event_id!=event['event_id'] or group.group_id!='grace_'+event['event_id']
                    or len(group.notes)!=(1 if row['kind']=='flam' else 2) or group.slashed is not True
                    or any(n.instrument_id!='snare' or n.note_id!=group.group_id+'_'+str(i)
                        for i,n in enumerate(group.notes,1))):raise ValueError("UNPITCHED_GRACE_DECLARATION")
    repeats = score.measure_repeats
    from score_data_generator.notation.measure_repeats import selected_owner, selected_v2
    repeated_kit = repeats is not None and selected_v2(repeats.policy)
    if repeated_kit:
        from .wire import json_value
        if (score.family != "drumset" or not metered
                or selected_owner(json_value(repeats.policy)) != ("part_1", "voice_1_1")
                or len(score.parts) != 1 or len(score.staves) != 1 or len(score.voices) != 1
                or score.parts[0].part_id != "part_1" or score.staves[0].staff_id != "staff_1"
                or score.staves[0].line_count != 5 or score.voices[0].voice_id != "voice_1_1"):
            raise ValueError("PERCUSSION_MEASURE_REPEAT_V2_TOPOLOGY")
    if len(score.voices) != (2 if score.family == "drumset" and not repeated_kit else 1):
        raise ValueError("PERCUSSION_VOICE_TOPOLOGY")
    if any(part.instrument_id != ("drumset" if score.family == "drumset" else "snare")
           or part.transposition_semitones or part.transposition_diatonic for part in score.parts):
        raise ValueError("PERCUSSION_INSTRUMENT_OR_TRANSPOSITION")
    if any(state.clef_shape != "perc" or state.key_fifths or state.transposition_semitones
           or state.transposition_diatonic for state in score.state_timeline):
        raise ValueError("PERCUSSION_STATE_MUST_NOT_DECLARE_PITCH")
    if any(r.kind not in {"beam", "tuplet", "dynamic", "hairpin"} for r in score.relations):
        raise ValueError("UNSUPPORTED_UNPITCHED_RELATION")
    for event in score.events:
        if not isinstance(event, UnpitchedEvent) or event.sound_kind != "unpitched":
            raise ValueError("UNPITCHED_EVENT_TYPE_REQUIRED")
        if len({n.instrument_id for n in event.notes}) != len(event.notes):
            raise ValueError("DUPLICATE_SIMULTANEOUS_INSTRUMENT")
        for hit in event.notes:
            validate_hit(hit, score.family, score.kit_map_id, expected_hit=technique_hits.get(hit.note_id))
        peers = [e for e in score.events if e.notes and e.measure_index == event.measure_index and e.onset == event.onset]
        expected = f"hitgroup_{score.score_id}_m{event.measure_index}_{event.onset.numerator}_{event.onset.denominator}" if event.notes else None
        if event.simultaneous_hit_group_id != expected:
            raise ValueError("SIMULTANEOUS_HIT_GROUP_BINDING_MISMATCH")
        if any(e.simultaneous_hit_group_id != expected for e in peers) and event.notes:
            raise ValueError("SIMULTANEOUS_HIT_GROUP_MEMBERSHIP_MISMATCH")
    for control in score.notation_controls:
        if control.control_id in technique_controls:
            continue  # Exact source declaration and control fields checked above.
        if control.occurrence is not None:
            # The complete declaration, actual hit types and attachments were
            # independently reconstructed above; ordinary controls retain v1.
            continue
        if (control.kind, control.value) not in {("articulation", "accent"),
                ("articulation", "percussion_open"), ("articulation", "percussion_closed"),
                ("tremolo_single", "measured"), *(((("sticking", "R"), ("sticking", "L"))) if metered else ())}:
            raise ValueError("UNSUPPORTED_PERCUSSION_CONTROL")
        if control.value in {"percussion_open", "percussion_closed"}:
            event = next(e for e in score.events if e.event_id == control.event_ids[0])
            technique = control.value.removeprefix("percussion_")
            if not any(hit.technique == technique for hit in event.notes):
                raise ValueError("PERCUSSION_TECHNIQUE_CONTROL_MISMATCH")


def performance_not_computed(score):
    """Source/time/ink acceptance does not imply a verified native MIDI drum map."""
    return {"schema_version": "omr-unpitched-performance-scope-v1", "status": "NOT_COMPUTED",
        "scope": "native_midi_drum_channel_and_kit_key_realization",
        "semantic_sha256": score.semantic_sha256, "kit_map_id": score.kit_map_id,
        "playback_locator_is_melodic_pitch": False}
