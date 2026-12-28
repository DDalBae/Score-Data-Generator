"""One MEI serializer for the general Core-v1 semantic and engraving model.

MEI v5 CMN defines chord duration on its container, tuplet num/numbase,
cross-staff note@staff, secondary-beam breaksec, and octave start/end spans.
Written accid is distinct from accid.ges; oct.ges carries only the ottava
displacement, while staffDef trans.semi carries instrument transposition.
The fixed Verovio runtime verifies those semantics separately in native tests.

Primary specification references:
https://music-encoding.org/guidelines/v5/content/cmn.html
https://music-encoding.org/guidelines/v5/elements/note.html
https://book.verovio.org/toolkit-reference/output-formats.html
"""

from __future__ import annotations
from fractions import Fraction
import xml.etree.ElementTree as ET
from score_data_generator.core.notation import accidental_decisions, active_state, notation_context
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.score import Score
from score_data_generator.notation.score_display import staff_numbers, voice_bindings, compact, piano_rest_lines
from score_data_generator.core.compact_satb import typed_display_staves
from .controls import point_controls, measure_controls, grace_before, tremolo_display_base
from .navigation import boundary_attributes, navigation_controls
from .key_cancellation import cancellation_for_state, emit_cancellation, emit_destination
from .readability_hints import (TREMOL_TYPE,
    derive_readability_hints,
    native_policy_for_score,
    apply_local_visual_hints)


def _node(parent, tag, identity=None, attrs=None, text=None):
    values = {"xml:id": identity} if identity else {}
    values.update({key: str(value) for key, value in (attrs or {}).items() if value is not None})
    result = ET.SubElement(parent, tag, values)
    result.text = text
    return result


def _key(fifths):
    return str(abs(fifths)) + ("s" if fifths > 0 else "f") if fifths else "0"


def _meter(state):
    display = getattr(state, "meter_display", "numeric")
    count = "+".join(map(str, state.beat_groups)) if display == "additive" else state.meter_count
    return {"meter.count": count, "meter.unit": state.meter_unit,
            "meter.sym": {"common": "common", "cut": "cut"}.get(display)}


def _staff_definition(parent, score, staff, state, *, initial, state_display=False, axes=None):
    from score_data_generator.core.tablature import is_tab_view
    if is_tab_view(score):
        from .tablature import tab_staff_definition
        return tab_staff_definition(parent, score, staff, state, _node)
    if state_display and not initial:
        attrs = {'n': staff.number}
        if getattr(score,'ensemble_context',None) is not None:
            from score_data_generator.notation.state_display import previous_state
            prior=previous_state(score,state)
            if prior is not None and (prior.transposition_semitones,prior.transposition_diatonic)!=(
                    state.transposition_semitones,state.transposition_diatonic):
                attrs.update({'trans.semi':state.transposition_semitones,'trans.diat':state.transposition_diatonic})
        if 'clef' in axes:
            attrs.update({'clef.shape': state.clef_shape, 'clef.line': state.clef_line})
        definition = _node(parent, 'staffDef', state.state_id, attrs)
        if 'key' in axes and state.clef_shape != 'perc':
            emit_destination(definition, score, state, _node)
        return definition
    attrs = {"n": staff.number, "lines": staff.line_count, "clef.shape": state.clef_shape,
        "clef.line": state.clef_line, "key.sig": _key(state.key_fifths)}
    attrs.update({"trans.semi": state.transposition_semitones,
                  "trans.diat": state.transposition_diatonic})
    if state.clef_shape == "perc":
        attrs.pop("key.sig")
        attrs.pop("trans.semi")
        attrs.pop("trans.diat")
        if staff.line_count == 1:
            attrs["ontheline"] = "true"
    if hasattr(state, "key_mode"):
        attrs["key.mode"] = state.key_mode
    cancelled = cancellation_for_state(score, state) if not initial else ()
    if cancelled:
        # A key.mode shorthand would itself create an attribute keySig and
        # mask the explicit child, so both key shorthands move to the child.
        target, mode = attrs.pop("key.sig"), attrs.pop("key.mode")
        definition = _node(parent, "staffDef", state.state_id, attrs)
        _node(definition, "keySig", state.state_id + "_automatic_key_suppressed",
            {"sig": target, "mode": mode, "visible": "false"})
        return definition
    return _node(parent, "staffDef", state.state_id, attrs)


def _score_definition(parent, score, engraving=None):
    state = active_state(score, score.staves[0].staff_id, 1)
    attrs = _meter(state)
    definition = _node(parent, "scoreDef", f"scoredef_{score.score_id}", attrs)
    page = engraving.layout.page_layout if engraving is not None and engraving.layout else None
    if score.profile.is_grouped or (page is not None and page.part_label_display is not None
                                    and score.percussion is not None and score.percussion.groove is not None):
        from .grouped import score_groups
        score_groups(definition, score, _node, _staff_definition, engraving)
        return
    root_group = _node(definition, "staffGrp", f"staffgrp_{score.score_id}",
        {"symbol": "bracket" if len(score.parts) > 1 else None, "bar.thru": "false"})
    for part in score.parts:
        staves = tuple(staff for staff in score.staves if staff.part_id == part.part_id)
        group = _node(root_group, "staffGrp", f"staffgrp_{score.score_id}_{part.part_id}",
            {"symbol": "brace" if len(staves) > 1 else None,
             "bar.thru": "true" if len(staves) > 1 else "false"})
        _node(group, "label", f"label_{score.score_id}_{part.part_id}", text=part.label)
        _node(group, "labelAbbr", f"labelabbr_{score.score_id}_{part.part_id}", text=part.abbreviation)
        for staff in staves:
            state = active_state(score, staff.staff_id, 1)
            _staff_definition(group, score, staff, state, initial=True)


