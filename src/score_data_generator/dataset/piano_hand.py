"""Portable declared hand source and actual display joins.

Hands are leaf assignments. Neither semantic nor display staff supplies a hand
when the explicit source component is absent or leaves a note unassigned.
"""
import re

from .contract import canonical_digest, require


def validate_source(source):
    """Reconstruct the selected map without importing a composer or typed Score."""
    from .piano_display import music_source
    source = music_source(source)
    if 'fingering_plan' in source:
        from score_data_generator.notation.fingering_plan import origin_source
        source = origin_source(source)
    if 'piano_hand_plan' not in source:
        return None
    require(type(source['piano_hand_plan']) is dict, 'PIANO_HAND_SOURCE_PLAN')
    from score_data_generator.notation.piano_hand_plan import validate_source as reconstruct
    reconstruct(source)
    plan = source['piano_hand_plan']
    composition = source.get('composition', {})
    origin_key = plan['origin_music_content_key']
    require(plan['origin_score_id'] == 'composition-' + origin_key[:24]
        and composition.get('principal_music_content_key') == origin_key,
        'PIANO_HAND_SOURCE_ORIGIN_BINDING')
    derivative = canonical_digest({'policy_id': 'piano-hand-plan-v1',
        'origin_music_content_key': origin_key, 'selection': plan['selection']})
    from score_data_generator.notation.piano_hand_plan import print_policy
    document_key = canonical_digest({'policy_id': 'piano-hand-source-v1',
        'music_content_key': derivative, 'piano_hands': print_policy(source)})
    require(composition.get('music_content_key') == derivative
        and source.get('score_id') == 'composition-' + document_key[:24],
        'PIANO_HAND_SOURCE_DERIVATIVE_BINDING')
    stage = {'stage_id': 'piano_hand_plan', 'algorithm': 'piano-hand-plan-v1',
        'owner': 'notation.piano_hand_plan', 'requires': ['events'],
        'produces': ['piano_hand_assignments', 'piano_hand_groups']}
    stages = composition.get('resolved_music', {}).get('stages', [])
    require(type(stages) is list and stages and stages[-1] == stage
        and sum(row.get('stage_id') == 'piano_hand_plan' for row in stages) == 1
        and composition['resolved_music'].get('binding_sha256') == canonical_digest(stages),
        'PIANO_HAND_SOURCE_STAGE')
    return plan


def validate_requested(source, selected, request):
    """Bind the independently verified parent request to both returned sources."""
    require(('piano_hand_plan' in source) == (request is not None)
        and ('piano_hand_plan' in selected) == (request is not None),
        'PIANO_HAND_REQUEST_SELECTION')
    if request is None:
        return None
    from score_data_generator.notation.piano_hand_plan import normalize
    require(request == normalize(request), 'PIANO_HAND_REQUEST_CANONICAL')
    plan = validate_source(source)
    require(plan['selection'] == request and selected['piano_hand_plan'] == plan,
        'PIANO_HAND_REQUEST_SOURCE_BINDING')
    if selected is not source:
        validate_source(selected)
    return plan


def _marked(row):
    return (row.get('owner_kind') == 'piano_hand' or 'piano_hand_group_id' in row
        or row.get('class_key') == 'piano_hand_bracket')


def _index(rows, key, code):
    require(type(rows) is list and all(type(r) is dict and type(r.get(key)) is str
        and r[key] for r in rows), code)
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), code)
    return result


def _geometry_projection(value, frame):
    # A source point group has kind='point' but is not point geometry.
    if type(value) is dict:
        if 'frame' in value and value.get('kind') in {'point', 'polyline', 'polygon',
                'conservative_envelope', 'NOT_COMPUTED'}:
            require(value['frame'] == frame, 'PIANO_HAND_GRAPH_GEOMETRY_FRAME')
            return {'geometry_status': value['kind']}
        return {k: _geometry_projection(v, frame) for k, v in value.items()}
    return [_geometry_projection(v, frame) for v in value] if type(value) is list else value


