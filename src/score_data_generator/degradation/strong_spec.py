"""New Core-v5 capture profile identity; historical Core-v3 specs unchanged."""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass

from .capture_spec import MAX_BATCH_ROWS, MAX_IMAGE_PIXELS, MAX_WORKING_BYTES
from .strong_map import StrongCaptureMap
from .strong_surface import InjectiveSurface, SmoothCrease

STRONG_ALGORITHM_ID = "capture_injective_surface_sensor_v5.0"
STRONG_CAPTURE_PRESETS = {"book_curl_strong": ("book_curl_strong",), "multi_crease_strong": ("multi_crease_strong",)}
STRONG_SEVERITIES = {"strong": (2., 4.), "challenge": (4., 8.)}
STRONG_VIEWS = ("raw_camera", "rectified_residual")


@dataclass(frozen=True)
class StrongCaptureSpec:
    preset: str
    severity: str
    seed: int
    width: int
    height: int
    staff_space_px: float
    strength: float = 1.
    view: str = "raw_camera"

    def __post_init__(self):
        if self.preset not in STRONG_CAPTURE_PRESETS or self.severity not in STRONG_SEVERITIES or self.view not in STRONG_VIEWS:
            raise ValueError("unsupported strong capture preset/severity/view")
        if type(self.seed) is not int or not 0 <= self.seed < 2**64 or type(self.width) is not int or type(self.height) is not int:
            raise ValueError("strong capture dimensions and seed require integers")
        if min(self.width, self.height) < 2 or self.width * self.height > MAX_IMAGE_PIXELS:
            raise ValueError("strong capture exceeds pixel budget")
        if type(self.staff_space_px) not in (int, float) or not math.isfinite(self.staff_space_px) or not 1 <= self.staff_space_px <= 100:
            raise ValueError("strong capture needs bounded measured staff scale")
        if type(self.strength) not in (int, float) or not math.isfinite(self.strength) or not 0 <= self.strength <= 1:
            raise ValueError("strong capture strength must be in [0,1]")
        if self.working_bytes_estimate > MAX_WORKING_BYTES:
            raise ValueError("strong capture exceeds working-memory budget")
        self.map()  # Immutable request fails before image allocation.

    @property
    def working_bytes_estimate(self):
        return self.width * self.height * 32 + self.width * MAX_BATCH_ROWS * 240

    @property
    def amount(self):
        return self.strength * (1 if self.severity == "challenge" else .5)

    @property
    def effects(self):
        return STRONG_CAPTURE_PRESETS[self.preset]

    def component_seed(self, name):
        return int.from_bytes(hashlib.sha256(f"{STRONG_ALGORITHM_ID}:{self.seed}:{name}".encode()).digest()[:8], "big")

    def rng(self, name):
        return random.Random(self.component_seed(name))

    def map(self):
        w, h, amount = self.width, self.height, self.amount
        rng = self.rng("surface")
        sign = rng.choice((-1, 1))
        if self.preset == "book_curl_strong":
            surface = InjectiveSurface(w, h, .78 * self.strength,
                sign * 8.4 * self.staff_space_px * amount)
        else:
            amplitude = self.staff_space_px * 6.3 * amount
            surface = InjectiveSurface(w, h, .18 * self.strength, sign * amplitude * .35,
                tuple(SmoothCrease(sign * amplitude * weight, w * width,
                    angle + rng.uniform(-.025, .025), w * center, h * .5)
                    for weight, width, angle, center in ((1., .115, -.13, .32), (-.85, .10, .16, .67), (.28, .30, -.24, .52))) if amount else ())
        perspective = self.rng("camera")
        px = perspective.choice((-1, 1)) * perspective.uniform(.07, .11) * self.strength
        py = perspective.choice((-1, 1)) * perspective.uniform(.025, .055) * self.strength
        if self.view == "rectified_residual":
            px = py = 0.
        return StrongCaptureMap(surface, px, py, self.view)

    def as_mapping(self):
        return {"algorithm_id": STRONG_ALGORITHM_ID, "preset": self.preset, "severity": self.severity,
            "seed": self.seed, "width": self.width, "height": self.height, "staff_space_px": self.staff_space_px,
            "strength": self.strength, "view": self.view, "family": list(self.effects),
            "component_seeds": {name: self.component_seed(name) for name in ("surface", "camera", "surface_light")},
            "planned_engineering_target": {"metric": "maximum_actual_staff_line_chord_residual_over_local_projected_staff_spacing",
                "range_staff_spaces": list(STRONG_SEVERITIES[self.severity]), "measurement_frame": "final_fitted_raster",
                "scope": "representative_actual_staff_spans_not_page_margin_amplitude", "guaranteed_before_measurement": False},
            "ordered_operations": ["injective_parametric_surface", "normal_coherent_illumination", "single_inverse_camera_resample"],
            "budgets": {"max_image_pixels": MAX_IMAGE_PIXELS, "max_batch_rows": MAX_BATCH_ROWS,
                "max_working_bytes_estimate": MAX_WORKING_BYTES, "working_bytes_estimate": self.working_bytes_estimate,
                "capture_attempts": 1}, "resource_policy": "procedural_no_external_texture_or_new_font",
            "physical_scope": "non_self_occluding_2_5d_engineering_surface_not_calibrated_photography",
            "development_only": True}


def compile_strong_capture(preset, severity, seed, width, height, staff_space_px, strength=1., *, view="raw_camera"):
    return StrongCaptureSpec(preset, severity, seed, width, height, staff_space_px, strength, view)
