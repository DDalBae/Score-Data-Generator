"""Observed surface normals, final staff metrics and stain/ink intersections."""
from __future__ import annotations
import io
import math
from statistics import median


def measure_paper_capture(clean_staff, transported_staff, visual, transported_visual, transform, result):
    import numpy as np
    from PIL import Image
    mesh = transform.surface
    normals = []
    for j in range(mesh.rows):
        for i in range(mesh.cols):
            for a, b in ((0.7, 0.3), (0.3, 0.7)):
                _, gx, gy = mesh.values((i + a) * mesh.dx, (j + b) * mesh.dy)
                px, py = getattr(transform, 'projection_xy', (0.0, mesh.projection))
                n = (-gx, -gy, 1 + px * gx + py * gy)
                length = math.sqrt(sum((v * v for v in n)))
                normals.append(tuple((v / length for v in n)))
    spans = []
    for row in transported_staff['surfaces']:
        frames = row['metric_frames_px']
        spacing = [f['normal_projected_spacing_px'] for f in frames]
        angles = [math.atan2(f['tangent_unit'][1], f['tangent_unit'][0]) for f in frames]
        if not spacing or min(spacing) <= 0:
            raise ValueError('PAPER_CAPTURE_ACTUAL_STAFF_ORDER')
        spans.append({'surface_id': row['surface_id'], 'line_count': len(row['ordered_line_curves_px']), 'spacing_min_median_max_px': [min(spacing), median(spacing), max(spacing)], 'direction_range_degrees': math.degrees(max(angles) - min(angles)), 'clipping': row['page_clipping']})
    with Image.open(io.BytesIO(result.support_pngs['liquid_effect_support'])) as image:
        field = np.asarray(image)
    intersections = {}
    symbol_spans = []

    def boxes(row):
        if not isinstance(row, dict):
            return []
        box = row.get('geometry', {}).get('bbox_xyxy')
        return ([box] if box else []) + [b for f in row.get('fragments', []) for b in boxes(f)]
    for kind, rows in (('objects', transported_visual.get('objects', [])),):
        affected, count = (0, 0)
        for row in rows:
            regions = boxes(row)
            if not regions:
                continue
            count += 1
            hit = False
            for box in regions:
                x0, y0 = (max(0, math.floor(box[0])), max(0, math.floor(box[1])))
                x1, y1 = (min(mesh.width, math.ceil(box[2])), min(mesh.height, math.ceil(box[3])))
                hit |= x1 > x0 and y1 > y0 and bool(np.any(field[y0:y1, x0:x1] > 0))
                if row.get('class_key', '').startswith('notehead') or row.get('class_key') == 'tablature_fret':
                    symbol_spans.append(min(box[2] - box[0], box[3] - box[1]))
            affected += int(hit)
        intersections[kind] = {'boxes_tested': count, 'boxes_intersecting_liquid_support': affected}
    network = result.metadata['crease_network']
    signs = {'mountain': sum((r[5] > 0 for r in network)), 'valley': sum((r[5] < 0 for r in network))}
    hubs = {(r[0], r[1]) for r in network}
    deep = {}
    if getattr(transform, 'kind', None) == 'paper_uv_deep_residual_spline_v1':
        from .deep_quality import measure_deep_geometry
        deep['deep_geometry'] = measure_deep_geometry(clean_staff, transform)
    return {'status': 'MEASURED', 'measurement_frame': 'FINAL_FITTED_DEGRADED_RASTER_PIXEL', **deep, 'spline_cell_count': mesh.cols * mesh.rows, 'crease_segment_count': len(network), 'shared_center_crossing_branch_hubs': len(hubs), 'crease_sign_counts': signs, 'direction_bins_30_degrees': sorted({int(r[2] % math.pi / (math.pi / 6)) for r in network}), 'sampled_actual_normal_axis_min_max': [[min((n[k] for n in normals)), max((n[k] for n in normals))] for k in range(3)], 'normal_observation_scope': 'two_actual_derivative_samples_per_spline_cell_diagnostic_not_admission_bound', 'actual_staff_surface_count': len(spans), 'surfaces': spans, 'actual_notehead_or_tab_envelope_min_span_px': min(symbol_spans, default=None), 'symbol_size_scope': 'forward_envelope_minor_axis_not_exact_ink_or_visibility', 'clipped_staff_surface_count': sum((r['clipping'] != 'NONE' for r in spans)), 'global_validity': transform.as_mapping()['proof'], 'liquid_support_pixels': int((field > 0).sum()), 'liquid_region_intersections': intersections, 'region_intersection_scope': 'conservative_bbox_support_overlap_not_visible_ink_fraction', 'source_uv_actual_ink_intersections': result.metadata['parameters']['paper_surface_and_liquid']['source_uv_observations'], 'visible_staff_ink': 'NOT_COMPUTED', 'rendered_staff_contribution': 'NOT_COMPUTED'}
