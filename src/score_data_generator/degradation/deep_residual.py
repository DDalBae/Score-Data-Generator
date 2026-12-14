"""Larger residual-sheet geometry with its own global contraction contract.

The historical challenge field is the explicit topology/seed reference, not
a decoder to relax. Physical height alone is multiplied; pigment/material
seed streams, illumination parameters and the camera remain matched. For
F(u)=u+p*z(u), the new L<=.72 bound still gives global injectivity and singular
scales in [1-L,1+L]. The same scalar inverse retains its 1e-10px residual.
"""
from __future__ import annotations
from dataclasses import dataclass
from .material_surface import MaterialSurface, ProjectedPaperMap
from .paper_material_spec import PaperMaterialCaptureSpec, MATERIAL_ALGORITHM_ID

DEEP_POLICY = "deep_residual_paper_v1"
DEEP_ALGORITHM = "paper_uv_deep_residual_material_v1"
DEEP_MAP_KIND = "paper_uv_deep_residual_spline_v1"
HEIGHT_GAIN = {"strong": 1.7, "dramatic": 2.3}


class DeepResidualMap(ProjectedPaperMap):
    """Same exact surface calculus, separately bounded larger displacement."""
    kind = DEEP_MAP_KIND
    maximum_displacement_lipschitz = .72


@dataclass(frozen=True)
class DeepResidualCaptureSpec(PaperMaterialCaptureSpec):
    def __post_init__(self):
        if self.severity not in HEIGHT_GAIN or self.preset != "crumpled_flattened":
            raise ValueError("DEEP_RESIDUAL_PRESET_SEVERITY")
        # Validate ordinary inputs and build the exact previous challenge seed.
        # No random retry, seed replacement or independent normal map exists.
        base = PaperMaterialCaptureSpec(self.preset, "challenge", self.seed,
            self.width, self.height, self.staff_space_px, 1., self.view,
            self.liquids, self.ink_attenuation)
        if type(self.strength) not in (float, int) or not 0 <= self.strength <= 1:
            raise ValueError("MATERIAL_FINITE_PARAMETERS")
        old = base.map()
        gain = HEIGHT_GAIN[self.severity] * self.strength
        surface = MaterialSurface(self.width, self.height,
            tuple(tuple(z * gain for z in row) for row in old.surface.heights), projection=0.)
        transform = DeepResidualMap(surface, old.projection_xy,
            old.perspective_x * self.strength, old.perspective_y * self.strength, self.view)
        object.__setattr__(self, "liquids", base.liquids)
        object.__setattr__(self, "_map", transform)
        object.__setattr__(self, "_network", base._network)
        object.__setattr__(self, "_surface_design", {**base._surface_design,
            "reference_profile": "dried_fiber_paper_v2:challenge",
            "physical_height_gain": HEIGHT_GAIN[self.severity],
            "geometry_budget": "global_displacement_lipschitz_le_point72",
            "appearance_strength_independent_of_height_gain": True})

    @property
    def amount(self):
        # Same stain/material concentration across the matched geometry ladder.
        return self.strength

    @property
    def working_bytes_estimate(self):
        from .capture_spec import MAX_BATCH_ROWS
        return self.width*self.height*160 + self.width*MAX_BATCH_ROWS*560 + 1_000_000

    def as_mapping(self):
        from .deep_raster import POLICY
        return {**super().as_mapping(), "algorithm_id": DEEP_ALGORITHM,
            "material_policy": DEEP_POLICY, "component_seed_domain": MATERIAL_ALGORITHM_ID,
            "sampling_policy": POLICY}


def deep_map_from_mapping(value):
    from score_data_generator.contracts import canonical_json_bytes
    mesh = dict(value["surface"])
    mesh["heights"] = tuple(tuple(row) for row in mesh["heights"])
    result = DeepResidualMap(MaterialSurface(**mesh), tuple(value["projection_xy"]),
        value["perspective_x"], value["perspective_y"], value["view"])
    if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)):
        raise ValueError("DEEP_RESIDUAL_DERIVED_MAP_MISMATCH")
    return result


def deep_spec_from_mapping(value):
    from score_data_generator.contracts import canonical_json_bytes
    result = DeepResidualCaptureSpec(**{key: value[key] for key in
        ("preset", "severity", "seed", "width", "height", "staff_space_px", "strength", "view", "liquids", "ink_attenuation")})
    if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)):
        raise ValueError("DEEP_RESIDUAL_DERIVED_SPEC_MISMATCH")
    return result
