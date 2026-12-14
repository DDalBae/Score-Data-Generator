"""Bundled diamond reference beside an actual native fret, never an attack."""
from xml.etree import ElementTree as ET
import re
from score_data_generator.notation.harmonics import bindings

SVG = '{http://www.w3.org/2000/svg}'
BACKEND = 'source-owned-tab-harmonic-reference-v1'


def add(root, score, engraving, outliner):
    from score_data_generator.core.tablature import is_tab_view
    if not is_tab_view(score) or not bindings(score):
        return
    if outliner is None or engraving is None:
        raise ValueError('TAB_HARMONIC_QUALIFIED_FONT_REQUIRED')
    if any(n.get('data-harmonic-backend') for n in root.iter()):
        raise ValueError('TAB_HARMONIC_ALREADY_APPLIED')
    layout = engraving.as_mapping() if hasattr(engraving,'as_mapping') else engraving
    family = layout['font_family']
    face = outliner.music_text.face(family, 'E0DB')
    parents = {c:p for p in root.iter() for c in p}
    notes = {n.get('data-id'):n for n in root.iter() if n.get('class')=='note'}
    def ancestor(n, cls):
        while n is not None:
            if cls in n.get('class','').split():
                return n
            n = parents.get(n)
    for r in bindings(score):
        base = notes.get(r.note_id)
        if base is None:
            continue
        staff = ancestor(base, 'staff'); group = ancestor(base, 'tabGrp')
        texts = list(base.iter(SVG+'text'))
        if staff is None or group is None or len(texts)!=1:
            raise ValueError('TAB_HARMONIC_NATIVE_FRET_OWNER')
        lines = [re.fullmatch(r'M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)',n.get('d',''))
            for n in staff if n.tag==SVG+'path']
        ys = sorted({float(m[2]) for m in lines if m and m[2]==m[4]})
        if len(ys)!=6 or ys[1]<=ys[0]:
            raise ValueError('TAB_HARMONIC_ACTUAL_STRING_SCALE')
        space = ys[1]-ys[0]; x = float(texts[0].get('x')); y = float(texts[0].get('y'))
        node = ET.SubElement(group,SVG+'g',{'class':'note','data-id':r.control_id+'_touch',
            'data-type':'harmonic-touch-reference','data-corresp':'#'+r.note_id,
            'data-pname':r.touch_pitch.step,'data-oct':str(r.touch_pitch.octave),'data-head.shape':'diamond',
            'data-harmonic-backend':BACKEND,'data-native-fret-anchor':f'{x:.12g} {y:.12g}'})
        scale = .72*4*space/face['units']
        ET.SubElement(node,SVG+'path',{'d':face['path'],'stroke':'none','fill':'black',
            'transform':f'translate({x+.7*space:.12g},{y-.55*space:.12g}) scale({scale:.12g},{-scale:.12g})',
            'data-music-codepoint':'E0DB','data-music-family':family,
            'data-music-css-sha256':face['css_sha256'],'data-music-font-sha256':face['font_sha256'],
            'data-music-glyph-sha256':face['glyph_sha256'],'data-notation-control':r.control_id,
            'data-source-owned-provider':BACKEND})


PLACEMENT_RECEIPT = 'data-omr-tab-harmonic-placement'


