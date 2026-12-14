"""Recover the exact input of late staff spacing for earlier stage checks.

The final SVG stays authoritative for final geometry. This inverse only gives
earlier receipt validators their own byte-bound input after checking every
recorded final edit. It cannot authorize altered ink or skip a prior guard.
"""
from copy import deepcopy
from hashlib import sha256
import json
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.notation.adaptive_staff_gap import POLICY, selected, validate_binding

RECEIPT = 'data-omr-adaptive-staff-gap'
_SVG = 'http://www.w3.org/2000/svg'
_XLINK = 'http://www.w3.org/1999/xlink'


def _require(value, code):
    if not value:
        raise ValueError('STAFF_GAP_REPLAY_' + code)


def _unique(rows, key, code):
    _require(type(rows) is list and all(type(row) is dict and key in row for row in rows), code)
    result = {row[key]: row for row in rows}
    _require(len(result) == len(rows), code)
    return result


def _original_element(record):
    literal = record['element']
    node = ET.Element(literal['tag'], literal['attributes'])
    node.text, node.tail = literal['text'], literal['tail']
    return node


def _restore_attributes(node, original):
    # Receipt JSON sorts dictionaries. Current XML attribute order, however,
    # still has every original key in its original position: remap only sets
    # values or appends attributes. Preserve that order for exact byte replay.
    _require(set(original) <= set(node.attrib), 'ORIGINAL_ATTRIBUTE_REMOVED')
    for key in tuple(node.attrib):
        if key not in original:
            del node.attrib[key]
        else:
            node.set(key, original[key])


