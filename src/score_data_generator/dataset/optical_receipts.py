"""Portable receipt contracts and physical bounds, never a pixel producer.

Measured extrema/counts are constrained claims. Metadata validation does not
reconstruct RGB or certify those measurements from a renderer replay.
"""
import math
import random
import re

from score_data_generator.optics.policy import appearance_roles, lens_roles, sensor_roles, logical_sensor_size
from score_data_generator.optics.droplets import plan_droplets
from score_data_generator.optics.quality import POLICY as QUALITY_POLICY, THRESHOLDS
from .contract import require, canonical_digest

_COMMON = {"schema_version", "policy", "seed", "frame", "roles"}


def _keys(value, expected, code):
    require(type(value) is dict and set(value) == expected, code)


def _same(value, expected):
    # Ordinary Python equality aliases False/0 and True/1 in nested receipts.
    return canonical_digest(value) == canonical_digest(expected)


def _number(value, low, high, code):
    require(type(value) in (float, int) and math.isfinite(value) and low <= value <= high, code)


def _count(value, maximum, code):
    require(type(value) is int and 0 <= value <= maximum, code)


def _range(value, low, high, code):
    require(type(value) is list and len(value) == 2, code)
    for item in value: _number(item, low, high, code)
    require(value[0] <= value[1], code)


def _droplets(component, selected, seed, source):
    active = selected["strength"] > 0
    _keys(component, _COMMON | {"source_raster_size", "fluid_plan_calls", "flow_distance_evaluations",
        "full_page_liquid_evaluations", "support_kernel", "visible_glyph_ink", "drops",
        "roi_evaluated_pixels", "union_support_pixels", "connected_groups"}
        | ({"union_support_fraction", "union_definition"} if active else set()), "OPTICAL_DROPLET_SCHEMA")
    plans = plan_droplets(selected, seed=seed, source_size=source)
    require(_same(component["drops"], plans) and component["source_raster_size"] == source
        and all(type(component[k]) is int and component[k] == 0 for k in
            ("fluid_plan_calls", "flow_distance_evaluations", "full_page_liquid_evaluations"))
        and component["support_kernel"] == "max((1-q)^2*(1+2q),729/16*q^4*(1-q)^2*drying_fraction)*strength; zero_for_q_ge_one"
        and component["visible_glyph_ink"] == "NOT_COMPUTED", "OPTICAL_DROPLET_PLAN_OR_FLOW")
    w, h = source
    roi = sum((min(w, math.ceil(p["support_box_uv"][2] * w)) - max(0, math.floor(p["support_box_uv"][0] * w)))
        * (min(h, math.ceil(p["support_box_uv"][3] * h)) - max(0, math.floor(p["support_box_uv"][1] * h))) for p in plans)
    require(type(component["roi_evaluated_pixels"]) is int and component["roi_evaluated_pixels"] == roi,
        "OPTICAL_DROPLET_ACTUAL_ROI")
    count = component["union_support_pixels"]
    _count(count, min(w * h, roi), "OPTICAL_DROPLET_UNION_COUNTS")
    _count(component["connected_groups"], count, "OPTICAL_DROPLET_UNION_COUNTS")
    require((count == 0) == (component["connected_groups"] == 0), "OPTICAL_DROPLET_UNION_COUNTS")
    if active:
        _number(component["union_support_fraction"], 0, 1, "OPTICAL_DROPLET_UNION_COUNTS")
        require(component["union_support_fraction"] == count / (w * h)
            and component["union_definition"] == "single_boolean_union_gt_1_over_255_not_sum_of_drop_areas",
            "OPTICAL_DROPLET_UNION_COUNTS")


def _illumination(component, selected):
    _keys(component, _COMMON | {"shadow_scope", "geometry_visibility_change", "scene_or_bvh_calls",
        "stochastic_parameters"} | ({"observed_gain_range"} if selected["strength"] else set()),
        "OPTICAL_ILLUMINATION_SCHEMA")
    require(component["shadow_scope"] == "declared_procedural_illumination_not_geometric_cast_shadow"
        and component["geometry_visibility_change"] == "NONE"
        and type(component["scene_or_bvh_calls"]) is int and component["scene_or_bvh_calls"] == 0
        and component["stochastic_parameters"] == "NONE", "OPTICAL_ILLUMINATION_SCOPE")
    if selected["strength"]:
        lower = 1 - selected["strength"] + selected["strength"] * selected["ambient"]
        upper = lower + selected["strength"] * selected["direct"]
        _range(component["observed_gain_range"], max(0, lower - 3e-7), upper + 3e-7, "OPTICAL_ILLUMINATION_GAIN")


