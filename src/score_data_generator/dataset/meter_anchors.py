"""State-owned numeric meter envelopes, separate from event-owned features.

The public Dataset observer supplies admitted whole graphs. No fake event IDs,
user boxes or additional required system-start signatures enter this adapter.
"""
import math
from score_data_generator.notation.text_lanes import COMPACT_POLICIES

from .contract import canonical_digest, require

POLICY = 'meter-observation-v1'
MAX_SIGNATURES = 24
MAX_DIGITS = 48
MAX_ROI_PIXELS = 2048
MAX_PAGE_PIXELS = 98304
OWNER = ('source_svg_id', 'state_id', 'display_staff_id', 'measure_id',
    'measure_number', 'page_id', 'page_no', 'system_id', 'engraving_system_id',
    'native_system_number')
CARRIER_FIELDS = {*OWNER, 'kind', 'cautionary', 'notation_measure_number',
    'validation', 'observed_glyphs'}
DIGIT_FIELDS = {*OWNER, 'visual_id', 'class_key', 'source_shape_number',
    'semantic_event_ids', 'tone_ids', 'relation_ids', 'visibility', 'geometry',
    'notation_feature_keys', 'notation_role', 'ontology_id'}
COMPACT_DIGIT_FIELDS = {'source_node_number', 'source_parent_class',
    'native_obstacle_owner_id', 'primitive_sha256'}


def _meter_digit_fields(obj, *, compact):
    """Admit the compact reader's validated primitive provenance only in that style."""
    if not compact:
        require(set(obj) <= DIGIT_FIELDS, 'METER_OBSERVATION_DIGIT_FIELDS')
        return
    require(COMPACT_DIGIT_FIELDS <= set(obj) <= DIGIT_FIELDS | COMPACT_DIGIT_FIELDS,
        'METER_OBSERVATION_COMPACT_DIGIT_FIELDS')
    digest = obj['primitive_sha256']
    require(type(obj['source_node_number']) is int and obj['source_node_number'] > 0
        and type(obj['source_parent_class']) is str
        and 'meterSig' in obj['source_parent_class'].split()
        and obj['native_obstacle_owner_id'] == obj['source_svg_id']
        and type(digest) is str and len(digest) == 64
        and all(char in '0123456789abcdef' for char in digest),
        'METER_OBSERVATION_COMPACT_DIGIT_PROVENANCE')


def _index(rows, key):
    require(type(rows) is list and all(type(r) is dict and type(r.get(key)) is str
        and r[key] for r in rows), 'METER_OBSERVATION_IDS')
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), 'METER_OBSERVATION_DUPLICATE_ID')
    return result


def _box(obj, size):
    geometry = obj.get('geometry')
    require(type(geometry) is dict and geometry.get('frame') == 'CLEAN_PX'
        and geometry.get('kind') == 'conservative_envelope', 'METER_OBSERVATION_GEOMETRY')
    box = geometry.get('bbox_xyxy')
    require(type(box) is list and len(box) == 4
        and all(type(v) in (int, float) and math.isfinite(v) for v in box)
        and 0 <= box[0] < box[2] <= size[0] and 0 <= box[1] < box[3] <= size[1],
        'METER_OBSERVATION_BOX')
    return box


def _background(objects, box):
    # Only actual admitted staff/ledger line geometry, never inferred glyph ink.
    x0, y0, x1, y1 = box
    lines = []
    for obj in objects:
        if obj.get('class_key') not in {'staff_line', 'ledger_line'} or obj.get('visibility') != 'VISIBLE':
            continue
        g = obj['geometry']
        if g.get('kind') != 'polyline':
            continue
        a, b, c, d = g['bbox_xyxy']
        if a >= x1 + 2 or c <= x0 - 2 or b >= y1 + 2 or d <= y0 - 2:
            continue
        stroke, points = g.get('stroke_width_upper_bound_px'), g.get('points')
        require(type(stroke) in (int, float) and math.isfinite(stroke) and 0 < stroke <= 8
            and type(points) is list and 2 <= len(points) <= 64
            and all(type(p) is list and len(p) == 2 and all(type(v) in (int, float)
                and math.isfinite(v) for v in p) for p in points), 'METER_OBSERVATION_STAFF_GEOMETRY')
        lines.append({'visual_id': obj['visual_id'], 'points': points, 'radius_px': stroke / 2 + .75})
    require(len(lines) <= 64, 'METER_OBSERVATION_BACKGROUND_BUDGET')
    return sorted(lines, key=lambda r: r['visual_id'])


