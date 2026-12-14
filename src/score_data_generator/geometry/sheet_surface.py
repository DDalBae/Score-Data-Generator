"""Portable, piecewise planar sheet authority in millimetres.

UV increases right/down.  XYZ is right handed and +Z faces the default camera.
Each grid quad is split from its top-left to bottom-right corner.  Normals and
tangents describe these actual triangles, not an independent shading surface.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property
import math


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _triangle_affine(uv, p):
    """One triangle's original arithmetic, also used by scalar book intent."""
    a,b = uv[1][0]-uv[0][0],uv[2][0]-uv[0][0]
    c,d = uv[1][1]-uv[0][1],uv[2][1]-uv[0][1]
    det = a*d-b*c
    su = tuple(((p[1][k]-p[0][k])*d-(p[2][k]-p[0][k])*c)/det for k in range(3))
    sv = tuple((-(p[1][k]-p[0][k])*b+(p[2][k]-p[0][k])*a)/det for k in range(3))
    return uv[0],p[0],su,sv


def unit(a):
    length = math.sqrt(dot(a, a))
    if length <= 1e-14:
        raise ValueError("SHEET_DEGENERATE_VECTOR")
    return tuple(x/length for x in a)


IDENTITY = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))


def checked_rotation(rotation):
    r = tuple(tuple(float(x) for x in row) for row in rotation)
    if len(r) != 3 or any(len(row) != 3 for row in r):
        raise ValueError("SHEET_ROTATION_SHAPE")
    if any(not math.isfinite(x) for row in r for x in row):
        raise ValueError("SHEET_ROTATION_FINITE")
    if any(abs(dot(r[i], r[j])-(i == j)) > 1e-10 for i in range(3) for j in range(3)) or dot(cross(r[0], r[1]), r[2]) < 1-1e-10:
        raise ValueError("SHEET_ROTATION_NOT_PROPER")
    return r


