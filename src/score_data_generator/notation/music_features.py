"""Pure component resolution and identity for the explicit composable mode.

Existing component owners still validate and generate their own semantics.
This owner binds their order and the requested presentation without I/O.
"""
from score_data_generator.notation.variation_context import form_graph
from copy import deepcopy
from score_data_generator.contracts import canonical_sha256
from score_data_generator.contracts.request_context import attach_request_context

POLICY = "composable-music-v1"
DEFAULT_PRESENTATION = "tempo-above-harmony-v1"
COMPACT_PRESENTATION = "compact-tempo-harmony-v2"


def normalize_selector(value, *, canonical=False, display_explicit=False):
    fields = {"policy_id", "harmony_display_selection"} if canonical else {"policy_id"}
    if type(value) is not dict or set(value) != fields or value.get("policy_id") != POLICY:
        raise ValueError("COMPOSITION_SELECTOR_FIELDS_OR_POLICY")
    selection = value.get("harmony_display_selection") if canonical else (
        "explicit" if display_explicit else "default")
    if selection not in {"explicit", "default"}:
        raise ValueError("COMPOSITION_DISPLAY_SELECTION")
    return {"policy_id": POLICY, "harmony_display_selection": selection}


def resolve_presentation(intent):
    selector = normalize_selector(intent["composition"], canonical=True)
    selected = intent.get("page_layout", {}).get("text_lanes")
    if selected is not None and selected.get("policy_id") != COMPACT_PRESENTATION:
        raise ValueError("COMPOSITION_PRESENTATION_NOT_IMPLEMENTED")
    display = (intent.get('page_layout', {}).get('staffed_chord_symbols', False)
               if 'composition_strategy' in intent else intent["harmony"]["display"])
    if type(display) is not bool or not display and selector["harmony_display_selection"] != "explicit":
        raise ValueError("COMPOSITION_SYMBOLS_OFF_REQUIRES_EXPLICIT_FALSE")
    result = {"policy_id": COMPACT_PRESENTATION if selected is not None else DEFAULT_PRESENTATION,
        "selection": "explicit" if selected is not None else "default", "harmony_display": display,
        "harmony_display_selection": selector["harmony_display_selection"]}
    if 'harmony_chart' in intent.get('tablature', {}):
        result['guitar_chart'] = {k:intent['tablature']['harmony_chart'][k] for k in ('label_mode','diagram_measures')}
    if 'piano_hands' in intent.get('page_layout', {}):
        from .piano_hand_plan import print_policy
        result['piano_hands'] = print_policy({}, intent['page_layout']['piano_hands'])
    if 'fingering' in intent.get('page_layout', {}):
        from .fingering_plan import print_policy
        result['fingering'] = print_policy({}, intent['page_layout']['fingering'])
    if 'staff_clefs' in intent.get('page_layout', {}):
        from .register_reading import STAFF_CLEFS
        if intent['page_layout']['staff_clefs'] != STAFF_CLEFS:
            raise ValueError('STAFF_CLEF_POLICY')
        result['staff_clefs'] = STAFF_CLEFS
    if 'piano_engraving' in intent.get('page_layout', {}):
        from .piano_engraving import normalize
        result['piano_engraving'] = normalize(intent['page_layout']['piano_engraving'])
    if 'piano_display' in intent.get('page_layout', {}):
        from .piano_display import normalize
        result['piano_display'] = normalize(intent['page_layout']['piano_display'])
    if 'adaptive_staff_gap' in intent.get('page_layout', {}):
        from .adaptive_staff_gap import normalize
        result['adaptive_staff_gap'] = normalize(intent['page_layout']['adaptive_staff_gap'])
    if 'ossia_plan' in intent:
        from .ossia import display_policy, default_display
        result['ossia'] = display_policy(intent.get('page_layout', {}).get('ossia')
            or default_display(intent['ossia_plan']), intent['ossia_plan'])
    elif 'ossia' in intent.get('page_layout', {}):
        raise ValueError('OSSIA_DISPLAY_SOURCE_REQUIRED')
    return result


def piano_display_base_intent(intent):
    """Remove only the outer display selection; all music choices stay exact."""
    base = deepcopy(intent)
    if 'page_layout' in base:
        base['page_layout'].pop('piano_display', None)
    return base


def piano_hand_base_intent(intent):
    """Recover the unchanged music selection before its explicit hand annotation."""
    base = deepcopy(intent)
    base.pop('piano_hand_plan', None)
    if 'page_layout' in base:
        base['page_layout'].pop('piano_hands', None)
    return base


def fingering_base_intent(intent):
    """Keep the original hand annotation while removing only selected fingers."""
    base = deepcopy(intent)
    base.pop('fingering_plan', None)
    if 'page_layout' in base:
        base['page_layout'].pop('fingering', None)
    return base


def fingering_music_key(origin_music_content_key, selection):
    from .fingering_plan import POLICY as FINGER_POLICY, normalize
    if (type(origin_music_content_key) is not str or len(origin_music_content_key) != 64
            or any(c not in '0123456789abcdef' for c in origin_music_content_key)):
        raise ValueError('FINGERING_ORIGIN_MUSIC_KEY')
    return canonical_sha256({'policy_id': FINGER_POLICY,
        'origin_music_content_key': origin_music_content_key, 'selection': normalize(selection)})


def fingering_source_identity(music_content_key, piano_hands=None, fingering=None):
    from .piano_hand_plan import print_policy as hand_print
    from .fingering_plan import print_policy as finger_print
    if (type(music_content_key) is not str or len(music_content_key) != 64
            or any(c not in '0123456789abcdef' for c in music_content_key)):
        raise ValueError('FINGERING_MUSIC_KEY')
    key = canonical_sha256({'policy_id': 'hand-fingering-source-v1',
        'music_content_key': music_content_key, 'piano_hands': hand_print({}, piano_hands),
        'fingering': finger_print({}, fingering)})
    return 'composition-' + key[:24]


def piano_hand_music_key(origin_music_content_key, selection):
    from .piano_hand_plan import POLICY as HAND_POLICY, normalize
    if (type(origin_music_content_key) is not str or len(origin_music_content_key) != 64
            or any(c not in '0123456789abcdef' for c in origin_music_content_key)):
        raise ValueError('PIANO_HAND_ORIGIN_MUSIC_KEY')
    return canonical_sha256({'policy_id': HAND_POLICY,
        'origin_music_content_key': origin_music_content_key, 'selection': normalize(selection)})


def piano_hand_source_identity(music_content_key, piano_hands=None):
    """Give a displayed hand derivative its own document identity, without music RNG."""
    from .piano_hand_plan import print_policy
    if (type(music_content_key) is not str or len(music_content_key) != 64
            or any(c not in '0123456789abcdef' for c in music_content_key)):
        raise ValueError('PIANO_HAND_MUSIC_KEY')
    key = canonical_sha256({'policy_id': 'piano-hand-source-v1',
        'music_content_key': music_content_key, 'piano_hands': print_policy({}, piano_hands)})
    return 'composition-' + key[:24]


