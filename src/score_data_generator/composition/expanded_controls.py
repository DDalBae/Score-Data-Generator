"""Bind requested expressive controls to newly generated anchors and spans."""
from __future__ import annotations
from dataclasses import replace
import hashlib
from score_data_generator.core.notation import active_state, notation_context
from score_data_generator.notation.registry import CONTROL_SPECS, control_spec
from score_data_generator.core.music_types import NotatedDuration, Relation
from score_data_generator.core.notation_features import GraceGroup, GraceNote, NotationControl
from score_data_generator.composition.tonality import pitch_pool


def add_controls(score, intent):
    targets = intent["targets"]
    controls, grace = [], []
    events = list(score.events)
    registries = {r["voice_id"]: r for r in intent["registers"]}
    requested = [tuple(t.split(":", 1)) for t in targets if tuple(t.split(":", 1)) in CONTROL_SPECS]
    if "relation:hairpin" in targets and not any(kind == "hairpin" for kind, _ in requested):
        requested.append(("hairpin", "cres"))
    if not any(kind == "dynamic" for kind, _ in requested):
        requested.append(("dynamic", ("p", "mp", "mf", "f")[score.seed % 4]))
    used = set()
    tied_events = {event_id for relation in score.relations if relation.kind == "tie" for event_id in relation.event_ids}
    for index, (kind, value) in enumerate(requested):
        spec = control_spec(kind, value)
        candidates = [e for e in events if e.notes and e.event_id not in used]
        anchor_choice = hashlib.sha256(f"{score.seed}:fermata-anchor-class:{index}".encode()).digest()[0]
        if kind == "fermata" and anchor_choice % 2:
            candidates = [e for e in events if e.kind == "rest" and e.event_id not in used] or candidates
        if kind == "arpeggio":
            candidates = [e for e in candidates if e.kind == "chord"]
        if kind == "pedal":
            candidates = [e for e in events if e.voice_id == score.voices[-1].voice_id]
        if kind.startswith("tremolo_"):
            candidates = [e for e in candidates if not e.beam_group_id and not e.tuplet_group_id]
        pairs = []
        if spec.min_events == 2:
            for first in candidates:
                following = [e for e in candidates if e.voice_id == first.voice_id
                    and (e.measure_index, e.onset) > (first.measure_index, first.onset)]
                if kind == "tremolo_pair":
                    following = [e for e in following if e.measure_index == first.measure_index
                        and first.onset + first.duration == e.onset and first.notated_duration == e.notated_duration
                        and first.notated_duration.base >= 2]
                if following:
                    pairs.append((first, following[min(2, len(following) - 1)] if kind != "tremolo_pair" else following[0]))
            if not pairs:
                raise ValueError("UNSATISFIED_TARGET:" + kind + ":" + value)
            selected = pairs[(score.seed + index) % len(pairs)]
        else:
            if not candidates:
                raise ValueError("UNSATISFIED_TARGET:" + kind + ":" + value)
            selected = (candidates[(score.seed + index * 7) % len(candidates)],)
        used.update(e.event_id for e in selected)
        first = selected[0]
        ids = tuple(n.note_id for n in first.notes) if kind == "arpeggio" else ()
        placement = "below" if kind in {"dynamic", "hairpin", "pedal"} or (score.seed + index) % 2 else "above"
        controls.append(NotationControl(f"control_{score.score_id}_{index:03d}", kind, value,
            tuple(e.event_id for e in selected), ids, first.display_staff_id, first.voice_id,
            placement, 1 + (score.seed + index) % 3 if kind.startswith("tremolo_") else None,
            spec.performance_policy, "paired_tremolo_each_note_shows_combined_duration" if kind == "tremolo_pair" else "ordinary"))
    for target, alteration in (("accidental:double_sharp", 2), ("accidental:double_flat", -2), ("accidental:cautionary", None)):
        if target not in targets:
            continue
        for index, event in enumerate(events):
            if not event.notes or event.event_id in used or event.event_id in tied_events:
                continue
            note = event.notes[0]
            pitch = replace(note.written_pitch, alter=alteration) if alteration is not None else note.written_pitch
            register = registries[event.voice_id]
            if not register["written_min"] <= pitch.midi <= register["written_max"]:
                continue
            context = notation_context(score, event)
            revised = replace(note, written_pitch=pitch,
                sounding_midi=pitch.midi + context["transposition_semitones"] + 12 * context["ottava_octaves"],
                accidental_display="cautionary" if alteration is None else "force")
            events[index] = replace(event, notes=(revised, *event.notes[1:]))
            used.add(event.event_id)
            break
        else:
            raise ValueError("UNSATISFIED_TARGET:" + target)
    score = replace(score, events=tuple(events))
    if "grace:before" in targets:
        anchors = [e for e in score.events if e.notes and e.event_id not in used]
        if not anchors:
            raise ValueError("UNSATISFIED_TARGET:grace:before")
        anchor = anchors[score.seed % len(anchors)]
        state = active_state(score, anchor.display_staff_id, anchor.measure_index, anchor.onset)
        context = notation_context(score, anchor)
        pool = pitch_pool(state, registries[anchor.voice_id], ascending=True)
        size = 1 + score.seed % 4
        selected = sorted(pool, key=lambda p: (abs(p.diatonic - anchor.notes[0].written_pitch.diatonic), p.diatonic))[:size]
        offset = context["transposition_semitones"] + 12 * context["ottava_octaves"]
        notes = tuple(GraceNote(f"grace_{score.score_id}_{n:02d}", pitch, pitch.midi + offset,
            NotatedDuration(16)) for n, pitch in enumerate(reversed(selected)))
        grace.append(GraceGroup(f"gracegrp_{score.score_id}", anchor.event_id, notes, slashed=bool(score.seed % 2)))
    return replace(score, notation=replace(score.notation, controls=tuple(controls), graces=tuple(grace)))


