"""Independent portable binding of single-page geometry and optical receipts.

Only pure shared policy/geometry owners load for metadata. RGB producers and
native renderers are never called to manufacture expected output arrays.
"""
import math

from score_data_generator.optics.capture_policy import ALGORITHM, PROFILE, CORNER_PRESET, component_seeds, normalize_slot
from score_data_generator.optics.policy import normalize_optics, appearance_roles, lens_roles, sensor_roles, logical_sensor_size
from .contract import canonical_digest, require
from .sheet_capture import SHEET_SAMPLING_POLICY
from score_data_generator.geometry.page_map import RADIAL_MAP_KIND, sampling_policy, page_map_from_mapping

_CAPTURE_FIELDS = {"schema_version", "algorithm_id", "profile", "preset", "severity", "seed", "stratum", "sheet",
    "optics", "component_seeds", "family", "width", "height", "transform", "observed_effects", "source_frame_size",
    "target_frame_size", "sampling_policy", "sampling_context_key", "appearance_support", "appearance_parameters",
    "lens_parameters", "sensor_parameters", "optical_quality", "pipeline_order", "radiance_role", "sampling_valid_mask",
    "valid_pixel_count", "clipped_pixel_count", "actual_occlusion", "semantic_graph", "exact_visible_glyph_ink",
    "visible_staff_ink_status", "rendered_staff_contribution", "physical_scope", "supervision_disposition"}
_LINEAGE_FIELDS = {"clean_parent_id", "composition_id", "split_family", "split", "font_id", "page_no",
    "paired_font_nuisance_seed", "resource_binding", "clean_image_sha256", "view_id",
    "show_through_source_binding"}


def optical_roles(policy):
    return {**appearance_roles(policy["appearance"]), **lens_roles(policy["lens"]),
        **sensor_roles(policy["sensor"]), "leaf_coverage": "projected_leaf_subpixel_coverage_not_visible_ink"}


def validate_optical_request(capture, slot):
    normalized = normalize_slot(slot)
    require(capture.get("algorithm_id") == ALGORITHM and capture.get("profile") == PROFILE
        and capture.get("optics") == normalized["optics"] and capture.get("sheet") == normalized.get("sheet"),
        "OPTICAL_CAPTURE_REQUEST_BINDING")
    require(capture.get("stratum") == normalized["stratum"], "OPTICAL_CAPTURE_STRATUM_BINDING")
    require(canonical_digest(capture.get("radial")) == canonical_digest(normalized.get("radial")),
        "OPTICAL_RADIAL_REQUEST_BINDING")


