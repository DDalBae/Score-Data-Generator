"""Source-bound annotation lanes for explicitly selected native tuplet trees.

Pinned 6.2.1 skips inner tuplets in AdjustTupletsYFunctor. Keep native leaf ink,
local ratio glyphs and bracket x anchors; place the child inside its parent's
lane and cut the bracket around its own number. Ordinary hard gates still apply.
"""
from copy import deepcopy
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.geometry.affine import numbers
from score_data_generator.visual.geometry import geometry_for_shape
from score_data_generator.visual.semantic_join import codepoint, source_id
from .svg_index import SvgIndex, local_name
from score_data_generator.core.nested_tuplets import has_nested_tuplets

POLICY = "nested-source-bracket-lanes-v1"
RECEIPT = "data-omr-nested-tuplet-layout"
MAX_STAFF_SPACES = 12


def _lane_order(root, groups, *, rational=False):
    children = [r for r in groups.values() if r['parent_tuplet_id'] == root['relation_id']]
    if not children:
        return ()  # A flat group needs no nested annotation repair.
    if not rational:
        return (children[0], root)
    result = []
    def visit(group, ancestors):
        identity = group['relation_id']
        if identity in ancestors or len(ancestors) >= 4:
            raise ValueError('NESTED_LAYOUT_SOURCE_TREE')
        for child in groups.values():
            if child['parent_tuplet_id'] == identity:
                visit(child, ancestors + (identity,))
        result.append(group)
    visit(root, ())
    return tuple(result)


def _horizontal_gap(box, spacing, x0, x1, *, recenter=False):
    gap0, gap1 = box[0] - spacing / 4, box[2] + spacing / 4
    dx = 0.0
    if not x0 < gap0 < gap1 < x1 and recenter and gap1 - gap0 < x1 - x0:
        # The native inner ratio can be off-centre even when its unchanged ink
        # and clearance fit the actual bracket. Only the new profile opts in.
        dx = (x0 + x1 - gap0 - gap1) / 2
        gap0, gap1 = gap0 + dx, gap1 + dx
    if not x0 < gap0 < gap1 < x1 or abs(dx) > spacing:
        raise ValueError("NESTED_LAYOUT_LABEL_EXCEEDS_ANCHORS")
    return gap0, gap1, dx


def _rational_lane(body, top, bottom, spacing, half, center, height, preferred,
                   *, number_extent=None, obstacles=()):
    """Choose the closest clear side, within the existing per-group bounds."""
    candidates = []
    for direction in (preferred, -preferred):
        boundary = bottom if direction > 0 else top
        edge = max(bottom, body[3]) if direction > 0 else min(top, body[1])
        for step in range(MAX_STAFF_SPACES * 4 + 1):
            bar = edge + direction * (spacing * (.75 + step / 4) + half)
            dy = bar - center
            reach = abs(bar - boundary) + half
            if not (reach <= MAX_STAFF_SPACES * spacing and abs(dy) <= MAX_STAFF_SPACES * spacing
                    and 0 <= bar - half < bar + half <= height):
                continue
            if number_extent is not None:
                x0,x1,number_half = number_extent
                margin = spacing * .1
                box = (x0-margin,bar-number_half-margin,x1+margin,bar+number_half+margin)
                if any(all(max(box[i], other[i]) < min(box[i+2], other[i+2]) for i in (0,1))
                        for other in obstacles):
                    continue
            candidates.append((reach, direction != preferred, abs(dy), direction, bar, dy))
            break
    if not candidates:
        raise ValueError('NESTED_LAYOUT_LANE_BUDGET')
    _, _, _, direction, bar, dy = min(candidates)
    return direction, bar, dy


def _box(index, shapes):
    boxes = [geometry_for_shape(index, s)["bbox_xyxy"] for s in shapes]
    if not boxes:
        raise ValueError("NESTED_LAYOUT_EMPTY_INK")
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _beam_side_shift(digits, beam, space):
    """Keep a flat tuplet ratio on its native side of its own beam."""
    if digits[1] < beam[1] and digits[3] < beam[3]:
        return min(0., beam[1] - .22 * space - digits[3])
    if digits[3] > beam[3] and digits[1] > beam[1]:
        return max(0., beam[3] + .22 * space - digits[1])
    return None


