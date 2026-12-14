"""Directional gesture envelopes are geometry evidence, never timed pitches."""
from math import isfinite


def _require(condition,code):
    if not condition:raise ValueError('DIRECTIONAL_GESTURE_'+code)


def check_boxes(value, boxes, head, spacing):
    _require(value in {'fall','doit','scoop','plop'} and boxes and spacing>0,'VALUE_OR_INK')
    _require(all(len(b)==4 and all(isfinite(v) for v in b) and b[2]>b[0] and b[3]>b[1]
        for b in [*boxes,head]),'FINITE_GEOMETRY')
    box=[min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)]
    x,y=(head[0]+head[2])/2,(head[1]+head[3])/2
    before=value in {'scoop','plop'};lower=value in {'fall','scoop'}
    _require(box[2]-box[0]>=.25*spacing and box[3]-box[1]>=.25*spacing,'TWO_DIMENSIONAL_CARRIER')
    _require(box[2]<=x+.5*spacing if before else box[0]>=x-.5*spacing,'TEMPORAL_SIDE')
    _require((box[1]+box[3])/2>y if lower else (box[1]+box[3])/2<y,'PITCH_DIRECTION')
    _require(min(abs(box[i]-x) for i in (0,2))<4*spacing
        and min(abs(box[i]-y) for i in (1,3))<2*spacing,'NOTE_ATTACHMENT_DISTANCE')


def validate_native(index,node,shapes,control):
    from score_data_generator.visual.semantic_join import codepoint
    note=index.ancestor(node,'note')
    _require(note is not None and 1<=len(shapes)<=4 and all(codepoint(s.element) is None for s in shapes), 'ACTUAL_VECTOR_INVENTORY')
    heads=[s for s in index.descendant_shapes(note) if index.ancestor(s.element,'notehead') is not None]
    staff=index.ancestor(note,'staff')
    lines=[s for s in index.shapes if index.parents.get(s.element) is staff and s.points
        and len({round(p[1],6) for p in s.points})==1]
    ys=sorted({s.points[0][1] for s in lines})
    _require(len(heads)==1 and len(ys)==5,'NATIVE_HEAD_STAFF')
    check_boxes(control['value'],[s.bbox for s in shapes],heads[0].bbox,ys[1]-ys[0])


def validate_portable(control,objects,visual):
    _require(objects and all(o['class_key']=='directional_gesture' and not o.get('music_glyph_codepoint') for o in objects),'PORTABLE_VECTOR_INVENTORY')
    if visual.get('coordinate_space')!='CLEAN_PX':
        # validate_capture replays these primitives from their clean parent.
        return
    heads=[o for o in visual['objects'] if o['class_key'].startswith('notehead_')
        and control['event_ids'][0] in o.get('semantic_event_ids',())]
    _require(len(heads)==1,'PORTABLE_EXACT_HEAD')
    head=heads[0]
    lines=[o for o in visual['objects'] if o['class_key']=='staff_line'
        and o.get('display_staff_id')==head.get('display_staff_id')
        and o.get('engraving_system_id')==head.get('engraving_system_id')]
    ys=sorted({round((o['geometry']['bbox_xyxy'][1]+o['geometry']['bbox_xyxy'][3])/2,6) for o in lines})
    _require(len(ys)==5,'PORTABLE_STAFF_SPACE')
    check_boxes(control['value'],[o['geometry']['bbox_xyxy'] for o in objects],head['geometry']['bbox_xyxy'],ys[1]-ys[0])


def validate_capture(child, clean_payload, transform):
    from score_data_generator.dataset.primitive_transport import PrimitiveTransport
    clean = clean_payload.get('visual_truth', clean_payload)
    replay = PrimitiveTransport(transform['transform'], conservative_clean_bbox=True)
    wanted = lambda o: o.get('class_key') == 'directional_gesture'
    before = {o['visual_id']:o for o in clean['objects'] if wanted(o)}
    after = {o['visual_id']:o for o in child['objects'] if wanted(o)}
    _require(before.keys() == after.keys(), 'CAPTURE_INVENTORY')
    for identity, original in before.items():
        actual = after[identity]
        _require(all(actual.get(k) == v for k,v in original.items()
            if k not in {'geometry','visibility'}), 'CAPTURE_OWNER')
        replay.validate(original['geometry'], actual['geometry'], prefix='DIRECTIONAL_GESTURE_CAPTURE')
