"""Immutable, deterministic capture parameters for new Core-v3 plans only."""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from typing import Any, Mapping

from score_data_generator.degradation.capture_map import CaptureMap, Ridge, ShallowSurface

ALGORITHM_ID = "capture_surface_sensor_v3.1"
CAPTURE_PRESETS = {
    "perspective": ("perspective",),
    "local_smudge": ("local_smudge",),
    "local_shadow": ("local_shadow",),
    "paper_wrinkle": ("paper_wrinkle",),
    "varied_scan": ("varied_scan",),
    "perspective_smudge": ("perspective", "local_smudge"),
    "paper_wrinkle_shadow": ("paper_wrinkle", "local_shadow"),
    "perspective_shadow_smudge": ("perspective", "local_shadow", "local_smudge"),
    "perspective_smudge_shadow": ("perspective", "local_shadow", "local_smudge"),
    "wrinkle_shadow_scan": ("paper_wrinkle", "local_shadow", "varied_scan"),
}
SEVERITIES = {"low": .4, "medium": .7, "challenge": 1.0}
MAX_IMAGE_PIXELS = 16_000_000
MAX_BATCH_ROWS = 128
MAX_WORKING_BYTES = 512_000_000


def component_seed(seed: int, component: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{ALGORITHM_ID}:{seed}:{component}".encode()).digest()[:8], "big")


@dataclass(frozen=True)
class CaptureSpec:
    preset: str
    severity: str
    seed: int
    width: int
    height: int
    staff_space_px: float
    strength: float = 1.0

    def __post_init__(self) -> None:
        if self.preset not in CAPTURE_PRESETS or self.severity not in SEVERITIES:
            raise ValueError("unsupported capture preset or severity")
        if type(self.seed) is not int or self.seed < 0 or type(self.width) is not int or type(self.height) is not int:
            raise ValueError("capture dimensions and seed must be bounded integers")
        if min(self.width, self.height) < 2 or self.width * self.height > MAX_IMAGE_PIXELS:
            raise ValueError("capture image exceeds pixel budget")
        if not math.isfinite(self.staff_space_px) or not 1 <= self.staff_space_px <= 100:
            raise ValueError("capture requires measured, bounded clean staff scale")
        if not math.isfinite(self.strength) or not 0 <= self.strength <= 1:
            raise ValueError("capture strength must be in [0,1]")
        # Source/result RGB, several uint8 fields plus bounded float work slabs.
        if self.working_bytes_estimate > MAX_WORKING_BYTES:
            raise ValueError("capture exceeds bounded working-memory estimate")

    @property
    def working_bytes_estimate(self) -> int:
        return self.width * self.height * 40 + self.width * MAX_BATCH_ROWS * 192

    @property
    def amount(self) -> float:
        return self.strength * SEVERITIES[self.severity]

    @property
    def effects(self) -> tuple[str, ...]:
        return CAPTURE_PRESETS[self.preset]

    def rng(self, component: str) -> random.Random:
        return random.Random(component_seed(self.seed, component))

    def map(self) -> CaptureMap:
        amount, w, h = self.amount, self.width, self.height
        perspective = self.rng("perspective")
        px, py = (0., 0.)
        if "perspective" in self.effects:
            px = perspective.choice((-1, 1)) * perspective.uniform(.12, .18) * amount
            py = perspective.choice((-1, 1)) * perspective.uniform(.05, .10) * amount
        surface = ShallowSurface()
        if "paper_wrinkle" in self.effects:
            rng = self.rng("paper_surface")
            angle = rng.uniform(-math.pi, math.pi)
            ridge_angle = rng.uniform(-math.pi, math.pi)
            dimension = min(w, h)
            surface = ShallowSurface(
                bow_px=rng.choice((-1, 1)) * dimension * .014 * amount,
                view_x=.6 * math.cos(angle), view_y=.6 * math.sin(angle),
                ridges=(Ridge(dimension * .009 * amount, dimension * rng.uniform(.07, .12),
                              math.cos(ridge_angle), math.sin(ridge_angle), rng.uniform(.25, .75) * w, rng.uniform(.2, .8) * h),),
            )
        return CaptureMap(w, h, px, py, surface)

    def as_mapping(self) -> dict[str, Any]:
        return {"algorithm_id": ALGORITHM_ID, "preset": self.preset, "family": list(self.effects),
                "severity": self.severity, "seed": self.seed, "width": self.width, "height": self.height,
                "staff_space_px": self.staff_space_px, "strength": self.strength,
                "component_seeds": {name: component_seed(self.seed, name) for name in
                                    ("perspective", "paper_surface", "surface_light", "shadow", "shadow_gradient", "smudge", "scan", "sensor_noise")},
                "ordered_operations": ["page_surface_height", "surface_illumination", "camera_projection_single_resample",
                                       "sensor_local_shadow", "sensor_lens_smudge", "sensor_scan_resample_jpeg"],
                "surface_frame": "CLEAN_PAGE_PIXEL", "appearance_frame": "CAMERA_SENSOR_PIXEL",
                "budgets": {"max_image_pixels": MAX_IMAGE_PIXELS, "max_batch_rows": MAX_BATCH_ROWS,
                            "max_working_bytes_estimate": MAX_WORKING_BYTES,
                            "working_bytes_estimate": self.working_bytes_estimate, "capture_attempts": 1},
                "resource_policy": "procedural_no_external_texture_or_new_font", "development_only": True}


def compile_capture(preset: str, severity: str, seed: int, width: int, height: int,
                    staff_space_px: float, strength: float = 1.0) -> CaptureSpec:
    return CaptureSpec(preset, severity, seed, width, height, staff_space_px, strength)


def capture_spec_from_mapping(value: Mapping[str, Any]) -> CaptureSpec:
    if value.get("algorithm_id") != ALGORITHM_ID:
        raise ValueError("capture specification algorithm mismatch")
    return CaptureSpec(**{key: value[key] for key in
                          ("preset", "severity", "seed", "width", "height", "staff_space_px", "strength")})
