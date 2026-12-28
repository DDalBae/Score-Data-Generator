"""Replay the displayed pitch and ledger strokes of a selected instrumental clef."""

from math import dist

from .contract import require
from score_data_generator.geometry.ledger_alignment import align_ledger_ink
from score_data_generator.geometry.pitch_alignment import expected_staff_step, PITCH_TOLERANCE_STAFF_SPACES
from score_data_generator.geometry.staff import StaffSurface, staff_coordinate
from score_data_generator.notation.register_reading import check_readings


def _tones(source, engraving, page, selected):
    from score_data_generator.notation.beat_repeats import represented_event_ids as beats
    from score_data_generator.notation.measure_repeats import represented_event_ids as measures
    local = {n for s in engraving['systems'] if s['page_number'] == page for n in s['measure_numbers']}
    omitted = beats(source, engraving) | measures(source, engraving)
    events = {e['event_id']: e for e in source['events']
              if e['display_staff_id'] in selected and e['measure_index'] in local and e['event_id'] not in omitted}
    result = {n['note_id']: (e, n, None, None) for e in events.values() for n in e['notes']}
    for group in source.get('grace_groups', ()):
        event = events.get(group['anchor_event_id'])
        if event:
            for order, note in enumerate(group['notes']):
                require(note['note_id'] not in result, 'STAFF_READING_DUPLICATE_TONE')
                result[note['note_id']] = event, note, group['group_id'], order
    return result


def _heads(source, engraving, visual, staff, surfaces, selected):
    from score_data_generator.notation.sustain_carriers import allocate, carrier_maps
    tones = _tones(source, engraving, visual['page_no'], selected)
    events, notes = carrier_maps(allocate(source, engraving))
    measures = {m['number']: m['measure_id'] for m in source['measures']}
    shapes = {o['visual_id']: o for o in visual['objects']}
    rows = [r for r in staff['notehead_staff_alignment'] if r['display_staff_id'] in selected]
    require(len(rows) == len(tones) and {r['tone_id'] for r in rows} == set(tones), 'STAFF_READING_TONES')
    for row in rows:
        key = row['tone_id']
        event, note, grace, order = tones[key]
        identity = event['event_id']
        obj = shapes.get(row['visual_id'])
        require(obj and obj['class_key'].startswith('notehead_') and row['event_id'] == identity
                and obj['tone_ids'] == (notes[key]['note_ids'] if key in notes else [key])
                and obj['semantic_event_ids'] == (events[identity]['event_ids'] if identity in events else [identity])
                and (row.get('grace_group_id'), row.get('grace_order')) == (grace, order)
                and row['measure_id'] == obj['measure_id'] == measures[event['measure_index']]
                and obj['page_id'] == row['page_id'] == visual['page_id']
                and obj['system_id'] == row['system_id']
                and all(row[k] == obj[k] == event[k] for k in ('voice_id', 'semantic_staff_id', 'display_staff_id')),
                'STAFF_READING_HEAD_OWNER')
        surface = surfaces.get(row['staff_coordinate']['staff_surface_id'])
        sid = event['display_staff_id']
        require(surface and surface.display_staff_id == sid and surface.line_count == 5
                and surface.system_id == row['system_id'] and surface.page_id == visual['page_id']
                and row['measure_id'] in surface.source_measure_ids, 'STAFF_READING_SURFACE')
        left, top, right, bottom = obj['geometry']['bbox_xyxy']
        center = ((left + right) / 2, (top + bottom) / 2)
        require(obj['geometry'].get('frame') == 'CLEAN_PX' and dist(center, row['center_px']) <= 1e-6, 'STAFF_READING_HEAD_CENTER')
        position = staff_coordinate(surface, center, stationary_endpoints_only=True)
        require(position['status'] == 'VALID' and all(position[k] == row['staff_coordinate'].get(k)
                for k in ('status', 'display_staff_id', 'continuous_staff_step_above_center',
                          'nearest_staff_step_above_center', 'local_spacing_px')), 'STAFF_READING_DOMAIN')
        clef = selected[sid]
        context = dict(clef_shape=clef[0], clef_line=int(clef[1]), written_pitch_is_display_pitch=True)
        step = expected_staff_step(note['written_pitch'], context)
        actual = position['continuous_staff_step_above_center']
        gap = abs(actual - step) / 2
        pitch = row['pitch_geometry']
        require(gap <= PITCH_TOLERANCE_STAFF_SPACES and pitch['expected_staff_step'] == step
                and pitch['written_pitch'] == note['written_pitch']
                and abs(pitch['observed_staff_step'] - actual) <= 1e-7
                and abs(pitch['error_staff_spaces'] - gap) <= 1e-7
                and pitch['tolerance_staff_spaces'] == PITCH_TOLERANCE_STAFF_SPACES
                and all(pitch['notation_context'][k] == v for k, v in context.items()), 'STAFF_READING_PITCH')
    return rows


