"""Portable source/actual tie ribbon joins, without producer or native imports."""
from math import isfinite
from .contract import require


def _path(data):
    from score_data_generator.geometry.readability_paths import path_segments
    require(type(data) is str and 0 < len(data) < 65536, 'TAB_TIE_PATH_SIZE')
    contours = path_segments(data)
    require(bool(contours) and all(contour for contour in contours), 'TAB_TIE_PATH_REQUIRED')
    return contours


def validate_fragment(actual, relation, fragment, *, clean=True, native_hint=None, printed_endpoints=None):
    from score_data_generator.notation.tab_tie_placement import POLICY
    from score_data_generator.notation.final_slur import FINAL_SLUR_MAX_SHIFT_SPACES, FINAL_SLUR_SWEEPS
    from score_data_generator.geometry.affine import Affine2D
    from score_data_generator.geometry.slur_ribbon import native_ribbon, ribbon_path, ribbon_shape_checks, tie_crest
    from score_data_generator.notation.tab_tie_placement import native_attributes
    printed = [(printed_endpoints or {}).get(note_id, note_id) for note_id in relation['note_ids']]
    require(type(actual) is dict and set(actual) == {'policy_id', 'relation_id', 'note_ids',
        'native_startid', 'native_endid', 'path_frame', 'paths', 'native_visual_attributes'}
        and actual['policy_id'] == POLICY and actual['relation_id'] == relation['relation_id']
        and actual['note_ids'] == relation['note_ids'] and len(relation['note_ids']) == 2
        and actual['native_startid'] == '#' + printed[0]
        and actual['native_endid'] == '#' + printed[-1]
        and actual['path_frame'] == 'LOCAL_NATIVE_PATH'
        and fragment.get('source_svg_id') == relation['relation_id'], 'TAB_TIE_ACTUAL_SOURCE_OWNER')
    require(actual['native_visual_attributes'] == native_attributes(native_hint), 'TAB_TIE_NATIVE_VISUAL_BINDING')
    paths = actual['paths']
    require(type(paths) is list and bool(paths)
        and [p.get('shape_number') for p in paths] == fragment.get('shape_numbers'), 'TAB_TIE_ACTUAL_SHAPES')
    for row in paths:
        require(set(row) == {'shape_number', 'actual_path', 'final_clean_matrix', 'repair'}, 'TAB_TIE_PATH_FIELDS')
        observed = _path(row['actual_path'])
        matrix = row['final_clean_matrix']
        require(type(matrix) is list and len(matrix) == 6
            and all(type(v) in {int, float} and isfinite(v) for v in matrix), 'TAB_TIE_ACTUAL_MATRIX')
        matrix = Affine2D(*matrix)
        matrix.inverse()  # A singular matrix cannot carry actual final geometry.
        if clean:
            box = fragment.get('geometry', {}).get('bbox_xyxy')
            require(type(box) is list and len(box) == 4, 'TAB_TIE_FRAGMENT_GEOMETRY')
            endpoints = [matrix.apply(*p) for contour in observed for segment in contour
                for p in (segment[0], segment[-1])]
            require(all(box[0]-1e-6 <= x <= box[2]+1e-6 and box[1]-1e-6 <= y <= box[3]+1e-6
                for x, y in endpoints), 'TAB_TIE_PATH_FRAGMENT_GEOMETRY')
        repair = row['repair']
        if repair is None:
            continue
        require(type(repair) is dict and set(repair) == {'original_path', 'repair_matrix', 'bumps', 'staff_space_px'},
            'TAB_TIE_REPAIR_FIELDS')
        space, bumps, transform = repair['staff_space_px'], repair['bumps'], repair['repair_matrix']
        require(type(space) in {int, float} and isfinite(space) and space > 0
            and type(bumps) is list and 1 <= len(bumps) <= FINAL_SLUR_SWEEPS * 4096
            and all(type(b) is list and len(b) == 5 and all(type(v) in {int, float} and isfinite(v) for v in b) for b in bumps)
            and type(transform) is list and len(transform) == 6
            and all(type(v) in {int, float} and isfinite(v) for v in transform), 'TAB_TIE_REPAIR_BOUND')
        _path(repair['original_path'])
        transform = Affine2D(*transform)
        curves = native_ribbon(repair['original_path'], transform)
        expected = _path(ribbon_path(curves, bumps, transform.inverse(),
            max_shift_px=space * FINAL_SLUR_MAX_SHIFT_SPACES))
        require(len(expected) == len(observed) and all(len(a) == len(b) for a, b in zip(expected, observed)),
            'TAB_TIE_ACTUAL_CONTOUR_REPLAY')
        for before, after in zip(expected, observed):
            require(all(len(a) == len(b) and all(abs(x-y) <= 1e-6 for p, q in zip(a, b)
                for x, y in zip(p, q)) for a, b in zip(before, after)), 'TAB_TIE_ACTUAL_CONTOUR_REPLAY')
        ribbon_shape_checks(curves, bumps)
        tie_crest(curves, bumps)


