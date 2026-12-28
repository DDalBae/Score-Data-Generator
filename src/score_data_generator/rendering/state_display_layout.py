"""Translate existing native cancellation/key blocks in an actual free corridor.

No notation glyph is added, removed, rescaled or synthesized. The original
native raw is bound by FinalizedPageContext's complete finalization replay;
this small receipt describes the input to this last layout step separately.
"""
from hashlib import sha256
import json
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.core.notation import active_state
from score_data_generator.mei.key_cancellation import cancellation_steps
from score_data_generator.notation.state_display import (
    POLICY, bounded_positions, changed_axes, previous_state, selected,
)
from score_data_generator.visual.geometry import envelope_for_shapes
from score_data_generator.visual.semantic_join import codepoint, source_id

RECEIPT = "data-omr-state-display-layout"
LAYOUT = "native-paired-state-spacing-v1"
INLINE_LAYOUT = "native-paired-inline-state-spacing-v2"


def _algorithm(rows):
    return INLINE_LAYOUT if any(r.get('inline') or r.get('clef_context') for r in rows) else LAYOUT


def _digest(root):
    def tree(node):
        return [node.tag, dict(node.attrib), node.text, node.tail, [tree(n) for n in node]]
    return canonical_sha256(tree(root))


def paired_key_groups(index, score, engraving):
    """Exact source-owned native pairs, including actual boundary courtesy."""
    from score_data_generator.core.compact_satb import typed_display_staves
    from score_data_generator.visual.state import _key_register, _state_symbol
    staves = {str(s.number): s.staff_id for s in typed_display_staves(score)}
    starts = {s["measure_numbers"][0] for s in engraving["systems"]}
    from score_data_generator.notation.repeat_display import printed_tokens
    following = {t['source_measure_numbers'][0]: t['source_measure_numbers'][-1] + 1
        for t in printed_tokens(score,engraving)}
    result, owned = [], set()
    for staff in index.elements:
        if staff.get("class") != "staff" or index.hidden[staff]:
            continue
        measure = index.ancestor(staff, "measure")
        number = int(measure.get("data-n", "0"))
        staff_id = staves[staff.get("data-n")]
        next_number = following.get(number, number + 1)
        for courtesy, destination in ((False, number), (True, next_number)):
            if courtesy and (destination not in starts or destination > len(score.measures)):
                continue
            state = active_state(score, staff_id, destination)
            prior = previous_state(score, state)
            if (state.measure_index != destination or state.onset or prior is None
                    or not cancellation_steps(prior.key_fifths, state.key_fifths)):
                continue
            prefix = state.state_id + ("_courtesy_cancellation" if courtesy else "_cancellation")
            nodes = []
            for identity in (prefix, prefix + "_restore"):
                # A zero-key restore is a required hidden semantic carrier.
                # Its visibility and absence of ink are checked below.
                matches = [n for n in index.by_source_id.get(identity, ())
                    if not index.in_defs[n] and n.get("class") == "keySig" and index.ancestor(n, "staff") is staff
                    and index.ancestor(n, "layer") is not None]
                if len(matches) != 1:
                    raise ValueError("STATE_DISPLAY_PAIRED_NATIVE_CARRIER")
                nodes.append(matches[0])
            natural, restore = nodes
            cancel_shapes = list(index.descendant_shapes(natural))
            destination_shapes = list(index.descendant_shapes(restore))
            steps = cancellation_steps(prior.key_fifths, state.key_fifths)
            if ([codepoint(s.element) for s in cancel_shapes] != ["E261"] * len(steps)
                    or [source_id(index.ancestor(s.element, "keyAccid")) for s in cancel_shapes]
                    != [prefix + "_" + step for step in steps]):
                raise ValueError("STATE_DISPLAY_PAIRED_CANCELLATION_SOURCE")
            expected = ["E262" if state.key_fifths > 0 else "E260"] * abs(state.key_fifths)
            if [codepoint(s.element) for s in destination_shapes] != expected:
                raise ValueError("STATE_DISPLAY_PAIRED_DESTINATION_GLYPHS")
            _state_symbol(restore, "keySig", state, expected)
            if index.hidden[natural] or (bool(destination_shapes) == index.hidden[restore]):
                raise ValueError("STATE_DISPLAY_PAIRED_VISIBILITY")
            glyphs = cancel_shapes + destination_shapes
            reason = "COURTESY_CHANGE" if courtesy else "CHANGE"
            _key_register(index, staff, state, prior, reason, glyphs)
            result.append({"staff": staff, "staff_id": staff_id, "measure": measure,
                "physical_measure_number": number, "state": state, "prior": prior,
                "cautionary": courtesy, "nodes": nodes, "glyphs": glyphs,
                "cancel_shapes": cancel_shapes, "destination_shapes": destination_shapes})
            owned.update(nodes)
    actual = {n for n in index.elements if n.get("class") == "keySig"
        and index.ancestor(n, "layer") is not None and any((source_id(n) or "").endswith(suffix)
            for suffix in ("_cancellation", "_cancellation_restore"))}
    if actual != owned:
        raise ValueError("STATE_DISPLAY_PAIRED_SOURCE_MEMBERSHIP")
    return result


