"""Explicit new leaf contract joining geometry, camera and material intent."""
from __future__ import annotations
from dataclasses import dataclass
import math

from score_data_generator.geometry.sheet_camera import SheetCamera, single_leaf_camera
from score_data_generator.geometry.sheet_map import SheetMap
from score_data_generator.geometry.sheet_policy import normalize_sheet_policy
from .sheet_surface import build_sheet_surface


@dataclass(frozen=True)
class SheetCaptureSpec:
    preset: str
    severity: str
    seed: int
    sheet: dict
    material: dict
    transform: SheetMap

    def __post_init__(self):
        if max(self.width*self.height,self.transform.width*self.transform.height)>16_000_000:
            raise ValueError("SHEET_CAPTURE_PIXEL_BUDGET")
        if self.working_bytes_estimate>512_000_000:
            raise ValueError("SHEET_CAPTURE_WORKING_MEMORY_BUDGET")

    @property
    def width(self): return self.transform.source_width

    @property
    def height(self): return self.transform.source_height

    @property
    def effects(self): return (self.preset,*(row["effect"] for row in self.material["liquids"]))

    @property
    def working_bytes_estimate(self):
        return self.width*self.height*44+self.transform.width*self.transform.height*124

    def map(self): return self.transform

    def as_mapping(self):
        return {"schema_version":"world_triangle_sheet_capture_v1","algorithm_id":"world_triangle_sheet_capture_v1","preset":self.preset,"severity":self.severity,
                "seed":self.seed,"sheet":self.sheet,"material":self.material,"transform":self.transform.as_mapping(),
                "width":self.width,"height":self.height,"family":list(self.effects),
                "geometry_material_independent":True,"exact_visible_glyph_ink":"NOT_COMPUTED"}



def compile_sheet_capture(width,height,*,preset,severity="medium",seed=0,sheet=None,material=None,camera=None):
    from score_data_generator.materials.policy import normalize_sheet_material
    policy=normalize_sheet_policy(preset,sheet,severity)
    surface=build_sheet_surface(preset,width,height,severity=severity,seed=seed,sheet=policy)
    if camera is None: camera=single_leaf_camera(surface)
    elif isinstance(camera,dict): camera=SheetCamera.from_mapping(camera)
    if not isinstance(camera,SheetCamera): raise ValueError("SHEET_CAPTURE_CAMERA")
    return SheetCaptureSpec(preset,severity,seed,policy,normalize_sheet_material(material),SheetMap(surface,camera))
