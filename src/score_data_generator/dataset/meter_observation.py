"""Public read-only Dataset meter observation and exact independent replay."""
from collections import Counter
import math

from score_data_generator.contracts import canonical_json_bytes
from .contract import canonical_digest, require
from .meter_anchors import build_meter_plan, POLICY, MAX_ROI_PIXELS, MAX_PAGE_PIXELS, OWNER


def _windows(plan, transform):
    from score_data_generator.optics.feature_anchors import envelope_window
    windows = []
    for anchor in plan['anchors']:
        if transform is not None:
            window = envelope_window(transform, anchor['anchor_id'], anchor['source_box_px'])
        else:
            x0, y0, x1, y1 = anchor['source_box_px']
            w, h = plan['source_frame_size']
            box = [max(0, math.floor(x0 - 2)), max(0, math.floor(y0 - 2)),
                min(w, math.ceil(x1 + 2)), min(h, math.ceil(y1 + 2))]
            pixels = (box[2] - box[0]) * (box[3] - box[1])
            window = {'anchor_id': anchor['anchor_id'], 'target_box_px': box,
                'pixels': pixels, 'status': 'WITHIN_BUDGET' if 0 < pixels <= MAX_ROI_PIXELS
                    else 'UNKNOWN_ROI_PIXEL_BUDGET'}
        windows.append(window)
    require(sum(w['pixels'] for w in windows if w['status'] == 'WITHIN_BUDGET') <= MAX_PAGE_PIXELS,
        'METER_OBSERVATION_PAGE_PIXEL_BUDGET')
    return windows


def _child_binding(clean, child, plan, *, engraving=None):
    from .state_display import selected, validate_capture_carriers
    if selected(engraving):
        validate_capture_carriers(child['visual'], clean['visual'], engraving=engraving,
            transform=child['transform'], prefix='METER_OBSERVATION_CHILD')
    else:
        require(clean['visual']['notation_states'] == child['visual']['notation_states'],
            'METER_OBSERVATION_CHILD_STATES')
    original = {o['visual_id']: o for o in clean['visual']['objects'] if o['class_key'].startswith('meter_')}
    current = {o['visual_id']: o for o in child['visual']['objects'] if o['class_key'].startswith('meter_')}
    require(set(original) == set(current), 'METER_OBSERVATION_CHILD_DIGITS')
    for identity, obj in current.items():
        require(all(canonical_json_bytes(obj.get(k)) == canonical_json_bytes(original[identity].get(k))
            for k in (*OWNER, 'class_key', 'source_shape_number', 'semantic_event_ids', 'tone_ids', 'relation_ids')),
            'METER_OBSERVATION_CHILD_OWNER')