def validate_links(source, engraving, visual, alignment):
    from score_data_generator.notation.tab_tie_placement import contour_selection, selection, native_hints
    from score_data_generator.notation.sustain_carriers import selected as sustain_selected, carrier_maps
    selected = contour_selection(source, engraving)
    represented, printed_endpoints = set(), {}
    if selected is not None:
        selected.validate_source(source)
        if sustain_selected(engraving):
            from .sustain_carriers import expectation
            # Reconstruct from external source bytes, with independent voice,
            # time, pitch, tie and string ownership checks.
            plan = expectation(source, engraving)
            represented = set(plan['represented_relation_ids'])
            _, notes = carrier_maps(plan)
            printed_endpoints = {key: row['carrier_id'] for key, row in notes.items()}
    hints = native_hints(source, engraving)
    ties = {r['relation_id']: r for r in source['relations'] if r['kind'] == 'tie'}
    expected = {key for key, relation in ties.items()
        if key not in represented and set(relation['event_ids']) & set(alignment.get('event_ids', ()))}
    explicit = selection(engraving) is not None
    aligned = {r['relation_id']: r for r in alignment['relations']}
    for graph in (visual, alignment):
        if selected is not None:
            observed = {r['relation_id']: r for r in graph['relations'] if r['kind'] == 'tie'}
            require(expected <= set(observed) <= (set(ties) - represented)
                and all(row.get('fragments') for row in observed.values()), 'TAB_TIE_REQUIRED_FRAGMENT')
        for row in graph['relations']:
            relation = ties.get(row['relation_id'])
            for fragment in row.get('fragments', ()):
                actual = fragment.get('tab_tie_contour')
                if selected is None or relation is None:
                    require(actual is None, 'TAB_TIE_UNSELECTED_CONTOUR')
                    continue
                require(all(row.get(k) == relation[k] for k in ('kind', 'event_ids', 'note_ids', 'voice_id')),
                    'TAB_TIE_SOURCE_RELATION_BINDING')
                reference = next((f for f in aligned.get(row['relation_id'], {}).get('fragments', ())
                    if f.get('fragment_id') == fragment.get('fragment_id')), None)
                require(reference is not None and reference.get('tab_tie_contour') == actual,
                    'TAB_TIE_ALIGNMENT_CONTOUR_BINDING')
                if not explicit and actual is None:
                    continue
                if not explicit:
                    require(any(p.get('repair') is not None for p in actual.get('paths', ())),
                        'TAB_TIE_UNCHANGED_FRAGMENT_HAS_REPAIR_DETAIL')
                validate_fragment(actual, relation, fragment, clean=graph.get('coordinate_space') != 'DEGRADED_PX',
                    native_hint=hints.get(relation['relation_id']), printed_endpoints=printed_endpoints)


