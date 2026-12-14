"""Bounded printed pitched spans; playback interpolation stays uncomputed."""
from dataclasses import dataclass, fields


@dataclass(frozen=True, slots=True)
class SpanNotation:
    policy_id: str = "pitched-span-v1"
    direction: str | None = None
    label: str | None = None
    auxiliary_upper: str | None = None
    auxiliary_lower: str | None = None

    def validate(self, kind, value):
        if (self.policy_id != "pitched-span-v1"
                or (kind, value) not in {("glissando", "straight"), ("glissando", "wavy"), ("ornament", "trill_extender")}
                or self.direction not in {None, "up", "down"} or self.label not in {None, "gliss."}
                or self.auxiliary_upper not in {None, "natural", "sharp", "flat"}
                or self.auxiliary_lower not in {None, "natural", "sharp", "flat"}
                or self.auxiliary_upper is not None and self.auxiliary_lower is not None
                or kind == "glissando" and (self.auxiliary_upper or self.auxiliary_lower)
                or kind == "ornament" and (self.direction or self.label)):
            raise ValueError("UNSUPPORTED_PITCHED_SPAN_POLICY")


def encode_control(control):
    from score_data_generator.core.wire import json_value
    result = json_value(control)
    if control.span is None:
        del result["span"]
    if control.occurrence is None:
        del result["occurrence"]
    return result


def decode_control(value, path):
    from typing import get_type_hints
    from score_data_generator.core.notation_features import NotationControl
    from score_data_generator.core.wire import _wire_value
    legacy = {f.name for f in fields(NotationControl)} - {"span", "occurrence"}
    if type(value) is not dict or not legacy <= set(value) <= legacy | {"span", "occurrence"}:
        raise ValueError("INVALID_NOTATION_CONTROL_WIRE_FIELDS:" + path)
    if "span" in value and value["span"] is None:
        raise ValueError("NONCANONICAL_EMPTY_SPAN_FIELD")
    if "occurrence" in value and value["occurrence"] is None:
        raise ValueError("NONCANONICAL_EMPTY_OCCURRENCE_FIELD")
    hints = get_type_hints(NotationControl)
    return NotationControl(**{key: _wire_value(hints[key], item, path + "." + key) for key, item in value.items()})


def validate_pitched_span(score, control):
    span = control.span
    if type(span) is not SpanNotation:
        raise ValueError("UNTYPED_PITCHED_SPAN")
    span.validate(control.kind, control.value)
    if score.musical_notation is None or score.musical_notation.policy_id != "common-pitched-notation-v1":
        raise ValueError("PITCHED_SPAN_REQUIRES_EXPLICIT_COMMON_POLICY")
    events = {e.event_id: e for e in score.events}
    if len(control.event_ids) != 2 or len(control.note_ids) != 2 or any(i not in events for i in control.event_ids):
        raise ValueError("PITCHED_SPAN_ENDPOINT_CARDINALITY")
    first, last = (events[i] for i in control.event_ids)
    if (first.voice_id != last.voice_id or first.semantic_staff_id != last.semantic_staff_id
            or first.display_staff_id != last.display_staff_id or control.staff_id != first.display_staff_id
            or control.voice_id != first.voice_id or not 0 <= last.measure_index - first.measure_index <= 3
            or (first.measure_index, first.onset) >= (last.measure_index, last.onset)):
        raise ValueError("PITCHED_SPAN_TIME_OR_STAFF_VOICE_OWNER")
    leaves = [next((n for n in e.notes if n.note_id == identity), None)
              for e, identity in zip((first, last), control.note_ids)]
    if any(n is None or not hasattr(n, "written_pitch") or getattr(n, "sound_kind", "pitched") != "pitched" for n in leaves):
        raise ValueError("PITCHED_SPAN_LEAF_ENDPOINT_OWNER")
    if control.kind == "glissando":
        from score_data_generator.core.notation import active_state
        initial = active_state(score, control.staff_id, first.measure_index, first.onset)
        if any((s.clef_shape, s.clef_line) != (initial.clef_shape, initial.clef_line)
                for s in score.state_timeline if s.staff_id == control.staff_id
                and (first.measure_index, first.onset) <= (s.measure_index, s.onset) <= (last.measure_index, last.onset)):
            raise ValueError("NOT_IMPLEMENTED_GLISSANDO_CLEF_CHANGE_WITHIN_SPAN")
        written = leaves[1].written_pitch.midi - leaves[0].written_pitch.midi
        sounding = leaves[1].sounding_midi - leaves[0].sounding_midi
        if not written or not sounding or written * sounding <= 0:
            raise ValueError("GLISSANDO_DISTINCT_CONSISTENT_PITCH_DIRECTION")
        if span.direction is not None and span.direction != ("up" if written > 0 else "down"):
            raise ValueError("GLISSANDO_REQUESTED_PITCH_DIRECTION")


def mei_span_attributes(span):
    accidentals = {"natural": "n", "sharp": "s", "flat": "f"}
    return {"accidupper": accidentals.get(span.auxiliary_upper),
            "accidlower": accidentals.get(span.auxiliary_lower)}


def validate_span_requests(score):
    notation = score.musical_notation
    if notation is None or notation.policy_id != "common-pitched-notation-v1":
        return
    from .context_symbols import validate_source as validate_symbols
    automatic = validate_symbols(score.as_mapping())
    automatic_ids = {c['control_id'] for c in automatic['controls']}
    requests = {r.target: r for r in notation.spans}
    events = {e.event_id: e for e in score.events}
    selected = {}
    for control in score.notation_controls:
        if control.control_id in automatic_ids:
            continue  # Exact source replay above; ordinary span geometry remains required.
        if control.span is None:
            continue
        target = control.kind + ":" + control.value
        if target in selected or target not in notation.targets:
            raise ValueError("PITCHED_SPAN_TARGET_MEMBERSHIP")
        selected[target] = control
        from score_data_generator.core.musical_notation import SpanRequest
        request = requests.get(target, SpanRequest(target))
        first, last = (events[i] for i in control.event_ids)
        if (last.measure_index - first.measure_index + 1 != request.measure_span
                or request.start_measure is not None and first.measure_index != request.start_measure
                or any(getattr(control.span, key) != getattr(request, key)
                    for key in ("direction", "label", "auxiliary_upper", "auxiliary_lower"))):
            raise ValueError("PITCHED_SPAN_REQUEST_SOURCE_BINDING")
        endpoint = request.endpoint_selection
        if endpoint is not None:
            from fractions import Fraction
            if (first.voice_id != endpoint.voice_id or first.onset != Fraction(*endpoint.start_onset)
                    or last.onset != Fraction(*endpoint.end_onset)):
                raise ValueError("PITCHED_ENDPOINT_SELECTION_TIME_VOICE_BINDING")
            for event, identity, index in zip((first, last), control.note_ids,
                    (endpoint.start_leaf_index, endpoint.end_leaf_index)):
                if index >= len(event.notes) or event.notes[index].note_id != identity:
                    raise ValueError("PITCHED_ENDPOINT_SELECTION_LEAF_BINDING")
    expected = {t for t in notation.targets if t.startswith("glissando:") or t == "ornament:trill_extender"}
    if score.view_projection is None and expected != set(selected):
        raise ValueError("PITCHED_SPAN_REQUIRED_SOURCE_MISSING")