@dataclass(frozen=True)
class SheetSurface:
    source_width: int
    source_height: int
    width_mm: float
    height_mm: float
    u_nodes: tuple[float, ...]
    v_nodes: tuple[float, ...]
    vertices_mm: tuple[tuple[float, float, float], ...]

    def __post_init__(self):
        if any(type(n) is not int or not 2 <= n <= 16384 for n in (self.source_width, self.source_height)):
            raise ValueError("SHEET_SOURCE_SIZE")
        if any(not math.isfinite(n) or not 1 <= n <= 2000 for n in (self.width_mm, self.height_mm)):
            raise ValueError("SHEET_PHYSICAL_SIZE")
        for name in ("u_nodes", "v_nodes"):
            nodes = tuple(float(x) for x in getattr(self, name))
            if not 2 <= len(nodes) <= 257 or nodes[0] != 0 or nodes[-1] != 1 or any(not math.isfinite(x) for x in nodes) or any(b-a < 1e-7 for a,b in zip(nodes,nodes[1:])):
                raise ValueError("SHEET_UV_GRID")
            object.__setattr__(self, name, nodes)
        vertices = tuple(tuple(float(x) for x in point) for point in self.vertices_mm)
        if len(vertices) != len(self.u_nodes)*len(self.v_nodes) or len(vertices) > 32768 or any(len(p) != 3 or any(not math.isfinite(x) or abs(x)>1e6 for x in p) for p in vertices):
            raise ValueError("SHEET_VERTICES")
        object.__setattr__(self, "vertices_mm", vertices)
        # Every source triangle must have a genuine world area.
        if any(dot(cross(t[2],t[3]),cross(t[2],t[3])) <= 1e-12 for t in self.triangle_affines):
            raise ValueError("SHEET_DEGENERATE_TRIANGLE")

    @cached_property
    def triangle_indices(self):
        n = len(self.u_nodes)
        result = []
        for j in range(len(self.v_nodes)-1):
            for i in range(n-1):
                a,b,c,d = j*n+i,j*n+i+1,(j+1)*n+i,(j+1)*n+i+1
                result.extend(((a,b,d),(a,d,c)))
        return tuple(result)

    @cached_property
    def vertex_uv(self):
        return tuple((u,v) for v in self.v_nodes for u in self.u_nodes)

    @cached_property
    def triangle_affines(self):
        result = []
        for ids in self.triangle_indices:
            uv = [self.vertex_uv[i] for i in ids]
            p = [self.vertices_mm[i] for i in ids]
            result.append(_triangle_affine(uv,p))
        return tuple(result)

    @cached_property
    def boundary_indices(self):
        nx,ny = len(self.u_nodes),len(self.v_nodes)
        return tuple(range(nx)) + tuple(j*nx+nx-1 for j in range(1,ny)) + tuple((ny-1)*nx+i for i in range(nx-2,-1,-1)) + tuple(j*nx for j in range(ny-2,0,-1))

    def triangle_at_uv(self, u, v):
        if not math.isfinite(u) or not math.isfinite(v) or not -1e-12 <= u <= 1+1e-12 or not -1e-12 <= v <= 1+1e-12:
            raise ValueError("SHEET_SOURCE_DOMAIN")
        u,v = min(1.,max(0.,u)),min(1.,max(0.,v))
        i = min(len(self.u_nodes)-2,max(0,bisect_right(self.u_nodes,u)-1))
        j = min(len(self.v_nodes)-2,max(0,bisect_right(self.v_nodes,v)-1))
        x = (u-self.u_nodes[i])/(self.u_nodes[i+1]-self.u_nodes[i])
        y = (v-self.v_nodes[j])/(self.v_nodes[j+1]-self.v_nodes[j])
        return 2*(j*(len(self.u_nodes)-1)+i)+(y>x)

    def position_uv(self, u, v):
        uv,p,su,sv = self.triangle_affines[self.triangle_at_uv(u,v)]
        return tuple(p[k]+su[k]*(u-uv[0])+sv[k]*(v-uv[1]) for k in range(3))

    def tangent_uv(self, u, v):
        return self.triangle_affines[self.triangle_at_uv(u,v)][2:]

    def normal_uv(self, u, v):
        return unit(cross(*self.tangent_uv(u,v)))

    def _arrays(self, u, v):
        import numpy as np
        u,v = np.broadcast_arrays(np.asarray(u,dtype=np.float64),np.asarray(v,dtype=np.float64))
        if np.any(~np.isfinite(u) | ~np.isfinite(v) | (u < -1e-12) | (u > 1+1e-12) | (v < -1e-12) | (v > 1+1e-12)):
            raise ValueError("SHEET_SOURCE_DOMAIN")
        un,vn = np.asarray(self.u_nodes),np.asarray(self.v_nodes)
        i = np.clip(np.searchsorted(un,u,side="right")-1,0,len(un)-2)
        j = np.clip(np.searchsorted(vn,v,side="right")-1,0,len(vn)-2)
        tid = 2*(j*(len(un)-1)+i)+((v-vn[j])/(vn[j+1]-vn[j]) > (u-un[i])/(un[i+1]-un[i]))
        uv=np.asarray([t[0] for t in self.triangle_affines])[tid]
        p=np.asarray([t[1] for t in self.triangle_affines])[tid]
        su=np.asarray([t[2] for t in self.triangle_affines])[tid]
        sv=np.asarray([t[3] for t in self.triangle_affines])[tid]
        return p+su*(u-uv[...,0])[...,None]+sv*(v-uv[...,1])[...,None],su,sv

    def position_uv_arrays(self,u,v):
        return self._arrays(u,v)[0]

    def tangent_uv_arrays(self,u,v):
        return self._arrays(u,v)[1:]

    def normal_uv_arrays(self,u,v):
        import numpy as np
        su,sv=self.tangent_uv_arrays(u,v)
        normal=np.cross(su,sv)
        return normal/np.linalg.norm(normal,axis=-1)[...,None]

    def frame_uv_arrays(self,u,v):
        import numpy as np
        position,su,sv=self._arrays(u,v)
        normal=np.cross(su,sv)
        return position,normal/np.linalg.norm(normal,axis=-1)[...,None]

    @cached_property
    def world_stretch_bounds(self):
        lower,upper=math.inf,0.
        for _,_,su,sv in self.triangle_affines:
            a=dot(su,su)/self.width_mm**2
            b=dot(su,sv)/(self.width_mm*self.height_mm)
            c=dot(sv,sv)/self.height_mm**2
            disc=math.hypot(a-c,2*b)
            lower=min(lower,math.sqrt(max(0.,(a+c-disc)/2)))
            upper=max(upper,math.sqrt((a+c+disc)/2))
        return lower,upper

    def rigidly_placed(self, rotation=IDENTITY, translation=(0.,0.,0.)):
        r=checked_rotation(rotation)
        if len(translation)!=3 or any(not math.isfinite(x) for x in translation):
            raise ValueError("SHEET_TRANSLATION")
        return SheetSurface(self.source_width,self.source_height,self.width_mm,self.height_mm,self.u_nodes,self.v_nodes,tuple(tuple(dot(row,p)+translation[k] for k,row in enumerate(r)) for p in self.vertices_mm))

    def as_mapping(self):
        return {"schema_version":"triangle_sheet_surface_v1","source_width":self.source_width,"source_height":self.source_height,"width_mm":self.width_mm,"height_mm":self.height_mm,"u_nodes":list(self.u_nodes),"v_nodes":list(self.v_nodes),"vertices_mm":[list(p) for p in self.vertices_mm],"triangle_split":"top_left_to_bottom_right","world_units":"millimetres"}

    @classmethod
    def from_mapping(cls,value):
        fields={"schema_version","source_width","source_height","width_mm","height_mm","u_nodes","v_nodes","vertices_mm","triangle_split","world_units"}
        if not isinstance(value,dict) or set(value)!=fields or value["schema_version"]!="triangle_sheet_surface_v1" or value["triangle_split"]!="top_left_to_bottom_right" or value["world_units"]!="millimetres":
            raise ValueError("SHEET_SURFACE_WIRE")
        return cls(*(value[k] for k in ("source_width","source_height","width_mm","height_mm","u_nodes","v_nodes","vertices_mm")))
