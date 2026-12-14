"""Directional pixel-footprint integration for the explicit triangle sheet.

All roles share the exact projective subpixel inverses. The two target axes are
subdivided independently according to the source footprint, so compression in
one direction does not impose an isotropic Gaussian on notation. Triangle IDs
and depth remain categorical/geometric centre samples, never filtered RGB.
"""
from __future__ import annotations
from dataclasses import dataclass,field
import hashlib
import math

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.geometry.sheet_map import SheetMap
from score_data_generator.geometry.page_map import sampling_policy, projected_face_bounds

SHEET_SAMPLING_POLICY="triangle_projective_directional_pixel_quadrature_v1"


from score_data_generator.geometry.sheet_locations import (
    sheet_raster_locations as _raster_locations, sheet_locations_at, _count,
)
from score_data_generator.geometry.sheet_sampling import (
    directional_counts as _directional_counts, bilinear_plan as _bilinear_plan,
    bilinear_samples as _bilinear_from_plan,
    bilinear_gather_plan, bilinear_gather,
)


@dataclass(frozen=True)
class SheetSamplingContext:
    transform: SheetMap
    counters: object = field(default=None,compare=False,repr=False)

    def __post_init__(self):
        import numpy as np
        key=hashlib.sha256(canonical_json_bytes({"map":self.transform.as_mapping(),"sampling_policy":sampling_policy(self.transform)})).hexdigest()
        object.__setattr__(self,"key",key)
        object.__setattr__(self,"binding",key)
        sx,sy,depth,tid=_raster_locations(self.transform,counters=self.counters)
        for name,array in (("source_x",sx),("source_y",sy),("depth_mm",depth),("triangle_id",tid),("source_valid",tid>=0)):
            array.flags.writeable=False
            object.__setattr__(self,name,array)
        counts=np.asarray(_directional_counts(self.transform),dtype=np.uint8)
        counts.flags.writeable=False
        object.__setattr__(self,"triangle_subdivisions",counts)

    def require_map(self,transform):
        key=hashlib.sha256(canonical_json_bytes({"map":transform.as_mapping(),"sampling_policy":sampling_policy(transform)})).hexdigest()
        if key!=self.key: raise ValueError("SHEET_SAMPLING_CONTEXT_IDENTITY")

    def enable_location_cache(self,max_bytes):
        """Opt in only within a caller's remaining per-page working budget."""
        from .sheet_location_cache import SheetLocationCache
        current=getattr(self,"_location_cache",None)
        if current is None or current.max_bytes!=max_bytes:
            object.__setattr__(self,"_location_cache",SheetLocationCache(self.key,max_bytes))

    def selected_locations(self,x,y,candidates,offset):
        def compute():
            sx,sy,_,tid=sheet_locations_at(self.transform,x,y,candidate_ids=candidates,
                counters=self.counters,pixel_offset=offset)
            return sx,sy,tid
        cache=getattr(self,"_location_cache",None)
        if cache is None:
            return compute()
        return cache.locations(self.key,x,y,candidates,offset,compute,counters=self.counters)

    def register_targets(self,coverage_png,foreground_png):
        """Register exact source supports for one shared RGB/target traversal."""
        import io
        import numpy as np
        from PIL import Image
        if not isinstance(coverage_png,bytes) or not isinstance(foreground_png,bytes):
            raise ValueError("SHEET_REGISTERED_TARGET_BYTES")
        binding=tuple(hashlib.sha256(data).hexdigest() for data in (coverage_png,foreground_png))
        if getattr(self,"_target_binding",None)==binding:
            return
        arrays=[]
        for data in (coverage_png,foreground_png):
            with Image.open(io.BytesIO(data)) as image:
                array=np.asarray(image.convert("L"),dtype=np.float32)/255
            if array.shape!=(self.transform.source_height,self.transform.source_width):
                raise ValueError("SHEET_REGISTERED_TARGET_FRAME")
            array.flags.writeable=False
            arrays.append(array)
        object.__setattr__(self,"_target_binding",binding)
        object.__setattr__(self,"_target_arrays",tuple(arrays))
        object.__setattr__(self,"_sampled_targets",None)

    @property
    def pending_target_arrays(self):
        return () if getattr(self,"_sampled_targets",None) is not None else getattr(self,"_target_arrays",())

    def footprint_count_map(self):
        """Retain one immutable footprint map for this exact sheet geometry."""
        import numpy as np
        counts=self.triangle_subdivisions
        binding=(self.key,counts.shape,counts.dtype.str,counts.tobytes())
        stored=getattr(self,"_footprint_counts",None)
        if stored is not None and stored[0]==binding:
            _count(self.counters,"sheet_footprint_count_map_reuses")
            return stored[1]
        transform=self.transform
        h,w=transform.height,transform.width
        # Background and crease-crossing pixels retain the original conservative
        # face bounds. This is derived only from the exact map and counts.
        count_map=np.empty((h,w,2),dtype=np.uint8)
        count_map[:]=tuple(int(x) for x in counts.max(axis=0))
        valid=self.source_valid
        count_map[valid]=counts[self.triangle_id[valid]]
        for tid,(bx0,by0,bx1,by1) in enumerate(projected_face_bounds(transform)):
            x0=max(0,math.floor(bx0))
            x1=min(w,math.ceil(bx1))
            y0=max(0,math.floor(by0))
            y1=min(h,math.ceil(by1))
            if x0<x1 and y0<y1:
                np.maximum(count_map[y0:y1,x0:x1],counts[tid],out=count_map[y0:y1,x0:x1])
        count_map.flags.writeable=False
        object.__setattr__(self,"_footprint_counts",(binding,count_map))
        _count(self.counters,"sheet_footprint_count_map_builds")
        return count_map

    def store_sampled_targets(self,arrays):
        if len(arrays)!=2 or not getattr(self,"_target_binding",None):
            raise ValueError("SHEET_SAMPLED_TARGET_BINDING")
        for array in arrays:
            array.flags.writeable=False
        object.__setattr__(self,"_sampled_targets",tuple(arrays))

    def sampled_targets(self,coverage_png,foreground_png):
        binding=tuple(hashlib.sha256(data).hexdigest() for data in (coverage_png,foreground_png))
        if binding!=getattr(self,"_target_binding",None):
            return None
        return getattr(self,"_sampled_targets",None)


