"""Selected beam/staff-band ownership constraints in the final clean frame.

Staff bands are not a universal ink obstacle. Only filled beam polygons are
tested here; own-staff contact is diagnostic. Crossstaff stacks use the corridor
between their actual member staves, together with the caller's free-stem bounds.
This is band clearance, not an exact-ink count of all notation or staff lines.
"""
from .piano_clearance import _contact, _shape, CONTACT_ERROR_PX
from score_data_generator.notation.adaptive_staff_gap import BEAM_STAFF_POLICIES, BEAM_DYNAMIC_STAFF_POLICY


def selected(bundle):
    value = bundle.get('bindings', {}).get('beam_staff_policy')
    if value is not None and value not in BEAM_STAFF_POLICIES:
        raise ValueError('BEAM_STAFF_POLICY')
    return value is not None


def bands(bundle):
    result = {}
    for system in bundle['systems']:
        pair = {}
        for weight, name in enumerate(('upper', 'lower')):
            staff = system[name + '_staff_id']
            rows = [r for r in bundle['primitives'] if r['system_id'] == system['system_id']
                and r['role'] == 'staff_line' and r['source_owner'].get('display_staff_id') == staff]
            boxes = [p['bbox_xyxy'] for r in rows for p in r['pieces']]
            if not boxes or any(r['motion'] != {'kind': 'translate', 'weight': weight} for r in rows):
                raise ValueError('BEAM_STAFF_REQUIRED_LITERAL_BAND_UNOBSERVED')
            box = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                   max(b[2] for b in boxes), max(b[3] for b in boxes)]
            if not box[0] < box[2] or not box[1] <= system[name + '_top'] < system[name + '_bottom'] <= box[3]:
                raise ValueError('BEAM_STAFF_LITERAL_BAND_METRICS')
            pair[weight] = {'staff_id': staff, 'box': box, 'line_ids': [r['id'] for r in rows]}
        for aux in system.get('auxiliary_staves', ()):
            staff = aux['staff_id']
            weight = int(aux['host_staff_id'] == system['lower_staff_id'])
            if aux['host_staff_id'] not in {system['upper_staff_id'], system['lower_staff_id']}:
                raise ValueError('BEAM_STAFF_AUXILIARY_HOST')
            rows = [r for r in bundle['primitives'] if r['system_id'] == system['system_id']
                and r['role'] == 'staff_line' and r['source_owner'].get('display_staff_id') == staff]
            boxes = [p['bbox_xyxy'] for r in rows for p in r['pieces']]
            if not boxes or any(r['motion'] != {'kind':'translate','weight':weight} for r in rows):
                raise ValueError('BEAM_STAFF_AUXILIARY_UNOBSERVED')
            box = [min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)]
            if not box[1] <= aux['top'] < aux['bottom'] <= box[3]:
                raise ValueError('BEAM_STAFF_AUXILIARY_METRICS')
            pair[staff] = {'staff_id':staff,'box':box,'line_ids':[r['id'] for r in rows], 'weight':weight,
                'top':aux['top'],'bottom':aux['bottom'],'s':aux['s']}
        result[system['system_id']] = pair
    return result


def corridor(bundle, group, delta, pair):
    """Whole-stack translation interval; actual stroke-expanded staff bounds."""
    beams = [r for r in bundle['piano_inventory']['beams'] if r['id'] in group['beam_ids']]
    if not beams or len(beams) != len(group['beam_ids']):
        raise ValueError('BEAM_STAFF_REQUIRED_STACK_UNOBSERVED')
    ys = [p[1] for row in beams for p in row['polygon']]
    return (pair[0]['box'][3] + CONTACT_ERROR_PX - min(ys),
            pair[1]['box'][1] + delta - CONTACT_ERROR_PX - max(ys))