def check_scope(family, intent):
    """Validate each explicit selection before allocating its owners."""
    if 'staff_clefs' in intent.get('page_layout', {}):
        if (family != 'ensemble_score_bounded' or not ('score_variation' in intent or 'composition_strategy' in intent)
                or any(k in intent for k in ('ossia_plan','ensemble_context','rhythm_slash'))):
            raise ValueError('STAFF_CLEF_CONTEXT')
    if 'composition_strategy' in intent:
        from .composition_strategy import validate_intent
        validate_intent(intent, family)
        if intent['composition_strategy']['policy_id'] in ('instrumental-section-strategy-v1',):
            from .adaptive_staff_gap import check_context as gap
            from .piano_engraving import check_context as engraving
            from .piano_display import check_context as display
            gap(family, intent)
            engraving(family, intent)
            display(family, intent)
        resolve_presentation(intent)
        return
    from .adaptive_staff_gap import check_context as check_gap
    check_gap(family, intent)
    from .piano_engraving import check_context
    check_context(family, intent)
    from .piano_display import check_context as check_display
    check_display(family, intent)
    if 'fingering_plan' in intent:
        from .fingering_plan import normalize
        normalize(intent['fingering_plan'])
        if 'piano_hand_plan' not in intent:
            raise ValueError('FINGERING_PLAN_EXPLICIT_HAND_REQUIRED')
        check_scope(family, fingering_base_intent(intent))
        return
    if 'piano_hand_plan' in intent:
        from .piano_hand_plan import normalize
        normalize(intent['piano_hand_plan'])
        poly = intent.get('polyphony', {})
        if type(poly) is not dict:
            raise ValueError('PIANO_HAND_PLAN_COMPOSITION_SCOPE')
        sustained = poly.get('policy_id') == 'sustained-piano-polyphony-v3'
        if family != 'piano_grand_staff' or intent.get('part_count') != 1 or type(intent.get('measure_count')) is not int or (not 4 <= intent['measure_count'] <= 64) or (sustained and (intent['measure_count'] != 8 or poly.get('piano_voice_count') not in (3, 4))) or (not sustained and poly.get('piano_voice_count') not in ((3, 4) if poly.get('policy_id') == 'planned-piano-textures-v3' else (3,))) or any((key in intent for key in ('instrumentation', 'tablature', 'rhythm_slash'))):
            raise ValueError('PIANO_HAND_PLAN_COMPOSITION_SCOPE')
        check_scope(family, piano_hand_base_intent(intent))
        return
    if 'score_variation' in intent:
        from .score_variation import normalize
        normalize(intent['score_variation'])
        from .developed_bass import selected as developed
        if form_graph(intent['score_variation']) and intent.get('harmony', {}).get('policy_id') != 'structured-harmony-timeline-v1':
            raise ValueError('CONTROLLED_FORM_TIMED_HARMONY_REQUIRED')
        if developed(intent['score_variation']) and (any((v.get('behavior') == 'chordal_bass' for v in intent.get('pitch_motion', {}).get('voices', []))) or intent.get('voicing', {}).get('passing', {}).get('windows')):
            raise ValueError('DEVELOPED_BASS_DUPLICATE_AUTHORITY')
    if any(('octave_policy' in (e.get('bass') or {}) for e in intent.get('harmony', {}).get('events', []))):
        from .developed_bass import octave_selected as developed
        if not developed(intent.get('score_variation')):
            raise ValueError('AUTOMATIC_BASS_REQUIRES_CONTROLLED_VARIATION_V2')
    from .register_plan import INSTRUMENTATION as REGISTER_INSTRUMENTATION
    if 'register_plan' in intent:
        from .register_plan import check_context
        check_context(family, intent)
    elif intent.get('instrumentation', {}).get('policy_id') == REGISTER_INSTRUMENTATION:
        raise ValueError('REGISTER_PLAN_SELECTION_REQUIRED')
    normalize_selector(intent['composition'], canonical=True)
    if 'rhythm_slash' in intent:
        from .rhythm_slash import normalize_policy
        normalize_policy(intent['rhythm_slash'], intent['measure_count'])
        if family not in {'lead_sheet', 'piano_grand_staff'}:
            raise ValueError('RHYTHM_SLASH_COMPOSITION_FAMILY')
        check_scope(family, rhythm_slash_base_intent(intent))
        return
    from .beat_repeats import selected_v2 as beat_v2, check_context as check_beat
    if beat_v2(intent.get('beat_repeats')):
        check_beat(family, intent)
        if family == 'lead_sheet':
            resolve_presentation(intent)
            return
    from .constrained_voicing import selected as constrained, check_context as constrained_context
    if constrained(intent.get('voicing')):
        constrained_context(family, intent)
        return
    from .metric_rhythm import selected as metric_selected, check_context as check_metric_context
    if metric_selected(intent):
        check_metric_context(family, intent)
        return
    tonal = 'tonal_context' in intent.get('grammar', {})
    if tonal:
        from .tonal_context import check_context as check_tonal_context
        check_tonal_context(family, intent)
    if 'phrase_distribution' in intent:
        from .phrase_distribution import check_context
        check_context(family, intent)
    if 'pitch_motion' in intent:
        from .pitch_motion import check_context
        check_context(family, intent)
    from .part_rhythm import selected as part_selected, check_context as check_parts
    if part_selected(intent):
        check_parts(family, intent)
        return
    from .phrase_piano import selected as phrase_piano, check_context as check_phrase_piano
    if phrase_piano(intent):
        check_phrase_piano(family, intent)
        resolve_presentation(intent)
        return
    from .harmony_response import selected as response_selected, check_context as check_response_context
    response = response_selected(intent)
    check_response_context(family, intent)
    from .meter_timeline import selected, GROUPED_METERS
    grouped = selected(intent)
    c1_policy = 'role-aware-phrase-continuity-v3' if grouped else 'role-aware-phrase-continuity-v1'
    accompaniment = 'grouped-piano-accompaniment-v1' if grouped else 'piano-accompaniment-patterns-v1'
    if 'voicing' in intent:
        from .voicing import normalize_policy
        normalize_policy(intent['voicing'], intent['harmony'])
        if not grouped or family != 'piano_grand_staff' or 'piano_layout' in intent or (intent.get('polyphony', {}).get('policy_id') != 'grouped-piano-accompaniment-v2') or (intent['polyphony'].get('chord_size') != 4) or (intent.get('grammar', {}).get('continuity', {}).get('register_radius') != 12):
            raise ValueError('VOICING_COMPONENT_CONTEXT')
        accompaniment = 'grouped-piano-accompaniment-v2'
    if 'harmony_bass' in intent:
        from .harmony_bass import normalize_policy
        normalize_policy(intent['harmony_bass'], intent['harmony'])
        if family != 'piano_grand_staff' or intent.get('grammar', {}).get('continuity', {}).get('policy_id') != c1_policy or intent.get('grammar', {}).get('continuity', {}).get('register_radius') != 12 or (intent.get('polyphony', {}).get('policy_id') != accompaniment) or (intent['polyphony'].get('piano_voice_count') != 3):
            raise ValueError('HARMONY_BASS_COMPOSABLE_PLANNED_PIANO_REQUIRED')
    if family not in {'lead_sheet', 'piano_vocal', 'piano_grand_staff'}:
        raise ValueError('COMPOSITION_FAMILY_NOT_IMPLEMENTED')
    page = intent.get('page_layout', {})
    if (intent['meter_count'], intent['meter_unit']) not in (GROUPED_METERS if grouped else ((4, 4),)) or (grouped and family != 'piano_grand_staff') or type(intent['measure_count']) is not int or (not 4 <= intent['measure_count'] <= 8) or (intent['page_count'] != 1) or (intent['register_profile'] != 'normal') or (intent['navigation'] != 'none') or (intent['rest_plan'] != 'none') or (page.get('policy_id') != 'printable-score-page-v1') or (page.get('profile') != 'standard') or (page.get('page_format') != 'A4_portrait') or (page.get('length_mode') != 'fixed') or ('part_labels' in page) or any((k in intent for k in ('instrumentation', 'tablature', 'techniques', 'rhythm_section', 'repedal', 'measure_repeats', 'beat_repeats', 'ensemble_interaction'))):
        raise ValueError('COMPOSITION_CLOSED_FRAME_OR_COMPONENT_SCOPE')
    if 'notation' in intent:
        from .composable_expressions import check_context as check_expressions
        check_expressions(family, intent)
    controls = intent['time_controls']
    if 'tempo_timeline' in intent:
        from .tempo_timeline import normalize_policy, check_controls
        normalize_policy(intent['tempo_timeline'])
        if family != 'piano_grand_staff' or not grouped:
            raise ValueError('TEMPO_TIMELINE_GROUPED_COMPOSABLE_PIANO_REQUIRED')
        check_controls(controls, intent['measure_count'], intent['tempo_timeline'], meter=(intent['meter_count'], intent['meter_unit']))
        from .document_presentation import validate_tempo_request
        validate_tempo_request(page, controls, intent['tempo_timeline'])
    elif len(controls) != 1 or any((controls[0].get(k) != v for k, v in {'kind': 'tempo', 'measure_index': 1, 'onset': [0, 1], 'scope': 'global', 'part_id': None, 'placement': 'above', **({} if grouped else {'beat_unit': 4, 'beat_dots': 0})}.items())) or (grouped and (controls[0].get('beat_unit'), controls[0].get('beat_dots')) not in {(4, 0), (8, 0), (4, 1)}) or (type(controls[0].get('bpm')) is not int) or (controls[0]['bpm'] <= 0):
        raise ValueError('COMPOSITION_INITIAL_QUARTER_TEMPO_REQUIRED')
    grammar, poly = (intent.get('grammar'), intent.get('polyphony'))
    if 'piano_layout' in intent:
        from score_data_generator.notation.piano_layout import normalize_policy
        normalize_policy(intent['piano_layout'])
        continuity = grammar.get('continuity', {}) if type(grammar) is dict else {}
        if family != 'piano_grand_staff' or type(poly) is not dict or poly.get('policy_id') != accompaniment or (poly.get('piano_voice_count') != 3) or (poly.get('chord_size') != 3) or (continuity.get('policy_id') != c1_policy) or (continuity.get('register_radius') != 12) or (continuity.get('phrase_measures') not in {2, 4}):
            raise attach_request_context(ValueError('COMPOSITION_PIANO_HAND_DEPENDENCY_OR_SCOPE'), request_path='piano_layout', owner='notation.music_features.check_scope', dependencies=[{'request_path': 'grammar.continuity', 'required_by_path': 'piano_layout', 'policy_id': c1_policy, 'register_radius': 12, 'phrase_measures': [2, 4], 'state': 'CONFLICTING_OR_MISSING_SELECTION'}, {'request_path': 'polyphony', 'required_by_path': 'piano_layout', 'policy_id': accompaniment, 'state': 'REQUIRED'}])
    if grammar is not None and grammar.get('mode') == 'minor' and (not tonal):
        from .composable_minor import check_context as check_minor_context
        check_minor_context(family, intent)
    if grammar is not None and (grammar.get('mode') != 'major' and grammar.get('mode') != 'minor' or grammar.get('rhythm_targets') or grammar.get('pickup_duration') is not None or (grammar.get('key_changes') and (not tonal)) or grammar.get('midbar_clef') or any((k in grammar for k in (('nested_tuplet', 'mixed_tuplet', 'tuplet_presentation') if grouped else ('meter_timeline', 'nested_tuplet', 'mixed_tuplet', 'tuplet_presentation'))))):
        raise ValueError('COMPOSITION_GRAMMAR_SCOPE')
    expected = {'lead_sheet': (1, 0, 'melody_harmony'), 'piano_vocal': (2, 1, 'broken_chord_bass'), 'piano_grand_staff': (1, 0, 'broken_chord_bass')}[family]
    if (intent['part_count'], 0, intent['texture']) != expected:
        raise ValueError('COMPOSITION_TOPOLOGY_SCOPE')
    if family == 'piano_vocal' and (grammar is not None or poly is not None):
        raise ValueError('COMPOSITION_PIANO_VOCAL_PLANNING_NOT_IMPLEMENTED')
    if family == 'lead_sheet' and poly is not None:
        raise ValueError('COMPOSITION_LEAD_POLYPHONY_NOT_IMPLEMENTED')
    if family == 'piano_grand_staff' and (grammar is None or 'continuity' not in grammar or poly is None or (poly.get('policy_id') != accompaniment)):
        raise ValueError('DEPENDENCY_MISSING:composition.piano:C1+A1+planned-grammar')
    harmony = intent['harmony']
    h3 = harmony.get('policy_id') == 'structured-harmony-extensions-v1'
    if family == 'lead_sheet' and grammar is not None and h3:
        raise ValueError('COMPOSITION_LEAD_PLANNED_H3_NOT_IMPLEMENTED')
    if family == 'piano_vocal' and harmony.get('policy_id') not in {'structured-harmony-v1', 'structured-harmony-extensions-v1'}:
        raise ValueError('COMPOSITION_PIANO_VOCAL_STRUCTURED_HARMONY_REQUIRED')
    if h3 and harmony.get('slash_bass') is not False and (family != 'piano_grand_staff'):
        raise ValueError('COMPOSITION_H3_SLASH_BASS_NOT_IMPLEMENTED')
    if h3 and grammar is not None and (grammar.get('continuity', {}).get('policy_id') != c1_policy or grammar.get('continuity', {}).get('register_radius') != 12):
        field = 'policy_id' if grammar.get('continuity', {}).get('policy_id') != c1_policy else 'register_radius'
        raise attach_request_context(ValueError('PLANNED_EXTENSION_CONTINUITY_CONTEXT'), request_path='grammar.continuity.' + field, owner='notation.music_features.check_scope', dependencies=[{'request_path': 'grammar.continuity', 'required_by_path': 'harmony', 'policy_id': c1_policy, 'register_radius': 12, 'state': 'CONFLICTING_SELECTION'}])
    if not response and grammar is not None and any((s.get('kind') == 'no_chord' for s in harmony.get('symbols', ()))):
        raise ValueError('COMPOSITION_PLANNED_NO_CHORD_NOT_IMPLEMENTED')
    resolve_presentation(intent)


