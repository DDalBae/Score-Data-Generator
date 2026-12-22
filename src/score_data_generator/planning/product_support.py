"""Join live owners to observed evidence; not a second capability catalogue."""
from collections import Counter
from copy import deepcopy


def _parameter_limits(family, *, musical=False):
    """Probe existing request/intent validators, not a second allowed-value registry.

    Numeric probe domains intentionally exceed current supported bounds. Values
    are valid with other axes at defaults, not promises for every combination.
    """
    from score_data_generator.planning.grouped_request import GROUPED_FAMILIES
    if musical or family == 'lead_sheet':
        from .musical_request import musical_defaults, TEXTURES
        from score_data_generator.core.musical import QUALITIES
        from score_data_generator.core.metronome import BEAT_GLYPHS
        from score_data_generator.core.harmony_display import POLICIES
        from score_data_generator.core.musical_notation import PIANO_TARGETS, JOINT_TARGETS, COMMON_POLICY, common_targets, target_scope
        from score_data_generator.notation.view_bundles import POLICY as VIEW_BUNDLE_POLICY, VIEW_IDS
        return {'owners': ['GenerationRequest.from_mapping', 'composition.musical.build_musical_intent'], 'request_schema': 'sdg_generation_request', 'defaults': musical_defaults(family), 'bounded_textures': list(TEXTURES[family]), 'bounded_harmony_qualities': list(QUALITIES), 'time_control_fields': ['kind', 'text', 'measure_index', 'onset', 'scope', 'part_id', 'placement', 'bpm', 'beat_unit', 'beat_dots'], 'metronome_beat_support': 'quarter_undotted_actual_selected_font_glyph', 'explicit_notation_profile': {'request_field': 'music.notation', 'intent_schema': 'sdg_musical_intent', 'beat_glyphs': [{'beat_unit': unit, 'beat_dots': dots, 'glyphs': list(glyphs)} for (unit, dots), glyphs in BEAT_GLYPHS.items()], 'piano_targets': sorted(PIANO_TARGETS) if family == 'piano_vocal' else [], 'required_piano_joints': sorted(JOINT_TARGETS) if family == 'piano_vocal' else [], 'harmony_display_policies': sorted(POLICIES)}, 'common_notation_profile': {'request_field': 'music.notation.policy', 'policy': COMMON_POLICY, 'intent_schema': 'sdg_musical_intent', 'targets': sorted((t for t in common_targets() if family == 'piano_vocal' or target_scope(t) != 'piano_grand_staff')), 'limits': 'Pitched owner required; hand/pedal/cross-staff require piano; spans 1–4 measures; one auxiliary accidental per trill; selected-font actual qualification required.'}, 'selected_part_views': 'zero_to_two_required_independent_engravings', 'ensemble_context': {'policy_id': 'player-instrument-context-v1', 'request_field': 'music.ensemble_context', 'owner': 'notation.ensemble_context', 'scope': 'Explicit 2–4 players, up to 3 instrument instances per player, 2–3 subgroups for a section and at most 8 source staves. Instrument changes require released source time; original part/voice IDs persist.', 'display_policy': 'bounded-ensemble-display-v1', 'display_request_field': 'music.views.ensemble_views', 'display_owner': 'notation.ensemble_display.allocate', 'display': 'Two-player a2/shared stem/two voice/separate staff and shared/split section allocation; all original notes and owner bindings remain. Empty source rests may lose printed surfaces without fabricated geometry.', 'qualification': 'Public selection and source support are not native coverage; every selected original part and ensemble view requires actual geometry, child and independent reader qualification.'}, 'part_cue_overlay': {'policy_id': 'part-cue-overlay-v1', 'request_field': 'music.views.cue_overlay', 'owner': 'notation.part_cue_overlay', 'scope': 'Explicit written single target part, 8 or 16 global metrical bars, at most two disjoint 1–4 bar monophonic donor windows; original target rests and performed events retained.', 'identity': 'Reference-only view annotation; unchanged full music, separate cue ON/OFF render identities.', 'qualification': 'Actual cue glyph, transposition, accidental context, labels, owner and child geometry require native and independent reader validation; declaration is not qualification.'}, 'instrumental_all_part_views': {'policy_id': 'instrumental-all-parts-v1', 'request_field': 'music.views.bundle_policy', 'owner': 'notation.instrumental_views.validate_music_selection', 'source_identity': 'instrumental-source-music-identity-v1', 'scope': 'Explicit custom 2–4 unique single-staff instruments, complete written parts and full score, standard fixed A4 one page, 4/4, 4–8 bars, initial global tempo, no displayed harmony. Ordinary maximum two and quartet policy are unchanged.', 'qualification': 'Every selected font/view requires actual native and independent package checks; support is not observed coverage.'}, 'selected_part_view_exception': {'policy_id': VIEW_BUNDLE_POLICY, 'request_field': 'music.views.bundle_policy', 'selected_views': list(VIEW_IDS), 'maximum_selected_parts': len(VIEW_IDS), 'owner': 'notation.view_bundles.validate_music_selection', 'scope': 'Explicit closed quartet interaction and all-four written parts; ordinary selections retain the existing maximum two. Every concrete request uses the owner validator.'}, 'combination_policy': 'Every full request is validated; each font/view must pass actual native qualification.'}
    if family in GROUPED_FAMILIES:
        from .grouped_support import grouped_parameter_limits
        return grouped_parameter_limits(family)
    from score_data_generator.planning.generation_request import GenerationRequest, music_defaults
    from score_data_generator.planning.generation_request import DENSITIES
    from score_data_generator.composition.intent import build_intent, default_registers, METERS
    from score_data_generator.composition.percussion import build_percussion_intent
    from score_data_generator.core.percussion import PERCUSSION_FAMILIES

    def valid(changes):
        try:
            request = GenerationRequest.from_mapping({'schema_version': 'sdg_generation_request', 'root_seed': 0, 'families': [{'family': family, 'count': 1, 'music': changes}]})
            music = request.content['families'][0]['music']
            if family in PERCUSSION_FAMILIES:
                build_percussion_intent(family, measure_count=music['measure_counts'][0], page_count=music['page_counts'][0], meter_count=music['meters'][0][0], meter_unit=music['meters'][0][1])
            else:
                build_intent(family, concert_fifths=music['concert_fifths'][0], meter=tuple(music['meters'][0]), register_profile=music['register_profiles'][0], targets=music['targets'], texture=music['texture'], measure_count=music['measure_counts'][0], page_count=music['page_counts'][0], measures_per_system=music['measures_per_system'], navigation=music['navigation'])
            return True
        except ValueError:
            return False
    domains = {'densities': DENSITIES, 'concert_fifths': range(-8, 9), 'meters': [list(m) for m in METERS], 'register_profiles': ('low', 'normal', 'high')}
    choices = {key: [value for value in values if valid({key: [value]})] for key, values in domains.items()}
    return {'owners': ['GenerationRequest.from_mapping', 'composition intent validators'], 'defaults': music_defaults(family), 'values_valid_with_other_axes_at_defaults': choices, 'register_interpretation': 'NOT_APPLICABLE_UNPITCHED' if family in PERCUSSION_FAMILIES else 'WRITTEN_AND_SOUNDING_MIDI_NUMBER_BOUNDS', 'register_profiles': {} if family in PERCUSSION_FAMILIES else {name: default_registers(family, name) for name in choices['register_profiles']}, 'measure_page_pairs_at_defaults': [[measures, pages] for measures in range(1, 18) for pages in range(1, 5) if valid({'measure_counts': [measures], 'page_counts': [pages]})], 'measures_per_system_at_defaults': [n for n in range(1, 6) if valid({'measures_per_system': n})], 'enumeration_scope': 'Bounded common numeric axes; full targets/texture/navigation/continuity combinations use the named owners.', 'combination_policy': 'Every full request is revalidated; values are not a Cartesian-product guarantee.'}


