"""Small declared piano marks attached to existing music, never extra performance."""
from dataclasses import replace

from score_data_generator.core.notation_features import NotationControl
from score_data_generator.notation.registry import control_spec


def add_piano_marks(score, targets):
    selected = [key for key in targets if key.startswith(("fingering:", "glissando:")) or key == "arpeggio:down"]
    if not selected:
        return score
    parts = [p for p in score.parts if p.instrument_id == "piano"]
    if len(parts) != 1:
        raise ValueError("PIANO_MARK_REQUIRES_ONE_PIANO_PART")
    staves = sorted((s for s in score.staves if s.part_id == parts[0].part_id), key=lambda s: s.number)
    if len(staves) != 2:
        raise ValueError("PIANO_MARK_REQUIRES_GRAND_STAFF")
    events = sorted((e for e in score.events if e.notes and e.semantic_staff_id in {s.staff_id for s in staves}),
                    key=lambda e: (e.measure_index, e.onset, e.voice_id, e.event_id))
    controls = list(score.notation_controls)
    for ordinal, key in enumerate(selected):
        kind, value = key.split(":")
        spec = control_spec(kind, value)
        policy, placement = "ordinary", "above"
        if kind == "fingering":
            # Prefer chord leaves: the source explicitly identifies one note,
            # rather than only the chord/event or a screen-position heuristic.
            leaves = [(e, n) for e in events if e.kind == "chord" for n in e.notes]
            if not leaves:
                leaves = [(e, n) for e in events for n in e.notes]
            if not leaves:
                raise ValueError("FINGERING_REQUEST_WITHOUT_PITCHED_LEAF")
            event, note = leaves[(int(value) - 1) % len(leaves)]
            members, note_ids = (event,), (note.note_id,)
            right = event.semantic_staff_id == staves[0].staff_id
            policy = "piano_right_hand_v1" if right else "piano_left_hand_v1"
            placement = "above" if right else "below"
        elif kind == "arpeggio":
            chords = [e for e in events if e.kind == "chord"]
            if not chords:
                raise ValueError("ARPEGGIO_REQUEST_WITHOUT_CHORD")
            members = (chords[0],)
            note_ids = tuple(n.note_id for n in members[0].notes)
        else:
            pairs = [(a, b) for a in events for b in events if a.voice_id == b.voice_id
                     and (a.measure_index, a.onset) < (b.measure_index, b.onset)
                     and b.measure_index - a.measure_index <= 1
                     and a.notes[-1].written_pitch != b.notes[-1].written_pitch]
            if not pairs:
                raise ValueError("GLISSANDO_REQUEST_WITHOUT_BOUNDED_PITCH_ENDPOINTS")
            members = min(pairs, key=lambda p: (p[0].measure_index, p[1].measure_index, p[0].onset, p[1].onset, p[0].voice_id))
            note_ids = tuple(e.notes[-1].note_id for e in members)
        controls.append(NotationControl(f"mark_{score.score_id}_{ordinal:03d}", kind, value,
            tuple(e.event_id for e in members), note_ids, members[0].display_staff_id, members[0].voice_id,
            placement=placement, performance_policy=spec.performance_policy, display_policy=policy))
    return replace(score, notation=replace(score.notation, controls=tuple(controls)))


def add_requested_fingerings(score, targets, request):
    """Explicit hands retain semantic ownership when a note changes display staff.

    This is a declared display exercise, not a fingering optimization solver.
    A cross-staff request crosses at least one selected event across the requested
    hands. Each hand with a safe event may cross; ordinary digits may stay on
    beamed notes. No pitch, duration, event ID, or voice is rewritten.
    """
    selected = [key for key in targets if key.startswith("fingering:")]
    if not selected:
        return score
    if request is None:
        return add_piano_marks(score, selected)
    parts = [p for p in score.parts if p.instrument_id == "piano"]
    if len(parts) != 1:
        raise ValueError("PIANO_MARK_REQUIRES_ONE_PIANO_PART")
    staves = sorted((s for s in score.staves if s.part_id == parts[0].part_id), key=lambda s: s.number)
    if len(staves) != 2:
        raise ValueError("PIANO_MARK_REQUIRES_GRAND_STAFF")
    controls = list(score.notation_controls)
    occupied = {i for row in controls for i in row.event_ids}
    protected = {i for row in score.relations for i in row.event_ids}
    revised = {}
    crossed_any = False
    for hand in request.hands:
        staff = staves[0 if hand == "right" else 1]
        opposite = staves[1 if hand == "right" else 0]
        candidates = [e for e in score.events if e.notes and e.semantic_staff_id == staff.staff_id
            and e.event_id not in occupied and e.kind == ("chord" if request.attachment == "chord_leaf" else "note")]
        candidates.sort(key=lambda e: (e.measure_index, e.onset, e.voice_id, e.event_id))
        if len(candidates) < len(selected):
            raise ValueError("FINGERING_REQUEST_WITHOUT_DISTINCT_" + hand.upper() + "_" + request.attachment.upper())
        cross = None
        if request.cross_staff:
            crossed = [e for e in candidates if e.display_staff_id != e.semantic_staff_id]
            safe = crossed or [e for e in candidates if e.event_id not in protected and not e.beam_group_id and not e.tuplet_group_id]
            if safe:
                cross = min(safe, key=lambda e: (max(abs(n.written_pitch.midi - 60) for n in e.notes),
                    e.measure_index, e.onset, e.event_id))
                candidates = [cross, *(e for e in candidates if e != cross)]
        for ordinal, (key, event) in enumerate(zip(selected, candidates)):
            if event == cross:
                event = replace(event, display_staff_id=opposite.staff_id)
                revised[event.event_id] = event
                crossed_any = True
            value = key.split(":", 1)[1]
            note = event.notes[-1] if hand == "right" else event.notes[0]
            controls.append(NotationControl(f"fingering_{score.score_id}_{hand}_{ordinal:03d}", "fingering", value,
                (event.event_id,), (note.note_id,), event.display_staff_id, event.voice_id,
                placement="above" if hand == "right" else "below", performance_policy="ordinary_metrical",
                display_policy="piano_" + hand + "_hand_v1"))
    if request.cross_staff and not crossed_any:
        raise ValueError("FINGERING_CROSS_STAFF_WITHOUT_FREE_EVENT")
    return replace(score, events=tuple(revised.get(e.event_id, e) for e in score.events),
        notation=replace(score.notation, controls=tuple(controls)))
