"""Explicit new-plan document spans, retaining common relation/state owners."""
from dataclasses import replace
from score_data_generator.core.notation import notation_context
from score_data_generator.core.music_types import Note, Relation


def validate_continuity_spec(spec):
    if (type(spec) is not dict or set(spec) != {"span_kinds", "tie_at_page_boundary"}
            or type(spec["span_kinds"]) is not list
            or len(set(spec["span_kinds"])) != len(spec["span_kinds"])
            or not set(spec["span_kinds"]) <= {"slur", "hairpin", "ottava", "pedal"}
            or type(spec["tie_at_page_boundary"]) is not bool):
        raise ValueError("INVALID_DOCUMENT_CONTINUITY_SPEC")


def extend_document_spans(score, spec, intent):
    """Extend requested source spans; never fabricate native visual fragments."""
    validate_continuity_spec(spec)
    relations, controls = list(score.relations), list(score.notation_controls)
    events = {e.event_id: e for e in score.events}
    for kind in spec["span_kinds"]:
        matching = [r for r in relations if r.kind == kind]
        matching_controls = [c for c in controls if c.kind == kind
                             and (kind != "pedal" or c.value == "span")]
        if not matching and not matching_controls:
            raise ValueError("UNREQUESTED_DOCUMENT_SPAN:" + kind)
        for original in (*matching, *matching_controls):
            first = events[original.event_ids[0]]
            local = sorted((e for e in score.events if e.notes
                and e.voice_id == first.voice_id and e.display_staff_id == first.display_staff_id),
                key=lambda e: (e.measure_index, e.onset))
            if len(local) < 2:
                raise ValueError("DOCUMENT_SPAN_ANCHORS_MISSING")
            anchors = (local[0], local[-1])
            ids = tuple(e.event_id for e in (local if kind == "ottava" else anchors))
            notes = tuple(e.notes[0].note_id for e in anchors) if original.note_ids else ()
            updated = replace(original, event_ids=ids, note_ids=notes)
            target = relations if isinstance(original, Relation) else controls
            target[target.index(original)] = updated
    if spec["tie_at_page_boundary"]:
        pages = intent["layout"]["page_count"]
        if pages < 2:
            raise ValueError("DOCUMENT_TIE_REQUIRES_PAGE_BREAK")
        boundary = (len(score.measures) + pages - 1) // pages
        voice = score.voices[0].voice_id
        local = sorted((e for e in score.events if e.voice_id == voice),
                       key=lambda e: (e.measure_index, e.onset))
        pair = next(((a, b) for a, b in zip(local, local[1:])
            if a.measure_index == boundary and b.measure_index == boundary + 1
            and b.onset == 0
            and a.onset + a.duration == score.measures[boundary - 1].duration), None)
        if pair is None:
            raise ValueError("DOCUMENT_TIE_VALID_ADJACENT_ANCHORS_MISSING")
        left, right = pair
        # This explicit generation constraint prolongs one newly generated
        # pitch over the unchanged rhythmic boundary. A rest cell at either
        # endpoint becomes the required pitched cell before any rendering;
        # no post-render music/seed search is performed.
        source = left.notes[0] if left.notes else next(e.notes[0] for e in local if e.notes)
        left_note = left.notes[0] if left.notes else Note(left.event_id, source.written_pitch, source.sounding_midi)
        right_note = right.notes[0] if right.notes else Note(right.event_id, source.written_pitch, source.sounding_midi)
        note = replace(right_note, written_pitch=left_note.written_pitch)
        events[left.event_id] = replace(left, kind=left.kind if left.notes else "note",
            notes=left.notes if left.notes else (left_note,))
        events[right.event_id] = replace(right, kind=right.kind if right.notes else "note",
            notes=(note, *right.notes[1:]))
        relations = [r for r in relations if r.kind != "tie"]
        relations.append(Relation(f"tie_{score.score_id}_page", "tie",
            (left.event_id, right.event_id), (left_note.note_id, note.note_id),
            left.semantic_staff_id, left.voice_id))
    score = replace(score, events=tuple((events[e.event_id] for e in score.events)), relations=tuple(relations), notation=replace(score.notation, controls=tuple(controls)))
    revised = []
    for event in score.events:
        if getattr(event, "sound_kind", "pitched") == "unpitched":
            revised.append(event)
            continue
        context = notation_context(score, event)
        offset = context["transposition_semitones"] + 12 * context["ottava_octaves"]
        revised.append(replace(event, notes=tuple(replace(n,
            sounding_midi=n.written_pitch.midi + offset) for n in event.notes)))
    return replace(score, events=tuple(revised))