def _font_observations(result, plan, diagnostics):
    candidates = plan.content["resource_binding"]["font_candidates"] if plan else {}
    values = {font: {"resource_candidate": True, "accepted_parent_renders": 0,
        "accepted_clean_pages": 0, "recorded_rejected_layout_attempts": []} for font in candidates}
    for outcome in result.get("outcomes", {}).values():
        if outcome["status"] != "PASSED":
            continue
        for render in outcome["metadata"].get("renders", []):
            font = values.setdefault(render["font_id"], {"resource_candidate": "NOT_PROVIDED",
                "accepted_parent_renders": 0, "accepted_clean_pages": 0, "recorded_rejected_layout_attempts": []})
            font["accepted_parent_renders"] += 1
            font["accepted_clean_pages"] += render["page_count"]
        for view in outcome["metadata"].get("score_views", ()):
            for render in view["metadata"]["renders"]:
                font = values.setdefault(render["font_id"], {"resource_candidate": "NOT_PROVIDED",
                    "accepted_parent_renders": 0, "accepted_clean_pages": 0, "recorded_rejected_layout_attempts": []})
                font["accepted_part_view_renders"] = font.get("accepted_part_view_renders", 0) + 1
                font["accepted_clean_pages"] += render["page_count"]
    for receipt in diagnostics:
        outcome = result.get("outcomes", {}).get(receipt["sample_id"], {})
        attempts = outcome.get("attempts", [])
        number = receipt["worker_attempt"]
        if number > len(attempts) or attempts[number - 1]["status"] != receipt["status"]:
            continue  # A receipt in the pre-journal crash window is not confirmed evidence.
        for rendered in receipt["diagnostic"]["fonts"]:
            for attempt in rendered["attempts"]:
                if attempt["status"] == "REJECTED":
                    values[rendered["font_id"]]["recorded_rejected_layout_attempts"].append({
                        "sample_id": receipt["sample_id"], "worker_attempt": number,
                        "candidate_id": attempt["candidate_id"], "reason_code": attempt["reason_code"],
                        "qualification_rejection": attempt["reason_code"] == "REQUIRED_GLYPH_UNSUPPORTED"})
    for font in values.values():
        font["observation"] = ("ACCEPTED_SCENES_OBSERVED" if font["accepted_parent_renders"] else
            "REJECTED_SCENES_ONLY" if font["recorded_rejected_layout_attempts"] else "NOT_OBSERVED")
        font["scope"] = "This observed scene only, not global eligibility; a resource candidate is not blanket qualification."
    return values


def _layout_selection(plan):
    from score_data_generator.core.layout_candidates import default_layout_candidates, local_layout_candidates, final_slur_layout_candidates
    if plan is None:
        return {"scope": "VERSIONED_FEATURE_LIST_NO_SELECTED_PLAN", "versions": {
            "core_v4": default_layout_candidates(), "core_v5": local_layout_candidates(8),
            "core_v6": final_slur_layout_candidates(4)}}
    identity = getattr(plan, "plan_id", None)
    return {"scope": "ACTUAL_IMMUTABLE_PLAN" if identity is not None else "PROVIDED_METADATA_WITHOUT_PLAN_ID", "plan_id": identity,
        "max_layout_attempts": plan.content["budgets"].get("max_layout_attempts"),
        "parents": [{"score_id": p["score_id"], "candidates": deepcopy(p.get("layout_candidates", []))}
                    for p in plan.parents]}