def resolved_music(intent, family):
    check_scope(family, intent)
    if 'composition_strategy' in intent:
        from .composition_strategy import stages
        rows = stages(intent)
        return {'stages': rows, 'binding_sha256': canonical_sha256(rows)}
    grammar, poly = intent.get("grammar"), intent.get("polyphony")
    from .meter_timeline import selected
    grouped = selected(intent)
    metric = ["metric_context"] if grouped else []
    rows = []
    def stage(identity, algorithm, owner, requires, produces):
        rows.append(dict(stage_id=identity, algorithm=algorithm, owner=owner,
            requires=list(requires), produces=list(produces)))
    stage("frame", "musical-role-phrase-v1", "composition.musical_score", [], ["frame", "topology"])
    resource_profile = intent.get('instrumentation', {}).get('range_profile')
    resource_domains = []
    if resource_profile is not None:
        resource_domains = ['selected_instrument_domains']
        stage('instrument_register_profile', resource_profile, 'notation.instrumentation',
            ['frame', 'topology'], resource_domains)
    ensemble = ['player_instrument_state', 'subgroup_activity'] if 'ensemble_context' in intent else []
    if ensemble:
        from .ensemble_context import normalize
        normalize(intent['ensemble_context'], instrumentation=intent.get('instrumentation'), measure_count=intent['measure_count'])
        stage('ensemble_context', intent['ensemble_context']['policy_id'], 'composition.ensemble_context',
            ['frame', 'topology'], ensemble)
    controlled = ['controlled_component_plan'] if 'score_variation' in intent else []
    if controlled:
        stage('score_variation', intent['score_variation']['policy_id'], 'notation.score_variation',
            ['frame', 'topology'], controlled)
        from .selection_law import mode_for, REVISION as SELECTION_REVISION
        if mode_for(intent['score_variation']) is not None:
            stage('musical_selection', SELECTION_REVISION, 'notation.selection_law',
                list(controlled), ['musical_selection_laws'])
    if grouped:
        stage("meter", grammar["meter_timeline"]["policy_id"], "notation.meter_timeline",
            ["frame"], ["metric_context"])
    if "tempo_timeline" in intent:
        stage("tempo_timeline", intent["tempo_timeline"]["policy_id"], "notation.tempo_timeline",
            ["frame"] + metric, ["tempo_intervals"])
    tonal = grammar is not None and "tonal_context" in grammar
    context = ["pitched_state"] if grammar and ("state_context" in grammar or tonal) else []
    if tonal:
        stage("tonal_context", grammar["tonal_context"]["policy_id"], "composition.state_context",
            ["topology", "frame"], context)
    elif context:
        stage("state_context", grammar["state_context"]["policy_id"], "composition.state_context",
            ["frame", "topology"], context)
    from .measure_repeats import selected_v2,V2_ALGORITHM
    repeat_blocks=['repeat_blocks'] if selected_v2(intent.get('measure_repeats')) else []
    if repeat_blocks:
        stage('measure_repeats',V2_ALGORITHM,'composition.repeat_allocation',
            ['frame','topology']+context,repeat_blocks)
    stage("harmony", 'structured-harmony-timeline-v1' if intent['harmony'].get('policy_id') == 'structured-harmony-timeline-v1' else "planned-structured-harmony-v1" if grammar and "policy_id" in intent["harmony"] else
        intent["harmony"].get("policy_id", "concert-basic-latin-v1"),
        "composition.planned_grammar" if grammar else "composition.musical_grammar",
        ["frame", "topology"] + metric + context + repeat_blocks, ["harmony_intervals"])
    bass = ['bass_targets'] if 'harmony_bass' in intent else []
    if bass:
        stage('harmony_bass', intent['harmony_bass']['policy_id'], 'composition.planned_grammar',
            ['harmony_intervals'], bass)
    from .part_rhythm import selected as part_selected, POLICY as PART_RHYTHM
    part_rhythm = part_selected(intent)
    section = ['section_plan'] if grammar and 'section_form' in grammar else []
    if section:
        stage('section_form', grammar['section_form']['policy_id'], 'notation.sectional_form',
            ['frame', 'harmony_intervals'] + controlled, section)
    from .music_development import sentence_selected, SENTENCE_ALGORITHM
    sentence = []
    if sentence_selected(intent.get('score_variation')):
        sentence = ['phrase_activity', 'rhythm_materials']
        stage('sentence_material', SENTENCE_ALGORITHM, 'notation.music_development',
            ['frame', 'topology', 'harmony_intervals', 'musical_selection_laws'] + section + controlled, sentence)
        from .pulse_plan import selected as pulse_selected, ALGORITHM as PULSE_ALGORITHM
        if pulse_selected(intent['score_variation']):
            stage('phrase_pulses', PULSE_ALGORITHM, 'notation.pulse_plan',
                ['phrase_activity', 'rhythm_materials', 'harmony_intervals'], ['group_intents'])
            sentence = [*sentence, 'group_intents']
            if intent['score_variation']['sampling']['logical_family'] in (
                    'grouped_piano','wind_string_trio','string_quartet','solo_pitched_wind_brass'):
                from .surface_motion import ALGORITHM as SURFACE_MOTION, ANCHOR_ALGORITHM
                from .tonal_grammar import selected as tonal_selected
                algorithm = ANCHOR_ALGORITHM if tonal_selected(intent['score_variation']) else SURFACE_MOTION
                stage('surface_motion', algorithm, 'notation.surface_motion',
                      ['group_intents','harmony_intervals'], ['surface_intervals'])
                sentence = [*sentence,'surface_intervals']
            from .accompaniment_patterns import local_texture_selected
            if (intent['score_variation']['sampling']['logical_family'] == 'grouped_piano'
                    and local_texture_selected(intent['score_variation'])):
                stage('phrase_figures', 'timed-chord-lane-subdivisions', 'notation.phrase_figures',
                      ['group_intents','harmony_intervals'], ['chord_lane_clocks'])
                sentence = [*sentence,'chord_lane_clocks']
        sampling = intent['score_variation'].get('sampling', {})
        if (sampling.get('logical_family') == 'grouped_piano' and
                sampling.get('variety', {}).get('phrase_interaction') in ('held_answer', 'handoff', 'auto')):
            stage('answer_material', 'joint-phrase-entry-and-structural-arrival', 'notation.functional_dialogue',
                ['rhythm_materials', 'harmony_intervals'], ['response_ending'])
            sentence = [*sentence, 'response_ending']
    if "phrase_distribution" in intent:
        stage("phrase_distribution", intent["phrase_distribution"]["policy_id"], "notation.phrase_distribution",
            ["frame", "harmony_intervals"], ["role_section_plan"])
    if grammar and "phrase_variation" in grammar:
        from .rule_sampling import selected as sampled
        plan_key = ("metered-rapid-gestures" if sampled(intent.get('score_variation'))
                    else "phrase-variation-v1")
        stage("phrase_variation", plan_key, "notation.phrase_variation",
            ["frame", "harmony_intervals"], ["phrase_sections", "variation_cells"])
    from .part_silence import selection as silence_selection, POLICY as SILENCE_POLICY
    silence=silence_selection(intent)
    if silence is not None:
        stage('part_silence',SILENCE_POLICY,'composition.planned_grammar',['frame'],['complete_bar_activity'])
    stage("rhythm", grammar["metric_rhythm"]["policy_id"] if grammar and "metric_rhythm" in grammar else grammar["part_rhythm_plan"]["policy_id"] if part_rhythm else "planned-tonal-rhythm-v1" if grammar else "musical-role-phrase-v1",
        "composition.part_rhythm" if part_rhythm else "composition.planned_grammar" if grammar else "composition.musical_grammar",
        ["frame", "harmony_intervals"] + metric + (['complete_bar_activity'] if silence is not None else []) + repeat_blocks
        + (['role_section_plan'] if 'phrase_distribution' in intent else []) + section + controlled + ensemble + sentence, ["rhythm_cells"])
    from .beat_repeats import selected_v2 as beat_v2, V2_ALGORITHM as BEAT_ALGORITHM
    beat_cells = ['repeat_cells'] if beat_v2(intent.get('beat_repeats')) else []
    if beat_cells:
        stage('beat_repeats', BEAT_ALGORITHM, 'composition.repeat_allocation',
            ['frame','topology','harmony_intervals','rhythm_cells'] + metric, beat_cells)
    if poly:
        stage("accompaniment", poly["policy_id"], "composition.polyphony", ["rhythm_cells"] + controlled, ["accompaniment_cells"])
    from .harmony_response import selected as response_selected, POLICY as RESPONSE_POLICY
    if response_selected(intent):
        stage("harmony_response", RESPONSE_POLICY, "composition.planned_grammar",
            ["harmony_intervals", "accompaniment_cells"], ["harmonic_activity"])
    activity = ["harmonic_activity"] if response_selected(intent) else []
    if grammar and intent["harmony"].get("policy_id") == "structured-harmony-extensions-v1":
        stage("extensions", "grouped-planned-extension-reservations-v1" if grouped else
            "planned-extension-reservations-v1", "composition.planned_extensions",
            (["harmony_intervals", "rhythm_cells", "accompaniment_cells"] if poly else
            ["harmony_intervals", "rhythm_cells"]) + metric + activity, ["extension_obligations"])
    elif intent["harmony"].get("policy_id") == "structured-harmony-extensions-v1":
        from score_data_generator.notation.structured_harmony import ATTACK_ALGORITHM
        stage("extensions", ATTACK_ALGORITHM, "composition.structured_harmony",
            ["harmony_intervals", "rhythm_cells"], ["extension_obligations"])
    from .developed_bass import joint_members_selected, JOINT_MEMBER_ALGORITHM
    joint_bass = []
    if (intent.get('voicing', {}).get('policy_id') == 'constrained-spelled-voicing-v2'
            and joint_members_selected(intent.get('score_variation'))):
        joint_bass = ['joint_bass_member_domains']
        stage('joint_bass_members', JOINT_MEMBER_ALGORITHM, 'notation.developed_bass',
            ['rhythm_cells', 'harmony_intervals', 'topology'] + controlled, joint_bass)
    register = ['register_windows'] if 'register_plan' in intent else []
    if register:
        from .register_feasibility import selected as timed_register, ALGORITHM as TIMED_REGISTER
        register_algorithm = (TIMED_REGISTER if timed_register(intent.get('instrumentation'),
            intent.get('voicing'), grammar, intent.get('harmony')) else intent['register_plan']['policy_id'])
        stage('register_plan', register_algorithm, 'notation.register_plan',
            ['topology', 'frame', 'rhythm_cells', 'harmony_intervals'] + section + controlled + resource_domains + joint_bass, register)
    chart = ['guitar_voicing_diagrams'] if 'harmony_chart' in intent.get('tablature', {}) else []
    guitar_events = []
    if chart:
        stage('guitar_chart', intent['tablature']['harmony_chart']['policy_id'], 'notation.guitar_chart',
            ['harmony_intervals','topology','rhythm_cells'] + register, chart)
        from .guitar_surface import selected as surface_selected, POLICY as surface_policy
        if surface_selected(intent['tablature']['harmony_chart']):
            stage('guitar_surface', surface_policy, 'notation.guitar_surface',
                ['harmony_intervals', 'rhythm_cells'] + register + controlled, ['guitar_surface_attacks'])
        chart_policy=intent['tablature']['harmony_chart']
        from .guitar_surface import joint_selected, JOINT_POLICY
        joint = []
        if joint_selected(chart_policy):
            joint = ['joint_guitar_structural_surface_plan']
            stage('guitar_joint_selection', JOINT_POLICY, 'notation.guitar_surface',
                ['harmony_intervals', 'topology', 'rhythm_cells', 'guitar_voicing_diagrams',
                 'guitar_surface_attacks'] + register, joint)
        if (chart_policy.get('policy_id')=='guitar-harmony-chart-v4'
                and chart_policy.get('kind')=='guitar_phrase_realization'
                and chart_policy.get('event_realization') in ('phrase-guitar-realization-v1','phrase-guitar-realization-v2')):
            event_policy=chart_policy['event_realization']
            from .guitar_realization import GOAL_POLICY, GOAL_ALGORITHM
            event_algorithm=GOAL_ALGORITHM if event_policy==GOAL_POLICY else event_policy
            guitar_events=['guitar_event_string_plan']
            stage('guitar_event_realization',event_algorithm,'notation.guitar_realization',
                ['harmony_intervals','topology','rhythm_cells','guitar_voicing_diagrams']
                + register + section + controlled + joint + (context if event_policy==GOAL_POLICY else [])
                + (['guitar_surface_attacks'] if surface_selected(chart_policy) else []),guitar_events)
    motion = ["pitch_motion_targets"] if "pitch_motion" in intent else []
    if motion:
        stage("pitch_motion", intent["pitch_motion"]["policy_id"], "notation.pitch_motion",
            ["rhythm_cells", "harmony_intervals"], motion)
    if grammar and "continuity" in grammar:
        stage("continuity", grammar["continuity"]["policy_id"], "composition.continuity",
            ["rhythm_cells", "harmony_intervals"] + metric + activity + bass + motion + register + (["extension_obligations"] if any(r["stage_id"] == "extensions" for r in rows) else []),
            ["right_hand_pitches", "phrase_targets"] if "piano_layout" in intent or 'voicing' in intent else ["selected_pitches"])
    if 'voicing' in intent:
        order = []
        if intent['voicing'].get('arrangement_order') == 'instrumental_roles':
            order = ['instrumental_role_order']
            stage('instrumental_role_order', 'sustained-instrumental-role-order-v1',
                'notation.constrained_voicing', ['topology', 'harmony_intervals'] + resource_domains, order)
        stage('voicing', intent['voicing']['policy_id'], 'composition.voicing',
            (['harmony_intervals','rhythm_cells','pitched_state'] + (['accompaniment_cells','right_hand_pitches','phrase_targets'] if poly else [])
                if intent['voicing']['policy_id']=='constrained-spelled-voicing-v2' else
                ['harmony_intervals', 'accompaniment_cells', 'right_hand_pitches', 'phrase_targets']) + metric + activity + bass + motion + register +
                (['extension_obligations'] if any(r['stage_id'] == 'extensions' for r in rows) else []) + order + joint_bass,
            ['selected_pitches', 'voicing_realizations'])
    if "piano_layout" in intent:
        from score_data_generator.notation.piano_layout import EXTENSION_ALGORITHM, WINDOW_ALGORITHM
        window = 'register_window' in intent['piano_layout']
        stage("hand_allocation", WINDOW_ALGORITHM if window else EXTENSION_ALGORITHM, "composition.piano_layout",
            ["frame", "topology", "harmony_intervals", "rhythm_cells", "accompaniment_cells",
                "right_hand_pitches", "phrase_targets"] + metric + activity + bass +
                (["extension_obligations"] if any(r["stage_id"] == "extensions" for r in rows) else []),
            ["selected_pitches", "hand_assignments", "hand_candidate_counts", "sustained_hand_constraints"] +
                (['realized_register_windows', 'register_search_statistics'] if window else []))
    dependencies = ["rhythm_cells", "harmony_intervals"] + activity + bass + motion + beat_cells + register + ensemble + chart + guitar_events
    if grammar and "state_context" in grammar:
        stage("tie_obligations", "adjacent-bar-leaf-obligations-v1", "composition.state_context",
            ["rhythm_cells", "pitched_state"], ["tie_obligations"])
        dependencies += ["pitched_state", "tie_obligations"]
    elif tonal:
        dependencies += ["pitched_state"]
    if any(r["stage_id"] in {"continuity","voicing"} for r in rows):
        dependencies.append("selected_pitches")
    elif any(r["stage_id"] == "extensions" for r in rows):
        dependencies.append("extension_obligations")
    dependencies += repeat_blocks + (['role_section_plan'] if 'phrase_distribution' in intent else []) + section
    stage("events", "phrase-role-source-phrasing-grammar", "composition.musical_score", dependencies, ["events"])
    if 'notation' in intent:
        from .composable_expressions import stage_for
        rows.append(deepcopy(stage_for(intent['notation'])))
    if part_rhythm and 'techniques' in intent:
        stage('instrument_techniques',intent['techniques']['policy_id'],'composition.instrument_techniques',
            ['events'],['part_technique_state','bowing_attachments'])
    if "rhythm_slash" in intent:
        from .rhythm_slash import POLICY as SLASH, REALIZATION
        stage("rhythm_slash", SLASH, "notation.rhythm_slash", ["events"], ["rhythm_instructions"])
        if "realization" in intent["rhythm_slash"]:
            stage("rhythm_realization", REALIZATION, "notation.rhythm_slash",
                ["rhythm_instructions"], ["concrete_realization"])
    if 'ossia_plan' in intent:
        from .ossia import STAGE
        rows.append(deepcopy(STAGE))
    if 'piano_hand_plan' in intent:
        stage('piano_hand_plan', 'piano-hand-plan-v1', 'notation.piano_hand_plan',
            ['events'], ['piano_hand_assignments', 'piano_hand_groups'])
    if 'fingering_plan' in intent:
        from .fingering_plan import STAGE
        rows.append(deepcopy(STAGE))
    return {"stages": rows, "binding_sha256": canonical_sha256(rows)}


