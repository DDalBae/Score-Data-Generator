"""Portable single-page intent, independent component seeds and geometry.

The explicit profile changes recommended production scope. Omitted historical
requests remain owned by their original codecs, including legacy book scenes.
"""
from copy import deepcopy
from hashlib import sha256

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.geometry.sheet_policy import normalize_sheet_policy

PROFILE = "single-page-optics-v1"
ALGORITHM = "single_page_optical_capture_v1"
REQUEST = "omr_clean_capture_request_v3"
CORNER_PRESET = "local_corner_curl"
PRESETS = ("flat_page", "thick_book_leaf", "macro_crumple", CORNER_PRESET)
COMPONENTS = ("geometry", "droplets", "illumination", "sleeve", "lens", "sensor")
MAX_WORKING_BYTES = 2_000_000_000


def working_bytes_estimate(source_width, source_height, target_width, target_height, *, print_transfer=False,
                           show_through=False, paper_aging=False, material_composition=False, liquid_episodes=False,
                           material_diversity=False, liquid_runoff=False, local_corner=False):
    """Conservative live-array/truth estimate; it is not a measured RSS claim."""
    total = 200 * (source_width * source_height + target_width * target_height) + 32 * 1024 * 1024
    if print_transfer:
        from .print_policy import MAX_TILE
        # Retained source RGB/diagnostics (20 B/px), sampled diagnostics
        # (8 B/px), and conservative tile scratch (256 B/px). Existing
        # sampler/world-frame costs remain in the historical estimate above.
        total += 20 * source_width * source_height + 8 * target_width * target_height + 256 * MAX_TILE**2
    if show_through:
        # Donor RGB8, two source scalar scratch planes, retained attenuation,
        # sampled scalar and a bounded row tile; existing RGB/sampler is above.
        total += 20 * source_width * source_height + 8 * target_width * target_height + 256 * source_width * 8
    if paper_aging:
        # Four float32 source/target fields plus reader RGB/coverage, source
        # decode and conservative float64 row scratch. The global cap is fixed.
        total += 40 * source_width * source_height + 40 * target_width * target_height + 128 * source_width * 120
    if material_composition:
        # Uniform base fields, ordered coffee replay and bounded transport groups.
        # Existing global memory, pixel and sampler bounds remain unchanged.
        total += 64 * source_width * source_height + 64 * target_width * target_height
    if liquid_episodes:
        # Six source/target planes, replay retained coefficients and bounded
        # float64 tile scratch. The global RAM ceiling stays unchanged.
        total += 64*source_width*source_height + 24*target_width*target_height + 256*source_width*120
    if material_diversity or liquid_runoff:
        # Nearest-path progress and constructive-union scratch are tile-local.
        total += 64*source_width*120
    if liquid_runoff:
        # The source staff band and path-only support comparison retain two
        # boolean grids. Admit one more full-grid boolean and bounded float64
        # component rows before any image or material arrays are allocated.
        total += 3*source_width*source_height + 128*source_width*120
    if local_corner:
        # Source triangle-normal/light replay and the dense directional map
        # add bounded arrays; retain the existing 2 GB global admission cap.
        total += 48*source_width*source_height + 32*target_width*target_height + 8*1024*1024
    return total


def recommended_slots():
    """Small balanced production selection; no historical scene is implicit."""
    return [
        {"capture_id": "lens-medium", "preset": "flat_page", "severity": "medium",
            "optics": {"lens": {"strength": .55}}},
        {"capture_id": "book-lens-strong", "preset": "thick_book_leaf", "severity": "strong",
            "stratum": "strong_usable",
            "optics": {"lens": {"strength": .8}}},
        {"capture_id": "sensor-medium", "preset": "flat_page", "severity": "medium",
            "optics": {"sensor": {"scale": .6}}},
        {"capture_id": "droplets-shadow", "preset": "macro_crumple", "severity": "medium",
            "optics": {"appearance": {"droplets": {"kind": "coffee"}, "illumination": {"shadow_kind": "band"}}}},
        {"capture_id": "sleeve-medium", "preset": "thick_book_leaf", "severity": "medium",
            "optics": {"appearance": {"sleeve": {"strength": .65}}}},
    ]


def component_seeds(seed, *, print_transfer=False):
    if type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError("OPTICAL_CAPTURE_SEED")
    result = {name: int.from_bytes(sha256(canonical_json_bytes({
        "policy": PROFILE, "seed": seed, "component": name})).digest()[:8], "big") % 2**63
        for name in COMPONENTS}
    if print_transfer:
        from .print_policy import print_seed
        result['print'] = print_seed(result['droplets'])
    return result


def normalize_geometry(preset, sheet, severity):
    if preset not in PRESETS:
        raise ValueError("SINGLE_PAGE_RETIRED_OR_UNSUPPORTED_SCENE_OCCLUSION_CROP_PRESET")
    if preset == "flat_page":
        if sheet not in (None, {}):
            raise ValueError("FLAT_PAGE_HAS_NO_CURVATURE_PARAMETERS")
        # Reuse the certified one-leaf chart at its exact planar limit.
        return normalize_sheet_policy("thick_book_leaf", {
            "opening_angle_degrees": 180, "gutter_angle_degrees": 0,
            "bulge_angle_degrees": 0, "free_edge_angle_degrees": 0,
            "mesh_resolution": 24}, severity)
    return normalize_sheet_policy(preset, sheet, severity)