def clear_flat_tuplet_beams(payload, score):
    """Translate a complete ordinary bracket with its digits, only on a
    witnessed fill crossing. Time, ratio, x, slopes and beam stay unchanged.
    """
    if (not getattr(score, 'score_variation', None) or getattr(score, 'tablature', None)
            or has_nested_tuplets(score) or b'tupletNum' not in payload):
        return payload
    from score_data_generator.visual.text_readability import audit_text_readability
    from score_data_generator.visual.tuplets import tuplet_presentation
    graph = score.as_mapping()
    groups = {r['relation_id']: r for r in graph['relations'] if r['kind'] == 'tuplet'}
    beams = {r['relation_id']: r for r in graph['relations'] if r['kind'] == 'beam'}
    if not groups or not beams or any(s.get('line_count') != 5 for s in graph['staves']):
        return payload
    viewport = numbers(ET.fromstring(payload).get('viewBox', ''))
    size = tuple(map(int, viewport[2:]))
    index = SvgIndex(payload, size)
    proposals = {}
    for failure in audit_text_readability(index)['hard_failures']:
        first, second = (index.shapes[i-1] for i in failure['shape_numbers'])
        for glyph, strip in ((first, second), (second, first)):
            digits = index.ancestor(glyph.element, 'tupletNum')
            beam = index.ancestor(strip.element, 'beam')
            if digits is None or beam is None or local_name(strip.element) != 'polygon':
                continue
            owner = index.ancestor(digits, 'tuplet')
            if owner is None or index.ancestor(beam, 'tuplet') is not owner:
                continue
            identity, key = source_id(owner), source_id(beam)
            group, run = groups.get(identity), beams.get(key)
            if (not group or not run or group['event_ids'] != run['event_ids']
                    or group['voice_id'] != run['voice_id'] or group['staff_id'] != run['staff_id']):
                continue
            if identity in proposals:
                continue
            annotations = [s for s in index.descendant_shapes(owner)
                if index.ancestor(s.element, 'tupletNum') is digits
                or index.ancestor(s.element, 'tupletBracket') is not None]
            tuplet_presentation(index, owner, group, graph, annotations)
            number_box = _box(index, index.descendant_shapes(digits))
            polygons = [s for s in index.descendant_shapes(beam) if s.visible
                and local_name(s.element) == 'polygon' and s.bbox is not None
                and s.bbox[0] < number_box[2] and s.bbox[2] > number_box[0]]
            _, _, space = _staff(index, owner)
            dy = _beam_side_shift(number_box, _box(index, polygons), space)
            if dy is None or not 0 < abs(dy) <= space:
                continue  # Original collision remains for the mandatory gate.
            nodes = [n for n in owner if n.get('class') in ('tupletNum', 'tupletBracket')]
            if digits not in nodes or len(nodes) > 2:
                raise ValueError('TUPLET_BEAM_ANNOTATION_OWNER')
            for node in nodes:
                matrix = index.matrices[node]
                if matrix.b or matrix.c or matrix.d <= 0:
                    raise ValueError('TUPLET_BEAM_ANNOTATION_AXIS')
                node.set('transform', (node.get('transform', '') +
                    f' translate(0,{dy / matrix.d:.12g})').strip())
            proposals[identity] = dict(beam=key, dy_px=dy, staff_space_px=space,
                glyph_id=source_id(digits), witness=failure)
    if not proposals:
        return payload
    index.root.set('data-omr-tuplet-beam-layout', canonical_json_bytes(proposals).decode())
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True)


def _staff(index, node, *, line_count=5):
    staff = index.ancestor(node, "staff")
    strokes = [s for s in index.descendant_shapes(staff) if index.parents[s.element] is staff]
    points = [tuple(dict.fromkeys(s.points)) for s in strokes]
    if line_count == 6:
        from score_data_generator.geometry.tablature_alignment import join_tab_line_segments
        points = join_tab_line_segments(points)
    if len(points) != line_count or any(len(p) != 2 or p[0][1] != p[1][1] for p in points):
        raise ValueError("NESTED_LAYOUT_STAFF_STROKES")
    ys = sorted(p[0][1] for p in points)
    spacing = (ys[-1] - ys[0]) / (line_count - 1)
    if spacing <= 0 or any(abs(y - ys[0] - n * spacing) > 1e-6 for n, y in enumerate(ys)):
        raise ValueError("NESTED_LAYOUT_STAFF_SPACING")
    return ys[0], ys[-1], spacing


