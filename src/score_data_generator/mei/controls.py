"""Shared Core-v2 controls and nonmetrical grace encodings (MEI 5 CMN)."""
from __future__ import annotations

from score_data_generator.notation.registry import control_spec


def point_controls(parent, event, controls, node, *, note_id=None):
    for control in controls:
        if control.kind == "articulation" and control.event_ids == (event.event_id,):
            if control.note_ids != ((note_id,) if note_id is not None else ()):
                continue
            spec = control_spec(control.kind, control.value)
            node(parent, spec.mei_tag, control.control_id,
                 {**dict(spec.mei_attributes), "place": control.placement})


def measure_controls(measure, score, number, node, *, engraving=None, source=None):
    events = {event.event_id: event for event in score.events}
    from score_data_generator.core.tablature import is_tab_view
    from score_data_generator.notation.score_display import staff_numbers as display_numbers, voice_bindings
    source = score.as_mapping() if source is None else source
    staff_numbers = display_numbers(source)
    voice_numbers = {identity: row['layer_number'] for identity, row in voice_bindings(source).items()}
    tab_graph = source if is_tab_view(score) else None
    for control in getattr(score, "notation_controls", ()):
        spec = control_spec(control.kind, control.value)
        from score_data_generator.notation.tab_controls import binding, event_binding, event_attributes
        from score_data_generator.notation.spans import encode_control
        tab_point = binding(tab_graph, encode_control(control)) if tab_graph is not None else None
        if tab_point is not None:
            if events[control.event_ids[0]].measure_index != number:
                continue
            carrier = node(measure, 'dir', control.control_id, {
                'type': tab_point['type'], 'startid': '#'+tab_point['anchor'],
                'corresp': '#'+tab_point['event_id'], 'place': control.placement,
                'staff': staff_numbers[control.staff_id], 'layer': voice_numbers[control.voice_id]})
            for glyph in spec.glyphs(control.placement, control.strokes):
                node(carrier, 'symbol', attrs={'glyph.auth': 'smufl', 'glyph.num': 'U+'+glyph})
            continue
        if control.kind in {"articulation", "tremolo_single", "tremolo_pair", 'editorial'}:
            continue
        first = events[control.event_ids[0]]
        if first.measure_index != number:
            continue
        if getattr(score, 'fingering_plan', None) is not None and control.kind == 'fingering':
            from score_data_generator.notation.fingering_plan import control_selection
            layout = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else (engraving or {})
            selection = control_selection(source, control.control_id,
                layout.get('page_layout', {}).get('fingering'))
            if selection is not None and not selection['printed']:
                continue
        anchors = control.note_ids or control.event_ids
        attrs = {**dict(spec.mei_attributes), "startid": "#" + anchors[0],
                 "staff": staff_numbers[control.staff_id], "layer": voice_numbers[control.voice_id],
                 "place": control.placement}
        if len(control.event_ids) > 1 and control.kind != 'arpeggio':
            attrs["endid"] = "#" + anchors[-1]
        tab_event = event_binding(tab_graph, encode_control(control)) if tab_graph is not None else None
        if tab_event is not None:
            attrs.update(event_attributes(tab_graph, encode_control(control), tab_event))
        if control.kind == "arpeggio":
            attrs["plist"] = " ".join("#" + identity for identity in control.note_ids)
        if control.span is not None:
            from score_data_generator.notation.spans import mei_span_attributes
            attrs.update(mei_span_attributes(control.span))
        if control.occurrence is not None:
            from score_data_generator.notation.spans import encode_control
            from score_data_generator.notation.occurrences import attributes, text
            mapping = encode_control(control)
            attrs.update(attributes(mapping))
            if control.occurrence.attachment == 'boundary':
                from types import SimpleNamespace
                from .grouped import time_stamp
                attrs.pop('startid')
                attrs['tstamp'] = time_stamp(SimpleNamespace(staff_id=control.staff_id,
                    measure_index=first.measure_index, onset=first.onset + first.duration), score)
                attrs['corresp'] = '#' + first.event_id
            carrier = node(measure, spec.mei_tag, control.control_id, attrs, text(mapping))
            if control.occurrence.modifiers:
                glyph_text = carrier.text
                carrier.text = None
                words = node(carrier, 'rend', control.control_id + '_modifier', {'fontstyle': 'italic'},
                    ' '.join(control.occurrence.modifiers) + ' ')
                words.tail = glyph_text
        else:
            node(measure, spec.mei_tag, control.control_id, attrs,
                 control.value if control.kind == "dynamic" else spec.mei_text)
        if control.span is not None and control.span.label is not None:
            node(measure, "dir", control.control_id + "_label", {
                "startid": "#" + anchors[0], "staff": staff_numbers[control.staff_id],
                "layer": voice_numbers[control.voice_id], "place": control.placement,
                "corresp": "#" + control.control_id, "type": "glissando-label"}, control.span.label)


def grace_before(parent, score, event, groups, staff_numbers, node, *, after=False):
    from score_data_generator.core.notation import notation_context

    for group in groups:
        if group.anchor_event_id != event.event_id or (group.placement == 'after') != after:
            continue
        # MEI attach=post attaches to the following event, not the previous one.
        wrapper = node(parent, "graceGrp", group.group_id,
            {"attach": "pre" if after else "post", "grace": "unacc" if group.slashed else "acc",
             **({'type': 'explicit-grace-' + group.placement, 'corresp': '#' + group.anchor_event_id}
                if group.group_id.startswith('occurrence_') else {})})
        for note in group.notes:
            if getattr(note,"sound_kind",None)=="unpitched":
                staff=next(s for s in score.staves if s.staff_id==event.display_staff_id)
                node(wrapper,"note",note.note_id,{"loc":note.display_staff_step+staff.line_count-1,
                    "dur":note.notated_duration.base,"stem.mod":"1slash" if group.slashed else None,
                    "head.shape":"x" if note.notehead_kind=="x" else None})
                continue
            pitch = note.written_pitch
            context = notation_context(score, event)
            accidental = {-2: "ff", -1: "f", 0: "n", 1: "s", 2: "ss"}[pitch.alter]
            node(wrapper, "note", note.note_id, {"pname": pitch.step, "oct": pitch.octave,
                "dur": note.notated_duration.base, "dots": note.notated_duration.dots or None,
                "accid": accidental, "accid.ges": accidental,
                "oct.ges": pitch.octave + context["ottava_octaves"] if context["ottava_octaves"] else None,
                "stem.mod": "1slash" if group.slashed else None,
                "staff": (staff_numbers[event.display_staff_id]
                    if staff_numbers[event.display_staff_id] != staff_numbers[event.semantic_staff_id] else None)})


def tremolo_display_base(event, controls):
    for control in controls:
        if control.kind == "tremolo_pair" and event.event_id in control.event_ids:
            # Each alternating endpoint shows the *combined* duration; its
            # semantic metrical duration remains half that printed value.
            return event.notated_duration.base // 2
    return event.notated_duration.base
