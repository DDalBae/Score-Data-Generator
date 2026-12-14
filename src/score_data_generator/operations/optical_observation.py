"""Observe already validated optical arrays without producing their answers."""


def observe_optical_sample(sample):
    import math
    from statistics import median
    import numpy as np
    capture = sample.get("transform")
    if not capture or capture.get("algorithm_id") != "single_page_optical_capture_v1":
        return None
    arrays = sample["paper_appearance"]
    staff = sample["amodal_staff_coverage"] > 0
    valid = sample["sampling_valid_mask"]
    supports = {}
    for effect, role, threshold, below in (
        ("print_loss", "print_lost_ink", 1, False),
        ("print_gain", "print_added_ink", 1, False),
        ("paper_aging", "paper_aging_amount", 1, False),
        ("paper_base", "paper_base_blue_loss", 1, False),
        ("droplets", "droplet_union_support", 1, False),
        ("liquids", "liquid_union_support", 1, False),
        ("shadow", "illumination_direct_visibility", 250, True),
        ("sleeve", "sleeve_reflection_contribution_over_twelve", 1, False),
        ("lens", "lens_blur_support", 64, False),
        ("low_resolution", "sensor_effective_sampling", 250, True)):
        if role not in arrays:
            continue
        domain = valid & (arrays["leaf_coverage"] == 255) if effect == "shadow" else valid
        support = (arrays[role] < threshold if below else arrays[role] > threshold) & domain
        supports[effect] = {"role": role, "threshold_u8": threshold,
            "comparison": "<" if below else ">", "support_pixels": int(support.sum()),
            "staff_band_intersection_pixels": int((support & staff).sum()),
            "domain": "fully_covered_valid_page" if effect == "shadow" else "valid_page",
            "domain_pixels": int(domain.sum()),
            "domain_fraction": float(support.sum() / max(1, domain.sum()))}
    lw, lh = capture["sensor_parameters"]["logical_sensor_size"]
    tw, th = capture["target_frame_size"]
    sx, sy = lw / tw, lh / th
    frames = [frame for surface in sample.get("staff_truth", {}).get("surfaces", ())
        for frame in surface.get("metric_frames_px", ())]
    stored = [frame["normal_projected_spacing_px"] for frame in frames]
    logical = [frame["normal_projected_spacing_px"] * sx * sy /
        math.hypot(frame["tangent_unit"][0] * sx, frame["tangent_unit"][1] * sy) for frame in frames]
    spacing = {"status": "MEASURED_FROM_STORED_STAFF_METRIC_FRAMES" if frames else "NOT_COMPUTED",
        "stored_px_min_median_max": [min(stored), median(stored), max(stored)] if stored else None,
        "logical_sensor_px_min_median_max": [min(logical), median(logical), max(logical)] if logical else None,
        "scope": "normal_projected_actual_or_native_declared_staff_unit_not_recognition_resolution"}
    extra={}
    if capture.get('optics',{}).get('policy_id')=='single-page-optics-v2':
        features=sample['small_features']
        if features['actual_pixel_replay']!='PASSED':raise ValueError('OPTICAL_OBSERVATION_REQUIRES_FEATURE_PIXEL_REPLAY')
        extra={'optics_policy':capture['optics']['policy_id'],
            'small_feature_quality':{key:features['quality'][key] for key in (
                'policy','status','qualified_anchors','unknown_anchors','families','work_bound')},
            'component_policies':{name:policy.get('policy_id','historical_v1') for name,policy in (
                *capture['optics']['appearance'].items(),('lens',capture['optics']['lens']),
                ('sensor',capture['optics']['sensor'])) if policy is not None},
            'source_bound_small_feature_pixel_replay':'PASSED'}
        if 'sensor_grid' in features['quality']:
            extra['small_feature_quality']['sensor_grid'] = features['quality']['sensor_grid']
            extra['small_feature_quality']['legacy_status'] = features['quality']['legacy_status']
        from .print_comparison import observe_print_sample
        extra['print_observation'] = observe_print_sample(sample)
        if 'paper_aging' in sample:
            if sample['paper_aging']['final_rgb_status'] != 'FINAL_RGB_PROXY_REPLAYED':
                raise ValueError('OPTICAL_OBSERVATION_REQUIRES_PAPER_AGING_PIXEL_REPLAY')
            extra['paper_aging'] = sample['paper_aging']
        if 'paper_material' in sample:
            if sample['paper_material']['final_rgb_status'] != 'FINAL_RGB_PROXY_REPLAYED':
                raise ValueError('OPTICAL_OBSERVATION_REQUIRES_PAPER_MATERIAL_PIXEL_REPLAY')
            extra['paper_material'] = sample['paper_material']
            extra['composition_policy'] = capture['optics']['composition']['policy_id']
            extra['background_policy'] = capture['optics'].get('background')
    return {"sample_id": sample["sample_id"], "parent_id": sample["parent_id"],
        "clean_parent_id": sample["clean_parent_id"], "preset": capture["preset"],
        "severity": capture["severity"], "stratum": capture["stratum"],
        "quality": capture["optical_quality"], "supports": supports,
        "array_roles": sorted(arrays), "source_frame_size": capture["source_frame_size"],
        "target_frame_size": capture["target_frame_size"],
        "logical_sensor_size": capture["sensor_parameters"]["logical_sensor_size"],
        "effective_staff_sampling": spacing, **extra,
        "geometry_scope": capture["actual_occlusion"],
        "scope": "decoded_diagnostics_intersect_amodal_staff_band_not_visible_glyph_or_recognition_accuracy"}


def summarize_optical_samples(rows):
    if not rows:
        return {}
    effects = sorted({name for row in rows for name in row["supports"]})
    return {"single_page_optical_observations": {"samples": len(rows),
        "source_parents": len({row["parent_id"] for row in rows}),
        "actual_arrays": sum(len(row["array_roles"]) for row in rows),
        "effect_music_band_source_ids": {effect: sorted({row["parent_id"] for row in rows
            if row["supports"].get(effect, {}).get("staff_band_intersection_pixels", 0) > 0}) for effect in effects},
        "samples_observed": rows, "complete_original_graphs_and_decoded_arrays_equal": True,
        "scene_reconstruction_calls": 0, "visible_glyph_ink": "NOT_COMPUTED"}}