def observe_meter(dataset, sample_id):
    """Read actual package graphs/pixels and bind them before measuring digits.

    `dataset` is a public Dataset reader, not a caller-supplied graph/box. Existing
    graph, geometry, mask and small-feature gates run normally and remain intact.
    """
    from .reader import Dataset
    require(isinstance(dataset, Dataset) and type(sample_id) is str and sample_id in dataset.by_id,
        'METER_OBSERVATION_SAMPLE')
    row = dataset.by_id[sample_id]
    sample = dataset.load_sample(sample_id, decode_images=True)
    clean_row = dataset.by_id[row['clean_parent_id']]
    require(all(row[k] == clean_row[k] for k in ('parent_id', 'font_id', 'page_id', 'page_no'))
        and row.get('view_id') == clean_row.get('view_id'), 'METER_OBSERVATION_PARENT')
    clean = sample if row['sample_id'] == row['clean_parent_id'] else dataset.load_sample(row['clean_parent_id'], decode_images=True)
    plan = build_meter_plan(clean['semantic'], clean['visual'], clean['alignment'],
        clean_image_sha256=clean['image_sha256'])
    binding = {k: sample[k] for k in ('sample_id', 'parent_id', 'clean_parent_id', 'font_id', 'page_id', 'page_no')}
    binding.update(package_id=dataset.manifest['package_id'], view_id=row.get('view_id', 'full_score'),
        source_sha256=canonical_digest(sample['semantic']), image_sha256=sample['image_sha256'],
        clean_image_sha256=clean['image_sha256'], visual_sha256=canonical_digest(sample['visual']),
        alignment_sha256=canonical_digest(sample['alignment']),
        map_sha256=canonical_digest(sample['transform']['transform']) if sample['transform'] else None,
        capture_sha256=canonical_digest(sample['transform']) if sample['transform'] else None)
    body = {'policy': POLICY, 'binding': binding, 'plan': plan,
        'recognition': 'NOT_COMPUTED', 'exact_visible_ink': 'NOT_COMPUTED',
        'scope': 'source_state_bound_envelope_pixel_proxy_not_OCR_or_exact_ink',
        'digits': [], 'signatures': [], 'groups': [], 'unselected': plan['unselected']}
    if plan['status'] == 'OUT_OF_SCOPE':
        body.update(status='OUT_OF_SCOPE', reason=plan['reason'])
        return {**body, 'report_sha256': canonical_digest(body)}
    from score_data_generator.optics.feature_quality import THRESHOLDS
    from score_data_generator.optics.meter_quality import observe_digits, aggregate_status
    transform, reference, stratum = None, None, 'easy'
    if sample['transform']:
        render = dataset.index.render(clean_row)
        _child_binding(clean, sample, plan,
            engraving=dataset.json(render['engraving']) if 'engraving' in render else None)
        from score_data_generator.geometry.page_map import page_map_from_mapping
        try:
            transform = page_map_from_mapping(sample['transform']['transform'])
        except ValueError:
            body.update(status='OUT_OF_SCOPE', reason='SUPPORTED_SHEET_OR_RADIAL_MAP_REQUIRED')
            return {**body, 'report_sha256': canonical_digest(body)}
        stratum = sample['transform'].get('stratum')
        if stratum not in THRESHOLDS or THRESHOLDS[stratum] is None:
            body.update(status='OUT_OF_SCOPE', reason='CALIBRATED_PROXY_STRATUM_REQUIRED')
            return {**body, 'report_sha256': canonical_digest(body)}
    windows = _windows(plan, transform)
    if transform is not None:
        from .feature_reference import independent_sparse_reference
        reference = independent_sparse_reference(dataset, clean_row['roles']['image'],
            clean_row['raster_size'], transform, plan, windows)
    rows = observe_digits(plan, windows, sample['image'], stratum=stratum, reference=reference)
    signatures = []
    for signature in plan['signatures']:
        local = [r for r in rows if r['signature_id'] == signature['signature_id']]
        signatures.append({**signature, 'status': aggregate_status(local),
            'digit_statuses': {r['role']: r['status'] for r in local}})
    groups = []
    for staff in sorted({s['display_staff_id'] for s in signatures}):
        for occurrence in ('actual', 'courtesy'):
            local = [s for s in signatures if s['display_staff_id'] == staff and s['occurrence'] == occurrence]
            groups.append({'staff_id': staff, 'occurrence': occurrence, 'signatures': len(local),
                'statuses': dict(Counter(s['status'] for s in local))})
    body.update(status=aggregate_status([*signatures, *plan['unselected']]), stratum=stratum,
        thresholds=THRESHOLDS[stratum], digits=rows, signatures=signatures, groups=groups,
        work_bound={'selected_signatures': len(signatures), 'selected_digits': len(rows),
            'unselected_signatures': len(plan['unselected']),
            'reference_pixels': sum(r['observed_pixels'] for r in rows),
            'unknown_digits': sum(r['status'] == 'UNKNOWN' for r in rows),
            'over_budget_digits': sum(r['reason'] == 'UNKNOWN_ROI_PIXEL_BUDGET' for r in rows),
            **plan['limits']})
    return {**body, 'report_sha256': canonical_digest(body)}


def verify_meter_observation(dataset, sample_id, report):
    """Fresh decoding and full canonical field comparison, including resealed claims."""
    actual = observe_meter(dataset, sample_id)
    require(canonical_json_bytes(report) == canonical_json_bytes(actual), 'METER_OBSERVATION_PIXEL_REPLAY')
    return actual
