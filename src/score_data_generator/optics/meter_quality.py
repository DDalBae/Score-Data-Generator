"""Digit-level observations using unchanged sparse clear-reference metrics."""
from .feature_quality import (METRICS, THRESHOLDS, prepare_pixel_reference,
    measure_pixel_reference, proxy_violations)
from .feature_pixels import linear_rgb


def observe_digits(plan, windows, encoded, *, stratum, reference=None):
    """Internal bound-plan adapter; public callers enter through Dataset only.

    Clean identity observations read actual pixels without resampling. Children
    require the independently decoded, same-map sparse reference supplied by the
    Dataset adapter. No stored PASS or observed child contributes to reference.
    """
    import numpy as np
    from score_data_generator.dataset.contract import require
    require(stratum in THRESHOLDS and THRESHOLDS[stratum] is not None, 'METER_OBSERVATION_STRATUM')
    rows = []
    for i, (anchor, window) in enumerate(zip(plan['anchors'], windows, strict=True)):
        row = {**anchor, 'target_box_px': window['target_box_px'], 'observed_pixels': 0}
        if window['status'] != 'WITHIN_BUDGET':
            metric = {'status': 'UNKNOWN', 'reason': window['status'],
                'core_pixels': 0, 'dark_pixels': 0, 'paper_pixels': 0, 'edge_pairs': 0,
                **{k: None for k in METRICS}}
        else:
            left, top, right, bottom = window['target_box_px']
            patch = encoded[top:bottom, left:right]
            if reference is None:
                yy, xx = np.mgrid[top:bottom, left:right]
                prepared = prepare_pixel_reference(anchor, linear_rgb(patch), xx + .5, yy + .5,
                    np.ones(xx.shape, dtype=bool))
            else:
                prepared = reference['patches'][i]['prepared']
            metric = measure_pixel_reference(prepared, patch)
            row['observed_pixels'] = window['pixels']
        violations = proxy_violations(metric, THRESHOLDS[stratum])
        status = ('UNKNOWN' if metric['status'] == 'UNKNOWN' else
            'DEGRADED' if violations else 'OBSERVED_WITHIN_PROXY_LIMITS')
        rows.append({**row, **metric, 'status': status, 'violations': violations})
    return rows


def aggregate_status(rows):
    statuses = {r['status'] for r in rows}
    if 'DEGRADED' in statuses:
        return 'DEGRADED'
    if not statuses or 'UNKNOWN' in statuses:
        return 'UNKNOWN'
    return 'OBSERVED_WITHIN_PROXY_LIMITS'
