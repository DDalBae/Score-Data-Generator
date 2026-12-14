"""Join actual rendered definition symbols to current or cautionary state."""

from __future__ import annotations
from score_data_generator.core.notation import active_state
from fractions import Fraction
from score_data_generator.mei.key_cancellation import cancellation_for_state, cancellation_steps
from .semantic_join import codepoint, source_id


def rendered_states(index, score, owner, *, engraving=None, receipt_index=None) -> list[dict]:
    from score_data_generator.notation.state_display import selected
    if selected(engraving):
        return _changed_axis_states(index, score, owner, engraving, receipt_index=receipt_index)
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    grouped_meter = grouped_meter_selected(getattr(
        getattr(getattr(score, "musical", None), "grammar_plan", None), "policy", None))
    from score_data_generator.core.tablature import is_tab_view
    if is_tab_view(score):
        from .tablature import rendered_tab_states
        return rendered_tab_states(index, score, owner)
    from score_data_generator.core.compact_satb import typed_display_staves
    staves = {staff.number: staff.staff_id for staff in typed_display_staves(score)}
    from score_data_generator.notation.repeat_display import printed_tokens
    next_source = {t['source_measure_numbers'][0]: t['source_measure_numbers'][-1] + 1
        for t in printed_tokens(score.as_mapping(), engraving)}
    rows = []
    for staff in index.elements:
        if staff.get("class") != "staff" or index.hidden[staff]:
            continue
        measure = index.ancestor(staff, "measure")
        if measure is None:
            raise ValueError("STATE_WITHOUT_MEASURE")
        number = int(measure.get("data-n", "0"))
        staff_id = staves[int(staff.get("data-n", "0"))]
        after_layer = False
        clef_seen = False
        for node in staff:
            if index.hidden[node]:
                continue
            token = node.get("class")
            if token == "layer":
                after_layer = True
            if token not in {"clef", "keySig", "meterSig"}:
                continue
            state_number = next_source.get(number, number + 1) if after_layer else number
            if state_number > len(score.measures):
                raise ValueError("CAUTIONARY_STATE_OUTSIDE_SCORE")
            state = active_state(score, staff_id, state_number)
            cps = [codepoint(shape.element) for shape in index.descendant_shapes(node)
                   if codepoint(shape.element)]
            if token == "keySig" and source_id(node) == state.state_id + "_automatic_key_suppressed":
                if cps or index.descendant_shapes(node) or not cancellation_for_state(score, state):
                    raise ValueError("INVALID_SUPPRESSED_AUTOMATIC_CANCELLATION_KEY")
                continue
            _state_symbol(node, token, state, cps)
            clef_seen |= token == "clef" and not after_layer
            rows.append({"source_svg_id": source_id(node), "state_id": state.state_id,
                         "kind": token, "notation_measure_number": state_number,
                         "display_staff_id": staff_id, "cautionary": after_layer,
                         "observed_glyphs": cps, "validation": "PASSED", **owner(node)})
        for layer in staff:
            if layer.get("class") != "layer":
                continue
            for node in layer.iter():
                if index.hidden[node]:
                    continue
                if node.get("class") == "keySig" and score.profile.expanded_notation:
                    state = active_state(score, staff_id, number)
                    identity = source_id(node)
                    shapes = index.descendant_shapes(node)
                    steps = cancellation_for_state(score, state)
                    cps = [codepoint(shape.element) for shape in shapes if codepoint(shape.element)]
                    if identity == state.state_id + "_cancellation_restore":
                        if not steps or state.measure_index != number:
                            raise ValueError("UNOWNED_CANCELLATION_STATE_RESTORE")
                        if state.key_fifths == 0:
                            if shapes:
                                raise ValueError("VISIBLE_ZERO_KEY_CANCELLATION_STATE_RESTORE")
                            continue
                        _state_symbol(node, "keySig", state, cps)
                    elif (identity != state.state_id + "_cancellation" or state.measure_index != number
                            or not steps or cps != ["E261"] * len(steps)):
                        raise ValueError("UNOWNED_OR_INCORRECT_EXPLICIT_KEY_CANCELLATION")
                    elif [source_id(index.ancestor(shape.element, "keyAccid"))
                          for shape in shapes if codepoint(shape.element)] != [identity + "_" + step for step in steps]:
                        raise ValueError("KEY_CANCELLATION_PITCH_SOURCE_MEMBERSHIP_MISMATCH")
                    rows.append({"source_svg_id": identity, "state_id": state.state_id,
                        "kind": "keySig", "notation_measure_number": number,
                        "display_staff_id": staff_id, "cautionary": False,
                        "observed_glyphs": cps, "validation": "PASSED", **owner(node)})
                    continue
                if node.get("class") != "clef":
                    continue
                candidates = [state for state in score.state_timeline if state.staff_id == staff_id
                    and state.measure_index == number and state.onset
                    and (source_id(node) or "").startswith(state.state_id + "_")]
                if len(candidates) != 1:
                    raise ValueError("UNOWNED_MIDMEASURE_CLEF")
                state = candidates[0]
                cps = [codepoint(shape.element) for shape in index.descendant_shapes(node) if codepoint(shape.element)]
                _state_symbol(node, "clef", state, cps)
                rows.append({"source_svg_id": source_id(node), "state_id": state.state_id,
                    "kind": "clef", "notation_measure_number": number, "display_staff_id": staff_id,
                    "cautionary": False, "onset": {"numerator": state.onset.numerator, "denominator": state.onset.denominator},
                    "observed_glyphs": cps, "validation": "PASSED", **owner(node)})
        # A clef need not repeat inside a system; it must exist at each system
        # start. The parent's first staff with this number is the local start.
        system = index.ancestor(staff, "system")
        previous = [node for node in system.iter() if node.get("class") == "staff"
                    and node.get("data-n") == staff.get("data-n")]
        if previous and previous[0] is staff and not clef_seen:
            raise ValueError("SYSTEM_START_CLEF_MISSING")
        if score.profile.expanded_notation:
            current = active_state(score, staff_id, number)
            relevant = [row for row in rows if row["display_staff_id"] == staff_id
                        and row["notation_measure_number"] == number and not row["cautionary"]
                        and row.get("measure_number") == number and not row.get("onset")]
            kinds = {row["kind"] for row in relevant}
            prior = active_state(score, staff_id, number-1, Fraction(1024)) if number > 1 else None
            meter_fields = (("meter_count", "meter_unit", "meter_display") if grouped_meter else
                ("meter_count", "meter_unit", "meter_display", "beat_groups"))
            meter_changed = prior is None or any(getattr(prior,key) != getattr(current,key) for key in meter_fields)
            key_changed = prior is None and current.key_fifths != 0 or prior is not None and prior.key_fifths != current.key_fifths
            if meter_changed and "meterSig" not in kinds:
                raise ValueError("MISSING_REQUIRED_RENDERED_METER")
            if key_changed and "keySig" not in kinds:
                raise ValueError("MISSING_REQUIRED_RENDERED_KEY_SIGNATURE_OR_CANCELLATION")
            steps = cancellation_steps(prior.key_fifths, current.key_fifths) if prior is not None else ()
            if steps:
                actual = [row for row in relevant if row["kind"] == "keySig" and "E261" in row["observed_glyphs"]]
                if len(actual) != 1 or actual[0]["observed_glyphs"] != ["E261"] * len(steps):
                    raise ValueError("MISSING_REQUIRED_KEY_CANCELLATION_INK")
                if current.key_fifths and not any(row["source_svg_id"] == current.state_id + "_cancellation_restore"
                        and row["observed_glyphs"] == ["E262" if current.key_fifths > 0 else "E260"] * abs(current.key_fifths)
                        for row in relevant):
                    raise ValueError("MISSING_REQUIRED_POST_CANCELLATION_KEY_INK")
            for state in score.state_timeline:
                if state.staff_id == staff_id and state.measure_index == number and state.onset:
                    if not any(row["state_id"] == state.state_id and row["kind"] == "clef"
                               and row.get("onset") for row in rows):
                        raise ValueError("MISSING_REQUIRED_MIDMEASURE_CLEF_INK")
    return rows