class _EventWriter:
    def __init__(self, score, engraving=None):
        self.score = score
        self.accidentals = accidental_decisions(score)
        self.source = score.as_mapping()
        self.staff_numbers = staff_numbers(self.source)
        self.bindings = voice_bindings(self.source)
        self.rest_lines = piano_rest_lines(self.source)
        self.voices = {voice.voice_id: voice for voice in score.voices}
        self.groups = {relation.relation_id: relation for relation in score.relations
                       if relation.kind in {"beam", "tuplet"}}
        self.nested_starts = {}
        by_event={e.event_id:e for e in score.events}
        for group in self.groups.values():
            if hasattr(group, "parent_tuplet_id"):
                self.nested_starts.setdefault(group.event_ids[0], []).append(group.relation_id)
                if hasattr(group,'logical_leaves') or hasattr(group,'fragment_policy'):
                    seen_bars=set()
                    for identity in group.event_ids:
                        number=by_event[identity].measure_index
                        if number not in seen_bars:
                            self.nested_starts.setdefault(identity,[]).append(group.relation_id)
                            seen_bars.add(number)
        self.breaks = {split.after_event_id: split.remaining_levels for relation in score.relations
                       if relation.kind == "beam" for split in relation.breaks}
        self.controls = getattr(score, "notation_controls", ())
        self.graces = getattr(score, "grace_groups", ())
        self.tremolos = {control.event_ids[0]: control for control in self.controls
                         if control.kind in {"tremolo_single", "tremolo_pair"}}
        self.emitted_clefs = set()
        self.piano_clef_carriers = None
        if getattr(score, "piano_display_plan", None) is not None:
            from score_data_generator.notation.piano_display import clef_layer_carriers
            from score_data_generator.notation.state_display import changed_axes, previous_state
            self.piano_clef_carriers = {row['mei_id']: (state.state_id, row)
                for state in score.state_timeline if state.onset
                and "clef" in changed_axes(previous_state(score, state), state)
                for row in clef_layer_carriers(score, state)}
        self.readability = ({"stem_overrides": [], "slur_overrides": []}
            if score.temporal_domain is not None else derive_readability_hints(score))
        from score_data_generator.notation.slur_placement import merge_readability_hints
        self.readability = merge_readability_hints(score, engraving, self.readability)
        self.stem_hints = {row["event_id"]: row for row in self.readability["stem_overrides"]}

    def sequence(self, parent, events, opened=frozenset()):
        index = 0
        while index < len(events):
            first = events[index]
            # A metric boundary preceding a group belongs to its layer, not
            # inside the beam/tuplet (the native provider ignores it there).
            from score_data_generator.notation.metric_segments import selected as segmented
            policy = getattr(getattr(getattr(self.score, 'musical', None), 'grammar_plan', None), 'policy', None)
            if segmented(policy) and not opened:
                self.clefs_before(parent, first)
            tremolo = self.tremolos.get(first.event_id)
            if tremolo and tremolo.control_id not in opened:
                from score_data_generator.notation.registry import control_spec
                spec = control_spec(tremolo.kind, tremolo.value)
                members = events[index:index + len(tremolo.event_ids)]
                if tuple(event.event_id for event in members) != tremolo.event_ids:
                    raise ValueError("INVALID_TREMOLO_MEMBERSHIP")
                # Pinned BTrem draws slash count relative to max(dur,quarter),
                # so the measured unit is duration-aware for eighth/64th notes.
                attrs = {"unitdur": max(first.notated_duration.base, 4) * 2 ** tremolo.strokes}
                if tremolo.kind == "tremolo_pair":
                    attrs["beams"] = tremolo.strokes
                    hint = self.stem_hints.get(first.event_id)
                    if hint:
                        attrs.update(type=TREMOL_TYPE,
                            corresp=" ".join("#" + identity for identity in hint["mixed_beam_ids"]))
                child = _node(parent, spec.mei_tag, tremolo.control_id, attrs)
                self.sequence(child, members, opened | {tremolo.control_id})
                index += len(members)
                continue
            group_ids = tuple(dict.fromkeys((first.beam_group_id, first.tuplet_group_id,
                *self.nested_starts.get(first.event_id, ()))))
            candidates = [self.groups[identity] for identity in group_ids if identity and identity not in opened]
            if candidates:
                group = max(candidates, key=lambda candidate: (len(candidate.event_ids), candidate.kind == "tuplet"))
                group_members=group.event_ids
                carrier_id=group.relation_id
                if hasattr(group,'logical_leaves') or hasattr(group,'fragment_policy'):
                    local={e.event_id for e in events}
                    group_members=tuple(i for i in group.event_ids if i in local)
                    carrier_id=f'{group.relation_id}__bar_{first.measure_index:03d}'
                members = events[index:index + len(group_members)]
                if tuple(event.event_id for event in members) != group_members:
                    raise ValueError("NOT_IMPLEMENTED_OVERLAPPING_STRUCTURAL_HIERARCHY")
                if group.kind == "tuplet":
                    attrs = {"num": group.ratio[0], "numbase": group.ratio[1],
                        "bracket.visible": "true", "num.visible": "true", "num.format": "count"}
                    plan = getattr(getattr(self.score, "musical", None), "grammar_plan", None)
                    presentation = getattr(getattr(plan, "policy", None), "tuplet_presentation", None)
                    if presentation is not None:
                        attrs.update({"num.format": "count" if presentation.number_format == "number" else "ratio",
                            "bracket.visible": None if presentation.bracket == "auto" else "true" if presentation.bracket == "visible" else "false"})
                else:
                    attrs = {"place": group.value if group.value == "mixed" else None}
                child = _node(parent, group.kind, carrier_id, attrs)
                self.sequence(child, members, opened | {group.relation_id})
                index += len(members)
            else:
                self.event(parent, first)
                index += 1

    def clefs_before(self, parent, event):
        """A selected piano clef changes one physical staff, across its voices."""
        from score_data_generator.notation.metric_segments import selected, carriers
        policy = getattr(getattr(getattr(self.score, 'musical', None), 'grammar_plan', None), 'policy', None)
        if selected(policy):
            for state, axis, identity, visible in carriers(self.score, event):
                if identity in self.emitted_clefs:
                    continue
                attrs = ({'count':state.meter_count, 'unit':state.meter_unit} if axis=='meter' else
                    {'shape':state.clef_shape,'line':state.clef_line})
                if not visible:
                    attrs['visible']='false'
                _node(parent, 'meterSig' if axis=='meter' else 'clef', identity, attrs)
                self.emitted_clefs.add(identity)
            return
        if self.piano_clef_carriers is not None:
            states = {state.state_id: state for state in self.score.state_timeline}
            for identity, (state_id, row) in self.piano_clef_carriers.items():
                if row['event_id'] != event.event_id or identity in self.emitted_clefs:
                    continue
                state = states[state_id]
                attrs = {"shape": state.clef_shape, "line": state.clef_line}
                if not row['visible']:
                    attrs.update(visible="false", corresp="#" + state_id + "_staff_clef")
                _node(parent, "clef", identity, attrs)
                self.emitted_clefs.add(identity)
            return
        for state in (() if self.score.temporal_domain is not None else self.score.state_timeline):
            if not (state.onset and state.staff_id == event.semantic_staff_id
                    and state.measure_index == event.measure_index and state.onset == event.onset):
                continue
            key, identity = (state.state_id, event.voice_id), state.state_id + "_" + event.voice_id
            if key not in self.emitted_clefs:
                _node(parent, "clef", identity, {"shape": state.clef_shape, "line": state.clef_line})
                self.emitted_clefs.add(key)

    def event(self, parent, event):
        from score_data_generator.core.tablature import is_tab_view
        if is_tab_view(self.score):
            from .tablature import tab_event
            tab_event(parent, self.score, event, _node, breaksec=self.breaks.get(event.event_id))
            return
        if event.kind == "mrest":
            if self.piano_clef_carriers is not None:
                self.clefs_before(parent, event)
            _node(parent, "mRest", event.event_id)
            return
        self.clefs_before(parent, event)
        grace_before(parent, self.score, event, self.graces, self.staff_numbers, _node)
        duration = event.notated_duration
        attrs = {"dur": tremolo_display_base(event, self.controls), "dots": duration.dots or None,
            "staff": self.staff_numbers[event.display_staff_id] if self.staff_numbers[event.display_staff_id] != self.staff_numbers[event.semantic_staff_id] else None,
            "stem.dir": self.stem_hints.get(event.event_id, {}).get(
                "stem_dir", self.bindings[event.voice_id]["stem_direction"]),
            "breaksec": self.breaks.get(event.event_id)}
        from score_data_generator.notation.harmonics import bindings
        harmonics = [r for r in bindings(self.score) if r.event_id == event.event_id]
        if harmonics:
            chord = _node(parent, "chord", "harmonic_chord_" + event.event_id,
                {**attrs, "type":"harmonic-base-and-touch", "corresp":"#" + event.event_id})
            for note in event.notes:
                self.note(chord, note, event, {})
            for harmonic in harmonics:
                pitch = harmonic.touch_pitch
                _node(chord, "note", harmonic.control_id + "_touch", {"pname":pitch.step,"oct":pitch.octave,
                    "accid":{-2:"ff",-1:"f",0:"n",1:"s",2:"ss"}[pitch.alter],
                    "accid.ges":{-2:"ff",-1:"f",0:"n",1:"s",2:"ss"}[pitch.alter],
                    "head.shape":"diamond", "type":"harmonic-touch-reference", "corresp":"#" + harmonic.note_id})
            if event.kind == "chord":
                point_controls(chord, event, self.controls, _node)
        elif event.kind == "chord":
            chord = _node(parent, "chord", event.event_id, attrs)
            for note in event.notes:
                self.note(chord, note, event, {})
            point_controls(chord, event, self.controls, _node)
        elif event.kind == "note":
            self.note(parent, event.notes[0], event, attrs)
        elif event.kind == "rhythm":
            # This is a pitch-unspecified source event. MEI's staff locator is
            # a print carrier only: do not invent pname/octave or a tone leaf.
            staff = next(s for s in self.score.staves if s.staff_id == event.display_staff_id)
            _node(parent, "note", event.event_id, {**attrs,
                "loc": event.display_staff_step + staff.line_count - 1,
                "head.shape": "slash"})
        else:
            attrs.pop("stem.dir", None)
            if (event.kind == "rest" and getattr(self.score.musical, "piano_layout", None) is not None
                    and next(v for v in self.score.voices if v.voice_id == event.voice_id).role == "broken_chord"):
                # LH1's up-stem comping voice has stable local number 2.
                # Native layer-number defaults put its rests among down-stem
                # bass ink. A staff-relative rest locator keeps that voice above.
                attrs["loc"] = 12
            elif (event.kind == "rest" and event.voice_id in self.rest_lines
                    and event.display_staff_id == event.semantic_staff_id):
                attrs["loc"] = self.rest_lines[event.voice_id]
            _node(parent, event.kind, event.event_id, attrs)
        grace_before(parent, self.score, event, self.graces, self.staff_numbers, _node, after=True)

    def note(self, parent, note, event, attrs):
        if getattr(note, "sound_kind", None) == "unpitched":
            # MEI loc is a backend *display* locator, never a musical pitch.
            staff = next(s for s in self.score.staves if s.staff_id == event.display_staff_id)
            result = _node(parent, "note", note.note_id, {**attrs,
                "loc": note.display_staff_step + staff.line_count - 1,
                "head.shape": "x" if note.notehead_kind == "x" else None,
                "head.mod": "paren" if note.technique == 'ghost' else None})
            if event.kind == "note":
                point_controls(result, event, self.controls, _node)
            return
        pitch = note.written_pitch
        context = notation_context(self.score, event)
        attrs = {**attrs, "pname": pitch.step, "oct": pitch.octave,
            "accid": self.accidentals[note.note_id],
            "accid.ges": {-2: "ff", -1: "f", 0: "n", 1: "s", 2: "ss"}[pitch.alter],
            "oct.ges": pitch.octave + context["ottava_octaves"] if context["ottava_octaves"] else None}
        from score_data_generator.notation.harmonics import offset as harmonic_offset
        harmonic_octaves = harmonic_offset(self.score, note.note_id) // 12
        if harmonic_octaves:
            attrs["oct.ges"] = pitch.octave + context["ottava_octaves"] + harmonic_octaves
        editorial = [c for c in self.controls if c.kind == 'editorial' and c.note_ids == (note.note_id,)]
        if any(c.value == 'notehead_parentheses' for c in editorial):
            attrs['head.mod'] = 'paren'
        accidental_editorial = next((c for c in editorial if c.value != 'notehead_parentheses'), None)
        if note.accidental_display == "cautionary":
            visible = attrs.pop("accid")
            gestural = attrs.pop("accid.ges")
        else:
            visible = None
        if accidental_editorial is not None:
            attrs.pop('accid', None)
            gestural = attrs.pop('accid.ges')
            visible = None
        result = _node(parent, "note", note.note_id, attrs)
        if accidental_editorial is not None:
            from score_data_generator.notation.spans import encode_control
            from score_data_generator.notation.occurrences import attributes
            _node(result, 'accid', accidental_editorial.control_id,
                {**attributes(encode_control(accidental_editorial)), 'accid.ges': gestural})
        if event.kind == "chord":
            point_controls(result, event, self.controls, _node, note_id=note.note_id)
        if visible:
            _node(result, "accid", note.note_id + "_cautionary",
                  {"accid": visible, "accid.ges": gestural, "enclose": "paren"})
        if event.kind == "note":
            point_controls(result, event, self.controls, _node)


