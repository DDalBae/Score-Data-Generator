"""Versioned source/fragment-local final engraving from actual filled ink.

Raw native SVG remains untouched. This helper returns a new final SVG which
must be rasterized and indexed before any visual truth or children are made.
It never relaxes the common hard gate or changes a semantic event/anchor.
"""
from copy import deepcopy
from hashlib import sha256
from xml.etree import ElementTree as ET

from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.readability_paths import actual_contours
from score_data_generator.geometry.slur_ribbon import (cubic, displacement, native_ribbon,
    parameter_at_x, ribbon_path, ribbon_shape_checks, smooth_ribbon, smooth_path, arc_shape_checks)
from score_data_generator.visual.semantic_join import source_id
from score_data_generator.notation.final_slur import (FINAL_SLUR_POLICY, FINAL_SLUR_DIRECTIONS,
    FINAL_SLUR_SWEEPS, FINAL_SLUR_CLEARANCE_SPACES, FINAL_SLUR_MAX_SHIFT_SPACES,
    final_slur_policy, validate_final_slur_policy)

_FAILURES = frozenset({"SLUR_NONANCHOR_NOTEHEAD_FILL_INTRUSION",
    "SLUR_REST_FILL_INTRUSION", "SLUR_PEDAL_FILL_INTRUSION"})


def finalize_context_slurs(payload, score, raster_size=None):
    """Connect new contextual expressions to the existing bounded ink repair.

    Endpoints, direction, ribbon thickness and all hard gates stay unchanged.
    Omission, v1 contexts and clear pages keep their exact input bytes.
    """
    import json
    from score_data_generator.notation.expression_plan import CONTEXT_POLICY_V2, RESOURCE_CONTEXT
    graph = score.as_mapping() if hasattr(score, "as_mapping") else score
    selection = (graph.get("musical_notation") or {}).get("expression_plan") or {}
    if selection.get("policy_id") not in (CONTEXT_POLICY_V2, RESOURCE_CONTEXT):
        return payload
    actual = finalize_slur_policy(payload, score, final_slur_policy(), raster_size)
    evidence = json.loads(ET.fromstring(actual).get("data-omr-final-slur"))
    return payload if evidence["status"] == "UNCHANGED_NO_HARD_SLUR_CONFLICT" else actual


def finalize_ensemble_slurs(payload, score, raster_size=None):
    """Reuse the contour owner when explicit condensing changes printed lanes.

    No source endpoint changes and no second native call are needed. Ordinary
    views and already-clear ensemble pages retain their exact original bytes.
    Failed bounded repairs retain the hard failure for the common quality gate.
    """
    import json
    from score_data_generator.notation.ensemble_display import selected
    graph = score.as_mapping() if hasattr(score, "as_mapping") else score
    if selected(graph) is None:
        return payload
    actual = finalize_slur_policy(payload, score, final_slur_policy(), raster_size)
    evidence = json.loads(ET.fromstring(actual).get("data-omr-final-slur"))
    return payload if evidence["status"] == "UNCHANGED_NO_HARD_SLUR_CONFLICT" else actual



def _guitar_policy(graph):
    from score_data_generator.notation.final_slur import realized_guitar_slur_policy
    selection = graph.get('composition_strategy', {}).get('selection', {})
    chart = (graph.get("tablature") or {}).get("harmony_chart") or {}
    return realized_guitar_slur_policy(chart.get('policy'), strategy=selection)


def finalize_realized_guitar_slurs(payload, score, raster_size=None):
    """Route actual two-voice guitar collisions with the common contour owner.

    Current shared strategy and harmony realization use identical geometric
    constraints. Source endpoints, ribbon thickness and hard gates remain.
    """
    graph = score.as_mapping() if hasattr(score, "as_mapping") else score
    policy = _guitar_policy(graph)
    if policy is None:
        return payload
    parts, staves, voices = (graph.get(key, ()) for key in ("parts", "staves", "voices"))
    if (len(parts) != 1 or parts[0].get("instrument_id") != "guitar"
            or len(staves) != 1 or len(voices) != 2):
        return payload
    standard = (staves[0].get("coordinate_policy") == "clef_diatonic_display_steps"
        and staves[0].get("line_count") == 5)
    tab = _realized_guitar_tab_scope(graph)
    if not (standard or tab):
        return payload
    actual = finalize_slur_policy(payload, score, policy, raster_size)
    if graph.get('composition_strategy') is not None:
        import json
        evidence = json.loads(ET.fromstring(actual).get('data-omr-final-slur'))
        if evidence['status'] == 'UNCHANGED_NO_HARD_SLUR_CONFLICT':
            return payload
    return actual