def _sleeve(component, selected, seed, source, transform):
    active = selected["strength"] > 0
    _keys(component, _COMMON | {"refraction_displacement_px", "scope", "light_footprint", "radiance_bound",
        "reflection_radiance_normalizer", "reflection_support"} | ({"camera_position_mm",
        "wrinkle_phase_radians", "energy_coefficient_max", "observed_reflection_radiance_max",
        "observed_output_radiance_max", "transmission_range"} if active else set()), "OPTICAL_SLEEVE_SCHEMA")
    require(component["refraction_displacement_px"] == 0 and component["radiance_bound"] == 16.
        and component["reflection_radiance_normalizer"] == 12.
        and component["scope"] == "Schlick_thin_layer_energy_coefficients_and_finite_angular_rectangles_not_calibrated_BSDF"
        and component["light_footprint"] == "rectangular_angular_footprint_convolved_with_normalized_compact_cubic_kernel",
        "OPTICAL_SLEEVE_SCOPE")
    support = component["reflection_support"]
    _keys(support, {"field", "threshold", "comparison", "pixels", "fraction"}, "OPTICAL_SLEEVE_SUPPORT_SCHEMA")
    require(support["field"] == "sleeve_reflection_contribution_over_twelve"
        and support["threshold"] == 1 / 255 and support["comparison"] == ">", "OPTICAL_SLEEVE_SUPPORT_DEFINITION")
    total = source[0] * source[1]
    _count(support["pixels"], total if active else 0, "OPTICAL_SLEEVE_SUPPORT_COUNT")
    _number(support["fraction"], 0, 1, "OPTICAL_SLEEVE_SUPPORT_COUNT")
    require(support["fraction"] == support["pixels"] / total, "OPTICAL_SLEEVE_SUPPORT_COUNT")
    if not active: return
    camera = list(transform.camera.position_mm())
    supplied = component["camera_position_mm"]
    require(type(supplied) is list and len(supplied) == 3, "OPTICAL_SLEEVE_CAMERA")
    for actual, expected in zip(supplied, camera, strict=True):
        _number(actual, expected - 1e-4, expected + 1e-4, "OPTICAL_SLEEVE_CAMERA")
    phase = random.Random(seed).uniform(0, 2 * math.pi) if selected["wrinkle_amplitude"] and selected["wrinkle_frequency"] else 0.
    _number(component["wrinkle_phase_radians"], 0, 2 * math.pi, "OPTICAL_SLEEVE_PHASE")
    require(component["wrinkle_phase_radians"] == phase, "OPTICAL_SLEEVE_PHASE")
    _number(component["energy_coefficient_max"], 0, 1 + 2e-7, "OPTICAL_SLEEVE_ENERGY")
    light_bound = selected["strength"] * max(sum(light["radiance"] * light["color_rgb"][i]
        for light in selected["lights"]) for i in range(3)) if selected["ior"] != 1 else 0
    _number(component["observed_reflection_radiance_max"], 0, light_bound + 2e-6, "OPTICAL_SLEEVE_ENERGY")
    _number(component["observed_output_radiance_max"], 0, 16, "OPTICAL_SLEEVE_ENERGY")
    f0 = ((selected["ior"] - 1) / (selected["ior"] + 1)) ** 2
    lower = 1 - selected["strength"]
    upper = lower + selected["strength"] * selected["transmission"] * (1 - 2 * f0 / (1 + f0))
    if selected["ior"] == 1: lower = upper
    _range(component["transmission_range"], max(0, lower - 3e-7), min(1, upper + 3e-7), "OPTICAL_SLEEVE_TRANSMISSION")
    maximum = component["observed_reflection_radiance_max"] / 12
    # The diagnostic division is float32, whereas the serialized maximum is a
    # Python float. Preserve that final rounding boundary rather than asserting
    # false exact equality of the two threshold computations.
    require(maximum >= support["threshold"] - 2e-8 if support["pixels"] else
        maximum <= support["threshold"] + 2e-8, "OPTICAL_SLEEVE_SUPPORT_MAXIMUM")