def normalize_slot(slot):
    from .policy import normalize_optics
    if type(slot) is not dict or set(slot) - {
        "capture_id", "preset", "severity", "profile", "sheet", "radial", "optics", "view", "seed", "stratum"}:
        raise ValueError("SINGLE_PAGE_UNKNOWN_OR_INCOMPATIBLE_FIELD")
    if slot.get("profile", PROFILE) != PROFILE or slot.get("view", "raw_camera") != "raw_camera":
        raise ValueError("SINGLE_PAGE_PROFILE_OR_VIEW")
    preset, severity = slot.get("preset"), slot.get("severity")
    if preset == CORNER_PRESET:
        # This is a closed first optical scope. Inactive strengths and planar
        # angles do not grant access to unqualified component interactions.
        optics = slot.get("optics")
        if ("profile" not in slot or "sheet" not in slot or "radial" in slot
                or type(optics) is not dict or optics.get("policy_id") != "single-page-optics-v2"):
            raise ValueError("LOCAL_CORNER_EXPLICIT_SCOPE")
    from .quality import STRATA
    if slot.get("stratum", "medium") not in STRATA:
        raise ValueError("OPTICAL_QUALITY_STRATUM")
    geometry = normalize_geometry(preset, slot.get("sheet"), severity)
    result = {**deepcopy(slot), "profile": PROFILE, "view": "raw_camera",
        "optics": normalize_optics(slot.get("optics")), "stratum": slot.get("stratum", "medium")}
    from .paper_material_policy import (POLICY_SHOW_THROUGH, POLICY_SHOW_THROUGH_CORNER,
        supports_surface_material)
    composition_id = result['optics'].get('composition', {}).get('policy_id')
    corner_material = composition_id == POLICY_SHOW_THROUGH_CORNER
    if preset == CORNER_PRESET:
        policy = result["optics"]
        appearance = policy["appearance"]
        light = appearance["illumination"]
        if corner_material:
            if (set(policy) != {"policy_id", "appearance", "lens", "sensor", "composition"}
                    or policy["lens"] is not None or policy["sensor"] is not None
                    or any(value is not None for key, value in appearance.items()
                        if key not in ("paper_base", "paper_aging", "show_through"))):
                raise ValueError("PAPER_MATERIAL_SHOW_THROUGH_CORNER_SCOPE")
        elif (set(policy) - {"policy_id", "appearance", "lens", "sensor"}
                or policy["lens"] is not None or policy["sensor"] is not None
                or any(value is not None for key, value in appearance.items() if key != "illumination")
                or (light is not None and (light.get("policy_id") is not None
                    or light["shadow_kind"] != "none" or light["shadow_strength"] != 0.))):
            raise ValueError("LOCAL_CORNER_OPTICS_SCOPE")
    if result["optics"]["appearance"].get("show_through") is not None:
        if not corner_material and (preset != "flat_page" or "radial" in slot
                or slot.get("sheet") not in (None, {})):
            raise ValueError("SHOW_THROUGH_FLAT_PAGE_SCOPE")
    material_v2 = supports_surface_material(result['optics'])
    if composition_id == POLICY_SHOW_THROUGH:
        if (preset != 'flat_page' or 'radial' in slot or slot.get('sheet') not in (None, {})
                or [geometry['width_mm'], geometry['height_mm']] != [210., 297.]):
            raise ValueError('PAPER_MATERIAL_SHOW_THROUGH_FLAT_A4_SCOPE')
    if corner_material:
        if (preset not in ('flat_page', CORNER_PRESET) or 'radial' in slot
                or [geometry['width_mm'], geometry['height_mm']] != [210., 297.]):
            raise ValueError('PAPER_MATERIAL_SHOW_THROUGH_CORNER_A4_SCOPE')
    if result['optics']['appearance'].get('paper_aging') is not None and not (material_v2 or corner_material):
        if preset != 'flat_page' or 'radial' in slot or slot.get('sheet') not in (None, {}):
            raise ValueError('PAPER_AGING_FLAT_PAGE_SCOPE')
    if material_v2:
        if 'radial' in slot or [geometry['width_mm'],geometry['height_mm']] != [210.,297.]:
            raise ValueError('PAPER_MATERIAL_V2_GEOMETRY_SCOPE')
    elif 'composition' in result['optics'] and not corner_material:
        if preset != 'flat_page' or 'radial' in slot or slot.get('sheet') not in (None, {}):
            raise ValueError('PAPER_MATERIAL_FLAT_PAGE_SCOPE')
    if preset != "flat_page":
        result["sheet"] = geometry
    else:
        result.pop("sheet", None)
    if "radial" in slot:
        from score_data_generator.geometry.radial_policy import normalize_radial
        result["radial"] = normalize_radial(slot["radial"])
    return result


def page_slots(plan, page):
    """Stable selected slot order; legacy pages still select the complete list."""
    selected = page.get("capture_ids")
    return [slot for slot in plan["captures"] if selected is None or slot["capture_id"] in selected]


def planned_children(plan):
    return [page["sample_id"] + "." + slot["capture_id"]
        for page in plan["pages"] for slot in page_slots(plan, page)]


def build_geometry(preset, severity, seed, sheet, width, height, *, radial=None):
    """Shared pure chart/camera construction, with no scene or producer imports."""
    from score_data_generator.geometry.sheet_construction import build_sheet_surface
    from score_data_generator.geometry.sheet_camera import single_leaf_camera
    from score_data_generator.geometry.sheet_map import SheetMap
    policy = normalize_geometry(preset, sheet, severity)
    surface = build_sheet_surface("thick_book_leaf" if preset == "flat_page" else preset,
        width, height, severity=severity, seed=component_seeds(seed)["geometry"], sheet=policy)
    ideal = SheetMap(surface, single_leaf_camera(surface))
    if radial is None:
        return ideal
    from score_data_generator.geometry.radial_map import apply_radial
    return apply_radial(ideal, radial)
