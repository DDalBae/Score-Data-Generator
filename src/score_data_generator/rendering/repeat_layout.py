"""Align existing native two-bar repeat ink to other parts' real bar boundary."""
import json
from xml.etree import ElementTree as ET
from score_data_generator.contracts import canonical_sha256
from score_data_generator.visual.semantic_join import source_id
from score_data_generator.visual.geometry import geometry_for_shape
from score_data_generator.geometry.frames import PageFrames

RECEIPT='data-omr-repeat-boundary-layout'
POLICY='native-two-bar-boundary-alignment-v1'

def _index(payload,raster_size):
    from .svg_index import SvgIndex
    from score_data_generator.geometry.affine import numbers
    size=raster_size or tuple(round(v) for v in numbers(ET.fromstring(payload).get('viewBox',''))[2:])
    return SvgIndex(payload,size)


def boundaries(index,score,engraving):
    from score_data_generator.notation.repeat_display import displayed_repeats
    from score_data_generator.notation.score_display import staff_numbers,voice_bindings
    source=score.as_mapping() if not isinstance(score,dict) else score
    rows=[r for r in displayed_repeats(source,engraving) if r.get('unit_measures')==2]
    if not rows or len(source['staves'])==1:return []
    staffs=staff_numbers(source);voices=voice_bindings(source);result=[]
    visible=lambda i,k:[n for n in index.source_instances(i) if n.get('class')==k and not index.hidden[n]]
    actual_measures={source_id(n) for n in index.elements if n.get('class')=='measure' and not index.hidden[n]}
    for row in rows:
        if row['target_measure_id'] not in actual_measures:continue
        nodes=visible(row['repeat_id'],'mRpt2')
        if len(nodes)!=1:raise ValueError('REPEAT_BOUNDARY_NATIVE_CARRIER')
        node=nodes[0];shapes=index.descendant_shapes(node)
        if len(shapes)!=3:raise ValueError('REPEAT_BOUNDARY_NATIVE_SHAPES')
        stroke=geometry_for_shape(index,shapes[1]);other=[]
        if stroke['kind']!='polyline' or len({p[0] for p in stroke['points']})!=1:
            raise ValueError('REPEAT_BOUNDARY_NATIVE_STROKE')
        for voice,binding in voices.items():
            if voice==row['voice_id']:continue
            identity=row['repeat_id']+'_boundary_'+voice
            matches=visible(identity,'barLine')
            if len(matches)!=1:raise ValueError('REPEAT_BOUNDARY_OTHER_PART_CARRIER')
            bar=matches[0];parts=index.descendant_shapes(bar)
            staff=index.ancestor(bar,'staff');layer=index.ancestor(bar,'layer')
            if (len(parts)!=1 or source_id(index.ancestor(bar,'measure'))!=row['target_measure_id']
                    or staff is None or staff.get('data-n')!=str(staffs[binding['display_staff_id']])
                    or layer is None or layer.get('data-n')!=str(binding['layer_number'])):
                raise ValueError('REPEAT_BOUNDARY_OTHER_PART_OWNER')
            shape=parts[0];geometry=geometry_for_shape(index,shape)
            if geometry['kind']!='polyline' or len({p[0] for p in geometry['points']})!=1:
                raise ValueError('REPEAT_BOUNDARY_OTHER_PART_STROKE')
            other.append({'voice_id':voice,'staff_id':binding['display_staff_id'],
                'source_svg_id':identity,'shape_number':shape.shape_number,'x':geometry['points'][0][0]})
        if max(r['x'] for r in other)-min(r['x'] for r in other)>1e-7:
            raise ValueError('REPEAT_BOUNDARY_OTHER_PARTS_MISALIGNED')
        result.append({'repeat_id':row['repeat_id'],'node':node,'stroke':stroke,
            'x':stroke['points'][0][0],'target_x':other[0]['x'],'ordinary':other})
    return result


