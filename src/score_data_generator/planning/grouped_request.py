"""Core-v5 request extensions; no native work or milestone allocation here."""
from copy import deepcopy

GROUPED_FAMILIES = ("piano_vocal", "choir_satb_open", "ensemble_score_bounded")


def grouped_music(value, family, *, canonical=False):
    from score_data_generator.planning.generation_request import _object, _choices
    from score_data_generator.composition.grouped import build_grouped_intent
    vocal = family != 'ensemble_score_bounded'
    defaults = {'densities': ['medium'], 'register_profiles': ['normal'], 'concert_fifths': [0], 'meters': [[4, 4]], 'measure_counts': [4], 'page_counts': [1], 'part_counts': [{'piano_vocal': 2, 'choir_satb_open': 4, 'ensemble_score_bounded': 6}[family]], 'textures': ['independent'], 'time_controls': True, 'continuity_spans': [], 'tie_at_page_boundary': False, 'continuity_policy': 'all_selected_pages'}
    _object(value, defaults, 'grouped music')
    result = {**defaults, **deepcopy(value)}
    axes = {'densities': ('medium',), 'register_profiles': ('normal', 'low', 'high'), 'concert_fifths': range(-2, 3), 'measure_counts': range(4, 17), 'page_counts': range(1, 5), 'part_counts': (2,) if family == 'piano_vocal' else (4,) if family == 'choir_satb_open' else (6, 7, 8), 'textures': ('independent', 'homophonic', 'imitative')}
    for key, choices in axes.items():
        _choices(result[key], choices, key)
    meters = result['meters']
    if type(meters) is not list or not meters or any((type(m) is not list or len(m) != 2 or any((type(n) is not int for n in m)) or (tuple(m) not in {(4, 4), (3, 4), (6, 8)}) for m in meters)) or (len({tuple(m) for m in meters}) != len(meters)):
        raise ValueError('INVALID_GROUPED_REQUEST_METERS')
    if type(result['time_controls']) is not bool or type(result['tie_at_page_boundary']) is not bool:
        raise ValueError('INVALID_GROUPED_REQUEST_BOOLEAN')
    spans = result['continuity_spans']
    if type(spans) is not list or any((type(x) is not str for x in spans)) or len(set(spans)) != len(spans) or (not set(spans) <= {'slur', 'hairpin', 'ottava', 'pedal'}):
        raise ValueError('INVALID_GROUPED_CONTINUITY_SPANS')
    if family != 'piano_vocal' and set(spans) & {'ottava', 'pedal'}:
        raise ValueError('GROUPED_OTTAVA_PEDAL_REQUIRES_PIANO_PROFILE')
    if result['continuity_policy'] not in {'all_selected_pages', 'multi_page_only'}:
        raise ValueError('INVALID_CONTINUITY_ALLOCATION_POLICY')
    boundary = max if result['continuity_policy'] == 'multi_page_only' else min
    if boundary(result['page_counts']) == 1 and (spans or result['tie_at_page_boundary']):
        raise ValueError('DOCUMENT_CONTINUITY_REQUIRES_MULTIPLE_PAGES')
    for pages in result['page_counts']:
        for measures in result['measure_counts']:
            build_grouped_intent(family, measure_count=measures, page_count=pages, meter=tuple(meters[0]), part_count=result['part_counts'][0], texture=result['textures'][0], concert_fifths=result['concert_fifths'][0], register_profile=result['register_profiles'][0], time_controls=result['time_controls'])
    return result


