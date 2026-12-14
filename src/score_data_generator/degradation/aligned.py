"""Photometric scan and invertible vertical-shear page-warp development profiles."""

from __future__ import annotations

import copy
import io
import math
import random
from dataclasses import dataclass
from statistics import median
from typing import TYPE_CHECKING, Any, Mapping, Sequence

if TYPE_CHECKING:
    from PIL import Image

from score_data_generator.geometry.curves import tangent_at_x, transform_polyline, y_at_x


@dataclass(frozen=True)
class SmoothPageWarp:
    width: int
    height: int
    amplitude_px: float
    phase_radians: float

    def __post_init__(self) -> None:
        if min(self.width, self.height) < 2 or not all(math.isfinite(value) for value in (self.amplitude_px, self.phase_radians)):
            raise ValueError("invalid page warp dimensions or parameters")
        if abs(self.amplitude_px) > self.height / 20:
            raise ValueError("page warp exceeds bounded development amplitude")

    def displacement(self, x: float) -> float:
        return self.amplitude_px * math.sin(2 * math.pi * x / self.width + self.phase_radians)

    def forward(self, x: float, y: float) -> tuple[float, float]:
        return x, y + self.displacement(x)

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        return x, y - self.displacement(x)

    def source_valid(self, x: float, y: float) -> bool:
        source_x, source_y = self.inverse(x, y)
        return 0 <= source_x <= self.width and 0 <= source_y <= self.height

    def as_mapping(self) -> dict[str, Any]:
        errors = [math.dist((x, y), self.inverse(*self.forward(x, y)))
                  for x in (0.0, self.width / 4, self.width / 2, float(self.width))
                  for y in (0.0, self.height / 2, float(self.height))]
        return {
            "kind": "smooth_vertical_sine_shear_v1",
            "forward": "x'=x; y'=y+A*sin(2*pi*x/width+phase)",
            "inverse": "x=x'; y=y'-A*sin(2*pi*x'/width+phase)",
            "amplitude_px": self.amplitude_px, "phase_radians": self.phase_radians,
            "width": self.width, "height": self.height,
            "jacobian_determinant": 1.0, "globally_injective": True,
            "roundtrip_max_error_px": max(errors),
            "source_frame": "RASTER_PIXEL", "target_frame": "DEGRADED_RASTER_PIXEL",
        }


@dataclass(frozen=True)
class DegradedPage:
    png_bytes: bytes
    truth: dict[str, Any]
    valid_mask_png: bytes
    metadata: dict[str, Any]