def _realized_guitar_tab_scope(graph):
    """Actual source-owned two-voice guitar TAB, independent of pitch strategy."""
    tab = graph.get("tablature") or {}
    chart = tab.get("harmony_chart") or {}
    if _guitar_policy(graph) is None:
        return False
    parts, staves, voices = (graph.get(key, ()) for key in ("parts", "staves", "voices"))
    if (len(parts) != 1 or parts[0].get("instrument_id") != "guitar"
            or len(staves) != 1 or len(voices) != 2):
        return False
    part_id = parts[0].get("part_id")
    projection = graph.get("view_projection") or {}
    return (staves[0].get("coordinate_policy") == "tablature_string_lines"
        and staves[0].get("line_count") == 6
        and tab.get("policy_id") == "modern-string-tab-v2"
        and tab.get("view_kind") == "tablature"
        and projection.get("kind") == "part_view"
        and projection.get("selected_part_ids") == [part_id]
        and projection.get("source_part_ids") == [part_id]
        and (not chart or chart['policy'].get('part_id') == part_id))


def _realized_tab_text_failures(index, graph, *, relation_kind="slur"):
    """Route actual source-owned outlined fret/control fill witnesses only.

    The existing text quality gate supplies its unchanged ink threshold. A
    conservative bbox is used only by the existing displacement after an
    actual fill witness, never to invent a collision. Baseline text intrusions
    also count; the old new-symbol check deliberately does not include them.
    """
    if not _realized_guitar_tab_scope(graph):
        return []
    from score_data_generator.visual.text_readability import audit_text_readability
    from score_data_generator.visual.semantic_join import nearest_source_id
    assignments = {a["note_id"]: a for a in graph["tablature"].get("assignments", ())}
    notes = {n["note_id"] for e in graph.get("events", ()) for n in e.get("notes", ())}
    controls = {c["control_id"] for key in ("time_controls", "notation_controls")
        for c in graph.get(key, ())}
    if relation_kind not in {"slur", "tie"}:
        raise ValueError("FINAL_RIBBON_RELATION_KIND")
    relations = {r["relation_id"]: r for r in graph.get("relations", ()) if r["kind"] == relation_kind}
    result = []
    for failure in audit_text_readability(index)["hard_failures"]:
        pair = [index.shapes[n - 1] for n in failure["shape_numbers"]]
        slurs = [s for s in pair if s.element.tag.rsplit("}", 1)[-1] == "path"
            and index.ancestor(s.element, relation_kind) is not None]
        texts = [s for s in pair if s.element.tag.rsplit("}", 1)[-1] == "path"
            and index.ancestor(s.element, "omr-text-outline") is not None]
        if len(slurs) != 1 or len(texts) != 1:
            continue  # Unrelated hard failures are never silently accepted.
        slur, text = slurs[0], texts[0]
        owner = nearest_source_id(index, text.element)
        note = index.ancestor(text.element, "note")
        if note is not None:
            assignment = assignments.get(owner)
            outline = index.ancestor(text.element, "omr-text-outline")
            if (assignment is None or owner not in notes or source_id(note) != owner
                    or note.get("data-tab.fret") != str(assignment["fret"])
                    or outline.get("data-text") != str(assignment["fret"])):
                raise ValueError("FINAL_SLUR_TAB_FRET_SOURCE_OWNER_MISMATCH")
        elif owner not in controls:
            continue  # Unbound labels/unknown text remain an ordinary failure.
        slur_owner = source_id(index.ancestor(slur.element, relation_kind))
        if slur_owner not in relations:
            raise ValueError("FINAL_SLUR_SOURCE_OWNER_MISMATCH")
        result.append({"failure_class": relation_kind.upper() + "_SOURCE_TAB_TEXT_FILL_INTRUSION",
            "shape_numbers": [slur.shape_number, text.shape_number],
            "owner_ids": [slur_owner, owner], "point_px": failure["point_px"],
            "interior_depth_px": failure["interior_depth_px"]})
    return result


