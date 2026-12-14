"""Observed final note displacement, distinct from global proof authority."""
import math
from statistics import median


def measure_deep_geometry(clean_staff, transform):
    from .deep_raster import local_minimum_scales
    points = [row["center_px"] for row in clean_staff.get("notehead_staff_alignment", [])]
    distances, inverses = [], []
    for point in points:
        final = transform.forward(*point)
        distances.append(math.dist(final, transform.camera.forward(*point)))
        inverses.append(math.dist(point, transform.inverse(*final)))
    scales = local_minimum_scales(transform)
    return {"measurement_frame":"FINAL_FITTED_DEGRADED_RASTER_PIXEL",
        "anchor_count":len(points),
        "anchor_displacement_from_same_fitted_planar_camera_min_median_max_px":
            [min(distances),median(distances),max(distances)] if distances else None,
        "observed_inverse_source_anchor_residual_max_px":max(inverses,default=None),
        "all_cell_pixel_footprint_scale_lower_bound_min_median_max":
            [float(scales.min()),float(median(scales.flat)),float(scales.max())],
        "global_map_scale_lower_bound":transform.minimum_scale_bound,
        "displacement_scope":"actual_source_owned_note_centers_not_sampled_global_injectivity_proof",
        "raster_scope":"conservative_local_minification_filter_not_exact_ink_visibility_or_human_readability"}