def _staff_metrics(index, staff):
    """Actual local five-line spacing and current measure's right boundary."""
    from statistics import median
    from score_data_generator.geometry.frames import PageFrames
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    lines = [index.shape_by_element[n] for n in staff if n in index.shape_by_element
             and index.shape_by_element[n].visible]
    if len(lines) != 5:
        raise ValueError("STATE_DISPLAY_FIVE_STAFF_LINES")
    points = [[frame.apply(*point) for point in shape.points] for shape in lines]
    if any(len(row) < 2 or max(y for _, y in row) - min(y for _, y in row) > 1e-7 for row in points):
        raise ValueError("STATE_DISPLAY_STAFF_LINE_GEOMETRY")
    centers = sorted(row[0][1] for row in points)
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    space = median(gaps)
    if space <= 0 or any(abs(gap - space) > max(1e-7, space * .01) for gap in gaps):
        raise ValueError("STATE_DISPLAY_STAFF_SPACE")
    return space, min(max(x for x, _ in row) for row in points), centers[2]


def _key_register(index, staff, state, prior, reason, glyphs):
    """Check native use origins against the effective clef and old/new key.

    The envelope is not a pitch origin. This producer check reads the actual
    SVG use transform; the package reader separately checks primitive owners,
    glyph cardinalities and envelopes without claiming to recover that origin.
    """
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.geometry.pitch_alignment import expected_staff_step, PITCH_TOLERANCE_STAFF_SPACES
    from score_data_generator.mei.key_cancellation import cancellation_octave
    from score_data_generator.rendering.svg_index import local_name
    space, _, center = _staff_metrics(index, staff)
    steps = cancellation_steps(prior.key_fifths, state.key_fifths) if (
        prior is not None and reason in {"CHANGE", "COURTESY_CHANGE"}) else ()
    pitches = [(step, prior.key_fifths) for step in steps]
    order = "fcgdaeb" if state.key_fifths > 0 else "beadgcf"
    pitches += [(step, state.key_fifths) for step in order[:abs(state.key_fifths)]]
    if len(pitches) != len(glyphs):
        raise ValueError("STATE_DISPLAY_KEY_REGISTER_CARDINALITY")
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    context = {"clef_shape": state.clef_shape, "clef_line": state.clef_line,
        "written_pitch_is_display_pitch": True}
    for shape, (step, fifths) in zip(glyphs, pitches):
        element = shape.element
        if local_name(element) != "use":
            raise ValueError("STATE_DISPLAY_KEY_ORIGIN_UNAVAILABLE")
        matrix = frame @ index.matrices[element]
        _, origin_y = matrix.apply(float(element.get("x", 0)), float(element.get("y", 0)))
        expected = expected_staff_step({"step": step,
            "octave": cancellation_octave(step, fifths, state.clef_shape, state.clef_line)}, context)
        if abs((center - origin_y) / space - expected / 2) > PITCH_TOLERANCE_STAFF_SPACES:
            raise ValueError("STATE_DISPLAY_KEY_REGISTER_MISMATCH")