def finalize_slur_policy(payload, score, policy, raster_size=None):
    """The producer and stored-output verifier use this exact same derivation."""
    from score_data_generator.geometry.affine import numbers
    from score_data_generator.contracts import canonical_json_bytes
    root = ET.fromstring(payload)
    viewbox = numbers(root.get("viewBox", ""))
    if (len(viewbox) != 4 or any(root.get(k) is not None for k in ("width", "height"))
            or any(v <= 0 or not v.is_integer() for v in viewbox[2:])):
        raise ValueError("UNSUPPORTED_FINAL_SLUR_NATIVE_VIEWPORT")
    expected = tuple(map(int, viewbox[2:]))
    if raster_size is not None and tuple(raster_size) != expected:
        raise ValueError("FINAL_SLUR_RASTER_FRAME_MISMATCH")
    try:
        actual, evidence = repair_slur_svg(payload, score, policy, expected)
        if evidence["status"] == "REJECTED_SYMBOL_CLEARANCE":
            actual = payload  # Keep the original hard collision for rejection.
    except ValueError as exc:
        # A bounded geometric limitation retains the real native collision.
        # The normal hard gate rejects it; owner/integrity errors still abort.
        if str(exc) not in {"UNSUPPORTED_FINAL_SLUR_NATIVE_RIBBON", "UNSUPPORTED_FINAL_SLUR_NONMONOTONE_RIBBON",
                "FINAL_SLUR_OBSTACLE_AT_PRESERVED_ENDPOINT", "FINAL_SLUR_INVALID_DISPLACEMENT_SUPPORT",
                "FINAL_SLUR_DISPLACEMENT_BUDGET", "FINAL_SLUR_PAGE_BOUNDARY",
                "FINAL_SLUR_RIBBON_THICKNESS_ORIENTATION", "FINAL_SLUR_RIBBON_NORMAL_THICKNESS"}:
            if not str(exc).startswith('FINAL_SLUR_SHAPE_'):
                raise
        actual, evidence = payload, {"policy": policy, "status": "REJECTED_GEOMETRY_LIMIT",
            "reason": str(exc), "native_solution_claimed": False}
    root = ET.fromstring(actual)
    root.set("data-omr-final-slur", canonical_json_bytes(evidence).decode("utf-8"))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _target_box(index, shape):
    points = [p for contour in actual_contours(index, shape) for p in contour]
    if not points:
        raise ValueError("FINAL_SLUR_OBSTACLE_WITHOUT_FILLED_CONTOUR")
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def _new_symbol_intrusions(baseline, actual, paths, relations, spacing):
    """Additional conservative check: no new fill entry into other glyphs.

Original endpoint/head/stem/beam contacts retain their original narrow
meaning. This check includes accidental, articulation and actual text glyph
outlines; the ordinary hard notehead/rest/pedal gate is still run separately.
"""
    from score_data_generator.geometry.readability_paths import penetration_witness, has_filled_ink
    from score_data_generator.visual.ontology import GLYPHS
    from score_data_generator.visual.semantic_join import codepoint
    frame = PageFrames(actual.root_viewbox, actual.raster_size).svg_to_raster
    violations = []
    for number, state in sorted(paths.items()):
        current = actual.shapes[number - 1]
        current_fill = actual_contours(actual, current)
        original_fill = actual_contours(baseline, baseline.shapes[number - 1])
        relation = relations[state["source_id"]]
        anchors = relation["note_ids"] or relation["event_ids"]
        for shape in actual.shapes:
            tag = shape.element.tag.rsplit("}", 1)[-1]
            beam = actual.ancestor(shape.element, "beam")
            if beam is None:
                beam = actual.ancestor(shape.element, "fTrem")
            text = actual.ancestor(shape.element, "omr-text-outline")
            other_span = (actual.ancestor(shape.element, 'slur') if tag == 'path' else None)
            if other_span is None and tag == 'path':
                other_span = actual.ancestor(shape.element, 'tie')
            foreign_span = other_span is not None and source_id(other_span) != state['source_id']
            if not shape.visible or not (tag == "use" or tag == "polygon" and beam is not None
                    or tag == "path" and (text is not None or foreign_span)):
                continue
            note = actual.ancestor(shape.element, "note")
            kind = GLYPHS.get(codepoint(shape.element), "")
            if source_id(note) in {anchors[0], anchors[-1]} and kind.startswith("notehead_"):
                continue
            if any(max(current.bbox[k], shape.bbox[k]) >= min(current.bbox[k + 2], shape.bbox[k + 2]) for k in (0, 1)):
                continue
            target = ((tuple(frame.apply(*p) for p in shape.points)),) if tag == "polygon" and has_filled_ink(actual, shape.element) else (
                () if tag == "polygon" else actual_contours(actual, shape))
            margin = max(.1, spacing * .015)
            enters = penetration_witness(current_fill, target, margin) or penetration_witness(target, current_fill, margin)
            if enters and not (penetration_witness(original_fill, target, margin) or penetration_witness(target, original_fill, margin)):
                violations.append({"slur_source_id": state["source_id"], "shape_number": shape.shape_number})
    return violations


