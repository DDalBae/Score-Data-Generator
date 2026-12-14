"""Source-owned tempo transition ink observed from final SVG primitives."""
import json
import math
from dataclasses import asdict
from fractions import Fraction
from score_data_generator.contracts import canonical_sha256

from .geometry import envelope_for_shapes, geometry_for_shape


def primitive_sha256(element):
    """Bind exact expanded XML names/content, independent of global prefixes.

    Only the newly selected curve uses this digest. Historical primitive hash
    wires keep their existing byte-serialization meaning.
    """
    def value(node):
        return {'tag':node.tag,'attributes':dict(node.attrib),
            'text':node.text,'tail':node.tail,'children':[value(child) for child in node]}
    return canonical_sha256({'policy_id':'expanded-name-svg-primitive-v1','primitive':value(element)})


def native_time_anchor(index, node, score, control):
    """Actual native timestamp carrier, retained before its text was outlined."""
    from score_data_generator.core.notation import active_state
    from score_data_generator.core.wire import json_value
    from score_data_generator.geometry.frames import PageFrames
    raw = [node.get('data-omr-native-time-x'), node.get('data-omr-native-time-y')]
    if any(v is None for v in raw):
        raise ValueError('TEMPO_CURVE_NATIVE_TIME_ANCHOR_MISSING')
    xy = [float(v) for v in raw]
    if any(not math.isfinite(v) for v in xy):
        raise ValueError('TEMPO_CURVE_NATIVE_TIME_ANCHOR_NONFINITE')
    state = active_state(score, control.anchor.staff_id, control.anchor.measure_index, control.anchor.onset)
    expected = control.anchor.onset * state.meter_unit + 1
    actual = node.get('data-tstamp')
    if actual is None or abs(Fraction(actual) - expected) > Fraction(1, 10**9):
        raise ValueError('TEMPO_CURVE_NATIVE_EXACT_TIMESTAMP')
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
    x, y = matrix.apply(*xy)
    return {'geometry': {'kind': 'point', 'frame': 'CLEAN_PX', 'points': [[x, y]],
            'bbox_xyxy': [x, y, x, y]},
        'native_tstamp': actual, 'source_control_id': control.control_id,
        'source_anchor': json_value(asdict(control.anchor)),
        'expected_tstamp_exact': {'numerator': expected.numerator, 'denominator': expected.denominator},
        'timestamp_tolerance': {'numerator': 1, 'denominator': 10**9},
        'anchor_source': 'ACTUAL_NATIVE_TIMESTAMP_CARRIER'}