def _annotation(index, node, relation, graph):
    from score_data_generator.visual.tuplets import tuplet_presentation
    shapes = [s for s in index.descendant_shapes(node)
        if index.ancestor(s.element, "tuplet") is node
        and (index.ancestor(s.element, "tupletNum") is not None
             or index.ancestor(s.element, "tupletBracket") is not None)]
    tuplet_presentation(index, node, relation, graph, shapes)
    digits = [s for s in shapes if codepoint(s.element)]
    brackets = [s for s in shapes if not codepoint(s.element)]
    owners = {index.ancestor(s.element, "tupletNum") for s in digits}
    if len(owners) != 1 or len(brackets) not in {1, 2}:
        raise ValueError("NESTED_LAYOUT_ANNOTATION_TOPOLOGY")
    number = owners.pop()
    for s in [*brackets, *digits]:
        matrix = index.matrices[s.element]
        if matrix.b or matrix.c or matrix.a <= 0 or matrix.d <= 0:
            raise ValueError("NESTED_LAYOUT_AXIS_ALIGNED_INK")
    paths = [s.points for s in brackets]
    if any(local_name(s.element) != "polyline" for s in brackets):
        raise ValueError("NESTED_LAYOUT_BRACKET_PRIMITIVE")
    # Native brackets have two vertical hooks and one horizontal level, with
    # either a number gap or the defective uninterrupted inner bar.
    levels = sorted({round(y, 6) for path in paths for _, y in path})
    if len(levels) != 2 or any(len(p) not in {3, 4} for p in paths):
        raise ValueError("NESTED_LAYOUT_HORIZONTAL_BRACKET_REQUIRED")
    horizontal = [(a, b) for p in paths for a, b in zip(p, p[1:]) if abs(a[1] - b[1]) < 1e-6]
    if len(horizontal) != len(paths) or any(abs(a[1] - horizontal[0][0][1]) > 1e-6 for a, _ in horizontal):
        raise ValueError("NESTED_LAYOUT_HORIZONTAL_BRACKET_REQUIRED")
    bar = horizontal[0][0][1]
    hook = levels[0] if abs(bar - levels[1]) < 1e-6 else levels[1]
    x0 = min(x for p in paths for x, _ in p)
    x1 = max(x for p in paths for x, _ in p)
    if any(abs(a[0] - b[0]) > 1e-6 and abs(a[1] - b[1]) > 1e-6
           for p in paths for a, b in zip(p, p[1:])):
        raise ValueError("NESTED_LAYOUT_HORIZONTAL_BRACKET_REQUIRED")
    return number, digits, brackets, x0, x1, abs(bar - hook), 1 if bar > hook else -1


def _tab_tuplet_membership(index, node, group, graph):
    """Bind actual tabGrp carriers without treating chord IDs as note IDs.

    Single-note groups retain the historical direct-leaf check. Composite
    groups use the same tabGrp/corresp and note/rest owner contract as the MEI
    writer and independent semantic join, before final fret outlining occurs.
    """
    error = 'TAB_TUPLET_NATIVE_LEAF_MEMBERSHIP'
    members = group['event_ids']
    events = {event['event_id']: event for event in graph.get('events', ())}
    if not any(events.get(identity, {}).get('kind') in {'chord', 'rest'} for identity in members):
        if any(len(index.source_instances(i)) != 1 or
                index.ancestor(index.source_instances(i)[0], 'tuplet') is not node for i in members):
            raise ValueError(error)
        return
    if not members or len(set(members)) != len(members):
        raise ValueError(error)
    carriers, leaves = [], []
    for identity in members:
        event = events.get(identity)
        if event is None or event['kind'] not in {'note', 'chord', 'rest'}:
            raise ValueError(error)
        notes = [note['note_id'] for note in event['notes']]
        if ((event['kind'] == 'note' and len(notes) != 1)
                or (event['kind'] == 'chord' and len(notes) < 2)
                or (event['kind'] == 'rest' and notes)
                or len(set(notes)) != len(notes)):
            raise ValueError(error)
        instances = index.source_instances(identity + '_tab_group')
        if len(instances) != 1:
            raise ValueError(error)
        carrier = instances[0]
        if (carrier.get('class') != 'tabGrp' or carrier.get('data-corresp') != '#' + identity
                or index.ancestor(carrier, 'tuplet') is not node):
            raise ValueError(error)
        actual = [child for child in carrier.iter() if not index.hidden[child]
                  and child.get('class') in {'note', 'rest', 'mRest', 'chord'}]
        expected = notes if event['kind'] != 'rest' else [identity + '_tab_rest']
        kind = 'note' if event['kind'] != 'rest' else 'rest'
        if (len(actual) != len(expected) or {source_id(child) for child in actual} != set(expected)
                or any(child.get('class') != kind
                       or len(index.source_instances(source_id(child))) != 1
                       or index.ancestor(child, 'tabGrp') is not carrier
                       or index.ancestor(child, 'tuplet') is not node for child in actual)):
            raise ValueError(error)
        if event['kind'] == 'rest':
            from score_data_generator.visual.tablature import validate_tab_rest_carrier
            validate_tab_rest_carrier(index, actual[0], event)
        carriers.append(carrier)
        leaves.extend(actual)
    actual_carriers = [child for child in node.iter() if not index.hidden[child]
                       and child.get('class') == 'tabGrp']
    actual_leaves = [child for child in node.iter() if not index.hidden[child]
                    and child.get('class') in {'note', 'rest', 'mRest', 'chord'}]
    if actual_carriers != carriers or len(actual_leaves) != len(leaves) or set(actual_leaves) != set(leaves):
        raise ValueError(error)