def build_meter_plan(source, visual, alignment, *, clean_image_sha256):
    """Bind each actual occurrence/digit to source state, carrier and alignment."""
    require(type(source) is type(visual) is type(alignment) is dict, 'METER_OBSERVATION_GRAPHS')
    require(visual.get('source') == 'actual_final_svg' and visual.get('coordinate_space') == 'CLEAN_PX'
        and visual.get('score_id') == source.get('score_id')
        and visual.get('page_id') == alignment.get('page_id'), 'METER_OBSERVATION_SOURCE_FRAME')
    size = visual.get('raster_size')
    require(type(size) is list and len(size) == 2 and all(type(n) is int and 0 < n <= 16000 for n in size),
        'METER_OBSERVATION_SIZE')
    require(type(clean_image_sha256) is str and len(clean_image_sha256) == 64
        and all(c in '0123456789abcdef' for c in clean_image_sha256), 'METER_OBSERVATION_IMAGE_HASH')
    states = _index(source.get('state_timeline'), 'state_id')
    staves = _index(source.get('staves'), 'staff_id')
    objects = _index(visual.get('objects'), 'visual_id')
    links = _index(alignment.get('links'), 'visual_id')
    body = {'policy': POLICY, 'source_sha256': canonical_digest(source),
        'source_visual_sha256': canonical_digest(visual), 'alignment_sha256': canonical_digest(alignment),
        'clean_image_sha256': clean_image_sha256, 'source_frame_size': size,
        'limits': {'signatures': MAX_SIGNATURES, 'digits': MAX_DIGITS,
            'roi_pixels': MAX_ROI_PIXELS, 'page_pixels': MAX_PAGE_PIXELS},
        'selection': 'actual_before_courtesy_then_measure_staff_shape',
        'signatures': [], 'anchors': [], 'unselected': []}
    scope = (source.get('family') in {'piano_grand_staff', 'lead_sheet'}
        and len(staves) in (1, 2) and visual.get('view_id') == 'full_score'
        and not source.get('view_projection'))
    for s in states.values():
        require(type(s.get('meter_count')) is int and type(s.get('meter_unit')) is int
            and type(s.get('measure_index')) is int and s.get('staff_id') in staves,
            'METER_OBSERVATION_STATE_SCALARS')
        scope &= ((s['meter_count'], s['meter_unit']) in {(3, 4), (4, 4)}
            and s.get('meter_display') == 'numeric'
            and s.get('onset') == {'numerator': 0, 'denominator': 1})
    if not scope:
        body.update(status='OUT_OF_SCOPE', reason='FULL_SCORE_NUMERIC_3_4_OR_4_4_BAR_START_ONLY')
        return {**body, 'plan_sha256': canonical_digest(body)}
    carriers = visual.get('notation_states')
    require(type(carriers) is list and all(type(r) is dict for r in carriers), 'METER_OBSERVATION_CARRIERS')
    carriers = [r for r in carriers if r.get('kind') == 'meterSig']
    _index(carriers, 'source_svg_id')
    digits = [o for o in objects.values() if o.get('class_key', '').startswith('meter_')]
    compact = visual.get('text_lanes', {}).get('policy', {}).get('policy_id') in COMPACT_POLICIES
    require(all(type(o.get('source_shape_number')) is int and o['source_shape_number'] > 0 for o in digits)
        and len({o['source_shape_number'] for o in digits}) == len(digits), 'METER_OBSERVATION_SHAPE_IDS')
    required = set()
    for staff in staves:
        previous = None
        for s in sorted((s for s in states.values() if s['staff_id'] == staff), key=lambda s: s['measure_index']):
            meter = (s['meter_count'], s['meter_unit'])
            if meter != previous:
                required.add((staff, s['measure_index']))
            previous = meter
    actual, courtesy, claimed, signatures, positions = set(), set(), set(), [], []
    staff_order = {staff: i for i, staff in enumerate(staves)}
    measures = {m['number']: m['measure_id'] for m in source['measures']}
    for carrier in carriers:
        require(set(carrier) == CARRIER_FIELDS and carrier.get('state_id') in states,
            'METER_OBSERVATION_CARRIER_FIELDS')
        state = states[carrier['state_id']]
        number, physical, caution = carrier['notation_measure_number'], carrier['measure_number'], carrier['cautionary']
        require(type(number) is int and type(physical) is int and type(caution) is bool
            and physical in measures and physical == number - int(caution)
            and carrier['measure_id'] == measures[physical], 'METER_OBSERVATION_MEASURE')
        staff = carrier['display_staff_id']
        active = [s for s in states.values() if s['staff_id'] == staff and s['measure_index'] <= number]
        require(active and max(active, key=lambda s: s['measure_index'])['state_id'] == state['state_id']
            and state['staff_id'] == staff and carrier['validation'] == 'PASSED'
            and carrier['page_id'] == visual['page_id'] and type(carrier['page_no']) is int
            and carrier['page_no'] == visual['page_no']
            and type(carrier['native_system_number']) is int and carrier['native_system_number'] > 0
            and all(type(carrier[k]) is str and carrier[k] for k in
                ('system_id', 'engraving_system_id', 'source_svg_id')), 'METER_OBSERVATION_STATE_OWNER')
        require(not caution or (staff, number) in required and number > 1, 'METER_OBSERVATION_COURTESY')
        if caution:
            require((staff, number) not in courtesy, 'METER_OBSERVATION_DUPLICATE_COURTESY')
            courtesy.add((staff, number))
        if not caution:
            require((staff, number) not in actual, 'METER_OBSERVATION_DUPLICATE_ACTUAL')
            actual.add((staff, number))
        positions.append((physical, staff_order[staff], int(caution)))
        values = [state['meter_count'], state['meter_unit']]
        owned = [o for o in digits if o['source_svg_id'] == carrier['source_svg_id']]
        require(carrier['observed_glyphs'] == [f'E08{v:X}' for v in values]
            and len(owned) == 2 and [o['class_key'] for o in owned] == [f'meter_digit_{v}' for v in values]
            and [o['source_shape_number'] for o in owned] == sorted(o['source_shape_number'] for o in owned),
            'METER_OBSERVATION_DIGIT_ORDER')
        boxes = []
        for obj in owned:
            link = links.get(obj['visual_id'])
            _meter_digit_fields(obj, compact=compact)
            require(link is not None
                and all(obj.get(k) == carrier[k] == link.get(k) for k in OWNER)
                and link.get('ownership_validation') == 'PASSED'
                and not any(obj.get(k) for k in ('semantic_event_ids', 'tone_ids', 'relation_ids'))
                and not any(link.get(k) for k in ('event_ids', 'note_ids', 'relation_ids'))
                and obj.get('visibility') == 'VISIBLE', 'METER_OBSERVATION_DIGIT_OWNER')
            boxes.append(_box(obj, size))
            claimed.add(obj['visual_id'])
        require(boxes[0][1] + boxes[0][3] < boxes[1][1] + boxes[1][3], 'METER_OBSERVATION_NUMERATOR_ABOVE_DENOMINATOR')
        binding = {**{k: carrier[k] for k in OWNER}, 'semantic_staff_id': state['staff_id'],
            'source_id': source['score_id'], 'view_id': visual['view_id'],
            'notation_measure_number': number, 'occurrence': 'courtesy' if caution else 'actual',
            'expected_meter': values, 'digit_visual_ids': [o['visual_id'] for o in owned],
            'digit_shape_numbers': [o['source_shape_number'] for o in owned]}
        signature = {'signature_id': 'meter-' + canonical_digest(binding)[:24], **binding, 'digits': []}
        for i, (obj, box) in enumerate(zip(owned, boxes, strict=True)):
            anchor = {'family': 'meter_digit', 'role': ('numerator', 'denominator')[i],
                'value': values[i], 'signature_id': signature['signature_id'],
                'visual_id': obj['visual_id'], 'source_shape_number': obj['source_shape_number'],
                'source_box_px': box, 'background_lines': _background(list(objects.values()), box)}
            anchor['anchor_id'] = 'meter-digit-' + canonical_digest(anchor)[:24]
            signature['digits'].append(anchor)
        signatures.append(signature)
    # Only actual measures present on this admitted page impose required carriers.
    page_measures = {o.get('measure_number') for o in objects.values()}
    require({k for k in required if k[1] in page_measures} <= actual
        and claimed == {o['visual_id'] for o in digits}, 'METER_OBSERVATION_REQUIRED_ACTUAL')
    require(positions == sorted(positions), 'METER_OBSERVATION_CARRIER_ORDER')
    order = {staff: i for i, staff in enumerate(staves)}
    signatures.sort(key=lambda s: (s['occurrence'] == 'courtesy', s['notation_measure_number'],
        order[s['display_staff_id']], s['digit_shape_numbers']))
    body['signatures'] = [{k: v for k, v in s.items() if k != 'digits'} for s in signatures[:MAX_SIGNATURES]]
    body['anchors'] = [a for s in signatures[:MAX_SIGNATURES] for a in s['digits']]
    body['unselected'] = [{**{k: v for k, v in s.items() if k != 'digits'},
        'status': 'UNKNOWN', 'reason': 'UNSELECTED_SIGNATURE_BUDGET'} for s in signatures[MAX_SIGNATURES:]]
    body.update(status='BOUND', source_signatures=len(signatures), selected_signatures=len(body['signatures']))
    return {**body, 'plan_sha256': canonical_digest(body)}
