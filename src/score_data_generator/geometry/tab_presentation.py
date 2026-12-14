"""Actual clean-frame TAB spacing; no renderer or persisted PASS authority."""
from fractions import Fraction
from statistics import median
from math import isfinite


def measure(semantic, engraving, visual, staff):
    selection = engraving.get('page_layout', {}).get('tab_presentation')
    if selection is None:
        return None
    from score_data_generator.notation.tab_presentation import TabPresentation
    wanted = Fraction(*TabPresentation.from_mapping(selection).line_gap_ratio)
    if (semantic.get('tablature', {}).get('view_kind') != 'tablature'
            or visual.get('coordinate_space') != 'CLEAN_PX'
            or staff.get('coordinate_space') != 'RASTER_PIXEL'
            or staff.get('frames', {}).get('raster_size') != visual.get('raster_size')):
        raise ValueError('TAB_PRESENTATION_CLEAN_FRAME_SCOPE')
    width = visual['raster_size'][0]
    unit = 18 * width / engraving['page_width']
    gaps = []
    for surface in staff['surfaces']:
        lines = surface['ordered_line_curves_px']
        if len(lines) != 6:
            raise ValueError('TAB_PRESENTATION_SIX_LINES_REQUIRED')
        for a, b in zip(lines, lines[1:]):
            if len(a) != len(b) or any(abs(p[0] - q[0]) > 1e-7 for p, q in zip(a, b)):
                raise ValueError('TAB_PRESENTATION_LINE_FRAME')
            gaps.extend(q[1] - p[1] for p, q in zip(a, b))
    frets = [r['geometry']['bbox_xyxy'] for r in visual['text_regions'] if r['role'] == 'tablature_fret']
    if not gaps or not frets or min(gaps) <= 0:
        raise ValueError('TAB_PRESENTATION_REQUIRED_GEOMETRY_UNOBSERVED')
    heights = [b[3] - b[1] for b in frets]
    # The native percentage datatype quantizes staff size. This prospective
    # 0.02 ordinary-space tolerance is fixed before any selected native output.
    if max(abs(g / unit - float(wanted)) for g in gaps) > .02:
        raise ValueError('TAB_PRESENTATION_ACTUAL_LINE_GAP')
    # Preserve the measured existing fret minimum (8.56 at unit 7.2),
    # independently of the selected six-line spacing. No native box proxy.
    if min(heights) + 1e-7 < unit * (107 / 90):
        raise ValueError('TAB_PRESENTATION_READABLE_FRET_HEIGHT')
    compact = _compact_measurement(engraving, visual, staff)
    return dict(**compact, policy_id=selection['policy_id'], frame='CLEAN_PX',
        standard_staff_space_px=unit, requested_gap_ratio=list(selection['line_gap_ratio']),
        actual_gap_px=[min(gaps), median(gaps), max(gaps)],
        fret_height_px=[min(heights), median(heights), max(heights)],
        scope='actual line coordinates and glyph envelopes; exact ink and human readability NOT_COMPUTED')


def _compact_measurement(engraving, visual, staff):
    """Recompute selected compact constraints from final portable geometry."""
    from score_data_generator.notation.tab_presentation import compact_system_gap
    gap = compact_system_gap(engraving, visual['raster_size'][0])
    if gap is None:
        return {}
    def box(value):
        if (type(value) not in (list, tuple) or len(value) != 4
                or any(type(v) not in (int, float) or not isfinite(v) for v in value)
                or value[0] > value[2] or value[1] > value[3]):
            raise ValueError('TAB_PRESENTATION_FINITE_GEOMETRY')
        return value
    systems = {}
    for surface in staff['surfaces']:
        identity = surface.get('system_id')
        if not isinstance(identity, str) or not identity:
            raise ValueError('TAB_PRESENTATION_SYSTEM_OWNER')
        points = [p for line in surface['ordered_line_curves_px'] for p in line]
        if not points or any(len(p) != 2 or any(type(v) not in (int, float) or not isfinite(v) for v in p) for p in points):
            raise ValueError('TAB_PRESENTATION_FINITE_GEOMETRY')
        extent = box([min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)])
        systems.setdefault(identity, []).append(extent)
    frets = []
    for row in [*visual.get('objects', ()), *visual.get('text_regions', ())]:
        identity = row.get('system_id')
        if identity not in systems:
            if row.get('role') == 'tablature_fret':
                raise ValueError('TAB_PRESENTATION_SYSTEM_OWNER')
            continue  # Page-level labels are checked by ordinary page quality.
        extent = box(row['geometry']['bbox_xyxy'])
        systems[identity].append(extent)
        if row.get('role') == 'tablature_fret':
            frets.append((identity, extent))
    if not frets:
        raise ValueError('TAB_PRESENTATION_REQUIRED_GEOMETRY_UNOBSERVED')
    # A two-digit fret is one outlined region. Its digits may touch within
    # that owner; two distinct fret regions may not positively overlap.
    compared = 0
    for index, (identity, a) in enumerate(frets):
        for other, b in frets[index+1:]:
            if identity != other:
                continue
            compared += 1
            if min(a[2], b[2])-max(a[0], b[0]) > 1e-7 and min(a[3], b[3])-max(a[1], b[1]) > 1e-7:
                raise ValueError('TAB_PRESENTATION_FRET_ENVELOPE_OVERLAP')
    # Technique page state is metadata, not a fragment collection. Its printed
    # changes and bowings are already carried by time_controls and relations.
    for key in ('relations', 'harmonies', 'time_controls'):
        for owner in visual.get(key, ()):
            for fragment in owner.get('fragments', ()):
                if fragment.get('system_id') in systems and fragment.get('geometry') is not None:
                    systems[fragment['system_id']].append(box(fragment['geometry']['bbox_xyxy']))
    envelopes = sorted((min(b[1] for b in boxes), max(b[3] for b in boxes))
        for boxes in systems.values())
    actual = [b[0]-a[1] for a, b in zip(envelopes, envelopes[1:])]
    if any(value < gap-1e-5 for value in actual):
        raise ValueError('TAB_PRESENTATION_ACTUAL_SYSTEM_GAP')
    return dict(system_gap_basis='ordinary_staff_space', minimum_system_gap_px=gap,
        actual_system_gap_px=actual, fret_region_count=len(frets),
        compared_fret_region_pairs=compared, fret_envelope_overlap_pairs=0)