def music_projection(intent):
    row = deepcopy(intent)
    for key in ("page_layout", "targets", "composition"):
        row.pop(key, None)
    if row['harmony'] is not None:
        row["harmony"].pop("display", None)
        row["harmony"].pop("suffix_convention", None)
    if 'harmony_chart' in row.get('tablature', {}):
        for key in ('label_mode','diagram_measures'):
            row['tablature']['harmony_chart'].pop(key)
    return row


def source_music_projection(source):
    """Actual source music, excluding only explicit presentation identities."""
    if 'piano_display_plan' in source:
        from .piano_display import origin_source
        source = origin_source(source)
    presentation = presentation_for(source)
    row = deepcopy(source)
    if presentation and 'staff_clefs' in presentation:
        from .register_reading import check_readings
        chosen = check_readings(source)
        for state in row['state_timeline']:
            if state['staff_id'] in chosen:
                state.update(clef_shape='F', clef_line=4)
    row.pop("input_plan_id", None)
    if "composition" in row:
        row["composition"].pop("resolved_presentation")
    for harmony in row.get("harmonies", ()):
        harmony.pop("display", None)
        harmony.pop("suffix_convention", None)
    policy = row.get("structured_harmony", {}).get("policy", {})
    policy.pop("display", None)
    policy.pop("suffix_convention", None)
    if 'harmony_chart' in row.get('tablature', {}):
        chart=row['tablature']['harmony_chart']
        for key in ('label_mode','diagram_measures'):chart['policy'].pop(key)
        chart.pop('diagrams')
    return row