def _first_event_shapes(index, score, staff, staff_id, number, *, last=False, all_ink=False, engraving=None):
    """Actual first note/rest ink, including source-owned grace or compression.

    Source event membership has already passed validate_rendered_events. A
    displayed cross-staff event can live in another semantic SVG staff, so its
    measure and source display staff determine membership here.
    """
    from score_data_generator.mei.score_views import collapsed_event_carriers
    from .ontology import GLYPHS
    from score_data_generator.notation.repeat_display import printed_tokens
    numbers = next((t['source_measure_numbers'] for t in printed_tokens(score,engraving)
        if t['source_measure_numbers'][0]==number), [number])
    from score_data_generator.notation.ensemble_display import bindings_at,carrier_maps
    graph=score.as_mapping();dynamic={m:bindings_at(graph,m) for m in numbers}
    events = [event for event in score.events if event.measure_index in numbers
        and (dynamic[event.measure_index][event.voice_id]['display_staff_id']
            if dynamic[event.measure_index] else event.display_staff_id) == staff_id]
    if not events:
        raise ValueError("STATE_DISPLAY_FOLLOWING_EVENT")
    first = (max if last else min)((event.measure_index,event.onset) for event in events)
    event_ids = {event.event_id for event in events if (event.measure_index,event.onset) == first}
    identities = set(event_ids)
    emap,_,_=carrier_maps(graph)
    identities={emap[i]['carrier_id'] if i in emap else i for i in identities}
    for group in getattr(score, "grace_groups", ()):
        if group.anchor_event_id in event_ids:
            identities.update(note.note_id for note in group.notes)
    measure = index.ancestor(staff, "measure")
    shapes = {}
    for identity in identities:
        for carrier in index.source_instances(identity):
            if index.ancestor(carrier, "measure") is not measure or index.hidden[carrier]:
                continue
            for shape in index.descendant_shapes(carrier):
                if all_ink or GLYPHS.get(codepoint(shape.element), "").startswith(("notehead_", "rhythm_slash_", "rest_", "accidental_")):
                    shapes[shape.shape_number] = shape
    compressed = {carrier for identity, (_, carrier) in collapsed_event_carriers(score).items()
        if identity in event_ids}
    for kind in ("measure_repeats", "beat_repeats"):
        selection = getattr(getattr(score, "musical", None), kind, None)
        if selection is not None:
            compressed.update(row.repeat_id for row in selection.repeats
                if event_ids.intersection(row.target_event_ids))
    for identity in compressed:
        for carrier in index.source_instances(identity):
            if index.ancestor(carrier, "staff") is staff and not index.hidden[carrier]:
                for shape in index.descendant_shapes(carrier):
                    shapes[shape.shape_number] = shape
    if not shapes:
        raise ValueError("STATE_DISPLAY_FOLLOWING_EVENT_INK")
    return list(shapes.values())