def validate_repair_inventory(source, engraving, visual, metadata, staff):
    """External package check of the final marked paths, not an all-SVG replay."""
    from statistics import median
    from .contract import canonical_digest
    from score_data_generator.notation.tab_tie_placement import contour_selection, selection
    from score_data_generator.geometry.affine import Affine2D
    from score_data_generator.geometry.readability_paths import transformed_contours, penetration_witness, FLATTEN_ERROR_PX

    record = metadata.get('tab_tie_repair_markers')
    if selection(engraving) is not None:
        require(record is None, 'TAB_TIE_UNREQUESTED_SHARED_MARKERS')
        return
    targets = {}
    for row in visual['relations']:
        for fragment in row.get('fragments', ()):
            contour = fragment.get('tab_tie_contour')
            if contour is None:
                continue
            for path in contour['paths']:
                if path['repair'] is not None:
                    number = path['shape_number']
                    require(number not in targets, 'TAB_TIE_DUPLICATE_REPAIR_SHAPE')
                    targets[number] = (row['relation_id'], contour, path)
    require((record is not None) == bool(targets), 'TAB_TIE_REPAIR_MARKERS_REQUIRED')
    if record is None:
        return
    require(contour_selection(source, engraving) is not None and type(record) is dict
        and set(record) == {'final_svg_sha256','ribbons','frets'}
        and record['final_svg_sha256'] == metadata['final_svg_sha256'] and
        type(record['ribbons']) is list and len(record['ribbons']) == len(targets),
        'TAB_TIE_FINAL_MARKER_BINDING')
    from score_data_generator.geometry.frames import PageFrames
    frames = PageFrames(tuple(visual['svg_viewbox']), tuple(visual['raster_size'])).as_mapping()
    require(visual['coordinate_space'] == 'CLEAN_PX' and staff['coordinate_space'] == 'RASTER_PIXEL'
        and staff['page_id'] == visual['page_id'] and staff['frames'] == frames
        and staff['surfaces'] and all(surface['line_count'] == 6 and surface['page_id'] == visual['page_id']
            for surface in staff['surfaces']),
        'TAB_TIE_REPAIR_STAFF_FRAME')
    spacing = median(y for surface in staff['surfaces'] for x,y in surface['local_spacing_px'])
    require(spacing > 0 and isfinite(spacing), 'TAB_TIE_REPAIR_STAFF_SPACING')
    margin = max(.15, .025 * spacing)
    frets = record['frets']
    assignments = {a['note_id']: a['fret'] for a in source['tablature']['assignments']}
    objects = {o['source_svg_id']:o for o in visual['objects'] if o['class_key']=='tablature_fret'}
    digit_ink = {}
    for owner, row in frets.items():
        require(owner in assignments and owner in objects and row['fret'] == assignments[owner]
            and set(row) == {'fret','paths'} and row['paths'] and
            [p['shape_number'] for p in row['paths']] == objects[owner]['source_shape_numbers'],
            'TAB_TIE_REPAIR_FRET_OWNER')
        box = objects[owner]['geometry']['bbox_xyxy']
        ink = []
        for p in row['paths']:
            require(set(p) == {'shape_number','d','matrix'} and type(p['d']) is str and
                0 < len(p['d']) < 65536 and len(p['matrix']) == 6 and all(isfinite(v) for v in p['matrix']),
                'TAB_TIE_REPAIR_FRET_PATH')
            contours = transformed_contours(p['d'], Affine2D(*p['matrix']))
            require(contours and all(box[0]-FLATTEN_ERROR_PX <= x <= box[2]+FLATTEN_ERROR_PX and
                box[1]-FLATTEN_ERROR_PX <= y <= box[3]+FLATTEN_ERROR_PX for c in contours for x,y in c),
                'TAB_TIE_REPAIR_FRET_ENVELOPE')
            ink.append(contours)
        digit_ink[owner] = ink
    seen, used = set(), set()
    def contact(a,b):
        return penetration_witness(a,b,margin) or penetration_witness(b,a,margin)
    for marker in record['ribbons']:
        num = marker['shape_number']
        require(num in targets and num not in seen and set(marker)=={'relation_id','shape_number',
            'native_startid','native_endid','final_path_sha256','obstacle_ids'}, 'TAB_TIE_REPAIR_SHAPE_OWNER')
        seen.add(num)
        identity, contour, p = targets[num]
        require(marker['relation_id'] == identity and marker['final_path_sha256'] == canonical_digest(p)
            and marker['native_startid'] == contour['native_startid']
            and marker['native_endid'] == contour['native_endid'], 'TAB_TIE_FINAL_PATH_BINDING')
        matrix = Affine2D(*p['final_clean_matrix'])
        original = transformed_contours(p['repair']['original_path'], matrix)
        final = transformed_contours(p['actual_path'], matrix)
        obstacles = marker['obstacle_ids']
        require(obstacles and len(set(obstacles)) == len(obstacles)
            and set(obstacles) <= set(frets) and not set(obstacles) & set(contour['note_ids'])
            and not {'#'+k for k in obstacles} & {contour['native_startid'],contour['native_endid']},
            'TAB_TIE_REPAIR_OBSTACLE_OWNER')
        before = False
        for key in obstacles:
            used.add(key)
            for digit in digit_ink[key]:
                before |= bool(contact(original,digit))
                require(not contact(final,digit), 'TAB_TIE_REPAIR_FINAL_FRET_CONTACT')
        require(before, 'TAB_TIE_REPAIR_NO_ORIGINAL_FILL_CONTACT')
    require(seen == set(targets) and used == set(frets), 'TAB_TIE_REPAIR_MARKER_COMPLETENESS')