def _lens(lens, options, seed, target):
    active = options is not None and options["strength"] > 0
    _keys(lens, _COMMON | {"stored_raster_size", "psf_reference_raster_size", "psf_reference_frame", "psf", "scope"}
        | ({"regions", "psf_sigma_stored_px", "filter_bank_size", "observed_blur_weight_range"} if active else set()),
        "OPTICAL_LENS_SCHEMA")
    require(lens["schema_version"] == "camera_lens_haze_v1" and _same(lens["policy"], options)
        and type(lens["seed"]) is int and lens["seed"] == seed and lens["roles"] == lens_roles(options)
        and lens["frame"] == "CAMERA_RASTER_PX" and lens["stored_raster_size"] == target
        and lens["psf_reference_raster_size"] == target and lens["psf_reference_frame"] == "STORED_CAMERA_GRID"
        and lens["psf"] == "positive_normalized_three_box_mixture_and_bilinear_line_finite_bank_reflect_centers"
        and lens["scope"] == "procedural_oily_lens_not_fingerprint_ink_or_calibrated_optics", "OPTICAL_LENS_BINDING")
    if not active: return
    rng, expected = random.Random(seed), []
    for _ in range(options["region_count"]):
        expected.append({"center_camera_uv": [options["center_uv"][0] + rng.uniform(-.38, .38) * options["spread_uv"],
            options["center_uv"][1] + rng.uniform(-.38, .38) * options["spread_uv"]],
            "radius_camera_uv": [options["spread_uv"] * rng.uniform(.22, .6), options["spread_uv"] * rng.uniform(.18, .5)]})
    require(_same(lens["regions"], expected) and lens["psf_sigma_stored_px"] == [options["sigma_sensor_px"]] * 2
        and type(lens["filter_bank_size"]) is int and lens["filter_bank_size"] == 2, "OPTICAL_LENS_REALIZATION")
    _range(lens["observed_blur_weight_range"], max(0, options["strength"] * options["film"] - 2e-7),
        options["strength"] + 2e-7, "OPTICAL_LENS_WEIGHT")


def _sensor(sensor, options, seed, target):
    _keys(sensor, _COMMON | {"logical_sensor_size", "stored_raster_size", "source_geometry_change", "axis_sample_ratios",
        "processing_order", "logical_saturated_pixels", "logical_saturated_fraction", "noise_model", "jpeg_on_logical_grid",
        "visible_glyph_ink"}, "OPTICAL_SENSOR_SCHEMA")
    logical = logical_sensor_size(target, options)
    require(sensor["schema_version"] == "logical_sensor_v1" and _same(sensor["policy"], options)
        and type(sensor["seed"]) is int and sensor["seed"] == seed and sensor["roles"] == sensor_roles(options)
        and sensor["frame"] == "CAMERA_RASTER_PX" and sensor["stored_raster_size"] == target
        and sensor["logical_sensor_size"] == logical and sensor["source_geometry_change"] == "NONE_SAME_GRID_RESTORE"
        and sensor["axis_sample_ratios"] == [logical[0] / target[0], logical[1] / target[1]], "OPTICAL_SENSOR_BINDING")
    active = options is not None and options["strength"] > 0
    order = []
    if active and options["focus_sigma_px"] * options["strength"]: order.append("optical_focus_finite_psf_on_stored_grid")
    if logical != target: order.append("pixel_edge_area_integration_to_logical_sensor")
    if active and 1 + options["strength"] * (options["exposure"] - 1) != 1: order.append("logical_sensor_exposure")
    for name in ("read_noise_std", "shot_noise"):
        if active and options[name] * options["strength"]: order.append(name + "_on_logical_grid")
    order.append("final_sensor_clip")
    jpeg = active and options["jpeg_quality"] is not None
    if jpeg: order.append("logical_grid_srgb_jpeg_roundtrip")
    if logical != target: order.append("single_pixel_center_bilinear_restoration")
    require(sensor["processing_order"] == order and type(sensor["jpeg_on_logical_grid"]) is bool
        and sensor["jpeg_on_logical_grid"] == jpeg
        and sensor["noise_model"] == "independent_gaussian_read_plus_signal_sqrt_gaussian_shot_approximation"
        and sensor["visible_glyph_ink"] == "NOT_COMPUTED", "OPTICAL_SENSOR_PROCESSING_ORDER")
    count, total = sensor["logical_saturated_pixels"], logical[0] * logical[1]
    _count(count, total, "OPTICAL_SENSOR_SATURATION_COUNT")
    _number(sensor["logical_saturated_fraction"], 0, 1, "OPTICAL_SENSOR_SATURATION_COUNT")
    require(abs(sensor["logical_saturated_fraction"] - count / total) <= 1e-7, "OPTICAL_SENSOR_SATURATION_COUNT")


