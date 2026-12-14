"""Validate printed score-level navigation from actual SVG ink and owners."""
from __future__ import annotations

from score_data_generator.notation.registry import REGISTRY_VERSION
from score_data_generator.mei.navigation import NAVIGATION_TEXT, boundary_attributes, boundary_timestamp
from .geometry import envelope_for_shapes
from .semantic_join import codepoint, source_id


def _fragment(index, node, identity, ordinal, owner, shapes=None):
    shapes = index.descendant_shapes(node) if shapes is None else shapes
    if not shapes:
        raise ValueError("NAVIGATION_WITHOUT_ACTUAL_INK:" + identity)
    return {"fragment_id": f"{owner(node)['page_id']}.{identity}.fragment_{ordinal:03d}",
            "fragment_index": ordinal, "source_svg_id": source_id(node), **owner(node),
            "geometry": envelope_for_shapes(index, shapes), "shape_numbers": [s.shape_number for s in shapes],
            "observed_glyphs": [codepoint(s.element) for s in shapes if codepoint(s.element)]}


def _texts(node):
    return [n.get("data-text") for n in node.iter() if "omr-text-outline" in n.get("class", "").split()]


def _row(identity, kind, measures, fragments, **extra):
    return {"relation_id": identity, "kind": "navigation_" + kind,
        "notation_feature_key": "navigation:" + kind, "registry_version": REGISTRY_VERSION,
        "event_ids": [], "note_ids": [], "measure_numbers": measures,
        "start_measure_number": measures[0], "end_measure_number": measures[-1],
        "fragments": fragments, "source_endpoint_validation": "PASSED",
        "actual_symbol_validation": "PASSED", **extra}