def _grace_headers(index, score, engraving, pairs):
    """Initial key and meter, or a restated key preceding a grace group."""
    from score_data_generator.core.compact_satb import typed_display_staves
    anchors = {group.anchor_event_id for group in getattr(score, 'grace_groups', ())}
    if not anchors:
        return
    starts = {s['measure_numbers'][0] for s in engraving['systems']}
    targets = {(e.measure_index, e.display_staff_id) for e in score.events
               if e.event_id in anchors and e.measure_index in starts and not e.onset}
    paired = {row['staff'] for row in pairs if not row['cautionary']}
    staves = {str(s.number): s.staff_id for s in typed_display_staves(score)}
    for staff in index.elements:
        if staff.get('class') != 'staff' or staff in paired or index.hidden[staff]:
            continue
        number = index_of_measure(index, staff)
        staff_id = staves.get(staff.get('data-n'))
        if (number, staff_id) not in targets:
            continue
        state = active_state(score, staff_id, number)
        initial = number == state.measure_index == 1
        if (state.measure_index >= number and not initial) or not state.key_fifths:
            continue
        header = []
        for node in staff:
            if node.get('class') == 'layer':
                break
            if not index.hidden[node]:
                header.append(node)
        keys = [node for node in header if node.get('class') == 'keySig']
        if (len(keys) != 1 or not any(n.get('class') == 'clef' for n in header)
                or sum(n.get('class') == 'meterSig' for n in header) != int(initial)):
            continue
        yield dict(staff=staff, staff_id=staff_id, physical_measure_number=number,
                   state=state, cautionary=False, header_key=keys[0], initial_meter=initial)


def _layout(index, score, engraving):
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.visual.state import _staff_metrics, _first_event_shapes
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    rows = []
    pairs = paired_key_groups(index, score, engraving)
    for pair in [*pairs, *_grace_headers(index, score, engraving, pairs)]:
        staff, state = pair["staff"], pair["state"]
        space, boundary, _ = _staff_metrics(index, staff)
        gap = space * .5
        header = pair.get('header_key')
        blocks = ([(header, list(index.descendant_shapes(header)))] if header is not None
                  else [(pair["nodes"][0], pair["cancel_shapes"])])
        if pair.get("destination_shapes"):
            blocks.append((pair["nodes"][1], pair["destination_shapes"]))
        after_layer, meters, clefs = False, [], []
        for node in staff:
            if node.get("class") == "layer":
                after_layer = True
            if index.hidden[node] or after_layer != pair["cautionary"]:
                continue
            if node.get("class") == "meterSig":
                meters.append(node)
            if node.get("class") == "clef":
                clefs.append(node)
        required_meter = (pair.get('initial_meter', False) if header is not None
                          else "meter" in changed_axes(pair["prior"], state))
        if len(meters) != int(required_meter):
            raise ValueError("STATE_DISPLAY_PAIRED_METER_MEMBERSHIP")
        if meters:
            blocks.append((meters[0], list(index.descendant_shapes(meters[0]))))
        event_box = envelope_for_shapes(index, _first_event_shapes(index, score, staff,
            pair["staff_id"], pair["physical_measure_number"], last=pair["cautionary"], all_ink=True,engraving=engraving))["bbox_xyxy"]
        line_shapes = [index.shape_by_element[n] for n in staff if n in index.shape_by_element]
        left_edge = min(frame.apply(*point)[0] for s in line_shapes for point in s.points)
        clef_boxes = [envelope_for_shapes(index, index.descendant_shapes(n))["bbox_xyxy"] for n in clefs]
        # A simultaneous courtesy clef precedes its explicit key pair. Native
        # places the automatic clef after the layer; reserving it as a fixed
        # rightmost obstacle would leave no legal key corridor. Move those
        # existing glyphs together only in the explicit navigation context.
        from score_data_generator.core.navigation_plan import selected as visit_navigation
        joint_clef = (pair['cautionary'] and visit_navigation(getattr(score, 'navigation', None))
            and 'clef' in changed_axes(pair['prior'], state))
        if joint_clef:
            if len(clefs) != 1:
                raise ValueError('STATE_DISPLAY_COURTESY_CLEF_CARDINALITY')
            blocks.insert(0, (clefs[0], list(index.descendant_shapes(clefs[0]))))
            clef_boxes = []
        if pair["cautionary"]:
            left = max([event_box[2]] + [b[2] for b in clef_boxes]) + gap
            right = boundary - gap
        else:
            left = max([left_edge] + [b[2] for b in clef_boxes]) + gap
            right = min(event_box[0], boundary) - gap
        boxes = [envelope_for_shapes(index, shapes)["bbox_xyxy"] for _, shapes in blocks]
        try:
            positions = bounded_positions(boxes, space, left, right)
        except ValueError as exc:
            # A grace group at a system entrance may take a fraction of a
            # space from the key. Only then borrow available space to the
            # left of the restated clef. Keep the full gap at BOTH edges,
            # including the opening barline, and leave the grace fixed.
            if (str(exc) != 'STATE_DISPLAY_LOCAL_CAPACITY' or header is None
                    or len(clefs) != 1 or pair['cautionary']):
                raise
            left = left_edge + gap
            boxes = [*clef_boxes, *boxes]
            positions = bounded_positions(boxes, space, left, right)
            blocks.insert(0, (clefs[0], list(index.descendant_shapes(clefs[0]))))
            joint_clef = True
        for (node, shapes), box, x in zip(blocks, boxes, positions):
            matrix = frame @ index.matrices[node]
            if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.a <= 0:
                raise ValueError("STATE_DISPLAY_LAYOUT_HORIZONTAL_AXIS")
            shift = x - box[0]
            if header is not None and abs(shift) <= 1e-8:
                continue
            original = node.get("transform")
            final = original if abs(shift) <= 1e-8 else ((original + " " if original else "")
                + f"translate({shift / matrix.a:.12g},0)")
            rows.append({"state_id": state.state_id, "source_carrier_id": source_id(node),
                "display_staff_id": pair["staff_id"], "physical_measure_number": pair["physical_measure_number"],
                "notation_measure_number": state.measure_index, "cautionary": pair["cautionary"],
                "original_transform": original, "final_transform": final,
                "source_shape_numbers": [s.shape_number for s in shapes],
                "original_bbox_clean_px": box, "final_bbox_clean_px": [x, box[1], box[2] + shift, box[3]],
                "local_staff_space_px": space, "corridor_clean_px": [left, right],
                "shift_x_px": shift, "node": node,
                **({'clef_context': True} if joint_clef else {})})
    from .inline_state_layout import inline_movements
    rows.extend(inline_movements(index, score, engraving))
    return rows


