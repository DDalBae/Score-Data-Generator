"""Closed opt-in material composition and uniform color contracts.

No arbitrary stage graph or new geometry is admitted. Imports stay portable.
"""
import math

from score_data_generator.materials.episode_policy import POLICY_RUNOFF as LIQUID_RUNOFF_POLICY

POLICY = 'paper-material-composition-v1'
POLICY_V2 = 'paper-material-composition-v2'
POLICY_V3 = 'paper-material-composition-v3'
POLICY_RUNOFF = 'paper-material-composition-runoff-v1'
POLICY_SHOW_THROUGH = 'paper-material-show-through-v1'
POLICY_SHOW_THROUGH_CORNER = 'paper-material-show-through-corner-v1'
BASE_POLICY = 'paper-base-color-v1'
BACKGROUND_POLICY = 'uniform-capture-background-v1'
BASE_ROLES = {f'paper_base_{channel}_loss':
    f'source_uv_uniform_linear_{channel}_reflectance_loss_not_visible_ink'
    for channel in ('red', 'green', 'blue')}
RGB_MAX_ERROR_LSB = 1


def normalize_composition(value):
    if type(value) is not dict or set(value) != {'policy_id'} or value['policy_id'] not in (
            POLICY, POLICY_V2, POLICY_V3, POLICY_RUNOFF, POLICY_SHOW_THROUGH,
            POLICY_SHOW_THROUGH_CORNER):
        raise ValueError('PAPER_MATERIAL_COMPOSITION_POLICY')
    return dict(value)


def supports_show_through_material(optics):
    """The two closed P3 material policies share donor and receipt authority."""
    composition = optics.get('composition') if type(optics) is dict else None
    return (type(composition) is dict and composition.get('policy_id') in
        (POLICY_SHOW_THROUGH, POLICY_SHOW_THROUGH_CORNER))


def validate_show_through_raw_optics(value):
    """Check the external wire before optional nulls can be normalized away."""
    if (type(value) is not dict or set(value) != {'policy_id', 'composition', 'appearance'}
            or value['policy_id'] != 'single-page-optics-v2'
            or type(value['composition']) is not dict
            or set(value['composition']) != {'policy_id'}
            or not supports_show_through_material(value)
            or type(value['appearance']) is not dict
            or not value['appearance']
            or set(value['appearance']) - {'paper_base', 'paper_aging', 'show_through'}
            or any(type(component) is not dict for component in value['appearance'].values())):
        raise ValueError('PAPER_MATERIAL_SHOW_THROUGH_RAW_SCOPE')


def is_v2(optics):
    return optics.get('composition',{}).get('policy_id') == POLICY_V2


def supports_surface_material(optics):
    return optics.get('composition',{}).get('policy_id') in (POLICY_V2,POLICY_V3,POLICY_RUNOFF)


def _color(value, policy, low, strength):
    required = {'policy_id', 'color_srgb8'}
    if type(value) is not dict or not required <= set(value) or set(value) - (required | ({'strength'} if strength else set())):
        raise ValueError('PAPER_MATERIAL_COLOR_FIELDS')
    if value['policy_id'] != policy:
        raise ValueError('PAPER_MATERIAL_COLOR_POLICY')
    color = value['color_srgb8']
    if type(color) not in (list, tuple) or len(color) != 3 or any(type(v) is not int or not low <= v <= 255 for v in color):
        raise ValueError('PAPER_MATERIAL_COLOR_RGB8')
    result = {'policy_id': policy, 'color_srgb8': list(color)}
    if strength:
        amount = value.get('strength', 1.)
        if type(amount) not in (int, float) or not 0 <= amount <= 1 or not math.isfinite(amount):
            raise ValueError('PAPER_MATERIAL_COLOR_STRENGTH')
        result['strength'] = float(amount)
    return result


def normalize_base(value):
    return _color(value, BASE_POLICY, 192, True)


def normalize_background(value):
    return _color(value, BACKGROUND_POLICY, 0, False)


