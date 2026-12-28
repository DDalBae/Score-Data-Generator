"""Selected tie repair shares the bounded ribbon owner with ordinary slurs."""
from xml.etree import ElementTree as ET

RECEIPT = 'data-omr-tab-tie-placement'


def finalize_placement(payload, score, engraving, raster_size=None):
    from score_data_generator.notation.tab_tie_placement import contour_selection, ALGORITHM
    selected = contour_selection(score, engraving)
    if selected is None:
        return payload
    selected.validate_source(score)
    root = ET.fromstring(payload)
    if root.get(RECEIPT) is not None or any(n.get('data-omr-tab-tie-repair') for n in root.iter()):
        raise ValueError('TAB_TIE_PLACEMENT_RAW_INPUT_REQUIRED')
    from score_data_generator.geometry.affine import numbers
    viewport = numbers(root.get('viewBox', ''))
    if (len(viewport) != 4 or any(root.get(k) is not None for k in ('width', 'height'))
            or any(v <= 0 or not v.is_integer() for v in viewport[2:])):
        raise ValueError('TAB_TIE_PLACEMENT_NATIVE_VIEWPORT')
    expected = tuple(map(int, viewport[2:]))
    if raster_size is not None and tuple(raster_size) != expected:
        raise ValueError('TAB_TIE_PLACEMENT_RASTER_FRAME')
    from .slur_repair import repair_slur_svg
    from score_data_generator.notation.final_slur import final_slur_policy
    from score_data_generator.contracts import canonical_json_bytes
    from score_data_generator.notation.sustain_carriers import allocate, carrier_maps
    _, printed_notes = carrier_maps(allocate(score, engraving))
    endpoint_map = {key: leaf['carrier_id'] for key, leaf in printed_notes.items() if key != leaf['carrier_id']}
    attempts = []
    # Exactly two declared geometric routes, each starts at the same raw-origin
    # finalizer input. Choosing a small displacement is not proof that its
    # derivative or clearance is legal. No old slur routing behavior changes.
    for direction in ('source_side', 'opposite_side'):
        try:
            actual, evidence = repair_slur_svg(payload, score, final_slur_policy(direction),
                expected, relation_kind='tie', printed_endpoints=endpoint_map)
            if evidence['status'].startswith('REJECTED'):
                actual = payload
        except ValueError as exc:
            # Geometry limits retain real ink; owner/integrity errors abort.
            if str(exc) not in {'UNSUPPORTED_FINAL_SLUR_NATIVE_RIBBON',
                    'UNSUPPORTED_FINAL_SLUR_NONMONOTONE_RIBBON',
                    'FINAL_SLUR_OBSTACLE_AT_PRESERVED_ENDPOINT',
                    'FINAL_SLUR_INVALID_DISPLACEMENT_SUPPORT', 'FINAL_SLUR_DISPLACEMENT_BUDGET',
                    'FINAL_SLUR_PAGE_BOUNDARY', 'FINAL_SLUR_RIBBON_THICKNESS_ORIENTATION',
                    'FINAL_SLUR_RIBBON_NORMAL_THICKNESS', 'TAB_TIE_SINGLE_CREST_REQUIRED'}:
                raise
            actual, evidence = payload, {'status': 'REJECTED_GEOMETRY_LIMIT', 'reason': str(exc)}
        attempts.append({'direction': direction, 'status': evidence['status'],
            **({'reason': evidence['reason']} if 'reason' in evidence else {})})
        if not evidence['status'].startswith('REJECTED'):
            break
    if evidence['status'] == 'UNCHANGED_NO_HARD_SLUR_CONFLICT':
        evidence['status'] = 'UNCHANGED_NO_HARD_TIE_CONFLICT'
    evidence['policy'] = selected.as_mapping()
    evidence['algorithm_id'] = ALGORITHM
    evidence['route_attempts'] = attempts
    evidence['selected_direction'] = None if evidence['status'].startswith('REJECTED') else direction
    evidence['native_solution_claimed'] = False
    from score_data_generator.notation.tab_tie_placement import selection
    implicit = selection(engraving) is None
    if implicit and (not evidence.get('fragments') or evidence['status'].startswith('REJECTED')):
        return payload
    root = ET.fromstring(actual)
    if implicit:
        root.set('data-omr-shared-tab-tie-repairs',
            ' '.join(sorted({row['source_id'] for row in evidence['fragments']})))
    root.set(RECEIPT, canonical_json_bytes(evidence).decode('utf-8'))
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def fragment_evidence(index, node, relation, engraving, *, native_hint=None, shared_contour=False):
    """Read actual final paths; this is not an assertion of universal clearance."""
    from score_data_generator.notation.tab_tie_placement import selection, POLICY, native_attributes
    if relation['kind'] != 'tie':
        return None
    if selection(engraving) is None and (not shared_contour
            or not any(p.get('data-omr-tab-tie-repair') is not None for p in node.iter())):
        return None
    expected_attributes = native_attributes(native_hint)
    attributes = {key: node.get('data-' + key) for key in ('endho', 'type', 'corresp')
        if node.get('data-' + key) is not None}
    if attributes != expected_attributes:
        raise ValueError('TAB_TIE_NATIVE_VISUAL_BINDING')
    from score_data_generator.geometry.frames import PageFrames
    import json
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    paths = []
    for shape in index.descendant_shapes(node):
        if shape.element.tag.rsplit('}', 1)[-1] != 'path':
            raise ValueError('TAB_TIE_PLACEMENT_NATIVE_PATH_REQUIRED')
        raw = shape.element.get('data-omr-tab-tie-repair')
        if raw is not None and shape.element.get('data-omr-tab-tie-policy') != POLICY:
            raise ValueError('TAB_TIE_PLACEMENT_PATH_POLICY')
        paths.append({'shape_number': shape.shape_number, 'actual_path': shape.element.get('d', ''),
            'final_clean_matrix': list((frame @ index.matrices[shape.element]).as_tuple()),
            'repair': None if raw is None else json.loads(raw)})
    return {'policy_id': POLICY, 'relation_id': relation['relation_id'],
        'note_ids': list(relation['note_ids']), 'native_startid': node.get('data-startid'),
        'native_endid': node.get('data-endid'), 'path_frame': 'LOCAL_NATIVE_PATH',
        'native_visual_attributes': attributes,
        'paths': paths}