def _quality(quality, stratum, target):
    _keys(quality, {"policy", "stratum", "thresholds", "status", "source_anchor_tiles", "median_contrast_ratio",
        "p10_contrast_ratio", "low_contrast_tile_fraction", "measurement_frame", "recognition_accuracy",
        "exact_visible_glyph_ink"}, "OPTICAL_QUALITY_SCHEMA")
    require(stratum in THRESHOLDS and quality["policy"] == QUALITY_POLICY and quality["stratum"] == stratum
        and quality["thresholds"] == THRESHOLDS[stratum]
        and quality["measurement_frame"] == "same_geometry_camera_grid_linear_rgb_source_dark_and_paper_sets"
        and quality["recognition_accuracy"] == quality["exact_visible_glyph_ink"] == "NOT_COMPUTED",
        "OPTICAL_QUALITY_POLICY_BINDING")
    _count(quality["source_anchor_tiles"], math.ceil(target[0] / 64) * math.ceil(target[1] / 64), "OPTICAL_QUALITY_ANCHORS")
    require(quality["source_anchor_tiles"] > 0, "OPTICAL_QUALITY_ANCHORS")
    for name in ("median_contrast_ratio", "p10_contrast_ratio"):
        _number(quality[name], -1 / .45 - 1e-6, 1 / .45 + 1e-6, "OPTICAL_QUALITY_CONTRAST")
    require(quality["p10_contrast_ratio"] <= quality["median_contrast_ratio"], "OPTICAL_QUALITY_CONTRAST")
    _number(quality["low_contrast_tile_fraction"], 0, 1, "OPTICAL_QUALITY_CONTRAST")
    if THRESHOLDS[stratum] is None:
        require(quality["status"] == "OPTICAL_CHALLENGE", "OPTICAL_QUALITY_CHALLENGE_LABEL")
    else:
        require(quality["status"] == "PASSED"
            and quality["median_contrast_ratio"] >= THRESHOLDS[stratum]["minimum_median_contrast_ratio"]
            and quality["low_contrast_tile_fraction"] <= THRESHOLDS[stratum]["maximum_low_contrast_tile_fraction"],
            "OPTICAL_QUALITY_ADMISSION")