def _native_tie_order(score, events, *, metrical_playback=False):
    """The incoming edge at a sustained leaf must reach the MIDI importer first."""
    relations = score.relations
    policy = getattr(getattr(getattr(score, "musical", None), "grammar_plan", None), "policy", None)
    ordered = bool(getattr(policy, "state_context", None))
    if metrical_playback and not ordered:
        # Measure order already resolves dependencies from preceding bars.
        # Within one bar a section-boundary edge can precede its own incoming tie.
        seen_starts = set()
        for tie in relations:
            if tie.kind != "tie":
                continue
            bar = events[tie.event_ids[0]].measure_index
            if (bar, tie.note_ids[1]) in seen_starts:
                ordered = True
                break
            seen_starts.add((bar, tie.note_ids[0]))
    if not ordered:
        return relations
    ties = iter(sorted((r for r in relations if r.kind == "tie"), key=lambda r:
        (events[r.event_ids[0]].measure_index, events[r.event_ids[0]].onset, r.relation_id)))
    return tuple(next(ties) if r.kind == "tie" else r for r in relations)


def _controls(measure, number, slur_hints, *, source, events, relations):
    numbers = staff_numbers(source)
    voice_numbers = {identity: row["layer_number"] for identity, row in voice_bindings(source).items()}
    for relation in relations:
        if hasattr(relation,'logical_leaves'):
            # Pinned native ignores tupletSpan. Real local-ratio containers
            # emit fragments; source leaves and global hierarchy stay intact.
            continue
        if relation.kind in {"beam", "tuplet"}:
            continue
        first, last = events[relation.event_ids[0]], events[relation.event_ids[-1]]
        if first.measure_index != number:
            continue
        start = relation.note_ids[0] if relation.note_ids else first.event_id
        end = relation.note_ids[-1] if relation.note_ids else last.event_id
        attrs = {"startid": "#" + start, "staff": numbers[relation.staff_id],
                 "layer": voice_numbers.get(relation.voice_id)}
        tag = relation.kind
        if relation.kind == "dynamic":
            _node(measure, "dynam", relation.relation_id, {**attrs, "place": "below"}, relation.value)
            continue
        attrs["endid"] = "#" + end
        if relation.kind == "hairpin":
            attrs.update({"form": relation.value, "place": "below"})
        elif relation.kind == "ottava":
            tag = "octave"
            attrs.update({"dis": 8, "dis.place": "above" if relation.value == "1" else "below"})
        elif relation.kind == "slur":
            hint = slur_hints.get(relation.relation_id)
            attrs["curvedir"] = hint["curvedir"] if hint else relation.value or "above"
            if hint:
                attrs.update(type=hint.get("native_type", "omr-readability-departure-slur-v1"),
                    corresp=" ".join("#" + identity for identity in
                        hint.get("native_corresp_ids", hint["mixed_beam_ids"])))
                if "start_ho_vu" in hint:
                    attrs["startho"] = f"{hint['start_ho_vu']}vu"
        _node(measure, tag, relation.relation_id, attrs)


