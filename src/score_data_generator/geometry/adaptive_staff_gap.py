"""Finite staff-gap decisions over source-owned, final vector geometry.

This is a local engraving model, not a global engraving optimum. Staff-local
ink moves rigidly; a shared beam stack retains its slope and all levels while
its head and beam stem endpoints are recomputed separately. The preferred
beam translation is the pair midpoint, projected onto *all* actual free-stem
constraints. Every smaller half-space candidate is evaluated, including its
conservative x-local ink envelopes. No native provider or composer is used.
"""
from copy import deepcopy
from math import ceil, isfinite

from .piano_clearance import inspect_inventory

POLICY = 'adaptive-staff-gap-v1'
MODEL = 'source-owned-pair-affine-grid-v1'
BASE_GAP = 5.0
GRID = 0.5
MAX_GAP = 64.0
EPS = 1e-7


def _require(condition, name):
    if not condition:
        raise ValueError('ADAPTIVE_STAFF_GAP_' + name)


def _box(pieces):
    boxes = [p['bbox_xyxy'] for p in pieces]
    _require(bool(boxes), 'MISSING_PIECE_GEOMETRY')
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _overlap(a, b):
    return a[0] < b[2] - EPS and b[0] < a[2] - EPS and a[1] < b[3] - EPS and b[1] < a[3] - EPS


def _pieces_contact(a, b):
    if not _overlap(_box(a), _box(b)):
        return None
    right = sorted((p['bbox_xyxy'] for p in b), key=lambda p: p[0])
    for p in a:
        x = p['bbox_xyxy']
        for y in right:
            if y[0] >= x[2] - EPS:
                break
            if y[2] > x[0] + EPS and _overlap(x, y):
                return {'left_piece_px': x, 'right_piece_px': y,
                        'measurement': 'CONSERVATIVE_X_LOCAL_VECTOR_ENVELOPES_NOT_EXACT_INK'}
    return None


def _shift_contours(contours, amount):
    return [[[x, y + amount] for x, y in contour] for contour in contours]


def _tables(bundle):
    _require(bundle.get('policy_id') == POLICY and bundle.get('frame') == 'CLEAN_PX', 'POLICY_FRAME')
    systems = {r['system_id']: r for r in bundle['systems']}
    primitives = {r['id']: r for r in bundle['primitives']}
    _require(0 < len(systems) <= 128 and len(systems) == len(bundle['systems']), 'SYSTEM_BOUND')
    _require(0 < len(primitives) <= 32768 and len(primitives) == len(bundle['primitives']), 'PRIMITIVE_BOUND')
    for row in systems.values():
        _require(all(type(row[k]) in (int, float) and isfinite(row[k]) for k in ('s', 'gap_spaces'))
                 and row['s'] > .01 and row['gap_spaces'] > 0, 'STAFF_METRICS')
    for row in primitives.values():
        _require(row['system_id'] in systems and type(row['pieces']) is list and len(row['pieces']) <= 262144,
                 'PRIMITIVE_SYSTEM_OR_PIECES')
    return systems, primitives


def beam_translations(bundle, gaps, *, observation=None):
    """Return one whole-stack dy; no first/last-member staff approximation."""
    systems, primitives = _tables(bundle)
    inventory = bundle['piano_inventory']
    observation = observation or inspect_inventory(inventory)
    stems = {r['id']: r for r in inventory['stems']}
    measurements = {r['stem_id']: r for r in observation['stem_measurements']}
    shifts, failures = {}, []
    from .beam_staff import selected, bands, corridor
    joint_bands = bands(bundle) if selected(bundle) else None
    for group in inventory['groups']:
        system = systems[group['system_id']]
        delta = (gaps[group['system_id']] - system['gap_spaces']) * system['s']
        weights = {primitives[i]['motion']['head_weight'] for i in group['stem_ids']}
        _require(weights <= {0, 1} and weights, 'BEAM_HEAD_STAFF')
        if len(weights) == 1:
            shifts[group['id']] = delta * next(iter(weights))
            continue
        low, high = float('-inf'), float('inf')
        constraints = []
        for identity in group['stem_ids']:
            stem, measured = stems[identity], measurements[identity]
            a, b = stem['points']
            _require(abs(a[0] - b[0]) <= EPS and abs(b[1] - a[1]) > EPS, 'VERTICAL_SHARED_STEM')
            direction = 1 if b[1] > a[1] else -1
            head_dy = delta * primitives[identity]['motion']['head_weight']
            for head in measured['heads']:
                free = head['free_stem_px']
                if free is None:
                    failures.append({'code': 'SHARED_STEM_FREE_GEOMETRY_UNOBSERVED', 'owner_ids': [identity, head['head_id']]})
                    continue
                required = head['staff_space_px'] if measured['required_levels'] > 1 else 2 * .002
                boundary = head_dy + direction * (required - free)
                if direction > 0:
                    low = max(low, boundary)
                else:
                    high = min(high, boundary)
                constraints.append({'stem_id': identity, 'head_id': head['head_id'],
                                    'direction': direction, 'bound_px': boundary})
        if joint_bands is not None:
            band_low, band_high = corridor(bundle, group, delta, joint_bands[group['system_id']])
            low, high = max(low, band_low), min(high, band_high)
        if low > high + EPS:
            failures.append({'code': 'SHARED_BEAM_FREE_STEM_INTERVAL_EMPTY',
                             'owner_ids': [group['id']], 'lower_px': low, 'upper_px': high,
                             'constraints': constraints})
            continue
        shifts[group['id']] = min(high, max(low, delta / 2))
    return shifts, failures


