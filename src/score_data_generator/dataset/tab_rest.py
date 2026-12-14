"""Independent selected TAB rest lanes against clean final staff surfaces.

These are conservative envelopes and latent line centers, not exact ink.
Native qualification additionally checks the actual stroke envelopes.
"""
from math import isfinite
from .contract import require


def validate_lanes(source, engraving, visual, staff, alignment):
    from score_data_generator.notation.tab_rest_placement import native_hints
    hints = native_hints(source, engraving)
    if not hints:
        return
    require(visual.get('coordinate_space') == 'CLEAN_PX'
        and staff.get('coordinate_space') == 'RASTER_PIXEL'
        and visual.get('page_id') == staff.get('page_id') == alignment.get('page_id'),
        'TAB_REST_CLEAN_FRAME')
    events = {e['event_id']: e for e in source['events']}
    expected = set(hints) & set(alignment['event_ids'])
    observed = {}
    for obj in visual['objects']:
        if not obj.get('class_key', '').startswith('rest_'):
            continue
        owners = obj.get('semantic_event_ids', ())
        if not set(owners) & expected:
            continue
        require(len(owners) == 1, 'TAB_REST_SINGLE_SOURCE_OWNER')
        key = owners[0]
        event = events[key]
        require(obj.get('source_svg_id') == key + '_tab_rest'
            and obj.get('voice_id') == event['voice_id']
            and obj.get('display_staff_id') == event['display_staff_id']
            and obj.get('measure_number') == event['measure_index'], 'TAB_REST_SOURCE_OWNER')
        observed.setdefault(key, []).append(obj)
    require(set(observed) == expected, 'TAB_REST_REQUIRED_CARRIER')
    for key, objects in observed.items():
        for obj in objects:
            surfaces = [s for s in staff['surfaces']
                if s['system_id'] == obj.get('system_id')
                and s['display_staff_id'] == obj['display_staff_id']
                and obj.get('measure_id') in s['source_measure_ids']]
            require(len(surfaces) == 1 and surfaces[0]['line_count'] == 6,
                'TAB_REST_STAFF_SURFACE')
            lines = surfaces[0]['ordered_line_curves_px']
            require(len(lines) == 6 and all(len(line) >= 2 for line in lines),
                'TAB_REST_STAFF_LINES')
            # Clean TAB is horizontal. Child maps are checked by the common
            # all-object transport owner, never by treating warped lines as flat.
            require(all(all(len(p) == 2 and all(type(v) in (int, float) and isfinite(v)
                for v in p) for p in line) and max(p[1] for p in line)-min(p[1] for p in line) < 1e-6
                for line in lines), 'TAB_REST_CLEAN_STAFF_GEOMETRY')
            ys = [line[0][1] for line in lines]
            require(all(a < b for a, b in zip(ys, ys[1:])), 'TAB_REST_STAFF_ORDER')
            geometry = obj.get('geometry', {})
            box = geometry.get('bbox_xyxy')
            require(geometry.get('frame') == 'CLEAN_PX' and type(box) is list and len(box) == 4
                and all(type(v) in (int, float) and isfinite(v) for v in box)
                and box[0] < box[2] and box[1] < box[3], 'TAB_REST_ACTUAL_ENVELOPE')
            require(box[3] < ys[0] if hints[key] > 0 else box[1] > ys[-1],
                'TAB_REST_NOT_OUTSIDE_STAFF')