def _label(group, note_id, hand, carrier_id, labels, regions, visual, system_id, style, used):
    from score_data_generator.notation.piano_hand_plan import label
    require(type(labels) is list and len(labels) == 1, 'PIANO_HAND_LABEL_CARDINALITY')
    item = labels[0]
    region = regions.get(item.get('region_id'))
    require(region is not None and region['region_id'] not in used, 'PIANO_HAND_LABEL_MEMBERSHIP')
    used.add(region['region_id'])
    expected_text = label(hand, style)
    require(region.get('owner_kind') == 'piano_hand'
        and region.get('piano_hand_group_id') == group['group_id']
        and region.get('source_svg_id') == carrier_id and region.get('hand') == hand
        and region.get('note_id') == note_id and region.get('part_id') == group['part_id']
        and region.get('voice_id') == group['voice_id'] and region.get('role') == 'technical_instruction'
        and region.get('text') == item.get('text') == expected_text
        and region.get('page_id') == visual['page_id'] and region.get('system_id') == system_id
        and region.get('font_source') == 'verified_bundle_Liberation_css'
        and region.get('target_disposition') == 'MUSIC_NOTATION_TARGET'
        and item.get('provenance') == 'NATIVE_MEI_DIR_BUNDLED_TEXT_OUTLINE',
        'PIANO_HAND_LABEL_SOURCE_OWNER')
    numbers = item.get('shape_numbers')
    require(type(numbers) is list and numbers and all(type(n) is int and n > 0 for n in numbers)
        and len(numbers) == len(set(numbers)) and numbers == region.get('source_shape_numbers')
        and item.get('geometry') == region.get('geometry') and item.get('baseline') == region.get('baseline'),
        'PIANO_HAND_LABEL_ACTUAL_GEOMETRY')