def validate_optical_capture(capture, staff, *, return_transform=False, _session=None, _source_binding=None):
    feature_fields={'small_feature_anchor_plan','small_feature_quality'} if (
        type(capture) is dict and type(capture.get('optics')) is dict
        and capture['optics'].get('policy_id')=='single-page-optics-v2') else set()
    require(type(capture) is dict and _CAPTURE_FIELDS <= set(capture)
        and feature_fields<=set(capture)
        and not set(capture) - (_CAPTURE_FIELDS | _LINEAGE_FIELDS | feature_fields | {"radial"}), "OPTICAL_CAPTURE_SCHEMA")
    require(capture.get("algorithm_id") == capture.get("schema_version") == ALGORITHM
        and capture.get("profile") == PROFILE, "OPTICAL_CAPTURE_VERSION")
    policy = normalize_optics(capture["optics"])
    require(canonical_digest(policy) == canonical_digest(capture["optics"]), "OPTICAL_CAPTURE_NORMALIZED_POLICY")
    if capture["preset"] == CORNER_PRESET:
        selected = normalize_slot({key: capture[key] for key in
            ("profile", "preset", "severity", "sheet", "optics", "stratum")})
        require(selected["sheet"] == capture["sheet"] and selected["optics"] == policy
            and "radial" not in capture, "LOCAL_CORNER_READER_SCOPE")
    show_through = policy["appearance"].get("show_through") is not None
    require(("show_through_source_binding" in capture) == show_through,
        "OPTICAL_SHOW_THROUGH_BINDING_PRESENCE")
    printing = 'print' in policy['appearance']
    aging = policy['appearance'].get('paper_aging') is not None
    material = 'composition' in policy
    from score_data_generator.optics.paper_material_policy import (POLICY_SHOW_THROUGH_CORNER,
        supports_surface_material)
    corner_material = policy.get('composition', {}).get('policy_id') == POLICY_SHOW_THROUGH_CORNER
    if corner_material:
        require(capture['preset'] in ('flat_page', CORNER_PRESET)
            and 'radial' not in capture
            and (capture['preset'] == CORNER_PRESET or capture['sheet'] is None),
            'PAPER_MATERIAL_SHOW_THROUGH_CORNER_GEOMETRY_SCOPE')
    elif supports_surface_material(policy):
        require('radial' not in capture,'PAPER_MATERIAL_V2_GEOMETRY_SCOPE')
    elif aging or material:
        require(capture['preset'] == 'flat_page' and capture['sheet'] is None and 'radial' not in capture,
            'PAPER_AGING_FLAT_PAGE_SCOPE')
    seeds = component_seeds(capture["seed"], print_transfer=printing)
    require(canonical_digest(seeds) == canonical_digest(capture["component_seeds"]), "OPTICAL_CAPTURE_COMPONENT_SEEDS")
    from .optical_geometry import validated_geometry
    transform, map_digest, selected_sampling, context_key = validated_geometry(capture,
        session=_session, source_binding=_source_binding)
    if corner_material:
        require([transform.surface.width_mm, transform.surface.height_mm] == [210., 297.],
            'PAPER_MATERIAL_SHOW_THROUGH_CORNER_A4_SCOPE')
    if "radial" in capture:
        from score_data_generator.geometry.radial_policy import normalize_radial
        require(canonical_digest(capture["radial"]) == canonical_digest(normalize_radial(capture["radial"])),
            "OPTICAL_RADIAL_NORMALIZED_POLICY")
    source_size = [transform.source_width, transform.source_height]
    target_size = [transform.width, transform.height]
    require(source_size == capture["source_frame_size"] and target_size == capture["target_frame_size"]
        and staff["frames"]["raster_size"] == source_size
        and staff["coordinate_space"] == "DEGRADED_RASTER_PIXEL"
        and canonical_digest(staff["clean_to_degraded_frame"]) == map_digest,
        "OPTICAL_CAPTURE_FRAMES")
    require(capture["appearance_support"] == optical_roles(policy), "OPTICAL_CAPTURE_ROLE_MEANINGS")
    require(capture["sampling_policy"] == selected_sampling
        and capture["sampling_context_key"] == context_key,
        "OPTICAL_CAPTURE_SAMPLING_BINDING")
    expected_order = ["linear_source", *(["source_print_transfer"] if printing else []),
        *(["source_paper_edge_aging"] if aging else []),
        *(["source_show_through"] if show_through else []), "paper_uv_appearance", "shared_geometry_sampling",
        "sensor_frame_lens", "logical_sensor_integration_noise_encoding", "final_png"]
    if material:
        from score_data_generator.optics.paper_material_policy import pipeline_order
        expected_order = pipeline_order(policy['appearance'])
    require(capture['pipeline_order'] == expected_order
        and capture["radiance_role"] == "bounded_linear_radiance_float32_0_16_until_sensor", "OPTICAL_CAPTURE_PIPELINE")
    require(capture["actual_occlusion"] == "NONE_GLOBALLY_INJECTIVE_SINGLE_LEAF"
        and capture["semantic_graph"] == "UNCHANGED_AMODAL_SOURCE"
        and capture["physical_scope"] == "procedural_optics_thin_layer_approximation_not_calibrated_camera"
        and capture["supervision_disposition"] == "AMODAL_WITH_OPTICAL_DIAGNOSTICS"
        and all(capture[k] == "NOT_COMPUTED" for k in ("exact_visible_glyph_ink", "visible_staff_ink_status", "rendered_staff_contribution")),
        "OPTICAL_CAPTURE_AMODAL_SCOPE")
    require(capture["sampling_valid_mask"] == "inverse_source_sampling_defined_at_pixel_center_not_ink_not_occlusion",
        "OPTICAL_CAPTURE_SAMPLING_VALIDITY_SCOPE")
    require(all(type(capture[k]) is int and 0 <= capture[k] <= transform.width * transform.height
        for k in ("valid_pixel_count", "clipped_pixel_count"))
        and capture["valid_pixel_count"] + capture["clipped_pixel_count"] == transform.width * transform.height,
        "OPTICAL_CAPTURE_DOMAIN_COUNTS")
    # Every source vertex fits; the complete certified triangle interiors then
    # fit the convex frame too. Darkness, glare and blur never shrink this domain.
    contained = (0 <= transform.projected_bounds[0] <= transform.projected_bounds[2] <= transform.width
        and 0 <= transform.projected_bounds[1] <= transform.projected_bounds[3] <= transform.height) if transform.kind == RADIAL_MAP_KIND else all(
        0 <= x <= transform.width and 0 <= y <= transform.height for x, y in transform.projected_vertices)
    require(contained,
        "OPTICAL_CAPTURE_WHOLE_PAGE_CONTAINMENT")
    for note in staff.get("notehead_staff_alignment", []):
        require(math.dist(transform.forward(*note["clean_center_px"]), note["center_px"]) <= 1e-6,
            "OPTICAL_CAPTURE_NOTE_FORWARD")
    effects = [capture["preset"], *(k for k, v in policy["appearance"].items() if v and v.get("strength",1)),
        *(k for k in ("lens", "sensor") if policy[k] and policy[k]["strength"]),
        *(['background'] if 'background' in policy else [])]
    require(capture["family"] == capture["observed_effects"] == effects, "OPTICAL_CAPTURE_EFFECT_MEMBERSHIP")
    from .optical_receipts import validate_receipts
    validate_receipts(capture, transform)
    if feature_fields:
        from score_data_generator.optics.feature_quality import validate_small_feature_receipt
        validate_small_feature_receipt(capture['small_feature_quality'],capture['small_feature_anchor_plan'],
            transform,stratum=capture['stratum'], quality_policy=policy.get('feature_quality'), sensor=policy['sensor'])
        require(capture['small_feature_quality']['status']!='REJECTED','OPTICAL_SMALL_FEATURE_ADMISSION')
    if return_transform:
        return transform
    return {"status": "INDEPENDENTLY_VALIDATED", "whole_page_contained": True,
        "source_owned_note_centers": len(staff.get("notehead_staff_alignment", [])),
        "logical_sensor_size": logical_sensor_size(target_size, policy["sensor"]),
        "exact_visible_glyph_ink": "NOT_COMPUTED"}