def inspect(bundle, gaps, moved):
    surfaces = bands(bundle)
    systems = {r['system_id']: r for r in bundle['systems']}
    stems = {r['id']: r for r in moved['stems']}
    heads = {r['id']: r for r in moved['heads']}
    groups = {r['id']: r for r in moved['groups']}
    rows, failures = [], []
    for beam in moved['beams']:
        group = groups[beam['group_id']]; system = systems[beam['system_id']]
        owners = {heads[h]['display_staff_id'] for i in group['stem_ids'] for h in stems[i]['head_ids']}
        if not owners or not owners <= {b['staff_id'] for b in surfaces[system['system_id']].values()}:
            raise ValueError('BEAM_STAFF_MEMBER_OWNER')
        delta = (gaps[system['system_id']] - system['gap_spaces']) * system['s']
        shape = _shape((tuple(map(tuple, beam['polygon'])),))
        for weight, band in surfaces[system['system_id']].items():
            weight = band.get('weight', weight)
            x0, y0, x1, y1 = band['box']; y0 += weight * delta; y1 += weight * delta
            contact = _contact(shape, _shape((((x0, y0), (x1, y0), (x1, y1), (x0, y1)),)))
            kind = ('GENUINE_CROSSSTAFF_CORRIDOR' if len(owners) > 1 and band['staff_id'] in owners else
                    'OWN_STAFF_SUPPORT_DIAGNOSTIC' if band['staff_id'] in owners else 'FOREIGN_STAFF_BAND')
            row = {'beam_id': beam['id'], 'group_id': group['id'], 'system_id': system['system_id'],
                'member_display_staves': sorted(owners), 'staff_id': band['staff_id'],
                'classification': kind, 'contact': contact, 'staff_band_px': [x0, y0, x1, y1],
                'measurement': 'FILLED_BEAM_AND_LITERAL_STROKE_EXPANDED_STAFF_BAND'}
            rows.append(row)
            if contact is not None and kind != 'OWN_STAFF_SUPPORT_DIAGNOSTIC':
                failures.append({'code': 'BEAM_STAFF_' + kind + '_CONTACT',
                    'owner_ids': [beam['id'], band['staff_id']], **row})
    policy = bundle['bindings']['beam_staff_policy']
    result = {'policy_id': policy, 'measurements': rows, 'violations': failures,
              'global_exact_ink': 'NOT_COMPUTED'}
    if policy == BEAM_DYNAMIC_STAFF_POLICY:
        dynamics = _primary_dynamic_clearance(bundle, systems, surfaces, gaps)
        result['dynamic_clearances'] = dynamics
        for mark in dynamics:
            if mark['clearance_px'] <= CONTACT_ERROR_PX:
                failures.append({'code': 'DYNAMIC_FOREIGN_STAFF_BAND_CONTACT',
                                 'owner_ids': [mark['primitive_id'], mark['foreign_staff_id']], **mark})
    return result


def _primary_dynamic_clearance(bundle, systems, surfaces, gaps):
    """An anchored dynamic stays on its side of the adjacent primary staff.

    Compare only horizontal overlap with the other ruled staff. Its outer
    stroke, staff-owned rigid motion and conservative local glyph envelopes
    come from the same literal inventory used for the beam constraints.
    """
    measurements = []
    for primitive in bundle['primitives']:
        if primitive['role'] != 'dynamic':
            continue
        system = systems[primitive['system_id']]
        staff = primitive['source_owner']['display_staff_id']
        if staff not in (system['upper_staff_id'], system['lower_staff_id']):
            continue  # Alternative staff has its own layout; no two-primary-staff claim.
        lower = int(staff == system['lower_staff_id'])
        if primitive['motion'] != {'kind': 'translate', 'weight': lower}:
            raise ValueError('DYNAMIC_GAP_SOURCE_STAFF_MOTION')
        foreign = surfaces[system['system_id']][1 - lower]
        x0, y0, x1, y1 = foreign['box']
        delta = (gaps[system['system_id']] - system['gap_spaces']) * system['s']
        margins = []
        for piece in primitive['pieces']:
            left, top, right, bottom = piece['bbox_xyxy']
            if left < x1 and right > x0:
                margins.append(top + delta - y1 if lower else y0 + delta - bottom)
        if margins:
            measurements.append({'primitive_id': primitive['id'], 'control_id': primitive['source_owner']['control_id'],
                'system_id': system['system_id'], 'display_staff_id': staff, 'foreign_staff_id': foreign['staff_id'],
                'clearance_px': min(margins), 'required_error_px': CONTACT_ERROR_PX,
                'measurement': 'LOCAL_GLYPH_ENVELOPE_TO_NEIGHBOR_STAFF_OUTER_STROKE'})
    return measurements


def foreign_head_cores(bundle, gaps, moved):
    """Keep the existing note-owner core gate feasible during joint spacing.

    Only a notehead's center against the *other* staff core is constrained.
    Own-staff notes and structural stem/beam joins remain legal. This is not a
    universal staff-line obstacle or an exact-ink collision test.
    """
    surfaces = bands(bundle)
    systems = {s['system_id']: s for s in bundle['systems']}
    failures = []
    for head in moved['heads']:
        system = systems[head['system_id']]
        points = [p for contour in head['contours'] for p in contour]
        if not points:
            raise ValueError('JOINT_NOTE_HEAD_REQUIRED_GEOMETRY_UNOBSERVED')
        center = [(min(p[axis] for p in points) + max(p[axis] for p in points)) / 2
                  for axis in (0, 1)]
        delta = (gaps[system['system_id']] - system['gap_spaces']) * system['s']
        for key, band in surfaces[system['system_id']].items():
            weight = band.get('weight', key)
            if band['staff_id'] == head['display_staff_id']:
                continue
            if isinstance(key, int):
                name = ('upper', 'lower')[key]
                top, bottom, space = system[name+'_top'], system[name+'_bottom'], system['s']
            else:
                top, bottom, space = band['top'], band['bottom'], band['s']
            low = top + weight * delta - .25 * space
            high = bottom + weight * delta + .25 * space
            if band['box'][0] <= center[0] <= band['box'][2] and low <= center[1] <= high:
                failures.append({'code': 'JOINT_NOTE_HEAD_FOREIGN_STAFF_CORE',
                    'owner_ids': [head['id'], band['staff_id']],
                    'display_staff_id': head['display_staff_id'], 'center_px': center,
                    'foreign_core_y_px': [low, high],
                    'measurement': 'NOTE_HEAD_CENTER_EXISTING_QUARTER_SPACE_CORE_MARGIN'})
    return failures
