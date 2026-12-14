"""Explicit study selections over the unchanged source print transfer policy."""
from .print_policy import POLICY as PRINT_POLICY, normalize_print
from .validation import fields, choice

POLICY = "source-print-study-v1"
NAMES = ("control", "density_only", "dropout_only", "spread_only", "thin_only", "mixed")
LEVELS = ("mild", "standard")

# Density, dropout fraction/loss, cell mm, signed edge mm. Every effect axis is
# explicit: the low-level print defaults are never inherited by a pure study.
_PRESETS = {
    "density_only": ((.06, 0., 0., .22, 0.), (.12, 0., 0., .22, 0.)),
    "dropout_only": ((0., .04, .35, .22, 0.), (0., .08, .55, .35, 0.)),
    "spread_only": ((0., 0., 0., .22, .025), (0., 0., 0., .22, .05)),
    "thin_only": ((0., 0., 0., .22, -.025), (0., 0., 0., .22, -.05)),
    "mixed": ((.06, .04, .30, .30, 0.), (.10, .08, .45, .30, 0.)),
}


def normalize_print_recipe(value):
    result = fields(value, {"policy_id": None, "name": None, "level": None}, "PRINT_RECIPE")
    result["policy_id"] = choice(result["policy_id"], (POLICY,), "PRINT_RECIPE_POLICY")
    result["name"] = choice(result["name"], NAMES, "PRINT_RECIPE_NAME")
    result["level"] = choice(result["level"], LEVELS, "PRINT_RECIPE_LEVEL")
    return result


def realize_print_recipe(value):
    """Resolve intent without RNG, source inputs or an additional capture path."""
    recipe = normalize_print_recipe(value)
    appearance = {name: None for name in ("droplets", "illumination", "sleeve")}
    if recipe["name"] != "control":
        density, fraction, loss, cell, edge = _PRESETS[recipe["name"]][LEVELS.index(recipe["level"])]
        appearance["print"] = normalize_print(dict(policy_id=PRINT_POLICY, strength=1.,
            density_loss=density, dropout_fraction=fraction, dropout_loss=loss,
            cell_mm=cell, edge_mm=edge))
    return {"appearance": appearance, "lens": None, "sensor": None}