def _repeat_rest_duration(node, event):
    """A full source-bar rest is not a rest for the combined print container."""
    if node.tag!='mRest':
        return
    if event is None or event.kind!='mrest' or list(node) or set(node.attrib)!={'xml:id'}:
        raise ValueError('MEASURE_REPEAT_TWO_BAR_REST_SOURCE')
    for base in (1,2,4,8,16,32,64,128,256,512,1024):
        for dots in range(4):
            if Fraction(1,base)*(2-Fraction(1,2**dots))==event.duration:
                node.tag='rest';node.set('dur',str(base))
                if dots:node.set('dots',str(dots))
                return
    raise ValueError('MEASURE_REPEAT_TWO_BAR_REST_DURATION')


def _merge_repeat_tokens(root, score, tokens, bindings):
    """Print two logical bars in one native container, with ordinary barlines."""
    from decimal import Decimal
    from .grouped import time_stamp
    parents={child:parent for parent in root.iter() for child in parent}
    measures={n.get('xml:id'):n for n in root.iter('measure')}
    events={e.event_id:e for e in score.events}
    harmonies={h.harmony_id:h for h in score.harmonies}
    repeats={r.repeat_id:r for r in score.measure_repeats.repeats}
    numbers=staff_numbers(score.as_mapping())
    layer_voices={(str(numbers[bindings[v.voice_id]['display_staff_id']]),
        str(bindings[v.voice_id]['layer_number'])):v.voice_id for v in score.voices}
    for token in tokens:
        first,second=(measures[identity] for identity in token['source_measure_ids'])
        row=repeats[token['token_id']]
        if parents[first] is not parents[second]:
            raise ValueError('MEASURE_REPEAT_TWO_BAR_MEI_COLLAPSE_BOUNDARY')
        siblings=list(parents[first])
        if siblings.index(second)!=siblings.index(first)+1:
            raise ValueError('MEASURE_REPEAT_TWO_BAR_MEI_COLLAPSE_BOUNDARY')
        first_staves={s.get('n'):s for s in first.findall('staff')}
        second_staves={s.get('n'):s for s in second.findall('staff')}
        if first_staves.keys()!=second_staves.keys() or len(first_staves)!=len(score.staves):
            raise ValueError('MEASURE_REPEAT_TWO_BAR_MEI_STAFF_COVERAGE')
        for number,first_staff in first_staves.items():
            second_staff=second_staves[number]
            left={n.get('n'):n for n in first_staff.findall('layer')}
            right={n.get('n'):n for n in second_staff.findall('layer')}
            if left.keys()!=right.keys() or len(left)!=len(first_staff) or len(right)!=len(second_staff):
                raise ValueError('MEASURE_REPEAT_TWO_BAR_MEI_LAYER_COVERAGE')
            for layer_number,first_layer in left.items():
                voice_id=layer_voices.get((number,layer_number));second_layer=right[layer_number]
                if voice_id is None:
                    raise ValueError('MEASURE_REPEAT_TWO_BAR_MEI_LAYER_OWNER')
                if voice_id==row.voice_id:
                    if (len(first_layer)!=1 or first_layer[0].tag!='mRpt2'
                            or first_layer[0].get('xml:id')!=row.repeat_id
                            or any(n.tag!='keySig' or '_courtesy_cancellation' not in n.get('xml:id','')
                                for n in second_layer)):
                        raise ValueError('MEASURE_REPEAT_TWO_BAR_MEI_COLLAPSE_CONTENT')
                    # A genuine following-state courtesy remains at the end of
                    # the full pair. It adds no sounding time or invented ink.
                    first_layer.extend(list(second_layer))
                elif voice_id in getattr(row, 'voice_ids', ()):
                    if len(first_layer) or len(second_layer):
                        raise ValueError('MEASURE_REPEAT_V3_SECONDARY_INK')
                else:
                    for layer in (first_layer,second_layer):
                        for node in layer.iter():
                            _repeat_rest_duration(node,events.get(node.get('xml:id')))
                    _node(first_layer,'barLine',row.repeat_id+'_boundary_'+voice_id,{'form':'single'})
                    first_layer.extend(list(second_layer))
        for node in list(second):
            if node.tag=='staff':
                continue
            if 'tstamp2' in node.attrib:
                raise ValueError('MEASURE_REPEAT_TWO_BAR_TIMESTAMP_SPAN')
            if 'tstamp' in node.attrib:
                harmony=harmonies.get(node.get('xml:id'))
                if (node.tag!='harm' or harmony is None or harmony.anchor.measure_index!=row.target_measure_numbers[1]
                        or node.get('tstamp')!=time_stamp(harmony.anchor,score)):
                    raise ValueError('MEASURE_REPEAT_TWO_BAR_TIMESTAMP_OWNER')
                state=active_state(score,harmony.anchor.staff_id,harmony.anchor.measure_index,harmony.anchor.onset)
                span=next(m.duration for m in score.measures if m.number==row.target_measure_number)*state.meter_unit
                node.set('tstamp',format(Decimal(node.get('tstamp'))+Decimal(span.numerator)/Decimal(span.denominator),'f'))
            elif 'startid' not in node.attrib:
                raise ValueError('MEASURE_REPEAT_TWO_BAR_CONTROL_OWNER')
            first.append(node)
        parents[second].remove(second)


