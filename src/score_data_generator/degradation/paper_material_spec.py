"""Opt-in dried-fiber material; historical paper v1 is an unchanged decoder.

Design reference: frozen class_omr_v8/canonical_degrade_warp.py at
eeba0127eaaca45231c52a9fdc123a514568c7d4, read without importing/executing it.
Retained principles are multiscale displacement, directional fold shading,
separate material/lighting layers and clean reuse. Approximate legacy normals,
8--35px inverse allowances and random strength-changing guarded retries are
not used; this policy has actual derivatives and a global contraction proof.
"""
from __future__ import annotations
import hashlib
import math
import random
from dataclasses import dataclass, field
from .capture_spec import MAX_BATCH_ROWS, MAX_IMAGE_PIXELS, MAX_WORKING_BYTES
from .paper_spec import PAPER_PRESETS, LIQUID_EFFECTS
from .paper_surface import PaperSurface
from .material_surface import ProjectedPaperMap, MaterialSurface

MATERIAL_POLICY = "dried_fiber_paper_v2"
MATERIAL_ALGORITHM_ID = "paper_uv_dried_fiber_material_v2"


def normalize_material_liquids(value):
    if type(value) not in (list, tuple) or len(value) > 8:
        raise ValueError("MATERIAL_LIQUID_INSTANCE_BOUND")
    result = []
    for row in value:
        if type(row) is not dict or not {"effect"} <= set(row) <= {"effect", "strength", "coverage", "color_rgb", "seed", "center_uv", "morphology"}:
            raise ValueError("MATERIAL_LIQUID_FIELDS")
        effect = row["effect"]
        if effect not in (*LIQUID_EFFECTS, "liquid_drip"): raise ValueError("MATERIAL_LIQUID_EFFECT")
        strength, coverage = row.get("strength", 1.), row.get("coverage", .16)
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (strength, coverage)) or not 0 <= strength <= 1 or not .002 <= coverage <= .6:
            raise ValueError("MATERIAL_LIQUID_PARAMETER_BOUNDS")
        color = row.get("color_rgb", [146, 98, 52] if effect != "water_tide" else [216, 216, 207])
        if type(color) not in (list, tuple) or len(color) != 3 or any(type(c) is not int or not 40 <= c <= 245 for c in color):
            raise ValueError("MATERIAL_LIQUID_RGB_BOUNDS")
        if "seed" in row and (type(row["seed"]) is not int or not 0 <= row["seed"] < 2**64): raise ValueError("MATERIAL_LIQUID_SEED")
        if "center_uv" in row and (type(row["center_uv"]) not in (list, tuple) or len(row["center_uv"]) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in row["center_uv"])):
            raise ValueError("MATERIAL_LIQUID_CENTER")
        choices = {"coffee_ring": ("cup_contact", "drop_rim"), "liquid_splash": ("impact", "droplets")}
        morphology = row.get("morphology", choices.get(effect, ("coalesced",))[0])
        if morphology not in choices.get(effect, ("coalesced",)): raise ValueError("MATERIAL_LIQUID_MORPHOLOGY")
        result.append({"effect": effect, "strength": strength, "coverage": coverage, "color_rgb": list(color),
            "morphology": morphology, **({"seed": row["seed"]} if "seed" in row else {}),
            **({"center_uv": list(row["center_uv"])} if "center_uv" in row else {})})
    return tuple(result)


