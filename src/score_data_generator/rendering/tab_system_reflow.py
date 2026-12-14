"""Rigid final TAB system stacking after every selected carrier exists.

Earlier stage receipts keep their original frame. Their exact input is
reconstructed and checked before reuse; actual final primitives remain the
authority for staff, text, relations and child coordinates.
"""
from copy import deepcopy
import json
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.notation.tab_presentation import (
    FINAL_COMPACT_POLICY, TabPresentation, validate_generic_context)
from score_data_generator.visual.geometry import geometry_for_shape
from score_data_generator.visual.tempo_curve import primitive_sha256
from .page_centering import _index
from .compact_text_lanes import _systems, _capacity, _translate, _transform

RECEIPT = 'data-omr-tab-final-system-reflow'


def selected(engraving):
    value = engraving.get('page_layout', {}).get('tab_presentation')
    return value is not None and TabPresentation.from_mapping(value).policy_id == FINAL_COMPACT_POLICY


def _require(condition, reason):
    if not condition:
        raise ValueError('TAB_FINAL_REFLOW_' + reason)


def _mapping(value):
    return value.as_mapping() if hasattr(value, 'as_mapping') else value


def _carriers(index, source, engraving):
    systems = _systems(index, engraving, source=source)
    by_id = {n.get('data-id'): n for n in systems}
    _require(len(by_id) == len(systems) and None not in by_id, 'SYSTEM_IDENTITY')
    external = []
    for node in index.elements:
        owner = node.get('data-system-id')
        if owner is None or index.ancestor(node, 'system') is not None:
            continue
        # Actual root-level tempo fragments are source-owned. Do not guess a
        # system for arbitrary page decorations or nested external groups.
        _require(node.get('class') == 'omr-tempo-curve-fragment'
            and owner in by_id and index.parents.get(node) is index.root,
            'EXTERNAL_CARRIER_OWNER')
        external.append((node, owner))
    return systems, external


def _proposal(index, source, engraving):
    validate_generic_context(source, engraving)
    _require((source.get('tablature') or {}).get('view_kind') == 'tablature', 'TAB_VIEW')
    _require(index.root.get('data-omr-tab-presentation') == FINAL_COMPACT_POLICY, 'PREPARATION')
    systems, external = _carriers(index, source, engraving)
    boxes = {n.get('data-id'): [] for n in systems}
    owned_shapes = set()
    for node, owner in [(n, n.get('data-id')) for n in systems] + external:
        for shape in index.descendant_shapes(node):
            if not shape.visible:
                continue
            box = geometry_for_shape(index, shape).get('bbox_xyxy')
            _require(box is not None and shape.shape_number not in owned_shapes, 'ACTUAL_GEOMETRY')
            owned_shapes.add(shape.shape_number)
            boxes[owner].append(box)
    _require(all(boxes.values()), 'EMPTY_SYSTEM')
    bounds = {key: [min(b[0] for b in rows), min(b[1] for b in rows),
        max(b[2] for b in rows), max(b[3] for b in rows)] for key, rows in boxes.items()}
    unit = 18 * index.raster_size[0] / engraving['page_width']
    rows = [dict(harmonies=[], dy_px=0., staff_space_px=unit) for _ in systems]
    shifts = _capacity(index, systems, rows, [], engraving, source=source,
        preserve_actual_input=True, final_system_bounds=bounds)
    amounts = {r['native_system_id']: r['dy_px'] for r in shifts}
    external_rows = [dict(node_number=index.node_numbers[n], native_system_id=owner,
        **_translate(index, n, 0., amounts[owner])) for n, owner in external]
    # Page-level ink stays fixed and may not be displaced into a system.
    static = [geometry_for_shape(index, s).get('bbox_xyxy') for s in index.shapes
        if s.visible and s.shape_number not in owned_shapes]
    _require(all(b is not None for b in static), 'STATIC_GEOMETRY')
    for owner, box in bounds.items():
        dy = amounts[owner]
        moved = [box[0], box[1]+dy, box[2], box[3]+dy]
        _require(not any(min(moved[2], b[2]) > max(moved[0], b[0])
            and min(moved[3], b[3]) > max(moved[1], b[1]) for b in static), 'STATIC_OBSTACLE')
    return dict(policy_id=FINAL_COMPACT_POLICY, frame='CLEAN_PX',
        source_sha256=canonical_sha256(source), engraving_sha256=canonical_sha256(engraving),
        raster_size=list(index.raster_size), input_tree_sha256=primitive_sha256(index.root),
        complete_system_bounds=bounds, systems=shifts, external=external_rows)