class _UncacheableMeiInput(Exception):
    """A cache eligibility decision, never a replacement domain error."""


def _mei_typed_snapshot(score, engraving, measure_repeats, beat_repeats, metrical_playback):
    """Copy every typed field, including fields omitted by historical codecs.

    Tags distinguish dataclass/enum types, tuple/list and bool/int aliases.
    No claimed source hash or persisted validation receipt is the cache key.
    Unsupported/cyclic values use the unchanged serializer instead.
    """
    from dataclasses import fields, is_dataclass
    from enum import Enum
    from math import isfinite
    from sys import modules
    active = set()
    visited = 0

    def declared_type(kind):
        # A caller-created class with a copied module/qualname is not the
        # actual typed owner and must not alias a successful entry.
        owner = modules.get(kind.__module__)
        for name in kind.__qualname__.split('.'):
            if owner is None or not hasattr(owner, '__dict__'):
                return False
            owner = vars(owner).get(name)
        return owner is kind

    def snapshot(value, depth=0):
        nonlocal visited
        visited += 1
        # This bounds only optional memo preparation, not accepted music.
        if depth > 128 or visited > 1_000_000:
            raise _UncacheableMeiInput
        kind = type(value)
        if value is None:
            return ['none']
        if kind is bool:
            return ['bool', value]
        if kind is int:
            if value.bit_length() > 4096:
                raise _UncacheableMeiInput
            return ['int', value]
        if kind is float:
            if not isfinite(value):
                raise _UncacheableMeiInput
            return ['float', value.hex()]
        if kind is str:
            # Keep even non-NFC/surrogate text eligible for its original error
            # path; strict JSON must not introduce a new normalization error.
            return ['str', value.encode('utf-8', errors='surrogatepass').hex()]
        if kind is Fraction:
            return ['fraction', snapshot(value.numerator), snapshot(value.denominator)]
        if isinstance(value, Enum) and declared_type(kind):
            return ['enum', kind.__module__, kind.__qualname__, value.name]
        dataclass = (is_dataclass(value) and not isinstance(value, type)
            and kind.__module__.startswith('score_data_generator.')
            and kind.__dataclass_params__.frozen and declared_type(kind))
        if not dataclass and kind not in (tuple, list, dict):
            raise _UncacheableMeiInput
        identity = id(value)
        if identity in active:
            raise _UncacheableMeiInput
        active.add(identity)
        try:
            if dataclass:
                return ['dataclass', kind.__module__, kind.__qualname__,
                    [[field.name, snapshot(getattr(value, field.name), depth + 1)]
                        for field in fields(value)]]
            if kind is dict:
                return ['dict', [[snapshot(key, depth + 1), snapshot(item, depth + 1)]
                    for key, item in value.items()]]
            return ['tuple' if kind is tuple else 'list',
                [snapshot(item, depth + 1) for item in value]]
        finally:
            active.remove(identity)

    return dict(score=snapshot(score), engraving=snapshot(engraving),
        expand_measure_repeats=snapshot(measure_repeats),
        expand_beat_repeats=snapshot(beat_repeats), metrical_playback=snapshot(metrical_playback))