@dataclass(frozen=True)
class PaperMaterialCaptureSpec:
    preset: str
    severity: str
    seed: int
    width: int
    height: int
    staff_space_px: float
    strength: float = 1.
    view: str = "raw_camera"
    liquids: tuple = ()
    ink_attenuation: float = 0.
    _map: ProjectedPaperMap = field(init=False, repr=False, compare=False)
    _network: tuple = field(init=False, repr=False, compare=False)
    _surface_design: dict = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if self.preset not in PAPER_PRESETS or self.severity not in {"low", "medium", "challenge"}: raise ValueError("MATERIAL_PRESET_SEVERITY")
        if type(self.seed) is not int or not 0 <= self.seed < 2**64 or type(self.width) is not int or type(self.height) is not int or min(self.width, self.height) < 2 or self.width * self.height > MAX_IMAGE_PIXELS:
            raise ValueError("MATERIAL_DIMENSION_SEED_BUDGET")
        if any(type(v) not in (float, int) or not math.isfinite(v) for v in (self.staff_space_px, self.strength, self.ink_attenuation)) or not 1 <= self.staff_space_px <= 100 or not 0 <= self.strength <= 1 or not 0 <= self.ink_attenuation <= .6:
            raise ValueError("MATERIAL_FINITE_PARAMETERS")
        liquids = normalize_material_liquids(self.liquids)
        if self.preset in LIQUID_EFFECTS and not liquids: liquids = normalize_material_liquids([{"effect": self.preset}])
        if self.preset in LIQUID_EFFECTS and self.preset not in {r["effect"] for r in liquids}: raise ValueError("MATERIAL_NAMED_LIQUID_REQUIRED")
        object.__setattr__(self, "liquids", liquids)
        if self.working_bytes_estimate > MAX_WORKING_BYTES: raise ValueError("MATERIAL_WORKING_MEMORY_BUDGET")
        mesh, network, design = self._surface()
        camera_rng = self.rng("camera")
        angle = camera_rng.uniform(-math.pi, math.pi)
        projection = (.38 * math.cos(angle), .38 * math.sin(angle))
        px, py = camera_rng.uniform(-.025, .025) * self.amount, camera_rng.uniform(-.018, .018) * self.amount
        if self.view == "rectified_residual": px = py = 0.
        object.__setattr__(self, "_map", ProjectedPaperMap(mesh, projection, px, py, self.view))
        object.__setattr__(self, "_network", network)
        object.__setattr__(self, "_surface_design", design)

    @property
    def amount(self): return self.strength * {"low": .38, "medium": .70, "challenge": 1.}[self.severity]
    @property
    def effects(self): return (("crumpled_flattened",) if self.preset == "crumpled_flattened" else ()) + tuple(dict.fromkeys(r["effect"] for r in self.liquids))
    @property
    def working_bytes_estimate(self): return self.width * self.height * 96 + self.width * MAX_BATCH_ROWS * 560 + 1_000_000
    def component_seed(self, name): return int.from_bytes(hashlib.sha256(f"{MATERIAL_ALGORITHM_ID}:{self.seed}:{name}".encode()).digest()[:8], "big")
    def rng(self, name): return random.Random(self.component_seed(name))
    def map(self): return self._map

    def _surface(self):
        if self.preset != "crumpled_flattened" or not self.amount:
            return PaperSurface(self.width, self.height, ((0.,) * 4,) * 4, projection=0.), (), {"geometry": "flat"}
        rng = self.rng("crease_network")
        aspect = self.height / self.width
        # Variable hard-core points spread the linked crease graph over the
        # sheet. A spanning tree and local chords make forks/crossings without
        # a fixed set of star hubs or a visible regular topology lattice.
        points = []
        requested = rng.randint(17, 25)
        for _ in range(160):
            point = (rng.uniform(.09,.91),rng.uniform(.08,.92))
            if all(math.dist(point,p) > .11 for p in points): points.append(point)
            if len(points) == requested: break
        linked, remaining, edges = {0}, set(range(1,len(points))), set()
        while remaining:
            _,a,b = min((math.dist(points[a],points[b]),a,b) for a in linked for b in remaining)
            edges.add(tuple(sorted((a,b)))); linked.add(b); remaining.remove(b)
        extra = [(math.dist(a,b),i,j) for i,a in enumerate(points) for j,b in enumerate(points) if i < j and .13 < math.dist(a,b) < .37]
        rng.shuffle(extra)
        for _,a,b in extra[:rng.randint(7,12)]: edges.add((a,b))
        segments = [(points[a],points[b]) for a,b in sorted(edges)]
        minimum_width = max(rng.uniform(.010,.015),min(.04,6/self.width))
        network = []
        for a, b in segments:
            dx, dy = b[0] - a[0], (b[1] - a[1]) * aspect
            network.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, math.atan2(dy, dx),
                math.hypot(dx, dy) / 2, rng.uniform(minimum_width, max(minimum_width,.025)), rng.choice((-1., 1.)) * rng.uniform(.45, 1.)))
        # Select a finite control resolution from minimum width and pixel scale.
        # Geometry is evaluated continuously, not resized from an overlay bitmap.
        cols = min(192, max(36, math.ceil(1.8 / minimum_width)))
        rows = min(192, max(36, math.ceil(cols * aspect)))
        broad = [(rng.uniform(.1, .9), rng.uniform(.1, .9), rng.uniform(.18, .42), rng.uniform(-1, 1)) for _ in range(8)]
        fine = [(rng.uniform(35, 85), rng.uniform(35, 85), rng.uniform(-math.pi, math.pi), rng.uniform(-.032, .032)) for _ in range(8)]
        heights = []
        for j in range(rows + 1):
            row = []
            v = j / rows
            for i in range(cols + 1):
                u = i / cols
                if i in (0, 1, cols - 1, cols) or j in (0, 1, rows - 1, rows): row.append(0.); continue
                z = .35 * sum(a * math.exp(-((u - cx)**2 + ((v - cy) * aspect)**2) / (2 * radius**2)) for cx, cy, radius, a in broad)
                z += sum(a * math.sin(fx * u + fy * v + phase) for fx, fy, phase, a in fine)
                for cx, cy, angle, length, width, amplitude in network:
                    dx, dy = u - cx, (v - cy) * aspect
                    along, across = dx * math.cos(angle) + dy * math.sin(angle), -dx * math.sin(angle) + dy * math.cos(angle)
                    # Smooth narrow fold core and broad shoulders share height.
                    z += amplitude * (width/.02) * math.exp(-math.sqrt((across / width)**2 + .09) + .3) * math.exp(-.5 * (along / (length * 1.3))**4)
                def edge_taper(t):
                    t=min(1.,t/.12)
                    return t*t*(3-2*t)
                taper = edge_taper(u)*edge_taper(1-u)*edge_taper(v)*edge_taper(1-v)
                row.append(z * taper * self.width * .025)
            heights.append(row)
        sx = max(abs(row[i + 1] - row[i]) / (self.width / cols) for row in heights for i in range(cols))
        sy = max(abs(heights[j + 1][i] - heights[j][i]) / (self.height / rows) for j in range(rows) for i in range(cols + 1))
        scale = min(1., .30 / (.38 * math.hypot(sx, sy))) if sx or sy else 1.
        # Normalize the seed's maximum surface once, then apply requested
        # strength. Otherwise a saturated bound would erase severity changes.
        mesh = MaterialSurface(self.width, self.height, tuple(tuple(z * scale * self.amount for z in row) for row in heights), projection=0.)
        return mesh, tuple(network), {"minimum_crease_width_page_width": minimum_width,
            "control_cells_xy": [cols, rows], "control_spacing_px": [self.width / cols, self.height / rows],
            "spectrum": "broad_correlated_bulges_connected_fold_shoulders_finite_band_residual_no_IID_control_jitter",
            "global_height_scale": scale, "topology": "variable_hard_core_points_spanning_tree_local_chords_and_irregular_forks"}

    def as_mapping(self):
        return {"algorithm_id": MATERIAL_ALGORITHM_ID, "material_policy": MATERIAL_POLICY,
            "preset": self.preset, "severity": self.severity, "seed": self.seed, "width": self.width, "height": self.height,
            "staff_space_px": self.staff_space_px, "strength": self.strength, "view": self.view,
            "liquids": list(self.liquids), "ink_attenuation": self.ink_attenuation, "family": list(self.effects),
            "crease_network": [list(row) for row in self._network],
            "crease_network_columns": ["center_u", "center_v", "angle_radians", "half_length_page_width", "width_page_width", "signed_relative_height"],
            "surface_design": self._surface_design,
            "component_seeds": {name: self.component_seed(name) for name in ("crease_network", "camera", "material", "surface_light")},
            "ordered_operations": ["source_sRGB_decode_to_linear_reflectance", "source_uv_dried_pigment_optional_print_material_loss",
                "source_uv_paper_grain_and_actual_surface_area_light", "single_shared_inverse_camera_resample", "sRGB_sensor_quantization_lossless_PNG"],
            "physical_scope": "procedural_dried_pigment_and_nonselfoccluding_residual_sheet_not_calibrated_fluid_or_material_simulation",
            "working_bytes_estimate": self.working_bytes_estimate, "max_batch_rows": MAX_BATCH_ROWS,
            "resource_policy": "procedural_no_external_texture_or_new_font", "development_only": True}


def material_spec_from_mapping(value):
    from score_data_generator.contracts import canonical_json_bytes
    result = PaperMaterialCaptureSpec(**{key: value[key] for key in ("preset", "severity", "seed", "width", "height", "staff_space_px", "strength", "view", "liquids", "ink_attenuation")})
    if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)): raise ValueError("MATERIAL_DERIVED_SPEC_MISMATCH")
    return result