def validate_links(source, visual, alignment, *, engraving=None):
    """Join declared intervals and leaves to every actual page carrier."""
    marked_objects = [r for r in visual.get('objects', []) if _marked(r)]
    marked_links = [r for r in alignment.get('links', []) if _marked(r)]
    marked_regions = [r for r in visual.get('text_regions', []) if _marked(r)]
    if 'piano_hand_plan' not in source:
        require('piano_hands' not in visual and 'piano_hands' not in alignment
            and not marked_objects and not marked_links and not marked_regions,
            'PIANO_HAND_UNSELECTED_CARRIERS')
        return None
    from score_data_generator.notation.piano_hand_plan import fragment_specs, print_policy, return_label_required
    plan = validate_source(source)
    require(type(engraving) is dict and type(engraving.get('systems')) is list,
        'PIANO_HAND_ENGRAVING_REQUIRED')
    policy = print_policy(source, engraving.get('page_layout', {}).get('piano_hands'))
    notes = {n['note_id']: e for e in source['events'] for n in e.get('notes', ())}
    layouts = [s for s in engraving['systems'] if s['page_number'] == visual['page_no']]
    page_measures = {n for layout in layouts for n in layout['measure_numbers']}
    specs = [r for r in fragment_specs(source, engraving) if r['layout'] in layouts]
    declared = {g['group_id']: g for g in plan['groups']}
    source_carriers = set(declared) | {identity + '_return' for identity in declared}
    marked_regions = [r for r in visual.get('text_regions', [])
        if _marked(r) or r.get('source_svg_id') in source_carriers]
    expected = {r['group_id'] for r in specs} | {g['group_id'] for g in plan['groups']
        if g['return_note_id'] is not None and notes[g['return_note_id']]['measure_index'] in page_measures}
    rows = _index(visual.get('piano_hands'), 'group_id', 'PIANO_HAND_VISUAL_GROUP_IDS')
    aligned = _index(alignment.get('piano_hands'), 'group_id', 'PIANO_HAND_ALIGNMENT_GROUP_IDS')
    require(rows.keys() == aligned.keys() == expected, 'PIANO_HAND_VISUAL_ALIGNMENT_MEMBERSHIP')
    frame = visual.get('coordinate_space')
    require(frame in {'CLEAN_PX', 'DEGRADED_PX'}, 'PIANO_HAND_GRAPH_FRAME')
    for identity, row in rows.items():
        before = _geometry_projection(aligned[identity], 'CLEAN_PX')
        after = _geometry_projection(row, frame)
        require(row == aligned[identity] if frame == 'CLEAN_PX' else before == after,
            'PIANO_HAND_VISUAL_ALIGNMENT_BINDING')
    regions = _index(marked_regions, 'region_id', 'PIANO_HAND_TEXT_IDS')
    objects = _index(marked_objects, 'visual_id', 'PIANO_HAND_OBJECT_IDS')
    links = _index(marked_links, 'visual_id', 'PIANO_HAND_LINK_IDS')
    require(objects.keys() == links.keys(), 'PIANO_HAND_OBJECT_LINK_MEMBERSHIP')
    by_shape = {r.get('source_shape_number'): r for r in marked_objects}
    require(len(by_shape) == len(marked_objects), 'PIANO_HAND_PRIMITIVE_SHAPE_IDS')
    used_regions, used_shapes, fragment_ids = set(), set(), set()
    for identity, row in rows.items():
        group = declared[identity]
        require(set(row) == set(group) | {'status', 'fragments', 'return_labels'}
            and all(row[k] == v for k, v in group.items()), 'PIANO_HAND_GROUP_SOURCE_BINDING')
        require(row['status'] == ('PRINTED' if policy['show'] else 'SOURCE_ONLY_NOT_PRINTED'),
            'PIANO_HAND_PRINT_STATUS')
        if not policy['show']:
            require(row['fragments'] == [] and row['return_labels'] == [], 'PIANO_HAND_HIDDEN_CARRIERS')
            continue
        required = [r for r in specs if r['group_id'] == identity]
        require(type(row['fragments']) is list and len(row['fragments']) == len(required),
            'PIANO_HAND_FRAGMENT_MEMBERSHIP')
        for fragment, spec in zip(row['fragments'], required, strict=True):
            layout = spec['layout']
            ordinal = layouts.index(layout) + 1
            system_id = visual['page_id'] + f'.system_{ordinal:03d}'
            display = notes[spec['note_ids'][0] if spec['note_ids'] else group['start_note_id']]['display_staff_id']
            fid = fragment.get('fragment_id')
            require(type(fid) is str and fid and fid not in fragment_ids, 'PIANO_HAND_FRAGMENT_IDS')
            fragment_ids.add(fid)
            expected_fields = {'group_id': identity, 'page_id': visual['page_id'], 'page_no': visual['page_no'],
                'system_id': system_id, 'engraving_system_id': layout['system_id'],
                'native_system_number': ordinal, 'measure_numbers': layout['measure_numbers'],
                'fragment_index': spec['fragment_index'], 'semantic_start_present': spec['begins'],
                'semantic_end_present': spec['ends'], 'start': spec['start'], 'end': spec['end'],
                'member_event_ids': spec['event_ids'], 'member_note_ids': spec['note_ids'],
                'display_staff_id': display, 'placement': group['placement'],
                'start_anchor_kind': 'note' if spec['begins'] else 'staff_start',
                'end_anchor_kind': 'note' if spec['ends'] else 'staff_end',
                'provenance': 'SOURCE_BOUND_RENDERER_FINALIZER'}
            require(all(fragment.get(k) == v for k, v in expected_fields.items())
                and type(fragment.get('native_system_id')) is str and fragment['native_system_id']
                and fid == system_id + '.' + identity + '.piano_hand'
                and fragment.get('source_svg_id') == f'{identity}_p{visual["page_no"]:03d}_f{spec["fragment_index"]:03d}',
                'PIANO_HAND_FRAGMENT_SOURCE_BINDING')
            if spec['begins']:
                require(fragment.get('start_anchor_id') == group['start_note_id'], 'PIANO_HAND_START_NOTE')
                _label(group, group['start_note_id'], group['hand'], identity, fragment.get('labels'),
                    regions, visual, system_id, policy['style'], used_regions)
            else:
                require(fragment.get('labels') == [], 'PIANO_HAND_CONTINUATION_LABEL')
            if spec['ends']:
                end_note = group['start_note_id'] if group['kind'] == 'point' else group['end_note_id']
                require(fragment.get('end_anchor_id') == end_note, 'PIANO_HAND_END_NOTE')
            shapes, primitives = fragment.get('shape_numbers'), fragment.get('primitives')
            count = 0 if group['kind'] == 'point' else 1 + int(spec['ends'])
            require(type(shapes) is list and type(primitives) is list and len(shapes) == len(primitives) == count
                and len(set(shapes)) == len(shapes) and not used_shapes.intersection(shapes)
                and [p.get('source_shape_number') for p in primitives] == shapes,
                'PIANO_HAND_PRIMITIVE_MEMBERSHIP')
            used_shapes.update(shapes)
            for primitive in primitives:
                obj = by_shape.get(primitive['source_shape_number'])
                require(obj is not None, 'PIANO_HAND_PRIMITIVE_OBJECT')
                link = links[obj['visual_id']]
                owner = {'owner_kind': 'piano_hand', 'piano_hand_group_id': identity, 'hand': group['hand'],
                    'part_id': group['part_id'], 'voice_id': group['voice_id'],
                    'source_svg_id': fragment['source_svg_id'],
                    'source_member_event_ids': spec['event_ids'], 'source_member_note_ids': spec['note_ids'],
                    'page_id': visual['page_id'], 'system_id': system_id, 'display_staff_id': display,
                    'relation_ids': [identity]}
                require(all(obj.get(k) == v and link.get(k) == v for k, v in owner.items())
                    and obj.get('class_key') == 'piano_hand_bracket'
                    and obj.get('semantic_event_ids') == obj.get('tone_ids') == []
                    and link.get('event_ids') == link.get('note_ids') == []
                    and primitive.get('geometry') == obj.get('geometry')
                    and primitive.get('source_node_number') == obj.get('source_node_number')
                    and type(primitive.get('primitive_sha256')) is str
                    and re.fullmatch('[a-f0-9]{64}', primitive['primitive_sha256']),
                    'PIANO_HAND_PRIMITIVE_SOURCE_OWNER')
        returned = group['return_note_id']
        print_return = (return_label_required(source, group)
            and notes[returned]['measure_index'] in page_measures)
        if print_return:
            layout = next(s for s in layouts if notes[returned]['measure_index'] in s['measure_numbers'])
            system_id = visual['page_id'] + f'.system_{layouts.index(layout) + 1:03d}'
            _label(group, returned, group['return_hand'], identity + '_return', row['return_labels'],
                regions, visual, system_id, policy['style'], used_regions)
            item = row['return_labels'][0]
            require(all(item.get(k) == v for k, v in {'note_id': returned,
                'event_id': notes[returned]['event_id'], 'hand': group['return_hand'],
                'page_id': visual['page_id'], 'system_id': system_id}.items()), 'PIANO_HAND_RETURN_SOURCE')
        else:
            require(row['return_labels'] == [], 'PIANO_HAND_UNPRINTED_RETURN')
    require(used_shapes == set(by_shape) and used_regions == set(regions),
        'PIANO_HAND_EXCLUSIVE_CARRIER_MEMBERSHIP')
    for region in regions.values():
        event = notes.get(region.get('note_id'))
        require(event is not None and all(region.get(k) == event[k]
            for k in ('event_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')),
            'PIANO_HAND_TEXT_LEAF_OWNER')
    return rows


