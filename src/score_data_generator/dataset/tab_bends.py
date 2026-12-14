"""Portable bend meaning checks; no composer/native imports."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio

FIELDS = {"bend_id", "kind", "part_id", "voice_id", "event_id", "note_id", "string_number", "fret",
    "amount_semitones", "knots", "policy_id", "display_policy", "playback"}


def validate_source_bends(semantic):
    tab = semantic.get("tablature") or {}
    if "bends" not in tab:
        return {}
    rows = tab["bends"]
    require(type(rows) is list and 1 <= len(rows) <= 384 and (not tab.get("techniques") or
        all(r.get('policy_id')=='same-string-legato-v2' for r in tab['techniques'])), "TAB_BEND_SOURCE_BUDGET")
    assignments = {a["note_id"]: a for a in tab["assignments"]}
    setups = {s["part_id"]: s for s in tab["setups"]}
    parts = {p["part_id"]: p for p in semantic["parts"]}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    events = {e["event_id"]: e for e in semantic["events"]}
    relation_ids = {r["relation_id"] for r in semantic["relations"]}
    result = {}; owners = set()
    for row in rows:
        if row.get('policy_id')=='fretted-tie-chain-bend-v2':
            from score_data_generator.notation.fretted_bends import validate_row
            require(set(row)==FIELDS|{'event_ids','note_ids'} and row['bend_id'] not in result,'FRETTED_BEND_FIELDS')
            validate_row(semantic,row); result[row['bend_id']]=row
            continue
        require(type(row) is dict and set(row) == FIELDS, "TAB_BEND_FIELDS")
        require(all(type(row[k]) is str for k in ("bend_id", "event_id", "note_id", "voice_id", "part_id"))
            and row["bend_id"] == "bend_"+row["event_id"] and row["bend_id"] not in result
            and row["bend_id"] not in relation_ids and row["event_id"] not in owners
            and row["kind"] in {"bend", "bend_release"} and row["policy_id"] == "fretted-single-note-bend-v1"
            and row["display_policy"] == "source-owned-tab-bend-svg-v1" and row["playback"] == "NOT_COMPUTED",
            "TAB_BEND_ID_POLICY")
        owners.add(row["event_id"]); result[row["bend_id"]] = row
        require(type(row["amount_semitones"]) is int and row["amount_semitones"] in {1, 2}, "TAB_BEND_AMOUNT")
        setup = setups.get(row["part_id"])
        require(setup is not None and setup["instrument_id"] == "guitar" and len(setup["open_midi"]) == 6,
            "TAB_BEND_GUITAR_SETUP")
        require(type(row["string_number"]) is int and 1 <= row["string_number"] <= 6
            and type(row["fret"]) is int and 1 <= row["fret"] <= setup["max_fret"], "TAB_BEND_FRETTED_POSITION")
        require(assignments.get(row["note_id"]) == {k: row[k] for k in ("note_id", "event_id", "part_id", "string_number", "fret")},
            "TAB_BEND_ASSIGNMENT")
        knots = row["knots"]
        require(type(knots) is list and len(knots) == (4 if row["kind"] == "bend_release" else 3)
            and all(type(k) is dict and set(k) == {"time", "offset_semitones"} and type(k["offset_semitones"]) is int for k in knots),
            "TAB_BEND_KNOT_FIELDS")
        times = [_ratio(k["time"]) for k in knots]; d = times[-1]; amount = row["amount_semitones"]
        require(d >= Fraction(1, 8) and times == ([Fraction(0), d/3, 2*d/3, d] if row["kind"] == "bend_release"
            else [Fraction(0), d/2, d]) and [k["offset_semitones"] for k in knots] ==
            ([0, amount, amount, 0] if row["kind"] == "bend_release" else [0, amount, amount]), "TAB_BEND_PHASE_TIME")
        if row["part_id"] not in parts:
            require(semantic.get("view_projection") is not None and row["event_id"] not in events, "TAB_BEND_PROJECTED_OWNER")
            continue
        event = events.get(row["event_id"])
        if tab.get('techniques'):
            require(not any(event is not None and any(events[e]['measure_index']==event['measure_index']
                for e in t['event_ids'] if e in events) for t in tab['techniques']), 'TAB_BEND_LEGATO_DISJOINT_SEGMENTS')
        require(event is not None and event["kind"] == "note" and len(event["notes"]) == 1
            and event["notes"][0]["note_id"] == row["note_id"] and event["voice_id"] == row["voice_id"]
            and staves[event["semantic_staff_id"]]["part_id"] == row["part_id"] and _ratio(event["duration"]) == d
            and event["notated_duration"]["tuplet_ratio"] is None, "TAB_BEND_EVENT_OWNER_DURATION")
        require(not any(row["note_id"] in r.get("note_ids", []) for r in semantic["relations"] if r["kind"] == "tie"),
            "TAB_BEND_TIED_NOTE_NOT_SUPPORTED")
        sounding = setup["open_midi"][row["string_number"]-1]+setup["capo_fret"]+row["fret"]
        require(event["notes"][0]["sounding_midi"] == sounding, "TAB_BEND_BASE_PITCH")
    return result


def _clean_bend_geometry(row):
    """Actual printed phase landmarks, not a sampled musical pitch curve."""
    import math
    require(type(row.get('primitives')) is list and all(type(p) is dict
        and set(p) == {'role', 'shape_number', 'geometry'} and type(p['role']) is str
        and type(p['shape_number']) is int and type(p['geometry']) is dict for p in row['primitives']),
        'TAB_BEND_PRIMITIVE_FIELDS')
    primitives = {p['role']: p for p in row['primitives']}
    expected = {'contour', 'prebend_arrow' if row['kind']=='prebend_release' else 'rise_arrow'} | ({'release_arrow'} if row['kind'].endswith('release') else set())
    require(set(primitives) == expected and len(primitives) == len(row['primitives']), 'TAB_BEND_PRIMITIVE_SET')
    from .primitive_transport import clean_linear_geometry
    for primitive in row['primitives']:
        clean_linear_geometry(primitive['geometry'], prefix='TAB_BEND')
    raw_points = primitives['contour']['geometry'].get('points', [])
    geom = primitives['contour']['geometry']
    require(geom.get('kind') == 'polyline' and geom.get('frame') == 'CLEAN_PX'
        and all(len(p) == 2 and all(type(v) in (int, float) and math.isfinite(v) for v in p)
            for p in raw_points), 'TAB_BEND_CONTOUR_GEOMETRY')
    # SvgIndex preserves a path's move/segment starts. Consecutive duplicate
    # vertices have zero length; retain raw geometry, but use unique consecutive
    # landmarks for phase checks. No nonzero segment may be discarded.
    points = [p for i, p in enumerate(raw_points) if i == 0 or p != raw_points[i-1]]
    require(len(points) == len(row['knots']), 'TAB_BEND_CONTOUR_GEOMETRY')
    left = points[0][0]; base = max(p[1] for p in points); width = points[-1][0]-left; height = base-min(p[1] for p in points)
    require(width > 0 and height > 0, 'TAB_BEND_PRINTED_RISE')
    duration = _ratio(row['knots'][-1]['time'])
    tolerance = 1e-7 * max(1, width, height)
    for point, knot in zip(points, row['knots']):
        require(abs(point[0]-(left+width*float(_ratio(knot['time'])/duration))) <= tolerance
            and abs(point[1]-(base-height*knot['offset_semitones']/row['amount_semitones'])) <= tolerance,
            'TAB_BEND_PRINTED_PHASE_SHAPE')
    anchor = row['native_anchor_geometry']
    require(anchor.get('kind') == 'point' and anchor.get('frame') == 'CLEAN_PX'
        and type(anchor.get('points')) is list and len(anchor['points']) == 1
        and type(anchor['points'][0]) is list and len(anchor['points'][0]) == 2
        and all(type(v) in (int, float) and math.isfinite(v) for v in anchor['points'][0])
        and anchor['points'][0][0] < left
        and anchor['points'][0][1] < min(p[1] for p in points), 'TAB_BEND_NATIVE_ANCHOR_LANE')
    clean_linear_geometry(anchor, prefix='TAB_BEND_ANCHOR')
    for role, tip, sign in [('prebend_arrow' if row['kind']=='prebend_release' else 'rise_arrow', points[0] if row['kind']=='prebend_release' else points[1], -1), *(
            [('release_arrow', points[-1], 1)] if row['kind'].endswith('release') else [])]:
        arrow = primitives[role]['geometry']
        p = arrow.get('points', [])
        if len(p) == 4 and p[0] == p[-1]:
            p = p[:-1]
        require(arrow.get('kind') == 'polygon' and arrow.get('frame') == 'CLEAN_PX'
            and len(p) == 3 and all(len(q) == 2 and all(type(v) in (int, float) and math.isfinite(v) for v in q) for q in p),
            'TAB_BEND_ARROW_GEOMETRY')
        require(all(abs(a-b) <= tolerance for a,b in zip(p[0],tip))
            and p[1][0] < tip[0] < p[2][0] and (p[1][1]-tip[1])*sign < 0
            and abs(p[1][1]-p[2][1]) <= tolerance, 'TAB_BEND_ARROW_TIP_DIRECTION')


def validate_actual_bends(semantic, visual, alignment, transform, *, _capture_map=None):
    source = validate_source_bends(semantic)
    actual = visual['tablature'].get('bends', [])
    clean = alignment['tablature'].get('bends', [])
    expected = {k for k,row in source.items() if row['event_id'] in alignment['event_ids']}
    require(type(actual) is list and type(clean) is list and len(actual) == len(clean) == len(expected)
        and {r.get('bend_id') for r in actual} == {r.get('bend_id') for r in clean} == expected,
        'TAB_BEND_ACTUAL_PAGE_MEMBERSHIP')
    # Historical no-bend samples need no new alignment link fields. Their
    # empty membership was checked above; forged bend rows still reject.
    if not expected:
        return
    from .primitive_transport import PrimitiveTransport
    replay = PrimitiveTransport(transform['transform'], page_map=_capture_map) if transform is not None else None
    objects = {o['visual_id']:o for o in visual['objects']}
    links = {l['visual_id']:l for l in alignment['links']}
    regions = {r['region_id']:r for r in visual['text_regions']}
    for row in actual:
        declaration = source[row['bend_id']]
        before = next(r for r in clean if r['bend_id'] == row['bend_id'])
        label = ('pre ' if row['kind']=='prebend_release' else '') + ('1/2' if declaration['amount_semitones'] == 1 else 'full')
        require(all(row.get(k) == declaration[k] == before.get(k) for k in (FIELDS | ({'event_ids','note_ids'} if declaration['policy_id']=='fretted-tie-chain-bend-v2' else set())))
            and row.get('actual_label') == label and row.get('source_endpoint_validation') == 'PASSED'
            and row.get('geometry_policy') == 'native-note-measure-bend-lane-v1', 'TAB_BEND_ACTUAL_SOURCE')
        obj, link, region = objects.get(row['visual_id']), links.get(row['visual_id']), regions.get(row['region_id'])
        require(obj is not None and obj.get('class_key') == 'tablature_'+row['kind']
            and obj.get('bend_id') == row['bend_id'] and obj.get('source_svg_id') == row['bend_id']
            and obj.get('semantic_event_ids') == row.get('event_ids',[row['event_id']]) and obj.get('tone_ids') == row.get('note_ids',[row['note_id']])
            and obj.get('source_shape_numbers') == row['source_shape_numbers']
            and link is not None and link.get('bend_id') == row['bend_id'] and link.get('event_ids') == row.get('event_ids',[row['event_id']])
            and link.get('note_ids') == row.get('note_ids',[row['note_id']]) and not link.get('relation_ids'), 'TAB_BEND_OBJECT_LINK')
        require(region is not None and region.get('role') == 'tablature_bend' and region.get('text') == label
            and region.get('bend_id') == row['bend_id'] and region.get('source_svg_id') == row['bend_id']
            and region.get('event_ids') == row.get('event_ids',[row['event_id']]) and region.get('note_ids') == row.get('note_ids',[row['note_id']])
            and region.get('part_id') == row['part_id'], 'TAB_BEND_AMOUNT_TEXT_BINDING')
        require(len(set(row['source_shape_numbers'])) == len(row['source_shape_numbers'])
            and set(region['source_shape_numbers']) < set(row['source_shape_numbers'])
            and all(p['shape_number'] in row['source_shape_numbers'] for p in row['primitives']), 'TAB_BEND_SHAPE_MEMBERSHIP')
        require(type(row['primitives']) is list and type(before['primitives']) is list
            and len(row['primitives']) == len(before['primitives'])
            and all(type(p) is dict and set(p) == {'role', 'shape_number', 'geometry'} for p in row['primitives']+before['primitives'])
            and len({p['shape_number'] for p in row['primitives']}) == len(row['primitives'])
            and all((a['role'], a['shape_number']) == (b['role'], b['shape_number'])
                    for a,b in zip(before['primitives'],row['primitives'])), 'TAB_BEND_PRIMITIVE_CORRESPONDENCE')
        event = next(e for e in semantic['events'] if e['event_id'] == row['event_id'])
        require(all(obj.get(k) == link.get(k) == region.get(k) == event[k]
                    for k in ('semantic_staff_id', 'display_staff_id', 'voice_id')),
                'TAB_BEND_ACTUAL_OWNERSHIP')
        _clean_bend_geometry(before)
        if transform is None:
            require(row == before, 'TAB_BEND_CLEAN_GEOMETRY_PARITY')
            carrier = [o for o in visual['objects'] if o.get('tone_ids') == [row['note_id']]
                and (o['class_key'].startswith('notehead_') or o['class_key'] == 'tablature_fret')]
            require(len(carrier) == 1, 'TAB_BEND_SINGLE_NATIVE_CARRIER')
            x = before['native_anchor_geometry']['points'][0][0]
            box = carrier[0]['geometry']['bbox_xyxy']
            require(box[0]-1 <= x <= box[2]+1, 'TAB_BEND_ANCHOR_POSITION')
        else:
            for a,b in zip(before['primitives'],row['primitives'],strict=True):
                replay.validate(a['geometry'], b['geometry'], prefix='TAB_BEND')
            replay.validate(before['native_anchor_geometry'], row['native_anchor_geometry'], prefix='TAB_BEND_ANCHOR')


def validate_bend_capture_parent(semantic, visual, alignment, clean_payload):
    """The retained alignment must be the actual packaged clean parent's bends."""
    clean = clean_payload.get('visual_truth', clean_payload)
    require(visual.get('coordinate_space') == 'DEGRADED_PX' and clean.get('coordinate_space') == 'CLEAN_PX'
        and clean.get('source') == 'actual_final_svg'
        and all(clean.get(k) == visual.get(k) for k in ('score_id', 'page_id', 'page_no', 'view_id')),
        'TAB_BEND_CAPTURE_CLEAN_FRAME_BINDING')
    require(alignment.get('tablature', {}).get('bends') == clean.get('tablature', {}).get('bends'),
            'TAB_BEND_CAPTURE_CLEAN_PRIMITIVE_BINDING')
    validate_actual_bends(semantic, clean, alignment, None)
    expected = {o['visual_id']: o for o in clean['objects'] if 'bend_id' in o}
    actual = {o['visual_id']: o for o in visual['objects'] if 'bend_id' in o}
    require(set(expected) == set(actual), 'TAB_BEND_CAPTURE_OBJECT_MEMBERSHIP')
    for identity, obj in actual.items():
        require(all(obj.get(k) == expected[identity].get(k) for k in ('bend_id', 'class_key',
            'source_svg_id', 'source_shape_numbers', 'semantic_event_ids', 'tone_ids', 'semantic_staff_id',
            'display_staff_id', 'voice_id', 'system_id', 'engraving_system_id', 'page_id')),
            'TAB_BEND_CAPTURE_OBJECT_OWNERSHIP')