def validate_clean(source, engraving, visual, staff):
    """Derive every required support from a written leaf, including grace anchors."""
    selected = check_readings(source)
    if not selected:
        return {}
    surfaces = {s['surface_id']: StaffSurface(**s) for s in staff['surfaces']}
    require(len(surfaces) == len(staff['surfaces']), 'STAFF_READING_DUPLICATE_SURFACE')
    heads = _heads(source, engraving, visual, staff, surfaces, selected)
    from score_data_generator.geometry.harmonic_reference import touch_ledger_ownership
    references = touch_ledger_ownership(source, visual)
    # A displaced rest, cue or harmonic touch has a distinct geometry owner.
    rests = {e['event_id'] for e in source['events'] if e['kind'] in ('rest', 'mrest')}
    strokes = [o for o in visual['objects'] if o['class_key'] == 'ledger_line'
               and o['display_staff_id'] in selected and o['visual_id'] not in references
               and o.get('owner_kind') != 'printed_reference' and not rests.intersection(o['semantic_event_ids'])]
    replay = align_ledger_ink(dict(coordinate_space=visual['coordinate_space'], objects=strokes),
                              heads, list(surfaces.values()), visual['raster_size'])
    ledger = staff['ledger_alignment']
    require(ledger['coordinate_space'] == 'CLEAN_PX', 'STAFF_READING_LEDGER_FRAME')
    for key in ('note_links', 'unique_ink'):
        saved = [r for r in ledger[key] if r['display_staff_id'] in selected and r.get('ink_role') != 'rest_support']
        require(replay[key] == saved, 'STAFF_READING_LEDGER_' + key.upper())
    return selected


def _capture_heads(selected, clean, original, captured, visual, replay):
    # Map validation checks each captured point against its clean reference.
    # Bind that reference and the actual engraved carrier to the same tone here.
    before = {r['tone_id']: r for r in clean['notehead_staff_alignment']
              if r['display_staff_id'] in selected}
    after = [r for r in captured['notehead_staff_alignment'] if r['display_staff_id'] in selected]
    require(len(after) == len(before) and {r['tone_id'] for r in after} == set(before),
            'STAFF_READING_CHILD_TONES')
    keys = ('event_id', 'voice_id', 'semantic_staff_id', 'display_staff_id', 'measure_id',
            'visual_id', 'grace_group_id', 'grace_order', 'pitch_geometry')
    for row in after:
        parent = before[row['tone_id']]
        require(all(row.get(k) == parent.get(k) for k in keys)
                and row['clean_center_px'] == parent['center_px']
                and row['clean_staff_coordinate'] == parent['staff_coordinate']
                and row['pitch_geometry_frame'] == 'inverse_pullback_to_verified_clean_notehead',
                'STAFF_READING_CHILD_HEAD_OWNER')
    # One glyph may represent several consecutive held leaves.
    shapes = {r['visual_id'] for r in before.values()}
    clean_heads = {o['visual_id']: o for o in original['objects'] if o['visual_id'] in shapes}
    children = [o for o in visual['objects'] if o['visual_id'] in shapes]
    require(len(children) == len(shapes) and {o['visual_id'] for o in children} == shapes,
            'STAFF_READING_CHILD_HEAD_COUNT')
    for head in children:
        owner = clean_heads[head['visual_id']]
        require(all(head[k] == owner[k] for k in ('class_key', 'voice_id', 'display_staff_id',
                'semantic_staff_id', 'semantic_event_ids', 'tone_ids', 'measure_id', 'page_id', 'system_id')),
                'STAFF_READING_CHILD_HEAD_CARRIER')
        replay.validate(owner['geometry'], head['geometry'], prefix='STAFF_READING_CHILD_HEAD_SHAPE')


def validate_capture(selected, clean, original, captured, visual, transform, capture_map):
    """Require the same connections and transport each physical stroke only once."""
    from .primitive_transport import PrimitiveTransport
    replay = PrimitiveTransport(transform['transform'], page_map=capture_map,
                                legacy_paper=True, conservative_clean_bbox=True)
    _capture_heads(selected, clean, original, captured, visual, replay)
    parent = clean['ledger_alignment']
    child = captured['ledger_alignment']
    frame = 'inverse_pullback_to_verified_clean_staff'
    require(child.get('coordinate_space') == 'DEGRADED_PX' and child.get('staff_step_frame') == frame,
            'STAFF_READING_CHILD_FRAME')
    objects = {o['visual_id']: o for o in visual['objects'] if o['class_key'] == 'ledger_line'}
    for key in ('note_links', 'unique_ink'):
        before = [p for p in parent[key] if p['display_staff_id'] in selected]
        after = [p for p in child[key] if p['display_staff_id'] in selected]
        require(len(before) == len(after), 'STAFF_READING_CHILD_MEMBERSHIP')
        for a, b in zip(before, after, strict=True):
            expected = dict(a, staff_step_frame=frame)
            if key == 'unique_ink':
                obj = objects.get(a['visual_id'])
                require(obj and obj['geometry'] == b['geometry'] and obj['display_staff_id'] == a['display_staff_id'],
                        'STAFF_READING_CHILD_STROKE')
                replay.validate(a['geometry'], b['geometry'], prefix='STAFF_READING_CHILD_INK')
                expected['geometry'] = b['geometry']
                expected['clean_x_extent_px'] = expected.pop('x_extent_px')
            require(b == expected, 'STAFF_READING_CHILD_LINK')
