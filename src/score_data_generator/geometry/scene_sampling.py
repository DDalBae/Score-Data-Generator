"""Bounded scene quadrature shared by image production and portable targets.

Every frontmost color, page/staff visibility and shadow value uses the same
sample positions. Amodal source fields accumulate independently for both
printed charts, including points geometrically hidden by an opaque cover.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import math

from .sheet_sampling import directional_counts, bilinear_plan, bilinear_samples

SCENE_SAMPLING_POLICY="frontmost_scene_directional_pixel_quadrature_v1"
TILE_SIZE=64


def leaf_box(mapping):
    points=mapping.projected_vertices
    return [max(0,math.floor(min(p[k] for p in points))-2) for k in range(2)]+[
        min((mapping.width,mapping.height)[k],math.ceil(max(p[k] for p in points))+2) for k in range(2)]


@dataclass(frozen=True)
class SceneSamplingPlan:
    query: object

    @cached_property
    def counts(self):
        import numpy as np
        # Only printed leaves sample source rasters. Opaque procedural solids
        # use the explicit two-by-two geometric edge rule, not a fictitious
        # source-texel footprint from their coordinate chart dimensions.
        result={sid:np.asarray(directional_counts(mapping) if sid in (1,2) else
            ((2,2),)*len(mapping.surface.triangle_indices),dtype=np.uint8)
            for sid,mapping in self.query.surfaces}
        for counts in result.values(): counts.setflags(write=False)
        return result

    @cached_property
    def boxes(self):
        return {sid:leaf_box(mapping) for sid,mapping in self.query.surfaces if sid in (1,2)}

    def batches(self,counters=None):
        import numpy as np
        camera=self.query.surfaces[0][1].camera
        for y0 in range(0,camera.height,TILE_SIZE):
            y1=min(camera.height,y0+TILE_SIZE)
            for x0 in range(0,camera.width,TILE_SIZE):
                x1=min(camera.width,x0+TILE_SIZE)
                candidates={sid:mapping.projected_tile_candidates(x0,y0,x1,y1) for sid,mapping in self.query.surfaces}
                if not any(candidates.values()): continue
                counts=np.full((y1-y0,x1-x0,2),2,dtype=np.uint8)
                active=np.zeros(counts.shape[:2],dtype=bool)
                for sid,mapping in self.query.surfaces:
                    for tid in candidates[sid]:
                        a,b,c,d=mapping.projected_triangle_bounds[tid]
                        ax,bx=max(x0,math.floor(a)),min(x1,math.ceil(c))
                        ay,by=max(y0,math.floor(b)),min(y1,math.ceil(d))
                        if ax<bx and ay<by:
                            active[ay-y0:by-y0,ax-x0:bx-x0]=True
                            np.maximum(counts[ay-y0:by-y0,ax-x0:bx-x0],self.counts[sid][tid],
                                out=counts[ay-y0:by-y0,ax-x0:bx-x0])
                for nx,ny in np.unique(counts[active],axis=0):
                    selected=active&(counts[...,0]==nx)&(counts[...,1]==ny)
                    yy,xx=np.nonzero(selected)
                    yy,xx=yy+y0,xx+x0
                    weight=1./(int(nx)*int(ny))
                    for j in range(int(ny)):
                        for i in range(int(nx)):
                            x,y=xx+(i+.5)/nx,yy+(j+.5)/ny
                            hit=self.query.camera_samples(x,y,counters=counters,return_layers=True)
                            if counters is not None:
                                counters["scene_pixel_subpixel_evaluations"]=counters.get("scene_pixel_subpixel_evaluations",0)+len(xx)
                            yield yy,xx,weight,hit

    def centers(self,counters=None):
        import numpy as np
        camera=self.query.surfaces[0][1].camera
        shape=(camera.height,camera.width)
        ids=np.zeros(shape,dtype=np.uint8);depth=np.full(shape,np.inf)
        uv=np.full((*shape,2),np.nan,dtype=np.float32)
        valid={sid:np.zeros((box[3]-box[1],box[2]-box[0]),dtype=bool) for sid,box in self.boxes.items()}
        maps=dict(self.query.surfaces)
        for y0 in range(0,camera.height,TILE_SIZE):
            for x0 in range(0,camera.width,TILE_SIZE):
                yy,xx=np.mgrid[y0:min(camera.height,y0+TILE_SIZE),x0:min(camera.width,x0+TILE_SIZE)]
                identity,sx,sy,z,_,layers=self.query.camera_samples(xx+.5,yy+.5,counters=counters,return_layers=True)
                ids[yy,xx]=identity;depth[yy,xx]=z
                for sid in (1,2):
                    chosen=identity==sid
                    uv[yy[chosen],xx[chosen],0]=sx[chosen]/maps[sid].source_width
                    uv[yy[chosen],xx[chosen],1]=sy[chosen]/maps[sid].source_height
                    if sid in layers:
                        selected=layers[sid][3]>=0
                        box=self.boxes[sid]
                        valid[sid][yy[selected]-box[1],xx[selected]-box[0]]=True
        boundary=np.zeros(shape,dtype=bool)
        boundary[1:]|=ids[1:]!=ids[:-1];boundary[:-1]|=ids[:-1]!=ids[1:]
        boundary[:,1:]|=ids[:,1:]!=ids[:,:-1];boundary[:,:-1]|=ids[:,:-1]!=ids[:,1:]
        return ids,(ids!=0).astype(np.uint8)*255,boundary.astype(np.uint8)*255,depth,uv,valid


def sample_scene_fields(plan,sources,*,light,cast_shadow,shade=None,counters=None):
    """Return amodal fields, separately visible supports, and optional RGB.

    sources maps printed surface IDs to float32 source fields. Scalar fields
    are returned amodally. RGB component fields are ephemeral shader inputs.
    The shade callback receives already sampled source values, actual world
    normals, and directional visibility, so it cannot select different AA.
    """
    import numpy as np
    query=plan.query;maps=dict(query.surfaces)
    camera=maps[1].camera;shape=(camera.height,camera.width)
    pages={}
    for sid,fields in sources.items():
        if sid not in (1,2): raise ValueError("SCENE_SOURCE_FIELDS_PAGE")
        expected=(maps[sid].source_height,maps[sid].source_width)
        for name,array in fields.items():
            if array.shape[:2]!=expected or array.ndim not in (2,3) or not np.isfinite(array).all():
                raise ValueError("SCENE_SOURCE_FIELD_FRAME")
        box=plan.boxes[sid];local=(box[3]-box[1],box[2]-box[0])
        pages[sid]={name:np.zeros(local,dtype=np.float32) for name,array in fields.items() if array.ndim==2}
        pages[sid].update({name:np.zeros(local,dtype=np.float32) for name in
            ("leaf_coverage","geometrically_visible_page_coverage","geometrically_visible_staff_coverage")})
    directional=np.zeros(shape,dtype=np.float32)
    rgb=np.empty((*shape,3),dtype=np.float32) if shade is not None else None
    background=np.asarray((.16,.135,.105),dtype=np.float32)
    if rgb is not None: rgb[:]=background
    for yy,xx,weight,hit in plan.batches(counters):
        ids,_,_,_,_,layers=hit
        # Background was initialized once. Replace its contribution exactly at
        # each frontmost occupied subpixel, including partially covered edges.
        occupied=ids!=0
        if rgb is not None: rgb[yy[occupied],xx[occupied]]-=background*weight
        for sid,(sx,sy,_,tid) in layers.items():
            selected=np.flatnonzero(tid>=0)
            if not len(selected): continue
            mapping=maps[sid]
            values={}
            if sid in sources:
                interpolation=bilinear_plan(sx[selected],sy[selected],(mapping.source_height,mapping.source_width))
                values={name:bilinear_samples(array,interpolation).astype(np.float32) for name,array in sources[sid].items()}
                box=plan.boxes[sid];ly,lx=yy[selected]-box[1],xx[selected]-box[0]
                page=pages[sid]
                page["leaf_coverage"][ly,lx]+=weight
                for name,values_array in values.items():
                    if values_array.ndim==1: page[name][ly,lx]+=values_array*weight
            front=ids[selected]==sid
            chosen=selected[front]
            if not len(chosen): continue
            u,v=sx[chosen]/mapping.source_width,sy[chosen]/mapping.source_height
            world,normal=mapping.surface.frame_uv_arrays(u,v)
            visibility=(query.directional_visibility(world,normal,light,owner_surface=sid,
                owner_triangle=tid[chosen],counters=counters) if cast_shadow else np.ones(len(chosen)))
            directional[yy[chosen],xx[chosen]]+=visibility.astype(np.float32)*weight
            front_values={name:value[front] for name,value in values.items()}
            if sid in sources:
                box=plan.boxes[sid];ly,lx=yy[chosen]-box[1],xx[chosen]-box[0]
                pages[sid]["geometrically_visible_page_coverage"][ly,lx]+=weight
                if "amodal_staff_coverage" in front_values:
                    pages[sid]["geometrically_visible_staff_coverage"][ly,lx]+=front_values["amodal_staff_coverage"]*weight
            if rgb is not None:
                color=shade(sid,front_values,u,v,normal,visibility)
                rgb[yy[chosen],xx[chosen]]+=np.asarray(color,dtype=np.float32)*weight
    for page in pages.values():
        for value in page.values(): np.clip(value,0,1,out=value)
    return rgb,pages,np.clip(directional,0,1)