from score_data_generator.dataset.validation_session import source_validation_scope

@source_validation_scope()
def write_general_mei(score: Score, engraving: EngravingPlan, *, expand_measure_repeats=False,
                      expand_beat_repeats=False, metrical_playback=False) -> bytes:
    """Reuse exact serialization only inside an existing bounded operation."""
    def cold():
        return _write_general_mei_uncached(score, engraving,
            expand_measure_repeats=expand_measure_repeats,
            expand_beat_repeats=expand_beat_repeats, metrical_playback=metrical_playback)
    if (type(score) is not Score or type(engraving) is not EngravingPlan
            or score.temporal_domain is not None):
        return cold()
    def inputs():
        return _mei_typed_snapshot(score, engraving,
            expand_measure_repeats, expand_beat_repeats, metrical_playback)
    try:
        problem = inputs()
    except (_UncacheableMeiInput, RecursionError):
        return cold()
    from score_data_generator.dataset.validation_session import operation_computation_result
    def unchanged():
        try:
            current = inputs()
        except (_UncacheableMeiInput, RecursionError) as error:
            raise ValueError('MEI_OPERATION_INPUT_CHANGED') from error
        if current != problem:
            raise ValueError('MEI_OPERATION_INPUT_CHANGED')
    def calculate():
        result = cold()  # Original validation and error order remain intact.
        unchanged()
        # Retain immutable XML bytes directly, without a double-sized hex JSON.
        return result
    result, _ = operation_computation_result('mei_general_serialization',
        'complete_typed_input_v1', problem, calculate, result_type='bytes')
    unchanged()
    return result


