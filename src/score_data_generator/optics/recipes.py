"""Finite recipe realization stored beside intent and independently regenerated."""
from itertools import combinations

from .validation import fields, choice, integer, seed as validate_seed

RECIPE_POLICY = "bounded-optical-recipes-v1"
COMPONENTS = ("droplets", "illumination", "lens", "sleeve", "sensor")
STUDIES = {"shadow-study": "illumination", "lens-study": "lens", "splatter-study": "droplets", "sleeve-study": "sleeve"}


def normalize_recipe(value):
    if type(value) is dict and value.get('policy_id') == 'paper-material-diversity-recipes-v1':
        from .material_recipes import normalize_material_recipe
        return normalize_material_recipe(value)
    if type(value) is dict and value.get('policy_id') == 'source-print-study-v1':
        from .print_recipes import normalize_print_recipe
        return normalize_print_recipe(value)
    if type(value) is dict and value.get('policy_id') == 'capture-diversity-recipes-v1':
        from .diversity_recipes import normalize_diversity_recipe
        return normalize_diversity_recipe(value)
    result = fields(value, {"policy_id": RECIPE_POLICY, "name": None, "seed": None,
        "variant": 0, "components": None}, "RECIPE")
    if result["policy_id"] != RECIPE_POLICY:
        raise ValueError("OPTICS_RECIPE_POLICY")
    result["name"] = choice(result["name"], {*STUDIES, "balanced-pairwise"}, "RECIPE_NAME")
    result["seed"] = validate_seed(result["seed"])
    result["variant"] = integer(result["variant"], 0, 255, "RECIPE_VARIANT")
    components = result["components"]
    if components is None:
        components = list(tuple(combinations(COMPONENTS, 2))[result["variant"] % 10]) if result["name"] == "balanced-pairwise" else [STUDIES[result["name"]]]
    if type(components) is not list or not components or any(type(v) is not str or v not in COMPONENTS for v in components) or len(set(components)) != len(components):
        raise ValueError("OPTICS_RECIPE_COMPONENTS")
    result["components"] = sorted(components)
    return result


def realize_recipe(value):
    """No source/class/split input; component draws never share a mutable RNG."""
    if type(value) is dict and value.get('policy_id') == 'paper-material-diversity-recipes-v1':
        from .material_recipes import realize_material_recipe
        return realize_material_recipe(value)
    if type(value) is dict and value.get('policy_id') == 'source-print-study-v1':
        from .print_recipes import realize_print_recipe
        return realize_print_recipe(value)
    if type(value) is dict and value.get('policy_id') == 'capture-diversity-recipes-v1':
        from .diversity_recipes import realize_diversity_recipe
        return realize_diversity_recipe(value)
    from . import recipe_components as draws
    from .shadow_policy import normalize_illumination_v2
    from .splatter_policy import normalize_splatter
    from .sleeve_policy import normalize_sleeve_v2
    from .lens_policy import normalize_lens_v2
    from .camera_policy import normalize_sensor
    recipe = normalize_recipe(value)
    normalizers = {"droplets": normalize_splatter, "illumination": normalize_illumination_v2,
        "lens": normalize_lens_v2, "sleeve": normalize_sleeve_v2, "sensor": normalize_sensor}
    values = {name: None for name in COMPONENTS}
    for name in recipe["components"]:
        values[name] = normalizers[name](getattr(draws, name)(recipe["seed"], recipe["variant"]))
    return {"appearance": {name: values[name] for name in ("droplets", "illumination", "sleeve")},
        "lens": values["lens"], "sensor": values["sensor"]}
