"""Public folded-page RGB/scalar replay shared by producer and consumer.

No execution, degradation, core, planning, renderer or image library imports.
NumPy loads only for explicitly requested pixel reconstruction.
"""
from .validation import vector

LIGHT_DIRECTION = tuple(vector([-.35, -.45, 1.], 3, -10000, 10000, "FOLD_LIGHT", unit=True))
AMBIENT = .55
DIRECT = .45
POLICY = "fold_blank_back_fixed_normal_diffuse_v1"
FIELD_NAMES = frozenset({"amodal_staff_coverage", "nonstaff_foreground", "sampling_valid_mask", "overlap_ignore"})


def light_receipt():
    return dict(policy_id=POLICY, strength=1., ambient=AMBIENT, direct=DIRECT,
        light_direction_world=list(LIGHT_DIRECTION), normalization="existing_optics_vector_once",
        backside="white_unprinted_linear_reflectance_one", shadow_kind="none", shadow_strength=0.,
        cast_shadow=False, outside_background="existing_single_page_default_linear_0.20_0.19_0.17")


def _scalar(array, shape):
    import numpy as np
    array = np.asarray(array)
    if array.shape != shape or array.dtype.kind not in "uif" or not np.isfinite(array).all():
        raise ValueError("FOLD_SOURCE_FIELD_FRAME_DTYPE")
    if array.dtype == np.uint8:
        array = array.astype(np.float32)/255.
    elif array.dtype.kind != "f":
        raise ValueError("FOLD_SOURCE_FIELD_DTYPE")
    if (array < 0).any() or (array > 1).any():
        raise ValueError("FOLD_SOURCE_FIELD_DOMAIN")
    return array.astype(np.float32, copy=False)


