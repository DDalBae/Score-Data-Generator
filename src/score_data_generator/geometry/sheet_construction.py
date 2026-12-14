"""Construct distinct book cross sections and composed 3D fold rotations.

The returned portable triangle mesh is the entire surface authority. A portable
consumer reconstructs it to bind actual geometry to requested numeric intent;
this pure owner imports no renderer, image runtime or old paper policy.
"""
from __future__ import annotations
import math
import random

from score_data_generator.geometry.sheet_policy import CORNER_PRESET, normalize_sheet_policy
from score_data_generator.geometry.sheet_surface import SheetSurface, dot, cross, unit, _triangle_affine


def _book_section(policy):
    w=policy["width_mm"]
    n=policy["mesh_resolution"]
    # Power spacing resolves the narrow gutter while retaining the whole leaf.
    distances=tuple((i/n)**1.4 for i in range(n+1))
    section=[(0.,0.)]
    opening=(180-policy["opening_angle_degrees"])/2
    for a,b in zip(distances,distances[1:]):
        r=(a+b)/2
        degrees=opening+policy["gutter_angle_degrees"]*math.exp(-r*w/policy["gutter_width_mm"])
        degrees+=policy["bulge_angle_degrees"]*math.sin(2*math.pi*r)
        degrees+=policy["free_edge_angle_degrees"]*math.exp(-(1-r)*w/15)
        theta=math.radians(degrees)
        ds=(b-a)*w
        section.append((section[-1][0]+ds*math.cos(theta),section[-1][1]+ds*math.sin(theta)))
    if policy["gutter_side"]=="left":
        un=distances
    else:
        un=tuple(1-x for x in reversed(distances))
        section=[(-x,z) for x,z in reversed(section)]
    return un,section


def book_edge_height(*,severity="medium",sheet=None):
    """Scalar endpoint of the exact book mesh, without constructing the mesh.

    Preserve the endpoint triangle affine operations, not merely its final
    vertex height: their rounding participates in the 36-step lift solve.
    """
    policy=normalize_sheet_policy("thick_book_leaf",sheet,severity)
    un,section=_book_section(policy)
    i=len(un)-2 if policy["gutter_side"]=="left" else 0
    endpoint=1. if policy["gutter_side"]=="left" else 0.
    uv=((un[i],.5),(un[i+1],.5),(un[i+1],.625))
    p=tuple((section[k][0],(v-.5)*policy["height_mm"],section[k][1])
            for k,v in ((i,.5),(i+1,.5),(i+1,.625)))
    origin,point,su,sv=_triangle_affine(uv,p)
    return point[2]+su[2]*(endpoint-origin[0])+sv[2]*(.5-origin[1])


def _book(width,height,policy):
    w,h=policy["width_mm"],policy["height_mm"]
    un,section=_book_section(policy)
    vn=tuple(i/8 for i in range(9))
    vertices=tuple((x,(v-.5)*h,z) for v in vn for x,z in section)
    return SheetSurface(width,height,w,h,un,vn,vertices)


def _macro(width,height,policy,seed):
    w,h=policy["width_mm"],policy["height_mm"]
    nx=policy["mesh_resolution"]
    ny=min(192,round(nx*h/w))
    un=tuple(i/nx for i in range(nx+1)); vn=tuple(i/ny for i in range(ny+1))
    vertices=[((u-.5)*w,(v-.5)*h,0.) for v in vn for u in un]
    rng=random.Random(seed)
    # Different long axes and signs create wide faces and a non-radial network.
    # A resolved shoulder rotates progressively, with no shading-only ridges.
    hinges=[(-18.,-.18,24.),(53.,.12,-27.),(104.,-.08,21.),(149.,.16,-23.),(24.,.31,15.)]
    for direction,offset,angle in hinges:
        theta=math.radians(direction+rng.uniform(-5,5))
        normal=(math.cos(theta),math.sin(theta),0.)
        axis=(-normal[1],normal[0],0.)
        nearby=[p[2] for p in vertices if abs(dot(p,normal)-offset*w)<12]
        center=(offset*w*normal[0],offset*w*normal[1],sum(nearby)/len(nearby))
        shoulder=40.+rng.uniform(-3.,3.)
        radians=math.radians(angle*policy["fold_strength"])
        result=[]
        for p in vertices:
            rel=tuple(p[k]-center[k] for k in range(3))
            d=dot(rel,normal)
            along=dot(axis,rel)
            # Integrated circular shoulder: broad faces are related by a true
            # rigid rotation. Unlike angle*d, its centreline has unit speed.
            if not radians or d<=-shoulder/2:
                bx,bz,a=d,0.,0.
            else:
                a=radians*min(1.,(d+shoulder/2)/shoulder)
                radius=shoulder/radians
                bx=-shoulder/2+radius*math.sin(a)
                bz=radius*(math.cos(a)-1)
                if d>shoulder/2:
                    bx+=(d-shoulder/2)*math.cos(a)
                    bz-=(d-shoulder/2)*math.sin(a)
            xx=bx+rel[2]*math.sin(a)
            zz=bz+rel[2]*math.cos(a)
            result.append(tuple(center[k]+axis[k]*along+normal[k]*xx+(zz if k==2 else 0.) for k in range(3)))
        vertices=result
    # Remove the rigid centroid translation, preserving every local fold.
    center=tuple(sum(p[k] for p in vertices)/len(vertices) for k in range(3))
    vertices=tuple(tuple(p[k]-center[k] for k in range(3)) for p in vertices)
    return SheetSurface(width,height,w,h,un,vn,vertices)


def build_sheet_surface(preset,width,height,*,severity="medium",seed=0,sheet=None):
    if type(seed) is not int or not 0<=seed<2**63: raise ValueError("SHEET_SEED")
    policy=normalize_sheet_policy(preset,sheet,severity)
    if preset==CORNER_PRESET:
        if policy["curl_angle_degrees"]==0.:
            # The exact public flat_page chart: retain the old book section,
            # vertex ordering, affine arithmetic and 24-step grid.
            flat=normalize_sheet_policy("thick_book_leaf",{
                "opening_angle_degrees":180,"gutter_angle_degrees":0,
                "bulge_angle_degrees":0,"free_edge_angle_degrees":0,
                "mesh_resolution":24},severity)
            return _book(width,height,flat)
        from score_data_generator.geometry.local_corner import build_local_corner_surface
        return build_local_corner_surface(width,height,policy)
    return _book(width,height,policy) if preset=="thick_book_leaf" else _macro(width,height,policy,seed)
