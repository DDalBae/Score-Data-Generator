"""Trim the native system connector to its unchanged performing body staves.

Native partial staves reserve vertical space even while hidden. Their reserved
extent is not another performing staff in the original system connector.
"""
from xml.etree import ElementTree as ET


def finalize_ossia_connectors(payload,score,raster_size):
    from score_data_generator.notation.ossia import printed_windows
    if not printed_windows(score):return payload
    from .svg_index import SvgIndex
    index=SvgIndex(payload,raster_size)
    changed=False
    body_numbers={str(s.number) for s in score.staves}
    for system in [n for n in index.elements if n.get('class')=='system' and not index.hidden[n]]:
        measure=next((n for n in system if n.get('class')=='measure' and not index.hidden[n]),None)
        if measure is None:raise ValueError('OSSIA_CONNECTOR_MEASURE')
        staves=[n for n in measure if n.get('class')=='staff' and n.get('data-n') in body_numbers and not index.hidden[n]]
        if len(staves)!=len(body_numbers):raise ValueError('OSSIA_CONNECTOR_BODY_STAVES')
        lines=[index.shape_by_element[c] for n in staves for c in n
            if c in index.shape_by_element and index.shape_by_element[c].visible]
        ys=[y for shape in lines for _,y in shape.points]
        top,bottom=min(ys),max(ys)
        connectors=[index.shape_by_element[n] for n in system if n in index.shape_by_element
            and index.shape_by_element[n].visible]
        if len(connectors)!=1:raise ValueError('OSSIA_CONNECTOR_NATIVE_MEMBERSHIP')
        shape=connectors[0];node=shape.element;points=shape.points
        if (not node.tag.endswith('path') or not points or max(x for x,_ in points)-min(x for x,_ in points)>1e-7
                or min(y for _,y in points)>top+1e-7 or max(y for _,y in points)<bottom-1e-7):
            raise ValueError('OSSIA_CONNECTOR_NATIVE_GEOMETRY')
        inverse=index.matrices[node].inverse()
        a=inverse.apply(points[0][0],top);b=inverse.apply(points[0][0],bottom)
        expected=f'M{a[0]:.12g} {a[1]:.12g} L{b[0]:.12g} {b[1]:.12g}'
        if 'data-ossia-original-connector' in node.attrib:
            if node.get('d')!=expected:raise ValueError('OSSIA_CONNECTOR_REAPPLICATION_MISMATCH')
            continue
        node.set('data-ossia-original-connector',node.get('d',''))
        node.set('data-ossia-connector-policy','body-staves-only-v1')
        node.set('d',expected);changed=True
    return ET.tostring(index.root,encoding='utf8',xml_declaration=True) if changed else payload