def restore_input_index(final_index, source, engraving):
    """Return an exact late-baseline ``SvgIndex`` without mutating final_index.

    Omitted S policy returns the same object. Selected S requires its complete
    outer receipt. All changed and unchanged baseline leaves are checked, then
    recorded system transforms are undone. Recovery succeeds only if one of
    the two known SVG namespace spellings hashes to the actual baseline bytes.
    """
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    engraving = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    from .tab_system_reflow import restore_input_index as restore_tab_input
    final_index = restore_tab_input(final_index, source, engraving)
    from .ensemble_surfaces import measure_number_input
    final_index = measure_number_input(final_index, source, engraving)
    raw = final_index.root.get(RECEIPT)
    if not selected(engraving):
        _require(raw is None, 'UNSELECTED_RECEIPT')
        return final_index
    validate_binding(source, engraving)
    _require(type(raw) is str, 'MISSING_RECEIPT')
    try:
        receipt = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError('STAFF_GAP_REPLAY_INVALID_RECEIPT_JSON') from exc
    _require(type(receipt) is dict and receipt.get('policy_id') == POLICY, 'POLICY')
    source_hash, engraving_hash = canonical_sha256(source), canonical_sha256(engraving)
    _require(receipt.get('source_sha256') == source_hash
        and receipt.get('engraving_sha256') == engraving_hash, 'SOURCE_BINDING')
    baseline, applied = receipt.get('baseline'), receipt.get('primitive_remap')
    _require(type(baseline) is dict and type(applied) is dict
        and baseline.get('policy_id') == applied.get('policy_id') == POLICY
        and baseline.get('frame') == applied.get('frame') == 'CLEAN_PX', 'BASELINE_POLICY')
    from score_data_generator.geometry.adaptive_staff_gap import decode_bundle
    baseline = decode_bundle(baseline)
    bindings = baseline.get('bindings', {})
    expected_hash = bindings.get('svg_sha256')
    _require(bindings.get('source_sha256') == source_hash
        and bindings.get('engraving_sha256') == engraving_hash
        and applied.get('source_sha256') == source_hash and applied.get('engraving_sha256') == engraving_hash
        and type(expected_hash) is str and len(expected_hash) == 64
        and applied.get('input_svg_sha256') == expected_hash, 'BASELINE_BINDING')
    page_id = receipt.get('page_id')
    _require(type(applied.get('page_no')) is int and applied['page_no'] > 0
        and page_id == baseline.get('page_id') == f"{source['score_id']}_p{applied['page_no']:03d}", 'PAGE_BINDING')
    primitives = _unique(baseline.get('primitives'), 'id', 'BASELINE_PRIMITIVES')
    changes = _unique(applied.get('changes'), 'id', 'CHANGED_PRIMITIVES')
    _require(set(changes) <= set(primitives), 'UNKNOWN_CHANGED_PRIMITIVE')
    systems = _unique(baseline.get('systems'), 'system_id', 'BASELINE_SYSTEMS')
    shifts = _unique(receipt.get('system_shifts'), 'system_id', 'SYSTEM_SHIFTS')
    _require(bool(systems) and set(shifts) == set(systems), 'SYSTEM_MEMBERSHIP')

    from score_data_generator.visual.tempo_curve import primitive_sha256

    root = deepcopy(final_index.root)
    copies = {n: node for n, node in enumerate(root.iter(), 1)}
    shapes = {shape.shape_number: shape for shape in final_index.shapes}
    seen_nodes = set()
    system_literals = {}
    for identity, primitive in primitives.items():
        record = primitive['evidence']
        number, node_number = record['source_shape_number'], record['source_node_number']
        _require(type(number) is int and type(node_number) is int and number in shapes
            and node_number not in seen_nodes and node_number in copies, 'PRIMITIVE_NODE_MEMBERSHIP')
        seen_nodes.add(node_number)
        actual = shapes[number]
        node = actual.element
        _require(actual.node_number == node_number and record['element']['source_node_number'] == node_number
            and identity == f'{page_id}.visual_{number:05d}' and node.tag == record['element']['tag']
            and len(node) == 0, 'PRIMITIVE_LITERAL_IDENTITY')
        original = _original_element(record)
        _require(primitive_sha256(original) == record['primitive_sha256'], 'ORIGINAL_PRIMITIVE_DIGEST')
        change = changes.get(identity)
        if change is None:
            expected_attributes, expected_digest = record['element']['attributes'], record['primitive_sha256']
        else:
            _require(set(change) == {'id', 'original_primitive_sha256', 'final_attributes', 'final_primitive_sha256'}
                and change['original_primitive_sha256'] == record['primitive_sha256'], 'CHANGE_ORIGINAL_BINDING')
            expected_attributes, expected_digest = change['final_attributes'], change['final_primitive_sha256']
            _require(expected_attributes != record['element']['attributes'], 'SPURIOUS_CHANGE')
        _require(dict(node.attrib) == expected_attributes, 'FINAL_PRIMITIVE_ATTRIBUTES')
        _require(primitive_sha256(node) == expected_digest, 'FINAL_PRIMITIVE_DIGEST')
        if change is not None:
            _restore_attributes(copies[node_number], record['element']['attributes'])
        for literal in record['ancestor_chain']:
            attrs = literal['attributes']
            if 'system' not in set(attrs.get('class', '').split()) | set(attrs.get('data-class', '').split()):
                continue
            native_id = attrs.get('data-id', attrs.get('id'))
            previous = system_literals.setdefault(native_id, literal)
            _require(previous == literal, 'BASELINE_SYSTEM_LITERAL_CONFLICT')

    native_systems = [node for node in final_index.elements
        if 'system' in set(node.get('class', '').split()) | set(node.get('data-class', '').split())
        and not final_index.hidden[node] and not final_index.in_defs[node]]
    _require(len(native_systems) == len(systems), 'FINAL_SYSTEM_CARDINALITY')
    for identity, system in systems.items():
        shift = shifts[identity]
        native_id = system['native_system_id']
        _require(shift.get('native_system_id') == native_id and native_id in system_literals, 'SYSTEM_SOURCE_BINDING')
        literal = system_literals[native_id]
        nodes = [node for node in native_systems if node.get('data-id', node.get('id')) == native_id]
        _require(len(nodes) == 1 and final_index.node_numbers[nodes[0]] == literal['source_node_number'], 'FINAL_SYSTEM_IDENTITY')
        node = nodes[0]
        original_transform = shift.get('original_transform')
        _require(original_transform == literal['attributes'].get('transform'), 'SYSTEM_ORIGINAL_TRANSFORM')
        _require(node.get('transform') == shift.get('final_transform'), 'SYSTEM_FINAL_TRANSFORM')
        restored = copies[literal['source_node_number']]
        if original_transform is None:
            restored.attrib.pop('transform', None)
        else:
            _require('transform' in restored.attrib, 'SYSTEM_ORIGINAL_TRANSFORM_REMOVED')
            restored.set('transform', original_transform)
    del root.attrib[RECEIPT]

    namespaces = dict(ET._namespace_map)
    matched = None
    try:
        for prefix in ('', 'svg'):
            ET.register_namespace(prefix, _SVG)
            ET.register_namespace('xlink', _XLINK)
            payload = ET.tostring(root, encoding='utf-8', xml_declaration=True)
            if sha256(payload).hexdigest() == expected_hash:
                matched = payload
                break
    finally:
        ET._namespace_map.clear()
        ET._namespace_map.update(namespaces)
    _require(matched is not None, 'BASELINE_SVG_SHA256_MISMATCH')
    from .svg_index import SvgIndex

    return SvgIndex(matched, final_index.raster_size)