def validate_document(source, engraving, document, visual, alignment):
    """The complete document owns exactly the source interval's ordered pieces."""
    if 'piano_hand_plan' not in source:
        require('piano_hand_chains' not in document, 'PIANO_HAND_UNSELECTED_DOCUMENT')
        return
    from score_data_generator.notation.piano_hand_plan import fragment_specs, print_policy, return_label_required, label
    require(type(engraving) is dict, 'PIANO_HAND_DOCUMENT_ENGRAVING')
    policy = print_policy(source, engraving.get('page_layout', {}).get('piano_hands'))
    groups = {g['group_id']: g for g in source['piano_hand_plan']['groups']}
    chains = _index(document.get('piano_hand_chains'), 'group_id', 'PIANO_HAND_DOCUMENT_GROUPS')
    require(chains.keys() == groups.keys(), 'PIANO_HAND_DOCUMENT_GROUPS')
    specs = fragment_specs(source, engraving)
    page_rows = {g['group_id']: g for g in alignment['piano_hands']}
    for identity, group in groups.items():
        chain = chains[identity]
        needed = [r for r in specs if r['group_id'] == identity]
        printed = needed if policy['show'] else []
        require(set(chain) == set(group) | {'status', 'print_status', 'source_system_ids',
            'expected_printed_system_ids', 'ordered_fragment_ids', 'fragments', 'return_labels'}
            and all(chain[k] == v for k, v in group.items()) and chain['status'] == 'PASSED'
            and chain['print_status'] == ('PRINTED' if policy['show'] else 'SOURCE_ONLY_NOT_PRINTED')
            and chain['source_system_ids'] == [s['layout']['system_id'] for s in needed]
            and chain['expected_printed_system_ids'] == [s['layout']['system_id'] for s in printed]
            and type(chain['fragments']) is list and len(chain['fragments']) == len(printed),
            'PIANO_HAND_DOCUMENT_SOURCE_INTERVAL')
        ids = []
        for fragment, spec in zip(chain['fragments'], printed, strict=True):
            layout = spec['layout']; page_no = layout['page_number']
            local = [s for s in engraving['systems'] if s['page_number'] == page_no]
            page_id = source['score_id'] + f'_p{page_no:03d}'
            system_id = page_id + f'.system_{local.index(layout) + 1:03d}'
            expected = {'group_id': identity, 'page_id': page_id, 'page_no': page_no,
                'system_id': system_id, 'engraving_system_id': layout['system_id'],
                'fragment_id': system_id + '.' + identity + '.piano_hand',
                'fragment_index': spec['fragment_index'], 'semantic_start_present': spec['begins'],
                'semantic_end_present': spec['ends'], 'start': spec['start'], 'end': spec['end'],
                'member_event_ids': spec['event_ids'], 'member_note_ids': spec['note_ids']}
            require(all(fragment.get(k) == v for k, v in expected.items()), 'PIANO_HAND_DOCUMENT_FRAGMENT_ORDER')
            ids.append(fragment['fragment_id'])
        require(chain['ordered_fragment_ids'] == ids and len(ids) == len(set(ids)),
            'PIANO_HAND_DOCUMENT_FRAGMENT_IDS')
        returns = chain['return_labels']
        required_return = policy['show'] and return_label_required(source, group)
        require(type(returns) is list and len(returns) == int(required_return), 'PIANO_HAND_DOCUMENT_RETURN')
        if required_return:
            require(returns[0].get('note_id') == group['return_note_id']
                and returns[0].get('hand') == group['return_hand']
                and returns[0].get('text') == label(group['return_hand'], policy['style']),
                'PIANO_HAND_DOCUMENT_RETURN_SOURCE')
        local_fragments = [f for f in chain['fragments'] if f['page_id'] == visual['page_id']]
        local_returns = [r for r in returns if r['page_id'] == visual['page_id']]
        local = page_rows.get(identity, {'fragments': [], 'return_labels': []})
        require(local_fragments == local['fragments'] and local_returns == local['return_labels'],
            'PIANO_HAND_DOCUMENT_PAGE_BINDING')