def repair_inventory(index):
    """Read changed ribbons and their actual obstacle outlines in the final frame."""
    from hashlib import sha256
    import json
    from score_data_generator.contracts import canonical_sha256
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.geometry.readability_paths import has_filled_ink
    from score_data_generator.visual.semantic_join import source_id

    manifest = index.root.get('data-omr-shared-tab-tie-repairs')
    if manifest is None:
        return None
    receipt = json.loads(index.root.get(RECEIPT, '{}'))
    origin = {(r['source_id'], r['original_path_sha256']): r['obstacle_ids'] for r in receipt['fragments']}
    if len(origin) != len(receipt['fragments']):
        raise ValueError('TAB_TIE_REPAIR_AMBIGUOUS_NATIVE_FRAGMENTS')
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    markers = []
    frets = {}
    observed = set()
    for shape in index.shapes:
        node = shape.element
        repair = node.get('data-omr-tab-tie-repair')
        if repair is None:
            continue
        group = index.ancestor(node, 'tie')
        original = node.get('data-omr-original-path-sha256')
        pair = (source_id(group), original)
        if not shape.visible or pair not in origin or pair in observed or not has_filled_ink(index,node):
            raise ValueError('TAB_TIE_REPAIR_FINAL_OWNER')
        observed.add(pair)
        binding = dict(shape_number=shape.shape_number, actual_path=node.get('d'),
            final_clean_matrix=list((frame @ index.matrices[node]).as_tuple()), repair=json.loads(repair))
        if sha256(binding['repair']['original_path'].encode('utf-8')).hexdigest() != original:
            raise ValueError('TAB_TIE_REPAIR_ORIGINAL_PATH')
        obstacles = origin[pair]
        markers.append(dict(relation_id=pair[0], shape_number=shape.shape_number,
            native_startid=group.get('data-startid'), native_endid=group.get('data-endid'),
            final_path_sha256=canonical_sha256(binding), obstacle_ids=obstacles))
        for identity in obstacles:
            if identity in frets:
                continue
            notes = [n for n in index.source_instances(identity) if 'note' in n.get('class','').split()
                and not index.hidden[n] and n.get('data-tab.fret') is not None]
            if len(notes) != 1:
                raise ValueError('TAB_TIE_REPAIR_DIGIT_OWNER')
            paths = []
            for digit in index.descendant_shapes(notes[0]):
                element = digit.element
                if (not digit.visible or element.tag.rsplit('}',1)[-1] != 'path'
                        or index.ancestor(element,'omr-text-outline') is None):
                    continue
                if not has_filled_ink(index,element):
                    raise ValueError('TAB_TIE_REPAIR_DIGIT_WAS_NOT_FILLED')
                paths.append(dict(shape_number=digit.shape_number, d=element.get('d'),
                    matrix=list((frame @ index.matrices[element]).as_tuple())))
            if not paths:
                raise ValueError('TAB_TIE_REPAIR_DIGIT_PATH_MISSING')
            frets[identity] = dict(fret=int(notes[0].get('data-tab.fret')), paths=paths)
    if observed != set(origin) or manifest.split() != sorted({r['relation_id'] for r in markers}):
        raise ValueError('TAB_TIE_REPAIR_FINAL_MARKER_SET')
    return dict(final_svg_sha256=index.payload_sha256, ribbons=markers, frets=frets)
