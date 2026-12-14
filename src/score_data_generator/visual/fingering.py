"""Explicit source ownership for actual chord-subset bracket primitives."""
import json
from hashlib import sha256
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.notation.fingering_plan import print_policy, printed_groups
from .geometry import envelope_for_shapes, geometry_for_shape
from .ontology import ontology_id
from .ownership import projected_staff_fields
from .tempo_curve import primitive_sha256

GROUP = 'omr-fingering-subset'
LINE = 'omr-fingering-subset-bracket'
PROVENANCE = 'SOURCE_BOUND_RENDERER_FINALIZER'


def _marked(node):
    classes = set(node.get('class', '').split())
    return (not {'bounding-box', 'content-bounding-box'}.intersection(classes)
        and (bool({GROUP, LINE}.intersection(classes)) or node.get('data-omr-fingering-control') is not None))


def bind_fingering_subsets(index, source, engraving, page_no, owner, visual, alignment, *, compact=False):
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    marked = [n for n in index.elements if _marked(n)]
    receipt = index.root.get('data-omr-fingering')
    if source.get('fingering_plan') is None:
        if marked or receipt is not None:
            raise ValueError('FINGERING_INK_WITHOUT_SOURCE')
        return
    policy = print_policy(source, mapping.get('page_layout', {}).get('fingering'))
    if receipt is None:
        raise ValueError('FINGERING_FINALIZER_RECEIPT_MISSING')
    receipt = json.loads(receipt)
    if (receipt.get('policy') != policy or receipt.get('page_no') != page_no
            or receipt.get('source_sha256') != canonical_sha256(source)
            or receipt.get('engraving_sha256') != canonical_sha256(mapping)):
        raise ValueError('FINGERING_FINALIZER_RECEIPT_BINDING')
    if any(index.hidden[n] or index.in_defs[n] for n in marked):
        raise ValueError('FINGERING_HIDDEN_ACTUAL_CARRIER')
    layouts = [s for s in mapping['systems'] if s['page_number'] == page_no]
    systems = [n for n in index.elements if n.get('class') == 'system'
        and not index.hidden[n] and not index.in_defs[n]]
    if len(layouts) != len(systems):
        raise ValueError('FINGERING_ACTUAL_SYSTEM_CARDINALITY')
    by_system = [(ordinal, layout, node) for ordinal, (layout, node)
        in enumerate(zip(layouts, systems, strict=True), 1)]
    page_measures = {number for layout in layouts for number in layout['measure_numbers']}
    events = {e['event_id']: e for e in source['events']}
    groups = [g for g in printed_groups(source, policy) if events[g['event_id']]['measure_index'] in page_measures]
    actual = [n for n in marked if GROUP in n.get('class', '').split()]
    expected = {g['group_id'] + '_subset' for g in groups if g['printed']}
    if {n.get('data-id') for n in actual} != expected or len(actual) != len(expected):
        raise ValueError('FINGERING_ACTUAL_SUBSET_MEMBERSHIP')
    if not policy['show'] and (marked or receipt.get('digits') or receipt.get('subsets')):
        raise ValueError('FINGERING_HIDDEN_HAS_CARRIERS')
    page_id = visual['page_id']
    rows = []
    for group in groups:
        row = {**group, 'status': 'PRINTED' if group['printed'] else 'SOURCE_ONLY_NOT_PRINTED', 'fragments': []}
        rows.append(row)
        if not group['printed']:
            continue
        event = events[group['event_id']]
        ordinal, layout, system = next(v for v in by_system if event['measure_index'] in v[1]['measure_numbers'])
        system_id = f'{page_id}.system_{ordinal:03d}'
        identity = group['group_id'] + '_subset'
        node = next(n for n in actual if n.get('data-id') == identity)
        from score_data_generator.rendering.piano_hand import _staff
        staff = _staff(index, source, system, event['measure_index'], group['display_staff_id'])
        attrs = {'data-group-id': group['group_id'], 'data-event-id': group['event_id'],
            'data-note-ids': ' '.join(group['note_ids']), 'data-control-ids': ' '.join(group['control_ids']),
            'data-hand': group['hand'], 'data-side': group['side'], 'data-display-staff-id': group['display_staff_id'],
            'data-staff-source-id': staff[0].get('data-id'), 'data-system-id': system.get('data-id'),
            'data-page-number': str(page_no), 'data-provenance': PROVENANCE}
        if index.parents[node] is not system or any(node.get(key) != value for key, value in attrs.items()):
            raise ValueError('FINGERING_ACTUAL_SUBSET_SOURCE_OR_SYSTEM')
        offset = float(node.get('data-offset-staff-spaces', 'nan'))
        if offset not in tuple(.75 + n / 2 for n in range(8)):
            raise ValueError('FINGERING_ACTUAL_SUBSET_OFFSET')
        shapes = list(index.descendant_shapes(node))
        if ([s.element.get('data-role') for s in shapes] != ['vertical', 'top_hook', 'bottom_hook']
                or any(not s.visible or s.element.tag.rsplit('}', 1)[-1] != 'line'
                    or s.element.get('class') != LINE for s in shapes)):
            raise ValueError('FINGERING_ACTUAL_SUBSET_PRIMITIVES')
        staff_lines = [s.shape_number for s in index.descendant_shapes(staff[0])
            if index.parents[s.element] is staff[0] and s.visible]
        if len(staff_lines) != 5:
            raise ValueError('FINGERING_ACTUAL_SUBSET_STAFF_LINES')
        fragment = {'fragment_id': f"{system_id}.{group['group_id']}.fingering_subset",
            'group_id': group['group_id'], 'source_svg_id': identity, 'page_id': page_id, 'page_no': page_no,
            'system_id': system_id, 'engraving_system_id': layout['system_id'],
            'native_system_id': system.get('data-id'), 'native_system_number': ordinal,
            'measure_number': event['measure_index'],
            **{key: group[key] for key in ('event_id', 'note_ids', 'control_ids', 'hand', 'part_id', 'voice_id',
                'semantic_staff_id', 'display_staff_id', 'side')},
            'staff_source_svg_id': staff[0].get('data-id'), 'allowed_staff_line_shape_numbers': staff_lines,
            'offset_staff_spaces': offset, 'staff_space_px': staff[5],
            'geometry': envelope_for_shapes(index, shapes), 'shape_numbers': [s.shape_number for s in shapes],
            'primitives': [{'role': s.element.get('data-role'), 'source_shape_number': s.shape_number,
                'source_node_number': s.node_number, 'primitive_sha256': primitive_sha256(s.element),
                'geometry': geometry_for_shape(index, s)} for s in shapes], 'provenance': PROVENANCE}
        row['fragments'].append(fragment)
        fields = {**owner(node), 'measure_number': event['measure_index'], 'owner_kind': 'fingering_subset',
            'fingering_group_id': group['group_id'],
            **{key: group[key] for key in ('hand', 'part_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')},
            'source_member_event_ids': [group['event_id']], 'source_member_note_ids': group['note_ids'],
            **projected_staff_fields(source, group['display_staff_id'])}
        for shape in shapes:
            visual_id = f'{page_id}.visual_{shape.shape_number:05d}'
            obj = {'visual_id': visual_id, 'ontology_id': ontology_id('fingering_subset_bracket'),
                'class_key': 'fingering_subset_bracket', 'source_svg_id': identity,
                'source_shape_number': shape.shape_number, 'source_node_number': shape.node_number,
                'geometry': geometry_for_shape(index, shape), 'visibility': 'VISIBLE',
                'semantic_event_ids': [], 'tone_ids': [], 'relation_ids': [group['group_id']], 'state_id': None, **fields}
            if compact:
                obj.update(source_parent_class=node.get('class', ''), native_obstacle_owner_id=identity,
                    primitive_sha256=sha256(ET.tostring(shape.element, encoding='utf-8')).hexdigest())
            if 'notation_controls' in source:
                obj.update(notation_role='unspecified', notation_feature_keys=[])
            visual['objects'].append(obj)
            alignment['links'].append({'visual_id': visual_id, 'event_ids': [], 'note_ids': [],
                'source_svg_id': identity, 'relation_ids': [group['group_id']], 'state_id': None,
                'ownership_validation': 'PASSED', **fields})
    visual['fingering_subsets'] = alignment['fingering_subsets'] = rows