def rhythm_slash_base_intent(intent):
    """The selected abstraction derives from one unchanged composer request."""
    base = deepcopy(intent)
    base.pop("rhythm_slash", None)
    return base


def source_identity(root_seed, family, local, density, intent):
    if 'piano_display' in intent.get('page_layout', {}):
        from .piano_display import display_source_identity
        check_scope(family, intent)
        origin_id, seed, key = source_identity(root_seed, family, local, density, piano_display_base_intent(intent))
        return display_source_identity(origin_id, intent['page_layout']['piano_display']), seed, key
    if 'fingering_plan' in intent:
        check_scope(family, intent)
        _, seed, base_key = source_identity(root_seed, family, local, density, fingering_base_intent(intent))
        key = fingering_music_key(base_key, intent['fingering_plan'])
        page = intent.get('page_layout', {})
        return fingering_source_identity(key, page.get('piano_hands'), page.get('fingering')), seed, key
    if 'piano_hand_plan' in intent:
        check_scope(family, intent)
        _, seed, base_key = source_identity(root_seed, family, local, density, piano_hand_base_intent(intent))
        key = piano_hand_music_key(base_key, intent['piano_hand_plan'])
        return piano_hand_source_identity(key, intent.get('page_layout', {}).get('piano_hands')), seed, key
    if "rhythm_slash" in intent:
        from .rhythm_slash import derived_music_key
        _, seed, base_key = source_identity(root_seed, family, local, density, rhythm_slash_base_intent(intent))
        key = derived_music_key(base_key, intent["rhythm_slash"])
        return "composition-" + key[:24], seed, key
    from score_data_generator.contracts.component_seeds import ComponentSeedTree
    seed = ComponentSeedTree.derive(root_seed, (f"music/{family}/{local}",)).seed_for(f"music/{family}/{local}")
    content = {"policy_id": POLICY, "root_seed": root_seed, "family": family, "local_index": local,
        "density": density, "intent": music_projection(intent), "resolved_music": resolved_music(intent, family)}
    key = canonical_sha256(content)
    return "composition-" + key[:24], seed, key


