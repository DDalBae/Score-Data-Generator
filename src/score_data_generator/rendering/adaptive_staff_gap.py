"""Selected, system-local staff pair spacing over actual vector primitives.

The early pass only makes shared stem constraints feasible for the established
engraving finalizers. The late pass includes their actual annotations, chooses
the first passing half-space gap and repacks complete systems by content.
Neither pass invokes native rendering or changes the musical graph.
"""
import json
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.adaptive_staff_gap import select_gaps, inspect_candidate, pack_bundle, POLICY, MODEL
from score_data_generator.notation.adaptive_staff_gap import selected, validate_binding

RECEIPT = 'data-omr-adaptive-staff-gap'
EARLY = 'data-omr-adaptive-staff-gap-preparation'


def _context(payload, score, engraving, raster_size):
    from .page_centering import _index, _page
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    validate_binding(source, mapping)
    index = _index(payload, raster_size)
    page = _page(index, mapping, source=source)
    return source, mapping, index, page


def _initial_reservation(index, source, mapping, page):
    record = json.loads(index.root.get(EARLY, 'null'))
    if (not isinstance(record, dict) or record.get('policy_id') != POLICY
            or record.get('page_id') != f"{source['score_id']}_p{page:03d}"
            or record.get('source_sha256') != canonical_sha256(source)
            or record.get('engraving_sha256') != canonical_sha256(mapping)
            or not isinstance(record.get('decision'), dict)
            or record['decision'].get('scope') != 'PRELIMINARY_SHARED_STEM_RESERVATION'):
        raise ValueError('ADAPTIVE_STAFF_GAP_PREPARATION_BINDING')
    return record


def pending_system_pack(index, source, mapping):
    """Only between a bound expanding pass and the final content-height check."""
    if not selected(mapping) or index.root.get(RECEIPT) is not None or index.root.get(EARLY) is None:
        return False
    from .page_centering import _page
    validate_binding(source, mapping)
    _initial_reservation(index, source, mapping, _page(index, mapping, source=source))
    return True


def prepare(payload, score, engraving, raster_size=None):
    if not selected(engraving):
        return payload
    from score_data_generator.visual.staff_gap_inventory import extract
    from .staff_gap_remap import remap
    source, mapping, index, page = _context(payload, score, engraving, raster_size)
    if index.root.get(RECEIPT) is not None or index.root.get(EARLY) is not None:
        raise ValueError('ADAPTIVE_STAFF_GAP_REQUIRES_PRISTINE_STAGE')
    baseline = extract(index, source, mapping, page)
    decision = select_gaps(baseline, preliminary=True, allow_contraction=False)
    result, applied = remap(payload, source, mapping, page, decision['gaps'],
        decision['beam_shifts_px'], index.raster_size)
    root = ET.fromstring(result)
    root.set(EARLY, json.dumps({'policy_id': POLICY, 'source_sha256': canonical_sha256(source),
        'engraving_sha256': canonical_sha256(mapping), 'page_id': baseline['page_id'],
        'pristine_input_sha256': index.payload_sha256, 'decision': decision,
        'remap': {key: applied[key] for key in ('input_svg_sha256', 'output_svg_sha256',
            'input_inventory_sha256', 'output_inventory_sha256', 'gaps_by_system', 'beam_shifts_by_group')},
        'changed_primitive_count': len(applied['changes']),
        'changes_sha256': canonical_sha256(applied['changes'])}, sort_keys=True, separators=(',', ':')))
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def _pack_systems(index, bundle, mapping):
    """Keep s and each solved g; choose content-minimal h without page fill."""
    from score_data_generator.geometry.frames import PageFrames
    from .piano_hand import _box, _visible
    width, height = index.raster_size
    page = mapping['page_layout']
    margin = page['margin_mm'] * width / 210
    nodes = {n.get('data-id'): n for n in index.elements
        if n.get('class') == 'system' and _visible(index, n)}
    boxes = {s['system_id']: _box(index, nodes[s['native_system_id']]) for s in bundle['systems']}
    block_height = sum(b[3] - b[1] for b in boxes.values()) + sum(
        page['system_gap_spaces'][0] * s['s'] for s in bundle['systems'][1:])
    leading = (height - block_height) / 2
    if leading < margin - 1e-7:
        from .layout_capacity import PageCapacityRejected
        raise PageCapacityRejected()
    rows, previous = [], None
    for system in bundle['systems']:
        node = nodes[system['native_system_id']]
        bounds = boxes[system['system_id']]
        # The style floor is a gap between measured content envelopes. It is
        # not the distance between staff centers or the largest pair gap.
        minimum = page['system_gap_spaces'][0] * system['s']
        top = leading if previous is None else previous + minimum
        dy = top - bounds[1]
        if bounds[0] < -1e-7 or bounds[2] > width + 1e-7 or bounds[3] + dy > height - margin + 1e-7:
            from .layout_capacity import PageCapacityRejected
            raise PageCapacityRejected()
        matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
        if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.d <= 0:
            raise ValueError('ADAPTIVE_STAFF_GAP_SYSTEM_AXIS')
        before = node.get('transform')
        if abs(dy) > 1e-9:
            node.set('transform', (before + ' ' if before else '') + f'translate(0,{dy / matrix.d:.17g})')
        final = [bounds[0], bounds[1] + dy, bounds[2], bounds[3] + dy]
        rows.append({'system_id': system['system_id'], 'native_system_id': system['native_system_id'],
            'dy_px': dy, 'original_transform': before, 'final_transform': node.get('transform'),
            'before_bounds_px': bounds, 'after_bounds_px': final,
            'minimum_content_gap_px': minimum, 'content_gap_px': None if previous is None else final[1] - previous})
        previous = final[3]
    return rows