def tempo_curve_fragments(index, score, engraving, page_no, text_regions):
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    engraving = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    policy = source.get('tempo_timeline', {})
    nodes = [n for n in index.elements if 'omr-tempo-curve-fragment' in n.get('class', '').split()]
    if policy.get('policy_id') not in {'anchored-tempo-curve-v1','anchored-tempo-curve-v2'}:
        if nodes:
            raise ValueError('TEMPO_CURVE_INK_WITHOUT_SELECTION')
        return None
    page_id = f"{source['score_id']}_p{page_no:03d}"
    systems = [n for n in index.elements if n.get('class') == 'system' and not index.hidden[n]]
    planned = [s for s in engraving['systems'] if s['page_number'] == page_no]
    if len(systems) != len(planned):
        raise ValueError('TEMPO_CURVE_ACTUAL_SYSTEM_CARDINALITY')
    system_ids = {n.get('data-id'): (i, s) for i, (n, s) in enumerate(zip(systems, planned), 1)}
    declared = {r['transition_id']: r for r in policy['ramps']}
    rows = {key: {**row, 'law': row.get('law',policy.get('law')), 'fragments': [], 'source_alignment': 'PASSED'}
        for key, row in declared.items()}
    seen = set()
    for node in nodes:
        identity = node.get('data-transition-id')
        native_system = node.get('data-system-id')
        if (identity not in declared or native_system not in system_ids or index.hidden[node]
                or node.get('data-page-number') != str(page_no)):
            raise ValueError('TEMPO_CURVE_ACTUAL_FRAGMENT_OWNER')
        ordinal, layout = system_ids[native_system]
        key = identity, layout['system_id']
        if key in seen:
            raise ValueError('TEMPO_CURVE_DUPLICATE_SYSTEM_FRAGMENT')
        seen.add(key)
        row = declared[identity]
        if (node.get('data-start-control-id') != row['start_control_id']
                or node.get('data-end-control-id') != row['end_control_id']
                or node.get('data-begins') not in {'true', 'false'}
                or node.get('data-ends') not in {'true', 'false'}):
            raise ValueError('TEMPO_CURVE_ACTUAL_ENDPOINT_IDS')
        begins, ends = node.get('data-begins') == 'true', node.get('data-ends') == 'true'
        shapes = [s for s in index.descendant_shapes(node) if s.visible]
        content = node.get('data-content')
        if content not in {'text_and_extender', 'text_only'} or bool(shapes) != (content == 'text_and_extender'):
            raise ValueError('TEMPO_CURVE_ACTUAL_EXTENDER_SELECTION')
        if any('omr-tempo-curve-extender' not in s.element.get('class', '').split()
               or s.element.tag.rsplit('}', 1)[-1] != 'line' for s in shapes):
            raise ValueError('TEMPO_CURVE_ACTUAL_PRIMITIVE_KIND')
        labels = [r for r in text_regions if r.get('source_svg_id') == identity
            and r.get('system_id') == f'{page_id}.system_{ordinal:03d}']
        if bool(labels) != begins or begins and ' '.join(r['text'] for r in labels) != row['marking']:
            raise ValueError('TEMPO_CURVE_ACTUAL_LABEL_CARDINALITY_OR_TEXT')
        if any(r['system_id'] != f'{page_id}.system_{ordinal:03d}' for r in labels):
            raise ValueError('TEMPO_CURVE_LABEL_SYSTEM_OWNER')
        for region in labels:
            region.update(owner_kind='tempo_transition', tempo_transition_id=identity,
                source_alignment='PASSED')
        fragment = {'fragment_id': f'{page_id}.system_{ordinal:03d}.{identity}.tempo_curve',
            'transition_id': identity, 'source_svg_id': node.get('data-id'),
            'page_id': page_id, 'page_no': page_no, 'system_id': f'{page_id}.system_{ordinal:03d}',
            'engraving_system_id': layout['system_id'], 'native_system_id': native_system,
            'native_system_number': ordinal, 'measure_numbers': layout['measure_numbers'],
            'fragment_index': int(node.get('data-fragment-index', '0')),
            'endpoint_only': node.get('data-endpoint-only') == 'true',
            'semantic_start_present': begins, 'semantic_end_present': ends,
            'source_start': json.loads(node.get('data-source-start', 'null')),
            'source_end': json.loads(node.get('data-source-end', 'null')),
            'start_anchor_kind': node.get('data-start-anchor-kind'),
            'end_anchor_kind': node.get('data-end-anchor-kind'),
            'start_anchor_id': node.get('data-start-anchor-id'),
            'end_anchor_id': node.get('data-end-anchor-id'), 'content': content,
            'geometry': envelope_for_shapes(index, shapes) if shapes else {
                'kind': 'NOT_COMPUTED', 'frame': 'CLEAN_PX', 'reason': 'explicit_text_only_no_extender'},
            'shape_numbers': [s.shape_number for s in shapes],
            'primitives': [{'source_shape_number': s.shape_number, 'source_node_number': s.node_number,
                'primitive_sha256': primitive_sha256(s.element),
                'geometry': geometry_for_shape(index, s)} for s in shapes],
            'labels': [{'region_id': r['region_id'], 'geometry': r['geometry'], 'baseline': r['baseline'],
                'text': r['text'], 'shape_numbers': r['source_shape_numbers']} for r in labels]}
        rows[identity]['fragments'].append(fragment)
    return [r for r in rows.values() if r['fragments']]