def _changed_axis_states(index, score, owner, engraving, *, receipt_index=None):
    """Join physical native key blocks to one source-owned logical key state."""
    from score_data_generator.notation.state_display import (
        POLICY, changed_axes, display_reason, meter_signature, ordered_clearance, previous_state,
    )
    from score_data_generator.core.compact_satb import typed_display_staves
    from .geometry import envelope_for_shapes
    from score_data_generator.core.tablature import is_tab_view
    if is_tab_view(score):
        from .tablature import rendered_tab_states
        return rendered_tab_states(index, score, owner)
    from score_data_generator.rendering.state_display_layout import (
        paired_key_groups, validate_state_display_spacing,
    )
    # Validate the state finalizer at its exact byte-bound stage; all state
    # glyph/owner/register/corridor checks below still use the final index.
    validate_state_display_spacing(index if receipt_index is None else receipt_index, score, engraving)
    from score_data_generator.rendering.inline_state_layout import validate_inline_spacing
    validate_inline_spacing(index, score)
    paired = paired_key_groups(index, score, engraving)
    paired_by_cancel = {p["nodes"][0]: p for p in paired}
    paired_restores = {p["nodes"][1] for p in paired}
    staves = {staff.number: staff.staff_id for staff in typed_display_staves(score)}
    from score_data_generator.notation.repeat_display import printed_tokens
    next_source = {t['source_measure_numbers'][0]: t['source_measure_numbers'][-1] + 1
        for t in printed_tokens(score.as_mapping(), engraving)}
    rows = []
    piano_display = getattr(score, "piano_display_plan", None) is not None
    from score_data_generator.notation.metric_segments import selected as segmented_selected
    segmented = segmented_selected(getattr(getattr(getattr(score, 'musical', None), 'grammar_plan', None), 'policy', None))
    for staff in index.elements:
        if staff.get("class") != "staff" or index.hidden[staff]:
            continue
        measure = index.ancestor(staff, "measure")
        if measure is None:
            raise ValueError("STATE_WITHOUT_MEASURE")
        number = int(measure.get("data-n", "0"))
        staff_id = staves[int(staff.get("data-n", "0"))]
        system = index.ancestor(staff, "system")
        local_staves = [n for n in system.iter() if n.get("class") == "staff"
            and n.get("data-n") == staff.get("data-n") and not index.hidden[n]]
        system_start = local_staves[0] is staff
        local_owner = owner(staff)
        page_start = system_start and local_owner["native_system_number"] == 1
        candidates, after_layer = [], False
        for node in staff:
            if index.hidden[node]:
                continue
            token = node.get("class")
            if token == "layer":
                after_layer = True
                for nested in node.iter():
                    if index.hidden[nested] or nested.get("class") not in {"clef", "keySig", "meterSig"}:
                        continue
                    if piano_display and nested.get("class") == "clef" and _piano_unprinted_clef(index, score, nested):
                        continue
                    if nested in paired_restores:
                        continue
                    if nested in paired_by_cancel:
                        pair = paired_by_cancel[nested]
                        candidates.append((nested, pair["state"], pair["state"].measure_index,
                            pair["cautionary"], Fraction(0), pair))
                        continue
                    matching = [s for s in score.state_timeline if s.staff_id == staff_id
                        and s.measure_index == number and s.onset
                        and (source_id(nested) == s.state_id + "_staff_clef" if piano_display
                            else (source_id(nested) or "").startswith(s.state_id + "_"))]
                    if nested.get("class") not in ({"clef", "meterSig"} if segmented else {"clef"}) or len(matching) != 1:
                        raise ValueError("STATE_DISPLAY_UNOWNED_LAYER_STATE")
                    if piano_display:
                        _piano_clef_carrier(index, score, nested, matching[0])
                    candidates.append((nested, matching[0], number, False, matching[0].onset, None))
            elif token in {"clef", "keySig", "meterSig"}:
                destination = next_source.get(number, number + 1) if after_layer else number
                if destination > len(score.measures):
                    raise ValueError("CAUTIONARY_STATE_OUTSIDE_SCORE")
                candidates.append((node, active_state(score, staff_id, destination), destination, after_layer, Fraction(0), None))
        local_rows = []
        for node, state, destination, cautionary, onset, pair in candidates:
            token = node.get("class")
            axis = {"clef": "clef", "keySig": "key", "meterSig": "meter"}[token]
            shapes = pair["glyphs"] if pair else [shape for shape in index.descendant_shapes(node) if shape.visible]
            glyphs = [shape for shape in shapes if codepoint(shape.element)]
            cps = [codepoint(shape.element) for shape in glyphs]
            # Empty native key containers, notably percussion/zero key, carry
            # no printed state. A changed-to-zero cancellation has actual ink.
            if token == "keySig" and not shapes and state.key_fifths == 0:
                continue
            prior = previous_state(score, state)
            reason = display_reason(axis, prior, state, measure_number=destination, onset=onset,
                cautionary=cautionary, system_start=system_start and not onset,
                page_start=page_start and not onset)
            if pair is None:
                _state_symbol(node, token, state, cps)
            if len(glyphs) != len(shapes) or not glyphs:
                raise ValueError("STATE_DISPLAY_EXACT_GLYPH_PRIMITIVES")
            row = {"source_svg_id": source_id(node), "state_id": state.state_id,
                "kind": token, "notation_measure_number": destination,
                "display_staff_id": staff_id, "cautionary": cautionary,
                "observed_glyphs": cps, "validation": "PASSED", **owner(node),
                "display_policy": POLICY, "display_reason": reason, "changed_axis": axis,
                "prior_state_id": prior.state_id if prior is not None else None,
                "source_shape_numbers": [shape.shape_number for shape in glyphs],
                "source_geometry": envelope_for_shapes(index, glyphs)}
            if pair:
                row["source_svg_ids"] = [source_id(pair["nodes"][0])] + (
                    [source_id(pair["nodes"][1])] if pair["destination_shapes"] else [])
            if onset:
                row["onset"] = {"numerator": onset.numerator, "denominator": onset.denominator}
            if token == "keySig":
                steps = cancellation_steps(prior.key_fifths, state.key_fifths) if (
                    prior is not None and reason in {"CHANGE", "COURTESY_CHANGE"}) else ()
                expected = ["E261"] * len(steps) + ["E262" if state.key_fifths > 0 else "E260"] * abs(state.key_fifths)
                if cps != expected:
                    raise ValueError("STATE_DISPLAY_KEY_GLYPH_SEQUENCE")
                _key_register(index, staff, state, prior, reason, glyphs)
                space, _, _ = _staff_metrics(index, staff)
                row.update(cancellation_shape_numbers=[shape.shape_number for shape in glyphs if codepoint(shape.element) == "E261"],
                    destination_shape_numbers=[shape.shape_number for shape in glyphs if codepoint(shape.element) != "E261"],
                    local_staff_space_px=space)
            local_rows.append((row, node, glyphs))
            rows.append(row)
        current = active_state(score, staff_id, number)
        prior_bar = active_state(score, staff_id, number - 1, Fraction(1024)) if number > 1 else None
        present = [row for row, _, _ in local_rows if not row["cautionary"] and not row.get("onset")]
        for token in ("clef", "keySig", "meterSig"):
            matching = [row for row in present if row["kind"] == token]
            required = (token == "clef" and (system_start or "clef" in changed_axes(prior_bar, current))
                or token == "meterSig" and (prior_bar is None or meter_signature(prior_bar) != meter_signature(current))
                or token == "keySig" and (current.clef_shape != "perc") and (
                    current.key_fifths != 0 and system_start
                    or prior_bar is None and current.key_fifths != 0
                    or prior_bar is not None and prior_bar.key_fifths != current.key_fifths))
            if len(matching) != int(required):
                raise ValueError(f"STATE_DISPLAY_REQUIRED_CARRIER_CARDINALITY: measure={number}, staff={staff_id}, kind={token}, expected={int(required)}, actual={len(matching)}")
        for state in score.state_timeline:
            if state.staff_id == staff_id and state.measure_index == number and state.onset:
                required = "clef" in changed_axes(previous_state(score, state), state)
                matching = [r for r, _, _ in local_rows if r["state_id"] == state.state_id
                    and r["kind"] == "clef" and r.get("onset")]
                if len(matching) != int(required):
                    raise ValueError("STATE_DISPLAY_MIDMEASURE_CLEF_CARDINALITY")
                if segmented:
                    required = 'meter' in changed_axes(previous_state(score,state),state)
                    matching = [r for r,_,_ in local_rows if r['state_id']==state.state_id
                        and r['kind']=='meterSig' and r.get('onset')]
                    if len(matching)!=int(required):
                        raise ValueError('STATE_DISPLAY_MIDMEASURE_METER_CARDINALITY')
        for row, node, glyphs in local_rows:
            if row["kind"] != "keySig":
                continue
            space, boundary, _ = _staff_metrics(index, staff)
            blocks = []
            for label, cp in (("cancellation", "E261"), ("destination", None)):
                group = [shape for shape in glyphs if (codepoint(shape.element) == cp if cp else codepoint(shape.element) != "E261")]
                if group:
                    blocks.append((label, envelope_for_shapes(index, group)["bbox_xyxy"]))
            meters = [(r, n, shapes) for r, n, shapes in local_rows if r["kind"] == "meterSig"
                and r["cautionary"] == row["cautionary"] and r["notation_measure_number"] == row["notation_measure_number"]
                and r.get('onset') == row.get('onset')]
            if len(meters) > 1:
                raise ValueError("STATE_DISPLAY_DUPLICATE_METER")
            if meters:
                blocks.append(("meter", meters[0][0]["source_geometry"]["bbox_xyxy"]))
            if not row["cautionary"]:
                event_shapes = _first_event_shapes(index, score, staff, staff_id, number,engraving=engraving)
                blocks.append(("first_event", envelope_for_shapes(index, event_shapes)["bbox_xyxy"]))
            elif node in paired_by_cancel:
                event_shapes = _first_event_shapes(index, score, staff, staff_id, number, last=True, all_ink=True,engraving=engraving)
                blocks.insert(0, ("last_event", envelope_for_shapes(index, event_shapes)["bbox_xyxy"]))
            # Explicit paired courtesy occupies real remaining measure width;
            # native's ordinary non-paired courtesy retains the page gate.
            ordered_clearance(blocks, space, right_boundary=(boundary
                if not row["cautionary"] or node in paired_by_cancel else None))
    return rows


