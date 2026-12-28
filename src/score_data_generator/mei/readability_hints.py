"""Bounded native visual hints; never rewrite composition or relation meaning.

Two independent voices can occupy the same inter-staff corridor: a mixed
cross-staff beam and a paired tremolo whose voice default points inward.
The pinned renderer does not separate those independent beam polygons. For
that source-proven configuration only, place the paired tremolo's printed
stems outside the corridor. Actual ink still needs the readability gate;
temporal overlap is a routing prerequisite, NOT a collision verdict.

On a shared staff, two fully separated registers can exchange positions
for an entire bar. Their default stems then point into the opposite line.
"""
from __future__ import annotations
from score_data_generator.core.score import Score
from score_data_generator.core.layout import NativeReadability, SlurStartOffset

POLICY = "omr-native-readability-hints-v1"
TREMOL_TYPE = "omr-readability-outer-tremolo-v1"
REASON = "independent_paired_tremolo_outside_simultaneous_cross_staff_beam_corridor"
SLUR_REASON = "lower_staff_departure_to_upper_staff_from_declared_mixed_beam"
START_OFFSET_REASON = "same_onset_foreign_lower_note_at_cross_staff_slur_departure"


def _departure_obstacles(score, first, anchors):
    # Resolve an explicit leaf; do not guess which chord tone is a slur start.
    note = next((note for note in first.notes if note.note_id == anchors[0]), None)
    if note is None and len(first.notes) == 1:
        note = first.notes[0]
    if note is None:
        return []
    return sorted(other.note_id for event in score.events
        if event.voice_id != first.voice_id and event.display_staff_id == first.display_staff_id
        and event.measure_index == first.measure_index and event.onset == first.onset
        for other in event.notes if other.note_id not in anchors
        and 1 <= note.written_pitch.diatonic - other.written_pitch.diatonic <= 3)


def _overlap(left, right):
    return (left[0].measure_index == right[0].measure_index
            and max(min(event.onset for event in left), min(event.onset for event in right))
            < min(max(event.onset + event.duration for event in left),
                  max(event.onset + event.duration for event in right)))


def _reversed_register_stems(score, events, voices):
    """Route fully exchanged registers outside the other printed line.

    Only a complete measure of two simultaneous, strictly separated voices
    qualifies. Retain semantic layer order, all beam owners and TAB defaults.
    """
    from score_data_generator.core.tablature import is_tab_view
    plan = getattr(score, "composition_strategy", None)
    if (plan is None or not plan.selection.shared_resources or len(score.staves) != 1
            or len(voices) != 2 or {v.stem_direction for v in voices.values()} != {"up", "down"}
            or getattr(score.staves[0], "sound_kind", None) != "pitched" or is_tab_view(score)):
        return
    blocked = {events[i].measure_index for c in score.notation_controls
               if c.kind in {"tremolo_pair", "tremolo_single", "ottava"} for i in c.event_ids}
    for beam in score.relations:
        if beam.kind == "beam":
            bars = {events[i].measure_index for i in beam.event_ids}
            if len(bars) > 1 or beam.value == "mixed":
                blocked.update(bars)
    measures = {}
    for e in events.values():
        if e.measure_index in blocked or not e.notes:
            continue
        rows = measures.setdefault(e.measure_index, {"up": [], "down": []})
        rows[voices[e.voice_id].stem_direction].append(e)
    for rows in measures.values():
        lower, higher = rows["up"], rows["down"]
        if not lower or not higher or not any(e.beam_group_id for e in lower + higher):
            continue
        if (max(n.written_pitch.diatonic for e in lower for n in e.notes)
                >= min(n.written_pitch.diatonic for e in higher for n in e.notes)):
            continue
        if not any(a.onset < b.onset + b.duration and b.onset < a.onset + a.duration
                   for a in lower for b in higher):
            continue
        for line, direction in ((lower, "down"), (higher, "up")):
            for e in line:
                yield {"event_id": e.event_id, "source_stem_dir": voices[e.voice_id].stem_direction,
                       "stem_dir": direction, "reason": "separated_reversed_registers_on_shared_staff"}