def finalize_tab_tuplets(payload, score):
    """Keep selected TAB ratios outside their six native string lines.

    Native TAB can place a complete ratio on a string. Reuse the ordinary
    bounded annotation lane search; keep the actual glyphs, source members and
    native horizontal anchors. Historical unselected output is untouched.
    """
    tab = getattr(getattr(score, 'musical', None), 'tablature', None)
    if tab is None or tab.view_kind != 'tablature':
        return payload
    graph = score.as_mapping()
    from score_data_generator.notation.tab_presentation import uses_tab_tuplet_lanes
    if not uses_tab_tuplet_lanes(graph):
        return payload
    groups = [r for r in graph['relations'] if r['kind'] == 'tuplet']
    if not groups:
        return payload
    viewport = numbers(ET.fromstring(payload).get('viewBox', ''))
    if len(viewport) != 4 or viewport[:2] != (0, 0) or any(v <= 0 or not v.is_integer() for v in viewport[2:]):
        raise ValueError('TAB_TUPLET_NATIVE_VIEWPORT')
    size = tuple(map(int, viewport[2:]))
    index = SvgIndex(payload, size)
    receipt = 'data-omr-tab-tuplet-layout'
    if index.root.get(receipt) is not None:
        raise ValueError('TAB_TUPLET_RAW_INPUT_REQUIRED')
    records = []
    for group in groups:
        for node in index.source_instances(group['relation_id']):
            if 'parent_tuplet_id' in group:
                raise ValueError('TAB_TUPLET_FLAT_GROUP_REQUIRED')
            _tab_tuplet_membership(index, node, group, graph)
            top, bottom, spacing = _staff(index, node, line_count=6)
            number, digits, brackets, x0, x1, hook, direction = _annotation(index, node, group, graph)
            box = _box(index, digits)
            # A fret centred on an outer string and the opposite voice's
            # stem can protrude beyond the six lines. Check the actual spans.
            own = {s.element for s in [*digits, *brackets]}
            outside = box[3] < top or box[1] > bottom
            obstacles = [s.bbox for s in index.shapes
                         if s.visible and s.bbox and s.element not in own]
            if outside:
                # A free number in the central gap does not imply that the
                # horizontal arms or the two outer hooks clear the other layer.
                # Keep clean native ink verbatim. Use literal stem extents
                # here, not the envelope of the entire second voice.
                stem_boxes = [s.bbox for s in index.shapes if s.visible and s.bbox
                              and s.element not in own and index.ancestor(s.element, 'stem') is not None]
                bracket_contact = any(
                    all(min(a[i], b[i]) <= stem[i+2] + 1e-6 and
                        max(a[i], b[i]) >= stem[i] - 1e-6 for i in (0, 1))
                    for line in brackets for a, b in zip(line.points, line.points[1:])
                    for stem in stem_boxes)
                if not bracket_contact and not any(
                        all(max(box[i], other[i]) < min(box[i+2], other[i+2]) for i in (0,1))
                        for other in obstacles):
                    continue
            gap0, gap1, dx = _horizontal_gap(box, spacing, x0, x1, recenter=True)
            body = _box(index, [s for s in index.descendant_shapes(node) if s.element not in own])
            height = box[3] - box[1]
            half = max(height / 2, hook)
            # Outside the staff, a parallel beam can cross either hook.
            # Reserve the whole bracket when escaping that occupied lane.
            extent = (x0, x1, half)
            direction, bar, dy = _rational_lane(body, top, bottom, spacing, half,
                (box[1] + box[3]) / 2, size[1], direction,
                number_extent=extent, obstacles=obstacles)
            matrix = index.matrices[number]
            number.set('transform', (number.get('transform', '') +
                f' translate({dx / matrix.a:.12g},{dy / matrix.d:.12g})').strip())
            if len(brackets) != 2:
                raise ValueError('TAB_TUPLET_NATIVE_SPLIT_BRACKET_REQUIRED')
            paths = [((x0, bar - direction * hook), (x0, bar), (gap0, bar)),
                     ((gap1, bar), (x1, bar), (x1, bar - direction * hook))]
            for shape, points in zip(brackets, paths, strict=True):
                inverse = index.matrices[shape.element].inverse()
                shape.element.set('points', ' '.join(f'{x:.12g},{y:.12g}' for x, y in
                    (inverse.apply(*p) for p in points)))
            records.append({'relation_id': group['relation_id'], 'number_shift_px': [dx, dy],
                'bracket_x_px': [x0, x1], 'bar_y_px': bar})
            index = SvgIndex(ET.tostring(index.root), size)
    if not records:
        return payload
    index.root.set(receipt, canonical_json_bytes({'policy_id': 'source-tab-tuplet-lane-v1',
        'source_sha256': canonical_sha256(graph), 'placements': records,
        'qualification': 'REQUIRES_ORDINARY_FINAL_GEOMETRY_AND_READABILITY'}).decode())
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True)


