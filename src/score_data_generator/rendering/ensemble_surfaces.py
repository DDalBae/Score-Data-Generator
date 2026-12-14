"""Bind native group furniture to explicitly selected physical staff surfaces.

The pinned provider can retain first-system labels and group connectors for a
staff it has hidden. Only that source-owned furniture is adjusted here; actual
note, relation, staff-line and glyph scales remain unchanged.
"""
from xml.etree import ElementTree as ET

from score_data_generator.notation.ensemble_display import selected, system_topology


def measure_number_input(index, graph, engraving):
    """Verify the late final-frame movement, then replay earlier receipts exactly."""
    import json
    from .page_centering import _index
    from .text_lane_layout import _transform
    receipt = 'data-omr-ensemble-measure-number'
    if not any(n.get(receipt) is not None for n in index.elements):
        return index
    if graph.get('ensemble_context') is None:
        raise ValueError('ENSEMBLE_MEASURE_NUMBER_UNSELECTED_RECEIPT')
    restored = _index(ET.tostring(index.root,encoding='utf8'),index.raster_size)
    for node in restored.elements:
        if node.get(receipt) is None:
            continue
        row = json.loads(node.get(receipt))
        if ('mNum' not in node.get('class','').split() or row.get('policy_id') != 'ensemble-number-bracket-clearance-v1'
                or node.get('transform') != _transform(row['translation'])):
            raise ValueError('ENSEMBLE_MEASURE_NUMBER_FINAL_TRANSFORM')
        original = row['translation']['original_transform']
        if original is None:
            node.attrib.pop('transform')
        else:
            node.set('transform',original)
        node.attrib.pop(receipt)
    raw = ET.tostring(restored.root,encoding='utf8',xml_declaration=True)
    expected = ET.fromstring(_measure_numbers(raw,graph,engraving,index.raster_size))
    if ET.tostring(expected) != ET.tostring(index.root):
        raise ValueError('ENSEMBLE_MEASURE_NUMBER_REPLAY')
    return _index(raw,index.raster_size)


