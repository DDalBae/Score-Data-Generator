"""One bounded, non-self-overlapping corner curl on the shared triangle sheet.

The analytic expression places mesh vertices only. Actual positions, tangents
and normals between them belong to SheetSurface's piecewise triangles.
"""
from __future__ import annotations

import math

from .sheet_surface import SheetSurface


def _sinc(value):
    return 1. if value==0. else math.sin(value)/value


def _nodes(total, support, inside_steps, outside_steps, reflected):
    distances=[support*i/inside_steps for i in range(inside_steps+1)]
    distances.extend(support+(total-support)*i/outside_steps for i in range(1,outside_steps+1))
    ascending=tuple(distance/total for distance in distances)
    return tuple(1.-value for value in reversed(ascending)) if reflected else ascending


def build_local_corner_surface(source_width, source_height, policy):
    """Build the positive-angle mesh; the zero limit uses the old book builder."""
    width,height=policy["width_mm"],policy["height_mm"]
    corner=policy["corner"]
    right=corner.endswith("right")
    bottom=corner.startswith("bottom")
    curl_width,curl_extent=policy["curl_width_mm"],policy["curl_extent_mm"]
    if policy["curl_angle_degrees"]<=0.:
        raise ValueError("LOCAL_CORNER_POSITIVE_ANGLE_REQUIRED")
    angle=math.radians(policy["curl_angle_degrees"])
    u_nodes=_nodes(width,curl_width,16,48,right)
    v_nodes=_nodes(height,curl_extent,32,59,bottom)
    vertices=[]
    for v in v_nodes:
        y=height*v
        along=height-y if bottom else y
        for u in u_nodes:
            x=width*u
            across=width-x if right else x
            if across>=curl_width or along>=curl_extent:
                vertices.append((x,y-height/2,0.))
                continue
            a=curl_width-across
            zeta=along/curl_extent
            smooth=6*zeta**5-15*zeta**4+10*zeta**3
            theta=angle*(1-smooth)
            q=theta*a/curl_width
            radius=a*_sinc(q)
            half=q/2
            lift=a*half*_sinc(half)**2
            curved_x=(width-curl_width+radius) if right else (curl_width-radius)
            vertices.append((curved_x,y-height/2,lift))
    surface=SheetSurface(source_width,source_height,width,height,u_nodes,v_nodes,tuple(vertices))
    lower,upper=surface.world_stretch_bounds
    if lower<.65 or upper>1.6:
        raise ValueError("LOCAL_CORNER_WORLD_STRETCH_BUDGET")
    return surface