def validate_components(appearance, lens, sensor, recipe, *, version=POLICY):
    if version in (POLICY_SHOW_THROUGH, POLICY_SHOW_THROUGH_CORNER):
        allowed = ('paper_base', 'paper_aging', 'show_through')
        selected = {name for name in allowed if appearance.get(name) is not None}
        if (not selected or any(value is not None for name, value in appearance.items() if name not in allowed)
                or any(value is not None for value in (lens, sensor, recipe))
                or (appearance.get('paper_aging') is not None
                    and appearance['paper_aging']['policy_id'] != 'paper-edge-aging-v1')):
            raise ValueError('PAPER_MATERIAL_SHOW_THROUGH_COMPONENT_SCOPE')
        return
    v2 = version in (POLICY_V2,POLICY_V3,POLICY_RUNOFF)
    forbidden = ('show_through','sleeve') if v2 else ('show_through','illumination','sleeve','liquids')
    if any(appearance.get(k) is not None for k in forbidden) or any(
            x is not None for x in (lens, sensor)) or (recipe is not None and not (
                version==POLICY_V3 and type(recipe) is dict and recipe.get('policy_id')=='paper-material-diversity-recipes-v1')):
        raise ValueError('PAPER_MATERIAL_UNSUPPORTED_COMPONENT')
    liquid = appearance.get('liquids') or {}
    if version == POLICY_RUNOFF:
        if liquid.get('policy_id') != LIQUID_RUNOFF_POLICY:
            raise ValueError('PAPER_MATERIAL_RUNOFF_LIQUID_REQUIRED')
    elif liquid.get('policy_id') == LIQUID_RUNOFF_POLICY:
        raise ValueError('PAPER_MATERIAL_RUNOFF_COMPOSITION_REQUIRED')
    if version not in (POLICY_V3,POLICY_RUNOFF) and (liquid.get('policy_id')=='paper-liquid-episodes-v2'
            or appearance.get('paper_aging',{}).get('policy_id')=='paper-edge-aging-v2'):
        raise ValueError('PAPER_MATERIAL_DIVERSITY_REQUIRES_V3')
    illumination = appearance.get('illumination')
    if v2 and illumination is not None and ('policy_id' in illumination or illumination['shadow_kind'] != 'none'
            or illumination['shadow_strength'] != 0):
        raise ValueError('PAPER_MATERIAL_BASIC_NORMAL_LIGHT_ONLY')
    printing = appearance.get('print')
    if printing is not None and (printing['density_loss'] > .15 or any(
            printing[k] != 0 for k in ('dropout_fraction', 'dropout_loss', 'edge_mm'))):
        raise ValueError('PAPER_MATERIAL_DENSITY_ONLY')
    drops = appearance.get('droplets')
    if drops is not None and ('policy_id' in drops or drops['kind'] != 'coffee' or drops['moisture'] != 0
            or drops['drying_fraction'] != 1 or drops['cluster_count'] * drops['drops_per_cluster'] > 32):
        raise ValueError('PAPER_MATERIAL_DRY_BASIC_COFFEE_ONLY')


def pipeline_order(appearance):
    return ['linear_source',
        *(['source_print_transfer'] if appearance.get('print') is not None else []),
        *(['source_paper_edge_aging'] if appearance.get('paper_aging') is not None else []),
        *(['source_paper_base_color'] if appearance.get('paper_base') is not None else []),
        *(['source_show_through'] if appearance.get('show_through') is not None else []),
        *(['source_ordered_dry_coffee'] if appearance.get('droplets') is not None else []),
        *(['source_id_ordered_liquid_episodes'] if appearance.get('liquids') is not None else []),
        *(['source_actual_normal_diffuse'] if appearance.get('illumination') is not None else []),
        'shared_geometry_sampling', 'coverage_background_composite',
        'sensor_frame_lens', 'logical_sensor_integration_noise_encoding', 'final_png']