def validate_optical_arrays(capture, arrays, valid, *, _transform=None):
    import numpy as np
    from .sheet_capture import _center_domain
    w, h = capture["target_frame_size"]
    require(set(arrays) == set(optical_roles(capture["optics"]))
        and valid.shape == (h, w) and valid.dtype == np.bool_, "OPTICAL_ARRAY_ROLES")
    require(all(array.shape == (h, w) and array.dtype == np.uint8 for array in arrays.values()), "OPTICAL_ARRAY_FRAME")
    if capture["transform"].get("kind") == RADIAL_MAP_KIND:
        from score_data_generator.geometry.page_map import center_domain
        transform = _transform if _transform is not None else page_map_from_mapping(capture["transform"])
        require(canonical_digest(transform.as_mapping()) == canonical_digest(capture["transform"]), "OPTICAL_ARRAY_MAP_BINDING")
        expected = center_domain(transform)
    else:
        expected = _center_domain(capture["transform"]["valid_domain_boundary_px"], w, h)
    count = int(expected.sum())
    require(np.array_equal(valid, expected) and capture["valid_pixel_count"] == count
        and capture["clipped_pixel_count"] == w * h - count, "OPTICAL_ARRAY_CENTER_DOMAIN")
    coverage = arrays["leaf_coverage"]
    require(np.any(coverage), "OPTICAL_LEAF_COVERAGE_REQUIRED")
    for name in appearance_roles(capture["optics"]["appearance"]):
        require(not np.any(arrays[name] > coverage), "OPTICAL_SOURCE_PREMULTIPLIED_SUPPORT")
    printing = capture['optics']['appearance'].get('print')
    if printing is not None:
        from score_data_generator.optics.print_policy import loss_gain_bounds
        receipt = capture['appearance_parameters']['components']['print']
        for name, limit in zip(('lost', 'added'), loss_gain_bounds(printing)):
            value = arrays['print_' + name + '_ink']
            maximum = receipt['observed_' + name + '_ink_max']
            _quantized_bounds(value, coverage, 0, min(limit + 2e-7, maximum), 'PRINT_ARRAY_CHANGE_BOUND')
            if not limit or not maximum:
                require(not np.any(value), 'PRINT_ARRAY_ZERO')
    backside = capture["optics"]["appearance"].get("show_through")
    base = capture['optics']['appearance'].get('paper_base')
    if base is not None:
        from score_data_generator.optics.paper_material_policy import BASE_ROLES
        for name in BASE_ROLES:
            _quantized_bounds(arrays[name], coverage, 0, base['strength'], 'PAPER_BASE_ARRAY_BOUND')
            if base['strength'] == 0:
                require(not np.any(arrays[name]), 'PAPER_BASE_ARRAY_ZERO')
    aging = capture['optics']['appearance'].get('paper_aging')
    if aging is not None:
        from score_data_generator.optics.paper_aging_policy import ROLES
        for name in ROLES:
            _quantized_bounds(arrays[name], coverage, 0, aging['strength'], 'PAPER_AGING_ARRAY_BOUND')
            if aging['strength'] == 0 or not any(aging['edge_strengths'].values()):
                require(not np.any(arrays[name]), 'PAPER_AGING_ARRAY_ZERO')
    if backside is not None:
        field = arrays["show_through_attenuation"]
        _quantized_bounds(field, coverage, 0, backside["strength"], "SHOW_THROUGH_ARRAY_BOUND")
        if backside["strength"] == 0:
            require(not np.any(field), "SHOW_THROUGH_ARRAY_ZERO")
    droplet = capture["optics"]["appearance"]["droplets"]
    if droplet is not None:
        union = arrays["droplet_union_support"]
        require(not np.any(arrays["droplet_moisture"] > union)
            and not np.any(arrays["droplet_drying_rim"] > union), "OPTICAL_DROPLET_AXIS_BOUNDS")
        drops=droplet['drops'] if droplet.get('policy_id') in ('mixed-compact-splatter-v2', 'area-sampled-compact-splatter-v1') else [droplet]
        if not any(d['moisture'] for d in drops): require(not np.any(arrays["droplet_moisture"]), "OPTICAL_DRY_DROPLETS")
        if not any(d['drying_fraction'] for d in drops): require(not np.any(arrays["droplet_drying_rim"]), "OPTICAL_NO_DRYING_RIM")
        if not any(d['concentration'] for d in drops): require(not np.any(arrays["droplet_pigment_opacity"]), "OPTICAL_NO_DROPLET_PIGMENT")
        if not droplet["strength"]:
            require(all(not np.any(arrays[name]) for name in appearance_roles({"droplets": droplet})), "OPTICAL_ZERO_DROPLETS")
        _quantized_bounds(union, coverage, 0, droplet["strength"], "OPTICAL_DROPLET_STRENGTH")
    illumination = capture["optics"]["appearance"]["illumination"]
    if illumination is not None:
        strength = illumination["strength"]
        if illumination.get('policy_id') in ('procedural-shadow-instances-v2', 'metric-shadow-instances-v1'):
            minimum=math.prod(1-s['strength'] for s in illumination['shadows'])
            direct=sum(l['weight'] for l in illumination['lights'])
        else:minimum=1-illumination['shadow_strength'];direct=illumination['direct']
        _quantized_bounds(arrays["illumination_direct_visibility"], coverage,
            minimum if strength else 1, 1, "OPTICAL_ILLUMINATION_VISIBILITY")
        lower = 1 - strength + strength * illumination["ambient"]
        upper = lower + strength * direct
        _quantized_bounds(arrays["illumination_gain_over_two"], coverage, lower / 2, upper / 2,
            "OPTICAL_ILLUMINATION_GAIN")
    sleeve = capture["optics"]["appearance"]["sleeve"]
    if sleeve is not None:
        strength = sleeve["strength"]
        f0 = ((sleeve["ior"] - 1) / (sleeve["ior"] + 1)) ** 2
        lower = 1 - strength
        upper = lower + strength * sleeve["transmission"] * (1 - 2 * f0 / (1 + f0))
        if sleeve["ior"] == 1: lower = upper
        _quantized_bounds(arrays["sleeve_transmittance"], coverage, lower, upper, "OPTICAL_SLEEVE_TRANSMITTANCE")
        maximum = strength * max(sum(light["radiance"] * light["color_rgb"][i]
            for light in sleeve["lights"]) for i in range(3)) / 12 if sleeve["ior"] != 1 else 0
        _quantized_bounds(arrays["sleeve_reflection_contribution_over_twelve"], coverage, 0, maximum,
            "OPTICAL_SLEEVE_REFLECTION_BOUND")
        if maximum == 0:
            require(not np.any(arrays["sleeve_reflection_contribution_over_twelve"]), "OPTICAL_ZERO_REFLECTION")
    lens = capture["optics"]["lens"]
    if lens is not None and not lens["strength"]:
        require(not np.any(arrays["lens_blur_support"]) and not np.any(arrays["lens_veil_contribution_over_four"])
            and np.all(arrays["lens_transmittance"] == 255), "OPTICAL_ZERO_LENS")
    if lens is not None:
        support = arrays["lens_blur_support"].astype(np.float64)
        require(np.all(support <= lens["strength"] * 255 + 1), "OPTICAL_LENS_STRENGTH")
        transmission = arrays["lens_transmittance"].astype(np.float64)
        if lens.get('policy_id')=='spatial-psf-lens-v2':
            require(np.all(np.abs((255-transmission)-support*lens['veil'])<=1.000001),
                'OPTICAL_SPATIAL_LENS_SUPPORT_VEIL_RELATION')
        require(np.all(transmission >= (1 - lens["strength"] * lens["veil"]) * 255 - 1)
            and np.all(np.abs(arrays["lens_veil_contribution_over_four"].astype(np.float64)
                - (255 - transmission) * lens["veil_radiance"] / 4) <= 1.5), "OPTICAL_LENS_VEIL_RELATION")
    sensor = capture["optics"]["sensor"]
    if sensor is not None:
        lw, lh = logical_sensor_size([w, h], sensor)
        require(np.all(arrays["sensor_effective_sampling"] == round(min(lw / w, lh / h) * 255)),
            "OPTICAL_ACTUAL_LOGICAL_SENSOR_RATIO")
    saturation = capture["sensor_parameters"]
    if saturation["logical_saturated_pixels"] == 0:
        require(not np.any(arrays["sensor_saturation"]), "OPTICAL_ZERO_SENSOR_SATURATION")
    elif saturation["logical_saturated_pixels"] == math.prod(saturation["logical_sensor_size"]):
        require(np.all(arrays["sensor_saturation"] == 255), "OPTICAL_FULL_SENSOR_SATURATION")


def _quantized_bounds(value, coverage, lower, upper, code):
    """One-level slack for separately rounded uint8 premultiplied fields."""
    import numpy as np
    value, coverage = value.astype(np.float64), coverage.astype(np.float64)
    require(np.all(value >= coverage * lower - 1) and np.all(value <= coverage * upper + 1), code)
