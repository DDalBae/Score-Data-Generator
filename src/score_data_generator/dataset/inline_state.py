"""Independent source-adjacent inline state clearance from retained primitives."""
from fractions import Fraction
from statistics import median
from .contract import require


def validate_inline_states(source, visual, staff):
    from .meter_timeline import timeline_policy
    policy = timeline_policy(source)
    if not policy or policy.get('policy_id') != 'segmented-meter-timeline-v1':
        return []
    from .state_display import _union
    ratio = lambda value: Fraction(value['numerator'], value['denominator'])
    groups = {}
    for row in visual['notation_states']:
        if row.get('onset', {}).get('numerator', 0) and row['kind'] in {'clef', 'meterSig'}:
            groups.setdefault((row['state_id'], row['measure_number'], row['display_staff_id'],
                row['system_id'], ratio(row['onset'])), []).append(row)
    measured = []
    for (state, number, identity, system, onset), rows in groups.items():
        events = [e for e in source['events'] if e['measure_index'] == number and e['display_staff_id'] == identity]
        before = [e for e in events if ratio(e['onset']) < onset]
        after = [e for e in events if ratio(e['onset']) >= onset]
        require(before and after and min(ratio(e['onset']) for e in after) == onset, 'INLINE_STATE_SOURCE_BOUNDARY')
        def event_box(candidates, at):
            ids = {e['event_id'] for e in candidates if ratio(e['onset']) == at}
            objects = [o for o in visual['objects'] if ids.intersection(o.get('semantic_event_ids', []))
                and o.get('display_staff_id') == identity and o.get('measure_number') == number
                and (o['class_key'].startswith(('notehead_', 'rest_', 'accidental_', 'flag_'))
                    or o['class_key'] in {'stem', 'augmentation_dot', 'ledger_line'})]
            require(objects, 'INLINE_STATE_NEIGHBOR_INK_REQUIRED')
            return _union(objects)
        surfaces = [s for s in staff['surfaces'] if s['display_staff_id'] == identity and s['system_id'] == system]
        require(len(surfaces) == 1, 'INLINE_STATE_STAFF_SURFACE')
        space = median(v for _, v in surfaces[0]['local_spacing_px'])
        blocks = [('previous_event', event_box(before, max(ratio(e['onset']) for e in before)))]
        blocks += [(r['kind'], r['source_geometry']['bbox_xyxy']) for r in
            sorted(rows, key=lambda r: ('clef', 'meterSig').index(r['kind']))]
        blocks.append(('next_event', event_box(after, min(ratio(e['onset']) for e in after))))
        for (name, left), (next_name, right) in zip(blocks, blocks[1:]):
            gap = right[0] - left[2]
            require(gap + 1e-8 >= .5 * space, 'INLINE_STATE_BLOCK_CLEARANCE')
            measured.append({'state_id': state, 'left': name, 'right': next_name, 'gap_staff_spaces': gap/space})
    return measured
