"""Shared capture working-set bounds for clean and complete-view barriers."""


def capture_working_bytes(width, height, slots):
    from score_data_generator.degradation.capture_spec import MAX_BATCH_ROWS
    from score_data_generator.degradation.paper_spec import PAPER_PRESETS
    result = width * height * 40 + width * MAX_BATCH_ROWS * 192
    if any(slot["preset"] in PAPER_PRESETS for slot in slots):
        result = max(result, width * height * 48 + width * MAX_BATCH_ROWS * 360 + 1_000_000)
    if any(slot.get("material_policy") in {"dried_fiber_paper_v2", "deep_residual_paper_v1"} for slot in slots):
        result = max(result, width * height * 96 + width * MAX_BATCH_ROWS * 560 + 1_000_000)
    if any(slot.get("material_policy") == "deep_residual_paper_v1" for slot in slots):
        result = max(result, width * height * 160 + width * MAX_BATCH_ROWS * 560 + 1_000_000)
    if any(slot.get("profile") == "single-page-optics-v1" for slot in slots):
        from score_data_generator.optics.capture_policy import working_bytes_estimate
        # Early source-frame admission only. Curved projections can be taller;
        # build_child checks the compiled target against the remaining budget
        # before allocating image arrays, without constructing geometry twice.
        printing = any('print' in ((slot.get('optics') or {}).get('appearance') or {})
            for slot in slots if slot.get('profile') == 'single-page-optics-v1')
        aging = any('paper_aging' in ((slot.get('optics') or {}).get('appearance') or {})
            for slot in slots if slot.get('profile') == 'single-page-optics-v1')
        showing = any('show_through' in ((slot.get('optics') or {}).get('appearance') or {})
            for slot in slots if slot.get('profile') == 'single-page-optics-v1')
        material = any('composition' in (slot.get('optics') or {}) for slot in slots)
        liquids = any('liquids' in ((slot.get('optics') or {}).get('appearance') or {}) for slot in slots)
        from score_data_generator.optics.paper_material_policy import POLICY_V3, POLICY_RUNOFF
        diversity = any((slot.get('optics') or {}).get('composition',{}).get('policy_id') in (POLICY_V3,POLICY_RUNOFF)
            for slot in slots)
        runoff = any((slot.get('optics') or {}).get('composition',{}).get('policy_id') == POLICY_RUNOFF
            for slot in slots)
        result = max(result, working_bytes_estimate(width, height, width + 96, height + 96,
            print_transfer=printing, show_through=showing, paper_aging=aging,
            material_composition=material,liquid_episodes=liquids,
            material_diversity=diversity, liquid_runoff=runoff,
            local_corner=any(slot["preset"] == "local_corner_curl" for slot in slots)))
    return result


def retained_clean_bytes(renders):
    """Prepared clean pages retained while one child is evaluated."""
    return sum(page["raster_size"][0] * page["raster_size"][1] * 22
        for render in renders for page in render["pages"])