def _index(payload, raster_size):
    from score_data_generator.geometry.affine import numbers
    from .svg_index import SvgIndex
    root = ET.fromstring(payload)
    size = raster_size or tuple(round(v) for v in numbers(root.get("viewBox", ""))[2:])
    return SvgIndex(payload, size)


def validate_state_display_spacing(index, score, engraving):
    """Verify the actual final receipt by reconstructing its pre-layout tree."""
    text = index.root.get(RECEIPT)
    if text is None:
        raise ValueError("STATE_DISPLAY_LAYOUT_RECEIPT_REQUIRED")
    receipt = json.loads(text)
    if (receipt.get("policy_id") != POLICY or receipt.get("layout_algorithm") != _algorithm(receipt.get('blocks', []))
            or receipt.get("semantic_sha256") != score.semantic_sha256
            or receipt.get("engraving_sha256") != canonical_sha256(engraving)
            or type(receipt.get("input_svg_sha256")) is not str
            or len(receipt["input_svg_sha256"]) != 64):
        raise ValueError("STATE_DISPLAY_LAYOUT_RECEIPT_BINDING")
    restored = _index(ET.tostring(index.root, encoding="utf-8"), index.raster_size)
    restored.root.attrib.pop(RECEIPT)
    for row in receipt["blocks"]:
        nodes = [n for n in restored.source_instances(row["source_carrier_id"])
            if index_of_measure(restored, n) == row["physical_measure_number"]
            and n.get("transform") == row["final_transform"]]
        if len(nodes) != 1:
            raise ValueError("STATE_DISPLAY_LAYOUT_RECEIPT_CARRIER")
        if row["original_transform"] is None:
            nodes[0].attrib.pop("transform", None)
        else:
            nodes[0].set("transform", row["original_transform"])
    if _digest(restored.root) != receipt["input_tree_sha256"]:
        raise ValueError("STATE_DISPLAY_LAYOUT_REPLAY_INPUT")
    restored = _index(ET.tostring(restored.root, encoding="utf-8"), index.raster_size)
    expected = [{k: v for k, v in row.items() if k != "node"} for row in _layout(restored, score, engraving)]
    if receipt["blocks"] != expected:
        raise ValueError("STATE_DISPLAY_LAYOUT_REPLAY_MOVEMENT")
    return receipt


def index_of_measure(index, node):
    measure = index.ancestor(node, "measure")
    return int(measure.get("data-n", "0")) if measure is not None else None


