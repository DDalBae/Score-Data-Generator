"""Versioned persisted joint coverage over source-bound metadata, without I/O."""
from collections import defaultdict
from statistics import median


def _requested_joints(parent):
    """Declared opportunities are requests, never evidence of actual overlap."""
    intent = parent.get('intent', {})
    targets = set(intent.get('targets', ()))
    keys = set()
    if intent.get('schema_version') == 'sdg_musical_intent' and 'notation' in intent:
        keys.update(intent['notation'].get('joints', ()))
    elif {'tremolo_pair:measured', 'cross_staff:beam', 'relation:slur'} <= targets:
        keys.update(('cross_staff_paired_tremolo_other_voice_slur', 'cross_staff_beam_paired_tremolo_other_voice_slur'))
    if parent['family'] == 'ensemble_score_bounded':
        declaration = intent.get('instrumentation')
        if declaration is None or (any((p['staff_type'] == 'unpitched' for p in declaration['parts'])) and any((p['chromatic_transposition'] or p['octave_transposition'] for p in declaration['parts']))):
            keys.add('grouped_transposing_pitched_unpitched')
    for slot in parent.get('capture_specs', ()):
        if slot['preset'] not in {'book_curl_strong', 'multi_crease_strong'}:
            continue
        features = set()
        if intent.get('register_profile') in {'low', 'high'}:
            features.add('lower_ledger' if intent['register_profile'] == 'low' else 'upper_ledger')
        for register in intent.get('registers', ()):
            if register.get('ledger_direction') in {'lower', 'upper'}:
                features.add(register['ledger_direction'] + '_ledger')
        if parent['family'] in {'percussion_single_line', 'ensemble_score_bounded'}:
            declaration = intent.get('instrumentation')
            if declaration is None or any((p['line_count'] == 1 for p in declaration['parts'])):
                features.add('single_line_staff')
        keys.update((f"strong_{slot['preset']}__{feature}" for feature in features))
    return keys


