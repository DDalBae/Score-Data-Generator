"""An explicit shared perspective camera; never fits or rescales a leaf."""
from __future__ import annotations
from dataclasses import dataclass
import math
from .sheet_surface import IDENTITY, checked_rotation, dot


@dataclass(frozen=True)
class SheetCamera:
    rotation: tuple = IDENTITY
    origin_mm: tuple = (0.,0.,0.)
    distance_mm: float = 700.
    pixels_per_mm: float = 6.
    principal_point_px: tuple = (630.,891.)
    width: int = 1260
    height: int = 1782

    def __post_init__(self):
        object.__setattr__(self,"rotation",checked_rotation(self.rotation))
        object.__setattr__(self,"origin_mm",tuple(self.origin_mm))
        object.__setattr__(self,"principal_point_px",tuple(self.principal_point_px))
        if len(self.origin_mm)!=3 or len(self.principal_point_px)!=2 or any(not math.isfinite(x) for x in (*self.origin_mm,*self.principal_point_px,self.distance_mm,self.pixels_per_mm)) or not 10<=self.distance_mm<=100000 or not .01<=self.pixels_per_mm<=100:
            raise ValueError("SHEET_CAMERA_DOMAIN")
        if any(type(n) is not int or not 2<=n<=16384 for n in (self.width,self.height)):
            raise ValueError("SHEET_TARGET_SIZE")

    def camera_coordinates(self, point):
        p=tuple(x-y for x,y in zip(point,self.origin_mm,strict=True))
        return tuple(dot(row,p) for row in self.rotation)

    def project(self, point):
        x,y,z=self.camera_coordinates(point)
        depth=self.distance_mm-z
        if depth<=1e-6:
            raise ValueError("SHEET_CAMERA_DEPTH_DOMAIN")
        k=self.pixels_per_mm*self.distance_mm/depth
        return self.principal_point_px[0]+k*x,self.principal_point_px[1]+k*y

    def depth(self, point):
        return self.distance_mm-self.camera_coordinates(point)[2]

    def position_mm(self):
        return tuple(self.origin_mm[k]+self.rotation[2][k]*self.distance_mm for k in range(3))

    def as_mapping(self):
        return {"schema_version":"sheet_perspective_camera_v1","rotation":[list(r) for r in self.rotation],"origin_mm":list(self.origin_mm),"distance_mm":self.distance_mm,"pixels_per_mm":self.pixels_per_mm,"principal_point_px":list(self.principal_point_px),"width":self.width,"height":self.height}

    @classmethod
    def from_mapping(cls,value):
        fields={"schema_version","rotation","origin_mm","distance_mm","pixels_per_mm","principal_point_px","width","height"}
        if not isinstance(value,dict) or set(value)!=fields or value["schema_version"]!="sheet_perspective_camera_v1":
            raise ValueError("SHEET_CAMERA_WIRE")
        return cls(**{k:v for k,v in value.items() if k!="schema_version"})


def single_leaf_camera(surface,*,margin_px=48):
    """Preserve clean paper pixel density; enlarge canvas instead of shrinking.

    This chooses a framing origin only for a standalone leaf. A spread passes
    an explicit common camera to compile_sheet_capture and bypasses this helper.
    """
    xs=[p[0] for p in surface.vertices_mm]; ys=[p[1] for p in surface.vertices_mm]
    origin=((min(xs)+max(xs))/2,(min(ys)+max(ys))/2,0.)
    ppm=surface.source_width/surface.width_mm
    provisional=SheetCamera(origin_mm=origin,pixels_per_mm=ppm,principal_point_px=(0.,0.))
    projected=[provisional.project(p) for p in surface.vertices_mm]
    lo=(min(p[0] for p in projected),min(p[1] for p in projected))
    hi=(max(p[0] for p in projected),max(p[1] for p in projected))
    return SheetCamera(origin_mm=origin,pixels_per_mm=ppm,principal_point_px=(margin_px-lo[0],margin_px-lo[1]),
                       width=math.ceil(hi[0]-lo[0])+2*margin_px,height=math.ceil(hi[1]-lo[1])+2*margin_px)