def _rows(index,score,engraving):
    frame=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster;result=[]
    for row in boundaries(index,score,engraving):
        node=row['node'];matrix=frame@index.matrices[node]
        if abs(matrix.b)>1e-9 or abs(matrix.c)>1e-9 or matrix.a<=0:
            raise ValueError('REPEAT_BOUNDARY_HORIZONTAL_FRAME')
        delta=row['target_x']-row['x'];original=node.get('transform')
        final=original if abs(delta)<1e-8 else ((original+' ' if original else '')+f'translate({delta/matrix.a:.12g},0)')
        result.append({'repeat_id':row['repeat_id'],'original_transform':original,'final_transform':final,
            'original_x_px':row['x'],'boundary_x_px':row['target_x'],'shift_x_px':delta,
            'ordinary':row['ordinary'],'node':node})
    return result


def finalize_repeat_boundaries(payload,score,engraving,raster_size):
    from score_data_generator.notation.repeat_display import displayed_repeats
    source=score.as_mapping()
    if len(source['staves'])==1 or not any(r.get('unit_measures')==2 for r in displayed_repeats(source,engraving)):
        return payload
    # The receipt uses the SVG viewport, independently of a consumer's raster.
    index=_index(payload,None)
    if index.root.get(RECEIPT) is not None:raise ValueError('REPEAT_BOUNDARY_ALREADY_FINALIZED')
    rows=_rows(index,score,engraving)
    if not rows:return payload
    for row in rows:
        if row['final_transform'] is not None:row['node'].set('transform',row['final_transform'])
    receipt={'policy_id':POLICY,'semantic_sha256':canonical_sha256(source),
        'rows':[{k:v for k,v in row.items() if k!='node'} for row in rows]}
    index.root.set(RECEIPT,json.dumps(receipt,sort_keys=True,separators=(',',':')))
    return ET.tostring(index.root,encoding='utf8',xml_declaration=True)


def validate_repeat_boundaries(index,score,engraving):
    from .svg_index import SvgIndex
    index=_index(ET.tostring(index.root,encoding='utf8'),None)
    actual=boundaries(index,score,engraving);raw=index.root.get(RECEIPT)
    if not actual:
        if raw is not None:raise ValueError('REPEAT_BOUNDARY_UNREQUESTED_RECEIPT')
        return
    if raw is None:raise ValueError('REPEAT_BOUNDARY_MISSING_RECEIPT')
    receipt=json.loads(raw);source=score.as_mapping()
    if receipt.get('policy_id')!=POLICY or receipt.get('semantic_sha256')!=canonical_sha256(source):
        raise ValueError('REPEAT_BOUNDARY_RECEIPT_SOURCE')
    restored=SvgIndex(ET.tostring(index.root,encoding='utf8'),index.raster_size)
    restored.root.attrib.pop(RECEIPT)
    if [r.get('repeat_id') for r in receipt['rows']]!=[r['repeat_id'] for r in actual]:
        raise ValueError('REPEAT_BOUNDARY_RECEIPT_MEMBERSHIP')
    for saved,row in zip(receipt['rows'],actual,strict=True):
        if abs(row['x']-row['target_x'])>1e-7 or row['node'].get('transform')!=saved['final_transform']:
            raise ValueError('REPEAT_BOUNDARY_FINAL_ALIGNMENT')
        node=next(n for n in restored.source_instances(row['repeat_id']) if n.get('class')=='mRpt2')
        if saved['original_transform'] is None:node.attrib.pop('transform',None)
        else:node.set('transform',saved['original_transform'])
    before=SvgIndex(ET.tostring(restored.root,encoding='utf8'),index.raster_size)
    expected=[{k:v for k,v in r.items() if k!='node'} for r in _rows(before,score,engraving)]
    if receipt['rows']!=expected:raise ValueError('REPEAT_BOUNDARY_RECEIPT_REPLAY')
