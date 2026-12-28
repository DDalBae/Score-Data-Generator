"""Public request normalization for the explicit line/sonority alternative."""
from copy import deepcopy
PROCEDURAL_FAMILIES = ('grouped_piano', 'string_quartet', 'wind_string_trio', 'solo_pitched_wind_brass', 'pitched_marimba')
PROCEDURAL_FORMS = ('binary', 'ternary', 'rondo', 'theme_variations', 'through_composed')
PROCEDURAL_DENSITIES = dict(D1='sparse', D2='medium', D3='medium', D4='dense', D5='dense')


def _body_pages(family, bars, grade, *, functional, staves=1):
    """Estimate printable run length, independent of the music seed.

    A lightly scored 12-bar piano piece can use four to six systems on
    one page. Other resources and dense piano keep the conservative target.
    """
    if not functional and staves >= 5:
        # Budget complete systems, not one single-staff line per part.
        # The geometry owner still proves the actual page fit.
        systems = max(1, 12 // staves)
        per_system = 2 if grade in ('D4', 'D5') else 3
        per_page = systems * per_system
        return min(8, (bars + per_page - 1) // per_page)
    if family == 'grouped_piano' and grade in ('D1','D2'):
        return (bars+11)//12
    return min(4 if functional else 8, (bars+7)//8 *
               (2 if not functional and family == 'string_quartet' else 1))


def _view_presentation(family, options):
    """Use one printed six-string profile after either music strategy resolves."""
    if family != 'fretted_guitar' or (options != 'auto' and type(options) is not dict):
        return options
    from score_data_generator.notation.tab_presentation import FINAL_COMPACT_POLICY, TabPresentation
    result = {} if options == 'auto' else deepcopy(options)
    result.setdefault('tab_presentation', TabPresentation(FINAL_COMPACT_POLICY, (3, 2)).as_mapping())
    return result

def _functional_receipts(choices, original, upstream):
    """Distinguish user locks from concrete inputs to the functional owner."""
    result = []
    for item in choices:
        row = deepcopy(item)
        field = row['field']
        row['scope'] = 'functional_delegate'
        if field == 'primary_pages':
            # These pages size the internal music plan; the public document
            # target is separately retained by ResolvedMusicRequest.
            row.update(origin='derived', scope='functional_internal_plan',
                authority='body_measures planning capacity')
        elif row.get('origin') in ('explicit', 'explicit_off'):
            raw = original.get(field, 'auto')
            explicit = field in original and not (type(raw) is str and raw == 'auto')
            matches = (type(raw) is type(row.get('selected')) and raw == row.get('selected'))
            if explicit and (matches or row['origin'] == 'explicit_off' and raw is None):
                row['original'] = deepcopy(raw)
            else:
                owner = next((r for r in reversed(upstream) if r['field'] == field
                    and r.get('selected') == row.get('selected')), None)
                row.update(origin='resolved_upstream',
                    upstream_origin=owner['origin'] if owner else 'capability_resolution',
                    authority='public current request resolver')
        result.append(row)
    return tuple(result)

def musical_music(value, family, *, canonical=False):
    """Normalize concrete v2 music; meter axes have one declared authority."""
    from .musical_request import musical_defaults
    from .page_request import page_policy
    from .notation_request import normalize_notation
    from score_data_generator.notation.composition_strategy import normalize
    from score_data_generator.notation.music_features import normalize_selector
    from score_data_generator.core.instrumentation import normalize_instrumentation
    from score_data_generator.composition.musical import build_musical_intent
    from score_data_generator.notation.meter_timeline import normalize_groups
    allowed = set(musical_defaults(family)) | {'composition', 'composition_strategy', 'page_layout', 'instrumentation', 'notation', 'ensemble_context'} | {'tablature'}
    if value.get('composition_strategy', {}).get('policy_id') == 'instrumental-section-strategy-v1':
        allowed.add('tempo_timeline')
    if type(value) is not dict or set(value) - allowed:
        raise ValueError('PROCEDURAL_STRATEGY_REQUEST_FIELDS')
    result = {**musical_defaults(family), **deepcopy(value)}
    selected = result['composition_strategy'] = normalize(value['composition_strategy'])
    from score_data_generator.notation.instrumental_strategy import frame_limit
    if value.get('harmony') is not None:
        raise ValueError('COMPOSITION_STRATEGY_HARMONY_DUAL_AUTHORITY')
    result['harmony'] = None
    result['composition'] = normalize_selector(value.get('composition'), canonical=canonical, display_explicit=True)
    result['page_layout'] = page_policy(value['page_layout'])
    if 'instrumentation' in result:
        result['instrumentation'] = normalize_instrumentation(result['instrumentation'])
        result['part_counts'] = value.get('part_counts', [len(result['instrumentation']['parts'])])
    if 'ensemble_context' in result:
        from score_data_generator.notation.ensemble_context import normalize as normalize_context
        result['ensemble_context'] = normalize_context(result['ensemble_context'], instrumentation=result.get('instrumentation'), measure_count=result['measure_counts'][0])
    if 'notation' in result:
        result['notation'] = normalize_notation(result['notation'], family,
            measure_count=result['measure_counts'][0])
    views = dict(part_indices=[], page_count=1, compress_rests=False, written_policy='written', parent_count=None)
    if family == 'choir_satb_open' and result.get('views', {}).get('compact_satb') is True:
        views['compact_satb'] = True
    if 'tablature' in result:
        views['tab_part_indices'] = [1]
    if selected['policy_id'] == 'instrumental-section-strategy-v1' and 'bundle_policy' in result.get('views', {}):
        from score_data_generator.notation.composition_strategy import validate_music_bundle
        views = validate_music_bundle(result, family)
    if 'ensemble_views' in result.get('views', {}):
        from score_data_generator.notation.ensemble_display import normalize_views
        views['ensemble_views'] = normalize_views(result['views']['ensemble_views'], result.get('ensemble_context'))
    if 'page_components' in result.get('views', {}):
        from score_data_generator.notation.view_page_components import ViewPageComponents
        views['page_components'] = ViewPageComponents.from_mapping(result['views']['page_components']).as_mapping()
    if result.get('views', views) != views:
        raise ValueError('PROCEDURAL_STRATEGY_FULL_SCORE_VIEW_SCOPE')
    result['views'] = views
    from score_data_generator.notation.strategy_navigation import normalize as navigation_selection
    result['navigation'] = navigation_selection(result['navigation'], result['measure_counts'][0])
    exact = dict(register_profiles=['normal'], page_counts=[1], rest_plan='none', continuity_spans=[], tie_at_page_boundary=False, continuity_policy='all_selected_pages')
    if any((result[k] != v for k, v in exact.items())):
        raise ValueError('PROCEDURAL_STRATEGY_REQUEST_FRAME')
    if len(result['meters']) != 1 or len(result['concert_fifths']) != 1 or type(result['concert_fifths'][0]) is not int or (not -3 <= result['concert_fifths'][0] <= 3) or (result['densities'] != [PROCEDURAL_DENSITIES[selected['difficulty']]]) or (len(result['measure_counts']) != 1) or (type(result['measure_counts'][0]) is not int) or (not 8 <= result['measure_counts'][0] <= frame_limit(selected)) or (len(result['part_counts']) != 1) or (len(result['textures']) != 1):
        raise ValueError('PROCEDURAL_STRATEGY_REQUEST_AXES')
    normalize_groups(result['meters'][0], selected['beat_groups'])
    intent = build_musical_intent(family, measure_count=result['measure_counts'][0], page_count=1, meter=tuple(result['meters'][0]), concert_fifths=result['concert_fifths'][0], part_count=result['part_counts'][0], texture=result['textures'][0], harmony=None, rest_plan='none', navigation=result['navigation'], time_controls=result['time_controls'], composition=result['composition'], composition_strategy=selected, page_layout=result['page_layout'], instrumentation=result.get('instrumentation'), notation=result.get('notation'), **{'tempo_timeline': result['tempo_timeline']} if 'tempo_timeline' in result else {}, **{'tablature': result['tablature']} if 'tablature' in result else {}, **{'ensemble_context': result['ensemble_context']} if 'ensemble_context' in result else {})
    result['time_controls'] = intent['time_controls']
    if 'tablature' in intent:
        result['tablature'] = intent['tablature']
    return result

def resolve_request(value):
    """Intersect locks before addressed choice; explicit off never means auto."""
    from score_data_generator.notation.instrumental_strategy import measure_limit
    from .automatic_music import CURRENT_POLICY, FunctionalIntent, ResolvedMusicRequest, FAMILIES, resolve_functional_strategy
    from score_data_generator.notation.rule_sampling import choose, integer
    from score_data_generator.notation.capability_routing import resolve, policy_for
    from score_data_generator.notation.meter_timeline import GROUPS
    from score_data_generator.notation.role_motion import FORMS as FUNCTIONAL_FORMS
    policy = value.get('policy_id') if type(value) is dict else None
    fields = {'policy_id', 'root_seed', 'family', 'instrument', 'parts', 'all_parts', 'difficulty', 'body_measures', 'primary_pages', 'composition_strategy', 'meter', 'beat_groups', 'concert_fifths', 'mode', 'minor_policy', 'music_style', 'phrase_form', 'harmony', 'harmony_display', 'advanced_harmony', 'development', 'expression', 'quarter_bpm', 'tempo_word', 'tempo_change', 'time_controls', 'presentation', 'presentation_seed', 'capture', 'budgets', 'accompaniment', 'texture_palette', 'piano_inner_voice', 'piano_hand_plan', 'fingering_plan', 'stream_offsets', 'repetition_windows', 'voicing_search_profile', 'meter_timeline'}
    fields.add('guitar_realization')
    fields.add('tuplet')
    fields.add('selection_mode')
    fields.add('phrase_interaction')
    fields.add('surface_policy')
    fields.add('development_scope')
    fields.add('occurrence_plan')
    fields |= {'instrumental_polyphony', 'section_strategy_pattern'}
    fields |= {'ensemble', 'preset', 'technique_state_plan', 'ensemble_context', 'ensemble_views', 'navigation', 'key_changes'}
    if type(value) is not dict or value.get('policy_id') != CURRENT_POLICY or set(value) - fields:
        raise ValueError('PROCEDURAL_REQUEST_FIELDS')
    original_value = deepcopy(value)
    if 'phrase_interaction' in value and value['phrase_interaction'] not in (
            'auto', 'handoff', 'held_answer', 'ostinato'):
        raise ValueError('PHRASE_INTERACTION_SELECTION')
    value = deepcopy(value)
    missing = object()
    auto_fields = sorted((k for k, v in value.items() if k not in ('policy_id', 'capture', 'budgets', 'meter_timeline', 'navigation') and type(v) is str and (v == 'auto')))
    for key in auto_fields:
        value.pop(key)
    receipts = [dict(field='public_conditions', origin='current_selection_boundary', original={k: deepcopy(v) for k, v in original_value.items() if k not in ('capture', 'budgets')}, literal_auto_fields=auto_fields)]

    def automatic(raw):
        return raw is missing or (type(raw) is str and raw == 'auto')

    def locked(key):
        return not automatic(value.get(key, missing))

    def equal(a, b):
        return type(a) is type(b) and a == b

    # Bind independent musical streams to the chosen resources, including
    # the short-score and rhythm-section routes that return before the
    # ordinary topology resolver. Display choices never enter this address.
    ensemble_stream = ()

    def musical_address(axis, key):
        return [policy, seed, axis, key, *ensemble_stream]

    def pick(key, domain, axis):
        domain = tuple(domain)
        if not domain:
            raise ValueError('PROCEDURAL_EMPTY_DOMAIN:' + key)
        raw = value.get(key, missing)
        original_raw = original_value.get(key, missing)
        address = (musical_address(axis, key) if key in
                   ('meter', 'beat_groups', 'concert_fifths', 'tuplet', 'selection_mode')
                   else [policy, seed, axis, key])
        if key == 'composition_strategy' and independent and automatic(raw):
            # Couple only the organization draw to musical resources. A layout,
            # staff label, part ID or a performance tempo cannot reroll it.
            address += [value.get('family'), value.get('preset'), value.get('instrument'),
                        [[p['instrument_id'], p['role']] for p in value.get('parts') or ()]]
        selected = choose(address, domain) if automatic(raw) else raw
        if not any((equal(selected, item) for item in domain)):
            raise ValueError('PROCEDURAL_EXPLICIT_CONDITION:' + key)
        receipts.append(dict(field=key, origin='auto' if automatic(raw) else 'explicit', original='OMITTED' if original_raw is missing else deepcopy(original_raw), selected=deepcopy(selected), domain=deepcopy(domain), address=address if automatic(raw) else None))
        return selected
    seed = value.get('root_seed', missing)
    if automatic(seed):
        import secrets
        seed = secrets.randbits(63)
        receipts.append(dict(field='root_seed', origin='generated_once', selected=seed))
    elif type(seed) is not int or not 0 <= seed < 2 ** 63:
        raise ValueError('PROCEDURAL_ROOT_SEED')
    else:
        receipts.append(dict(field='root_seed', origin='explicit', selected=seed))
    value['root_seed'] = seed
    if value.get('preset') == 'rock_pop_fullkit' or value.get('family') in (
            'sustained_piano', 'two_voice_drum_kit'):
        ensemble_stream = (value.get('preset') or value['family'],)
    if value.get('preset') == 'rock_pop_fullkit':
        from .musical_request import resolve_band_request
        return resolve_band_request(value, seed, receipts, pick)
    if value.get('family') in ('sustained_piano', 'two_voice_drum_kit'):
        from .rhythmic_request import resolve_rhythmic_request
        return resolve_rhythmic_request(value, seed, receipts, pick)
    # Selecting the pitch grammar alone does not lock the phrase clocks.
    scope = value.pop('development_scope', 'independent')
    if scope not in ('shared', 'independent'):
        raise ValueError('MUSIC_DEVELOPMENT_SCOPE')
    independent = scope == 'independent'
    receipts.append(dict(field='development_scope', selected=scope,
                         origin='explicit' if original_value.get('development_scope','auto') != 'auto' else 'derived',
                         authority='automatic strategy address and instrumental section development; '
                                   'functional phrase development has its own form and family streams'))
    from score_data_generator.notation.selection_law import MODES
    from score_data_generator.notation.instrument_techniques import SHARED_STATE_POLICY, BOWED_STRINGS, MUTED_BRASS
    state_value = value.get('technique_state_plan')
    if state_value is not None and state_value is not False and (state_value != SHARED_STATE_POLICY):
        raise ValueError('SHARED_TECHNIQUE_STATE_SELECTION')
    state_selected = state_value == SHARED_STATE_POLICY
    strategies = ('functional', 'line_first', 'sonority_process_first') + ('section_sequence',)
    if locked('composition_strategy') and value['composition_strategy'] not in strategies:
        raise ValueError('PROCEDURAL_STRATEGY')
    if locked('all_parts') and type(value['all_parts']) is not bool:
        raise ValueError('PROCEDURAL_ALL_PARTS_BOOL')
    if locked('meter') and (type(value['meter']) is not list or len(value['meter']) != 2 or any((type(n) is not int for n in value['meter'])) or (tuple(value['meter']) not in GROUPS)):
        raise ValueError('PROCEDURAL_METER_VALUE')
    if locked('beat_groups') and (type(value['beat_groups']) is not list or any((type(n) is not int for n in value['beat_groups']))):
        raise ValueError('PROCEDURAL_BEAT_GROUPS_VALUE')
    routes, exclusions = ({}, [])
    functional_routes = {}
    from score_data_generator.notation.score_formats import FIXED_SCORES
    from score_data_generator.notation.instrument_resources import dialogue_capable, tonal_surface_capable
    for family in (*FAMILIES, 'mixed_ensemble', 'wordless_vocal', *FIXED_SCORES):
        if locked('family') and value['family'] != family:
            continue
        route_selection = dict(policy_id=policy_for(family), logical_family=family)
        if locked('parts') and value['parts'] is not None:
            route_selection['parts'] = value['parts']
        instrument = value.get('instrument', missing)
        if state_selected and family == 'solo_pitched_wind_brass' and automatic(instrument) and ('parts' not in route_selection):
            name = choose([policy, seed, 'topology', 'instrument'], ('trumpet_bb', 'horn_f'))
            route_selection['parts'] = [dict(part_id='part_001', instrument_id=name, role='melody')]
        if not automatic(instrument):
            if family == 'solo_pitched_wind_brass':
                explicit = [dict(part_id='part_001', instrument_id=instrument, role='melody')]
                if 'parts' in route_selection and route_selection['parts'] != explicit:
                    continue
                route_selection['parts'] = explicit
            elif family in FIXED_SCORES:
                # An explicit instrument can name an exact single-player score.
                # A multi-player format still requires its complete roster.
                if FIXED_SCORES[family][0] != (instrument,):
                    continue
            elif {'grouped_piano': 'piano', 'fretted_guitar': 'guitar', 'pitched_marimba': 'marimba'}.get(family) != instrument:
                continue
        try:
            from score_data_generator.notation.instrument_resources import resolve_route
            route = resolve_route(family, seed=seed, parts=route_selection.get('parts'),
                                  ensemble=value.get('ensemble'), preset=value.get('preset'))
        except ValueError as exc:
            exclusions.append(dict(family=family, reason=str(exc)))
            continue
        if value.get('all_parts') is True and len(route.parts) <= 1:
            continue
        routes[family] = route
        # A seed can choose from a wider roster for line/field writing.
        # Keep a separate eligible roster for the functional draw only.
        if (family == 'wind_string_trio' and 'parts' not in route_selection
                and value.get('preset') is None and value.get('ensemble') is None
                and (not locked('composition_strategy') or value['composition_strategy']=='functional')):
            from score_data_generator.notation.register_plan import INSTRUMENTS as register_domain
            functional_routes[family] = resolve_route(family, seed=seed,
                                                       allowed_instruments=register_domain)
    eligible = []
    for family in routes:
        route = routes[family]
        surface_allowed = tonal_surface_capable(tuple(p.instrument_id for p in route.parts))
        for strategy in strategies:
            if locked('composition_strategy') and strategy != value['composition_strategy']:
                continue
            reasons = []
            if family == 'lead_sheet' and not locked('composition_strategy') and strategy != 'section_sequence':
                # Lead-sheet auto plans the source of the chord row before
                # presentation. Explicit open melodic organizations stay available.
                reasons.append('LEAD_AUTO_SECTION_HARMONY')
            if locked('surface_policy'):
                if (value['surface_policy'] not in ('strict_field', 'tonal_steps')
                        or not surface_allowed or strategy == 'functional' or 'ensemble_context' in value):
                    reasons.append('PHRASE_SURFACE_STRATEGY_CONTEXT')
                if (value['surface_policy'] == 'tonal_steps' and
                        (locked('composition_strategy') and strategy == 'sonority_process_first'
                         or isinstance(value.get('section_strategy_pattern'), list)
                         and 'sonority_process_first' in value['section_strategy_pattern'])):
                    reasons.append('EXPLICIT_SONORITY_FIELD_IS_STRICT')
            if ('phrase_interaction' in original_value and strategy != 'functional'
                    and not dialogue_capable(route, value.get('instrumental_polyphony') is not False)):
                reasons.append('PHRASE_INTERACTION_PITCHED_VOICES_REQUIRED')
            if 'section_strategy_pattern' in value and strategy != 'section_sequence':
                reasons.append('INSTRUMENTAL_SECTION_PATTERN_AUTHORITY')
            if value.get('instrumental_polyphony') is True and family not in ('fretted_guitar', 'pitched_marimba'):
                reasons.append('INSTRUMENTAL_POLYPHONY_CAPABILITY')
            if state_selected and (not any((p.instrument_id in BOWED_STRINGS | MUTED_BRASS for p in routes[family].parts))):
                reasons.append('SHARED_TECHNIQUE_STATE_NO_ELIGIBLE_RESOURCE')
            if ('ensemble_context' in value or 'ensemble_views' in value) and (family not in ('wind_string_trio', 'string_quartet', 'mixed_ensemble') or strategy == 'functional'):
                reasons.append('ENSEMBLE_CONTEXT_SHARED_MATERIAL_OWNER_REQUIRED')
            if strategy == 'functional':
                if locked('guitar_realization') and family != 'fretted_guitar':
                    reasons.append('GUITAR_REALIZATION_REQUIRES_GUITAR')
                if value.get('guitar_realization') == 'rhythm_chart' and 'phrase_interaction' in original_value:
                    reasons.append('FUNCTIONAL_DIALOGUE_REQUIRES_TWO_VOICES')
                from score_data_generator.notation.music_development import FLEXIBLE_FAMILIES
                if value.get('phrase_form') == 'evolving' and family not in FLEXIBLE_FAMILIES:
                    reasons.append('FUNCTIONAL_FORM_SCOPE')
                if 'phrase_interaction' in original_value and family not in ('grouped_piano', 'fretted_guitar'):
                    reasons.append('FUNCTIONAL_PHRASE_INTERACTION_TOPOLOGY')
                if 'occurrence_plan' in value:
                    # This conjunction belongs to the current resource-context
                    # owner. Exclude it before an automatic strategy draw;
                    # explicit functional attachment remains unconnected.
                    reasons.append('FUNCTIONAL_OCCURRENCE_ATTACHMENT_CONTEXT_REQUIRED')
                if 'key_changes' in value:
                    reasons.append('FUNCTIONAL_PUBLIC_KEY_CHANGES_AUTHORITY')
                if value.get('navigation', 'none') != 'none':
                    reasons.append('FUNCTIONAL_NAVIGATION_OWNER_UNCONNECTED')
                if state_selected:
                    reasons.append('FUNCTIONAL_TECHNIQUE_STATE_OWNER_UNCONNECTED')
                if family in ('mixed_ensemble', 'wordless_vocal', *FIXED_SCORES) or 'ensemble' in value:
                    reasons.append('FUNCTIONAL_HARMONY_RESOURCE_OWNER_REQUIRED')
                if 'instrumental_polyphony' in value or 'section_strategy_pattern' in value:
                    reasons.append('FUNCTIONAL_INSTRUMENTAL_AUTHORITY')
                if 'meter_timeline' in value:
                    reasons.append('FUNCTIONAL_NEW_METER_TIMELINE_SCOPE')
                if 'tuplet' in value:
                    reasons.append('FUNCTIONAL_TUPLET_COMPONENT_SCOPE')
                if value.get('expression') in ('sparse', 'normal', 'rich'):
                    reasons.append('FUNCTIONAL_CONTEXT_EXPRESSION_SCOPE')
                if family == 'wind_string_trio':
                    from score_data_generator.notation.register_plan import INSTRUMENTS as REGISTER_INSTRUMENTS
                    roster = functional_routes.get(family, route)
                    if any(p.instrument_id not in REGISTER_INSTRUMENTS for p in roster.parts):
                        reasons.append('FUNCTIONAL_REGISTER_INSTRUMENT_SCOPE')
                if locked('harmony') and value['harmony'] is None:
                    reasons.append('EXPLICIT_HARMONY_OFF')
                functional_meters = ([3, 4], [4, 4], [6, 8]) if family in ('grouped_piano', 'wind_string_trio') else ([4, 4], [6, 8])
                if locked('meter') and value['meter'] not in functional_meters:
                    reasons.append('FUNCTIONAL_METRIC_SCOPE')
                if locked('body_measures') and (type(value['body_measures']) is not int or value['body_measures'] not in range(8, 33, 4)):
                    reasons.append('FUNCTIONAL_LENGTH_SCOPE')
                if locked('primary_pages') and (type(value['primary_pages']) is not int or not 1 <= value['primary_pages'] <= 4):
                    reasons.append('FUNCTIONAL_DOCUMENT_SCOPE')
                if locked('phrase_form') and value['phrase_form'] not in FUNCTIONAL_FORMS:
                    reasons.append('FUNCTIONAL_FORM_SCOPE')
                if locked('beat_groups'):
                    meters = [value['meter']] if locked('meter') else functional_meters
                    if not any((tuple(m) in GROUPS and equal(value['beat_groups'], list(GROUPS[tuple(m)][0])) for m in meters)):
                        reasons.append('FUNCTIONAL_GROUP_SCOPE')
            else:
                if family not in (*PROCEDURAL_FAMILIES, 'fretted_guitar', 'mixed_chamber_six', 'mixed_ensemble', 'wordless_vocal', *FIXED_SCORES):
                    reasons.append('NONFUNCTIONAL_ADAPTER_UNCONNECTED')
                if value.get('all_parts') is True and family not in ('wind_string_trio', 'string_quartet') + ('mixed_ensemble', 'mixed_chamber_six'):
                    reasons.append('NONFUNCTIONAL_FULL_SCORE_SCOPE')
                for name in ('music_style', 'accompaniment', 'texture_palette', 'piano_inner_voice', 'piano_hand_plan', 'fingering_plan', 'stream_offsets', 'repetition_windows', 'time_controls', 'voicing_search_profile', 'guitar_realization'):
                    if locked(name) and (not name == 'time_controls'):
                        reasons.append('NONFUNCTIONAL_COMPONENT_SCOPE:' + name)
                for name, required in (('harmony', None), ('harmony_display', False), ('advanced_harmony', None), ('development', True), ('tempo_change', 'none')):
                    if name == 'harmony_display' and value.get(name) is True and family == 'lead_sheet' and strategy == 'section_sequence':
                        continue
                    if locked(name) and (not equal(value[name], required)) and (not (name == 'tempo_change' and value[name] in ('none', 'step'))):
                        reasons.append('NONFUNCTIONAL_AUTHORITY:' + name)
                if locked('phrase_form') and value['phrase_form'] not in PROCEDURAL_FORMS:
                    reasons.append('NONFUNCTIONAL_FORM_SCOPE')
                if locked('meter') and (type(value['meter']) is not list or not all((type(n) is int for n in value['meter'])) or tuple(value['meter']) not in GROUPS):
                    reasons.append('NONFUNCTIONAL_METRIC_SCOPE')
                if locked('body_measures') and (type(value['body_measures']) is not int or not
                        8 <= value['body_measures'] <= measure_limit(strategy, independent)):
                    reasons.append('NONFUNCTIONAL_LENGTH_SCOPE')
                if locked('primary_pages') and (type(value['primary_pages']) is not int or not 1 <= value['primary_pages'] <= 8):
                    reasons.append('NONFUNCTIONAL_DOCUMENT_SCOPE')
                if locked('beat_groups'):
                    meters = [value['meter']] if locked('meter') else [list(m) for m in GROUPS]
                    if not any((type(m) is list and tuple(m) in GROUPS and any((equal(value['beat_groups'], list(g)) for g in GROUPS[tuple(m)])) for m in meters)):
                        reasons.append('NONFUNCTIONAL_GROUP_SCOPE')
            if reasons:
                exclusions.append(dict(family=family, strategy=strategy, reasons=reasons))
            else:
                eligible.append((family, strategy))
    if not eligible:
        raise ValueError('PROCEDURAL_CAPABILITY_INTERSECTION_EMPTY:' + repr(exclusions))
    receipts.append(dict(field='capability_intersection', eligible=[list(row) for row in eligible], exclusions=exclusions, origin='before_strategy_draw'))
    strategy = pick('composition_strategy', tuple(dict.fromkeys((s for _, s in eligible))), 'organization')
    family = pick('family', tuple(dict.fromkeys((f for f, s in eligible if s == strategy))), 'topology')
    route = functional_routes.get(family, routes[family]) if strategy=='functional' else routes[family]
    if (family == 'string_quartet' and strategy == 'functional' and not locked('parts')
            and value.get('preset') is None and value.get('ensemble') is None):
        from score_data_generator.notation.instrument_resources import assign_lower_bowed_role
        route = assign_lower_bowed_role(route, seed)
    from score_data_generator.notation.music_complexity import CATEGORY_WEIGHTS, DIFFICULTIES, category_for_difficulty
    difficulty_explicit = locked('difficulty')
    if difficulty_explicit:
        grade = pick('difficulty', tuple(PROCEDURAL_DENSITIES), 'complexity')
        category = category_for_difficulty(grade)
    else:
        category = choose([policy, seed, 'complexity', 'category'],
            tuple(name for name, _ in CATEGORY_WEIGHTS),
            weights=tuple(weight for _, weight in CATEGORY_WEIGHTS))
        grade = choose([policy, seed, 'complexity', 'difficulty'], DIFFICULTIES[category])
        receipts.append(dict(field='difficulty', origin='auto', selected=grade,
            domain=list(DIFFICULTIES[category]), address=[policy, seed, 'complexity', 'difficulty']))
    value['difficulty'] = grade
    receipts.append(dict(field='complexity_target', origin='explicit_difficulty' if difficulty_explicit else 'weighted_auto',
        selected=category, difficulty=grade, weights=dict(CATEGORY_WEIGHTS),
        authority='notation.music_complexity; target before events, not a realized complexity score'))
    if strategy != 'functional' and family == 'solo_pitched_wind_brass':
        if not locked('parts') or value.get('parts') is None:
            from score_data_generator.notation.instrument_registry import INSTRUMENTS
            winds = tuple(name for name, spec in INSTRUMENTS.items() if spec[2] in ('woodwind', 'brass'))
            instrument = pick('instrument', ('trumpet_bb', 'horn_f') if state_selected else winds, 'topology')
            route = resolve(dict(policy_id=policy_for(family), logical_family=family, parts=[dict(part_id='part_001', instrument_id=instrument, role='melody')]))
        else:
            receipts.append(dict(field='instrument', origin='explicit_parts', selected=route.parts[0].instrument_id))
    if independent:
        ensemble_stream = (family, [[p.instrument_id, p.role] for p in route.parts])
    value['selection_mode'] = pick('selection_mode', MODES, 'selection_law')
    if strategy == 'functional':
        if 'occurrence_plan' in value:
            # Functional anchored expressions have a different required-target
            # authority. Do not silently reinterpret them as optional marks.
            raise ValueError('FUNCTIONAL_OCCURRENCE_ATTACHMENT_CONTEXT_REQUIRED')
        delegated = deepcopy(value)
        if ('phrase_interaction' in original_value or
                not locked('composition_strategy') and family in ('grouped_piano', 'fretted_guitar')
                and not any(locked(field) for field in ('harmony', 'accompaniment', 'guitar_realization',
                    'development', 'music_style', 'advanced_harmony', 'piano_hand_plan', 'fingering_plan'))
                and not value.get('repetition_windows')
                and (family != 'grouped_piano' or not locked('texture_palette')
                     or 'sustained_chords' in value['texture_palette'])):
            delegated['phrase_interaction'] = original_value.get('phrase_interaction', 'auto')
        delegated.pop('ensemble', None)
        delegated.pop('preset', None)
        delegated.pop('technique_state_plan', None)
        if family != 'grouped_piano':
            delegated['parts'] = [dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in route.parts]
        delegated.pop('policy_id', None)
        delegated.pop('composition_strategy', None)
        delegated['family'] = family
        delegated.pop('beat_groups', None)
        guitar_realization = delegated.pop('guitar_realization', 'auto')
        profile = delegated.pop('voicing_search_profile', missing)
        profile_origin = 'explicit'
        automatic_profile = profile is missing or profile == 'auto'
        if automatic_profile:
            profile = missing
        if family == 'solo_pitched_wind_brass' and (locked('instrument') or not locked('parts') or value.get('parts') is None):
            from score_data_generator.notation.instrument_registry import INSTRUMENTS
            from score_data_generator.notation.capability_routing import instrument_capabilities
            domain = tuple((name for name in INSTRUMENTS if 'wind_state' in instrument_capabilities(name, 'rhythm' if name in ('drumset', 'snare') else 'melody', 'part_001').capabilities))
            selected_instrument = pick('instrument', domain, 'topology')
            delegated.pop('instrument', None)
            delegated['parts'] = [dict(part_id='part_001', instrument_id=selected_instrument, role='melody')]
        delegated['body_measures'] = value['body_measures'] if locked('body_measures') else choose([policy, seed, 'structure', 'body_measures'], tuple(range(8, 33, 4)))
        receipts.append(dict(field='body_measures', scope='public_request',
            origin='explicit' if locked('body_measures') else 'auto',
            original=deepcopy(original_value.get('body_measures', 'OMITTED')),
            selected=delegated['body_measures'],
            **({} if locked('body_measures') else dict(domain=list(range(8, 33, 4)),
                address=[policy, seed, 'structure', 'body_measures']))))
        requested_pages = value['primary_pages'] if locked('primary_pages') else _body_pages(
            family, delegated['body_measures'], grade, functional=True)
        delegated['primary_pages'] = min(4, max(1, (delegated['body_measures'] + 7) // 8))
        receipts.append(dict(field='primary_pages', scope='public_request',
            origin='explicit' if locked('primary_pages') else 'derived',
            original=deepcopy(original_value.get('primary_pages', 'OMITTED')),
            selected=requested_pages, authority='document target; automatic target from body_measures'))
        if not locked('meter'):
            compatible = ([3, 4], [4, 4], [6, 8]) if family in ('grouped_piano', 'wind_string_trio') else ([4, 4], [6, 8])
            if locked('beat_groups'):
                compatible = tuple((m for m in compatible if equal(value['beat_groups'], list(GROUPS[tuple(m)][0]))))
            if not compatible:
                raise ValueError('PROCEDURAL_FUNCTIONAL_GROUP_INTERSECTION')
            meter_address = musical_address('rhythm', 'meter')
            delegated['meter'] = choose(meter_address, compatible)
            receipts.append(dict(field='meter', scope='public_request', origin='auto',
                original=deepcopy(original_value.get('meter', 'OMITTED')),
                selected=deepcopy(delegated['meter']), domain=deepcopy(compatible),
                address=meter_address))
        if not locked('time_controls') and (not locked('tempo_change')):
            delegated['tempo_change'] = 'none'
            receipts.append(dict(field='tempo_change', origin='auto_dependency', selected='none', domain=['none'], authority='functional meter timeline requires initial tempo without an explicit tempo timeline'))
        functional_route = resolve(dict(policy_id=policy_for(family), logical_family=family, **{'parts': delegated['parts']} if 'parts' in delegated else {}))
        resolved = resolve_functional_strategy(FunctionalIntent(seed, family,
            functional_route.parts if family != 'grouped_piano' else (), delegated,
            independent=independent))
        if family == 'fretted_guitar':
            from dataclasses import replace
            from .rule_request import with_eligible_harmonic_targets
            from score_data_generator.notation.harmonics import TARGET_POLICY
            resolved = replace(resolved, request=with_eligible_harmonic_targets(resolved.request))
            from .rule_request import with_procedural_guitar_chart
            resolved = replace(resolved, request=with_procedural_guitar_chart(resolved.request))
            receipts.append(dict(field='guitar_chart_domain', origin='versioned_common_dependency', selected='guitar-harmony-chart-v3', authority='actual finite string/fret/recipe/register domain'))
            if resolved.request['families'][0]['music'].get('techniques', {}).get('harmonics'):
                receipts.append(dict(field='harmonic_target_policy', origin='versioned_common_dependency', selected=TARGET_POLICY, authority='actual untied leaf within the reserved part and bar'))
        if family == 'fretted_guitar':
            from score_data_generator.notation.guitar_chart import REALIZATION_POLICY
            from score_data_generator.notation.guitar_realization import GOAL_POLICY as EVENT_REALIZATION
            music = resolved.request['families'][0]['music']
            if guitar_realization not in ('auto', 'phrase', 'rhythm_chart'):
                raise ValueError('AUTOMATIC_GUITAR_REALIZATION_SELECTION')
            chart = music['tablature']['harmony_chart']
            if guitar_realization == 'rhythm_chart':
                chart['kind'] = 'guitar_rhythm_chart'
            else:
                if 'instructions' in music['tablature']:
                    from score_data_generator.notation.guitar_instructions import AUTO_FINGER
                    music['tablature']['instructions']['policy_id'] = AUTO_FINGER
                chart.update(policy_id=REALIZATION_POLICY, kind='guitar_phrase_realization', event_realization=EVENT_REALIZATION)
                music['instrumentation']['policy_id'] = 'declarative-string-voices-v1'
                music['instrumentation']['parts'][0]['voice_count'] = 2
                music['views']['page_components'] = dict(policy_id='view-page-components-v1',
                    overrides=[dict(notation_representation='tablature',
                        components={'tab_rest_placement': {'policy_id': 'source-owned-tab-rest-lanes-v1'}})])
            variety = music['score_variation']
            if (variety.get('music_style') == 'tonal-instrumental-v1'
                    and variety.get('advanced_harmony') is None
                    and variety.get('variety', {}).get('development') is True):
                from score_data_generator.notation.guitar_surface import POLICY as SURFACE_POLICY
                chart['surface_realization'] = SURFACE_POLICY
                if guitar_realization != 'rhythm_chart':
                    from score_data_generator.notation.guitar_surface import JOINT_POLICY
                    chart['joint_selection'] = JOINT_POLICY
                receipts.append(dict(field='guitar_surface_realization', origin='versioned_common_dependency',
                    selected=SURFACE_POLICY, authority='prepared tie and stepwise resolution before events'))
            receipts.append(dict(field='guitar_realization', origin='explicit' if locked('guitar_realization') else 'auto_dependency', selected=deepcopy(chart), authority='structural shape and exact event/string realization'))
            if guitar_realization != 'rhythm_chart':
                music['page_layout']['slur_placement'] = {'policy_id': 'outer-voice-guitar-slur-v2'}
            music['views']['page_layout'] = deepcopy(music['page_layout'])
            music['views']['page_layout']['tab_harmonic_placement'] = {'policy_id': 'actual-outline-tab-harmonic-v1'}
            if guitar_realization != 'rhythm_chart':
                music['views']['page_layout']['tab_tie_placement'] = {'policy_id': 'source-owned-tab-tie-contour-v1'}
            receipts.append(dict(field='guitar_display', origin='versioned_common_dependency', selected=deepcopy(music['views']['page_layout']), authority='selected source-owned guitar outlines'))
            if guitar_realization != 'rhythm_chart':
                receipts.append(dict(field='guitar_tab_rest_placement', origin='versioned_common_dependency',
                    selected=deepcopy(music['views']['page_components']),
                    authority='existing source-owned two-voice TAB rest lanes; standard view unchanged'))
        variation = resolved.request['families'][0]['music']['score_variation']
        if family == 'solo_pitched_wind_brass' and variation.get('music_style') == 'tonal-instrumental-v1' and (variation.get('advanced_harmony') is None) and (variation.get('variety', {}).get('development') is True):
            from score_data_generator.notation.prepared_suspension import POLICY as PREPARED_POLICY
            variation['prepared_suspension_policy'] = PREPARED_POLICY
            receipts.append(dict(field='prepared_suspension_policy', origin='versioned_common_dependency', selected=PREPARED_POLICY, authority='actual solo register before tie/rhythm intent'))
        if automatic_profile:
            from score_data_generator.notation.score_variation import voice_rows
            selected_family = resolved.request['families'][0]
            if any((role in ('broken_chord', 'support') for _, role in voice_rows(selected_family['family'], selected_family['music']))):
                profile = 'role-history-exact-64k-v1'
                profile_origin = 'auto_dependency'
        if profile is not missing:
            if profile not in ('role-history-exact-16k-v1', 'role-history-exact-64k-v1'):
                raise ValueError('PROCEDURAL_VOICING_SEARCH_PROFILE')
            resolved.request['families'][0]['music']['score_variation']['voicing_search_profile'] = profile
            receipts.append(dict(field='voicing_search_profile', origin=profile_origin, selected=profile, authority='score_variation to constrained voicing owner'))
        return ResolvedMusicRequest(resolved.request,
            tuple(receipts) + _functional_receipts(resolved.choices, original_value, receipts),
            _view_presentation(family, resolved.presentation), resolved.presentation_seed, requested_pages, policy)
    # Keep the automatic page envelope. A locked extended line has
    # its own exact page and payload checks in print allocation.
    limit = measure_limit(strategy, independent) if locked('body_measures') else 32
    count = pick('body_measures', range(8, limit + 1), 'structure')
    meters = tuple((list(m) for m in GROUPS if not locked('beat_groups') or any((equal(value['beat_groups'], list(g)) for g in GROUPS[m]))))
    meter = pick('meter', meters, 'metric')
    groups = pick('beat_groups', tuple((list(g) for g in GROUPS[tuple(meter)])), 'metric')
    fifths = pick('concert_fifths', tuple(range(-3, 4)), 'signature')
    form = value.get('phrase_form', 'auto')
    if automatic(form):
        form = 'auto'
    if form != 'auto' and form not in PROCEDURAL_FORMS:
        raise ValueError('PROCEDURAL_FORM')
    receipts.append(dict(field='phrase_form', origin='auto_plan' if form == 'auto' else 'explicit', selected=form, authority='composition strategy section planner'))
    pages = value.get('primary_pages', 'auto')
    if pages == 'auto':
        pages = _body_pages(family, count, grade, functional=False, staves=len(route.parts))
    if type(pages) is not int or not 1 <= pages <= 8:
        raise ValueError('PROCEDURAL_PRIMARY_PAGES')
    receipts.append(dict(field='primary_pages', origin='explicit' if locked('primary_pages') else 'estimated_document', selected=pages))
    bpm = pick('quarter_bpm', (72, 84, 96, 108, 120), 'tempo')
    word = value.get('tempo_word', 'auto')
    if word == 'auto':
        word = {72: 'Andante', 84: 'Andante', 96: 'Moderato', 108: 'Moderato', 120: 'Allegro'}[bpm]
    if word is not None and (type(word) is not str or not word.strip()):
        raise ValueError('PROCEDURAL_TEMPO_WORD')
    page = dict(policy_id='printable-score-page-v1', profile='standard', length_mode='fixed', page_format='A4_portrait', raster_scale=40, exact_breaks=[])
    music = dict(composition={'policy_id': 'composable-music-v1'}, composition_strategy=dict(policy_id='instrumental-section-strategy-v1', strategy=strategy, beat_groups=groups, difficulty=grade, form=form), harmony=None, measure_counts=[count], page_counts=[1], meters=[meter], concert_fifths=[fifths], densities=[PROCEDURAL_DENSITIES[grade]], rest_plan='none', textures=['broken_chord_bass' if family == 'grouped_piano' else 'roles'], part_counts=[1 if family == 'grouped_piano' else len(route.parts)], page_layout=page, views=dict(part_indices=[], page_count=1, compress_rests=False, written_policy='written', parent_count=None), time_controls=[dict(kind='tempo', measure_index=1, beat_unit=4, beat_dots=0, bpm=bpm, **{'text': word} if word is not None else {})])
    from score_data_generator.notation.instrument_resources import POLICY as RESOURCE_POLICY
    if family in FIXED_SCORES:
        music['textures'] = [FIXED_SCORES[family][1]]
    if family == 'choir_satb_open':
        music['views']['compact_satb'] = True
    music['composition_strategy']['shared_resources'] = RESOURCE_POLICY
    music['composition_strategy']['selection_mode'] = value['selection_mode']
    if independent:
        music['composition_strategy']['development_scope'] = scope
    def select_opening():
        interaction = original_value.get('phrase_interaction', 'auto')
        music['composition_strategy']['phrase_interaction'] = interaction
        receipts.append(dict(field='phrase_interaction', origin='auto' if interaction == 'auto' else 'explicit',
            selected=interaction, scope='opening_phrase', authority='feasible musical placements'))

    if 'phrase_interaction' in original_value or (
            not locked('composition_strategy') and dialogue_capable(route, value.get('instrumental_polyphony') is True)):
        select_opening()
    if any(name in value for name in ('mode', 'minor_policy', 'key_changes')):
        from score_data_generator.notation.authority_boundaries import normalize_tonal_context
        mode = value.get('mode', 'major')
        minor = value.get('minor_policy', 'natural')
        context = normalize_tonal_context(dict(mode=mode, minor_policy=minor,
            key_changes=deepcopy(value.get('key_changes', []))))
        from score_data_generator.notation.tonal_context import validate_route
        validate_route({**context, 'tonal_context': {'policy_id':'tonal-sections-v3','modulations':[]}}, fifths, count)
        music['composition_strategy']['tonal_context'] = context
        receipts.append(dict(field='tonal_context', origin='explicit', selected=deepcopy(context),
            authority='existing key_changes values and contextual tonal spelling'))
    elif 'selection_mode' in value:
        # Organization is chosen before events, independently of complexity
        # and pitch preference. Open music retains no selected tonal contract.
        domain = ('major', 'minor') if value.get('surface_policy') == 'tonal_steps' else ('open', 'major', 'minor')
        context_address = [policy, seed, 'tonal_organization', 'context']
        organization = choose(context_address, domain)
        context = None
        if organization != 'open':
            from score_data_generator.notation.authority_boundaries import normalize_tonal_context
            minor = 'natural'
            if organization == 'minor':
                minor_domain = ('natural', 'harmonic', 'melodic')
                minor_address = [policy, seed, 'tonal_organization', 'minor_policy']
                minor = choose(minor_address, minor_domain)
                receipts.append(dict(field='minor_policy', origin='auto_tonal_context',
                    selected=minor, domain=minor_domain, address=minor_address))
            context = normalize_tonal_context(dict(mode=organization, minor_policy=minor,
                key_changes=[]))
            music['composition_strategy']['tonal_context'] = context
        receipts.append(dict(field='tonal_context', origin='auto', selected=deepcopy(context),
            organization=organization, domain=domain, address=context_address,
            authority='pre-event open or existing tonal context; no automatic modulation'))
    if tonal_surface_capable(tuple(p.instrument_id for p in route.parts)) and 'ensemble_context' not in value:
        strict = (locked('composition_strategy') and strategy == 'sonority_process_first'
            or isinstance(value.get('section_strategy_pattern'), list)
            and 'sonority_process_first' in value['section_strategy_pattern'])
        surface = value.get('surface_policy', 'tonal_steps' if
            not strict and 'tonal_context' in music['composition_strategy'] else 'strict_field')
        if surface == 'tonal_steps' or locked('surface_policy'):
            music['composition_strategy']['surface_policy'] = surface
        receipts.append(dict(field='surface_policy', origin='explicit' if locked('surface_policy') else 'derived',
            selected=surface, authority='explicit field, active tonal context and instrument capability'))
    if 'technique_state_plan' in value:
        from score_data_generator.notation.instrument_techniques import SHARED_STATE_POLICY, BOWED_STRINGS, MUTED_BRASS
        selected_state = value['technique_state_plan']
        if selected_state not in (False, None, SHARED_STATE_POLICY):
            raise ValueError('SHARED_TECHNIQUE_STATE_SELECTION')
        if selected_state is not False and selected_state is not None:
            if not any((p.instrument_id in BOWED_STRINGS | MUTED_BRASS for p in route.parts)):
                raise ValueError('SHARED_TECHNIQUE_STATE_NO_ELIGIBLE_RESOURCE')
            music['composition_strategy']['technique_state_plan'] = selected_state
            from score_data_generator.notation.technique_presentation import CORRIDOR_POLICY
            page['technique_text'] = {'policy_id': CORRIDOR_POLICY}
        receipts.append(dict(field='technique_state_plan', origin='explicit', selected=selected_state))
    poly_domain = (False,)
    if family in ('fretted_guitar', 'pitched_marimba'):
        poly_domain = (True,) if 'phrase_interaction' in original_value else (False, True)
    value['instrumental_polyphony'] = pick('instrumental_polyphony', poly_domain, 'topology')
    music['composition_strategy']['instrumental_polyphony'] = value['instrumental_polyphony']
    # Solo dialogue becomes eligible only after the polyphony draw.
    if (family in ('fretted_guitar', 'pitched_marimba') and value['instrumental_polyphony']
            and not locked('composition_strategy') and 'phrase_interaction' not in music['composition_strategy']):
        select_opening()
    if strategy == 'section_sequence':
        if locked('section_strategy_pattern'):
            from score_data_generator.notation.instrumental_strategy import check_selection
            check_selection({'strategy': strategy, 'section_strategy_pattern': value['section_strategy_pattern']})
            patterns = (value['section_strategy_pattern'],)
        elif independent:
            from score_data_generator.notation.instrumental_strategy import sample_organization
            # Resolve the next organization conditionally, without choosing a
            # whole prewritten cycle. Two distinct opening authorities ensure
            # that even the shortest variable form realizes a real transition.
            address = [policy, seed, 'organization', family,
                       [(p.instrument_id, p.role) for p in route.parts]]
            pattern = sample_organization(address, count, value['selection_mode'],
                                          seed, lead_sheet=family == 'lead_sheet')
            patterns = None
            receipts.append(dict(field='section_strategy_pattern', origin='conditional',
                                 selected=pattern, address=address))
        else:
            patterns = (['line_first', 'sonority_process_first'], ['sonority_process_first', 'line_first'],
                        ['line_first', 'sonority_process_first', 'sonority_process_first', 'line_first'],
                        ['functional', 'line_first', 'functional'], ['sonority_process_first', 'functional', 'sonority_process_first'],
                        ['functional', 'sonority_process_first'], ['line_first', 'functional'])
            if family == 'lead_sheet':
                # The shortest supported form has two sections. Admit only
                # cycles that will actually supply harmony within this horizon.
                patterns = tuple(pattern for pattern in patterns if 'functional' in pattern[:2])
        if patterns is not None:
            pattern = pick('section_strategy_pattern', patterns, 'organization')
        music['composition_strategy']['section_strategy_pattern'] = pattern
        if family == 'lead_sheet' and value.get('harmony_display') is True:
            if 'functional' not in pattern:
                raise ValueError('STAFFED_CHORD_SYMBOLS_REQUIRE_SOURCE_HARMONY')
            music['page_layout']['staffed_chord_symbols'] = True
            receipts.append(dict(field='harmony_display', origin='explicit', selected=True,
                authority='existing functional-section harmony labels on staffed lead view'))
    elif 'section_strategy_pattern' in value:
        raise ValueError('INSTRUMENTAL_SECTION_DUAL_AUTHORITY')
    timeline = value.get('meter_timeline', choose(musical_address('metric', 'timeline'),
        (None,) if category == 'simple' else (None, 'auto')))
    if timeline is not None:
        from score_data_generator.notation.composition_strategy import normalize as normalize_strategy
        music['composition_strategy']['meter_timeline'] = deepcopy(timeline)
        music['composition_strategy'] = normalize_strategy(music['composition_strategy'])
    receipts.append(dict(field='meter_timeline', origin='explicit' if 'meter_timeline' in value else 'auto', selected=deepcopy(timeline), authority='strategy metric plan before events'))
    music['composition_strategy']['tuplet'] = pick('tuplet',
        ('none',) if category == 'simple' and not locked('tuplet') else ('none', 'triplet'), 'rhythm')
    change = pick('tempo_change', ('none', 'step') if count == 8 else ('none',), 'tempo') if not locked('time_controls') else 'none'
    if locked('time_controls'):
        if locked('tempo_change') or locked('quarter_bpm') or locked('tempo_word'):
            raise ValueError('PROCEDURAL_TEMPO_DUAL_AUTHORITY')
        music['time_controls'] = deepcopy(value['time_controls'])
    elif change == 'step':
        music['time_controls'].append(dict(kind='tempo', measure_index=5, beat_unit=4, beat_dots=0, bpm=choose([policy, seed, 'tempo', 'step'], tuple((n for n in (72, 84, 96, 108, 120) if n != bpm))), text='Tempo II'))
    if len(music['time_controls']) > 1:
        music['tempo_timeline'] = {'policy_id': 'bar-boundary-tempo-v2'}
        page['tempo_presentation'] = dict(policy_id='bar-anchored-tempo-presentation-v1', content='text_and_metronome', horizontal_anchor='bar_start_or_staff_start', overrides=[])
    if value.get('all_parts') is True:
        music['views'].update(part_indices=list(range(1, len(route.parts) + 1)), bundle_policy=dict(policy_id='instrumental-all-parts-v2'))
    if family != 'grouped_piano' and family not in FIXED_SCORES:
        music['instrumentation'] = dict(policy_id='declarative-instruments-v1', preset='custom', parts=[dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in route.parts])
        if len(route.parts) > 1:
            from score_data_generator.notation.instrument_profiles import RESOURCE_PROFILE
            music['instrumentation']['range_profile'] = RESOURCE_PROFILE
            receipts.append(dict(field='range_profile', origin='derived', selected=RESOURCE_PROFILE,
                authority='selected instrumental resources; explicit declared ranges remain locked'))
        from score_data_generator.notation.part_labels import repeated_instrument_labels
        labels = repeated_instrument_labels(music['instrumentation']['parts'])
        if labels is not None:
            page['part_labels'] = labels
    if 'ensemble_context' in value:
        from score_data_generator.notation.ensemble_context import normalize as normalize_context
        from score_data_generator.notation.instrumentation import normalize_declaration
        music['ensemble_context'] = normalize_context(value['ensemble_context'], instrumentation=normalize_declaration(music['instrumentation']), measure_count=count)
        from score_data_generator.notation.technique_presentation import CORRIDOR_POLICY
        page['technique_text'] = {'policy_id': CORRIDOR_POLICY}
    if 'ensemble_views' in value:
        from score_data_generator.notation.ensemble_display import normalize_views
        music['views']['ensemble_views'] = normalize_views(value['ensemble_views'], music.get('ensemble_context'))
    if value.get('instrumental_polyphony', False):
        if family not in ('fretted_guitar', 'pitched_marimba'):
            raise ValueError('INSTRUMENTAL_POLYPHONY_CAPABILITY')
        music['instrumentation']['policy_id'] = 'bounded-instrumental-voices-v1'
        music['instrumentation']['parts'][0]['voice_count'] = 2
    if family == 'fretted_guitar':
        music['tablature'] = dict(policy_id='modern-string-tab-v2', chord_diagrams=False, parts=[dict(part_id=route.parts[0].part_id, capo_fret=0, max_fret=12)])
        music['views']['tab_part_indices'] = [1]
        if value.get('instrumental_polyphony', False):
            music['views']['page_components'] = dict(policy_id='view-page-components-v1', overrides=[dict(notation_representation='tablature', components={'tab_rest_placement': {'policy_id': 'source-owned-tab-rest-lanes-v1'}})])
    expression = value.get('expression', 'auto')
    if expression is True:
        expression = 'normal'
    if expression is None:
        expression = False
    if expression == 'auto':
        from score_data_generator.notation.music_complexity import for_difficulty
        expression = choose(musical_address('expression', 'density'),
            for_difficulty(grade).expression_domain)
    if expression is not False:
        from score_data_generator.notation.expression_plan import context_targets
        from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT
        from score_data_generator.notation.instrument_resources import group
        context_policy = RESOURCE_CONTEXT
        groups = {group(p.instrument_id) for p in route.parts}
        techniques = {'fermata:normal'}
        if scope == 'independent' and expression != 'sparse':
            # Opportunity only. The anchor owner checks the actual pickup,
            # intensity, detached release and clock before either attack.
            techniques.update(('articulation:marcato','articulation:staccatissimo'))
        if groups & {'wind', 'bowed', 'fretted', 'keyboard', 'vocal'}:
            techniques |= {'ornament:trill', 'ornament:mordent', 'ornament:turn'}
        if 'bowed' in groups:
            techniques |= {'articulation:upbow', 'articulation:downbow'}
        if 'wind' in groups:
            techniques.add('breath:comma')
        if 'keyboard' in groups:
            techniques.add('pedal:span')
        if 'struck_pitched' in groups:
            techniques.add('tremolo_single:measured')
        techniques = sorted(techniques)
        music['notation'] = dict(policy='common-pitched-notation-v1', targets=context_targets(expression, techniques, policy=context_policy), expression_plan=dict(policy_id=context_policy, density=expression, points=[], hairpins=[], technique_targets=techniques))
        from score_data_generator.notation.context_symbols import POLICY as SYMBOL_POLICY, VOCABULARY
        music['notation']['symbol_plan'] = dict(policy_id=SYMBOL_POLICY, density=expression, targets=list(VOCABULARY))
    receipts.append(dict(field='expression', origin='explicit' if locked('expression') else 'auto', selected=expression))
    if 'occurrence_plan' in value:
        from score_data_generator.notation.occurrences import normalize as normalize_occurrences
        occurrence = normalize_occurrences(value['occurrence_plan'], measure_count=count)
        notation = music.setdefault('notation', dict(policy='common-pitched-notation-v1', targets=[]))
        notation['occurrence_plan'] = occurrence
        notation['targets'] = sorted(set(notation['targets']) | {row['target'] for row in occurrence['occurrences']})
        receipts.append(dict(field='occurrence_plan', origin='explicit', selected=deepcopy(occurrence),
            authority='common attachment resources before optional expressions and symbols'))
    from score_data_generator.notation.strategy_navigation import select as select_navigation
    music['navigation'] = select_navigation(value.get('navigation', 'none'), count, seed)
    receipts.append(dict(field='navigation', origin='explicit' if 'navigation' in value else 'default', selected=music['navigation']))
    raw = dict(schema_version='sdg_generation_request', root_seed=seed, families=[dict(family=route.wire_family, count=1, music=music)])
    for key in ('capture', 'budgets'):
        if key in value:
            if type(value[key]) is not dict:
                raise ValueError('PROCEDURAL_OPERATIONAL_OBJECT:' + key)
            raw[key] = deepcopy(value[key])
    # This request first describes a logical score. Its physical page
    # allocation is a separate, later operation with its own exact bounds.
    # For an automatic long ensemble, the initial bar-count estimate can
    # still grow after resolving the actual onset grid. Record the physical
    # ceiling separately. An exact page request retains its original contract.
    cap = raw.get('budgets', {}).get('max_pages_per_parent')
    if type(cap) is int and pages > cap:
        raise ValueError('GENERATION_EXPANSION_BUDGET:max_pages_per_parent')
    from score_data_generator.notation.instrumental_strategy import print_page_limit
    physical_limit = print_page_limit(music['composition_strategy'], route.wire_family, count)
    estimate_only = (not locked('primary_pages') and not music['views']['part_indices']
                     and physical_limit > 8 and pages > 4)
    if type(cap) is int and (4 < cap == pages or estimate_only and pages < cap <= physical_limit):
        raw['budgets']['max_pages_per_parent'] = 4
        receipts.append(dict(field='max_pages_per_parent', origin='physical_document',
                             selected=cap, logical_limit=4,
                             **({'constraint': 'auto_ceiling'} if pages < cap else {})))
    ps = value.get('presentation_seed', integer([policy, seed, 'presentation'], 2 ** 63))
    if type(ps) is not int or not 0 <= ps < 2 ** 63:
        raise ValueError('PROCEDURAL_PRESENTATION_SEED')
    receipts.append(dict(field='instrument_route', origin='capability_owner', selected=[dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in route.parts]))
    presentation = value.get('presentation', 'auto')
    if presentation == 'auto':
        presentation = {}
    if type(presentation) is dict:
        presentation = deepcopy(presentation)
        presentation.setdefault('sustain_notation', {'policy_id': 'sequential-sustain-notation-v1'})
    presentation = _view_presentation(family, presentation)
    receipts.append(dict(field='shared_resources', origin='versioned_common_dependency', selected=music['composition_strategy']['shared_resources'], authority='actual profiles and resource plan before material cells'))
    return ResolvedMusicRequest(raw, tuple(receipts), presentation, ps, pages, policy)