def navigation_fragments(index, score, owner):
    nav = getattr(score, "navigation", None)
    if nav is None:
        return []
    rows = []
    measures = {m.number: m for m in score.measures}
    actual_measures = {int(n.get("data-n")): n for n in index.elements
        if n.get("class") == "measure" and not index.hidden[n]}
    expected_ids = {m.mark_id for m in nav.marks} | {e.ending_id for e in nav.endings}
    for n in index.elements:
        if not index.hidden[n] and {"repeatMark", "ending"}.intersection(n.get("class", "").split()) and source_id(n) not in expected_ids:
            raise ValueError("UNOWNED_RENDERED_NAVIGATION")
    for mark in nav.marks:
        instances = [n for n in index.source_instances(mark.mark_id) if n.get("class") == "repeatMark" and not index.hidden[n]]
        fragments = []
        for ordinal, n in enumerate(instances):
            own = owner(n)
            if own["measure_number"] != mark.measure_index:
                raise ValueError("NAVIGATION_MARK_MEASURE_MISMATCH")
            function = {"dc_al_fine": "daCapo", "ds_al_coda": "dalSegno", "to_coda": "coda",
                "dc_al_coda":"daCapo","ds_al_fine":"dalSegno"}.get(mark.kind,mark.kind)
            if n.get("data-func") != function:
                raise ValueError("NAVIGATION_MARK_FUNCTION_MISMATCH")
            stamp = "1" if mark.kind in {"segno","coda"} else boundary_timestamp(score, mark.measure_index)
            if n.get("data-tstamp") != stamp:
                raise ValueError("NAVIGATION_MARK_BOUNDARY_MISMATCH")
            fragment = _fragment(index,n,mark.mark_id,ordinal,owner)
            cps = fragment["observed_glyphs"]
            if mark.kind in {"segno","coda"}:
                if cps != ["E047" if mark.kind == "segno" else "E048"] or _texts(n):
                    raise ValueError("NAVIGATION_MARK_GLYPH_MISMATCH")
            elif cps or _texts(n) != [NAVIGATION_TEXT[mark.kind]]:
                raise ValueError("NAVIGATION_MARK_TEXT_MISMATCH")
            fragments.append(fragment)
        if mark.measure_index in actual_measures and not fragments:
            raise ValueError("MISSING_RENDERED_NAVIGATION_MARK")
        if fragments:
            rows.append(_row(mark.mark_id,mark.kind,[mark.measure_index],fragments,target_id=mark.target_id))
    for ending in nav.endings:
        instances = [n for n in index.source_instances(ending.ending_id) if "ending" in n.get("class", "").split() and not index.hidden[n]]
        fragments = []
        for ordinal,n in enumerate(instances):
            number = ",".join(map(str,ending.passes))
            if n.get("data-n") != number or any(text not in {number,"("+number+")"} for text in _texts(n)):
                raise ValueError("ENDING_PASS_NUMBER_MISMATCH")
            shapes = index.descendant_shapes(n)
            lines = [s for s in shapes if index.ancestor(s.element,"omr-text-outline") is None]
            if not lines and not shapes and "systemMilestone" in n.get("class", "").split():
                continue  # Source-only marker; actual spanning ink is required below.
            if not lines:
                raise ValueError("ENDING_WITHOUT_BRACKET_INK")
            system = index.ancestor(n,"system")
            system_numbers = {int(m.get("data-n")) for m in system.iter() if m.get("class") == "measure"}
            if not system_numbers.intersection(range(ending.start_measure,ending.end_measure+1)):
                raise ValueError("ENDING_SYSTEM_OWNERSHIP_MISMATCH")
            if n.get("data-lendsym") != ("angledown" if ending.closed else "none"):
                raise ValueError("ENDING_OPEN_CLOSED_SOURCE_MISMATCH")
            brackets = _ending_bracket(lines, ending.closed, is_last=ending.end_measure in system_numbers)
            _ending_numbers(index, n, system, score, brackets, number,
                            initial=ending.start_measure in system_numbers)
            fragments.append(_fragment(index,n,ending.ending_id,ordinal,owner))
        touches = set(range(ending.start_measure,ending.end_measure+1)) & set(actual_measures)
        if touches and not fragments:
            raise ValueError("MISSING_RENDERED_ENDING")
        expected_systems = {owner(actual_measures[number])["system_id"] for number in touches}
        if {fragment["system_id"] for fragment in fragments} != expected_systems:
            raise ValueError("ENDING_SYSTEM_FRAGMENT_COVERAGE_MISMATCH")
        if fragments:
            rows.append(_row(ending.ending_id,"ending",list(range(ending.start_measure,ending.end_measure+1)),
                fragments,repeat_id=ending.repeat_id,passes=list(ending.passes),closed=ending.closed))
    for repeat in nav.repeats:
        fragments = []
        boundaries = ((repeat.start_measure,"left"),(repeat.end_measure,"right"))
        if nav.policy_id is not None:
            from score_data_generator.core.navigation_plan import repeat_boundaries
            boundaries = repeat_boundaries(nav,repeat)
        for number, side in boundaries:
            # An adjacent combined bar is physically owned by the prior measure.
            adjacent = side == "left" and any(r.end_measure == number-1 for r in nav.repeats)
            split_start = False
            if adjacent:
                prior,current = actual_measures.get(number-1),actual_measures.get(number)
                if current is not None and (prior is None or owner(prior)["system_id"] != owner(current)["system_id"]):
                    split_start = True
                else:
                    number,side=number-1,"right"
            measure = actual_measures.get(number)
            if measure is None:
                continue
            form = "rptstart" if split_start else boundary_attributes(score,number)[side]
            if not split_start and measure.get("data-"+side) != form:
                raise ValueError("REPEAT_SOURCE_BOUNDARY_MISMATCH")
            if form == "rptboth":
                following=actual_measures.get(number+1)
                if following is None or owner(following)["system_id"] != owner(measure)["system_id"]:
                    form="rptend"
            bars=[n for n in measure.iter() if n.get("class") == "barLine" and not index.hidden[n]]
            candidates=[]
            for bar in bars:
                shapes=index.descendant_shapes(bar)
                if any(codepoint(s.element) == "E044" for s in shapes):
                    candidates.append((bar,shapes))
            if not candidates:
                raise ValueError("REPEAT_BOUNDARY_WITHOUT_DOTS")
            candidates.sort(key=lambda pair:min(s.bbox[0] for s in pair[1] if s.bbox))
            bar,shapes=candidates[0 if side == "left" else -1]
            _repeat_ink(index,shapes,form,len(score.staves))
            fragment=_fragment(index,bar,repeat.repeat_id,len(fragments),owner,shapes)
            fragment.update(boundary_side=side,barline_form=form,semantic_boundary_measure=number)
            fragments.append(fragment)
        if repeat.times > 2 and repeat.end_measure in actual_measures:
            instances=[n for n in index.source_instances(repeat.repeat_id+"_count") if not index.hidden[n]]
            if len(instances) != 1 or _texts(instances[0]) != [str(repeat.times) + " times"]:
                raise ValueError("REPEAT_THREE_TIMES_INSTRUCTION_MISSING")
            fragments.append(_fragment(index,instances[0],repeat.repeat_id,len(fragments),owner))
        if fragments:
            rows.append(_row(repeat.repeat_id,"repeat",[repeat.start_measure,repeat.end_measure],fragments,times=repeat.times))
    return rows