def _bilinear(source,sx,sy):
    return _bilinear_from_plan(source,_bilinear_plan(sx,sy,source.shape[:2]))


def sample_sheet_arrays(arrays,context,*,roles=None):
    """Return float32 premultiplied role arrays and float32 leaf coverage.

    RGB must already be linear. Continuous support fields and ideal ink masks
    use this identical sampler. Values outside the sheet contribute zero;
    compositing is the caller's responsibility. IDs/depth come from context.
    """
    import numpy as np
    transform=context.transform
    context.require_map(transform)
    if not 1<=len(arrays)<=16: raise ValueError("SHEET_ARRAY_GROUP")
    if roles is None: roles=tuple("continuous" for _ in arrays)
    if len(roles)!=len(arrays) or any(role not in ("linear_rgb","bounded_linear_radiance","continuous","ideal_ink") for role in roles):
        raise ValueError("SHEET_ARRAY_ROLE")
    shape=(transform.source_height,transform.source_width)
    for a,role in zip(arrays,roles):
        expected=shape+(3,) if role in ("linear_rgb","bounded_linear_radiance") else shape
        upper=16 if role=="bounded_linear_radiance" else 1
        if (a.shape!=expected or not np.issubdtype(a.dtype,np.floating)
                or role=="bounded_linear_radiance" and a.dtype!=np.float32
                or np.any(~np.isfinite(a)) or np.any((a<0)|(a>upper))):
            raise ValueError("SHEET_ARRAY_VALUE")
    h,w=transform.height,transform.width
    output=[np.zeros((h,w)+(a.shape[2:] if a.ndim==3 else ()),dtype=np.float32) for a in arrays]
    coverage=np.zeros((h,w),dtype=np.float32)
    count_map=context.footprint_count_map()
    constants={n:int(a.flat[0]) for n,a in enumerate(arrays)
        if a.ndim==2 and (np.all(a==0) or np.all(a==1))}
    # Flatten once, including the allowed non-contiguous input case. Every
    # selected query then shares integer gather/scatter addresses across roles.
    active=[(source.reshape((-1,3) if source.ndim==3 else (-1,)),
             result.reshape((-1,3) if source.ndim==3 else (-1,)))
            for n,(source,result) in enumerate(zip(arrays,output)) if n not in constants]
    _count(context.counters,"sheet_constant_fields_reused",len(constants))
    # Tiles and footprint groups are disjoint output sets. Moving their outer
    # loops does not change any pixel's j/i accumulation order or arithmetic.
    # No non-centre offset allocates a full-frame inverse array.
    for row in range(0,h,128):
        end=min(h,row+128)
        for col in range(0,w,128):
            right=min(w,col+128)
            candidates=transform.projected_tile_candidates(col,row,right,end)
            _count(context.counters,"sheet_sampling_tiles")
            if not candidates:
                _count(context.counters,"sheet_background_pixels_skipped",(end-row)*(right-col))
                continue
            tile_counts=count_map[row:end,col:right]
            # Counts are in 1..8. Packing base nine preserves exactly the old
            # lexicographic pair order without a structured-array sort.
            codes=tile_counts[...,0]*9+tile_counts[...,1]
            for code in np.unique(codes):
                nx,ny=divmod(int(code),9)
                yy,xx=np.nonzero(codes==code)
                yy,xx=yy+row,xx+col
                _count(context.counters,f"sheet_footprint_pixels_{nx}x{ny}",xx.size)
                weight=1./(nx*ny)
                for j in range(ny):
                    for i in range(nx):
                        ox,oy=(i+.5)/nx,(j+.5)/ny
                        _count(context.counters,"sheet_footprint_positions_requested",xx.size)
                        if ox==.5 and oy==.5:
                            sx,sy,tid=context.source_x[yy,xx],context.source_y[yy,xx],context.triangle_id[yy,xx]
                            _count(context.counters,"sheet_center_positions_reused",xx.size)
                        else:
                            sx,sy,tid=context.selected_locations(xx,yy,candidates,(ox,oy))
                        selected=tid>=0
                        if not selected.any(): continue
                        dest_y,dest_x=yy[selected],xx[selected]
                        coverage[dest_y,dest_x]+=weight
                        if not active: continue
                        plan=_bilinear_plan(sx[selected],sy[selected],shape)
                        gather=bilinear_gather_plan(plan,shape[1])
                        destination=dest_y*w+dest_x
                        _count(context.counters,"sheet_bilinear_plans")
                        _count(context.counters,"sheet_bilinear_plan_positions",dest_x.size)
                        for source,result in active:
                            values=bilinear_gather(source,gather)
                            result[destination]+=values.astype(np.float32)*weight
                            _count(context.counters,"sheet_bilinear_array_gathers")
                            _count(context.counters,"sheet_bilinear_channel_positions",dest_x.size*(source.shape[1] if source.ndim==2 else 1))
                        _count(context.counters,"sheet_shared_gather_address_positions",dest_x.size)
    for n,value in constants.items():
        if value==1:
            # Use the same un-clipped float32 accumulation as unit bilinear
            # samples. Clipping here could change the ideal support bytes.
            output[n][:]=coverage
    return tuple(output),np.clip(coverage,0,1)