def _piano_clef_carrier(index, score, node, state):
    """Bind the one physical clef to the exact source layer/onset carrier."""
    from score_data_generator.notation.piano_display import clef_carrier
    identity = clef_carrier(score, state)
    _piano_state_carrier(index, score, node, identity, state.state_id + "_staff_clef")


def _piano_unprinted_clef(index, score, node):
    """Recognize only exact source-owned, ink-free native layer state carriers."""
    from score_data_generator.notation.piano_display import clef_layer_carriers
    from score_data_generator.notation.state_display import changed_axes, previous_state
    for state in score.state_timeline:
        if not state.onset or 'clef' not in changed_axes(previous_state(score, state), state):
            continue
        for row in clef_layer_carriers(score, state):
            if row['visible'] or source_id(node) != row['mei_id']:
                continue
            if index.descendant_shapes(node):
                raise ValueError('PIANO_DISPLAY_LAYER_CLEF_UNEXPECTED_INK')
            _piano_state_carrier(index, score, node, row['event_id'], row['mei_id'])
            return True
    return False


def _piano_state_carrier(index, score, node, identity, mei_id):
    event = next(event for event in score.events if event.event_id == identity)
    anchor = event.notes[0].note_id if event.kind == "note" else identity
    carriers = [element for element in index.source_instances(anchor)
        if element.get("class") in {"note", "chord", "rest", "mRest"}
        and not index.hidden[element] and not index.in_defs[element]]
    if (source_id(node) != mei_id or len(carriers) != 1
            or index.ancestor(node, "layer") is not index.ancestor(carriers[0], "layer")
            or index.elements.index(node) >= index.elements.index(carriers[0])):
        raise ValueError("PIANO_DISPLAY_ACTUAL_MIDBAR_CLEF_CARRIER")


