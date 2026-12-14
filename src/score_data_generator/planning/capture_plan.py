"""Current capture counts, slot identities and stable seeds shared by plans and readers."""

from score_data_generator.contracts.component_seeds import ComponentSeedTree

CAPTURE_PRESETS = ("perspective", "local_smudge", "local_shadow", "paper_wrinkle", "varied_scan",
                   "perspective_smudge", "paper_wrinkle_shadow", "perspective_shadow_smudge")


def projected_counts(parents):
    clean = sum(p["page_count"] * len(p["fonts"]) for p in parents)
    children = sum(p["page_count"] * len(p["fonts"]) * len(p["capture_specs"]) for p in parents)
    appearance = 0
    for parent in parents:
        for slot in parent["capture_specs"]:
            roles = 5  # Preserve historical omitted-profile planning bytes.
            if slot.get("profile") == "single-page-optics-v1":
                from score_data_generator.optics.policy import appearance_roles, lens_roles, sensor_roles
                policy = slot["optics"]
                roles = 1 + len(appearance_roles(policy["appearance"])) + len(lens_roles(policy["lens"])) + len(sensor_roles(policy["sensor"]))
            appearance += parent["page_count"] * len(parent["fonts"]) * roles
    return {"composition_parents": len(parents), "composition_pages": sum(p["page_count"] for p in parents),
        "font_render_variants": sum(len(p["fonts"]) for p in parents), "clean_page_images": clean,
        "degraded_images": children, "total_images": clean + children,
        "mandatory_staff_masks": 3 * (clean + children),
        "appearance_support_maps_upper_bound": appearance,
        "score_pixels_upper_bound": 4_500_000 * (clean + children)}


def capture_slot_id(slot):
    """A named matched ladder may contain two strengths of one model."""
    return slot.get("capture_id", slot["preset"])


def capture_seed(parent, spec, font_id, page_no):
    font = "intentional_paired_font" if parent["paired_capture_seeds"] else font_id
    name = f"capture/{font}/page/{page_no}/{spec['preset']}"
    return ComponentSeedTree.derive(spec["seed"], (name,)).seed_for(name) % 2**63
