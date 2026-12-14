"""Shared immutable scene queries: camera ownership and world cast shadows.

Printed charts retain the checked projective sheet inverse. A bounded BVH of
the same world triangles answers opaque directional-light rays; no raster or
material module is imported by portable consumers.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import math

from .sheet_map import SheetMap

SCENE_QUERY_POLICY = "opaque_world_triangles_directional_visibility_v1"


@dataclass(frozen=True)
class SceneQuery:
    surfaces: tuple[tuple[int, SheetMap], ...]

    def __post_init__(self):
        ids = [identity for identity,_ in self.surfaces]
        if not ids or any(type(identity) is not int or not 1<=identity<=255 for identity in ids) or ids != sorted(set(ids)) or len(ids)>16:
            raise ValueError("SCENE_QUERY_SURFACE_IDENTITIES")
        camera = self.surfaces[0][1].camera
        if any(mapping.camera != camera for _,mapping in self.surfaces):
            raise ValueError("SCENE_QUERY_SHARED_CAMERA")

    @classmethod
    def from_model(cls, model):
        return cls(tuple((row["surface_id"],SheetMap.from_mapping(row["map"])) for row in model["surfaces"]))

    def camera_samples(self, x, y, *, counters=None, return_layers=False):
        """Frontmost surface, source x/y, camera depth and local triangle.

        Ascending surface identity wins exact equal-depth ties. Triangle edge
        ownership and inverse residual checks belong to sheet_locations_at.
        """
        import numpy as np
        from .sheet_locations import sheet_locations_at
        x,y = np.broadcast_arrays(np.asarray(x,dtype=float),np.asarray(y,dtype=float))
        if x.size>262144 or not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError("SCENE_QUERY_POINT_BUDGET_OR_FINITE")
        identity=np.zeros(x.shape,dtype=np.uint8)
        depth=np.full(x.shape,np.inf)
        sx,sy=np.full(x.shape,np.nan),np.full(x.shape,np.nan)
        triangle=np.full(x.shape,-1,dtype=np.int32)
        layers={}
        if not x.size:
            result=(identity,sx,sy,depth,triangle)
            return (*result,layers) if return_layers else result
        bounds=(float(x.min()),float(y.min()),float(x.max()),float(y.max()))
        for surface_id,mapping in self.surfaces:
            candidates=mapping.projected_tile_candidates(*bounds)
            if not candidates: continue
            px,py,z,tid=sheet_locations_at(mapping,x,y,candidate_ids=candidates,counters=counters)
            if return_layers: layers[surface_id]=(px,py,z,tid)
            selected=(tid>=0)&(z<depth)
            identity[selected]=surface_id
            sx[selected],sy[selected],depth[selected],triangle[selected]=px[selected],py[selected],z[selected],tid[selected]
        result=(identity,sx,sy,depth,triangle)
        return (*result,layers) if return_layers else result

    @cached_property
    def world_triangles(self):
        return tuple((surface_id,tid,tuple(mapping.surface.vertices_mm[i] for i in ids))
            for surface_id,mapping in self.surfaces for tid,ids in enumerate(mapping.surface.triangle_indices))

    @cached_property
    def ray_offset_mm(self):
        bound=max(abs(c) for _,_,points in self.world_triangles for p in points for c in p)
        return 64*math.ulp(max(1.,bound))

    @cached_property
    def bvh(self):
        bounds=tuple((tuple(min(p[k] for p in tri) for k in range(3)),
            tuple(max(p[k] for p in tri) for k in range(3))) for _,_,tri in self.world_triangles)
        def build(indices):
            low=tuple(min(bounds[i][0][k] for i in indices) for k in range(3))
            high=tuple(max(bounds[i][1][k] for i in indices) for k in range(3))
            if len(indices)<=8: return low,high,indices,None,None
            axis=max(range(3),key=lambda k:high[k]-low[k])
            ordered=tuple(sorted(indices,key=lambda i:(bounds[i][0][axis]+bounds[i][1][axis],i)))
            mid=len(ordered)//2
            return low,high,(),build(ordered[:mid]),build(ordered[mid:])
        return build(tuple(range(len(bounds))))

    @cached_property
    def _light_coefficients_cache(self):
        return {}

    def _directional_coefficients(self,direction):
        """Bounded per-model/light cache; retain each triangle's exact arithmetic.

        Only immutable world vertices and the normalized light enter the key.
        Ray origins, owner exclusion, barycentric tests and sample positions
        remain per query. Divisions retain their original operation order.
        """
        import numpy as np
        key=tuple(float(value) for value in direction)
        cache=self._light_coefficients_cache
        if key not in cache:
            rows=[]
            for surface_id,tid,vertices in self.world_triangles:
                a,b,c=np.asarray(vertices)
                first,second=b-a,c-a
                h=np.cross(direction,second)
                det=float(first@h)
                for array in (a,first,second,h):array.setflags(write=False)
                rows.append((surface_id,tid,a,first,second,h,det))
            if len(cache)>=8:cache.pop(next(iter(cache)))
            cache[key]=tuple(rows)
        return cache[key]

    def directional_visibility(self, position, normal, light, *, owner_surface, owner_triangle, counters=None):
        """Float64 0/1 visibility of one directional light at world points.

        The owner triangle is excluded only for its own starting ray. A scale
        derived roundoff offset and positive-distance test exclude self hits;
        neighboring and opposite sheets remain possible opaque blockers.
        """
        import numpy as np
        position=np.asarray(position,dtype=float)
        normal=np.broadcast_to(np.asarray(normal,dtype=float),position.shape)
        direction=np.asarray(light,dtype=float)
        if position.shape[-1:]!=(3,) or direction.shape!=(3,) or not np.isfinite(position).all() or not np.isfinite(normal).all() or not np.isfinite(direction).all():
            raise ValueError("SCENE_RAY_FINITE_FRAME")
        length=float(np.linalg.norm(direction))
        if length<1e-12: raise ValueError("SCENE_RAY_LIGHT")
        direction=direction/length
        coefficients=self._directional_coefficients(direction)
        shape=position.shape[:-1]
        owner=np.broadcast_to(np.asarray(owner_triangle),shape).ravel()
        flat=position.reshape(-1,3)
        normals=normal.reshape(-1,3)
        result=np.ones(len(flat),dtype=float)
        epsilon=self.ray_offset_mm
        for start in range(0,len(flat),16384):
            stop=min(start+16384,len(flat))
            signs=np.where(normals[start:stop]@direction>=0,1.,-1.)
            origins=flat[start:stop]+epsilon*(normals[start:stop]*signs[:,None]+direction)
            blocked=np.zeros(stop-start,dtype=bool)
            pending=[(self.bvh,np.arange(stop-start,dtype=np.int32))]
            while pending:
                node,selected=pending.pop()
                selected=selected[~blocked[selected]]
                if not len(selected): continue
                low,high,indices,left,right=node
                near=np.full(len(selected),-np.inf); far=np.full(len(selected),np.inf)
                valid=np.ones(len(selected),dtype=bool)
                for axis in range(3):
                    coordinate=origins[selected,axis]
                    if abs(direction[axis])<1e-15:
                        valid&=(coordinate>=low[axis]-epsilon)&(coordinate<=high[axis]+epsilon)
                    else:
                        a=(low[axis]-epsilon-coordinate)/direction[axis]
                        b=(high[axis]+epsilon-coordinate)/direction[axis]
                        near=np.maximum(near,np.minimum(a,b));far=np.minimum(far,np.maximum(a,b))
                selected=selected[valid&(far>=np.maximum(near,epsilon))]
                if not len(selected): continue
                if not indices:
                    pending.extend(((right,selected),(left,selected)))
                    continue
                for index in indices:
                    surface_id,tid,a,first,second,h,det=coefficients[index]
                    chosen=selected[~blocked[selected]]
                    if surface_id==owner_surface:
                        chosen=chosen[owner[start+chosen]!=tid]
                    if not len(chosen): continue
                    if abs(det)<=1e-14: continue
                    relative=origins[chosen]-a
                    u=(relative@h)/det
                    q=np.cross(relative,first)
                    v=(q@direction)/det
                    distance=(q@second)/det
                    hit=(u>=-2e-12)&(v>=-2e-12)&(u+v<=1+2e-12)&(distance>epsilon*2)
                    blocked[chosen[hit]]=True
                    if counters is not None:
                        counters["world_ray_triangle_tests"]=counters.get("world_ray_triangle_tests",0)+len(chosen)
            result[start:stop]=~blocked
        if counters is not None:
            counters["world_directional_rays"]=counters.get("world_directional_rays",0)+len(flat)
        return result.reshape(shape)