def _state_symbol(node, token, state, cps) -> None:
    if token == "clef":
        if (node.get("data-shape"), int(node.get("data-line", "0"))) != (state.clef_shape, state.clef_line):
            raise ValueError("RENDERED_CLEF_STATE_MISMATCH")
        allowed = {"G": {"E050", "E07A"}, "F": {"E062", "E07C"}, "C": {"E05C", "E07B"}, "perc": {"E069"}}[state.clef_shape]
        if len(cps) != 1 or cps[0] not in allowed:
            raise ValueError("RENDERED_CLEF_GLYPH_MISMATCH")
    elif token == "keySig":
        if state.clef_shape == "perc" and state.key_fifths == 0 and node.get("data-sig") is None and not cps:
            return  # Native's empty implicit key container is not pitch truth.
        fifths = state.key_fifths
        sig = str(abs(fifths)) + ("s" if fifths > 0 else "f") if fifths else "0"
        if node.get("data-sig") != sig:
            raise ValueError("RENDERED_KEY_STATE_MISMATCH")
        expected = "E262" if fifths > 0 else "E260"
        if cps.count(expected) != abs(fifths) or any(cp not in {expected, "E261"} for cp in cps):
            raise ValueError("RENDERED_KEY_GLYPH_MISMATCH")
    else:
        display = getattr(state, "meter_display", "numeric")
        count = "+".join(map(str, state.beat_groups)) if display == "additive" else str(state.meter_count)
        if (node.get("data-count", "0"), int(node.get("data-unit", "0"))) != (count, state.meter_unit):
            raise ValueError("RENDERED_METER_STATE_MISMATCH")
        if display in {"common", "cut"}:
            if node.get("data-sym") != display:
                raise ValueError("RENDERED_METER_DISPLAY_MISMATCH")
            expected = ["E08A" if display == "common" else "E08B"]
        else:
            expected = [("E08D" if digit == "+" else f"E08{int(digit):X}") for digit in count + str(state.meter_unit)]
        matches = cps == expected if hasattr(state,"meter_display") else sorted(cps) == sorted(expected)
        if not matches:
            raise ValueError("RENDERED_METER_GLYPH_MISMATCH")
