"""Actual triangle inverse locations; portable owner with lazy NumPy only."""
import math
from .sheet_map import INVERSE_RESIDUAL_PX


def _count(counters, key, amount=1):
    if counters is not None:
        counters[key] = counters.get(key, 0) + int(amount)


def _inverse_values(transform, tid, x, y, weights):
    """Original raster arithmetic, shared by dense and selected-point queries."""
    import numpy as np
    ids=transform.surface.triangle_indices[tid]
    ps=[p/transform.vertex_depths[i] for p,i in zip(weights,ids)]
    total=ps[0]+ps[1]+ps[2]
    u=sum(p*transform.surface.vertex_uv[i][0] for p,i in zip(ps,ids))/total
    v=sum(p*transform.surface.vertex_uv[i][1] for p,i in zip(ps,ids))/total
    uv,q0,qu,qv=transform.triangle_camera_affines[tid]
    q=[q0[k]+qu[k]*(u-uv[0])+qv[k]*(v-uv[1]) for k in range(3)]
    factor=transform.camera.distance_mm*transform.camera.pixels_per_mm/(transform.camera.distance_mm-q[2])
    residual=np.hypot(transform.camera.principal_point_px[0]+factor*q[0]-x,
                      transform.camera.principal_point_px[1]+factor*q[1]-y)
    return np.clip(u,0,1)*transform.source_width,np.clip(v,0,1)*transform.source_height,1/total,residual


def sheet_locations_at(transform, x, y, *, candidate_ids=None, counters=None,
                       pixel_offset=None, _composite=None):
    """Locate only requested target positions with the original raster inverse.

    IDs on shared edges are owned by the first ascending triangle. Optional
    candidates are conservative IDs from ``projected_tile_candidates``. For
    pixel queries, pass integer columns/rows and ``pixel_offset=(ox,oy)``; this
    preserves the original ceil/floor triangle bounds exactly. Arbitrary x/y
    arrays use continuous target coordinates and the same boundary halo.
    """
    from .page_map import RADIAL_MAP_KIND
    if getattr(transform, "kind", None) == RADIAL_MAP_KIND:
        from .radial_locations import radial_locations_at
        return radial_locations_at(transform, x, y, candidate_ids=candidate_ids,
                                   counters=counters, pixel_offset=pixel_offset)
    import numpy as np
    x,y=np.broadcast_arrays(np.asarray(x,dtype=np.float64),np.asarray(y,dtype=np.float64))
    if np.any(~np.isfinite(x)|~np.isfinite(y)):
        raise ValueError("SHEET_TARGET_FINITE")
    if x.size>16_000_000:
        raise ValueError("SHEET_LOCATION_PIXEL_BUDGET")
    shape=x.shape
    x,y=x.ravel(),y.ravel()
    if pixel_offset is not None:
        ox,oy=pixel_offset
        if not all(math.isfinite(v) and 0<=v<=1 for v in (ox,oy)) or np.any((x!=np.floor(x))|(y!=np.floor(y))):
            raise ValueError("SHEET_PIXEL_QUERY")
        px,py=x,y
        x,y=x+ox,y+oy
    sx=np.full(x.shape,np.nan); sy=sx.copy()
    depth=np.full(x.shape,np.inf); tids=np.full(x.shape,-1,dtype=np.int32)
    _count(counters,"sheet_selected_location_calls")
    _count(counters,"sheet_queried_positions",x.size)
    if not x.size:
        return tuple(a.reshape(shape) for a in (sx,sy,depth,tids))
    if candidate_ids is None:
        candidate_ids=transform.projected_tile_candidates(float(x.min()),float(y.min()),float(x.max()),float(y.max()))
    candidates=tuple(sorted(set(candidate_ids)))
    if any(type(tid) is not int or not 0<=tid<len(transform.projected_triangles) for tid in candidates):
        raise ValueError("SHEET_QUERY_TRIANGLE_IDS")
    bounds=transform.projected_triangle_bounds
    for tid in candidates:
        bx0,by0,bx1,by1=bounds[tid]
        if pixel_offset is None:
            selected=(tids<0)&(x>=bx0-1e-10)&(x<=bx1+1e-10)&(y>=by0-1e-10)&(y<=by1+1e-10)
        else:
            selected=(tids<0)&(px>=math.ceil(bx0-ox-1e-10))&(px<math.floor(bx1-ox+1e-10)+1)&(py>=math.ceil(by0-oy-1e-10))&(py<math.floor(by1-oy+1e-10)+1)
        idx=np.flatnonzero(selected)
        if not idx.size: continue
        xx,yy=x[idx],y[idx]
        a,b,c,d,e,f=transform.triangle_inverse_coefficients[tid]
        w1=c*(xx-a)+d*(yy-b); w2=e*(xx-a)+f*(yy-b); w0=1-w1-w2
        inside=(w0>=-2e-12)&(w1>=-2e-12)&(w2>=-2e-12)
        _count(counters,"sheet_triangle_candidate_point_tests",idx.size)
        if not inside.any(): continue
        idx=idx[inside]
        values=_inverse_values(transform,tid,xx[inside],yy[inside],(w0[inside],w1[inside],w2[inside]))
        if np.any(values[3]>INVERSE_RESIDUAL_PX): raise ValueError("SHEET_INVERSE_RESIDUAL")
        _count(counters,"sheet_inverse_residual_points_checked",idx.size)
        if _composite is not None:
            # The radial owner supplies its actual final query coordinates.
            # Keep the ideal check above and additionally check the returned
            # (clipped and source-scaled) coordinates, before losing this
            # triangle's already selected indices. This avoids regrouping the
            # entire query by triangle after the ideal traversal.
            radial,target_x,target_y=_composite
            u,v=values[0]/transform.source_width,values[1]/transform.source_height
            uv,q0,qu,qv=transform.triangle_camera_affines[tid]
            q=[q0[k]+qu[k]*(u-uv[0])+qv[k]*(v-uv[1]) for k in range(3)]
            factor=transform.camera.distance_mm*transform.camera.pixels_per_mm/(transform.camera.distance_mm-q[2])
            rx,ry=radial.project_ideal(transform.camera.principal_point_px[0]+factor*q[0],
                                      transform.camera.principal_point_px[1]+factor*q[1])
            if np.any(np.hypot(rx-target_x[idx],ry-target_y[idx])>INVERSE_RESIDUAL_PX):
                raise ValueError("RADIAL_COMPOSITE_INVERSE_RESIDUAL")
            _count(counters,"radial_composite_residual_points_checked",idx.size)
            _count(counters,"radial_composite_selected_groups_reused")
        sx[idx],sy[idx],depth[idx]=values[:3]
        tids[idx]=tid
    return tuple(a.reshape(shape) for a in (sx,sy,depth,tids))