def principal_source_identity(root_seed, family, local, density, intent):
    """Selected derivatives allocate their original music IDs once.

For tempo v2 the first point supplies the unchanged initial tempo. No saved
event payload or caller-provided source ID is used to derive this identity.
"""
    if 'piano_display' in intent.get('page_layout', {}):
        return principal_source_identity(root_seed, family, local, density, piano_display_base_intent(intent))
    if 'fingering_plan' in intent:
        return principal_source_identity(root_seed, family, local, density, fingering_base_intent(intent))
    if 'piano_hand_plan' in intent:
        base = piano_hand_base_intent(intent)
        return (principal_source_identity(root_seed, family, local, density, base)
            or source_identity(root_seed, family, local, density, base)[0])
    if "rhythm_slash" in intent:
        base = rhythm_slash_base_intent(intent)
        return (principal_source_identity(root_seed, family, local, density, base)
            or source_identity(root_seed, family, local, density, base)[0])
    from .constrained_voicing import selected as constrained, principal_intent
    if constrained(intent.get('voicing')):
        base=principal_intent(intent)
        return principal_source_identity(root_seed,family,local,density,base) or source_identity(root_seed,family,local,density,base)[0]
    if intent.get('tempo_timeline', {}).get('policy_id') != 'anchored-tempo-curve-v2':
        return None
    base = deepcopy(intent)
    base.pop('tempo_timeline')
    first = next(c for c in base['time_controls'] if c['kind'] == 'tempo')
    initial = {k:v for k,v in first.items() if k not in {'control_id','return_to_control_id'}}
    base['time_controls'] = [initial] + [c for c in base['time_controls'] if c['kind'] != 'tempo']
    return source_identity(root_seed, family, local, density, base)[0]