def _bump(curves, bumps, box, direction, spacing, *, broad_support=False):
    front = curves[0]
    left, right = min(c[0][0] for c in curves), max(c[-1][0] for c in curves)
    clearance = spacing * FINAL_SLUR_CLEARANCE_SPACES
    feather = (right - left) if broad_support else spacing * 2.5
    lo, hi = box[0] - clearance, box[2] + clearance
    if not left < lo < hi < right:
        raise ValueError("FINAL_SLUR_OBSTACLE_AT_PRESERVED_ENDPOINT")
    a, b, c, d = (parameter_at_x(front, x) for x in
        (max(left + spacing * .1, lo - feather), lo, hi, min(right - spacing * .1, hi + feather)))
    samples = [b + (c - b) * n / 16 for n in range(17)]
    values = [cubic(curve, t)[1] + displacement(bumps, t)[0] for curve in curves for t in samples]
    below = max(0., box[3] + clearance - min(values))
    above = min(0., box[1] - clearance - max(values))
    height = below if direction > 0 else above
    return a, b, c, d, height


def _smooth_candidate(curves, boxes, direction, spacing, inverse, *, ordinary=True):
    """One bounded arc over every actual obstacle discovered in this fragment.

    Candidate sampling only proposes a height; actual filled-ink audits below
    remain the acceptance gate. All sweeps restart at the original ribbon, so
    intermediate routing can never accumulate local bumps or stale geometry.
    """
    clearance = spacing * FINAL_SLUR_CLEARANCE_SPACES
    heights = [0.]
    for box in boxes:
        for curve in curves:
            lo, hi = box[0]-clearance, box[2]+clearance
            if not curve[0][0] < lo < hi < curve[-1][0]:
                raise ValueError('FINAL_SLUR_OBSTACLE_AT_PRESERVED_ENDPOINT')
            a, b = parameter_at_x(curve, lo), parameter_at_x(curve, hi)
            for n in range(33):
                t = a+(b-a)*n/32
                target = box[3]+clearance if direction > 0 else box[1]-clearance
                heights.append((target-cubic(curve, t)[1])/(3*t*(1-t)))
    height = max(heights) if direction > 0 else min(heights)
    adjusted = smooth_ribbon(curves, height, max_shift_px=spacing*FINAL_SLUR_MAX_SHIFT_SPACES)
    data = smooth_path(adjusted, inverse)
    checks = ribbon_shape_checks(curves, (), modified_curves=adjusted)
    checks['arc'] = arc_shape_checks(data, inverse.inverse(), ordinary=ordinary)
    return height, adjusted, data, checks


def _context_tip_repairs(index, graph, spacing):
    """Only same-staff contextual slurs bound to their exact native anchors."""
    from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT
    from score_data_generator.geometry.slur_ribbon import correct_tip_overhang
    selected = (graph.get('musical_notation') or {}).get('expression_plan') or {}
    if selected.get('policy_id') != RESOURCE_CONTEXT:
        return {}
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    relations = {r['relation_id']: r for r in graph['relations'] if r['kind'] == 'slur'}
    staves = {e['event_id']: e.get('display_staff_id', e.get('semantic_staff_id'))
              for e in graph['events']}
    repairs = {}
    for shape in index.shapes:
        if not shape.visible or shape.element.tag.rsplit('}',1)[-1] != 'path':
            continue
        owner = index.ancestor(shape.element, 'slur')
        if owner is None:
            continue
        relation = relations.get(source_id(owner))
        if not relation:
            continue
        staff = {staves.get(e) for e in relation['event_ids']}
        if len(staff) != 1 or None in staff:
            continue
        d = shape.element.get('d', '')
        fixed = correct_tip_overhang(d, frame @ index.matrices[shape.element], spacing)
        if fixed is None:
            continue
        anchors = relation['note_ids'] or relation['event_ids']
        if (owner.get('data-startid') != '#' + anchors[0]
                or owner.get('data-endid') != '#' + anchors[-1]):
            raise ValueError('FINAL_SLUR_RENDERED_SOURCE_ANCHOR_MISMATCH')
        data, shifts, checks = fixed
        repairs[shape.shape_number] = dict(node_number=shape.node_number,
            source_id=relation['relation_id'], original_d=d, path=data, tip_shifts=shifts,
            shape_checks=checks, bumps=[], obstacles=set())
    return repairs