def _png(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def warp_image(image: Image.Image, warp: SmoothPageWarp) -> tuple[Image.Image, Image.Image]:
    """Inverse-map each pixel-center column; the same analytic map transforms truth."""
    from PIL import Image

    if image.size != (warp.width, warp.height):
        raise ValueError("warp/image frame mismatch")
    source = image.convert("RGB")
    result = Image.new("RGB", image.size, "white")
    mask = bytearray(warp.width * warp.height)
    for x in range(warp.width):
        displacement = warp.displacement(x + 0.5)
        column = source.transform(
            (1, warp.height), Image.Transform.AFFINE,
            (1, 0, x, 0, 1, -displacement), resample=Image.Resampling.BICUBIC,
            fillcolor="white",
        )
        result.paste(column, (x, 0))
        for y in range(warp.height):
            if 0 <= y + 0.5 - displacement <= warp.height:
                mask[y * warp.width + x] = 255
    return result, Image.frombytes("L", image.size, bytes(mask))


def _transform_visual_objects(
    objects: Sequence[Mapping[str, Any]], warp: SmoothPageWarp, step: float
) -> list[dict[str, Any]]:
    transformed = []
    for source in objects:
        row = copy.deepcopy(dict(source))
        if "polygon_px" in row:
            polygon = [tuple(point) for point in row["polygon_px"]]
        elif "bbox_px" in row:
            x0, y0, x1, y1 = row["bbox_px"]
            polygon = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            row["geometry_scope"] = "sampled_transformed_bbox_boundary_not_glyph_outline"
        else:
            raise ValueError("visual object needs explicit raster polygon or bbox")
        if len(polygon) < 3 or not all(math.isfinite(value) for point in polygon for value in point):
            raise ValueError("visual object has invalid polygon coordinates")
        if polygon[0] != polygon[-1]:
            polygon.append(polygon[0])
        points = transform_polyline(polygon, warp.forward, max_step=step)
        row["polygon_px"] = points
        row["bbox_px"] = [min(point[0] for point in points), min(point[1] for point in points),
                          max(point[0] for point in points), max(point[1] for point in points)]
        if "center_px" in row:
            row["center_px"] = warp.forward(*row["center_px"])
        row["clipping"] = "CLIPPED" if any(not (0 <= x <= warp.width and 0 <= y <= warp.height) for x, y in points) else "NONE"
        transformed.append(row)
    return transformed


def _warp_truth(truth: Mapping[str, Any], warp: SmoothPageWarp, spacing: float) -> dict[str, Any]:
    transformed = copy.deepcopy(dict(truth))
    transformed["coordinate_space"] = "DEGRADED_RASTER_PIXEL"
    transformed["latent_geometry_status"] = "FORWARD_TRANSFORMED_FINAL_SVG_GEOMETRY"
    transformed["image_transform"] = warp.as_mapping()
    transformed["frames"]["target_space"] = "CLEAN_RASTER_PIXEL"
    transformed["clean_to_degraded_frame"] = warp.as_mapping()
    max_step = min(1.0, spacing / 4)
    curvature_bound = abs(warp.amplitude_px) * (2 * math.pi / warp.width) ** 2
    for surface in transformed["surfaces"]:
        valid_radius = float(surface["valid_normal_distance_px"])
        surface["nearest_curve_validity"] = (
            "VALID_BOUNDED_TUBE" if curvature_bound * valid_radius < 0.5 else "AMBIGUOUS_CURVATURE"
        )
        if surface["nearest_curve_validity"] != "VALID_BOUNDED_TUBE":
            raise ValueError("warp staff-coordinate tube is not uniquely bounded")
        surface["ordered_line_curves_px"] = [
            transform_polyline(curve, warp.forward, max_step=max_step)
            for curve in surface["ordered_line_curves_px"]
        ]
        surface["centerline_px"] = transform_polyline(surface["centerline_px"], warp.forward, max_step=max_step)
        centers = surface["centerline_px"]
        curves = surface["ordered_line_curves_px"]
        surface["local_direction_unit"] = [(x, *tangent_at_x(centers, x)) for x, _ in centers]
        surface["local_spacing_px"] = [(x, median([y_at_x(curves[rank + 1], x) - y_at_x(curves[rank], x)
                                                  for rank in range(len(curves) - 1)]) * tangent_at_x(centers, x)[0])
                                       for x, _ in centers]
        surface["spacing_basis"] = "local_normal_projection_of_forward_corresponding_lines"
        surface["max_curvature_bound_px_inverse"] = curvature_bound
    for row in transformed.get("notehead_staff_alignment", []):
        row["clean_center_px"] = row["center_px"]
        row["center_px"] = warp.forward(*row["center_px"])
        row["clean_staff_coordinate"] = row.pop("staff_coordinate", None)
        row["staff_coordinate"] = {
            "status": "INVERSE_PULLBACK_TO_CLEAN_STAFF_FRAME",
            "clean_point_px": warp.inverse(*row["center_px"]),
            "coordinate": row["clean_staff_coordinate"],
            "not_nearest_warped_curve_coordinate": True,
        }
    transformed["visible_staff_ink"] = {"status": "NOT_COMPUTED"}
    return transformed


def create_degradation(
    image: Image.Image | bytes,
    clean_truth: Mapping[str, Any],
    *,
    preset: str,
    seed: int,
    parent_id: str,
    split_family: str,
    split: str,
    visual_objects: Sequence[Mapping[str, Any]] = (),
) -> DegradedPage:
    """Pure payload API. Caller publishes only after the clean parent passes."""
    from PIL import Image, ImageEnhance, ImageFilter

    if preset not in {"mild_scan", "smooth_page_warp"}:
        raise ValueError(f"UNSUPPORTED degradation preset: {preset}")
    source = Image.open(io.BytesIO(image)).convert("RGB") if isinstance(image, bytes) else image.convert("RGB")
    if source.size != tuple(clean_truth["frames"]["raster_size"]):
        raise ValueError("image/staff frame mismatch")
    if not parent_id or not split_family or split not in {"train", "validation", "test"} or clean_truth.get("coordinate_space") != "RASTER_PIXEL":
        raise ValueError("degradation requires clean raster truth and explicit lineage")
    if clean_truth.get("latent_geometry_status") != "FINAL_SVG_DERIVED":
        raise ValueError("degradation requires actual final-SVG-derived clean geometry")
    spacings = [value for surface in clean_truth["surfaces"] for _, value in surface["local_spacing_px"]]
    if not spacings or min(spacings) <= 0:
        raise ValueError("degradation strength needs measured staff spacing")
    spacing = median(spacings)
    metadata: dict[str, Any] = {
        "preset": preset, "component_seed": seed, "clean_parent_id": parent_id,
        "split_family": split_family, "split": split, "development_only": True,
        "staff_space_px": spacing, "visible_staff_ink_status": "NOT_COMPUTED",
    }
    if preset == "mild_scan":
        radius = 0.045 * spacing
        result = ImageEnhance.Contrast(source.filter(ImageFilter.GaussianBlur(radius))).enhance(0.95)
        truth = copy.deepcopy(dict(clean_truth))
        truth["visual_objects"] = copy.deepcopy(list(visual_objects))
        truth["image_transform"] = {"kind": "identity", "geometry_unchanged": True}
        mask = Image.new("L", source.size, 255)
        metadata.update({"blur_sigma_staff_spaces": 0.045, "blur_radius_px": radius,
                         "contrast_factor": 0.95, "geometry_unchanged": True})
    else:
        warp = SmoothPageWarp(source.width, source.height, 0.6 * spacing, random.Random(seed).uniform(0, 2 * math.pi))
        result, mask = warp_image(source, warp)
        truth = _warp_truth(clean_truth, warp, spacing)
        truth["visual_objects"] = _transform_visual_objects(visual_objects, warp, min(1.0, spacing / 4))
        metadata.update({"amplitude_staff_spaces": 0.6, "transform": warp.as_mapping(),
                         "geometry_unchanged": False})
    truth["development_lineage"] = metadata
    metadata["valid_pixel_count"] = mask.histogram()[255]
    metadata["clipped_pixel_count"] = source.width * source.height - metadata["valid_pixel_count"]
    return DegradedPage(_png(result), truth, _png(mask), metadata)