def _measure_numbers(payload, graph, engraving, raster_size):
    """Clear a section bracket using its actual envelope, never a fixed pixel shift."""
    if graph.get('ensemble_context') is None:
        return payload
    from .page_centering import _index
    from .text_lane_layout import _translation, _transform
    from .technique_layout import _envelope_obstacles
    from score_data_generator.geometry.staff import _line_points
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.visual.geometry import envelope_for_shapes
    from score_data_generator.visual.semantic_join import source_id
    from score_data_generator.contracts import canonical_json_bytes
    from statistics import median
    receipt = 'data-omr-ensemble-measure-number'
    index = _index(payload, raster_size)
    if any(n.get(receipt) is not None for n in index.elements):
        raise ValueError('ENSEMBLE_MEASURE_NUMBER_REQUIRE_PRISTINE_STAGE')
    targets = [source_id(n) for n in index.elements if 'mNum' in n.get('class','').split() and not index.hidden[n]]
    if not targets:
        return payload
    from score_data_generator.visual.text_readability import audit_text_readability
    actual_failures = audit_text_readability(index)['hard_failures']
    bracket_shapes = {s.shape_number for n in index.elements if n.get('class') == 'grpSym'
        and not index.hidden[n] for s in index.descendant_shapes(n)}
    targets = [i for i in targets if any(i in f['source_ids'] and bracket_shapes.intersection(f['shape_numbers'])
        for f in actual_failures)]
    result = payload
    for identity in targets:
        index = _index(result, raster_size)
        node = next(n for n in index.source_instances(identity) if 'mNum' in n.get('class','').split())
        system, measure = index.ancestor(node, 'system'), index.ancestor(node, 'measure')
        if system is None or measure is None or source_id(measure) not in {m['measure_id'] for m in graph['measures']}:
            raise ValueError('ENSEMBLE_MEASURE_NUMBER_SOURCE_OWNER')
        shapes = index.descendant_shapes(node)
        if not shapes:
            raise ValueError('ENSEMBLE_MEASURE_NUMBER_ACTUAL_GEOMETRY')
        box = envelope_for_shapes(index, shapes)['bbox_xyxy']
        brackets = [n for n in system.iter() if n.get('class') == 'grpSym' and not index.hidden[n]]
        obstacles = [envelope_for_shapes(index, index.descendant_shapes(n))['bbox_xyxy']
            for n in brackets if index.descendant_shapes(n)]
        if not any(all(max(box[i], b[i]) < min(box[i+2], b[i+2]) for i in (0,1)) for b in obstacles):
            continue
        frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
        staff = next(n for n in system.iter() if n.get('class') == 'staff' and not index.hidden[n])
        ys = []
        for line in staff:
            if line.tag.rsplit('}',1)[-1] not in {'path','line','polyline'}:
                continue
            matrix = frame @ index.matrices[line]
            points = [matrix.apply(*p) for p in _line_points(line)]
            if len(points) == 2 and abs(points[0][1]-points[1][1]) < 1e-7:
                ys.append(points[0][1])
        ys = sorted(set(ys))
        if len(ys) != 5:
            raise ValueError('ENSEMBLE_MEASURE_NUMBER_STAFF_SPACE')
        spacing = median(b-a for a,b in zip(ys,ys[1:]))
        margin = engraving['page_layout']['margin_mm']*index.raster_size[0]/210
        for steps in range(1,9):
            delta = -steps*.5*spacing
            moved = [box[0],box[1]+delta,box[2],box[3]+delta]
            padded = [moved[0]-.25*spacing,moved[1]-.25*spacing,moved[2]+.25*spacing,moved[3]+.25*spacing]
            if padded[1] < margin or _envelope_obstacles(index,identity,padded):
                continue
            translation = _translation(index,node,0,delta)
            node.set('transform',_transform(translation))
            node.set(receipt,canonical_json_bytes({'policy_id':'ensemble-number-bracket-clearance-v1',
                'source_id':identity,'measure_id':source_id(measure),'shift_staff_spaces':-steps*.5,
                'staff_space_px':spacing,'translation':translation,
                'original_bbox_clean_px':box,'final_bbox_clean_px':moved,
                'obstacle_model':'conservative_envelope_not_exact_ink'}).decode())
            result = ET.tostring(index.root,encoding='utf8',xml_declaration=True)
            break
        # A missing legal candidate retains the original collision and fails
        # the unchanged whole-page quality gate; it is never hidden.
    return result