def _shared_keyboard_stems(score, events, voices):
    """Keep one direction per physical layer through an entire printed bar."""
    from collections import defaultdict
    from statistics import median
    plan = getattr(score, 'piano_display_plan', None)
    if plan is None:
        return
    staves = {s.staff_id for s in score.staves
              if any(p.part_id == s.part_id and p.instrument_id == 'piano' for p in score.parts)}
    blocked = set()
    lanes = defaultdict(lambda: defaultdict(list))
    for event in events.values():
        if event.display_staff_id in staves and event.notes:
            lanes[event.display_staff_id, event.measure_index][event.voice_id].append(event)
    groups = [r for r in score.relations if r.kind == 'beam']
    for relation in (*groups, *score.notation_controls):
        if relation.kind not in ('beam', 'tremolo_pair', 'tremolo_single'):
            continue
        keys = {(events[i].display_staff_id, events[i].measure_index) for i in relation.event_ids}
        if relation.kind != 'beam' or len(keys) > 1 or relation.value == 'mixed':
            blocked.update(keys)
    for key, layers in lanes.items():
        if key in blocked or len(layers) != 2:
            continue
        left, right = layers.values()
        if not any(e.beam_group_id for e in left + right):
            continue
        # Compare simultaneous sounding spans, not voice indices. Resolve a
        # local crossing by the prevailing order, never by flipping one stem.
        distances = [median(n.written_pitch.diatonic for n in a.notes)
                     - median(n.written_pitch.diatonic for n in b.notes)
                     for a in left for b in right
                     if a.onset < b.onset + b.duration and b.onset < a.onset + a.duration]
        if not distances or not median(distances):
            continue
        upper, lower = (left, right) if median(distances) > 0 else (right, left)
        for group, direction in ((upper, 'up'), (lower, 'down')):
            old = voices[group[0].voice_id].stem_direction
            if old != direction:
                for event in group:
                    yield dict(event_id=event.event_id, source_stem_dir=old, stem_dir=direction,
                               reason='simultaneous_registers_on_display_staff')


def derive_readability_hints(score) -> dict:
    """Return deterministic provenance for native-only stem overrides.

    Only a single, unambiguous exterior lane on one boundary staff is
    supported. An interior staff or opposing corridors receives no guessed
    hint; unresolved actual ink remains subject to rejection. Core-v1 and
    migration MEI are unchanged.
    """
    report = {"policy": POLICY, "stem_overrides": [], "slur_overrides": []}
    if not score.profile.expanded_notation:
        return report
    events = {event.event_id: event for event in score.events}
    staves = {staff.staff_id: staff for staff in score.staves}
    voices = {voice.voice_id: voice for voice in score.voices}
    corridors = []
    for relation in score.relations:
        if relation.kind != "beam" or relation.value != "mixed":
            continue
        members = tuple(events[identity] for identity in relation.event_ids)
        owners = {staves[event.display_staff_id].part_id for event in members}
        displayed = {staves[event.display_staff_id].number for event in members}
        if len(owners) == 1 and len(displayed) > 1:
            corridors.append((relation, members, next(iter(owners)), min(displayed), max(displayed)))
    for control in score.notation_controls:
        if control.kind != "tremolo_pair":
            continue
        members = tuple(events[identity] for identity in control.event_ids)
        displayed = {event.display_staff_id for event in members}
        if len(displayed) != 1:
            continue
        staff = staves[next(iter(displayed))]
        candidates = []
        for relation, beam_members, part_id, upper, lower in corridors:
            if (staff.part_id != part_id or relation.voice_id == control.voice_id
                    or not _overlap(members, beam_members)):
                continue
            direction = "up" if staff.number == upper else "down" if staff.number == lower else None
            if direction:
                candidates.append((direction, relation.relation_id))
        directions = {direction for direction, _ in candidates}
        if len(directions) != 1:
            continue
        direction = next(iter(directions))
        source_direction = voices[control.voice_id].stem_direction
        if source_direction == direction:
            continue
        beams = sorted({identity for _, identity in candidates})
        for event in members:
            report["stem_overrides"].append({"event_id": event.event_id,
                "control_id": control.control_id, "mixed_beam_ids": beams,
                "source_stem_dir": source_direction, "stem_dir": direction,
                "reason": REASON})
    report["stem_overrides"].extend(_reversed_register_stems(score, events, voices))
    report["stem_overrides"].extend(_shared_keyboard_stems(score, events, voices))
    report["stem_overrides"].sort(key=lambda row: row["event_id"])
    tones = {note.note_id: event for event in score.events for note in event.notes}
    for relation in score.relations:
        if relation.kind != "slur":
            continue
        anchors = relation.note_ids or relation.event_ids
        first = tones.get(anchors[0], events.get(anchors[0]))
        last = tones.get(anchors[-1], events.get(anchors[-1]))
        first_staff, last_staff = staves[first.display_staff_id], staves[last.display_staff_id]
        if first_staff.part_id != last_staff.part_id or first_staff.number <= last_staff.number:
            continue
        beams = sorted(row.relation_id for row, members, part_id, upper, lower in corridors
            if first.event_id in row.event_ids and relation.voice_id == row.voice_id
            and upper == last_staff.number and lower == first_staff.number)
        if beams:
            row = {"relation_id": relation.relation_id,
                "source_curvedir": relation.value or "above", "curvedir": "below",
                "mixed_beam_ids": beams, "reason": SLUR_REASON}
            obstacles = _departure_obstacles(score, first, anchors)
            if obstacles:
                row.update(start_ho_vu=2, obstacle_note_ids=obstacles, start_offset_reason=START_OFFSET_REASON)
            report["slur_overrides"].append(row)
    report["slur_overrides"].sort(key=lambda row: row["relation_id"])
    return report