def render_fold(source_rgb, query, *, source_fields=None, counters=None,
        sampling_policy="fold_directional_midpoint_quadrature_v1"):
    import numpy as np
    from .feature_pixels import linear_rgb
    from .paper_color import background_linear
    from score_data_generator.geometry.fold_sampling import (A2_POLICY, FoldSamplingPlan,
        FoldWorkCounter, quantize_partition)
    from score_data_generator.geometry.sheet_sampling import bilinear_plan, bilinear_samples
    small = getattr(query.surface, "geometry_policy", None) == "small-corner-crumple-folds-v1"
    if small:
        # Every material layer must be front facing and unoccluded before the
        # selected preservation mode allocates or aggregates scalar fields.
        query.surface.validate_no_occlusion(query.camera)
    scalar_dtype = np.float64 if small else np.float32
    # Portable plan admission precedes any full-frame image allocation. A2
    # actual counters are compulsory even when no external ledger is supplied.
    plan = FoldSamplingPlan(query, sampling_policy=sampling_policy)
    if sampling_policy == A2_POLICY:
        work = FoldWorkCounter(counters)
        counters = work
    else:
        work = None
    source_rgb = np.asarray(source_rgb)
    source_shape = (query.surface.source_height, query.surface.source_width)
    if source_rgb.shape != (*source_shape, 3) or source_rgb.dtype != np.uint8:
        raise ValueError("FOLD_SOURCE_RGB8_FRAME")
    if source_fields is None:
        source_fields = {}
    if type(source_fields) is not dict or set(source_fields)-FIELD_NAMES:
        raise ValueError("FOLD_SOURCE_FIELD_NAMES")
    fields = {name: _scalar(array, source_shape) for name, array in source_fields.items()}
    source_linear = linear_rgb(source_rgb)
    shape = (query.height, query.width)
    background = background_linear(None).astype(np.float64)
    rgb = np.empty((*shape, 3), dtype=np.float64)
    rgb[:] = background
    front, back, visible_staff = (np.zeros(shape, dtype=np.float64) for _ in range(3))
    amodal = {name: np.zeros(shape, dtype=scalar_dtype) for name in fields}
    light = np.asarray(LIGHT_DIRECTION)
    for yy, xx, weight, hit in plan.batches(counters):
        nearest = hit["valid"]
        front_hit = nearest & (hit["side"] == 1)
        back_hit = nearest & (hit["side"] == 2)
        front[yy, xx] += front_hit*weight
        back[yy, xx] += back_hit*weight
        # Amodal fields retain all layers, including hidden/back-facing front
        # material; one source primitive may coexist with another at a pixel.
        layer_max = {name: np.zeros(len(xx), dtype=scalar_dtype) for name in fields}
        for layer in hit["layers"]:
            chosen = np.flatnonzero(layer["valid"])
            if not len(chosen):
                continue
            uv = layer["source_uv"][chosen]
            interpolation = bilinear_plan(uv[:, 0]*source_shape[1], uv[:, 1]*source_shape[0], source_shape)
            for name, array in fields.items():
                sampled = bilinear_samples(array, interpolation).astype(scalar_dtype)
                layer_max[name][chosen] = np.maximum(layer_max[name][chosen], sampled)
            owner = chosen[nearest[chosen] & (hit["triangle_id"][chosen] == layer["triangle_id"][chosen])]
            if not len(owner):
                continue
            normal = np.asarray(layer["normal"])
            front_selected = hit["side"][owner] == 1
            gain = AMBIENT+DIRECT*max(float(normal@light), 0.)
            back_gain = AMBIENT+DIRECT*max(float(-normal@light), 0.)
            color = np.full((len(owner), 3), back_gain)
            if front_selected.any():
                front_owner = owner[front_selected]
                front_uv = hit["source_uv"][front_owner]
                front_plan = bilinear_plan(front_uv[:, 0]*source_shape[1], front_uv[:, 1]*source_shape[0], source_shape)
                color[front_selected] = bilinear_samples(source_linear, front_plan)*gain
                if "amodal_staff_coverage" in fields:
                    visible_staff[yy[front_owner], xx[front_owner]] += (
                        bilinear_samples(fields["amodal_staff_coverage"], front_plan)*weight)
            rgb[yy[owner], xx[owner]] += (color-background)*weight
        for name, values in layer_max.items():
            amodal[name][yy, xx] += values*weight
    encoded = np.where(np.clip(rgb, 0, 1) <= .0031308, np.clip(rgb, 0, 1)*12.92,
        1.055*np.clip(rgb, 0, 1)**(1/2.4)-.055)
    fold_arrays = plan.centers(counters)
    page_q, front_q, back_q = quantize_partition(front, back)
    fold_arrays.update(visible_page_coverage=page_q, visible_front_coverage=front_q,
        visible_back_coverage=back_q,
        visible_front_staff_coverage=np.minimum(front_q,
            np.rint(np.clip(visible_staff, 0, 1)*255).astype(np.uint8)))
    projected = {name: np.rint(np.clip(value, 0, 1)*255).astype(np.uint8) for name, value in amodal.items()}
    staff = projected.get("amodal_staff_coverage", np.zeros(shape, dtype=np.uint8))
    foreground = amodal.get("nonstaff_foreground", np.zeros(shape, dtype=scalar_dtype))
    source_valid = np.zeros(shape, dtype=np.uint8)
    if "sampling_valid_mask" in fields:
        from score_data_generator.geometry.fold_sampling import TILE_SIZE
        for y0 in range(0, query.height, TILE_SIZE):
            for x0 in range(0, query.width, TILE_SIZE):
                yy, xx = np.mgrid[y0:min(y0+TILE_SIZE, shape[0]), x0:min(x0+TILE_SIZE, shape[1])]
                defined = np.zeros(xx.shape, dtype=bool)
                for layer in query.layer_samples(xx+.5, yy+.5, counters=counters):
                    valid = layer["valid"]
                    uv = layer["source_uv"][valid]
                    interpolation = bilinear_plan(uv[:, 0]*source_shape[1], uv[:, 1]*source_shape[0], source_shape)
                    defined[valid] |= bilinear_samples(fields["sampling_valid_mask"], interpolation) > 0
                source_valid[yy, xx] = defined.astype(np.uint8)*255
    # Historical latent staff masks are defined only where center source
    # sampling is defined. This domain clipping is separate from visibility;
    # source fragments and new visible coverage preserve their full geometry.
    staff = np.where(source_valid != 0, staff, 0).astype(np.uint8)
    overlap = ((staff > 0) & (foreground > 0)).astype(np.uint8)*255
    # The original three masks stay amodal/support targets. Center visibility
    # is a separate new array and never substitutes for sampling validity.
    result = dict(rgb=np.rint(encoded*255).clip(0, 255).astype(np.uint8),
        fold_arrays=fold_arrays, amodal_fields=projected, amodal_staff_coverage=staff,
        overlap_ignore_mask=overlap,
        sampling_valid_mask=source_valid,
        sampling=plan.as_mapping(), light=light_receipt())
    if work is not None:
        result["sampling_counters"] = work.observations()
    return result
