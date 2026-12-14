"""Fresh slur path/owner checks using only package bytes and pure geometry.

No renderer, native API, run directory or producer receipt is consulted.
Child contours retain clean-frame evidence; ordinary replay verifies their
deformed envelopes separately, rather than pretending warped paths are cubic.
"""
from math import isfinite

from .contract import require


def validate_links(source, visual, alignment):
    from score_data_generator.geometry.affine import Affine2D
    from score_data_generator.geometry.slur_ribbon import arc_shape_checks, cubic_bounds
    from score_data_generator.geometry.readability_paths import path_segments
    from score_data_generator.notation.ensemble_display import carrier_maps
    emap, nmap, rmap = carrier_maps(source)
    events = {e['event_id']: e for e in source.get('events', ())}
    slurs = {r['relation_id']: r for r in source.get('relations', ()) if r['kind'] == 'slur'}
    aligned = {r['relation_id']: r for r in alignment['relations']}
    dots = {c['control_id']: c for c in source.get('notation_controls', ())
            if c['kind'] == 'articulation' and c['value'] == 'staccato'}
    # Source endpoints on this page require a printed carrier. Intermediate
    # systems/pages remain the existing document-continuity owner's scope.
    # Sequential sustain can represent ties/beams, never a source slur.
    page_events = set(alignment.get('event_ids', ()))
    expected = {identity for identity, relation in slurs.items()
        if page_events.intersection(relation['event_ids'])}
    for graph in (visual, alignment):
        observed = {r['relation_id']: r for r in graph['relations'] if r['kind'] == 'slur'}
        require(expected <= observed.keys() <= slurs.keys()
            and all(r.get('fragments') for r in observed.values()), 'SLUR_CONTOUR_REQUIRED_FRAGMENT')
        for row in graph['relations']:
            relation = slurs.get(row['relation_id'])
            for fragment in row.get('fragments', ()):
                actual = fragment.get('slur_contour')
                if relation is None:
                    require(actual is None, 'SLUR_CONTOUR_UNOWNED')
                    continue
                require(type(actual) is dict and set(actual) == {'relation_id', 'native_startid',
                    'native_endid', 'path_frame', 'paths'} and actual['relation_id'] == relation['relation_id']
                    and actual['path_frame'] == 'LOCAL_NATIVE_PATH', 'SLUR_CONTOUR_FIELDS')
                require(all(row.get(k) == relation[k] for k in ('event_ids', 'note_ids', 'kind')),
                    'SLUR_CONTOUR_SOURCE_RELATION')
                anchors = ([nmap[n]['carrier_id'] if n in nmap else n for n in relation['note_ids']]
                    if relation['note_ids'] else [emap[e]['carrier_id'] if e in emap else e for e in relation['event_ids']])
                require(actual['native_startid'] == '#'+anchors[0] and actual['native_endid'] == '#'+anchors[-1],
                    'SLUR_CONTOUR_SOURCE_ANCHORS')
                carrier = rmap.get(relation['relation_id'], {}).get('carrier_id', relation['relation_id'])
                require(fragment.get('source_svg_id') == carrier, 'SLUR_CONTOUR_CARRIER')
                reference = next((f for f in aligned.get(row['relation_id'], {}).get('fragments', ())
                    if f['fragment_id'] == fragment['fragment_id']), None)
                require(reference is not None and reference.get('slur_contour') == actual,
                    'SLUR_CONTOUR_ALIGNMENT_BINDING')
                paths = actual['paths']
                require(type(paths) is list and bool(paths)
                    and [p.get('shape_number') for p in paths] == fragment['shape_numbers'], 'SLUR_CONTOUR_SHAPES')
                staffs = {events[e].get('display_staff_id',events[e].get('semantic_staff_id'))
                    for e in relation['event_ids'] if e in events}
                require(len(staffs) > 0 and None not in staffs, 'SLUR_CONTOUR_EVENT_STAFF')
                for path in paths:
                    require(set(path) == {'shape_number', 'actual_path', 'final_clean_matrix'}, 'SLUR_CONTOUR_PATH_FIELDS')
                    data, values = path['actual_path'], path['final_clean_matrix']
                    require(type(data) is str and 0 < len(data) < 65536 and type(values) is list and len(values) == 6
                        and all(type(v) in {int, float} and isfinite(v) for v in values), 'SLUR_CONTOUR_PATH_BOUND')
                    matrix = Affine2D(*values)
                    matrix.inverse()
                    arc_shape_checks(data, matrix, ordinary=len(staffs) == 1)
                    if graph.get('coordinate_space') != 'DEGRADED_PX':
                        box = fragment.get('geometry', {}).get('bbox_xyxy')
                        require(type(box) is list and len(box) == 4, 'SLUR_CONTOUR_FRAME')
                        contours = [tuple(tuple(matrix.apply(*p) for p in c) for c in contour)
                            for contour in path_segments(data)]
                        bounds=[cubic_bounds(c) for contour in contours for c in contour]
                        require(all(box[0]-1e-5<=b[0]<=b[2]<=box[2]+1e-5
                            and box[1]-1e-5<=b[1]<=b[3]<=box[3]+1e-5 for b in bounds),
                            'SLUR_CONTOUR_ACTUAL_GEOMETRY')
                        contour=contours[0]
                        endpoints=(contour[0][0],contour[len(contour)//2-1][-1])
                        for ordinal, point in enumerate(endpoints):
                            _anchor_zone(graph, fragment, relation, ordinal, point, dots)


def _anchor_zone(graph, fragment, relation, ordinal, point, dots):
    """Check endpoint-near-owner where that source endpoint is on this system.

    Native slurs can attach above a head, fret or its stem. The bounded zone is
    their actual owned union plus two head/fret heights, independent of DPI.
    A page/system continuation has no local endpoint glyph; its boundary is
    handled by the existing document-continuity checks, not a fake note box.
    """
    event=relation['event_ids'][0 if ordinal==0 else -1]
    note=relation['note_ids'][0 if ordinal==0 else -1] if relation['note_ids'] else None
    owned=[o for o in graph.get('objects',())
        if o.get('engraving_system_id')==fragment.get('engraving_system_id')
        and (event in o.get('semantic_event_ids',()) or note is not None and note in o.get('tone_ids',()))]
    heads=[o for o in owned if o.get('class_key','').startswith(('notehead_', 'rhythm_slash_'))
        or o.get('class_key')=='tablature_fret']
    if not heads:
        return
    boxes=[o.get('geometry',{}).get('bbox_xyxy') for o in owned
        if o in heads or o.get('class_key')=='stem']
    require(all(type(b) is list and len(b)==4 for b in boxes), 'SLUR_CONTOUR_ANCHOR_GEOMETRY')
    margin=2*max(o['geometry']['bbox_xyxy'][3]-o['geometry']['bbox_xyxy'][1] for o in heads)
    left,top=min(b[0] for b in boxes),min(b[1] for b in boxes)
    right,bottom=max(b[2] for b in boxes),max(b[3] for b in boxes)
    x, y = point
    require(margin > 0 and left-margin <= x <= right+margin, 'SLUR_CONTOUR_SOURCE_ANCHOR_ZONE')
    if top-margin <= y <= bottom+margin:
        return
    # An articulation between a slur and its own note can displace the tip.
    # Require the actual, source-owned dot to bridge both vertical gaps and
    # overlap the horizontal column. Neither gap has a larger tolerance.
    for obj in owned:
        if obj.get('owner_kind') != 'event_anchored_notation_control':
            continue
        for identity in obj.get('relation_ids', ()):
            control = dots.get(identity)
            if (not control or control['event_ids'] != [event]
                    or note and control['note_ids'] and note not in control['note_ids']
                    or control['staff_id'] != obj.get('display_staff_id')
                    or control['voice_id'] != obj.get('voice_id')
                    or obj.get('notation_role') != 'staccato'
                    or 'articulation:staccato' not in obj.get('notation_feature_keys', ())):
                continue
            side = control['placement']
            if side not in ('above', 'below') or obj.get('class_key') != 'articulation_staccato_' + side:
                continue
            box = obj.get('geometry', {}).get('bbox_xyxy')
            if type(box) is not list or len(box) != 4 or not all(type(v) in (int,float) and isfinite(v) for v in box):
                continue
            l, t, r, b = box
            if not (l < r and t < b and max(left, l) <= min(right, r) and l-margin/2 <= x <= r+margin/2):
                continue
            if side == 'above' and 0 <= top-b <= margin and t-margin <= y <= t:
                return
            if side == 'below' and 0 <= t-bottom <= margin and b <= y <= b+margin:
                return
    require(False, 'SLUR_CONTOUR_SOURCE_ANCHOR_ZONE')


def validate_capture(source, visual, alignment, clean, clean_alignment, transport):
    """Replay slur fragment envelopes separately from retained clean contours.

    ``transport`` is the reader's existing checked map, not a producer warper.
    Nonlinear child geometry is an envelope; its retained cubic path continues
    to describe the clean frame and must remain identical to the clean parent.
    """
    require(clean.get('coordinate_space') == 'CLEAN_PX'
        and visual.get('coordinate_space') == 'DEGRADED_PX'
        and all(clean.get(k) == visual.get(k) for k in ('score_id','page_id','page_no','view_id')),
        'SLUR_CAPTURE_PARENT')
    validate_links(source, clean, clean_alignment)
    def indexed(graph):
        rows = [r for r in graph['relations'] if r['kind'] == 'slur']
        result = {r['relation_id']: r for r in rows}
        require(len(rows) == len(result), 'SLUR_CAPTURE_DUPLICATE_OWNER')
        return result
    before, after = indexed(clean), indexed(visual)
    require(indexed(alignment) == indexed(clean_alignment), 'SLUR_CAPTURE_CLEAN_ALIGNMENT')
    require(before.keys() == after.keys(), 'SLUR_CAPTURE_MEMBERSHIP')
    for identity, original in before.items():
        child = after[identity]
        require({k:v for k,v in original.items() if k != 'fragments'}
            == {k:v for k,v in child.items() if k != 'fragments'}, 'SLUR_CAPTURE_SOURCE_OWNER')
        require([f['fragment_id'] for f in original['fragments']]
            == [f['fragment_id'] for f in child['fragments']], 'SLUR_CAPTURE_FRAGMENT_MEMBERSHIP')
        for fragment, captured in zip(original['fragments'], child['fragments'], strict=True):
            if 'visibility' in fragment:
                from .repeat_ownership import validate_captured_carrier_metadata
                validate_captured_carrier_metadata(fragment, captured, 'SLUR_CAPTURE_FRAGMENT_OWNER')
            else:
                require({k:v for k,v in fragment.items() if k != 'geometry'}
                    == {k:v for k,v in captured.items() if k != 'geometry'}, 'SLUR_CAPTURE_FRAGMENT_OWNER')
            transport.validate(fragment['geometry'], captured['geometry'], prefix='SLUR_CAPTURE_FRAGMENT')