def principal_id(source):
    if hasattr(source,'as_mapping'): source = source.as_mapping()
    return source.get('composition',{}).get('principal_source_id',source['score_id'])


def principal_music_content_key(root_seed, family, local, density, intent):
    if 'piano_display' in intent.get('page_layout', {}):
        return principal_music_content_key(root_seed, family, local, density, piano_display_base_intent(intent))
    if 'fingering_plan' in intent:
        return principal_music_content_key(root_seed, family, local, density, fingering_base_intent(intent))
    if 'piano_hand_plan' in intent:
        return source_identity(root_seed, family, local, density, piano_hand_base_intent(intent))[2]
    if "rhythm_slash" not in intent:
        return None
    return source_identity(root_seed, family, local, density, rhythm_slash_base_intent(intent))[2]


def composition_binding(intent, family, source_seed, music_content_key, *, principal_source_id=None,
                        principal_music_content_key=None):
    return {"policy_id": POLICY, "music_content_key": music_content_key, "source_seed": source_seed,
        **({'principal_source_id':principal_source_id} if principal_source_id is not None else {}),
        **({'principal_music_content_key':principal_music_content_key} if principal_music_content_key is not None else {}),
        "resolved_music": resolved_music(intent, family), "resolved_presentation": resolve_presentation(intent)}


def selected_layout_algorithms(intent, views=()):
    """Only explicit display selections add new render/cache dependencies."""
    from .slur_placement import STRING_POLICY, STRING_ALGORITHM
    from .tab_harmonic_placement import POLICY as HARMONIC, ALGORITHM as HARMONIC_ALGORITHM
    from .tab_tie_placement import POLICY as TAB_TIE, ALGORITHM as TAB_TIE_ALGORITHM
    from .tab_rest_placement import POLICY as TAB_REST, ALGORITHM as TAB_REST_ALGORITHM
    pages = [intent.get('page_layout', {}),
             *(v.get('page_layout', {}) for v in views)]
    for view in views:
        if 'page_components' in view:
            from .view_page_components import ViewPageComponents
            pages.extend(row['components'] for row in ViewPageComponents.from_mapping(view['page_components']).rows)
    result = {}
    from .accompaniment_patterns import metric_beaming_selected, syncopated_tails
    from .phrase_texture import has_inner_staff_pair
    if has_inner_staff_pair(intent.get('polyphony')):
        result['piano_inner_rests'] = 'opposed-rest-lines'
    if metric_beaming_selected(intent.get('score_variation')):
        result['ordinary_metric_beaming'] = ('metric-phrases-with-syncopated-tail'
            if syncopated_tails(intent['score_variation'],intent.get('grammar'))
            else 'phrase-metric-runs-tuplets-and-pulse-cuts')
    if 'staff_clefs' in pages[0]:
        from .register_reading import STAFF_CLEFS
        result['staff_clefs'] = STAFF_CLEFS
    if any(p.get('slur_placement', {}).get('policy_id') == STRING_POLICY for p in pages):
        result['guitar_string_slur'] = STRING_ALGORITHM
    if any(p.get('tab_harmonic_placement', {}).get('policy_id') == HARMONIC for p in pages):
        result['tab_harmonic_placement'] = HARMONIC_ALGORITHM
    if any(p.get('tab_tie_placement', {}).get('policy_id') == TAB_TIE for p in pages):
        result['tab_tie_placement'] = TAB_TIE_ALGORITHM
    if any(p.get('tab_rest_placement', {}).get('policy_id') == TAB_REST for p in pages):
        result['tab_rest_placement'] = TAB_REST_ALGORITHM
    if any('tab_presentation' in p for p in pages):
        result['tab_presentation'] = 'source-bound-tab-presentation-v1'
    from .sustain_carriers import MEASURE_RESTS, POLICY as SUSTAIN
    print_policies = {p['sustain_notation']['policy_id'] for p in pages if 'sustain_notation' in p}
    if SUSTAIN in print_policies:
        result['sustain_notation'] = SUSTAIN
    if MEASURE_RESTS in print_policies:
        result['whole_measure_rests'] = MEASURE_RESTS
    return result


def engraving_key(parent, resource_binding, render_algorithm):
    value = {"music_content_key": parent["composition"]["music_content_key"],
        "presentation": parent["composition"]["resolved_presentation"], "page": parent["intent"]["page_layout"],
        "fonts": parent["fonts"], "engraving_seed": parent["engraving_seed"],
        "resource_binding": resource_binding, "render": render_algorithm}
    from score_data_generator.notation.final_slur import (
        REALIZED_GUITAR_SLUR_ALGORITHM, realized_guitar_slur_policy)
    policy = realized_guitar_slur_policy(
        parent["intent"].get("tablature", {}).get("harmony_chart"),
        strategy=parent["intent"].get("composition_strategy") if "tablature" in parent["intent"] else None)
    if policy is not None:
        value["guitar_slur_layout"] = {
            "algorithm": REALIZED_GUITAR_SLUR_ALGORITHM, "policy": policy}
    selected = selected_layout_algorithms(parent['intent'], parent.get('score_views', ()))
    if selected:
        value['selected_layout_algorithms'] = selected
    if 'tab_presentation' in selected:
        value['view_page_presentation'] = [{k:v[k] for k in
            ('view_id','part_index','kind','notation_representation','page_layout') if k in v}
            for v in parent.get('score_views', ())]
    return canonical_sha256(value)