def _repeat_ink(index, shapes, form, staff_count):
    dots=[s for s in shapes if codepoint(s.element) == "E044"]
    required=2*staff_count*(2 if form == "rptboth" else 1)
    if len(dots) != required:
        raise ValueError("REPEAT_DOT_CARDINALITY_MISMATCH")
    lines=[s for s in shapes if codepoint(s.element) is None and s.bbox is not None]
    xvalues=sorted({round((s.bbox[0]+s.bbox[2])/2,7) for s in lines})
    if len(xvalues) != (3 if form == "rptboth" else 2):
        raise ValueError("REPEAT_BARLINE_STROKES_MISMATCH")
    centers=[(s.bbox[0]+s.bbox[2])/2 for s in dots]
    if form == "rptstart" and not all(x>xvalues[-1] for x in centers):
        raise ValueError("FORWARD_REPEAT_DOT_SIDE_MISMATCH")
    if form == "rptend" and not all(x<xvalues[0] for x in centers):
        raise ValueError("BACKWARD_REPEAT_DOT_SIDE_MISMATCH")
    if form == "rptboth" and not (sum(x<xvalues[0] for x in centers)==2*staff_count and sum(x>xvalues[-1] for x in centers)==2*staff_count):
        raise ValueError("COMBINED_REPEAT_DOT_SIDE_MISMATCH")


def _ending_bracket(lines, closed, *, is_last):
    """Check actual line endpoints; source @lendsym alone is insufficient."""
    epsilon=1e-7  # Arithmetic endpoint equality, not a musical tolerance.
    horizontals=[]
    verticals=[]
    for shape in lines:
        points=shape.points
        if len(points)<2:
            continue
        xs,ys=[p[0] for p in points],[p[1] for p in points]
        if max(ys)-min(ys)<=epsilon and max(xs)-min(xs)>epsilon:
            horizontals.append((min(xs),max(xs),sum(ys)/len(ys)))
        if max(xs)-min(xs)<=epsilon and max(ys)-min(ys)>epsilon:
            verticals.append((sum(xs)/len(xs),min(ys),max(ys)))
    if not horizontals:
        raise ValueError("ENDING_HORIZONTAL_BRACKET_INK_MISSING")
    if is_last:
        for _,right,baseline in horizontals:
            hooks=[line for line in verticals if abs(line[0]-right)<=epsilon
                   and abs(line[1]-baseline)<=epsilon and line[2]>baseline+epsilon]
            if bool(hooks) != closed:
                raise ValueError("ENDING_ACTUAL_OPEN_CLOSED_ENDPOINT_MISMATCH")
    return sorted(horizontals, key=lambda line: line[2])


def _ending_numbers(index, node, system, score, brackets, number, *, initial):
    """Each native part-staff bracket owns exactly one actual printed number."""
    from score_data_generator.geometry.affine import numbers
    epsilon = 1e-7
    if len(brackets) != len(score.parts):
        raise ValueError("ENDING_PART_BRACKET_CARDINALITY_MISMATCH")
    texts = [n for n in node.iter() if "omr-text-outline" in n.get("class", "").split()
             and not index.hidden[n]]
    if len(texts) != len(brackets):
        raise ValueError("ENDING_NUMBER_PER_BRACKET_INK_MISSING")
    matched = set()
    for text in texts:
        allowed = {number} if initial else {number, "(" + number + ")"}
        if text.get("data-text") not in allowed:
            raise ValueError("ENDING_INITIAL_NUMBER_INK_MISSING" if initial else "ENDING_PASS_NUMBER_MISMATCH")
        coords = numbers(text.get("data-baseline", ""))
        if len(coords) != 4:
            raise ValueError("ENDING_NUMBER_BASELINE_MISSING")
        x,y = index.matrices[text].apply(*coords[:2])
        candidates = []
        for ordinal, (part, bracket) in enumerate(zip(score.parts, brackets)):
            staff_number = min(staff.number for staff in score.staves if staff.part_id == part.part_id)
            staff = next((n for n in system.iter() if n.get("class") == "staff"
                          and n.get("data-n") == str(staff_number) and not index.hidden[n]), None)
            if staff is None:
                raise ValueError("ENDING_NUMBER_WITHOUT_ACTUAL_PART_STAFF")
            staff_lines = [shape for shape in index.descendant_shapes(staff)
                           if index.parents.get(shape.element) is staff and shape.points]
            if not staff_lines:
                raise ValueError("ENDING_NUMBER_WITHOUT_ACTUAL_STAFF_LINES")
            top = min(point[1] for shape in staff_lines for point in shape.points)
            left,right,baseline = bracket
            if left-epsilon <= x <= right+epsilon and baseline-epsilon <= y <= top+epsilon:
                candidates.append(ordinal)
        if len(candidates) != 1 or candidates[0] in matched:
            raise ValueError("ENDING_NUMBER_ACTUAL_PART_STAFF_OWNERSHIP_MISMATCH")
        matched.add(candidates[0])