def _dy(row, delta, beams):
    motion = row['motion']
    if motion['kind'] == 'translate':
        _require(motion['weight'] in (0, 1), 'ORDINARY_STAFF_WEIGHT')
        return delta * motion['weight']
    if motion['kind'] == 'group_center':
        return delta / 2
    if motion['kind'] == 'beam':
        return beams[motion['group_id']]
    if motion['kind'] == 'connector':
        return None
    _require(motion['kind'] == 'stem', 'MOTION_KIND')
    return None


def move_inventory(bundle, gaps, beams):
    systems, primitives = _tables(bundle)
    current = deepcopy(bundle['piano_inventory'])
    delta = {k: (gaps[k] - r['gap_spaces']) * r['s'] for k, r in systems.items()}
    for kind in ('heads', 'beams', 'obstacles'):
        for row in current[kind]:
            primitive = primitives[row['id']]
            amount = _dy(primitive, delta[row['system_id']], beams)
            _require(amount is not None, 'REQUIRED_INK_MOTION')
            if kind == 'beams':
                row['polygon'] = [[x, y + amount] for x, y in row['polygon']]
            else:
                row['contours'] = _shift_contours(row['contours'], amount)
    for row in current['stems']:
        motion = primitives[row['id']]['motion']
        row['points'][0][1] += delta[row['system_id']] * motion['head_weight']
        row['points'][1][1] += beams[row['group_id']]
    return current


def moved_pieces(bundle, gaps, beams, inventory):
    systems, _ = _tables(bundle)
    stems = {r['id']: r for r in inventory['stems']}
    heads = {r['id']: r for r in inventory['heads']}
    group_staves = {r['id']: {heads[h]['display_staff_id'] for t in r['stem_ids'] for h in stems[t]['head_ids']}
                   for r in inventory['groups']}
    weights = {}
    for primitive in bundle['primitives']:
        motion = primitive['motion']
        if motion['kind'] == 'stem':
            weights.setdefault(motion['group_id'], set()).add(motion['head_weight'])

    def affinity(motion):
        # Ownership, rather than coincident numerical displacement, decides
        # which pairs retain their existing local arrangement. In particular
        # a zero displacement must not hide contact between opposite staves.
        kind = motion['kind']
        if kind == 'translate':
            return ('staff', motion['weight'])
        if kind == 'group_center':
            return ('group_center',)
        if kind in {'beam', 'stem'}:
            members = weights[motion['group_id']]
            if len(members) == 1:
                return ('staff', next(iter(members)))
            return (kind, motion['group_id'], motion.get('head_weight'))
        raise ValueError('ADAPTIVE_STAFF_GAP_MOTION_AFFINITY')
    result = []
    for row in bundle['primitives']:
        delta = (gaps[row['system_id']] - systems[row['system_id']]['gap_spaces']) * systems[row['system_id']]['s']
        if row['motion']['kind'] == 'connector' or row['role'] in {'staff_line', 'barline', 'brace', 'structural'}:
            continue  # Explicit staff supports/connectors are not foreign ink.
        if row['motion']['kind'] == 'stem':
            stem = stems[row['id']]
            a, b = stem['points']; half = stem['stroke_width_px'] / 2
            pieces = [{'bbox_xyxy': [min(a[0], b[0]) - half, min(a[1], b[1]),
                                     max(a[0], b[0]) + half, max(a[1], b[1])],
                       'method': 'LITERAL_STRAIGHT_STEM', 'max_error_px': 0.0}]
            signature = affinity(row['motion'])
        else:
            amount = _dy(row, delta, beams)
            pieces = [{**p, 'bbox_xyxy': [p['bbox_xyxy'][0], p['bbox_xyxy'][1] + amount,
                                        p['bbox_xyxy'][2], p['bbox_xyxy'][3] + amount]} for p in row['pieces']]
            signature = affinity(row['motion'])
        _require(bool(pieces), 'REQUIRED_INK_PIECES_MISSING')
        # The ossia moves with its host but retains a distinct ink affinity.
        # Equal displacement must not exempt host/alternative collisions.
        aux_ids = {s['staff_id'] for s in systems[row['system_id']].get('auxiliary_staves', ())}
        staff = row['source_owner'].get('display_staff_id')
        if staff is None and row['motion']['kind'] == 'beam':
            members = group_staves[row['motion']['group_id']]
            if len(members) == 1:
                staff = next(iter(members))
        if staff in aux_ids:
            signature = ('auxiliary_staff', staff)
        result.append({**row, 'pieces': pieces, 'signature': signature, 'bounds': _box(pieces)})
    return result