def native_policy_for_score(score) -> NativeReadability | None:
    slurs = derive_readability_hints(score)["slur_overrides"]
    offsets = tuple(SlurStartOffset(row["relation_id"], tuple(row["obstacle_note_ids"]))
        for row in slurs if "start_ho_vu" in row)
    return NativeReadability("cross-staff-departure-slur-v1", tuple(row["relation_id"] for row in slurs),
        slur_curve_factor=3.5 if offsets else 3, start_offsets=offsets) if slurs else None


def apply_local_visual_hints(root, score, engraving):
    """Apply only the new typed R7 visual fields; old serializer is a no-op."""
    visual = getattr(engraving, "local_visual", None)
    if visual is None:
        return
    visual.validate(score)
    nodes = {}
    for node in root.iter():
        identity = node.get("xml:id", node.get("{http://www.w3.org/XML/1998/namespace}id"))
        if identity:
            if identity in nodes:
                raise ValueError("LOCAL_VISUAL_DUPLICATE_MEI_SOURCE")
            nodes[identity] = node
    for placement in visual.slurs:
        node = nodes.get(placement.relation_id)
        if node is None or node.tag.rsplit("}", 1)[-1] != "slur":
            raise ValueError("LOCAL_VISUAL_SLUR_SOURCE_NOT_SERIALIZED")
        node.attrib.update(placement.attributes())


def apply_tab_tie_hints(root, score, engraving):
    """Selected source-owned TAB arrival offsets through normal native MEI."""
    from score_data_generator.notation.tab_tie_placement import native_hints, native_attributes
    hints = native_hints(score, engraving)
    if not hints:
        return
    nodes = {}
    for node in root.iter():
        identity = node.get('xml:id', node.get('{http://www.w3.org/XML/1998/namespace}id'))
        if identity in hints:
            if identity in nodes or node.tag.rsplit('}', 1)[-1] != 'tie':
                raise ValueError('TAB_TIE_NATIVE_MEI_OWNER')
            nodes[identity] = node
    if set(nodes) != set(hints):
        raise ValueError('TAB_TIE_NATIVE_MEI_MISSING')
    for identity, hint in hints.items():
        attrs = native_attributes(hint)
        if any(key in nodes[identity].attrib for key in attrs):
            raise ValueError('TAB_TIE_NATIVE_VISUAL_AUTHORITY_CONFLICT')
        nodes[identity].attrib.update(attrs)
