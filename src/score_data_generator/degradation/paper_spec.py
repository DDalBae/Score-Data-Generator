"""Explicit new opt-in residual crumple and dried paper-liquid policy."""
from __future__ import annotations
import hashlib
import math
import random
from dataclasses import dataclass, field

from .capture_spec import MAX_BATCH_ROWS, MAX_IMAGE_PIXELS, MAX_WORKING_BYTES
from .paper_surface import PaperSurface, PaperCaptureMap

PAPER_ALGORITHM_ID = "paper_uv_crumple_dried_liquid_v1"
LIQUID_EFFECTS = ("coffee_ring", "coffee_spill", "liquid_splash", "water_tide")
PAPER_PRESETS = ("crumpled_flattened", *LIQUID_EFFECTS)


def normalize_liquids(value):
    if type(value) not in (list, tuple) or len(value) > 4:
        raise ValueError("PAPER_LIQUID_BOUNDED_LIST_REQUIRED")
    result, seen = [], set()
    for row in value:
        if type(row) is not dict or not {"effect"} <= set(row) <= {"effect", "strength", "coverage", "color_rgb", "seed"}:
            raise ValueError("PAPER_LIQUID_FIELDS")
        effect = row["effect"]
        strength, coverage = row.get("strength", 1.), row.get("coverage", .22)
        if effect not in LIQUID_EFFECTS or effect in seen:
            raise ValueError("PAPER_LIQUID_UNKNOWN_OR_DUPLICATE_EFFECT")
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (strength, coverage)) or not 0 <= strength <= 1 or not .02 <= coverage <= .6:
            raise ValueError("PAPER_LIQUID_PARAMETER_BOUNDS")
        color = row.get("color_rgb", [164, 133, 89] if effect != "water_tide" else [211, 218, 221])
        if type(color) not in (list, tuple) or len(color) != 3 or any(type(c) is not int or not 40 <= c <= 245 for c in color):
            raise ValueError("PAPER_LIQUID_RGB_BOUNDS")
        if "seed" in row and (type(row["seed"]) is not int or not 0 <= row["seed"] < 2**64):
            raise ValueError("PAPER_LIQUID_SEED_BOUND")
        seen.add(effect)
        result.append({"effect": effect, "strength": strength, "coverage": coverage, "color_rgb": list(color),
            **({"seed": row["seed"]} if "seed" in row else {})})
    return tuple(result)


