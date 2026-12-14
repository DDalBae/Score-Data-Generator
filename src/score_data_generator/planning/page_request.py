"""Native-free phrase length estimates, separate from measured page occupancy."""
from score_data_generator.core.page_layout import PageLayout, body_system_estimate


def page_policy(value):
    return PageLayout.from_mapping(value).as_mapping()


def estimated_systems(family, policy, music, *, display_staves=None):
    if policy.systems_per_page:
        return policy.systems_per_page
    if music.get('tablature', {}).get('harmony_chart', {}).get('diagram_measures'):
        return 4
    if display_staves is None:
        parts = music.get('instrumentation', {}).get('parts')
        display_staves = sum((2 if p['instrument_id'] == 'piano' else 1 for p in parts)) if parts else {'piano_grand_staff': 2, 'piano_vocal': 3, 'choir_satb_open': 4, 'chamber_score': 3, 'ensemble_score_bounded': max(music.get('part_counts', [6]))}.get(family, 1)
    return body_system_estimate(display_staves, page_format=policy.page_format, vocal=bool(max([0])), string_score='tablature' in music, sticking=bool(music.get('percussion', {}).get('sticking')), polyphony='polyphony' in music)


def measures_per_system(music, density, *, family=None):
    if 'polyphony' in music:
        return 1
    lyrical = bool(max([0]))
    if family == 'vocal_solo':
        return 2 if density == 'sparse' else 1
    return ({'sparse': 3, 'medium': 2, 'dense': 1} if lyrical else {'sparse': 4, 'medium': 3, 'dense': 2})[density]


def planned_length(family, music, pages, density, fixed_count):
    if "page_layout" not in music:
        return fixed_count
    policy = PageLayout.from_mapping(music["page_layout"])
    from score_data_generator.notation.adaptive_staff_gap import check_context as check_gap
    check_gap(family, music)
    from score_data_generator.notation.piano_engraving import check_context
    check_context(family, music)
    from score_data_generator.notation.piano_display import check_context as check_display
    check_display(family, music)
    if policy.technique_text is not None and not music.get('techniques',{}).get('states'):
        from score_data_generator.notation.instrument_techniques import SHARED_STATE_POLICY
        from score_data_generator.notation.instrument_resources import selected as shared_selected
        strategy = music.get('composition_strategy', {})
        if not (shared_selected(strategy) and (strategy.get('technique_state_plan') == SHARED_STATE_POLICY or music.get('ensemble_context') is not None)):
            raise ValueError('TECHNIQUE_TEXT_SOURCE_REQUIRED')
    rudiment=family in {'percussion_single_line','drumset'} and music.get('percussion',{}).get('grace_plan',{}).get('policy_id')=='unpitched-grace-plan-v1'
    if policy.fit_policy is not None and (pages!=1 or fixed_count!=8 or not (family in {'piano_grand_staff','ensemble_score_bounded'} or rudiment)):
        raise ValueError('PAGE_FIT_REQUEST_SCOPE')
    count = fixed_count
    if policy.exact_breaks:
        if len(policy.exact_breaks) != pages or sum(sum(p) for p in policy.exact_breaks) != count:
            raise ValueError("EXACT_PAGE_BREAK_MUSIC_MISMATCH")
    if policy.length_mode == "auto_phrase":
        if policy.profile == "sparse_excerpt":
            raise ValueError("AUTO_PHRASE_REQUIRES_BODY_PAGE_PROFILE")
        count = estimated_systems(family, policy, music) * measures_per_system(music, density, family=family) * pages
        # Phrase boundaries are planned before composition, never appended after
        # a native render or substituted on a failed full-page acceptance.
        count = ((count + 3) // 4) * 4
    if not 4 <= count <= policy.max_measures:
        raise ValueError("PAGE_LENGTH_MEASURE_BUDGET")
    return count
