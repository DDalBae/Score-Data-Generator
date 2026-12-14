"""Explicit all-part display selection for one closed string quartet scope."""

POLICY = "quartet-all-parts-v1"
PART_IDS = ("part_1", "part_2", "part_3", "part_4")
VIEW_IDS = ("part_001", "part_002", "part_003", "part_004")


def normalize_policy(value):
    from .instrumental_views import POLICY as INSTRUMENTAL_POLICY
    if type(value) is not dict or set(value) != {"policy_id"} or value["policy_id"] not in {POLICY, INSTRUMENTAL_POLICY, "instrumental-all-parts-v2"}:
        raise ValueError("QUARTET_VIEW_BUNDLE_POLICY")
    return {"policy_id": value["policy_id"]}


def quartet_instrumentation(value):
    if (type(value) is not dict or value.get("policy_id") != "declarative-instruments-v1"
            or value.get("preset") != "custom" or type(value.get("parts")) is not list
            or len(value["parts"]) != 4):
        raise ValueError("QUARTET_VIEW_BUNDLE_INSTRUMENTATION")
    from .instrument_registry import INSTRUMENTS
    for row, identity, instrument, role in zip(value["parts"], PART_IDS,
            ("violin", "violin", "viola", "cello"), ("melody", "support", "support", "bass"), strict=True):
        integer_fields = ("line_count", "voice_count",  "chromatic_transposition",
            "diatonic_transposition", "octave_transposition")
        if (type(row) is not dict or row.get("part_id") != identity
                or row.get("instrument_id") != instrument or row.get("role") != role
                or row.get("section") != "strings" or row.get("staff_type") != "standard"
                or row.get("line_count") != 5 or row.get("voice_count") != 1
                or row.get("chromatic_transposition") != 0
                or row.get("diatonic_transposition") != 0 or row.get("octave_transposition") != 0
                or row.get("written_range") != list(INSTRUMENTS[instrument][3])
                or row.get("sounding_range") != list(INSTRUMENTS[instrument][3])):
            raise ValueError("QUARTET_VIEW_BUNDLE_STATIC_PART")
        if (any(type(row[field]) is not int for field in integer_fields)
                or any(type(bound) is not int for field in ("written_range", "sounding_range")
                    for bound in row[field])):
            raise ValueError("QUARTET_VIEW_BUNDLE_STATIC_PART")


def validate_music_selection(music, family):
    """Called after ordinary request normalization, before the max-two boundary."""
    policy = normalize_policy(music['views']['bundle_policy'])
    from .instrumental_views import POLICY as INSTRUMENTAL_POLICY
    if policy['policy_id'] == INSTRUMENTAL_POLICY:
        from .instrumental_views import validate_music_selection as validate_instrumental
        return validate_instrumental(music, family)
    if policy['policy_id'] == 'instrumental-all-parts-v2':
        if music.get('composition_strategy', {}).get('policy_id') in ('instrumental-section-strategy-v1',):
            from .composition_strategy import validate_music_bundle
            validate_music_bundle(music, family)
            return policy
        from .part_rhythm import validate_music_selection as validate_planned
        return validate_planned(music, family)
    quartet_instrumentation(music.get('instrumentation'))
    views = music['views']
    page = music.get('page_layout', {})
    if family != 'ensemble_score_bounded' or type(music.get('ensemble_interaction')) is not dict or music['ensemble_interaction'].get('policy_id') != 'quartet-phrase-interaction-v1' or any((k in music for k in ('grammar', 'tablature', 'notation', 'polyphony', 'rhythm_section', 'repedal', 'techniques', 'measure_repeats', 'beat_repeats', 'piano_layout'))) or (music['measure_counts'] != [8]) or (music['page_counts'] != [1]) or (music['meters'] != [[4, 4]]) or (music['part_counts'] != [4]) or (music['register_profiles'] != ['normal']) or (music['textures'] != ['roles']) or (music['rest_plan'] != 'none') or (music['navigation'] != 'none') or music['continuity_spans'] or music['tie_at_page_boundary'] or (views['part_indices'] != [1, 2, 3, 4]) or (views['page_count'] != 1) or (views['compress_rests'] is not False) or (views['written_policy'] != 'written') or (views['parent_count'] is not None) or views.get('compact_satb') or views.get('tab_part_indices') or (page.get('profile') != 'standard') or (page.get('length_mode') != 'fixed') or (page.get('page_format') != 'A4_portrait'):
        raise ValueError('QUARTET_VIEW_BUNDLE_SCOPE')
    return policy


def validate_manifest_selection(parent, source):
    """Pure metadata topology check; source bytes are supplied by the reader."""
    policy = normalize_policy(parent.get("source_view_bundle_policy"))
    from .instrumental_views import POLICY as INSTRUMENTAL_POLICY
    if policy['policy_id'] == INSTRUMENTAL_POLICY:
        from .instrumental_views import validate_manifest_selection as validate_instrumental
        return validate_instrumental(parent, source)
    if policy["policy_id"] == "instrumental-all-parts-v2":
        if source.get('composition_strategy',{}).get('selection',{}).get('policy_id')in ('instrumental-section-strategy-v1',):
            from .composition_strategy import validate_manifest_bundle
            return validate_manifest_bundle(parent,source)
        from .part_rhythm import validate_manifest_selection as validate_planned
        return validate_planned(parent, source)
    quartet_instrumentation(source.get("instrumentation"))
    views = parent.get("score_views")
    feature = source.get("ensemble_interaction")
    page = parent.get("source_page_policy", {})
    if (source.get("family") != "ensemble_score_bounded" or source.get("view_projection") is not None
            or [p.get("part_id") for p in source.get("parts", ())] != list(PART_IDS)
            or parent.get("part_order") != list(PART_IDS)
            or type(feature) is not dict or feature.get("projection") is not None
            or type(views) is not list or any(type(v) is not dict for v in views)
            or [v.get("view_id") for v in views] != list(VIEW_IDS)
            or [v.get("part_order") for v in views] != [[p] for p in PART_IDS]
            or page.get("profile") != "standard" or page.get("length_mode") != "fixed"
            or page.get("page_format") != "A4_portrait"
            or any(len(v.get("renders", ())) != 1
                or any(len(r.get("page_order", ())) != 1 for r in v.get("renders", ())) for v in (parent, *views))):
        raise ValueError("QUARTET_VIEW_BUNDLE_SOURCE_MEMBERSHIP")
    if "source_ensemble_interaction_request" not in parent:
        raise ValueError("QUARTET_VIEW_BUNDLE_INTERACTION_REQUEST_REQUIRED")


def validate_origin_bundle(identity, parents):
    policies = {normalize_policy(p['source_view_bundle_policy'])['policy_id']
        for p in parents if 'source_view_bundle_policy' in p}
    if policies:
        if len(policies) != 1 or identity.get("algorithms", {}).get("view_bundle") not in policies:
            raise ValueError("QUARTET_VIEW_BUNDLE_ALGORITHM_BINDING")