def finalize_placement(payload, score, engraving, raster_size):
    """Place existing diamonds after fret outlining/centering, before truth.

    Omission is a byte no-op. Selected placement starts from native finalizer
    input, moves no fret/line/stem, and does not change any glyph/font size.
    Subsequent slur/text/page audits still check the complete actual result.
    """
    from score_data_generator.notation.tab_harmonic_placement import selection, ALGORITHM
    selected = selection(engraving)
    if selected is None:
        return payload
    selected.validate_source(score)
    from score_data_generator.core.tablature import is_tab_view
    if not is_tab_view(score):
        return payload
    from score_data_generator.contracts import canonical_sha256
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.geometry.readability_paths import actual_contours, has_filled_ink
    from score_data_generator.geometry.tab_harmonic import choose_placement
    from .svg_index import SvgIndex
    import json
    layout = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    # The ordinary finalizer supports omitted raster_size too. Use the same
    # page policy frame instead of treating native units as pixels.
    if raster_size is None:
        scale = layout['page_layout'].get('raster_scale', 40)
        raster_size = (round(layout['page_width']*scale/100), round(layout['page_height']*scale/100))
    index = SvgIndex(payload, raster_size)
    if index.root.get(PLACEMENT_RECEIPT) is not None:
        raise ValueError('TAB_HARMONIC_PLACEMENT_RAW_INPUT_REQUIRED')
    frame = PageFrames(index.root_viewbox, raster_size).svg_to_raster
    margin = layout['page_layout']['margin_mm']*10*raster_size[0]/layout['page_width']
    page = (margin, margin, raster_size[0]-margin, raster_size[1]-margin)

    def outline_box(shape):
        if not shape.visible or not has_filled_ink(index, shape.element):
            return None
        tag = shape.element.tag.rsplit('}', 1)[-1]
        if tag in {'path', 'use'}:
            contours = actual_contours(index, shape)
        elif tag in {'polygon', 'rect'}:
            contours = (tuple(frame.apply(*p) for p in shape.points),)
        else:
            return None  # Ordinary final audit owns strokes/unsupported ink.
        contours = [c for c in contours if len(c) >= 3 and abs(sum(a[0]*b[1]-a[1]*b[0]
            for a,b in zip(c, (*c[1:], c[0])))) > 1e-9]
        points = [p for contour in contours for p in contour]
        # Include exact transformed curve bounds as a conservative supplement
        # to flattened contours, so placement cannot exploit flattening error.
        if points and shape.bbox is not None:
            points.extend((frame.apply(shape.bbox[0],shape.bbox[1]),frame.apply(shape.bbox[2],shape.bbox[3])))
        return (min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)) if points else None

    records = []
    for binding in bindings(score):
        bases = index.source_instances(binding.note_id)
        references = index.source_instances(binding.control_id+'_touch')
        if not bases and not references:
            continue
        # Native MEI keeps a non-ink annot with this source identity. The
        # qualified diamond added above is a separate actual note carrier.
        # Select that carrier explicitly; do not confuse semantic annotations
        # with duplicated ink, or silently ignore an extra visible owner.
        heads = [node for node in references if node.get('data-harmonic-backend') == BACKEND]
        if len(bases) != 1 or len(heads) != 1:
            raise ValueError('TAB_HARMONIC_PLACEMENT_SOURCE_OWNER')
        base, head = bases[0], heads[0]
        group = index.ancestor(base, 'tabGrp')
        if (group is None or index.ancestor(head, 'tabGrp') is not group
                or any(not {'annot','harmonic-touch-reference'} <= set(node.get('class','').split())
                    or node.get('data-harmonic-backend') is not None
                    or index.ancestor(node, 'tabGrp') is not group
                    or index.descendant_shapes(node)
                    for node in references if node is not head)):
            raise ValueError('TAB_HARMONIC_PLACEMENT_SOURCE_OWNER')
        staff = index.ancestor(base, 'staff')
        if staff is None or index.ancestor(head, 'staff') is not staff:
            raise ValueError('TAB_HARMONIC_PLACEMENT_SOURCE_STAFF')
        lines = [re.fullmatch(r'M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)', n.get('d',''))
            for n in staff if n.tag == SVG+'path']
        ys = sorted({float(m[2]) for m in lines if m and m[2] == m[4]})
        if len(ys) != 6 or ys[1] <= ys[0] or any(abs(b-a-(ys[1]-ys[0])) > 1e-6 for a,b in zip(ys,ys[1:])):
            raise ValueError('TAB_HARMONIC_ACTUAL_STRING_SCALE')
        matrix = frame @ index.matrices[staff]
        if abs(matrix.b)+abs(matrix.c) > 1e-9 or matrix.a <= 0 or matrix.d <= 0:
            raise ValueError('TAB_HARMONIC_PLACEMENT_FRAME')
        space = (ys[1]-ys[0])*matrix.d
        base_shapes = [s for s in index.descendant_shapes(base)
            if index.ancestor(s.element, 'omr-text-outline') is not None]
        boxes = [box for s in base_shapes if (box := outline_box(s)) is not None]
        shapes = [s for s in index.descendant_shapes(head) if s.visible]
        if not boxes or len(shapes) != 1 or (diamond := outline_box(shapes[0])) is None:
            raise ValueError('TAB_HARMONIC_PLACEMENT_OUTLINE_REQUIRED')
        base_box = (min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
        own = {s.shape_number for s in (*base_shapes, *shapes)}
        obstacles = []
        for other in index.shapes:
            if other.shape_number in own or not other.visible or other.bbox is None:
                continue
            coarse = [frame.apply(other.bbox[0],other.bbox[1]),frame.apply(other.bbox[2],other.bbox[3])]
            if coarse[1][0] < diamond[0]-3*space or coarse[0][0] > diamond[2]+3*space or coarse[1][1] < diamond[1]-3*space or coarse[0][1] > diamond[3]+3*space:
                continue
            if (box := outline_box(other)) is not None:
                obstacles.append(box)
        dx, dy = choose_placement(base_box, diamond, obstacles, space, page)
        original = head.get('transform')
        parent_matrix = frame @ index.matrices[index.parents[head]]
        inv = parent_matrix.inverse()
        origin, shifted = inv.apply(0,0), inv.apply(dx,dy)
        translation = f'translate({shifted[0]-origin[0]:.12g},{shifted[1]-origin[1]:.12g})'
        if dx or dy:
            head.set('transform', translation + (' '+original if original else ''))
        records.append(dict(control_id=binding.control_id,note_id=binding.note_id,
            original_transform=original,actual_transform=head.get('transform'),
            translation_px=[dx,dy],actual_fret_bbox_px=list(base_box),
            input_diamond_bbox_px=list(diamond),string_space_px=space,
            glyph_path_sha256=canonical_sha256(shapes[0].element.get('d'))))
        # Reindex only after the selected diamond moves, so another diamond
        # cannot reuse an obsolete obstacle position.
        index = SvgIndex(ET.tostring(index.root, encoding='utf-8'), raster_size)
    index.root.set(PLACEMENT_RECEIPT,json.dumps(dict(policy=selected.as_mapping(),algorithm=ALGORITHM,
        source_sha256=canonical_sha256(score.as_mapping()),engraving_sha256=canonical_sha256(layout),
        scope='actual_outline_envelope_placement_not_exact_ink',placements=records),sort_keys=True,separators=(',',':')))
    return ET.tostring(index.root,encoding='utf-8',xml_declaration=True)