def _junction(left, right):
    """Only genuine source-defined stem/head and stem/beam joins are exempt."""
    lm, rm = left['motion'], right['motion']
    if lm['kind'] != 'stem' and rm['kind'] == 'stem':
        return _junction(right, left)
    if lm['kind'] != 'stem':
        return False
    owner = right['source_owner']
    return (rm['kind'] == 'beam' and lm['group_id'] == rm['group_id'] or
            owner.get('event_id') == lm['event_id'] and right['role'] == 'notehead')


def inspect_candidate(bundle, gaps, *, observation=None, preliminary=False):
    systems, _ = _tables(bundle)
    _require(set(gaps) == set(systems), 'GAP_VECTOR_MEMBERSHIP')
    _require(all(type(v) in (int, float) and isfinite(v) and 0 < v <= MAX_GAP for v in gaps.values()), 'GAP_BOUND')
    beams, failures = beam_translations(bundle, gaps, observation=observation)
    if failures:
        return {'status': 'REJECTED', 'violations': failures, 'beam_shifts_px': beams}
    if preliminary:
        return {'status': 'PASSED', 'violations': [], 'beam_shifts_px': beams}
    moved = move_inventory(bundle, gaps, beams)
    from .beam_staff import selected as joint_selected, inspect as inspect_beam_staff
    joint = inspect_beam_staff(bundle, gaps, moved) if joint_selected(bundle) else None
    if joint is not None and joint['violations']:
        return {'status': 'REJECTED', 'violations': joint['violations'], 'beam_shifts_px': beams,
                'beam_staff_observation': joint}
    hard = inspect_inventory(moved)
    if hard['violations']:
        return {'status': 'REJECTED', 'violations': hard['violations'], 'beam_shifts_px': beams,
                'piano_observation': hard}
    rows = moved_pieces(bundle, gaps, beams, moved)
    for n, left in enumerate(rows):
        for right in rows[n + 1:]:
            if (left['system_id'] != right['system_id'] or left['signature'] == right['signature']
                    or _junction(left, right)):
                continue
            if not _overlap(left['bounds'], right['bounds']):
                continue
            # Existing exact beam/head gate already handles all source-owned
            # beams and stems. Keep the extra envelope test for other symbols.
            pair = frozenset((left['role'], right['role']))
            if pair in {frozenset(('beam', 'notehead')), frozenset(('stem', 'notehead')),
                        frozenset(('beam', 'stem')), frozenset(('beam',))}:
                continue
            witness = _pieces_contact(left['pieces'], right['pieces'])
            if witness is not None:
                return {'status': 'REJECTED', 'violations': [{'code': 'X_LOCAL_FOREIGN_INK_ENVELOPE',
                        'owner_ids': [left['id'], right['id']], **witness}], 'beam_shifts_px': beams}
    if joint is not None:
        from .beam_staff import foreign_head_cores
        owner_failures = foreign_head_cores(bundle, gaps, moved)
        if owner_failures:
            return {'status': 'REJECTED', 'violations': owner_failures, 'beam_shifts_px': beams}
    return {'status': 'PASSED', 'violations': [], 'beam_shifts_px': beams, 'piano_observation': hard,
            **({'beam_staff_observation': joint} if joint is not None else {})}