def restore_input_index(final_index, source, engraving):
    source, engraving = _mapping(source), _mapping(engraving)
    raw = final_index.root.get(RECEIPT)
    if not selected(engraving):
        _require(raw is None, 'UNREQUESTED_RECEIPT')
        return final_index
    _require(raw is not None, 'MISSING_RECEIPT')
    try:
        receipt = json.loads(raw)
        restored = _index(ET.tostring(final_index.root), final_index.raster_size)
        restored.root.attrib.pop(RECEIPT)
        systems, external = _carriers(restored, source, engraving)
        _require(len(systems) == len(receipt['systems'])
            and len(external) == len(receipt['external']), 'CARRIER_COUNT')
        carriers = [(node, row) for node, row in zip(systems, receipt['systems'], strict=True)]
        for (node, owner), row in zip(external, receipt['external'], strict=True):
            _require(restored.node_numbers[node] == row['node_number']
                and owner == row['native_system_id'], 'EXTERNAL_MEMBERSHIP')
            carriers.append((node, row))
        for node, row in carriers:
            _require(node.get('data-system-id', node.get('data-id')) == row['native_system_id'], 'SYSTEM_MEMBERSHIP')
            expected = _transform(row) if row['dy_px'] else row['original_transform']
            _require(node.get('transform') == expected, 'FINAL_TRANSFORM')
            if row['original_transform'] is None:
                node.attrib.pop('transform', None)
            else:
                node.set('transform', row['original_transform'])
        _require(primitive_sha256(restored.root) == receipt['input_tree_sha256'], 'INPUT_TREE_BINDING')
        restored = _index(ET.tostring(restored.root), final_index.raster_size)
        _require(canonical_sha256(_proposal(restored, source, engraving)) == canonical_sha256(receipt), 'RECOMPUTATION')
        return restored
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise ValueError('TAB_FINAL_REFLOW_INVALID_RECEIPT') from error


def finalize(payload, score, engraving, raster_size=None):
    source, engraving = _mapping(score), _mapping(engraving)
    if not selected(engraving):
        return payload
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        restore_input_index(index, source, engraving)
        return payload
    receipt = _proposal(index, source, engraving)
    systems, external = _carriers(index, source, engraving)
    carriers = [(n, r) for n, r in zip(systems, receipt['systems'], strict=True)]
    carriers.extend((n, r) for (n, _), r in zip(external, receipt['external'], strict=True))
    for node, row in carriers:
        if row['dy_px']:
            node.set('transform', _transform(row))
    index.root.set(RECEIPT, json.dumps(receipt, sort_keys=True, separators=(',', ':')))
    result = ET.tostring(index.root, encoding='utf-8', xml_declaration=True)
    restore_input_index(_index(result, index.raster_size), source, engraving)
    return result


def technique_receipts(index):
    """Rebase exported CLEAN_PX observations, leaving prior SVG receipts intact."""
    outer = json.loads(index.root.get(RECEIPT, 'null'))
    amounts = {} if outer is None else {r['native_system_id']: r['dy_px'] for r in outer['systems']}
    result = []
    for node in index.elements:
        raw = node.get('data-omr-technique-text-layout')
        if raw is None:
            continue
        row = json.loads(raw)
        if outer is not None:
            system = index.ancestor(node, 'system')
            _require(system is not None and system.get('data-id') in amounts, 'TECHNIQUE_OWNER')
            dy = amounts[system.get('data-id')]
            for key in ('original_bbox_clean_px', 'final_bbox_clean_px'):
                box = row[key]
                row[key] = [box[0], box[1]+dy, box[2], box[3]+dy]
            row['own_edge_clean_px'] += dy
        result.append(row)
    return result
