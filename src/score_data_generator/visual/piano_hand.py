"""Observed hand labels and source-owned bracket primitives in the final SVG."""
import json
from hashlib import sha256
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.mei.piano_hand import printed_labels
from score_data_generator.notation.piano_hand_plan import selected, print_policy, fragment_specs

from .geometry import envelope_for_shapes, geometry_for_shape
from .ontology import ontology_id
from .ownership import projected_staff_fields
from .tempo_curve import primitive_sha256

GROUP = 'omr-piano-hand-fragment'
LINE = 'omr-piano-hand-bracket'
PROVENANCE = 'SOURCE_BOUND_RENDERER_FINALIZER'
TEXT_PROVENANCE = 'NATIVE_MEI_DIR_BUNDLED_TEXT_OUTLINE'


def _marked(node):
    classes = set(node.get('class', '').split())
    if {'bounding-box', 'content-bounding-box'}.intersection(classes):
        return False
    return bool({GROUP, LINE}.intersection(classes)
        or node.get('data-omr-piano-hand-group') is not None
        or node.get('data-type') in {'piano-hand', 'piano-hand-return'})


def bind_piano_hands(index, source, engraving, page_no, owner, visual, alignment, *, compact=False):
    """Join new primitives explicitly; they never borrow a nearby note's owner."""
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    engraving = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    marked = [n for n in index.elements if _marked(n)]
    receipt = index.root.get('data-omr-piano-hands')
    if not selected(source):
        if marked or receipt is not None:
            raise ValueError('PIANO_HAND_INK_WITHOUT_SOURCE')
        return
    policy = print_policy(source, engraving.get('page_layout', {}).get('piano_hands'))
    if receipt is None:
        raise ValueError('PIANO_HAND_FINALIZER_RECEIPT_MISSING')
    receipt = json.loads(receipt)
    if (receipt.get('policy') != policy or receipt.get('page_no') != page_no
            or receipt.get('source_sha256') != canonical_sha256(source)
            or receipt.get('engraving_sha256') != canonical_sha256(engraving)):
        raise ValueError('PIANO_HAND_FINALIZER_RECEIPT_BINDING')
    layouts = [s for s in engraving['systems'] if s['page_number'] == page_no]
    systems = [n for n in index.elements if n.get('class') == 'system'
        and not index.hidden[n] and not index.in_defs[n]]
    if len(layouts) != len(systems):
        raise ValueError('PIANO_HAND_ACTUAL_SYSTEM_CARDINALITY')
    by_system = {layout['system_id']: (ordinal, layout, node)
        for ordinal, (layout, node) in enumerate(zip(layouts, systems, strict=True), 1)}
    page_measures = {n for row in layouts for n in row['measure_numbers']}
    events = {n['note_id']: e for e in source['events'] for n in e.get('notes', ())}
    specs = [s for s in fragment_specs(source, engraving) if s['layout']['page_number'] == page_no]
    groups = {g['group_id']: g for g in source['piano_hand_plan']['groups']}
    local_ids = {s['group_id'] for s in specs} | {g['group_id'] for g in groups.values()
        if g['return_note_id'] is not None and events[g['return_note_id']]['measure_index'] in page_measures}
    rows = {identity: {**group, 'status': 'PRINTED' if policy['show'] else 'SOURCE_ONLY_NOT_PRINTED',
        'fragments': [], 'return_labels': []} for identity, group in groups.items() if identity in local_ids}
    if not policy['show']:
        if marked or receipt.get('fragments') or receipt.get('returns'):
            raise ValueError('PIANO_HAND_HIDDEN_HAS_CARRIERS')
        visual['piano_hands'] = alignment['piano_hands'] = list(rows.values())
        return
    if any(index.hidden[n] or index.in_defs[n] for n in marked):
        raise ValueError('PIANO_HAND_HIDDEN_ACTUAL_CARRIER')
    labels = [r for r in printed_labels(source, policy) if events[r['note_id']]['measure_index'] in page_measures]
    expected_carriers = {r['carrier_id'] for r in labels}
    actual_carriers = {n.get('data-id') for n in marked if 'dir' in n.get('class', '').split()}
    if actual_carriers != expected_carriers:
        raise ValueError('PIANO_HAND_ACTUAL_LABEL_MEMBERSHIP')
    actual = [n for n in marked if GROUP in n.get('class', '').split()]
    if len(actual) != len(specs):
        raise ValueError('PIANO_HAND_ACTUAL_FRAGMENT_CARDINALITY')

    def label_record(row, system_id):
        candidates = [r for r in visual['text_regions'] if r.get('source_svg_id') == row['carrier_id']]
        nodes = [n for n in marked if 'dir' in n.get('class', '').split()
            and n.get('data-id') == row['carrier_id']]
        if len(candidates) != 1 or len(nodes) != 1:
            raise ValueError('PIANO_HAND_ACTUAL_TEXT_REGION_CARDINALITY')
        region, node = candidates[0], nodes[0]
        event = events[row['note_id']]
        group = groups[row['group_id']]
        if (region['system_id'] != system_id or region['text'] != row['text']
                or region['role'] != 'technical_instruction'
                or region['font_source'] != 'verified_bundle_Liberation_css'
                or not region['source_shape_numbers']
                or node.get('data-omr-piano-hand-group') != row['group_id']
                or node.get('data-omr-piano-hand-return') != str(row['is_return']).lower()):
            raise ValueError('PIANO_HAND_ACTUAL_TEXT_OWNER')
        region.update(owner_kind='piano_hand', piano_hand_group_id=row['group_id'], hand=row['hand'],
            note_id=row['note_id'], event_id=event['event_id'], part_id=group['part_id'],
            voice_id=group['voice_id'], semantic_staff_id=event['semantic_staff_id'],
            display_staff_id=event['display_staff_id'], **projected_staff_fields(source, event['display_staff_id']))
        return {'region_id': region['region_id'], 'text': region['text'], 'geometry': region['geometry'],
            'baseline': region['baseline'], 'shape_numbers': region['source_shape_numbers'],
            'provenance': TEXT_PROVENANCE}

    page_id = visual['page_id']
    for spec in specs:
        identity = spec['group_id']
        group = groups[identity]
        ordinal, layout, system = by_system[spec['layout']['system_id']]
        system_id = f'{page_id}.system_{ordinal:03d}'
        expected_id = f"{identity}_p{page_no:03d}_f{spec['fragment_index']:03d}"
        nodes = [n for n in actual if n.get('data-id') == expected_id]
        if len(nodes) != 1:
            raise ValueError('PIANO_HAND_ACTUAL_FRAGMENT_ID')
        node = nodes[0]
        attrs = {'data-group-id': identity, 'data-page-number': str(page_no),
            'data-system-id': system.get('data-id'), 'data-fragment-index': str(spec['fragment_index']),
            'data-begins': str(spec['begins']).lower(), 'data-ends': str(spec['ends']).lower(),
            'data-start': json.dumps(spec['start'], separators=(',', ':')),
            'data-end': json.dumps(spec['end'], separators=(',', ':')), 'data-provenance': PROVENANCE}
        if index.parents[node] is not system or any(node.get(k) != v for k, v in attrs.items()):
            raise ValueError('PIANO_HAND_ACTUAL_FRAGMENT_SOURCE_OR_SYSTEM')
        first_note = spec['note_ids'][0] if spec['note_ids'] else group['start_note_id']
        staff_id = events[first_note]['display_staff_id']
        from score_data_generator.rendering.piano_hand import _staff
        first = _staff(index, source, system, min(layout['measure_numbers']), staff_id)
        last = _staff(index, source, system, max(layout['measure_numbers']), staff_id)
        endpoint = group['start_note_id'] if group['kind'] == 'point' else group['end_note_id']
        anchor_attrs = {'data-display-staff-id': staff_id,
            'data-start-anchor-kind': 'note' if spec['begins'] else 'staff_start',
            'data-end-anchor-kind': 'note' if spec['ends'] else 'staff_end',
            'data-start-anchor-id': group['start_note_id'] if spec['begins'] else first[0].get('data-id'),
            'data-end-anchor-id': endpoint if spec['ends'] else last[0].get('data-id')}
        if any(node.get(k) != v for k, v in anchor_attrs.items()):
            raise ValueError('PIANO_HAND_ACTUAL_ANCHOR_MEMBERSHIP')
        shapes = list(index.descendant_shapes(node))
        roles = [] if group['kind'] == 'point' else ['horizontal'] + (['terminal_hook'] if spec['ends'] else [])
        if ([s.element.get('data-role') for s in shapes] != roles
                or any(not s.visible or s.element.tag.rsplit('}', 1)[-1] != 'line'
                    or s.element.get('class') != LINE for s in shapes)):
            raise ValueError('PIANO_HAND_ACTUAL_BRACKET_PRIMITIVES')
        label_rows = [r for r in labels if r['carrier_id'] == identity] if spec['begins'] else []
        if len(label_rows) != int(spec['begins']):
            raise ValueError('PIANO_HAND_START_LABEL_MEMBERSHIP')
        fragment = {'fragment_id': f'{system_id}.{identity}.piano_hand', 'group_id': identity,
            'source_svg_id': expected_id, 'page_id': page_id, 'page_no': page_no, 'system_id': system_id,
            'engraving_system_id': layout['system_id'], 'native_system_id': system.get('data-id'),
            'native_system_number': ordinal, 'measure_numbers': layout['measure_numbers'],
            'fragment_index': spec['fragment_index'], 'semantic_start_present': spec['begins'],
            'semantic_end_present': spec['ends'], 'start': spec['start'], 'end': spec['end'],
            'member_event_ids': spec['event_ids'], 'member_note_ids': spec['note_ids'],
            'display_staff_id': staff_id, 'placement': group['placement'],
            'start_anchor_kind': anchor_attrs['data-start-anchor-kind'],
            'end_anchor_kind': anchor_attrs['data-end-anchor-kind'],
            'start_anchor_id': anchor_attrs['data-start-anchor-id'], 'end_anchor_id': anchor_attrs['data-end-anchor-id'],
            'staff_space_px': first[5], 'geometry': envelope_for_shapes(index, shapes) if shapes else
                {'kind': 'NOT_COMPUTED', 'frame': 'CLEAN_PX', 'reason': 'explicit_point_label'},
            'shape_numbers': [s.shape_number for s in shapes],
            'primitives': [{'source_shape_number': s.shape_number, 'source_node_number': s.node_number,
                'primitive_sha256': primitive_sha256(s.element), 'geometry': geometry_for_shape(index, s)} for s in shapes],
            'labels': [label_record(r, system_id) for r in label_rows], 'provenance': PROVENANCE}
        rows[identity]['fragments'].append(fragment)
        fields = {**owner(node), 'display_staff_id': staff_id, 'owner_kind': 'piano_hand',
            'piano_hand_group_id': identity, 'hand': group['hand'], 'part_id': group['part_id'],
            'voice_id': group['voice_id'], 'source_member_event_ids': spec['event_ids'],
            'source_member_note_ids': spec['note_ids'], **projected_staff_fields(source, staff_id)}
        for shape in shapes:
            visual_id = f'{page_id}.visual_{shape.shape_number:05d}'
            obj = {'visual_id': visual_id, 'ontology_id': ontology_id('piano_hand_bracket'),
                'class_key': 'piano_hand_bracket', 'source_svg_id': expected_id,
                'source_shape_number': shape.shape_number, 'source_node_number': shape.node_number,
                'geometry': geometry_for_shape(index, shape),
                'visibility': 'VISIBLE', 'semantic_event_ids': [], 'tone_ids': [],
                'relation_ids': [identity], 'state_id': None, **fields}
            if compact:
                obj.update(source_node_number=shape.node_number, source_parent_class=node.get('class', ''),
                    native_obstacle_owner_id=expected_id,
                    primitive_sha256=sha256(ET.tostring(shape.element, encoding='utf-8')).hexdigest())
            if 'notation_controls' in source:
                obj.update(notation_role='unspecified', notation_feature_keys=[])
            visual['objects'].append(obj)
            alignment['links'].append({'visual_id': visual_id, 'event_ids': [], 'note_ids': [],
                'source_svg_id': expected_id, 'relation_ids': [identity], 'state_id': None,
                'ownership_validation': 'PASSED', **fields})
    for row in labels:
        if not row['is_return']:
            continue
        event = events[row['note_id']]
        ordinal, _, _ = next(v for v in by_system.values() if event['measure_index'] in v[1]['measure_numbers'])
        system_id = f'{page_id}.system_{ordinal:03d}'
        rows[row['group_id']]['return_labels'].append({**label_record(row, system_id),
            'note_id': row['note_id'], 'event_id': event['event_id'], 'hand': row['hand'],
            'page_id': page_id, 'system_id': system_id})
    visual['piano_hands'] = alignment['piano_hands'] = list(rows.values())