def select_gaps(bundle, *, preliminary=False, allow_contraction=True):
    """First passing grid value per independent system/pair, without native."""
    systems, _ = _tables(bundle)
    original = {k: r['gap_spaces'] for k, r in systems.items()}
    base_observation = inspect_inventory(bundle['piano_inventory'])
    _require(allow_contraction or preliminary, 'EARLY_RESERVATION_ONLY')
    selected, proofs, beams = {}, [], {}
    for identity, system in systems.items():
        # Candidate inspection is read-only; move_inventory owns its mutable
        # copy. Select this system before copying any geometric inventories.
        local = dict(bundle)
        local['piano_inventory'] = dict(bundle['piano_inventory'])
        local['systems'] = [system]
        local['primitives'] = [r for r in bundle['primitives'] if r['system_id'] == identity]
        for key in ('heads', 'groups', 'beams', 'stems', 'obstacles'):
            local['piano_inventory'][key] = [r for r in bundle['piano_inventory'][key] if r['system_id'] == identity]
        observations = []
        floor = BASE_GAP if allow_contraction else max(BASE_GAP, system['gap_spaces'])
        candidates = [floor] + [number * GRID for number in range(int(ceil(floor / GRID)), int(MAX_GAP / GRID) + 1)
                                if number * GRID > floor + EPS]
        for gap in candidates:
            candidate = inspect_candidate(local, {identity: gap}, observation=base_observation, preliminary=preliminary)
            observations.append({'gap_spaces': gap, 'status': candidate['status'],
                                 'first_violation': candidate['violations'][0] if candidate['violations'] else None})
            if candidate['status'] == 'PASSED':
                selected[identity] = gap
                beams.update(candidate['beam_shifts_px'])
                proofs.append({'system_id': identity, 'g0_spaces': BASE_GAP, 'grid_spaces': GRID,
                    'g_before_spaces': original[identity], 'g_after_spaces': gap,
                    'candidates': observations, 'beam_shifts_px': candidate['beam_shifts_px'],
                    'scope': MODEL})
                break
        else:
            raise ValueError('ADAPTIVE_STAFF_GAP_MODEL_CAPACITY:' + identity)
    # These decisions alter pair gaps while other systems are still at their
    # original y positions. Global clearance is checked after whole-system
    # packing; checking it here could reject exactly the overlap packing fixes.
    return {'policy_id': POLICY, 'model': MODEL, 'gaps': selected,
            'beam_shifts_px': beams, 'systems': proofs,
            'scope': 'PRELIMINARY_SHARED_STEM_RESERVATION' if preliminary else 'COMPLETE_BOUND_SOURCE_OWNED_AFFINE_MODEL',
            'continuous_global_optimum': 'NOT_COMPUTED'}


MAX_BUNDLE_BYTES = 16 * 1024 * 1024
BUNDLE_ENCODING = 'zlib-base64-canonical-json-v1'
_BUNDLE_HEADERS = ('policy_id', 'frame', 'page_id', 'bindings', 'systems')
_BUNDLE_ENCODED_FIELDS = frozenset({'encoding', 'payload_base64', 'payload_sha256', 'payload_size_bytes'})


def pack_bundle(bundle):
    """Losslessly encode literals; inventory hashes still name the full form."""
    import base64
    from hashlib import sha256
    import zlib
    from score_data_generator.contracts import canonical_json_bytes
    from score_data_generator.contracts import canonical_sha256
    _tables(bundle)
    result = deepcopy({k: v for k, v in bundle.items() if k != 'primitives'})
    result['primitives'] = []
    for row in bundle['primitives']:
        _require(row['pieces'] and 'piece_count' not in row and 'pieces_sha256' not in row,
            'PACK_REQUIRES_FULL_PIECES')
        compact = deepcopy({k: v for k, v in row.items() if k != 'pieces'})
        compact['piece_count'] = len(row['pieces'])
        compact['pieces_sha256'] = canonical_sha256(row['pieces'])
        result['primitives'].append(compact)
    payload = canonical_json_bytes(result)
    _require(0 < len(payload) <= MAX_BUNDLE_BYTES, 'ENCODED_SIZE_BOUND')
    compressed = zlib.compress(payload, level=9)
    _require(len(compressed) <= MAX_BUNDLE_BYTES, 'ENCODED_COMPRESSED_BOUND')
    return {**{key: deepcopy(result[key]) for key in _BUNDLE_HEADERS},
        'encoding': BUNDLE_ENCODING, 'payload_base64': base64.b64encode(compressed).decode('ascii'),
        'payload_sha256': sha256(payload).hexdigest(), 'payload_size_bytes': len(payload)}