def _write_general_mei_uncached(score: Score, engraving: EngravingPlan, *, expand_measure_repeats=False,
                              expand_beat_repeats=False, metrical_playback=False) -> bytes:
    if type(metrical_playback) is not bool:
        raise ValueError("INVALID_METRICAL_PLAYBACK_TIE_CONTEXT")
    if score.temporal_domain is not None:
        if expand_measure_repeats or expand_beat_repeats:
            raise ValueError("LOCAL_TIME_REPEAT_PROJECTION_UNSELECTED")
        from .local_time import write
        return write(score, engraving)
    score.validate()
    engraving.validate(score)
    from score_data_generator.notation.repeat_display import printed_tokens, print_expanded
    repeat_tokens=(() if expand_measure_repeats else tuple(t for t in printed_tokens(score,engraving)
        if t['kind']=='measure_repeat'))
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    grammar_policy = getattr(getattr(getattr(score, "musical", None), "grammar_plan", None), "policy", None)
    grouped_meter = grouped_meter_selected(grammar_policy)
    from score_data_generator.notation.tonal_context import selected as tonal_selected
    tonal = tonal_selected(grammar_policy)
    from score_data_generator.notation.state_display import selected as state_display_selected, changed_axes, previous_state
    state_display = state_display_selected(engraving)
    if getattr(engraving, "native_readability", None) != native_policy_for_score(score):
        raise ValueError("NATIVE_READABILITY_SOURCE_BINDING_MISMATCH")
    root = ET.Element("mei", {"xmlns": "http://www.music-encoding.org/ns/mei", "meiversion": "5.0"})
    description = _node(_node(root, "meiHead"), "fileDesc")
    _node(_node(description, "titleStmt"), "title", text="Synthetic " + score.family.replace("_", " "))
    _node(_node(description, "pubStmt"), "p", text="Generated independently by OMR Factory Core-v1")
    body = _node(_node(root, "music"), "body")
    document = _node(_node(body, "mdiv", f"mdiv_{score.score_id}"), "score", f"score_{score.score_id}")
    _score_definition(document, score, engraving)
    section = _node(document, "section", f"section_{score.score_id}")
    # An encoded one-system document has no interior break. The provider
    # otherwise falls back to automatic wrapping, changing its frozen layout.
    # Select the initial boundary only for the explicit mixed-ensemble route;
    # historical requests and multi-system XML remain byte-for-byte unchanged.
    from score_data_generator.notation.capability_routing import mixed_selected
    if len(engraving.systems) == 1 and mixed_selected(score.as_mapping().get('score_variation')):
        _node(section, "sb")
    writer = _EventWriter(score, engraving)
    source_events = {e.event_id: e for e in score.events}
    relations = _native_tie_order(score, source_events, metrical_playback=metrical_playback)
    fretted_rows = None  # Populate at the historical first call/error boundary.
    slur_hints = {row["relation_id"]: row for row in writer.readability["slur_overrides"]}
    starts = {system.measure_numbers[0]: system for system in engraving.systems}
    # Explicit cancellation suppresses the automatic courtesy as well as the
    # changed-bar header. Preserve that real boundary display with a separate
    # native pair after the preceding measure's events. This is print-only:
    # the source state remains attached to the following measure at onset zero.
    courtesy_changes = {}
    if state_display:
        for state in score.state_timeline:
            if (state.measure_index in starts and state.measure_index > 1
                    and not state.onset and cancellation_for_state(score, state)):
                courtesy_changes.setdefault(state.measure_index - 1, []).append(state)
    page = 1
    ending_parent = None
    bindings = writer.bindings
    displayed_staves = typed_display_staves(score)
    for measure in score.measures:
        ending = next((row for row in getattr(getattr(score, "navigation", None), "endings", ())
                       if row.start_measure <= measure.number <= row.end_measure), None)
        system = starts.get(measure.number)
        if system and measure.number != 1:
            # A new ending starts after the encoded break. Opening it before
            # the break creates a zero-ink milestone on the previous system.
            break_parent = ending_parent if ending is not None and ending.start_measure < measure.number else section
            _node(break_parent, "pb" if page != system.page_number else "sb")
            page = system.page_number
        if ending is not None and ending.start_measure == measure.number:
            ending_parent = _node(section, "ending", ending.ending_id,
                {"n": ",".join(map(str, ending.passes)), "lendsym": "angledown" if ending.closed else "none"})
        destination = ending_parent if ending is not None else section
        changes = [state for state in score.state_timeline if state.measure_index == measure.number and measure.number > 1 and not state.onset
            and state.staff_id in {s.staff_id for s in displayed_staves}]
        printed_changes = changes
        display_axes = {}
        if state_display:
            display_axes = {state.state_id: changed_axes(previous_state(score, state), state)
                for state in changes}
            if getattr(score,'ensemble_context',None) is not None:
                for state in changes:
                    prior=previous_state(score,state)
                    if prior is not None and (prior.transposition_semitones,prior.transposition_diatonic)!=(
                            state.transposition_semitones,state.transposition_diatonic):
                        display_axes[state.state_id]+=('instrument_transposition',)
            printed_changes = [state for state in changes if display_axes[state.state_id]]
        elif changes and grouped_meter:
            # Ordered groups alter source rhythm and beams, not a numeric meter
            # carrier. Selected tonal sections also carry independently changed
            # key/mode/clef axes; unchanged numeric meter must not suppress them.
            fields = ("meter_count", "meter_unit") + (("key_fifths", "key_mode",
                "minor_policy", "clef_shape", "clef_line") if tonal else ())
            printed_changes = [state for state in changes if any(getattr(state, key) != getattr(
                active_state(score, state.staff_id, measure.number - 1,
                    Fraction(1024) if tonal else Fraction(0)), key) for key in fields)]
        if printed_changes:
            meter_attributes = _meter(printed_changes[0])
            if state_display:
                meter_state = next((state for state in printed_changes
                    if 'meter' in display_axes[state.state_id]), None)
                meter_attributes = _meter(meter_state) if meter_state is not None else {}
            elif tonal and grouped_meter and all((state.meter_count, state.meter_unit) == tuple(getattr(
                    active_state(score, state.staff_id, measure.number - 1, Fraction(1024)), key)
                    for key in ("meter_count", "meter_unit")) for state in printed_changes):
                # A key/mode/clef definition updates only those axes. Explicitly
                # repeating the unchanged meter would request new numeric ink.
                meter_attributes = {}
            change = _node(destination, "scoreDef", f"change_{score.score_id}_{measure.number}", meter_attributes)
            group = _node(change, "staffGrp")
            for state in printed_changes:
                staff = next(staff for staff in score.staves if staff.staff_id == state.staff_id)
                _staff_definition(group, score, staff, state, initial=False,
                    state_display=state_display, axes=display_axes.get(state.state_id))
        node = _node(destination, "measure", measure.measure_id, {"n": measure.number,
            "label": getattr(measure, "display_number", None), "metcon": "false" if measure.kind in {"pickup", "segmented"} else None,
            **boundary_attributes(score, measure.number)})
        if (system is not None and measure.number != 1 and hasattr(measure, "display_number")
                and measure.display_number != str(measure.number)):
            # Native automatic mNum uses logical @n, not @label. MEI mNum is
            # the explicit printed-number authority for an offset/pickup score.
            _node(node, "mNum", measure.measure_id + "_number", {"fontstyle": "italic"}, measure.display_number)
        for staff in displayed_staves:
            staff_node = _node(node, "staff", f"staff_{score.score_id}_m{measure.number:03d}_s{staff.number}", {"n": staff.number})
            for voice in score.voices:
                if bindings[voice.voice_id]["display_staff_id"] != staff.staff_id:
                    continue
                layer = _node(staff_node, "layer", f"layer_{score.score_id}_m{measure.number:03d}_{voice.voice_id}", {"n": bindings[voice.voice_id]["layer_number"]})
                first_layer = bindings[voice.voice_id]["layer_number"] == min(
                    b["layer_number"] for b in bindings.values() if b["display_staff_id"] == staff.staff_id)
                if first_layer:
                    for state in changes:
                        if state.staff_id == staff.staff_id:
                            emit_cancellation(layer, score, state, _node)
                events = tuple(sorted((event for event in score.events if event.measure_index == measure.number
                    and event.voice_id == voice.voice_id), key=lambda event: event.onset))
                repeats = score.measure_repeats
                expanded_repeats = expand_measure_repeats or print_expanded(engraving)
                repeat = next((r for r in repeats.repeats if r.target_measure_number == measure.number
                    and voice.voice_id in getattr(r,'voice_ids',(r.voice_id,))), None) if repeats is not None else None
                continuation = next((r for r in repeats.repeats if getattr(r, 'unit_measures', 1) == 2
                    and measure.number in r.target_measure_numbers[1:] and voice.voice_id in getattr(r,'voice_ids',(r.voice_id,))), None) if repeats else None
                if repeat is not None and not expanded_repeats:
                    if voice.voice_id == repeat.voice_id:
                        _node(layer, 'mRpt2' if getattr(repeat, 'unit_measures', 1) == 2 else 'mRpt', repeat.repeat_id)
                elif continuation is not None and not expanded_repeats:
                    # mRpt2 already covers both source bars. Its second MEI
                    # measure is removed below after verifying no other ink is lost.
                    pass
                else:
                    beat_repeats = getattr(score.musical, "beat_repeats", None)
                    beat_rows = sorted((r for r in beat_repeats.repeats
                        if r.target_measure_number == measure.number and r.voice_id == voice.voice_id),
                        key=lambda r: r.target_onset) if (beat_repeats is not None
                            and not expand_beat_repeats and not print_expanded(engraving)) else ()
                    if not beat_rows:
                        writer.sequence(layer, events)
                    else:
                        # The source retains every target event. Only its print
                        # interval is replaced; adjacent ordinary events keep
                        # their own IDs, durations, and layer membership.
                        cursor = 0
                        for row in beat_rows:
                            start, end = row.target_onset, row.target_onset + row.effective_duration
                            before = []
                            while cursor < len(events) and events[cursor].onset < start:
                                event = events[cursor]
                                if event.onset + event.duration > start:
                                    raise ValueError("BEAT_REPEAT_PRINT_INTERVAL_OVERLAP")
                                before.append(event)
                                cursor += 1
                            writer.sequence(layer, tuple(before))
                            target = []
                            while cursor < len(events) and events[cursor].onset < end:
                                event = events[cursor]
                                if event.onset + event.duration > end:
                                    raise ValueError("BEAT_REPEAT_PRINT_INTERVAL_OVERLAP")
                                target.append(event.event_id)
                                cursor += 1
                            if tuple(target) != row.target_event_ids:
                                raise ValueError("BEAT_REPEAT_PRINT_TARGET_MEMBERSHIP")
                            beatdef = 1
                            if beat_repeats.policy.policy_id == "previous-beat-repeat-v2":
                                # beatdef counts units of the active numeric
                                # meter. A compound 6/8 group occupies three
                                # eighths, rather than one quarter-note unit.
                                state = active_state(score, row.semantic_staff_id,
                                    row.target_measure_number, row.target_onset)
                                beats = row.effective_duration * state.meter_unit
                                if beats.denominator != 1 or beats <= 0:
                                    raise ValueError("BEAT_REPEAT_PRINT_METRIC_UNIT")
                                beatdef = beats.numerator
                            _node(layer, "beatRpt", row.repeat_id, {"beatdef": beatdef, "slash": 1})
                        writer.sequence(layer, events[cursor:])
                if first_layer:
                    for state in courtesy_changes.get(measure.number, ()):
                        if state.staff_id == staff.staff_id:
                            emit_cancellation(layer, score, state, _node, courtesy=True)
        _controls(node, measure.number, slur_hints, source=writer.source,
                  events=source_events, relations=relations)
        measure_controls(node, score, measure.number, _node, engraving=engraving, source=writer.source)
        from score_data_generator.notation.guitar_instructions import references as fretted_references
        if fretted_rows is None:
            event_measures = {e.event_id: e.measure_index for e in score.events}
            fretted_rows = tuple((event_measures[events[0]], identity, kind, events, notes)
                for identity,kind,events,notes in fretted_references(writer.source))
        for bar,identity,kind,events,notes in fretted_rows:
            if bar==measure.number:
                _node(node, 'annot', identity+'_reference', {'type':kind,
                    'plist':' '.join('#'+i for i in notes),'corresp':' '.join('#'+i for i in events)})
        from .piano_hand import hand_controls
        chart=getattr(getattr(score.musical,'tablature',None),'harmony_chart',None) if score.profile.is_musical else None
        if chart is not None:
            for d in chart.diagrams:
                if d.measure_index==measure.number:
                    _node(node,'annot',d.diagram_id+'_reference',{'type':'guitar-harmony-chart-v1',
                        'corresp':'#'+d.harmony_id,'plist':'#'+d.part_id})
        hand_controls(node, score, measure.number, _node, engraving=engraving, source=writer.source)
        navigation_controls(node, score, measure.number, _node)
        if score.profile.is_grouped or score.time_controls:
            from .grouped import time_controls
            time_controls(node, score, measure.number, _node, engraving=engraving, source=writer.source)
        if score.profile.is_musical:
            from .musical import harmony_controls
            harmony_controls(node, score, measure.number, _node)
            from .pedal_timeline import pedal_time_controls
            pedal_time_controls(node, score, measure.number, _node)
    if (writer.piano_clef_carriers is not None
            and writer.emitted_clefs != set(writer.piano_clef_carriers)):
        raise ValueError("PIANO_DISPLAY_MIDBAR_CLEF_CARRIER_NOT_PRINTED")
    from score_data_generator.core.grouped_layout import apply_time_control_layout
    apply_time_control_layout(root, score, engraving)
    apply_local_visual_hints(root, score, engraving)
    from .readability_hints import apply_tab_tie_hints
    apply_tab_tie_hints(root, score, engraving)
    from .part_cue import apply_cue_layers
    apply_cue_layers(root, score, _node)
    from .ossia import apply_ossia_staves
    apply_ossia_staves(root, score, engraving, _node)
    if getattr(score, "view_projection", None) is not None:
        from .score_views import apply_view_tokens
        apply_view_tokens(root, score)
    if repeat_tokens:
        _merge_repeat_tokens(root,score,repeat_tokens,bindings)
    from .ensemble_display import apply as apply_ensemble_display
    apply_ensemble_display(root,score,engraving,_node)
    from .sustain_carriers import apply as apply_sustain_carriers
    apply_sustain_carriers(root, score, engraving)
    from .tab_presentation import apply as apply_tab_presentation
    apply_tab_presentation(root, score, engraving)
    from .tablature import apply_rest_lanes
    apply_rest_lanes(root, score, engraving)
    ET.indent(root, space="  ")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n").encode("utf-8")