def broad_score_coverage(plan, outcomes):
    from .joint_observations import JOINT_KEYS, joint_observations
    # Verify/resume compare persisted coverage exactly. R7's Core-v5 wire
    # predates request-aware joints; only Core-v6 carries those additions.
    is_core_v6 = plan.content["schema_version"] == "sdg_factory_plan"
    cells, strengths = defaultdict(set), defaultdict(list)
    actual_joints = {key: set() for key in JOINT_KEYS}
    requested_joints = {key: [] for key in JOINT_KEYS}
    joint_evidence = {}
    feature_parents = defaultdict(set)
    repairs = {r["source_parent"]["score_id"]: r for r in plan.content.get("repair_sources", ())}
    statuses, limits = {}, []
    for parent in plan.parents:
        identity = parent["score_id"]
        outcome = outcomes.get(identity)
        status = "PLANNED" if outcome is None else "ACCEPTED_OBSERVED" if outcome["status"] == "PASSED" else "REQUESTED_REJECTED" if outcome["status"] == "REJECTED" else outcome["status"]
        statuses[identity] = {"status": status, "family": parent["family"],
            "stage_scope": "source_prepublication", "reason_code": outcome.get("reason_code") if outcome else None,
            "same_music_repair": identity in repairs}
        if is_core_v6:
            for key in _requested_joints(parent):
                requested_joints[key].append({"parent_id": identity, "status": status,
                    "stage": "parent_prepublication", "reason_code": outcome.get("reason_code") if outcome else None})
        if status != "ACCEPTED_OBSERVED":
            continue
        metadata = outcome["metadata"]
        observed = joint_observations(metadata)
        joint_evidence[identity] = observed
        for key, witnesses in observed["cells"].items():
            if witnesses:
                actual_joints[key].add(identity)
        music = metadata["music"]
        features = set(metadata["breadth"]["accepted_feature_keys"])
        for feature in features:
            feature_parents[feature].add(identity)
        shape = f'{music["family"]}|parts={music["part_count"]}|voices={music["voice_count"]}|{metadata["split"]}'
        for render in metadata["renders"]:
            cells[shape + "|font=" + render["font_id"]].add(identity)
        for child in metadata["children"]:
            key = shape + "|font=" + child["font_id"] + "|" + child["preset"] + "|" + child.get("severity", "legacy")
            cells[key].add(identity)
            geometry = child.get("strong_geometry_quality")
            if geometry is None:
                continue
            row = {"parent_id": identity, "family": music["family"], "child_id": child["child_id"],
                "font_id": child["font_id"], "page_no": child["page_no"], "severity": child["severity"],
                "view": child["view"], "max_staff_bow_staff_spaces": geometry["max_staff_bow_staff_spaces"],
                "target_status": geometry["target_status"], "clipped_staff_surfaces": geometry["clipped_staff_surface_count"],
                "observed_local_scale_min_max": geometry["observed_local_scale_min_max"],
                "observed_anisotropy_max": geometry["observed_anisotropy_max"]}
            strengths[child["preset"]].append(row)
            if row["target_status"] != "WITHIN_ENGINEERING_TARGET":
                limits.append({"child_id": child["child_id"], "reason": "ACTUAL_STAFF_SPAN_OUTSIDE_DECLARED_STRENGTH_TARGET",
                    "measured_staff_spaces": row["max_staff_bow_staff_spaces"], "stage_scope": "capture"})
    models = {}
    for model, rows in sorted(strengths.items()):
        values = [r["max_staff_bow_staff_spaces"] for r in rows]
        qualified = [r for r in rows if r["target_status"] == "WITHIN_ENGINEERING_TARGET"]
        models[model] = {"status": "WITH_TARGET_DEBT" if len(qualified) != len(rows) else "ACCEPTED_OBSERVED",
            "independent_music_parents": len({r["parent_id"] for r in rows}),
            "families": sorted({r["family"] for r in rows}), "images": len(rows),
            "within_engineering_target_images": len(qualified),
            "within_engineering_target_independent_parents": len({r["parent_id"] for r in qualified}),
            "within_engineering_target_families": sorted({r["family"] for r in qualified}),
            "actual_bow_min_median_max_staff_spaces": [min(values), median(values), max(values)],
            "observations": rows}
    result = {"schema_version": "omr_broad_score_joint_coverage_v5",
        "status": "OBSERVED_WITH_LIMITS" if limits else "OBSERVED" if cells else "NOT_OBSERVED",
        "parent_unit": "distinct_source_music_parent_not_fonts_pages_or_capture_children",
        "joint_parent_counts": {k: len(v) for k, v in sorted(cells.items())},
        "joint_parent_ids": {k: sorted(v) for k, v in sorted(cells.items())},
        "feature_parent_counts": {k: len(v) for k, v in sorted(feature_parents.items())},
        "feature_parent_ids": {k: sorted(v) for k, v in sorted(feature_parents.items())},
        "actual_joint_parent_counts": {k: len(v) for k, v in actual_joints.items()},
        "actual_joint_parent_ids": {k: sorted(v) for k, v in actual_joints.items()},
        "actual_joint_statuses": {k: "ACCEPTED_OBSERVED" if v else "REQUESTED_REJECTED"
            if is_core_v6 and any(r["status"] == "REQUESTED_REJECTED" for r in requested_joints[k]) else "SUPPORTED_UNOBSERVED"
            for k, v in actual_joints.items()},
        "actual_joint_evidence": joint_evidence,
        "strong_models": models, "strength_target_debt": limits, "parent_statuses": statuses,
        "repairs": {identity: {"original_status": r["source_outcome"]["status"],
            "original_reason": r["source_outcome"]["reason_code"], "new_status": statuses[identity]["status"],
            "source_plan_id": r["source_plan_id"], "new_independent_composition": False} for identity, r in repairs.items()},
        "not_computed_targets": ["visible_staff_ink", "rendered_staff_contribution", "OCR", "recognition_prediction"],
        "training_admitted": False}
    if is_core_v6:
        from .musical_coverage import musical_score_coverage
        result["joint_request_outcomes"] = requested_joints
        result["musical"] = musical_score_coverage(plan, outcomes)
    return result