def finalize(payload, score, engraving, raster_size):
    graph=score.as_mapping() if hasattr(score,'as_mapping') else score
    if selected(graph) is None:return payload
    from .page_centering import _index
    from .staff_gap_remap import _translate, _move_connector, _set_segment
    from score_data_generator.geometry.staff import _line_points
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.visual.semantic_join import codepoint
    index=_index(payload,raster_size)
    if index.root.get('data-omr-ensemble-surfaces') is not None:
        raise ValueError('ENSEMBLE_SURFACES_REQUIRE_PRISTINE_STAGE')
    frame=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster
    groups={g['group_id']:g for g in graph['staff_groups']}
    by_number={s['number']:s['staff_id'] for s in graph['staves']}
    def members(g):
        return g['staff_ids'] or [s for child in g['child_group_ids'] for s in members(groups[child])]
    def matrix(n):return frame@index.matrices[n]
    def hidden(n):
        n.set('visibility','hidden');n.set('style','display:none')
    for system in [n for n in index.elements if n.get('class')=='system' and not index.hidden[n]]:
        measures=[n for n in system.iter() if n.get('class')=='measure' and not index.hidden[n]]
        visible=set(system_topology(graph,[int(m.get('data-n')) for m in measures])['staff_ids'])
        bounds={}
        for staff in [s for s in measures[0] if s.get('class')=='staff']:
            lines=[(n,_line_points(n)) for n in staff if n.tag.rsplit('}',1)[-1] in {'path','line','polyline'}]
            if not lines:raise ValueError('ENSEMBLE_GROUP_SURFACE_LINES')
            ys=[matrix(n).apply(*p)[1] for n,points in lines for p in points]
            bounds[by_number[int(staff.get('data-n'))]]=(min(ys),max(ys))
        if not visible<=bounds.keys():raise ValueError('ENSEMBLE_GROUP_MISSING_VISIBLE_SURFACE')
        for group in groups.values():
            owned=[s for s in members(group) if s in bounds]
            kept=[s for s in owned if s in visible]
            furniture=[n for n in system.iter() if not index.hidden[n] and (
                n.get('class')=='grpSym' and n.get('data-type')==group['group_id'] or
                n.get('class') in {'label','labelAbbr'} and n.get('data-corresp')=='#'+group['group_id'])]
            if not kept:
                for n in furniture:hidden(n)
                continue
            old_top=min(bounds[s][0] for s in owned);old_bottom=max(bounds[s][1] for s in owned)
            new_top=min(bounds[s][0] for s in kept);new_bottom=max(bounds[s][1] for s in kept)
            if (old_top,old_bottom)==(new_top,new_bottom):continue
            for n in furniture:
                if n.get('class') in {'label','labelAbbr'}:
                    _translate(n,matrix(n),(new_top+new_bottom-old_top-old_bottom)/2)
                    continue
                if group['symbol']=='none':continue
                shapes=index.descendant_shapes(n)
                for shape in shapes:
                    element=shape.element;kind=element.tag.rsplit('}',1)[-1];m=matrix(element)
                    cp=codepoint(element)
                    if cp in {'E003','E004'}:
                        _translate(element,m,(new_top-old_top) if cp=='E003' else (new_bottom-old_bottom))
                    elif kind=='rect' and group['symbol']=='bracket':
                        if abs(m.b)>1e-9 or abs(m.c)>1e-9 or m.d<=0:
                            raise ValueError('ENSEMBLE_BRACKET_RECT_AXIS')
                        element.set('y',format(float(element.get('y'))+(new_top-old_top)/m.d,'.17g'))
                        height=float(element.get('height'))+(new_bottom-old_bottom-new_top+old_top)/m.d
                        if height<=0:raise ValueError('ENSEMBLE_BRACKET_HEIGHT')
                        element.set('height',format(height,'.17g'))
                    elif kind=='path' and group['symbol']=='brace':
                        _move_connector(element,m,old_top,old_bottom,new_bottom-new_top-old_bottom+old_top)
                        _translate(element,m,new_top-old_top)
                    else:raise ValueError('ENSEMBLE_GROUP_UNSUPPORTED_NATIVE_CONNECTOR')
        # The system-start joining line has no event owner. Trim its exact
        # native endpoints to the selected top/bottom staff, never a note.
        old_top=min(b[0] for b in bounds.values());old_bottom=max(b[1] for b in bounds.values())
        new_top=min(bounds[s][0] for s in visible);new_bottom=max(bounds[s][1] for s in visible)
        for element in system:
            if element.tag.rsplit('}',1)[-1] not in {'path','line','polyline'}:continue
            points=_line_points(element);m=matrix(element)
            actual=[m.apply(*p) for p in points]
            if (len(actual)!=2 or abs(actual[0][0]-actual[1][0])>1e-7 or
                    abs(actual[0][1]-old_top)>1e-7 or abs(actual[1][1]-old_bottom)>1e-7):
                raise ValueError('ENSEMBLE_SYSTEM_CONNECTOR_OWNER')
            inverse=m.inverse()
            _set_segment(element,[inverse.apply(actual[0][0],new_top),inverse.apply(actual[1][0],new_bottom)])
    index.root.set('data-omr-ensemble-surfaces','source-owned-visible-groups-v1')
    return ET.tostring(index.root,encoding='utf8',xml_declaration=True)
