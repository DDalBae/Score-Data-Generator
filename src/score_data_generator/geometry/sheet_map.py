"""Globally checked, portable perspective map of an actual triangle sheet.

An oriented triangle disk whose boundary is simple, positively wound, and whose
every projected triangle is positive has degree one.  Its piecewise projective
map is therefore one-to-one.  Admission checks all triangles and all boundary
edge pairs; sampled Jacobians are not the global validity authority.
"""
from __future__ import annotations
from dataclasses import dataclass
from functools import cached_property
import math

from .sheet_surface import SheetSurface, dot
from .sheet_camera import SheetCamera

SHEET_MAP_KIND = "world_triangle_sheet_perspective_v1"
INVERSE_RESIDUAL_PX = 1e-10
TRANSPORT_METHOD = "exact_mesh_triangle_boundary_projective_segments"


def _orient(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _intersect(a,b,c,d):
    if max(a[0],b[0]) < min(c[0],d[0]) or max(c[0],d[0]) < min(a[0],b[0]) or max(a[1],b[1]) < min(c[1],d[1]) or max(c[1],d[1]) < min(a[1],b[1]):
        return False
    return _orient(a,b,c)*_orient(a,b,d)<=0 and _orient(c,d,a)*_orient(c,d,b)<=0


@dataclass(frozen=True)
class SheetMap:
    surface: SheetSurface
    camera: SheetCamera
    kind = SHEET_MAP_KIND
    curvature_bound = math.inf
    transport_method = TRANSPORT_METHOD
    geometry_unchanged = False
    fit_scale = 1.

    def __post_init__(self):
        self.certificate

    @property
    def source_width(self): return self.surface.source_width

    @property
    def source_height(self): return self.surface.source_height

    @property
    def width(self): return self.camera.width

    @property
    def height(self): return self.camera.height

    @cached_property
    def projected_vertices(self):
        return tuple(self.camera.project(p) for p in self.surface.vertices_mm)

    @cached_property
    def vertex_depths(self):
        depths=tuple(self.camera.depth(p) for p in self.surface.vertices_mm)
        if min(depths)<=1.:
            raise ValueError("SHEET_POSITIVE_DEPTH_DOMAIN")
        return depths

    @cached_property
    def projected_triangles(self):
        return tuple(tuple(self.projected_vertices[i] for i in ids) for ids in self.surface.triangle_indices)

    def _jacobian_triangle(self, tid, u, v):
        uv,p,su,sv=self.surface.triangle_affines[tid]
        world=tuple(p[k]+su[k]*(u-uv[0])+sv[k]*(v-uv[1]) for k in range(3))
        q=self.camera.camera_coordinates(world)
        a=tuple(dot(row,su)/self.source_width for row in self.camera.rotation)
        b=tuple(dot(row,sv)/self.source_height for row in self.camera.rotation)
        depth=self.camera.distance_mm-q[2]
        f=self.camera.distance_mm*self.camera.pixels_per_mm
        return ((f*(a[0]*depth+q[0]*a[2])/depth**2,f*(b[0]*depth+q[0]*b[2])/depth**2),
                (f*(a[1]*depth+q[1]*a[2])/depth**2,f*(b[1]*depth+q[1]*b[2])/depth**2))

    @cached_property
    def triangle_scale_bounds(self):
        result=[]
        for tid,ids in enumerate(self.surface.triangle_indices):
            depths=[self.vertex_depths[i] for i in ids]
            js=[self._jacobian_triangle(tid,*self.surface.vertex_uv[i]) for i in ids]
            # Each derivative numerator is affine; its absolute maximum on a
            # triangle is attained at a vertex. Denominator is positive affine.
            upper=math.sqrt(sum((max(abs(j[r][c])*d*d for j,d in zip(js,depths))/min(depths)**2)**2 for r in range(2) for c in range(2)))
            det0=js[0][0][0]*js[0][1][1]-js[0][0][1]*js[0][1][0]
            lower_det=det0*depths[0]**3/max(depths)**3
            result.append((upper,lower_det/upper))
        return tuple(result)

    @cached_property
    def certificate(self):
        depths=self.vertex_depths
        areas=[_orient(*t) for t in self.projected_triangles]
        if min(areas)<=1e-9:
            raise ValueError("SHEET_PROJECTED_TRIANGLE_INVERTED")
        boundary=[self.projected_vertices[i] for i in self.surface.boundary_indices]
        n=len(boundary)
        for i in range(n):
            for j in range(i+1,n):
                if j==i+1 or (i==0 and j==n-1): continue
                if _intersect(boundary[i],boundary[(i+1)%n],boundary[j],boundary[(j+1)%n]):
                    raise ValueError("SHEET_PROJECTED_BOUNDARY_NOT_SIMPLE")
        area=sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(boundary,boundary[1:]+boundary[:1]))/2
        if area<=0:
            raise ValueError("SHEET_PROJECTED_BOUNDARY_WINDING")
        upper=max(p[0] for p in self.triangle_scale_bounds)
        lower=min(p[1] for p in self.triangle_scale_bounds)
        if lower<.08 or upper>12:
            raise ValueError("SHEET_PROJECTED_SCALE_BUDGET")
        return {"method":"oriented_triangle_disk_simple_positive_jordan_boundary_degree_one",
                "triangle_count":len(areas),"boundary_edge_count":n,"every_triangle_checked":True,
                "every_nonadjacent_boundary_edge_pair_checked":True,"minimum_projected_double_area_px2":min(areas),
                "minimum_depth_mm":min(depths),"maximum_depth_mm":max(depths),"boundary_signed_area_px2":area,
                "world_principal_stretch_bounds":list(self.surface.world_stretch_bounds),
                "scale_lower_bound":lower,"scale_upper_bound":upper,
                "scale_proof":"affine_derivative_numerator_vertex_hull_positive_depth_extrema_and_determinant_over_frobenius",
                "sampled_jacobians_are_admission_authority":False,"self_occlusion":"EXCLUDED_BY_GLOBAL_PROJECTED_INJECTIVITY"}

    @property
    def scale_bound(self): return self.certificate["scale_upper_bound"]

    @property
    def minimum_scale_bound(self): return self.certificate["scale_lower_bound"]

    def forward(self,x,y):
        return self.camera.project(self.surface.position_uv(x/self.source_width,y/self.source_height))

    def jacobian(self,x,y):
        u,v=x/self.source_width,y/self.source_height
        return self._jacobian_triangle(self.surface.triangle_at_uv(u,v),u,v)

    @cached_property
    def triangle_inverse_coefficients(self):
        result=[]
        for a,b,c in self.projected_triangles:
            det=_orient(a,b,c)
            result.append((a[0],a[1],(c[1]-a[1])/det,-(c[0]-a[0])/det,-(b[1]-a[1])/det,(b[0]-a[0])/det))
        return tuple(result)

    @cached_property
    def triangle_camera_affines(self):
        """Immutable camera-space coefficients, with the raster's exact order."""
        return tuple((uv, self.camera.camera_coordinates(p),
                      tuple(dot(row, su) for row in self.camera.rotation),
                      tuple(dot(row, sv) for row in self.camera.rotation))
                     for uv, p, su, sv in self.surface.triangle_affines)

    @cached_property
    def projected_triangle_bounds(self):
        return tuple((min(p[0] for p in t), min(p[1] for p in t),
                      max(p[0] for p in t), max(p[1] for p in t))
                     for t in self.projected_triangles)

    @cached_property
    def projected_bounds(self):
        bounds=self.projected_triangle_bounds
        return min(t[0] for t in bounds),min(t[1] for t in bounds),max(t[2] for t in bounds),max(t[3] for t in bounds)

    @cached_property
    def spatial_bins(self):
        result={}
        for tid,t in enumerate(self.projected_triangles):
            for j in range(math.floor(min(p[1] for p in t)/64),math.floor(max(p[1] for p in t)/64)+1):
                for i in range(math.floor(min(p[0] for p in t)/64),math.floor(max(p[0] for p in t)/64)+1):
                    result.setdefault((i,j),[]).append(tid)
        return {k:tuple(v) for k,v in result.items()}

    def projected_tile_candidates(self, x0, y0, x1, y1):
        """Sorted candidates for a closed target rectangle, including edge halo.

        This is only a conservative query accelerator. Every candidate hit is
        still checked against its actual triangle and inverse residual.
        """
        if any(not math.isfinite(v) for v in (x0,y0,x1,y1)) or x1<x0 or y1<y0:
            raise ValueError("SHEET_QUERY_RECTANGLE")
        bx0,by0,bx1,by1=self.projected_bounds
        x0,y0,x1,y1=max(x0,bx0-1e-10),max(y0,by0-1e-10),min(x1,bx1+1e-10),min(y1,by1+1e-10)
        if x1<x0 or y1<y0: return ()
        result=set()
        for j in range(math.floor((y0-1e-10)/64),math.floor((y1+1e-10)/64)+1):
            for i in range(math.floor((x0-1e-10)/64),math.floor((x1+1e-10)/64)+1):
                result.update(self.spatial_bins.get((i,j),()))
        bounds=self.projected_triangle_bounds
        return tuple(tid for tid in sorted(result)
                     if bounds[tid][0]<=x1+1e-10 and bounds[tid][2]>=x0-1e-10
                     and bounds[tid][1]<=y1+1e-10 and bounds[tid][3]>=y0-1e-10)

    def _inverse_triangle(self,tid,x,y):
        a,b,c,d,e,f=self.triangle_inverse_coefficients[tid]
        w1=c*(x-a)+d*(y-b)
        w2=e*(x-a)+f*(y-b)
        weights=(1-w1-w2,w1,w2)
        if min(weights)<-2e-12: return None
        ids=self.surface.triangle_indices[tid]
        ps=[w/self.vertex_depths[i] for w,i in zip(weights,ids)]
        total=sum(ps)
        u=sum(p*self.surface.vertex_uv[i][0] for p,i in zip(ps,ids))/total
        v=sum(p*self.surface.vertex_uv[i][1] for p,i in zip(ps,ids))/total
        sx,sy=min(1.,max(0.,u))*self.source_width,min(1.,max(0.,v))*self.source_height
        if math.dist(self.forward(sx,sy),(x,y))>INVERSE_RESIDUAL_PX:
            raise ValueError("SHEET_INVERSE_RESIDUAL")
        return sx,sy,1/total

    def inverse_details(self,x,y):
        if not math.isfinite(x) or not math.isfinite(y): raise ValueError("SHEET_TARGET_FINITE")
        for tid in self.spatial_bins.get((math.floor(x/64),math.floor(y/64)),()):
            point=self._inverse_triangle(tid,x,y)
            if point is not None: return (*point,tid)
        return math.nan,math.nan,math.inf,-1

    def inverse(self,x,y): return self.inverse_details(x,y)[:2]

    def source_valid(self,x,y):
        sx,sy=self.inverse(x,y)
        return 0<=sx<=self.source_width and 0<=sy<=self.source_height

    def inverse_details_arrays(self,x,y):
        import numpy as np
        x,y=np.broadcast_arrays(np.asarray(x,dtype=np.float64),np.asarray(y,dtype=np.float64))
        if np.any(~np.isfinite(x)|~np.isfinite(y)): raise ValueError("SHEET_TARGET_FINITE")
        shape=x.shape
        x,y=x.ravel(),y.ravel()
        sx=np.full(x.shape,np.nan); sy=sx.copy(); depth=np.full(x.shape,np.inf); tids=np.full(x.shape,-1,dtype=np.int32)
        bx,by=np.floor(x/64).astype(np.int64),np.floor(y/64).astype(np.int64)
        # Group points once; target slabs and arbitrary point arrays share this.
        keys=np.stack((bx,by),axis=1)
        unique,inverse=np.unique(keys,axis=0,return_inverse=True)
        order=np.argsort(inverse,kind="stable"); counts=np.bincount(inverse); offsets=np.r_[0,np.cumsum(counts)]
        for n,key in enumerate(unique):
            indexes=order[offsets[n]:offsets[n+1]]
            for tid in self.spatial_bins.get(tuple(key),()):
                ix=indexes[tids[indexes]<0]
                if not len(ix): break
                a,b,c,d,e,f=self.triangle_inverse_coefficients[tid]
                w1=c*(x[ix]-a)+d*(y[ix]-b); w2=e*(x[ix]-a)+f*(y[ix]-b); w0=1-w1-w2
                hit=(w0>=-2e-12)&(w1>=-2e-12)&(w2>=-2e-12)
                selected=ix[hit]
                if not len(selected): continue
                ids=self.surface.triangle_indices[tid]
                ps=[w[hit]/self.vertex_depths[i] for w,i in zip((w0,w1,w2),ids)]
                total=ps[0]+ps[1]+ps[2]
                u=sum(p*self.surface.vertex_uv[i][0] for p,i in zip(ps,ids))/total
                v=sum(p*self.surface.vertex_uv[i][1] for p,i in zip(ps,ids))/total
                sx[selected]=np.clip(u,0,1)*self.source_width; sy[selected]=np.clip(v,0,1)*self.source_height
                depth[selected]=1/total; tids[selected]=tid
                uv,p,su,sv=self.surface.triangle_affines[tid]
                world=np.asarray(p)+np.asarray(su)*(u-uv[0])[:,None]+np.asarray(sv)*(v-uv[1])[:,None]
                q=(world-np.asarray(self.camera.origin_mm))@np.asarray(self.camera.rotation).T
                k=self.camera.distance_mm*self.camera.pixels_per_mm/(self.camera.distance_mm-q[:,2])
                residual=np.hypot(self.camera.principal_point_px[0]+k*q[:,0]-x[selected],self.camera.principal_point_px[1]+k*q[:,1]-y[selected])
                if np.any(residual>INVERSE_RESIDUAL_PX): raise ValueError("SHEET_INVERSE_RESIDUAL")
        return tuple(a.reshape(shape) for a in (sx,sy,depth,tids))

    def inverse_arrays(self,x,y): return self.inverse_details_arrays(x,y)[:2]

    def sample_source_polyline(self,points,*,max_step=2.,error_px=.05):
        if len(points)<2 or not 0<max_step<=4 or not 0<error_px<=.25: raise ValueError("SHEET_TRANSPORT_REQUEST")
        out=[tuple(points[0])]
        for first,last in zip(points,points[1:]):
            u,v=first[0]/self.source_width,first[1]/self.source_height
            du,dv=(last[0]-first[0])/self.source_width,(last[1]-first[1])/self.source_height
            self.surface.triangle_at_uv(u,v); self.surface.triangle_at_uv(u+du,v+dv)
            cuts={0.,1.}
            if du: cuts.update(t for x in self.surface.u_nodes if 0<(t:=(x-u)/du)<1)
            if dv: cuts.update(t for y in self.surface.v_nodes if 0<(t:=(y-v)/dv)<1)
            base=sorted(cuts)
            # Each grid-cell diagonal is crossed at most once inside a slab.
            for a,b in zip(base,base[1:]):
                mid=(a+b)/2
                tid=self.surface.triangle_at_uv(u+du*mid,v+dv*mid)
                cell=tid//2; nx=len(self.surface.u_nodes)-1
                i,j=cell%nx,cell//nx
                un,vn=self.surface.u_nodes,self.surface.v_nodes
                ax,bx=un[i],un[i+1]-un[i]; ay,by=vn[j],vn[j+1]-vn[j]
                denom=dv/by-du/bx
                if denom:
                    t=((u-ax)/bx-(v-ay)/by)/denom
                    if a<t<b: cuts.add(t)
            out.extend((first[0]+(last[0]-first[0])*t,first[1]+(last[1]-first[1])*t) for t in sorted(cuts)[1:])
            if len(out)>32768: raise ValueError("SHEET_TRANSPORT_POINT_BUDGET")
        return tuple(out)

    @staticmethod
    def transport_error_bound(max_step=2.):
        if not 0<max_step<=4: raise ValueError("SHEET_TRANSPORT_STEP")
        return 0.

    def as_mapping(self):
        boundary=[list(self.projected_vertices[i]) for i in self.surface.boundary_indices]
        return {"kind":self.kind,"source_width":self.source_width,"source_height":self.source_height,
                "width":self.width,"height":self.height,"surface":self.surface.as_mapping(),"camera":self.camera.as_mapping(),
                "source_frame":"RASTER_PIXEL","target_frame":"DEGRADED_RASTER_PIXEL","geometry_unchanged":False,
                "fit_scale":1.,"scale_upper_bound":self.scale_bound,"scale_lower_bound":self.minimum_scale_bound,
                "curvature_upper_bound":None,"curvature_scope":"piecewise_planar_surface_gradient_jumps_not_finite_global_hessian",
                "piecewise_line_transport":{"method":self.transport_method,"max_error_px":0.,"scope":"source_straight_segments_split_at_every_actual_triangle_boundary"},
                "globally_injective":True,"proof":dict(self.certificate),"inverse_residual_px":INVERSE_RESIDUAL_PX,
                "inverse":"perspective_correct_triangle_barycentric_with_per_point_residual_check",
                "valid_domain_boundary_px":boundary+[boundary[0]],"boundary_scope":"exact_projected_mesh_boundary",
                "normal_definition":"unit_cross_product_of_actual_world_triangle_tangents","self_occlusion":"NOT_SUPPORTED"}

    @classmethod
    def from_mapping(cls,value):
        if not isinstance(value,dict) or value.get("kind")!=SHEET_MAP_KIND: raise ValueError("SHEET_MAP_WIRE")
        result=cls(SheetSurface.from_mapping(value["surface"]),SheetCamera.from_mapping(value["camera"]))
        from score_data_generator.contracts import canonical_json_bytes
        if canonical_json_bytes(result.as_mapping())!=canonical_json_bytes(value): raise ValueError("SHEET_MAP_DERIVED_DECLARATIONS")
        return result


sheet_map_from_mapping=SheetMap.from_mapping
