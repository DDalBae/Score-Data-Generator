"""Harmony-owned chord grids in reserved, source-bound SVG system space.

The existing vector grid and text outliner are reused. No music is moved or
painted over. Actual local obstacles bound the placement; page/ink gates still
reject a document that lacks capacity.
"""
from xml.etree import ElementTree as ET
from statistics import median
import re
from .tablature_diagram import draw_grid, SVG

BACKEND='harmony-chord-grid-svg-v1'


def add(root,score,raster_size):
    chart=getattr(getattr(getattr(score,'musical',None),'tablature',None),'harmony_chart',None)
    if chart is None:return
    if any(n.get('class')=='guitar-chart-diagram' for n in root.iter()):
        raise ValueError('GUITAR_CHART_ADAPTER_ALREADY_APPLIED')
    from .svg_index import SvgIndex
    index=SvgIndex(ET.tostring(root),raster_size)
    original=tuple(root.iter())
    occupied=[]
    for d in chart.diagrams:
        measures=[n for n in index.elements if n.get('class')=='measure' and n.get('data-n')==str(d.measure_index)]
        if not measures:continue
        if len(measures)!=1:raise ValueError('GUITAR_CHART_MEASURE_CARRIER')
        measure=measures[0];system=index.ancestor(measure,'system')
        staff=[n for n in measure if n.get('class')=='staff']
        if len(staff)!=1 or system is None:raise ValueError('GUITAR_CHART_SINGLE_STAFF_CARRIER')
        lines=[]
        for shape in index.shapes:
            if shape.element not in set(staff[0]) or shape.bbox is None:continue
            m=re.fullmatch(r'M([-+.\d]+) ([-+.\d]+) L([-+.\d]+) ([-+.\d]+)',shape.element.get('d',''))
            if m and m[2]==m[4]:lines.append(shape)
        ys=sorted({p[1] for s in lines for p in s.points})
        if len(ys) not in (5,6):raise ValueError('GUITAR_CHART_STAFF_LINES')
        space=median(b-a for a,b in zip(ys,ys[1:]))
        left=min(p[0] for s in lines for p in s.points);right=max(p[0] for s in lines for p in s.points)
        # This static chord legend is anchored to the actual measure staff,
        # not to a fabricated note time or a subsequently reflowed text lane.
        anchor=left+space
        scale=space/180.0
        width=max(1000.0,len(d.printed_label)*120.0)*scale
        x=max(left+.6*space,min(anchor,right-width-.6*space))
        if x+width>right:raise ValueError('GUITAR_CHART_HORIZONTAL_CAPACITY')
        boxes=[s.bbox for s in index.shapes if s.visible and s.bbox is not None
            and index.ancestor(s.element,'system') is system and s.bbox[0]<x+width and x<s.bbox[2]]
        bottom=max([ys[-1],*(b[3] for b in boxes),*(b[3] for owner,b in occupied
            if owner is system and b[0]<x+width and x<b[2])])
        # Label baseline then mute/open and the five-fret grid; fixed scale is
        # derived from actual staff space, never page pixels or sample identity.
        baseline=bottom+1.5*space;y=baseline+320*scale
        matrix=index.matrices[measure].inverse()
        g=ET.SubElement(original[index.node_numbers[measure]-1],SVG+'g',{
            'class':'guitar-chart-diagram','data-id':d.diagram_id,'data-harmony-id':d.harmony_id,
            'data-part-id':d.part_id,'data-backend':BACKEND,'data-first-fret':str(d.first_fret),
            'data-geometry-policy':'actual_staff_space_local_clearance_v1','stroke':'black','fill':'none',
            'data-chart-anchor':f'{(anchor-x)/scale} {(ys[-1]-y)/scale}',
            'data-chart-staff-bounds':f'{(left-x)/scale} {(ys[0]-y)/scale} {(right-x)/scale} {(ys[-1]-y)/scale}',
            'transform':f'matrix({matrix.a} {matrix.b} {matrix.c} {matrix.d} {matrix.e} {matrix.f}) translate({x} {y}) scale({scale})'})
        draw_grid(g,d,160,0)
        # Separate label carrier permits exact source text/outline ownership.
        label=ET.SubElement(g,SVG+'g',{'class':'guitar-chart-label'})
        text=ET.SubElement(label,SVG+'text',{'x':'0','y':'-320','font-size':'200px','font-family':'Liberation',
            'text-anchor':'start','stroke':'none','fill':'black','data-chart-text':'label'})
        text.text=d.printed_label
        occupied.append((system,(x,baseline-200*scale,x+width,y+800*scale)))