def finalize_nested_tuplets(payload, score):
    if not has_nested_tuplets(score):
        return payload
    from score_data_generator.dataset.nested_tuplets import validate_nested_tuplets_source
    from score_data_generator.visual.nested_tuplets import validate_native_chain
    graph = score.as_mapping()
    from score_data_generator.notation.difficulty import selected as difficulty_selected
    from score_data_generator.notation.rational_tuplets import selected as rational_selected
    rational = rational_selected(graph)
    recenter = rational or difficulty_selected(graph.get('score_variation', {}).get('policy'))
    validate_nested_tuplets_source(graph)
    viewport = numbers(ET.fromstring(payload).get("viewBox", ""))
    if len(viewport) != 4 or viewport[:2] != (0, 0) or any(v <= 0 or not v.is_integer() for v in viewport[2:]):
        raise ValueError("NESTED_LAYOUT_NATIVE_VIEWPORT")
    size = tuple(map(int, viewport[2:]))
    index = SvgIndex(payload, size)
    if index.root.get(RECEIPT) is not None:
        raise ValueError("NESTED_LAYOUT_RAW_INPUT_REQUIRED")
    groups = {r["relation_id"]: r for r in graph["relations"] if "parent_tuplet_id" in r}
    events = {e["event_id"]: e for e in graph["events"]}
    records = []
    for relation in groups.values():
        if relation["parent_tuplet_id"] is not None:
            continue
        roots = index.source_instances(relation["relation_id"])
        if not roots:
            continue  # Other pages are checked by the ordinary source join.
        lane_order = _lane_order(relation, groups, rational=rational)
        if not lane_order:
            continue
        if 'logical_leaves' not in relation and len(roots) != 1:
            raise ValueError("NESTED_LAYOUT_NATIVE_ROOT_MEMBERSHIP")
        for original_root in roots:
            root_node = next(n for n in index.source_instances(relation['relation_id'])
                if n.get('data-native-fragment-id') == original_root.get('data-native-fragment-id'))
            fragment_number = None
            members = relation['event_ids']
            if 'logical_leaves' in relation:
                members = root_node.get('data-source-member-ids', '').split()
                if not members or len({events[i]['measure_index'] for i in members}) != 1:
                    raise ValueError('GLOBAL_TUPLET_LAYOUT_FRAGMENT_MEMBERS')
                fragment_number = events[members[0]]['measure_index']
                if members != [i for i in relation['event_ids'] if events[i]['measure_index'] == fragment_number]:
                    raise ValueError('GLOBAL_TUPLET_LAYOUT_FRAGMENT_MEMBERS')
            for identity in members:
                leaves = index.source_instances(identity)
                if len(leaves) != 1:
                    raise ValueError("NESTED_LAYOUT_NATIVE_LEAF_MEMBERSHIP")
                validate_native_chain(index, leaves[0], events[identity], groups, max_depth=4 if rational else 2)
            top, bottom, spacing = _staff(index, root_node)
            direction = _annotation(index, root_node, relation, graph)[-1]
            for group in lane_order:
                nodes = index.source_instances(group["relation_id"])
                if fragment_number is not None:
                    nodes = [n for n in nodes if n.get('data-native-fragment-id') ==
                        f"{group['relation_id']}__bar_{fragment_number:03d}"]
                    if not nodes:
                        if any(events[i]['measure_index'] == fragment_number for i in group['event_ids']):
                            raise ValueError('GLOBAL_TUPLET_NESTED_FRAGMENT_MISSING')
                        continue
                if len(nodes) != 1:
                    raise ValueError("NESTED_LAYOUT_NATIVE_GROUP_MEMBERSHIP")
                node = nodes[0]
                number, digits, brackets, x0, x1, hook, _ = _annotation(index, node, group, graph)
                number_box = _box(index, digits)
                height = number_box[3] - number_box[1]
                try:
                    gap0, gap1, dx = _horizontal_gap(number_box, spacing, x0, x1, recenter=recenter)
                except ValueError as exc:
                    if rational:
                        raise ValueError(f'{exc}:{group["relation_id"]}:box={number_box}:spacing={spacing}:anchors={(x0,x1)}') from exc
                    raise
                # Exclude only this group's annotation. Descendant child ink is an
                # obstacle for the outer lane; all source leaf ink stays untouched.
                own = {s.element for s in [*digits, *brackets]}
                body = _box(index, [s for s in index.descendant_shapes(node) if s.element not in own])
                edge = max(bottom, body[3]) if direction > 0 else min(top, body[1])
                half = max(height / 2, hook)
                bar = edge + direction * (spacing * .75 + half)
                dy = bar - (number_box[1] + number_box[3]) / 2
                if rational:
                    direction, bar, dy = _rational_lane(body, top, bottom, spacing, half,
                        (number_box[1] + number_box[3]) / 2, size[1], direction,
                        number_extent=(number_box[0]+dx,number_box[2]+dx,height/2),
                        obstacles=[s.bbox for s in index.shapes if s.visible and s.bbox and s.element not in own])
                boundary = bottom if direction > 0 else top
                if (abs(bar - boundary) + half > MAX_STAFF_SPACES * spacing
                        or abs(dy) > MAX_STAFF_SPACES * spacing
                        or not 0 <= bar - half < bar + half <= size[1]):
                    if rational:
                        raise ValueError(f'NESTED_LAYOUT_LANE_BUDGET:{group["relation_id"]}:spacing={spacing}:bar={bar}:boundary={boundary}:half={half}:dy={dy}:body={body}:direction={direction}')
                    raise ValueError("NESTED_LAYOUT_LANE_BUDGET")
                transform = index.matrices[number]
                shift = f'{dx / transform.a:.12g}' if dx else '0'
                number.set("transform", (number.get("transform", "") + f" translate({shift},{dy / transform.d:.12g})").strip())
                if len(brackets) == 1:
                    original = brackets[0]
                    duplicate = deepcopy(original.element)
                    for key in ("id", "data-id"):
                        duplicate.attrib.pop(key, None)
                    index.parents[original.element].insert(list(index.parents[original.element]).index(original.element) + 1, duplicate)
                    carriers = [(original.element, index.matrices[original.element]), (duplicate, index.matrices[original.element])]
                else:
                    carriers = [(s.element, index.matrices[s.element]) for s in brackets]
                paths = [((x0, bar - direction * hook), (x0, bar), (gap0, bar)),
                         ((gap1, bar), (x1, bar), (x1, bar - direction * hook))]
                for (element, matrix), points in zip(carriers, paths):
                    inverse = matrix.inverse()
                    element.set("points", " ".join(f"{x:.12g},{y:.12g}" for x, y in (inverse.apply(*p) for p in points)))
                records.append({"relation_id": group["relation_id"], "parent_tuplet_id": group["parent_tuplet_id"],
                    "direction": "below" if direction > 0 else "above", "number_shift_px": dy,
                    "bracket_x_px": [x0, x1], "bar_y_px": bar, "number_gap_px": [gap0, gap1]})
                if fragment_number is not None:
                    records[-1]['source_measure_index'] = fragment_number
                if recenter:
                    records[-1]['number_horizontal_shift_px'] = dx
                index = SvgIndex(ET.tostring(index.root), size)
    index.root.set(RECEIPT, canonical_json_bytes({"policy_id": 'rational-source-bracket-lanes-v1' if rational else 'nested-source-bracket-lanes-v2' if recenter else POLICY,
        "source_sha256": canonical_sha256(graph), "placements": records,
        "qualification": "REQUIRES_ORDINARY_FINAL_GEOMETRY_AND_READABILITY"}).decode())
    return ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