@dataclass(frozen=True)
class PaperCaptureSpec:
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
    _map: PaperCaptureMap = field(init=False, repr=False, compare=False)
    _network: tuple = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if self.preset not in PAPER_PRESETS or self.severity not in {"low", "medium", "challenge"}:
            raise ValueError("PAPER_CAPTURE_UNSUPPORTED_PRESET_OR_SEVERITY")
        if type(self.seed) is not int or not 0 <= self.seed < 2**64 or type(self.width) is not int or type(self.height) is not int or min(self.width, self.height) < 2 or self.width * self.height > MAX_IMAGE_PIXELS:
            raise ValueError("PAPER_CAPTURE_DIMENSION_SEED_BUDGET")
        if any(type(v) not in (float, int) or not math.isfinite(v) for v in (self.staff_space_px, self.strength, self.ink_attenuation)) or not 1 <= self.staff_space_px <= 100 or not 0 <= self.strength <= 1 or not 0 <= self.ink_attenuation <= .6:
            raise ValueError("PAPER_CAPTURE_FINITE_PARAMETER_BOUNDS")
        liquids = normalize_liquids(self.liquids)
        if self.preset in LIQUID_EFFECTS and not liquids:
            liquids = normalize_liquids([{"effect": self.preset}])
        if self.preset in LIQUID_EFFECTS and self.preset not in {r["effect"] for r in liquids}:
            raise ValueError("PAPER_CAPTURE_NAMED_LIQUID_REQUIRED")
        object.__setattr__(self, "liquids", liquids)
        if self.working_bytes_estimate > MAX_WORKING_BYTES:
            raise ValueError("PAPER_CAPTURE_WORKING_MEMORY_BUDGET")
        mesh, network = self._surface()
        perspective = self.rng("camera")
        px, py = (perspective.uniform(-.04, .04) * self.amount, perspective.uniform(-.025, .025) * self.amount)
        if self.view == "rectified_residual": px = py = 0.
        object.__setattr__(self, "_map", PaperCaptureMap(mesh, px, py, self.view))
        object.__setattr__(self, "_network", network)

    @property
    def amount(self): return self.strength * {"low": .35, "medium": .65, "challenge": 1.}[self.severity]
    @property
    def effects(self): return (("crumpled_flattened",) if self.preset == "crumpled_flattened" else ()) + tuple(r["effect"] for r in self.liquids)
    @property
    def working_bytes_estimate(self):
        return self.width * self.height * 48 + self.width * MAX_BATCH_ROWS * 360 + 1_000_000
    def component_seed(self, name):
        return int.from_bytes(hashlib.sha256(f"{PAPER_ALGORITHM_ID}:{self.seed}:{name}".encode()).digest()[:8], "big")
    def rng(self, name): return random.Random(self.component_seed(name))
    def map(self): return self._map

    def _surface(self):
        if self.preset != "crumpled_flattened" or not self.amount:
            return PaperSurface(self.width, self.height, ((0.,) * 4,) * 4), ()
        rng = self.rng("crease_network")
        # Linked star-shaped local segments create crossings and branches.
        # All endpoint/width/sign choices belong to this page's stable seed.
        hubs = [(rng.uniform(.15, .85), rng.uniform(.13, .87)) for _ in range(7)]
        network = []
        for index in range(32):
            cx, cy = hubs[index % len(hubs)]
            angle = rng.uniform(-math.pi, math.pi)
            length = rng.uniform(.10, .32)
            network.append((cx, cy, angle, length, rng.uniform(.009, .023),
                rng.choice((-1., 1.)) * rng.uniform(.3, 1.)))
        cols, rows = 80, 96
        micro_rng = self.rng("micro_height")
        heights = []
        for j in range(rows + 1):
            row, v = [], j / rows
            for i in range(cols + 1):
                u = i / cols
                if i in (0, 1, cols - 1, cols) or j in (0, 1, rows - 1, rows):
                    row.append(0.)
                    continue
                z = .55 * math.sin(2 * math.pi * u + rng_seed_phase(self.seed)) * math.sin(math.pi * v)
                z += .24 * (micro_rng.random() - .5)
                for cx, cy, angle, length, width, amplitude in network:
                    dx, dy = u - cx, (v - cy) * self.height / self.width
                    along = dx * math.cos(angle) + dy * math.sin(angle)
                    across = -dx * math.sin(angle) + dy * math.cos(angle)
                    z += amplitude * math.exp(-.5 * (across / width)**2 - .5 * (along / length)**4)
                taper = (math.sin(math.pi * u) * math.sin(math.pi * v))**2
                row.append(z * taper * self.staff_space_px * 3.5 * self.amount)
            heights.append(row)
        sx = max(abs(row[i + 1] - row[i]) / (self.width / cols) for row in heights for i in range(cols))
        sy = max(abs(heights[j + 1][i] - heights[j][i]) / (self.height / rows) for j in range(rows) for i in range(cols + 1))
        # Scale the complete surface once, using exact edge slopes that cover
        # every spline derivative by the convex-hull property of its basis.
        scale = min(1., .34 / (.42 * sy) if sy else 1., .48 / (.42 * sx) if sx else 1.)
        return PaperSurface(self.width, self.height, tuple(tuple(z * scale for z in row) for row in heights)), tuple(network)

    def as_mapping(self):
        return {"algorithm_id": PAPER_ALGORITHM_ID, "preset": self.preset, "severity": self.severity,
            "seed": self.seed, "width": self.width, "height": self.height, "staff_space_px": self.staff_space_px,
            "strength": self.strength, "view": self.view, "liquids": list(self.liquids), "ink_attenuation": self.ink_attenuation,
            "family": list(self.effects), "crease_network": [list(row) for row in self._network],
            "crease_network_columns": ["center_u", "center_v", "angle_radians", "half_length_page_width", "width_page_width", "signed_relative_height"],
            "component_seeds": {name: self.component_seed(name) for name in ("crease_network", "micro_height", "camera", "surface_light", *LIQUID_EFFECTS)},
            "micro_surface": "seeded_control_height_residual_smoothed_by_same_actual_cubic_surface_not_independent_normal_noise",
            "ordered_operations": ["source_uv_dried_liquid_and_optional_ink_attenuation", "actual_spline_surface_normal_illumination", "single_shared_inverse_camera_resample"],
            "physical_scope": "procedural_residual_crumpled_then_flattened_paper_not_calibrated_material_plasticity",
            "working_bytes_estimate": self.working_bytes_estimate, "max_batch_rows": MAX_BATCH_ROWS,
            "resource_policy": "procedural_no_external_texture_or_new_font", "development_only": True}


def rng_seed_phase(seed): return (seed % 1009) / 1009 * 2 * math.pi


def paper_spec_from_mapping(value):
    from score_data_generator.contracts import canonical_json_bytes
    result = PaperCaptureSpec(**{key: value[key] for key in ("preset", "severity", "seed", "width", "height", "staff_space_px", "strength", "view", "liquids", "ink_attenuation")})
    if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)):
        raise ValueError("PAPER_CAPTURE_DERIVED_SPEC_MISMATCH")
    return result