def validate_receipts(capture, transform):
    policy, seeds = capture["optics"], capture["component_seeds"]
    source, target = capture["source_frame_size"], capture["target_frame_size"]
    receipt = capture["appearance_parameters"]
    _keys(receipt, {"schema_version", "policy", "seeds", "source_raster_size", "frame", "roles", "components",
        "linear_radiance_bound", "geometric_displacement", "visible_glyph_ink"}
        | ({'composition'} if 'composition' in policy else set()), "OPTICAL_SOURCE_APPEARANCE_SCHEMA")
    require(receipt["schema_version"] == "source_uv_page_appearance_v1"
        and _same(receipt["policy"], policy["appearance"]) and receipt["source_raster_size"] == source
        and _same(receipt["seeds"], {k: seeds[k] for k in ("droplets", "illumination", "sleeve",
            *(("print",) if 'print' in policy['appearance'] else ()))})
        and receipt["roles"] == appearance_roles(policy["appearance"])
        and receipt["frame"] == "SOURCE_PAPER_UV" and receipt["linear_radiance_bound"] == 16.
        and receipt["geometric_displacement"] == "NONE" and receipt["visible_glyph_ink"] == "NOT_COMPUTED",
        "OPTICAL_SOURCE_APPEARANCE_RECEIPT")
    components = receipt["components"]
    if 'composition' in policy:
        from .paper_material import validate_composition_receipt
        validate_composition_receipt(capture, [transform.surface.width_mm, transform.surface.height_mm])
    _keys(components, {k for k, v in policy["appearance"].items() if v is not None}, "OPTICAL_APPEARANCE_COMPONENTS")
    schemas = {"droplets": "compact_dispersed_droplets_v1", "illumination": "procedural_page_illumination_v1",
        "sleeve": "thin_sleeve_angular_lights_v1"}
    for name, component in components.items():
        selected = policy["appearance"][name]
        if name == 'liquids':
            from .liquid_episodes import validate_receipt
            validate_receipt(component,selected,source,transform.surface)
            continue
        if name == 'paper_base':
            from .paper_material import validate_base_receipt
            validate_base_receipt(component, selected, source,
                [transform.surface.width_mm, transform.surface.height_mm])
            continue
        if name == 'paper_aging':
            from .paper_aging import validate_receipt
            validate_receipt(component, selected, source,
                [transform.surface.width_mm, transform.surface.height_mm])
            continue
        if name == 'print':
            from .print_receipt import validate_print_receipt
            validate_print_receipt(component, selected, seeds['print'], source,
                [transform.surface.width_mm, transform.surface.height_mm])
            continue
        if name == "show_through":
            from .show_through import BINDING_KEYS, SCOPE
            _keys(component, {"policy", "source_binding", "source_raster_size", "paper_size_mm",
                "source_field_sha256", "settings", "scope"}, "SHOW_THROUGH_RECEIPT_SCHEMA")
            binding = capture["show_through_source_binding"]
            require(type(binding) is dict and set(binding) == BINDING_KEYS
                and _same(component["policy"], selected)
                and _same(component["source_binding"], binding)
                and component["source_raster_size"] == source
                and component["paper_size_mm"] == [float(transform.surface.width_mm),
                                                    float(transform.surface.height_mm)]
                and binding["paper_size_mm"] == component["paper_size_mm"]
                and binding["raster_size"] == source
                and type(component["source_field_sha256"]) is str
                and re.fullmatch(r"[a-f0-9]{64}", component["source_field_sha256"])
                and component["scope"] == SCOPE, "SHOW_THROUGH_RECEIPT_BINDING")
            settings = component["settings"]
            require(type(settings) is dict and settings.get("source_raster_size") == source
                and settings.get("paper_size_mm") == component["paper_size_mm"]
                and settings.get("orientation") == selected["orientation"]
                and settings.get("offset_mm") == selected["offset_mm"]
                and settings.get("strength") == selected["strength"],
                "SHOW_THROUGH_RECEIPT_SETTINGS")
            continue
        from .optical_instances import SCHEMAS
        schema=SCHEMAS.get(selected.get('policy_id'),schemas[name])
        require(type(component) is dict and _COMMON <= set(component), "OPTICAL_APPEARANCE_COMPONENT_SCHEMA")
        require(component["schema_version"] == schema and _same(component["policy"], selected)
            and type(component["seed"]) is int and component["seed"] == seeds[name]
            and component["frame"] == "SOURCE_PAPER_UV" and component["roles"] == appearance_roles({name: selected}),
            "OPTICAL_APPEARANCE_COMPONENT_BINDING")
        if selected.get('policy_id') in SCHEMAS:
            from .optical_instances import splatter,illumination,sleeve
            if name=='droplets':splatter(component,selected,source)
            elif name=='illumination':illumination(component,selected,source,transform)
            else:sleeve(component,selected,seeds[name],source,transform)
        elif name == "droplets": _droplets(component, selected, seeds[name], source)
        elif name == "illumination": _illumination(component, selected)
        else: _sleeve(component, selected, seeds[name], source, transform)
    if policy['lens'] is not None and policy['lens'].get('policy_id')=='spatial-psf-lens-v2':
        from .optical_instances import lens
        lens(capture['lens_parameters'],policy['lens'],seeds['lens'],target)
    else:_lens(capture["lens_parameters"], policy["lens"], seeds["lens"], target)
    _sensor(capture["sensor_parameters"], policy["sensor"], seeds["sensor"], target)
    _quality(capture["optical_quality"], capture["stratum"], target)