def capture_v2(source, *, allow_clean_only=False, canonical_optics=False):
    from score_data_generator.planning.generation_request import _object
    from score_data_generator.planning.factory import _integer
    from score_data_generator.planning.capture_plan import CAPTURE_PRESETS
    _object(source, {"mode", "specs", "children_per_clean", "matched_ladder_parents", "profile"}
        | ({"clean_only_parents"} if allow_clean_only else set()), "capture v2")
    result = {"mode": "none", "specs": [], "children_per_clean": 0, "matched_ladder_parents": 0, **deepcopy(source)}
    if "profile" in result:
        from score_data_generator.optics.capture_policy import PROFILE, recommended_slots
        if result["profile"] != PROFILE:
            raise ValueError("UNSUPPORTED_CAPTURE_PROFILE")
        if "specs" not in source and source.get("mode", "balanced") != "none":
            result.update(specs=recommended_slots(), mode=source.get("mode", "balanced"),
                children_per_clean=source.get("children_per_clean", 1))
    if result["mode"] not in {"none", "explicit_list", "balanced"}:
        raise ValueError("UNSUPPORTED_CAPTURE_MODE")
    _integer(result["children_per_clean"], 0, 8, "capture child count")
    _integer(result["matched_ladder_parents"], 0, 1_000_000, "matched ladder count")
    if "clean_only_parents" in result:
        _integer(result["clean_only_parents"], 0, 1_000_000, "clean-only parent count")
        if result["mode"] == "none":
            raise ValueError("CLEAN_ONLY_ALLOCATION_REQUIRES_CAPTURE_COHORT")
    if result["matched_ladder_parents"] and result["mode"] != "balanced":
        raise ValueError("MATCHED_LADDER_REQUIRES_BALANCED_CAPTURE")
    if type(result["specs"]) is not list or len(result["specs"]) > 8:
        raise ValueError("INVALID_CAPTURE_SPECS")
    seen = set()
    for spec in result["specs"]:
        if "profile" in result:
            if "profile" in spec and spec["profile"] != result["profile"]:
                raise ValueError("CAPTURE_SLOT_PROFILE_MISMATCH")
            spec["profile"] = result["profile"]
        optical = type(spec) is dict and "profile" in spec
        from score_data_generator.degradation.paper_spec import PAPER_PRESETS, normalize_liquids
        paper = type(spec) is dict and spec.get("preset") in PAPER_PRESETS
        sheet = type(spec) is dict and spec.get("preset") in {"thick_book_leaf", "macro_crumple"}
        _object(spec, {"preset", "severity", "view", "capture_id"}
            | ({"profile", "optics", "sheet", "radial", "stratum"} if optical else set())
            | ({"liquids", "ink_attenuation", "material_policy"} if paper else set())
            | ({"sheet", "material"} if sheet else set()), "capture spec")
        name = spec.get("preset")
        identity = spec.get("capture_id", name)
        import re
        if (type(name) is not str or type(identity) is not str
                or re.fullmatch(r"[a-z][a-z0-9_-]{0,79}", identity) is None or identity in seen):
            raise ValueError("DUPLICATE_OR_INVALID_CAPTURE_PRESET")
        from score_data_generator.filesystem.safety import PathSafetyError, safe_parts
        try:
            safe_parts(identity, "capture slot")
        except PathSafetyError as exc:
            raise ValueError("INVALID_CAPTURE_SLOT_PATH") from exc
        seen.add(identity)
        if optical:
            from score_data_generator.optics.capture_policy import normalize_slot
            optics = spec.get("optics")
            if type(optics) is dict and type(optics.get("composition")) is dict:
                from score_data_generator.optics.paper_material_policy import (
                    supports_show_through_material, validate_show_through_raw_optics)
                if supports_show_through_material(optics) and not canonical_optics:
                    validate_show_through_raw_optics(optics)
            normalized = normalize_slot(spec)
            spec.clear()
            spec.update(normalized)
        elif sheet:
            from score_data_generator.geometry.sheet_policy import normalize_sheet_policy
            from score_data_generator.materials.policy import normalize_sheet_material
            if spec.get("view", "raw_camera") != "raw_camera":
                raise ValueError("SHEET_CAPTURE_RAW_CAMERA_REQUIRED")
            spec["sheet"] = normalize_sheet_policy(name, spec.get("sheet"), spec.get("severity"))
            spec["material"] = normalize_sheet_material(spec.get("material"))
            spec.setdefault("view", "raw_camera")
        elif paper:
            normalizer = normalize_liquids
            deep = spec.get("material_policy") == "deep_residual_paper_v1"
            if "material_policy" in spec:
                from score_data_generator.degradation.paper_material_spec import MATERIAL_POLICY, normalize_material_liquids
                if spec["material_policy"] not in {MATERIAL_POLICY, "deep_residual_paper_v1"}:
                    raise ValueError("UNSUPPORTED_PAPER_MATERIAL_POLICY")
                normalizer = normalize_material_liquids
            levels = {"strong", "dramatic"} if deep else {"low", "medium", "challenge"}
            if (spec.get("severity") not in levels or deep and name != "crumpled_flattened"
                    or spec.get("view", "raw_camera") not in {"raw_camera", "rectified_residual"}):
                raise ValueError("INVALID_PAPER_CAPTURE_SELECTION")
            spec.setdefault("view", "raw_camera" if name == "crumpled_flattened" else "rectified_residual")
            if "liquids" in spec:
                spec["liquids"] = list(normalizer(spec["liquids"]))
            if "ink_attenuation" in spec:
                import math
                v = spec["ink_attenuation"]
                if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= .6:
                    raise ValueError("PAPER_CAPTURE_INK_ATTENUATION_BOUND")
        elif name in {"book_curl_strong", "multi_crease_strong"}:
            if spec.get("severity") not in {"strong", "challenge"} or spec.get("view", "raw_camera") not in {"raw_camera", "rectified_residual"}:
                raise ValueError("INVALID_STRONG_CAPTURE_SELECTION")
            spec.setdefault("view", "raw_camera")
        elif name in CAPTURE_PRESETS:
            if spec.get("severity") not in {"low", "medium", "challenge"} or "view" in spec:
                raise ValueError("INVALID_LEGACY_CAPTURE_SELECTION")
        else:
            raise ValueError("UNSUPPORTED_CAPTURE_PRESET")
    count = result["children_per_clean"]
    if result["mode"] == "none":
        if count or result["specs"]:
            raise ValueError("CLEAN_ONLY_HAS_ZERO_CAPTURE_CHILDREN")
    elif not 1 <= count <= len(seen) or result["mode"] == "explicit_list" and count != len(seen):
        raise ValueError("CAPTURE_CHILD_ALLOCATION_MISMATCH")
    return result