def finalize(payload, score, engraving, raster_size=None):
    if not selected(engraving):
        return payload
    from score_data_generator.visual.staff_gap_inventory import extract
    from .staff_gap_remap import remap
    from .page_centering import _index
    source, mapping, index, page = _context(payload, score, engraving, raster_size)
    if index.root.get(RECEIPT) is not None:
        # A final output is never treated as a new baseline: fail closed rather
        # than accumulating spacing or trusting a receipt from another run.
        raise ValueError('ADAPTIVE_STAFF_GAP_REQUIRES_PRISTINE_STAGE')
    early = _initial_reservation(index, source, mapping, page)
    baseline = extract(index, source, mapping, page)
    decision = select_gaps(baseline)
    result, applied = remap(payload, source, mapping, page, decision['gaps'],
        decision['beam_shifts_px'], index.raster_size)
    current = _index(result, index.raster_size)
    intermediate = extract(current, source, mapping, page)
    shifts = _pack_systems(current, intermediate, mapping)
    packed = _index(ET.tostring(current.root, encoding='utf-8', xml_declaration=True), index.raster_size)
    final = extract(packed, source, mapping, page)
    checked = inspect_candidate(final, {r['system_id']: r['gap_spaces'] for r in final['systems']})
    if checked['status'] != 'PASSED':
        raise ValueError('ADAPTIVE_STAFF_GAP_FINAL_ACTUAL_CLEARANCE:' + str(checked['violations'][0]))
    # The literal baseline already contains every before attribute, owner and
    # vector definition. Derived pieces are reproduced exactly by the reader.
    applied['changes'] = [{'id': row['id'],
        'original_primitive_sha256': row['original_vector_evidence']['primitive_sha256'],
        'final_attributes': row['final_attributes'], 'final_primitive_sha256': row['final_primitive_sha256']}
        for row in applied['changes']]
    receipt = {'policy_id': POLICY, 'model': MODEL, 'page_id': baseline['page_id'],
        'source_sha256': canonical_sha256(source), 'engraving_sha256': canonical_sha256(mapping),
        'pristine_input_sha256': early['pristine_input_sha256'], 'baseline': pack_bundle(baseline),
        'decision': decision, 'primitive_remap': applied, 'system_shifts': shifts,
        'scope': 'COMPLETE_BOUND_SOURCE_OWNED_AFFINE_MODEL',
        'global_exact_visible_ink': 'NOT_COMPUTED', 'continuous_global_optimum': 'NOT_COMPUTED'}
    packed.root.set(RECEIPT, json.dumps(receipt, sort_keys=True, separators=(',', ':')))
    return ET.tostring(packed.root, encoding='utf-8', xml_declaration=True)