def same_namespace_replay(replayed, stored, score, engraving, raster_size):
    """Replay both known pre-layout SVG spellings, including their exact hash.

    A cold SVG dependency can register ``svg:`` before the first layout pass.
    The receipt binds those input bytes even when the final XML uses the default
    namespace. Never ignore the receipt hash: rebuild each spelling from the
    freshly replayed raw and compare the entire newly finalized result.
    """
    import re
    from .general_finalize import same_svg_namespace_serialization
    if not selected(engraving):
        return False
    from score_data_generator.notation.adaptive_staff_gap import selected as adaptive_selected
    if adaptive_selected(engraving):
        # This receipt precedes adaptive movement and cannot invert its final
        # tree. The caller must replay the entire raw finalization instead;
        # returning False here grants no raw/final equivalence.
        return False
    index = _index(replayed, raster_size)
    late_numbers = any(n.get('data-omr-ensemble-measure-number') is not None for n in index.elements)
    if late_numbers:
        from .ensemble_surfaces import measure_number_input, _measure_numbers
        # The final-frame number/bracket correction follows state spacing.
        # Verify and invert that exact receipt before replaying its predecessor.
        index = measure_number_input(index, score.as_mapping(), engraving)
    receipt = validate_state_display_spacing(index, score, engraving)
    index.root.attrib.pop(RECEIPT)
    for row in receipt['blocks']:
        nodes = [n for n in index.source_instances(row['source_carrier_id'])
            if index_of_measure(index, n) == row['physical_measure_number']
            and n.get('transform') == row['final_transform']]
        if len(nodes) != 1:
            return False
        if row['original_transform'] is None:
            nodes[0].attrib.pop('transform', None)
        else:
            nodes[0].set('transform', row['original_transform'])
    payload = ET.tostring(index.root, encoding='utf-8', xml_declaration=True)
    uri = b'http://www.w3.org/2000/svg'
    if b'<svg:svg xmlns:svg="' + uri + b'"' in payload:
        alternate = payload.replace(b'xmlns:svg="' + uri + b'"', b'xmlns="' + uri + b'"', 1)
        alternate = re.sub(rb'(<\/?)svg:', rb'\1', alternate)
    else:
        alternate = payload.replace(b'xmlns="' + uri + b'"', b'xmlns:svg="' + uri + b'"', 1)
        alternate = re.sub(rb'(<\/?)([A-Za-z_])', rb'\1svg:\2', alternate)
    # The strict shared comparator rejects foreign namespaces, declarations,
    # nested aliasing and every non-prefix byte change before either replay.
    if not same_svg_namespace_serialization(payload, alternate):
        return False
    # The ensemble surface stage uses ElementTree's equivalent ``utf8``
    # declaration. Reconstruct that exact spelling as well; the bound input
    # hash and the entire final output must still match a recomputed candidate.
    candidates = (payload, alternate, *(
        p.replace(b"encoding='utf-8'", b"encoding='utf8'", 1) for p in (payload, alternate)))
    if receipt['input_svg_sha256'] not in {sha256(p).hexdigest() for p in candidates}:
        return False
    for payload in candidates:
        result = finalize_state_display_spacing(payload, score, engraving, raster_size)
        if late_numbers:
            result = _measure_numbers(result, score.as_mapping(), engraving, raster_size)
        def comparison_bytes(value):
            # This selected late stage serializes with ElementTree's ``utf8``
            # alias. Preserve every body byte and let the strict shared gate
            # check namespace ownership, including declarations and attributes.
            alias = b"<?xml version='1.0' encoding='utf8'?>\n"
            if late_numbers and value.startswith(alias):
                return b"<?xml version='1.0' encoding='utf-8'?>\n" + value[len(alias):]
            return value
        if result == stored or same_svg_namespace_serialization(comparison_bytes(result), comparison_bytes(stored)):
            return True
    return False


def finalize_state_display_spacing(payload, score, engraving, raster_size=None):
    if not selected(engraving):
        return payload
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        validate_state_display_spacing(index, score, engraving)
        return payload  # Validated exact no-op; never accumulate translations.
    digest = _digest(index.root)
    rows = _layout(index, score, engraving)
    for row in rows:
        if row["final_transform"] is not None:
            row["node"].set("transform", row["final_transform"])
    receipt = {"policy_id": POLICY, "layout_algorithm": _algorithm(rows),
        "input_svg_sha256": sha256(payload).hexdigest(), "input_tree_sha256": digest,
        "semantic_sha256": score.semantic_sha256, "engraving_sha256": canonical_sha256(engraving),
        "blocks": [{k: v for k, v in row.items() if k != "node"} for row in rows]}
    index.root.set(RECEIPT, canonical_json_bytes(receipt).decode())
    return ET.tostring(index.root, encoding="utf-8", xml_declaration=True)