def sheet_raster_locations(transform,offset_x=.5,offset_y=.5,*,counters=None):
    from .page_map import RADIAL_MAP_KIND
    if getattr(transform, "kind", None) == RADIAL_MAP_KIND:
        from .radial_locations import radial_raster_locations
        return radial_raster_locations(transform, offset_x, offset_y, counters=counters)
    import numpy as np
    w,h=transform.width,transform.height
    if w*h>16_000_000: raise ValueError("SHEET_LOCATION_PIXEL_BUDGET")
    sx=np.full((h,w),np.nan); sy=sx.copy()
    depth=np.full((h,w),np.inf); tids=np.full((h,w),-1,dtype=np.int32)
    _count(counters,"sheet_full_frame_location_passes")
    _count(counters,"sheet_queried_positions",w*h)
    for tid,triangle in enumerate(transform.projected_triangles):
        x0=max(0,math.ceil(min(p[0] for p in triangle)-offset_x-1e-10))
        x1=min(w,math.floor(max(p[0] for p in triangle)-offset_x+1e-10)+1)
        y0=max(0,math.ceil(min(p[1] for p in triangle)-offset_y-1e-10))
        y1=min(h,math.floor(max(p[1] for p in triangle)-offset_y+1e-10)+1)
        if x0>=x1 or y0>=y1: continue
        x=np.arange(x0,x1)[None,:]+offset_x
        y=np.arange(y0,y1)[:,None]+offset_y
        a,b,c,d,e,f=transform.triangle_inverse_coefficients[tid]
        w1=c*(x-a)+d*(y-b); w2=e*(x-a)+f*(y-b); w0=1-w1-w2
        selected=(w0>=-2e-12)&(w1>=-2e-12)&(w2>=-2e-12)&(tids[y0:y1,x0:x1]<0)
        _count(counters,"sheet_triangle_candidate_point_tests",w0.size)
        if not selected.any(): continue
        ux,uy,z,residual=_inverse_values(transform,tid,x,y,(w0,w1,w2))
        if np.any(residual[selected]>INVERSE_RESIDUAL_PX): raise ValueError("SHEET_INVERSE_RESIDUAL")
        _count(counters,"sheet_inverse_residual_points_checked",np.count_nonzero(selected))
        np.copyto(sx[y0:y1,x0:x1],ux,where=selected)
        np.copyto(sy[y0:y1,x0:x1],uy,where=selected)
        np.copyto(depth[y0:y1,x0:x1],z,where=selected)
        np.copyto(tids[y0:y1,x0:x1],tid,where=selected)
    return sx,sy,depth,tids

