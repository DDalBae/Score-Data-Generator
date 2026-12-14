"""Read-only grouped support comes from real request validators, not a registry copy."""


def grouped_parameter_limits(family):
    from .generation_request import GenerationRequest
    from .grouped_request import grouped_music

    def valid(changes):
        try:
            GenerationRequest.from_mapping({'schema_version': 'sdg_generation_request', 'root_seed': 0, 'families': [{'family': family, 'count': 1, 'music': changes}]})
            return True
        except ValueError:
            return False
    domains = {'part_counts': range(1, 10), 'concert_fifths': range(-8, 9), 'meters': [[3, 4], [4, 4], [6, 8], [5, 8]], 'register_profiles': ('low', 'normal', 'high'), 'textures': ('independent', 'homophonic', 'imitative')}
    return {'owners': ['GenerationRequest.from_mapping', 'build_grouped_intent', 'grouped_topology'], 'defaults': grouped_music({}, family), 'values_valid_with_other_axes_at_defaults': {key: [v for v in values if valid({key: [v]})] for key, values in domains.items()}, 'measure_page_pairs_at_defaults': [[m, p] for m in range(1, 18) for p in range(1, 6) if valid({'measure_counts': [m], 'page_counts': [p]})], 'register_interpretation': 'CONSERVATIVE_SYNTHETIC_WRITTEN_AND_SOUNDING_RANGES_PER_PITCHED_PART_ONLY', 'combination_policy': 'Full request revalidation required; values are not a Cartesian-product guarantee.', 'native_font_assurance': 'Only actual accepted scenes below are observations; parsing is not native qualification.'}
