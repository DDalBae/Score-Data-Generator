"""Select source-owned leaf spans from existing pitched voice timelines."""
from dataclasses import replace
from fractions import Fraction
from score_data_generator.core.musical_notation import SpanRequest
from score_data_generator.core.notation_features import NotationControl
from score_data_generator.notation.registry import control_spec
from score_data_generator.notation.spans import SpanNotation


def _source_clearance(events, first, last, a, b):
    """Rank finite source leaf choices before native contour qualification.

    This is a conservative staff-step preference, never an actual-ink PASS.
    Native continuations cover half the endpoint pitch difference.
    """
    diatonic = lambda n: n.written_pitch.octave * 7 + "cdefgab".index(n.written_pitch.step)
    start, end = diatonic(a), diatonic(b)
    cost = 0.0
    for event in events:
        if (event.display_staff_id != first.display_staff_id
                or not (first.measure_index, first.onset) < (event.measure_index, event.onset) < (last.measure_index, last.onset)):
            continue
        center = start + (end - start) / 4 if event.measure_index == first.measure_index else end - (end - start) / 4
        cost += sum(max(0.0, 1.5 - abs(diatonic(note) - center)) for note in event.notes)
    return cost


def add_pitched_spans(score, notation):
    selected = sorted(t for t in notation.targets if t.startswith("glissando:") or t == "ornament:trill_extender")
    requests = {s.target: s for s in notation.spans}
    events = sorted((e for e in score.events if e.notes
        and all(hasattr(n, "written_pitch") and getattr(n, "sound_kind", "pitched") == "pitched" for n in e.notes)),
        key=lambda e: (e.measure_index, e.onset, e.voice_id, e.event_id))
    controls = list(score.notation_controls)
    for ordinal, target in enumerate(selected):
        request = requests.get(target, SpanRequest(target))
        endpoint = request.endpoint_selection
        kind, value = target.split(":", 1)
        pairs = []
        for first in events:
            if request.start_measure is not None and first.measure_index != request.start_measure:
                continue
            if endpoint is not None and (first.voice_id != endpoint.voice_id or first.onset != Fraction(*endpoint.start_onset)):
                continue
            for last in events:
                if (first.voice_id != last.voice_id or first.semantic_staff_id != last.semantic_staff_id
                        or first.display_staff_id != last.display_staff_id
                        or last.measure_index - first.measure_index != request.measure_span - 1
                        or (first.measure_index, first.onset) >= (last.measure_index, last.onset)):
                    continue
                if endpoint is not None and last.onset != Fraction(*endpoint.end_onset):
                    continue
                for a in reversed(first.notes):
                    for b in reversed(last.notes):
                        if endpoint is not None and (first.notes.index(a) != endpoint.start_leaf_index
                                or last.notes.index(b) != endpoint.end_leaf_index):
                            continue
                        delta = b.written_pitch.midi - a.written_pitch.midi
                        sounding = b.sounding_midi - a.sounding_midi
                        if kind == "glissando" and (not delta or delta * sounding <= 0
                                or request.direction is not None and request.direction != ("up" if delta > 0 else "down")):
                            continue
                        rank = ((-first.duration if kind == "ornament" else -int(first.kind == "chord" or last.kind == "chord")),
                            _source_clearance(events, first, last, a, b) if kind == "glissando" else 0,
                            first.measure_index, first.onset, first.voice_id, last.onset,
                            -a.written_pitch.midi, -b.written_pitch.midi, a.note_id, b.note_id)
                        pairs.append((rank, first, last, a, b))
        if not pairs:
            raise ValueError("PITCHED_SPAN_REQUEST_WITHOUT_LEGAL_ENDPOINTS:" + target)
        _, first, last, a, b = min(pairs, key=lambda row: row[0])
        controls.append(NotationControl(f"span_{score.score_id}_{ordinal:03d}", kind, value,
            (first.event_id, last.event_id), (a.note_id, b.note_id), first.display_staff_id, first.voice_id,
            performance_policy=control_spec(kind, value).performance_policy,
            span=SpanNotation(direction=request.direction, label=request.label,
                auxiliary_upper=request.auxiliary_upper, auxiliary_lower=request.auxiliary_lower)))
    return replace(score, notation=replace(score.notation, controls=tuple(controls)))