def decode_bundle(bundle):
    """Bounded literal decode, without reconstructing local piece geometry.

    The original compact dictionary remains readable for preserved pre-product
    diagnostics. New writes have one encoded authority and checked public headers.
    """
    import base64
    import binascii
    from hashlib import sha256
    import zlib
    from score_data_generator.contracts import canonical_json_bytes, parse_json_strict
    _require(type(bundle) is dict, 'ENCODED_BUNDLE_TYPE')
    if _BUNDLE_ENCODED_FIELDS.intersection(bundle):
        _require(set(bundle) == set(_BUNDLE_HEADERS) | _BUNDLE_ENCODED_FIELDS
            and bundle['encoding'] == BUNDLE_ENCODING, 'ENCODED_FIELDS')
        count, digest, encoded = bundle['payload_size_bytes'], bundle['payload_sha256'], bundle['payload_base64']
        _require(type(count) is int and 0 < count <= MAX_BUNDLE_BYTES, 'ENCODED_SIZE_BOUND')
        _require(type(digest) is str and len(digest) == 64 and all(c in '0123456789abcdef' for c in digest),
            'ENCODED_HASH')
        _require(type(encoded) is str and 0 < len(encoded) <= 4 * ((MAX_BUNDLE_BYTES + 2) // 3),
            'ENCODED_COMPRESSED_BOUND')
        try:
            compressed = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError('ADAPTIVE_STAFF_GAP_ENCODED_BASE64') from exc
        _require(len(compressed) <= MAX_BUNDLE_BYTES and base64.b64encode(compressed).decode('ascii') == encoded,
            'ENCODED_BASE64')
        stream = zlib.decompressobj()
        try:
            payload = stream.decompress(compressed, count + 1)
        except zlib.error as exc:
            raise ValueError('ADAPTIVE_STAFF_GAP_ENCODED_STREAM') from exc
        _require(len(payload) == count and stream.eof and not stream.unconsumed_tail and not stream.unused_data,
            'ENCODED_STREAM')
        _require(sha256(payload).hexdigest() == digest, 'ENCODED_HASH')
        result = parse_json_strict(payload)
        _require(type(result) is dict and not _BUNDLE_ENCODED_FIELDS.intersection(result)
            and canonical_json_bytes(result) == payload, 'ENCODED_CANONICAL_JSON')
        _require(all(key in result and canonical_json_bytes(result[key]) == canonical_json_bytes(bundle[key])
            for key in _BUNDLE_HEADERS), 'ENCODED_HEADER_BINDING')
    else:
        _require(len(canonical_json_bytes(bundle)) <= MAX_BUNDLE_BYTES, 'ENCODED_SIZE_BOUND')
        result = deepcopy(bundle)
    _require(result.get('policy_id') == POLICY and result.get('frame') == 'CLEAN_PX'
        and type(result.get('page_id')) is str and bool(result['page_id'])
        and type(result.get('bindings')) is dict and type(result.get('systems')) is list
        and 0 < len(result['systems']) <= 128 and type(result.get('primitives')) is list
        and 0 < len(result['primitives']) <= 32768, 'COMPACT_BUNDLE_BOUND')
    return result


def unpack_bundle(bundle):
    """Replay every original local envelope from its bounded literal evidence."""
    from score_data_generator.contracts import canonical_sha256
    from .spacing_vector import MAX_PIECES, pieces_from_evidence
    bundle = decode_bundle(bundle)
    _require(type(bundle) is dict and type(bundle.get('systems')) is list
        and 0 < len(bundle['systems']) <= 128 and type(bundle.get('primitives')) is list
        and 0 < len(bundle['primitives']) <= 32768, 'COMPACT_BUNDLE_BOUND')
    claims = []
    for row in bundle['primitives']:
        _require(type(row) is dict and 'pieces' not in row
            and type(row.get('piece_count')) is int and 0 < row['piece_count'] <= MAX_PIECES
            and type(row.get('pieces_sha256')) is str and len(row['pieces_sha256']) == 64
            and all(c in '0123456789abcdef' for c in row['pieces_sha256']), 'COMPACT_PIECE_CLAIM')
        claims.append((row['piece_count'], row['pieces_sha256']))
    result = deepcopy(bundle)
    for row in result['primitives']:
        del row['piece_count'], row['pieces_sha256']
        row['pieces'] = []
    systems, _ = _tables(result)
    for row, (count, digest) in zip(result['primitives'], claims):
        pieces = pieces_from_evidence(row['evidence'], systems[row['system_id']]['s'] / 4)
        _require(len(pieces) == count and canonical_sha256(pieces) == digest, 'COMPACT_PIECES_REPLAY')
        row['pieces'] = pieces
    return result