def _opt_in_features():
    """Read additive policy owners without composing scores or claiming scenes."""
    from score_data_generator.notation.selection_law import MODES, REVISION as SELECTION_REVISION
    from score_data_generator.notation.path_sampling import SAMPLING_UNIT
    from score_data_generator.core.page_layout import PageLayout, FORMATS
    from score_data_generator.geometry.page_occupancy import MEASUREMENT_POLICY
    from score_data_generator.degradation.paper_material_spec import MATERIAL_POLICY, MATERIAL_ALGORITHM_ID
    from score_data_generator.degradation.material_surface import MATERIAL_MAP_KIND
    from score_data_generator.degradation.deep_residual import DEEP_POLICY, DEEP_ALGORITHM, DEEP_MAP_KIND, HEIGHT_GAIN, DeepResidualMap
    from score_data_generator.degradation.deep_raster import POLICY as DEEP_SAMPLING_POLICY
    from score_data_generator.dataset.capture_source import CAPTURE_SOURCE, CAPTURE_PRODUCT
    from score_data_generator.core.compact_satb import CompactScoreView
    from score_data_generator.notation.instrument_registry import INSTRUMENTS
    from score_data_generator.notation.instrument_techniques import (POLICY as TECHNIQUE_POLICY,
        POLICY_V2 as TECHNIQUE_POLICY_V2, STATE_TEXT, STATE_TEXT_V2, DEFAULTS, BOWED_STRINGS,
        eligible, eligible_technique_axis)
    from score_data_generator.notation.guitar_instructions import POLICY as GUITAR_POLICY, POINTS as GUITAR_POINTS, SPANS as GUITAR_SPANS
    from score_data_generator.notation.fretted_bends import POLICY as BEND_POLICY_V2, KINDS as BEND_KINDS_V2
    from score_data_generator.notation.percussion_techniques import POLICY as HIT_POLICY, VARIANTS as HIT_VARIANTS
    from score_data_generator.core.tablature import TUNINGS
    from score_data_generator.notation.structured_harmony import (POLICY as HARMONY_POLICY,
        EXTENSIONS_POLICY, ATTACK_ALGORITHM, BASE_DEGREES, REFERENCE, SUFFIXES,
        reference_for_policy, operation_limit)
    from score_data_generator.core.tablature_techniques import POLICY as TAB_POLICY, DISPLAY, KINDS
    from score_data_generator.core.musical_notation import COMMON_POLICY, JOINT_TARGETS
    from score_data_generator.composition.musical import build_musical_intent
    from score_data_generator.composition.intent import METERS
    from .grammar_request import GRAMMAR_POLICY, algorithms_for_grammar
    from score_data_generator.core.polyphony import normalize_polyphony, TEXTURES, METER_POLYPHONY_POLICY, METER_GROUPS
    from .grammar_request import EXTENDED_RHYTHM_TARGETS
    from score_data_generator.optics.capture_policy import PROFILE, REQUEST, PRESETS as OPTICAL_PRESETS, recommended_slots
    from score_data_generator.optics.policy import OPTICS_POLICY_V2
    from score_data_generator.optics.recipes import RECIPE_POLICY, STUDIES, COMPONENTS
    from score_data_generator.optics.shadow_policy import POLICY as SHADOW_POLICY, SHAPES as SHADOW_SHAPES
    from score_data_generator.optics.splatter_policy import POLICY as SPLATTER_POLICY, SHAPES as DROP_SHAPES
    from score_data_generator.optics.lens_policy import POLICY as LENS_POLICY
    from score_data_generator.optics.sleeve_policy import SLEEVE_POLICY
    from score_data_generator.optics.light_footprints import FOOTPRINT_MODELS
    from score_data_generator.optics.feature_anchors import FAMILIES as SMALL_FEATURES, MAX_ANCHORS, MAX_PAGE_PIXELS
    from score_data_generator.optics.feature_quality import POLICY as SMALL_FEATURE_POLICY
    from score_data_generator.optics.feature_sensor_policy import POLICY as SENSOR_FEATURE_POLICY, MINIMUM_HEIGHT, LIMITS as SENSOR_FEATURE_LIMITS
    from score_data_generator.optics.metric_shadow_policy import POLICY as METRIC_SHADOW_POLICY, SHAPES as METRIC_SHAPES
    from score_data_generator.optics.diversity_recipes import POLICY as DIVERSITY_RECIPE_POLICY
    from score_data_generator.optics.splatter_policy import AREA_POLICY
    from score_data_generator.geometry.radial_policy import RADIAL_POLICY
    from score_data_generator.geometry.scene_policy import PARTIAL_SCENE_POLICY
    from score_data_generator.notation.music_features import (POLICY as COMPOSITION_POLICY,
        DEFAULT_PRESENTATION, COMPACT_PRESENTATION)
    from score_data_generator.notation.view_bundles import POLICY as VIEW_BUNDLE_POLICY, PART_IDS, VIEW_IDS
    from score_data_generator.notation.text_lanes import TextLanes, CompactTextLanes
    from score_data_generator.notation.adaptive_staff_gap import (
        POLICY as ADAPTIVE_GAP_POLICY, MIN_GAP_STAFF_SPACES, GRID_STAFF_SPACES)
    from score_data_generator.geometry.fold_policy import POLICY as FOLD_POLICY, SMALL_POLICY, MAX_FOLDS
    from score_data_generator.geometry.fold_capture_policy import REQUEST_SMALL, REQUEST_V2, PROFILE as FOLD_PROFILE
    from score_data_generator.geometry.sheet_policy import CORNER_SHEET_POLICY
    from score_data_generator.optics.paper_material_policy import POLICY_SHOW_THROUGH_CORNER

    joints = {}
    for joint in sorted(JOINT_TARGETS):
        meters, algorithms = [], {}
        for meter in METERS:
            try:
                intent = build_musical_intent("piano_vocal", meter=meter, grammar={},
                    notation={"policy": COMMON_POLICY, "joints": [joint]})
            except ValueError:
                continue
            meters.append(list(meter))
            algorithms = algorithms_for_grammar({}, [{"intent": intent}])
        joints[joint] = {"meters_valid_with_other_axes_at_defaults": meters, "algorithms": algorithms}
    return {
        "scope": "Live owner policies and defaults only; implementation is not an observed accepted scene or a Cartesian-product guarantee.",
        "composable_music": {"owner": "notation.music_features.check_scope",
            "request_field": "music.composition", "policy_id": COMPOSITION_POLICY,
            "component_fields": ["harmony", "grammar", "grammar.continuity", "polyphony", "page_layout.text_lanes"],
            "resolution_owner": "notation.music_features.resolved_music",
            "presentation_owner": "notation.music_features.resolve_presentation",
            "presentations": {DEFAULT_PRESENTATION: TextLanes().as_mapping(),
                COMPACT_PRESENTATION: CompactTextLanes(policy_id=COMPACT_PRESENTATION).as_mapping()},
            "source_identity_owner": "notation.music_features.source_identity",
            "request_explanation": "support --request REQUEST.json --explain",
            "observation": "NOT_OBSERVED",
            "limits": "The actual concrete parent selects ordered existing components. The mode admits the bounded planned H3+C1+A1 solo-piano conjunction and shared presentation on the owner-accepted lead/piano-vocal contexts. Default tempo precedes chord rows; explicit compact and explicit harmony.display=false are independent presentation choices. Display OFF retains harmonic intervals, accompaniment, extension notes and tempo. Each raw request and source is checked by the named owners; accepted parsing does not establish native/product or all-font qualification."},
        "adaptive_staff_gap": {"owner": "notation.adaptive_staff_gap",
            "request_field": "music.page_layout.adaptive_staff_gap",
            "policy_id": ADAPTIVE_GAP_POLICY, "requires": ["composable-music-v1", "piano-beam-clearance-v1"],
            "minimum_gap_staff_spaces": MIN_GAP_STAFF_SPACES, "grid_staff_spaces": GRID_STAFF_SPACES,
            "beam_staff_policy": "source-owned-beam-staff-joint-v2",
            "beam_staff_scope": "Optional filled beam/foreign staff-band clearance; own-staff support remains diagnostic; crossstaff corridor intersects all free-stem constraints.",
            "scope": "Explicit two-staff piano; each system and adjacent staff pair; fixed staff_gap_spaces conflicts.",
            "limits": "Preserves staff scale, music, hands, fingers and display selection. Actual final geometry must establish the smallest legal grid gap; source acceptance is not native or product qualification.",
            "observation": "NOT_OBSERVED_BY_SUPPORT_QUERY"},
        "register_plan": {"owner": "notation.register_plan", "request_field": "music.register_plan",
            "policy_id": "role-aware-register-plan-v1", "range_profile": "existing-core-bounded-v1",
            "range_owner": "notation.instrument_profiles.INSTRUMENT_RANGES",
            "topology": "Explicit piano or declarative-instruments-register-v3 flute, oboe, clarinet and cello within their registered ranges.",
            "limits": "Project profiles, not universal physical ranges. Written hard domains and 12/18/24-semitone phrase windows precede pitch allocation; sounding transposition once. Existing C1 and finite voicing bounds remain. Native/view/font coverage requires actual qualification.",
            "observation": "NOT_OBSERVED_BY_SUPPORT_QUERY"},
        "score_variation": {"owner":"notation.score_variation", "request_field":"music.score_variation",
            "shared_music":{"policy_id":"shared-music-request", "public_default":True,
                "concrete_strategy_policy":"instrumental-section-strategy-v1",
                "resource_policy":"shared-instrument-resources-v1",
                "musical_selection":{"request_field":"selection_mode", "modes":list(MODES),
                    "law_revision":SELECTION_REVISION, "public_omission":"ADDRESSED_AUTO_CHOICE",
                    "generation_level_omission":"EXISTING_SELECTION_CONTRACT_UNCHANGED",
                    "sampling_units":{"finite_paths":SAMPLING_UNIT,
                        "guitar_phrase_goal_paths":"semantic-sounding-pitch-tuple-path",
                        "field_and_pitch_episodes":"declared-local-candidate",
                        "phrase_surface":"eligible function, then sounding pitch within that function"},
                    "surface_policy":{"strict_field":"All field attacks obey the active field, apart from separately declared boundary ties.",
                        "tonal_steps":"Independent pitched episodes can realize a weak passing or neighbor note between consecutive structural attacks in the active scale. Explicit sonority stays strict."},
                    "scope":"Selected melody, voicing, guitar event and field/pitch owners; selected functional sentence rhythm uses exact material transformations. Upstream form remains a separate choice.",
                    "free":"No soft preference weights within the declared hard-feasible domain.",
                    "mixed":"One addressed law per declared owner episode; finite paths use the resulting edge-weight product.",
                    "finite_domain":"DECLARED_CANDIDATES_AND_RESOURCE_BOUNDS",
                    "empty_or_budget_exhausted":"REJECT_WITHOUT_FALLBACK",
                    "global_optimum":"NOT_CLAIMED", "whole_music_uniformity":"NOT_CLAIMED",
                    "source_native_and_reader_qualification":"NOT_RUN_BY_SUPPORT"},
                "owners":["planning.automatic_music","planning.strategy_request","notation.instrument_resources","notation.strategy_materials","composition.planned_strategy","dataset.composition_strategy"],
                "scope":"Current public request selects only unspecified slots. Explicit parts, instruments, rhythm, harmony and presentation remain authoritative. Pre-event resource intersections, functional arrivals, role materials, section state, joint guitar strings and eligible context symbols share typed source owners.",
                "limits":"Current automatic policy only; historical automatic/strategy wire inputs are explicitly retired. Finite resource/candidate constraints may reject. Native/readback coverage is per actual source, view and font; it is not universal instrument or conjunction qualification.",
                "qualification":"Support does not execute source/native/readers. Refer to current accepted receipts; physical playability, ornament audio and whole exact ink are not computed."},
            "development":{"policy_id":"rule-sampled-development-music-v1",
                "page_target_selection":"development_policy=purpose-driven-development-v1 with explicit music_style",
                "owners":["notation.music_development","composition.tonal_melody","composition.constrained_voicing","dataset.music_development"],
                "scope":"Bounded 4..128-bar whole-piece purposes; earlier material references, ordered contour preference, exact rhythm augmentation/diminution, role responses, harmonic activity, register and expression. Public fixed_music_reflow preserves the musical source.",
                "limits":"Harmonic adaptation is not literal pitch copying. Existing range, cadence, tendency and finite graph guards remain. Ordered near-clone signatures ignore identities and global transpose; human musicality and listening tension are not computed.",
                "qualification":"Actual source, all required views and native products require their own qualification."},
            "advanced_tonality":{"policy_id":"rule-sampled-advanced-tonal-music-v1",
                "page_target_selection":"Explicit music_style and advanced_harmony with advanced-functional-vocabulary-v1",
                "styles":["chromatic-instrumental-v1","strict-four-part-v1","modal-extended-v1"],
                "owners":["notation.advanced_tonality","notation.strict_voices","composition.tonal_melody","composition.constrained_voicing","dataset.advanced_tonality"],
                "scope":"Closed applied/borrowed/Neapolitan/It-Fr-Ger/altered-dominant productions; target spelling and lane tendencies; automatic common/chromatic/direct/dim7/V7-Ger modulation with sole key_changes authority. Timed appoggiatura/escape/pedal/retardation; Dorian/Mixolydian and selected 11/13/sus/add recipes.",
                "strict":"Diatonic logical S/A/T/B piano reduction with joint exact candidate graph, spacing/doubling/parallel/direct-motion/cadence constraints. Not vocal parts, general counterpoint or human playability.",
                "limits":"Finite source and instrument intersections may reject. Modal colors do not inherit every strict tendency. No arbitrary modern harmony, quartal, twelve-tone or universal instrument combination support.",
                "qualification":"NOT_RUN_BY_SUPPORT; actual source, native pages and independent package reader are separate evidence."},
            "tonal_grammar":{"policy_id":"rule-sampled-tonal-music-v1",
                "styles":["tonal-instrumental-v1","guitar-pop-v1"],
                "owners":["notation.tonal_grammar","composition.tonal_melody","dataset.tonal_grammar"],
                "scope":"Explicit 3/4,4/4,6/8; initial major or natural/harmonic/melodic minor; functional timed harmony, phrase cadence, exact finite melody/voicing lanes and pre-event nonchord roles. Explicit harmony must match its declared functional plan or reject; it is never replaced.",
                "limits":"Existing instrument/register/finite graph bounds remain. Guitar-pop uses its actual finite I/IV/V/vi and V7 shape intersection. No automatic key change or strict chorale in this profile. A finite domain may be empty.",
                "qualification":"Support/source feasibility is not native/product coverage; every actual case requires qualification."},
            "policy_id":"controlled-score-variation-v1", "levels":["balanced","detailed"],
            "difficulty": {"policy_id":"difficulty-conditioned-variation-v1", "grades":["D1","D2","D3","D4","D5"],
                "part_profile_v2": {"policy_id":"difficulty-conditioned-variation-v2", "batch_policy":"coverage-balanced-music-v2",
                    "scope":"Grouped piano and flute/clarinet/cello: five form graphs, 8/16/24 body bars, optional common metric-v2 pickup; kit and sustained retain their eight-bar owner.",
                    "obligations":"D4/D5 wind: two separated development windows per original part, actual rests/reentry and per-part expression; original bass locks remain binding. D5 distributes wind tuplets/nesting/32nd notes. Kit D5 selects separate groove windows and independent kick timing.",
                    "authority":"Common form graph and component compiler owns automatic schedules. Explicit competing rhythm/expression/register plans reject; sparse hand/finger and the existing explicit ottava annotation retain their owners.",
                    "reader":"Dataset.difficulty(parent_id) includes actual per-part attacks, rests, tuplets, expressions and bass motion windows. Native geometry is not inferred from source.",
                    "limits":"Closed explicit context, not all families or arbitrary Cartesian combinations; not a certified human grade."},
                "scope":"Existing grouped piano/trio 8,16,24 bars; two-voice kit8; sustained-v3 D4/D5 only8; 4/4 or6/8.",
                "owner":"notation.difficulty", "reader":"dataset.difficulty / Dataset.difficulty(parent_id)",
                "meaning":"Internal notation/musical complexity, not calibrated human difficulty. Actual events and native products require separate verification.",
                "authority":"Pre-event cell/activity/texture/register choices; explicit harmony and voicing locks remain binding.",
                "observation":"NOT_OBSERVED_BY_SUPPORT_QUERY"},
            "form_v2":{"policy_id":"controlled-score-variation-v2", "forms":["binary","ternary","rondo","theme_variations","through_composed"],
                  "pickup":{"policy_id":"composable-metric-rhythm-v2", "duration_authority":"grammar.pickup_duration", "scope":"9..64 source containers include pickup; body sections total N-1. Initial 4/4 or6/8, pickup1/8,1/4,3/8whole, at most two bar-start changes to3/4,4/4,6/8. Actual time prefix excludes the metric-strength phase. Old metric-v1 still rejects pickup; native/view qualification is separate."},
                "scope":"Explicit common three-voice piano or flute/clarinet/cello, 8..64 bars, 4/4 or 6/8, timed structured harmony. The common compiler owns form, metric windows, expression and register plans; policy-only metric declarations are allowed, competing explicit plans reject.",
                "bass":"Developed unlocked bass uses phrase-register-bass-v1 octave selection and pre-event spelled chord-member cells; fixed bass octaves/degrees, root/cadence, sustain order and existing finite voicing objective remain authoritative.",
                "register":"One deterministic hard-obligation-compatible register plan, followed by existing exact pitch feasibility. No hidden register retry or expanded instrument maxima.",
                "piano_texture":"planned-piano-textures-v2 keeps the old v1 32-bar limit and admits this explicit 64-bar context.",
                "ottava":"Optional existing ottava owner through planned-expression-ottava-v1; no sounding-pitch change."},
            "streams":["structure","motive","rhythm","activity","register","texture","expression"],
            "authority":"Explicit selector compiles existing component plans before events; duplicate explicit plans reject.",
            "dependencies":"Register windows constrain shared pitch/voicing feasibility. Hard explicit bass and ties remain authoritative; a degenerate legal window need not move that voice. Rhythm/motive do not consume register seed or presentation.",
            "texture":"Three-voice planned piano: offbeat chords, pre-event lane arpeggiation and sustained chords. Finite DP optimum is over full-voicing envelope decision cells, not every unconstrained arpeggio activity graph.",
            "limits":"Grouped 8..32 bars in 4/4 or 6/8; existing eight-bar sustained piano and two-voice kit owners. Pitched project register profiles; no pitch for drums or unresolved slash.",
            "observation":"NOT_OBSERVED_BY_SUPPORT_QUERY"},
        "source_timed_performance": {"owner":"notation.source_performance.preview",
            "policy_id":"source-timed-performance-v1","tempo_policy":"anchored-tempo-curve-v2",
            "scope":"Global tempo/note timing preview: Fraction/Decimal integration, explicit metric equality and fermata hold; SMF type1 performed-time grid. Dynamics/articulation/audio are not applied.",
            "reader":"dataset.source_performance.validate_bytes","observation":"NOT_OBSERVED"},
        "quartet_all_part_views": {"owner": "notation.view_bundles.validate_music_selection",
            "request_field": "music.views.bundle_policy", "policy_id": VIEW_BUNDLE_POLICY,
            "part_ids": list(PART_IDS), "view_ids": list(VIEW_IDS),
            "maximum_selected_parts": len(VIEW_IDS), "ordinary_maximum_selected_parts": 2,
            "observation": "NOT_OBSERVED",
            "limits": "The explicit all-four selection requires the existing closed quartet interaction context. General part selection remains bounded by its request owner."},
        "folded_page_capture": {"owner": "geometry.fold_capture_policy.normalize_slot",
            "profile": FOLD_PROFILE, "maximum_fold_operations": MAX_FOLDS,
            "small_nonoccluding_corner": {"policy_id": SMALL_POLICY, "request_schema": REQUEST_SMALL,
                "geometry_owner": "geometry.fold_policy.normalize_folds",
                "admission_owner": "optics.corner_preservation.validate_small_corner_preservation",
                "scope": "One explicitly selected corner with nested parallel hinges and bounded signed prefix rotations. Actual clean staff, nonstaff and nonwhite support must remain clear; front-facing, nonoverlapping and frame gates remain required.",
                "observation": "NOT_OBSERVED"},
            "wide_self_occluding_fold": {"policy_id": FOLD_POLICY, "request_schema": REQUEST_V2,
                "scope": "Existing wide fold geometry and categorical visibility have separate source/sampling/readback requirements. The user's final small-corner product does not qualify wide occlusion or its withdrawn witness.",
                "observation": "NOT_OBSERVED"}},
        "piano_accompaniment_patterns": {"owner": "notation.accompaniment_patterns",
            "request_field": "music.polyphony", "policy_id": "piano-accompaniment-patterns-v1",
            "patterns": ["broken_eighths", "offbeat_chords"], "piano_voice_count": 3, "chord_size": 3,
            "phrase_measures": [2, 4], "requires": ["4/4", "piano_grand_staff", "C1 continuity", "rest_plan=none"],
            "measurement_owners": ["dataset.accompaniment_patterns", "dataset.printed_density"],
            "metered_combination": {"policy_id": "metered-piano-accompaniment-v1",
                "requires": ["role-aware-phrase-continuity-v2", "bar-meter-timeline-v1", "major", "normal"],
                "meters": [[4, 4], [3, 4]], "measure_count": [4, 16], "page_count": 1,
                "slots": "8 in 4/4; 6 in 3/4", "time": "exact source prefix sums",
                "meter_ink_owner": "dataset.meter_timeline_ink",
                "capture_meter_visibility": "NOT_COMPUTED", "MIDI_meter_meta_events": "NOT_COMPUTED"},
            "limits": "Ordered phrase alternation, beat-local eighth runs or real eighth rests and three-tone offbeat chords. Separate from sustained fast-window thresholds. No global voice-leading, performance, additional parts or expanded notation."},
        "sustained_polyphony": {"owner": "core.polyphony.normalize_polyphony", "request_field": "music.polyphony",
            "families": ["piano_grand_staff", "piano_vocal"], "defaults": normalize_polyphony({}),
            "textures": list(TEXTURES),
            "meter_extension": {"policy_id": METER_POLYPHONY_POLICY,
                "meters_and_groups": [{"meter":list(meter),"beat_groups":list(groups)} for meter,groups in METER_GROUPS.items()],
                "phrase_entry": "One slashed two-note nonmetrical grace group on the actual melody entry of each four-bar fast window."},
            "measurement_owners": ["dataset.music_density", "dataset.printed_density"],
            "limits": "V1 retains complete 4/4; explicit v2 adds complete 3/4 and 6/8 with metric fast beams and tuplets. Three or four piano voices; every declared four-bar fast window requires independently recomputed fast-time and other-rhythm overlap. Partial chord ties retain exact leaf/time ownership. Fixed source pressure packing does not certify actual ink clearance; no performance or fingering solver."},
        "extended_tuplets": {"owner": "planning.grammar_request.normalize_grammar",
            "request_fields": ["music.grammar.rhythm_targets", "music.grammar.tuplet_presentation"],
            "targets": [t for t in EXTENDED_RHYTHM_TARGETS if t.startswith("rhythm:tuplet_")],
            "limits": "Complete in-bar rational groups, optional adjacent ratios, number/ratio glyphs, bracket policy and beam subdivision. Each actual selected-font SVG and portable source-member/visual binding must pass; no nested or cross-bar groups."},
        "printable_page": {"owner": "core.page_layout.PageLayout", "request_field": "music.page_layout",
            "defaults": PageLayout().as_mapping(), "page_formats": sorted(FORMATS),
            "measurement_policy": MEASUREMENT_POLICY,
            "limits": "Auto phrase length is planned before events; fixed music supports explicit breaks. Final source-bound system bands, printable margins, gaps, staff size, notehead size and collision gates determine admission per page."},
        "paper_material": {"owner": "degradation.paper_material_spec.PaperMaterialCaptureSpec",
            "request_field": "capture.specs[].material_policy", "capture_only_request_field": "captures[].material_policy", "policy_id": MATERIAL_POLICY,
            "algorithm_id": MATERIAL_ALGORITHM_ID, "map_kind": MATERIAL_MAP_KIND,
            "deep_residual": {"owner": "degradation.deep_residual.DeepResidualCaptureSpec",
                "policy_id": DEEP_POLICY, "algorithm_id": DEEP_ALGORITHM, "map_kind": DEEP_MAP_KIND,
                "preset": "crumpled_flattened", "height_gain_from_matched_v2_challenge": dict(HEIGHT_GAIN),
                "displacement_lipschitz_limit": DeepResidualMap.maximum_displacement_lipschitz,
                "sampling_policy": DEEP_SAMPLING_POLICY,
                "limits": "Explicit strong/dramatic geometry; same topology, camera, pigment and light parameters as v2 challenge. Global injectivity and shared exact inverse remain required; image, staff and appearance fields share local antialias sampling. Self-occlusion unsupported and visible ink NOT_COMPUTED; each dense scene still requires actual glyph qualification."},
            "limits": "Existing paper presets with explicit material policy; dried liquids remain source-UV material with separate support and ink transmittance. Repeated liquid instances and declared UV placement are bounded by the request owner; no self-occlusion or calibrated camera claim."},
        "accepted_clean_capture": {"owner": "execution.clean_capture.execute_clean_capture", "command": "capture",
            "source_kind": CAPTURE_SOURCE, "product_schema": CAPTURE_PRODUCT,
            "limits": "Exact accepted clean page IDs and image digests select source/view/font/page bindings. A new destination retains complete selected parent graphs; new children have independent portable readback and zero native music-generation loads."},
        "single_page_optics": {"owner": "optics.capture_policy", "profile": PROFILE,
            "request_schema": REQUEST, "presets": list(OPTICAL_PRESETS),
            "recommended_slots": recommended_slots(), "selected_page_slots": "pages[].capture_ids",
            "local_corner_curl": {"policy": CORNER_SHEET_POLICY, "status": "SUPPORTED_REQUIRES_ACTUAL_PRODUCT_OBSERVATION",
                "scope": "One A4 source page and one bounded local corner. Standalone optics permits the existing optional basic normal light. The explicit P3B material policy separately admits AGE1/base/show-through on flat or this corner; radial, lens, sensor, liquids and other material combinations still use their closed owner guards. The actual triangle map carries RGB, staff, visual and masks; exact visible ink remains NOT_COMPUTED.",
                "material_conjunction": {"policy_id": POLICY_SHOW_THROUGH_CORNER,
                    "owner": "optics.capture_policy.normalize_slot",
                    "component_owner": "optics.paper_material_policy.validate_components",
                    "observation": "NOT_OBSERVED"}},
            "radial_geometry": {"policy_id": RADIAL_POLICY, "owner": "geometry.radial_map.RadialSheetMap",
                "request_field": "captures[].radial", "k1_range": [-.12, .12], "k2_range": [-.04, .04],
                "principal_point_uv_range": [.25, .75], "scope": "Weak barrel/pincushion after world-sheet perspective and before final canvas fit; all-zero uses historical map.",
                "admission": "Complete disk eigenvalue extrema, bounded residual inverse and nonlinear boundary containment; one shared RGB/truth sampler."},
            "effect_owners": {"paper_uv": ["droplets", "illumination", "sleeve"],
                "camera_raster": ["lens"], "logical_sensor": ["sensor"]},
            "diversity": {"policy_id": OPTICS_POLICY_V2,
                "components": {"illumination": SHADOW_POLICY, "droplets": SPLATTER_POLICY,
                    "lens": LENS_POLICY, "sleeve": SLEEVE_POLICY},
                "shadow_shapes": list(SHADOW_SHAPES), "drop_shapes": list(DROP_SHAPES),
                "light_footprints": dict(FOOTPRINT_MODELS),
                "recipes": {"policy_id": RECIPE_POLICY, "names": sorted([*STUDIES, "balanced-pairwise"]),
                    "components": list(COMPONENTS), "realization": "Explicit seed/variant/instance IDs; stored parameters must exactly regenerate from recipe intent."},
                "small_features": {"policy_id": SMALL_FEATURE_POLICY, "families": list(SMALL_FEATURES),
                    "maximum_anchors": MAX_ANCHORS, "maximum_page_roi_pixels": MAX_PAGE_PIXELS,
                    "limits": "Source-owned bounded image proxies; contact, missing support and over-budget windows are UNKNOWN, not qualified successes. Historical tile gate remains required."},
                "metric_distribution": {"recipe_policy": DIVERSITY_RECIPE_POLICY,
                    "shadow_policy": METRIC_SHADOW_POLICY, "shadow_shapes": list(METRIC_SHAPES),
                    "shadow_count_range": [0, 4], "units": "size/softness in paper millimetres, center in UV, rotation in metric plane",
                    "deposition_modes": ["brush-fan", "sparse", "few-clusters"], "drop_sampling_policy": AREA_POLICY,
                    "maximum_drops": 96, "reflection_observation": "Optional per-light transient/source or bounded final-camera model diagnostics; target-guided positives explicitly labelled.",
                    "limits": "New hand/phone shapes and correlated deposition; existing finite-light physics reused. Planned counts and actual image support remain separate."},
                "sensor_feature_requirements": {"policy_id": SENSOR_FEATURE_POLICY,
                    "request_field": "optics.feature_quality", "required_families": list(SMALL_FEATURES),
                    "minimum_height_cells": dict(MINIMUM_HEIGHT), "limits": dict(SENSOR_FEATURE_LIMITS),
                    "scope": "Final RGB8 projected onto global logical cells; required UNKNOWN is unmet; no reconstruction of latent sensor signal or recognition."},
                "limits": "V1 omission preserved. Explicit instances have no random placement; shared light IDs require equal directions. New sleeve up/roll pose rejects parallel charts; bow/wrinkle heights affect shading normals only. Positive finite PSFs use stored-grid pixels independently of the logical sensor. No flow or recognition guarantee."},
            "limits": "Explicit profile only. Whole-page injective curvature, one geometric sampling pass per distinct appearance, spatial lens haze, compact dispersed droplets, procedural direct/ambient shadow, thin sleeve reflection and logical sensor capture. Exact amodal truth and enabled diagnostic arrays remain aligned. No scene, cover, opaque occlusion, crop, default liquid flow, calibrated optics or exact visible glyph ink."},
        "world_sheet_capture": {"owner":"geometry.sheet_construction.build_sheet_surface",
            "presets":["macro_crumple","thick_book_leaf"], "geometry_policy":"world_triangle_sheet_v1",
            "request_fields":["captures[].sheet","captures[].material"],
            "material_policy":"surface-liquid-material-v1",
            "limits":"Explicit UV/world triangle mesh, actual normal light and directional sampling; distinct clean and camera frames. Every projected triangle and boundary participates in global non-overlap admission. Historical maps and inverse tolerances remain separate. Exact visible glyph ink and calibrated fluid physics are not computed."},
        "adjacent_book_scene": {"owner":"execution.book_scene_product.SceneProductExtension",
            "request_schema":"omr_clean_capture_request_v2", "product_schema":"omr_clean_capture_scene_product_v1",
            "package_schema":"omr_portable_scene_dataset_v1", "reader":"dataset.reader.Dataset.load_scene",
            "partial_policy_id": PARTIAL_SCENE_POLICY,
            "limits":"Two actual adjacent pages of one source/view/font under one perspective camera; separate page truth, asymmetric fore-edge stacks, categorical depth visibility and exact raw crops. Historical policy requires front-visible disjoint printed leaves. The explicit partial policy adds world-geometric directional shadows and an attached cover occluding printed content, with distinct amodal/visible surface and staff targets; general self-overlapping printed leaves and exact visible glyph contribution remain unsupported."},
        "compact_satb": {"owner": "core.compact_satb.project_compact_satb", "request_field": "music.views.compact_satb",
            "display_policy": CompactScoreView.__dataclass_fields__["display_policy"].default,
            "limits": "Four ordered SATB semantic parts and voices map to two display staves with independent layers, stems and lyric verses; source identities remain bound. Each selected font and view requires actual engraving qualification."},
        "instrument_techniques": {"owner": "core.instrument_techniques.normalize_techniques",
            "request_field": "music.techniques", "policy_id": TECHNIQUE_POLICY,
            "state_axes": {axis: {"default": DEFAULTS[axis],
                "values": sorted(value for candidate, value in STATE_TEXT if candidate == axis),
                "instruments": sorted(instrument for instrument in INSTRUMENTS if eligible(instrument, axis))}
                for axis in sorted({axis for axis, _ in STATE_TEXT})}, "bowing_instruments": sorted(BOWED_STRINGS),
            "limits": "Declared instrumental parts own typed persistent states and note-attached bowing marks; ordinary expression text does not create state. Timbre and technique playback are not computed."},
        "instrument_techniques_v2": {"owner": "core.instrument_techniques.normalize_techniques",
            "request_field": "music.techniques", "policy_id": TECHNIQUE_POLICY_V2,
            "state_axes": {axis: {"default": DEFAULTS[axis],
                "values": sorted(value for candidate, value in STATE_TEXT_V2 if candidate == axis),
                "instruments": sorted(instrument for instrument in INSTRUMENTS if eligible_technique_axis(instrument, axis))}
                for axis in sorted({axis for axis, _ in STATE_TEXT_V2})},
            "harmonics": "Explicit base/touch/sounding owners; the touch diamond is a reference and adds no attack.",
            "double_stops": "Declared bounded string chord leaves with independent source and interval validation.",
            "observation": "NOT_OBSERVED_BY_SUPPORT_QUERY",
            "limits": "Finite compatible persistent axes and real note owners. Pizzicato with wood bow rejects. Timbre, resonance and human playability are NOT_COMPUTED."},
        "guitar_instructions": {"owner": "notation.guitar_instructions",
            "request_field": "music.tablature.instructions", "policy_id": GUITAR_POLICY,
            "point_kinds": sorted(GUITAR_POINTS), "span_kinds": sorted(GUITAR_SPANS),
            "observation": "NOT_OBSERVED_BY_SUPPORT_QUERY",
            "limits": "Actual leaf/string/fret and exclusive span endpoint ownership in standard and TAB views; technique sound and playability NOT_COMPUTED."},
        "tablature_bends_v2": {"owner": "notation.fretted_bends",
            "request_field": "music.tablature.bends", "policy_id": BEND_POLICY_V2,
            "kinds": list(BEND_KINDS_V2), "observation": "NOT_OBSERVED_BY_SUPPORT_QUERY",
            "limits": "Explicit one/two-semitone base-note curve across a validated tie chain; no pitch replacement or expressive playback claim."},
        "percussion_techniques": {"owner": "notation.percussion_techniques",
            "request_field": "music.percussion.technique_plan", "policy_id": HIT_POLICY,
            "variants": sorted(HIT_VARIANTS), "observation": "NOT_OBSERVED_BY_SUPPORT_QUERY",
            "limits": "Declared unpitched snare occurrences retain independent kit voices and a local display/preview map. Pitched marimba uses the existing pitched-instrument owner, not a fake drum pitch."},
        "tablature_bends": {"owner": "core.tab_bends.normalize_bends", "request_field": "music.tablature.bends",
            "policy_id": "fretted-single-note-bend-v1", "display_policy": "source-owned-tab-bend-svg-v1",
            "limits": "One fretted guitar attack in one measure; half/whole bend, hold and release; explicit source-time knots, standard/TAB final-SVG adapter. Playback NOT_COMPUTED; pre-bend, chords, ties and H/P combinations excluded."},
        "mixed_tuplets": {"owner": "core.mixed_tuplets.normalize_mixed", "request_field": "music.grammar.mixed_tuplet",
            "policy_id": "mixed-duration-tuplet-cells-v1", "limits": "One-bar unequal cells, optional final rest, visible brackets, no beams, spans 1/8,1/4,1/2; no nesting or cross-bar groups."},
        "phrase_continuity": {"owner": "notation.phrase_continuity.normalize_continuity",
            "request_field": "music.grammar.continuity", "policy_id": "role-aware-phrase-continuity-v1",
            "limits": "4/4 lead-sheet or explicit sustained piano v1 simple three/four streams. Fixed source-bound phrase register/gesture, at most twelve pitch/voicing candidates and independent replay. No lyric/TAB/partial tie/cross-staff/nested conjunction, global optimizer, new rhythm archetypes or playability claim. Native/product observation is separate."},
        "structured_harmony": {"owner": "planning.harmony_request.check_context",
            "policy_id": HARMONY_POLICY, "request_field": "music.harmony",
            "qualities": sorted(BASE_DEGREES), "degree_reference_semitones": {str(k): v for k, v in REFERENCE.items()},
            "display_conventions": sorted(SUFFIXES), "maximum_symbols": 8, "maximum_degree_operations": 2,
            "limits": "H1: explicit 4/4 lead, piano-vocal or bounded ensemble. Planned schedule: bounded one-part 4/4 lead and C1 sustained three/four-voice piano; explicit structured recipes drive actual tone pools while existing roots/rhythm/cadences remain. No planned N.C., TAB, new rhythm-section or arbitrary notation conjunction. H1 N.C. stays rootless single-lead only. ASCII display; code support is not font/view/product observation."},
        "structured_harmony_extensions": {"owner": "planning.harmony_request.check_context",
            "policy_id": EXTENSIONS_POLICY, "request_field": "music.harmony",
            "allocation_algorithm": ATTACK_ALGORITHM, "qualities": sorted(BASE_DEGREES),
            "degree_reference_semitones": {str(k): v for k, v in reference_for_policy(EXTENSIONS_POLICY).items()},
            "maximum_degree_operations": operation_limit(EXTENSIONS_POLICY), "maximum_symbols": 8,
            "display_conventions": sorted(SUFFIXES),
            "composable_selector": {"policy_id": COMPOSITION_POLICY, "owner": "notation.music_features.check_scope",
                "scope": "The limits below retain their omitted-selector meaning. With the explicit selector, the common owner checks the actual planned H3+C1+A1 intervals and shared presentations; code acceptance is not native/product qualification."},
            "limits": "Explicit normal-register 4/4, four to eight bars, fixed one-page A4 full score. Single lead or existing wordless piano-vocal broken eighths; surviving compound 11/13 degrees occupy the first eligible upper attacks with exact spelling and the existing register radius nine. Lead-only N.C.; no slash, parts, grammar/C1/H2, quartet, TAB, polyphony, repeats, compact text lanes or new lyric grammar. Source, actual native labels and product observation remain separate; playback and fingering are not computed."},
        "nested_tuplets": {"owner": "core.nested_tuplets.normalize_nested",
            "request_field": "music.grammar.nested_tuplet", "policy_id": "nested-tuplet-cells-depth2-v1",
            "limits": "Opt-in lead-sheet one-voice 4/4, one child in a quarter-span outer cell; local 3:2/5:4, optional inner rest, visible un-beamed groups. Source and native ancestry are required. Printed nested playback is NOT_COMPUTED; exact source attacks use the independent metrical projection. Wider native/font/page qualification is separate."},
        "tablature_techniques": {"owner": "core.tablature_techniques.normalize_techniques",
            "request_field": "music.tablature.techniques", "policy_id": TAB_POLICY,
            "display_policy": DISPLAY, "kinds": list(KINDS), "instruments": sorted(TUNINGS),
            "limits": "Bounded same-string monophonic endpoints require legal fret, direction and time relationships, with source-bound standard and TAB geometry. Complex technique playback is not computed."},
        "planned_piano_joint": {"owner": "composition.musical.build_musical_intent",
            "request_fields": ["music.grammar", "music.notation.joints"], "family": "piano_vocal",
            "grammar_policy": GRAMMAR_POLICY, "notation_policy": COMMON_POLICY, "joints": joints,
            "limits": "Explicit common-policy joints reserve valid half-bar rhythm cells before event IDs. Paired tremolo and another voice's slur share time; the requested beam joint also binds same-part cross-staff events. Legacy standalone replacement packets are excluded from planned grammar."}}