def repair_slur_svg(payload, score, policy, raster_size, *, relation_kind="slur", printed_endpoints=None):
    """Derive at most three geometric sweeps; return no false repair success.

Each sweep is an analytic final-path operation, not another native candidate.
Only declared non-anchor hard witnesses seed routing. Common publication
readability then checks every actual notehead/rest/pedal against every slur.
"""
    validate_final_slur_policy(policy)
    if relation_kind not in {"slur", "tie"}:
        raise ValueError("FINAL_RIBBON_RELATION_KIND")
    tie = relation_kind == "tie"
    from score_data_generator.rendering.svg_index import SvgIndex
    from score_data_generator.visual.readability import audit_readability
    from score_data_generator.contracts import canonical_sha256
    graph = score.as_mapping() if hasattr(score, "as_mapping") else score
    joint_obstacles = not tie
    semantic_hash = canonical_sha256(graph)
    baseline = SvgIndex(payload, raster_size)
    report = audit_readability(baseline, score)
    original_report = deepcopy(report)
    from .slur_tuplet_obstacles import tuplet_slur_failures
    # Finish the historical note/rest/pedal routing first. New explicit
    # tuplet obstacles cannot perturb a repair that already clears all gates.
    initial_tuplets = [] if tie or report["hard_failures"] else tuplet_slur_failures(baseline, graph)
    initial_texts = _realized_tab_text_failures(baseline, graph, relation_kind=relation_kind)
    tips = {}
    if (tie or not report["hard_failures"]) and not initial_tuplets and not initial_texts:
        if not tie:
            tips = _context_tip_repairs(baseline, graph, report["staff_space_px"])
        if not tips:
            return payload, {"policy": policy, "status": "UNCHANGED_NO_HARD_SLUR_CONFLICT", "fragments": []}
    mutable = ET.fromstring(payload)
    elements = tuple(mutable.iter())
    frame = PageFrames(baseline.root_viewbox, raster_size).svg_to_raster
    relations = {r["relation_id"]: r for r in graph["relations"] if r["kind"] == relation_kind}
    paths, index, tuplet_witnesses, text_witnesses = {}, baseline, [], []
    if tips:
        # No accumulated movement. Reject a new intrusion instead of feeding
        # an adjusted ribbon back through another displacement.
        paths = tips
        for state in paths.values():
            node = elements[state['node_number'] - 1]
            node.set('d', state['path'])
            node.set('data-omr-slur-policy', FINAL_SLUR_POLICY)
            node.set('data-omr-original-path-sha256', sha256(state['original_d'].encode()).hexdigest())
        index = SvgIndex(ET.tostring(mutable, encoding='utf-8'), raster_size)
        report = audit_readability(index, score)
        if report['hard_failures'] or tuplet_slur_failures(index, graph):
            return payload, dict(policy=policy, status='REJECTED_SYMBOL_CLEARANCE', fragments=[])
    for sweep in range(0 if tips else FINAL_SLUR_SWEEPS):
        failures = [] if tie else [r for r in report["hard_failures"] if r["failure_class"] in _FAILURES]
        if not failures and not tie:
            failures = initial_tuplets if sweep == 0 else tuplet_slur_failures(index, graph)
            tuplet_witnesses.extend(deepcopy(failures))
        # Only the new exact TAB view adds text witnesses to the same finite
        # sweep. Include pre-existing text and newly reached text before
        # accepting a repaired rest/leaf route; do not move conflict elsewhere.
        text_failures = initial_texts if sweep == 0 else _realized_tab_text_failures(index, graph, relation_kind=relation_kind)
        text_witnesses.extend(deepcopy(text_failures))
        failures = failures + text_failures
        if not failures:
            break
        seen = set()
        # One smooth envelope per ribbon avoids several short, steep bumps
        # through a run of real rest obstacles. Endpoints, thickness and the
        # existing displacement/ink gates still decide acceptance.
        boxes = {}
        if joint_obstacles:
            for failure in failures:
                number, obstacle_number = failure['shape_numbers']
                box = _target_box(index, index.shapes[obstacle_number - 1])
                if number in boxes:
                    old = boxes[number]
                    box = (min(old[0], box[0]), min(old[1], box[1]),
                        max(old[2], box[2]), max(old[3], box[3]))
                boxes[number] = box
        routed = set()
        for failure in sorted(failures, key=lambda r: (r["shape_numbers"], r["owner_ids"])):
            number, obstacle_number = failure["shape_numbers"]
            if (number, obstacle_number) in seen:
                continue
            seen.add((number, obstacle_number))
            shape, obstacle = index.shapes[number - 1], index.shapes[obstacle_number - 1]
            owner, other = failure["owner_ids"]
            relation = relations.get(owner)
            native_owner = index.ancestor(shape.element, relation_kind)
            if relation is None or source_id(native_owner) != owner:
                raise ValueError("FINAL_SLUR_SOURCE_OWNER_MISMATCH")
            anchors = relation["note_ids"] or relation["event_ids"]
            # A surviving boundary tie can refer to the first printed leaf of
            # a continuous sustain. The original relation and every event ID
            # stay intact. Only the declared carrier determines SVG endpoints.
            printed = [(printed_endpoints or {}).get(key, key) for key in anchors]
            if (native_owner.get("data-startid") != "#" + printed[0]
                    or native_owner.get("data-endid") != "#" + printed[-1]):
                raise ValueError("FINAL_SLUR_RENDERED_SOURCE_ANCHOR_MISMATCH")
            if other in {anchors[0], anchors[-1], printed[0], printed[-1]}:
                # A real fret outline is text even at a logical slur endpoint.
                # The bounded router cannot move that endpoint; retain its hard
                # collision for ordinary quality rejection. A purported
                # non-anchor notehead witness is still an authority error.
                if failure["failure_class"] == relation_kind.upper() + "_SOURCE_TAB_TEXT_FILL_INTRUSION":
                    raise ValueError("FINAL_SLUR_OBSTACLE_AT_PRESERVED_ENDPOINT")
                raise ValueError("FINAL_SLUR_NONANCHOR_AUTHORITY_MISMATCH")
            if number not in paths:
                original_shape = baseline.shapes[number - 1]
                matrix = frame @ baseline.matrices[original_shape.element]
                curves = native_ribbon(original_shape.element.get("d", ""), matrix)
                side = 1 if native_owner.get("data-curvedir", relation.get("value") or "above") == "below" else -1
                if policy["direction"] == "opposite_side":
                    side *= -1
                paths[number] = {"curves": curves, "inverse": matrix.inverse(), "bumps": [],
                    "source_id": owner, "obstacles": set(), "side": side,
                    "obstacle_boxes": {},
                    "original_d": original_shape.element.get("d", ""), "node_number": original_shape.node_number}
            state = paths[number]
            state['obstacles'].add(other)
            if joint_obstacles and number in routed:
                continue
            routed.add(number)
            box = boxes[number] if joint_obstacles else _target_box(index, obstacle)
            if not tie:
                state['obstacle_boxes'][other] = box
                events = {e['event_id']: e for e in graph.get('events', ())}
                staffs = {events[e].get('display_staff_id', events[e].get('semantic_staff_id'))
                    for e in relation['event_ids'] if e in events}
                if not staffs or None in staffs:
                    raise ValueError('SLUR_CONTOUR_EVENT_STAFF')
                ordinary = len(staffs) == 1
                candidates, errors = [], []
                sides = (state['side'], -state['side']) if policy['direction'] == 'nearest_space' else (state['side'],)
                for side in sides:
                    try:
                        candidates.append(_smooth_candidate(state['curves'], state['obstacle_boxes'].values(),
                            side, report['staff_space_px'], state['inverse'], ordinary=ordinary))
                    except ValueError as exc:
                        errors.append(exc)
                if not candidates:
                    raise errors[0]
                height, adjusted, data, checks = min(candidates, key=lambda row: abs(row[0]))
                state.update(smooth_height=height, adjusted_curves=adjusted, shape_checks=checks)
                node = elements[state['node_number']-1]
                node.set('d', data)
                node.set('data-omr-slur-policy', FINAL_SLUR_POLICY)
                node.set('data-omr-original-path-sha256', sha256(state['original_d'].encode()).hexdigest())
                continue
            if policy["direction"] == "nearest_space" and not state["bumps"]:
                options = [_bump(state["curves"], (), box, d, report["staff_space_px"]) for d in (state["side"], -state["side"])]
                state["side"] = 1 if min(options, key=lambda row: abs(row[4]))[4] >= 0 else -1
            bump = _bump(state["curves"], state["bumps"], box, state["side"], report["staff_space_px"],
                broad_support=joint_obstacles)
            state["bumps"].append(bump)
            state["obstacles"].add(other)
            node = elements[state["node_number"] - 1]
            node.set("d", ribbon_path(state["curves"], state["bumps"], state["inverse"],
                max_shift_px=report["staff_space_px"] * FINAL_SLUR_MAX_SHIFT_SPACES))
            if tie:
                from score_data_generator.contracts import canonical_json_bytes
                from score_data_generator.notation.tab_tie_placement import POLICY
                node.set("data-omr-tab-tie-policy", POLICY)
                node.set("data-omr-tab-tie-repair", canonical_json_bytes({
                    "original_path": state["original_d"],
                    "repair_matrix": list(state["inverse"].inverse().as_tuple()),
                    "bumps": [list(b) for b in state["bumps"]],
                    "staff_space_px": report["staff_space_px"]}).decode("utf-8"))
            else:
                node.set("data-omr-slur-policy", FINAL_SLUR_POLICY)
            node.set("data-omr-original-path-sha256", sha256(state["original_d"].encode()).hexdigest())
        actual = ET.tostring(mutable, encoding="utf-8", xml_declaration=True)
        index = SvgIndex(actual, raster_size)
        report = audit_readability(index, score)
    for number, state in paths.items():
        if tie:
            state["shape_checks"] = ribbon_shape_checks(state["curves"], state["bumps"])
        shape = index.shapes[number - 1]
        actual_points = [p for contour in actual_contours(index, shape) for p in contour]
        if any(not (0 <= x <= raster_size[0] and 0 <= y <= raster_size[1]) for x, y in actual_points):
            raise ValueError("FINAL_SLUR_PAGE_BOUNDARY")
    if canonical_sha256(graph) != semantic_hash:
        raise ValueError("FINAL_SLUR_CHANGED_SEMANTIC_GRAPH")
    symbol_intrusions = _new_symbol_intrusions(baseline, index, paths, relations, report["staff_space_px"])
    remaining_tuplets = tuplet_slur_failures(index, graph) if tuplet_witnesses else []
    remaining_texts = _realized_tab_text_failures(index, graph, relation_kind=relation_kind)
    fragments = [{"source_id": state["source_id"], "shape_number": number,
        "obstacle_ids": sorted(state["obstacles"]), "paired_edge_thickness": "EXACT_VECTOR_PRESERVED",
        "endpoint_positions_and_tangents": "PRESERVED" if tie else "POSITIONS_PRESERVED_TANGENTS_BOUNDED",
        "geometry_bumps": [list(b) for b in state["bumps"]],
        **({"tangent_control_dx_px": list(state['tip_shifts']), "routing": "paired_tip_overhang"}
           if tips else {"smooth_control_shift_px": state['smooth_height'], "routing": "whole_fragment_single_arc"}
           if not tie else {}),
        "shape_checks": state["shape_checks"],
        "original_path_sha256": sha256(state["original_d"].encode()).hexdigest()}
        for number, state in sorted(paths.items())]
    return ET.tostring(mutable, encoding="utf-8", xml_declaration=True), {
        "policy": policy, "status": "REJECTED_SYMBOL_CLEARANCE" if symbol_intrusions else (
            "REJECTED" if remaining_tuplets or remaining_texts else report["status"]), "semantic_sha256": semantic_hash,
        "baseline_hard_pairs": len(original_report["hard_failures"]),
        "final_hard_pairs": len(report["hard_failures"]), "fragments": fragments,
        "new_symbol_intrusions": symbol_intrusions,
        **({"tuplet_digit_routing": {"basis": "source_bound_actual_text_gate_fill_witnesses",
            "witnesses": tuplet_witnesses, "remaining_hard_pairs": len(remaining_tuplets)}} if tuplet_witnesses else {}),
        **({"tab_text_routing": {"basis": "source_bound_actual_text_gate_fill_witnesses",
            "witnesses": text_witnesses, "remaining_hard_pairs": len(remaining_texts)}}
            if text_witnesses or remaining_texts else {}),
        "native_solution_claimed": False}