def add_relations(score, intent):
    targets = intent["targets"]
    primary = [e for e in score.events if e.voice_id == score.voices[0].voice_id and e.notes]
    relations = list(score.relations)
    first, last = primary[0], primary[-1]
    # Ordinary phrases vary over 2--4 bars. Two-page requests deliberately
    # retain a cross-page spanner; a presence target alone is not a mandate to
    # stretch every phrase across the entire composition.
    phrase_bars = 2 + score.seed % 3
    phrase = [e for e in primary if e.measure_index <= phrase_bars]
    end = last if intent["layout"]["page_count"] == 2 else phrase[-1]
    if first != end:
        relations.append(Relation(f"slur_{score.score_id}", "slur", (first.event_id, end.event_id),
            (first.notes[0].note_id, end.notes[0].note_id), first.display_staff_id, first.voice_id, "above"))
    for target, staff, value in (("ottava:up", score.staves[0].staff_id, "1"), ("ottava:down", score.staves[-1].staff_id, "-1")):
        if target in targets:
            local = sorted((e for e in score.events if e.display_staff_id == staff and e.measure_index == 3 and e.notes), key=lambda e: (e.onset, e.voice_id))
            if len(local) < 2 or local[0].onset == local[-1].onset:
                raise ValueError("UNSATISFIED_TARGET:" + target)
            relations.append(Relation(f"ottava_{score.score_id}_{value}", "ottava", tuple(e.event_id for e in local), staff_id=staff, value=value))
    if "relation:tie" in targets or "rhythm:syncopation" in targets:
        by_voice = [e for e in score.events if e.voice_id == first.voice_id]
        pair = next(((a, b) for a, b in zip(by_voice, by_voice[1:]) if a.notes and b.kind == "note"
            and a.measure_index + 1 == b.measure_index and a.onset + a.duration == score.measures[a.measure_index - 1].duration
            and b.onset == 0), None)
        if pair is None:
            raise ValueError("UNSATISFIED_TARGET:relation:tie")
        left, right = pair
        note = replace(right.notes[0], written_pitch=left.notes[0].written_pitch)
        score = replace(score, events=tuple(replace(e, notes=(note,)) if e == right else e for e in score.events))
        relations.append(Relation(f"tie_{score.score_id}", "tie", (left.event_id, right.event_id),
            (left.notes[0].note_id, note.note_id), left.semantic_staff_id, left.voice_id))
    score = replace(score, relations=tuple(relations))
    revised = []
    for event in score.events:
        context = notation_context(score, event)
        offset = context["transposition_semitones"] + 12 * context["ottava_octaves"]
        revised.append(replace(event, notes=tuple(replace(n, sounding_midi=n.written_pitch.midi + offset) for n in event.notes)))
    return replace(score, events=tuple(revised))