def presentation_for(source_or_score):
    if not isinstance(source_or_score, dict) and (not hasattr(source_or_score, 'as_mapping')):
        if getattr(getattr(source_or_score, 'musical', None), 'composition', None) is None:
            return None
        raise ValueError('COMPOSITION_SOURCE_OBJECT')
    source = source_or_score.as_mapping() if hasattr(source_or_score, 'as_mapping') else source_or_score
    if type(source) is not dict:
        raise ValueError('COMPOSITION_SOURCE_OBJECT')
    if 'composition' not in source:
        return None
    plan = source['composition']
    slash = 'rhythm_slash' in source
    hands = 'piano_hand_plan' in source
    fingers = 'fingering_plan' in source
    if fingers and (not hands):
        raise ValueError('FINGERING_PLAN_EXPLICIT_HAND_REQUIRED')
    extended = hands or slash or source.get('tempo_timeline', {}).get('policy_id') == 'anchored-tempo-curve-v2' or (source.get('voicing', {}).get('policy', {}).get('policy_id') == 'constrained-spelled-voicing-v2')
    if type(plan) is not dict or set(plan) != {'policy_id', 'music_content_key', 'source_seed', 'resolved_music', 'resolved_presentation'} | ({'principal_source_id'} if extended else set()) | ({'principal_music_content_key'} if slash or hands else set()) or type(plan['music_content_key']) is not str or (len(plan['music_content_key']) != 64) or any((c not in '0123456789abcdef' for c in plan['music_content_key'])) or (type(plan['source_seed']) is not int):
        raise ValueError('COMPOSITION_SOURCE_FIELDS')
    if extended:
        import re
        if type(plan['principal_source_id']) is not str or re.fullmatch('composition-[0-9a-f]{24}', plan['principal_source_id']) is None:
            raise ValueError('COMPOSITION_PRINCIPAL_IDENTITY')
    if (slash or hands) and (type(plan['principal_music_content_key']) is not str or re.fullmatch('[0-9a-f]{64}', plan['principal_music_content_key']) is None):
        raise ValueError('COMPOSITION_PRINCIPAL_MUSIC_KEY')
    music, presentation = (plan['resolved_music'], plan['resolved_presentation'])
    if type(music) is not dict or set(music) != {'stages', 'binding_sha256'} or type(music['stages']) is not list or (not music['stages']) or any((type(r) is not dict or set(r) != {'stage_id', 'algorithm', 'owner', 'requires', 'produces'} or any((type(r[k]) is not str or not r[k] for k in ('stage_id', 'algorithm', 'owner'))) or any((type(r[k]) is not list or any((type(v) is not str for v in r[k])) for k in ('requires', 'produces'))) for r in music['stages'])) or (type(presentation) is not dict) or (set(presentation) != {'policy_id', 'selection', 'harmony_display', 'harmony_display_selection'} | ({'piano_hands'} if 'piano_hands' in presentation else set()) | ({'fingering'} if 'fingering' in presentation else set()) | ({'piano_engraving'} if 'piano_engraving' in presentation else set()) | ({'adaptive_staff_gap'} if 'adaptive_staff_gap' in presentation else set()) | ({'ossia'} if 'ossia' in presentation else set()) | ({'piano_display'} if 'piano_display' in presentation else set()) | ({'staff_clefs'} if 'staff_clefs' in presentation else set()) | ({'guitar_chart'} if 'guitar_chart' in presentation else set())) or (type(presentation['harmony_display']) is not bool):
        raise ValueError('COMPOSITION_RESOLVED_FIELDS')
    if 'piano_hands' in presentation:
        from .piano_hand_plan import print_policy
        if print_policy(source, presentation['piano_hands']) != presentation['piano_hands']:
            raise ValueError('COMPOSITION_PIANO_HAND_PRESENTATION')
    if 'ossia' in presentation:
        from .ossia import display_policy
        display_policy(presentation['ossia'])
    chart = (source.get('tablature') or {}).get('harmony_chart')
    if (chart is not None) != ('guitar_chart' in presentation) or (chart is not None and presentation['guitar_chart'] != {k: chart['policy'][k] for k in ('label_mode', 'diagram_measures')}):
        raise ValueError('COMPOSITION_GUITAR_CHART_PRESENTATION')
    if 'fingering' in presentation:
        from .fingering_plan import print_policy
        if print_policy(source, presentation['fingering']) != presentation['fingering']:
            raise ValueError('COMPOSITION_FINGERING_PRESENTATION')
    if 'staff_clefs' in presentation:
        from .register_reading import STAFF_CLEFS
        if presentation['staff_clefs'] != STAFF_CLEFS or source.get('family') != 'ensemble_score_bounded':
            raise ValueError('STAFF_CLEF_CONTEXT')
    if 'piano_engraving' in presentation:
        from .piano_engraving import normalize
        normalize(presentation['piano_engraving'])
    if 'adaptive_staff_gap' in presentation:
        from .adaptive_staff_gap import normalize
        if normalize(presentation['adaptive_staff_gap']) != presentation['adaptive_staff_gap'] or presentation.get('piano_engraving') != {'policy_id': 'piano-beam-clearance-v1'}:
            raise ValueError('COMPOSITION_ADAPTIVE_STAFF_GAP_PRESENTATION')
    if 'piano_display' in presentation:
        from .piano_display import normalize
        if normalize(presentation['piano_display']) != presentation['piano_display'] or presentation.get('piano_engraving') != {'policy_id': 'piano-beam-clearance-v1'}:
            raise ValueError('COMPOSITION_PIANO_DISPLAY_PRESENTATION')
    available, identities = (set(), set())
    for stage in music['stages']:
        if stage['stage_id'] in identities or not set(stage['requires']) <= available:
            raise ValueError('COMPOSITION_STAGE_DEPENDENCY')
        identities.add(stage['stage_id'])
        available.update(stage['produces'])
    source_id = fingering_source_identity(plan['music_content_key'], presentation.get('piano_hands'), presentation.get('fingering')) if fingers else piano_hand_source_identity(plan['music_content_key'], presentation.get('piano_hands')) if hands else 'composition-' + plan['music_content_key'][:24]
    if 'piano_display' in presentation:
        from .piano_display import display_source_identity
        source_id = display_source_identity(source_id, presentation['piano_display'])
    if plan['policy_id'] != POLICY or plan['source_seed'] != source.get('seed') or source.get('score_id') != source_id or (music['binding_sha256'] != canonical_sha256(music['stages'])) or (presentation['policy_id'] not in {DEFAULT_PRESENTATION, COMPACT_PRESENTATION}) or (presentation['selection'] not in {'default', 'explicit'}) or (presentation['harmony_display_selection'] not in {'default', 'explicit'}) or (not presentation['harmony_display'] and presentation['harmony_display_selection'] != 'explicit'):
        raise ValueError('COMPOSITION_SOURCE_BINDING')
    return presentation


def presentation_for_view(source_or_score):
    """Resolve display projection without changing the parent's explicit choice.

    Concert harmony is retained semantically on a written transposing part.
    Its existing projection contract hides the concert label in that view.
    """
    presentation = presentation_for(source_or_score)
    if presentation is None:
        return None
    source = source_or_score.as_mapping() if hasattr(source_or_score, 'as_mapping') else source_or_score
    projection = source.get('view_projection') or {}
    parts = source.get('parts', [])
    if source.get('structured_harmony', {}).get('policy', {}).get('policy_id') == 'structured-harmony-timeline-v1' and projection.get('harmony_policy') == 'concert_symbols_hidden_on_transposing_written_part' and (len(parts) == 1) and (parts[0]['transposition_semitones'] != 0):
        if any((h.get('display') is not False for h in source.get('harmonies', ()))):
            raise ValueError('COMPOSITION_WRITTEN_PART_HARMONY_DISPLAY')
        return {**presentation, 'harmony_display': False, 'harmony_display_selection': 'written_part_projection'}
    return presentation