def support_report(result=None, *, plan=None, diagnostics=(), diagnostic_summary=None):
    from score_data_generator.notation.registry import control_vocabulary, REGISTRY_VERSION
    from score_data_generator.planning.generation_request import BASE_FAMILIES, PRODUCT
    from score_data_generator.planning.grouped_request import GROUPED_FAMILIES
    from score_data_generator.planning.musical_request import MUSICAL_FAMILIES
    from score_data_generator.degradation.strong_spec import STRONG_CAPTURE_PRESETS
    from score_data_generator.degradation.paper_spec import PAPER_PRESETS, LIQUID_EFFECTS
    from score_data_generator.core.layout_candidates import default_layout_candidates
    from score_data_generator.core.percussion import KIT, KIT_MAP_ID
    from score_data_generator.notation.percussion_registry import METERED_KIT_MAP_ID, kit_mapping
    from score_data_generator.planning.capture_plan import CAPTURE_PRESETS
    from score_data_generator.supervision.loader import TARGET_ROLES
    from .notation_support import notation_support
    from .music_support import music_extensions
    from .capability_observation import musical_capability_report
    result = result or {}
    from score_data_generator.notation.instrument_registry import POLICY as INSTRUMENT_POLICY, INSTRUMENTS, PRESETS
    coverage = result.get('coverage', {})
    accepted = Counter((row['metadata']['music']['family'] for row in result.get('outcomes', {}).values() if row['status'] == 'PASSED'))
    counts = coverage.get('notation', {}).get('parent_target_counts', {})
    parents = {p['score_id']: p for p in plan.parents} if plan else {}
    rejected = Counter((parents[identity]['family'] for identity, outcome in result.get('outcomes', {}).items() if outcome['status'] == 'REJECTED' and identity in parents))
    repairs = [{'sample_id': receipt['source_parent']['score_id'], 'source_plan_id': receipt['source_plan_id'], 'original_status': receipt['source_outcome']['status'], 'original_reason_code': receipt['source_outcome']['reason_code'], 'this_run_status': result.get('outcomes', {}).get(receipt['source_parent']['score_id'], {}).get('status', 'NOT_OBSERVED'), 'same_music_not_a_new_independent_parent': True} for receipt in (plan.content.get('repair_sources', []) if plan else [])]
    return {'schema_version': 'omr_generator_support_query_v1', 'product_profile': PRODUCT, 'scope': 'Generator and pre-training data product only; model fitting/recognition is outside current completion scope.', 'families': {name: {'implementation': 'BOUNDED', 'accepted_parents': accepted[name], 'rejected_parents': rejected[name], 'parameter_limits': _parameter_limits(name, musical=name in MUSICAL_FAMILIES and (plan is None or plan.content.get('schema_version') == 'sdg_factory_plan')), 'observation': 'RECORDED' if accepted[name] else 'REJECTED_ONLY' if rejected[name] else 'NOT_OBSERVED'} for name in (*BASE_FAMILIES, *GROUPED_FAMILIES, 'lead_sheet')}, 'notation_registry': REGISTRY_VERSION, 'declarative_instrumentation': {'policy_id': INSTRUMENT_POLICY, 'request_field': 'music.instrumentation', 'family_lineage': 'ensemble_score_bounded', 'presets': {k: list(v) for k, v in PRESETS.items() if k != 'rock_pop_fullkit'}, 'instruments': sorted(set(INSTRUMENTS) - {'drumset'}), 'limits': '1–8 parts, at most 8 staves; one voice per staff; selected bounded standard ranges and exact spelled transposition; no planned-grammar combination.'}, 'bounded_music_extensions': music_extensions(result, plan), 'current_musical_capabilities': musical_capability_report(plan, result.get('outcomes', {})), 'modern_tablature': {'policy_id': 'modern-string-tab-v1', 'request_field': 'music.tablature', 'instruments': ['guitar', 'electric_bass'], 'string_counts': [6, 4], 'native_backend': 'Verovio tab.guitar with qualified Liberation digits', 'diagram_backend': 'source-chord-grid-svg-v1', 'limits': 'Capo 0–5, per-string alternate tuning within two semitones, frets 0–12, distinct simultaneous strings; source-preserving TAB and standard views; bounded five-fret diagrams and contiguous same-fret barres; no complex technique playback.'}, 'metered_percussion': {'policy_id': 'metered-drum-patterns-v1', 'request_field': 'music.percussion', 'kit_map_id': METERED_KIT_MAP_ID, 'kit_instruments': sorted(kit_mapping(METERED_KIT_MAP_ID)), 'meters': [[3, 4], [4, 4], [6, 8]], 'densities': ['sparse', 'medium', 'dense'], 'notation': ['source-owned R/L sticking', 'open/closed hi-hat', 'bounded measured roll'], 'performance': 'NOT_COMPUTED'}, 'registered_controls': [{'feature': row.feature_key, 'mei_tag': row.mei_tag, 'native_class': row.native_class, 'performance_policy': row.performance_policy, 'accepted_parents': counts.get(row.feature_key, 0), 'observation': 'RECORDED' if counts.get(row.feature_key, 0) else 'NOT_OBSERVED', 'registration_is_not_font_or_combination_qualification': True} for row in control_vocabulary(include_percussion=True, include_piano_marks=True, include_opt_in=True)], 'notation_request_observations': notation_support(result, plan), 'observed_targets': counts, 'coverage_debt': coverage.get('notation', {}).get('coverage_debt', {}), 'capture': coverage.get('capture', {'observation': 'NOT_OBSERVED'}), 'request': deepcopy(plan.content.get('generation_request')) if plan else None, 'selected_plan_budgets': deepcopy(plan.content['budgets']) if plan else None, 'layout_policy_candidates': _layout_selection(plan), 'opt_in_features': _opt_in_features(), 'capture_presets': list(CAPTURE_PRESETS), 'strong_capture_presets': list(STRONG_CAPTURE_PRESETS), 'paper_capture_presets': list(PAPER_PRESETS), 'paper_liquid_effects': list(LIQUID_EFFECTS), 'paper_capture_assurance': 'Bounded globally injective UV spline surface, actual derivatives and source-UV dried liquids; support and ink transmittance are distinct from visibility.', 'strong_capture_assurance': 'New injective model; actual final staff distortion is measured per image, not implied by the preset name.', 'joint_coverage': coverage.get('broad_score', {'status': 'NOT_OBSERVED'}), 'musical_joint_coverage': coverage.get('broad_score', {}).get('musical', {'status': 'SUPPORTED_UNOBSERVED'}), 'fonts': _font_observations(result, plan, diagnostics), 'failure_reasons': dict(Counter((row['reason_code'] for row in result.get('outcomes', {}).values() if row['status'] != 'PASSED'))), 'rejection_diagnostics': diagnostic_summary or {'status': 'NOT_RECORDED'}, 'layers': {'semantic_MEI_visual_alignment': 'BOUNDED_IMPLEMENTED', 'staff_truth': 'FINAL_SVG_DERIVED_NOT_IMAGE_RECOGNITION', 'actual_staff_target_roles': list(TARGET_ROLES), 'latent_staff': 'GEOMETRY_NOT_SAMPLING_MASK_OR_VISIBLE_INK', 'visible_staff_ink': 'NOT_COMPUTED', 'rendered_staff_contribution': 'NOT_COMPUTED', 'one_line_staff_unit': 'NATIVE_DECLARED_UNIT_NOT_MEASURED_INTERLINE', 'unpitched_native_MIDI': 'NOT_COMPUTED', 'pitched_native_performance': 'EXISTING_SCOPED_GATES_RETAINED', 'kit_map_id': KIT_MAP_ID, 'kit_instruments': sorted(KIT), 'portable_export_loader': 'BOUNDED_IMPLEMENTED_NATIVE_ENGINE_NOT_REQUIRED'}, 'deferred_generator_features': {**{name: 'NOT_IMPLEMENTED' for name in ('unbounded_TAB_techniques', 'unbounded_choir', 'large_orchestra', 'organ', 'unbounded_cue_combinations', 'general_multilingual_lyrics', 'arbitrary_font_packages', 'self_occlusion_crop_tears', 'real_camera_calibration', 'large_dataset_release')}, 'self_occlusion_crop_tears': 'GENERAL_UNBOUNDED_SCOPE_NOT_IMPLEMENTED_SEE_BOUNDED_FOLD_POLICIES'}, 'out_of_scope': ['OCR', 'model_training', 'recognition_model', 'Score_Reconstruction_Engine'], 'same_music_repairs': {'sources': repairs, 'aggregate_original_cohort': 'NOT_COMPUTED', 'aggregate_requires_separate_explicit_repair_report': True, 'historical_roots_scanned': False}, 'observation_assurance': 'Recorded metadata bindings only; this query does not reverify or regenerate image payloads.', 'package_verification': 'bytes/schema/lineage only, not coverage or admission', 'training_admitted': False, 'recognition_prediction': False}