def load(dataset, row, render, source, visual, alignment, transform, read_json, *, capture_map=None):
    from .page_policy import selected_page_policy
    policy = selected_page_policy(dataset.parents[row['parent_id']], row.get('view_id')) or {}
    if 'piano_hand_plan' not in source:
        require('piano_hands' not in policy, 'PIANO_HAND_PRINT_REQUIRES_PLAN')
        return None
    require('engraving' in render, 'PIANO_HAND_ENGRAVING_REQUIRED')
    engraving = read_json(render['engraving'])
    require(engraving.get('page_layout') == policy, 'PIANO_HAND_PAGE_POLICY_BINDING')
    clean = dataset.by_id[row['clean_parent_id']]
    require(all(clean.get(k) == row.get(k) for k in ('parent_id', 'view_id', 'font_id', 'split', 'page_id', 'page_no')),
        'PIANO_HAND_CLEAN_PARENT')
    cv = read_json(clean['roles']['visual']); cv = cv.get('visual_truth', cv)
    cs = read_json(clean['roles']['staff_truth']); cs = cs.get('staff_truth', cs)
    ca = read_json(clean['roles']['alignment'])
    from .piano_hand_geometry import validate_clean, validate_capture
    observations = validate_clean(source, engraving, cv, ca, cs)
    validate_links(source, visual, alignment, engraving=engraving)
    require(alignment.get('piano_hands') == ca.get('piano_hands'), 'PIANO_HAND_CLEAN_ALIGNMENT')
    if transform is not None:
        validate_capture(cv, visual, transform, capture_map=capture_map)
    return {'policy_id': 'piano-hand-plan-v1', 'status': 'PASSED',
        'clean_parent_id': row['clean_parent_id'], 'source_semantic_sha256': canonical_digest(source),
        'observations': observations, 'capture_geometry_replayed': transform is not None,
        'exact_visible_ink': 'NOT_COMPUTED', 'recognition': 'NOT_COMPUTED'}
