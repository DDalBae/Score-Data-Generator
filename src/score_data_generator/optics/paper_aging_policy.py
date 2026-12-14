"""Closed analytic edge reflectance policy; portable and intentionally seedless."""
from .validation import fields, number

POLICY = 'paper-edge-aging-v1'
POLICY_V2 = 'paper-edge-aging-v2'
EDGES = ('left', 'right', 'top', 'bottom')
TINT_SRGB8 = (176, 116, 52)
STAGE = 'source_paper_edge_aging'
FORMULA = 'metric_pixel_center_bounded_edge_union_linear_loss_v1'
SCOPE = 'grayscale_print_reflectance_proxy_not_calibrated_chemistry_or_visible_ink'
RGB_MAX_ERROR_LSB = 1
ROLES = {
    'paper_aging_amount': 'source_paper_metric_edge_union_amount_not_visible_ink',
    **{'paper_aging_' + c + '_loss': 'source_paper_linear_' + c + '_reflectance_loss_not_visible_ink'
       for c in ('red', 'green', 'blue')},
}


def _bounded(value, low, high, name):
    # Check the finite interval before float conversion, including enormous
    # Python integers. Malformed input is a domain ValueError, not OverflowError.
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError('PAPER_AGING_' + name)
    return number(value, low, high, 'PAPER_AGING_' + name)


def normalize_paper_aging(value):
    if type(value) is dict and value.get('policy_id') == POLICY_V2:
        return _normalize_v2(value)
    if type(value) is not dict or type(value.get('policy_id')) is not str or value['policy_id'] != POLICY:
        raise ValueError('PAPER_AGING_POLICY_ID')
    result = fields(value, {'policy_id': POLICY, 'strength': 1.,
        'edge_strengths': dict.fromkeys(EDGES, .30), 'edge_widths_mm': dict.fromkeys(EDGES, 20.),
        'decay_exponent': 1.5}, 'PAPER_AGING')
    result['strength'] = _bounded(result['strength'], 0, 1, 'STRENGTH')
    result['decay_exponent'] = _bounded(result['decay_exponent'], 1, 2, 'EXPONENT')
    for name, low, high in (('edge_strengths', 0, .35), ('edge_widths_mm', 2, 25)):
        if type(result[name]) is not dict or set(result[name]) != set(EDGES):
            raise ValueError('PAPER_AGING_EDGE_KEYS')
        result[name] = {edge: _bounded(result[name][edge], low, high, name.upper())
                        for edge in EDGES}
    return result


def _normalize_v2(value):
    from .instance_ids import material_stream_seed
    extra={'master_seed','realization_key','variant','strength_modulation','width_modulation','correlation_length_mm'}
    if not {'master_seed','realization_key'} <= value.keys():
        raise ValueError('PAPER_AGING_V2_SEED_REQUIRED')
    base=normalize_paper_aging({**{k:v for k,v in value.items() if k not in extra},'policy_id':POLICY})
    variant=value.get('variant',0)
    material_stream_seed(value['master_seed'],value['realization_key'],'left','aging-amount',variant)
    alpha=_bounded(value.get('strength_modulation',.12),0,.12,'STRENGTH_MODULATION')
    beta=_bounded(value.get('width_modulation',.18),0,.18,'WIDTH_MODULATION')
    correlation=_bounded(value.get('correlation_length_mm',50.),25.,90.,'CORRELATION_LENGTH')
    if any(base['edge_strengths'][e]*(1+alpha)>.35 or base['edge_widths_mm'][e]*(1+beta)>25.
           or base['edge_widths_mm'][e]*(1-beta)<2. for e in EDGES):
        raise ValueError('PAPER_AGING_MODULATED_PHYSICAL_BOUND')
    return {**base,'policy_id':POLICY_V2,'master_seed':value['master_seed'],'realization_key':value['realization_key'],
        'variant':variant,'strength_modulation':alpha,'width_modulation':beta,'correlation_length_mm':correlation}


def edge_seeds(policy):
    from .instance_ids import material_stream_seed
    return {edge:{stream:material_stream_seed(policy['master_seed'],policy['realization_key'],edge,
        'aging-'+stream,policy['variant']) for stream in ('amount','width')} for edge in EDGES}


def frame(source_size, paper_size_mm):
    if type(source_size) not in (list, tuple) or len(source_size) != 2 or any(
            type(v) is not int or v < 2 for v in source_size) or source_size[0] * source_size[1] > 16_000_000:
        raise ValueError('PAPER_AGING_SOURCE_FRAME')
    if type(paper_size_mm) not in (list, tuple) or len(paper_size_mm) != 2:
        raise ValueError('PAPER_AGING_PHYSICAL_FRAME')
    return [_bounded(value, 1, 1000, 'PHYSICAL_FRAME') for value in paper_size_mm]


def settings(policy=None):
    result = {'formula': FORMULA, 'tint_srgb8': list(TINT_SRGB8),
        'source_frame': 'SOURCE_PAPER_PIXEL_CENTERS_PHYSICAL_MM', 'edge_order': list(EDGES),
        'evaluation': 'float64_analytic_A_and_losses_then_each_float32',
        'source_hash_encoding': 'little_endian_float32_C_order',
        'color_space': 'sRGB_decode_then_linear_reflectance_multiply',
        'stage': STAGE, 'stochastic_parameters': 'NONE', 'geometric_displacement': 'NONE',
        'scope': SCOPE}
    if policy is not None and policy['policy_id']==POLICY_V2:
        result.update(formula='bounded_tangent_modulated_metric_edge_union_v2',
            stochastic_parameters={'edge_seeds':edge_seeds(policy),'tangent_order':['y','height-y','width-x','x'],
                'field':'rotated_quintic_value_noise_2f_minus1_at_t_over_correlation',
                'bounds':'analytic_precheck_no_output_clipping'})
    return result


def receipt_schema(policy):
    return 'source_paper_edge_aging_v2' if policy['policy_id']==POLICY_V2 else 'source_paper_edge_aging_v1'
