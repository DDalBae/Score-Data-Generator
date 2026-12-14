"""Portable joins to immutable extension-harmony RUN, request and source bytes.

Only the explicit extension policy emits this authority. Historical H1/H2 and
quartet origins keep their existing contracts. No plan compiler, composer,
native renderer or image dependency is imported by this reader.
"""
from copy import deepcopy
from fractions import Fraction
import re

from score_data_generator.contracts.component_seeds import ComponentSeedTree
from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.notation.structured_harmony import (
    EXTENSIONS_POLICY, ATTACK_ALGORITHM, normalize_policy)
from .contract import canonical_digest, digest, portable_text, require

POLICY = "structured-harmony-source-authority-v1"
MAX_OWNER_BYTES = 64 * 1024 * 1024
_MUSIC_FIELDS = {'densities', 'register_profiles', 'concert_fifths', 'meters', 'measure_counts', 'page_counts', 'part_counts', 'textures', 'time_controls', 'navigation', 'rest_plan', 'harmony', 'views', 'continuity_spans', 'tie_at_page_boundary', 'continuity_policy', 'page_layout'}
_CONTEXTS = {"lead_sheet": (1, 0, "melody_harmony"),
             "piano_vocal": (2, 0, "broken_chord_bass")}


def _extension(value):
    return type(value) is dict and value.get("policy_id") == EXTENSIONS_POLICY


def _seed(root, name):
    return ComponentSeedTree.derive(root, (name,)).seed_for(name)


def _rank(root, count, name, index):
    order = sorted(range(count), key=lambda n: _seed(root, f"{name}/{n}"))
    return order.index(index)


def requested_control_matches(actual, requested):
    """Existing portable request/control value binding, shared without a producer."""
    return (all(actual.get(k) == requested[k] for k in
        ("kind", "text", "scope", "placement", "beat_unit", "beat_dots"))
        and actual.get("metronome_bpm") == requested["bpm"]
        and actual.get("anchor", {}).get("measure_index") == requested["measure_index"]
        and actual.get("anchor", {}).get("onset") == {
            "numerator": requested["onset"][0], "denominator": requested["onset"][1]}
        and (requested["part_id"] is None
            or actual.get("anchor", {}).get("part_id") == requested["part_id"]))


def _controls(rows, measures, part_count, *, metric_context=None):
    fields = {"kind", "text", "measure_index", "onset", "scope", "part_id", "placement",
              "bpm", "beat_unit", "beat_dots"}
    require(type(rows) is list and len(rows) <= 12, "HARMONY_RUN_TIME_CONTROLS")
    for row in rows:
        require(type(row) is dict and set(row) == fields and type(row["kind"]) is str
            and row["kind"] in {"tempo", "expression", "rehearsal"}
            and type(row["text"]) is str and re.fullmatch(r"[A-Za-z0-9 .-]{1,40}", row["text"])
            and type(row["measure_index"]) is int and 1 <= row["measure_index"] <= measures
            and type(row["onset"]) is list and len(row["onset"]) == 2
            and all(type(n) is int for n in row["onset"]) and row["onset"][1] > 0,
            "HARMONY_RUN_TIME_CONTROLS")
        onset = Fraction(*row["onset"])
        duration = metric_context[row["measure_index"] - 1].duration if metric_context is not None else 1
        require(0 <= onset < duration and row["onset"] == [onset.numerator, onset.denominator]
            and type(row["scope"]) is str and row["scope"] in {"global", "part"}
            and type(row["placement"]) is str and row["placement"] in {"above", "below"}
            and (row["scope"] == "global" and row["part_id"] is None
                or row["scope"] == "part" and row["part_id"] in {f"part_{n}" for n in range(1, part_count + 1)})
            and type(row["beat_unit"]) is int and type(row["beat_dots"]) is int
            and (row["beat_unit"], row["beat_dots"]) in ({(4, 0), (8, 0), (4, 1)} if metric_context is not None else {(4, 0)})
            and (row["bpm"] is None or row["kind"] == "tempo" and type(row["bpm"]) is int
                and 40 <= row["bpm"] <= 200), "HARMONY_RUN_TIME_CONTROLS")
        denominator = (onset * 4).denominator
        for prime in (2, 5):
            while denominator % prime == 0:
                denominator //= prime
        require(denominator == 1, "HARMONY_RUN_TIME_CONTROLS")


def _intent(music, family, root, count, local):
    """Independently reconstruct the closed new conjunction, not score events."""
    require(type(music) is dict and set(music) == _MUSIC_FIELDS and (family in _CONTEXTS), 'HARMONY_RUN_CLOSED_REQUEST')
    parts, verses, texture = _CONTEXTS[family]
    for key, allowed in (('densities', {'sparse', 'medium', 'dense'}), ('concert_fifths', set(range(-2, 3))), ('measure_counts', set(range(4, 9)))):
        values = music[key]
        value_type = str if key == 'densities' else int
        require(type(values) is list and values and all((type(v) is value_type for v in values)) and (len(values) == len(set(values))) and (set(values) <= allowed), 'HARMONY_RUN_CHOICE_AXES')
    require(music['register_profiles'] == ['normal'] and music['meters'] == [[4, 4]] and all((type(n) is int for n in music['meters'][0])) and (music['page_counts'] == [1]) and (music['part_counts'] == [parts]) and ([0] == [verses]) and (music['textures'] == [texture]) and all((type(n) is int for key in ('page_counts', 'part_counts') for n in music[key])) and (music['rest_plan'] == 'none') and (music['navigation'] == 'none') and (music['continuity_spans'] == []) and (music['tie_at_page_boundary'] is False) and (music['continuity_policy'] in {'all_selected_pages', 'multi_page_only'}), 'HARMONY_RUN_CHOICE_AXES')
    require(type(music['views']) is dict and music['views'] == {'part_indices': [], 'page_count': 1, 'compress_rests': False, 'written_policy': 'written', 'parent_count': None} and (type(music['views']['page_count']) is int) and (music['views']['compress_rests'] is False), 'HARMONY_RUN_FULL_SCORE_SELECTION')
    policy = normalize_policy(music['harmony'])
    require(policy == music['harmony'] and _extension(policy) and (policy['display'] is True) and (policy['slash_bass'] is False) and (family == 'lead_sheet' or all((r['kind'] != 'no_chord' for r in policy['symbols']))), 'HARMONY_RUN_POLICY_SCOPE')
    choose = lambda key: music[key][_rank(root, count, f'{family}/{key}', local) % len(music[key])]
    measures, density, fifths = (choose('measure_counts'), choose('densities'), choose('concert_fifths'))
    from .page_policy import validate_page_policy
    page = music['page_layout']
    validate_page_policy(page)
    breaks = page['exact_breaks']
    require(page['profile'] == 'standard' and page['length_mode'] == 'fixed' and (page['page_format'] == 'A4_portrait') and ('text_lanes' not in page) and ('part_labels' not in page) and (len(breaks) == 1) and all((sum(breaks[0]) == n for n in music['measure_counts'])) and all((len(policy['symbols']) <= n + n // 2 for n in music['measure_counts'])), 'HARMONY_RUN_FIXED_A4_PAGE')
    _controls(music['time_controls'], min(music['measure_counts']), parts)
    targets = {'topology:staff_groups', 'music:phrase_plan', 'harmony:timed_symbols'}
    if family == 'piano_vocal':
        targets.add('texture:broken_chord_bass')
    targets.update(('time:' + row['kind'] for row in music['time_controls']))
    if any((row['bpm'] for row in music['time_controls'])):
        targets.add('time:metronome_glyph')
    return ({'schema_version': 'sdg_musical_intent', 'measure_count': measures, 'page_count': 1, 'meter_count': 4, 'meter_unit': 4, 'part_count': parts, 'texture': texture, 'concert_fifths': fifths, 'register_profile': 'normal', 'time_controls': deepcopy(music['time_controls']), 'navigation': 'none', 'rest_plan': 'none', 'harmony': deepcopy(policy), 'targets': sorted(targets), 'page_layout': deepcopy(page)}, density)


def validate_run_owner(owner, result=None, journal=None):
    plan = owner.get('plan', {}) if type(owner) is dict else {}
    parents = plan.get('parents', ()) if type(plan) is dict else ()
    request = plan.get('generation_request', {}) if type(plan) is dict else {}
    groups = request.get('families', ()) if type(request) is dict else ()
    if type(plan) is dict and type(plan.get('algorithms')) is dict and (plan['algorithms'].get('dispatch') == 'composable-music-v1') or (type(parents) in {list, tuple} and any((type(p) is dict and 'composition' in p for p in parents))) or (type(groups) in {list, tuple} and any((type(g) is dict and type(g.get('music')) is dict and ('composition' in g['music']) for g in groups))):
        from .composition_source_authority import validate_run_owner as validate_composition_owner
        return validate_composition_owner(owner, result, journal)
    active = any((type(p) is dict and type(p.get('intent')) is dict and _extension(p['intent'].get('harmony')) for p in parents)) if type(parents) in {list, tuple} else False
    active = active or (any((type(g) is dict and type(g.get('music')) is dict and _extension(g['music'].get('harmony')) for g in groups)) if type(groups) in {list, tuple} else False)
    if not active:
        return None
    fields = {'plan_id', 'execution_binding', 'schema_version', 'root_seed', 'families', 'requested_parents', 'parents', 'variants', 'resource_binding', 'algorithms', 'budgets', 'projected_counts', 'font_mode', 'target_quotas', 'capture_quotas', 'development_view', 'generation_request', 'generation_request_id', 'repair_sources'}
    require(type(owner) is dict and set(owner) == {'schema_version', 'plan'} and (owner['schema_version'] == 'omr_active_run_owner_v1') and (type(plan) is dict) and (set(plan) == fields) and (plan['schema_version'] == 'sdg_factory_plan'), 'HARMONY_RUN_OWNER_SCHEMA')
    require(len(canonical_json_bytes(owner)) <= MAX_OWNER_BYTES, 'HARMONY_RUN_OWNER_BOUND')
    portable_text(owner)
    binding = plan['execution_binding']
    require(type(binding) is dict and set(binding) == {'algorithms', 'resource_binding', 'runtime_identity'} and (binding['algorithms'] == plan['algorithms']) and (binding['resource_binding'] == plan['resource_binding']) and (type(binding['runtime_identity']) is dict), 'HARMONY_RUN_EXECUTION_BINDING')
    require(plan['plan_id'] == 'factory-plan-sha256-' + canonical_digest({k: v for k, v in plan.items() if k not in {'plan_id', 'execution_binding'}}), 'HARMONY_RUN_PLAN_CONTENT_ID')
    require(type(request) is dict and set(request) == {'schema_version', 'root_seed', 'families', 'fonts', 'capture', 'split', 'budgets', 'product_profile'} and (request['schema_version'] == 'sdg_generation_request') and (type(request['root_seed']) is int) and (0 <= request['root_seed'] < 2 ** 63) and (request['product_profile'] == 'generator_pretraining_full_v1') and (plan['generation_request_id'] == 'generation-request-sha256-' + canonical_digest(request)) and (plan['root_seed'] == request['root_seed']) and (plan['budgets'] == request['budgets']) and (plan['repair_sources'] == []), 'HARMONY_RUN_REQUEST_BINDING')
    require(type(groups) is list and groups and all((type(g) is dict and set(g) == {'family', 'count', 'music'} and (type(g['family']) is str) and (type(g['music']) is dict) and (type(g['count']) is int) and (1 <= g['count'] <= 1000000) for g in groups)) and (len({g['family'] for g in groups}) == len(groups)), 'HARMONY_RUN_REQUEST_FAMILIES')
    count, root = (sum((g['count'] for g in groups)), request['root_seed'])
    require(type(parents) is list and type(plan['requested_parents']) is int and (len(parents) == plan['requested_parents'] == count) and (count * 8192 + len(canonical_json_bytes(request)) <= request['budgets'].get('max_plan_metadata_bytes', 0)) and (count * 8192 <= MAX_OWNER_BYTES) and all((type(p) is dict for p in parents)) and (len({p.get('score_id') for p in parents}) == count), 'HARMONY_RUN_PARENT_MEMBERSHIP')
    algorithms = plan['algorithms']
    from .state_display import algorithm_version
    corrected_state_display = algorithm_version(algorithms)
    require(type(algorithms) is dict and algorithms.get('structured_harmony_extensions_policy') == EXTENSIONS_POLICY and (algorithms.get('structured_harmony_extensions_allocation') == ATTACK_ALGORITHM) and (algorithms.get('composition') == 'planned-source-owned-phrases') and (algorithms.get('engraving') == 'printable-score-page-v1') and (corrected_state_display or algorithms.get('mei') == 'musical-score-view-mei-v6'), 'HARMONY_RUN_ALGORITHM_BINDING')
    font, split = (request['fonts'], request['split'])
    require(type(font) is dict and set(font) == {'ids', 'mode', 'paired_count'} and (type(font['ids']) is list) and font['ids'] and all((type(f) is str for f in font['ids'])) and (len(font['ids']) == len(set(font['ids']))) and (type(font['mode']) is str) and (font['mode'] in {'one', 'explicit_list', 'balanced_qualified', 'paired_subset'}) and (type(font['paired_count']) is int) and (0 <= font['paired_count'] <= count) and (font['mode'] != 'one' or len(font['ids']) == 1) and (font['mode'] == 'paired_subset' or font['paired_count'] == 0) and (type(split) is dict) and (set(split) == {'validation_per_thousand'}) and (type(split['validation_per_thousand']) is int) and (0 <= split['validation_per_thousand'] <= 1000), 'HARMONY_RUN_ALLOCATION_REQUEST')
    require(plan['variants'] == ['clean'] and plan['font_mode'] == font['mode'] and (plan['families'] == [g['family'] for g in groups]) and (plan['development_view'] == {'training_admitted': False, 'image_only_model': 'NOT_IMPLEMENTED'}), 'HARMONY_RUN_PLAN_ALLOCATION')
    musical_request = deepcopy(request)
    for group in musical_request['families']:
        music = group['music']
        music.get('page_layout', {}).pop('text_lanes', None)
        music.get('page_layout', {}).pop('part_labels', None)
        music.get('views', {}).get('page_layout', {}).pop('part_labels', None)
    composition_id = 'generation-request-sha256-' + canonical_digest(musical_request)
    expected, index = ({}, 0)
    for group in groups:
        for local in range(group['count']):
            parent = parents[index]
            require(type(parent.get('score_index')) is int and parent['score_index'] == index and (parent.get('family') == group['family']), 'HARMONY_RUN_PARENT_ORDER')
            if _extension(group['music'].get('harmony')):
                intent, density = _intent(group['music'], group['family'], root, group['count'], local)
                score_id = 'composition-' + canonical_digest({'request_id': composition_id, 'family': group['family'], 'local_index': local})[:24]
                paired = font['mode'] == 'explicit_list' or (font['mode'] == 'paired_subset' and _rank(root, count, 'paired', index) < font['paired_count'])
                fonts = font['ids'] if paired else [font['ids'][_rank(root, count, 'font', index) % len(font['ids'])]]
                validation_count = (count * split['validation_per_thousand'] + 500) // 1000
                expected_split = 'validation' if _rank(root, count, 'split', index) < validation_count else 'train'
                require(parent.get('intent') == intent and parent.get('score_views') == [] and (parent.get('score_id') == score_id) and (type(parent.get('seed')) is int) and (parent['seed'] == _seed(root, f"music/{group['family']}/{local}")) and (type(parent.get('engraving_seed')) is int) and (parent['engraving_seed'] == _seed(root, f"engraving/{group['family']}/{local}")) and (type(parent.get('page_count')) is int) and (parent['page_count'] == 1) and (parent.get('complexity') == density) and (parent.get('fonts') == fonts) and (parent.get('split') == expected_split) and (parent.get('scenario') == 'current_music_document') and (parent.get('continuity') is None), 'HARMONY_RUN_COMPILED_PARENT_BINDING')
                expected[score_id] = parent
            else:
                require(not _extension(parent.get('intent', {}).get('harmony')), 'HARMONY_RUN_UNREQUESTED_SOURCE')
            index += 1
    require(expected, 'HARMONY_RUN_REQUESTED_SOURCE_REQUIRED')
    for value in (result, journal):
        if value is not None:
            require(value.get('plan_id') == plan['plan_id'] and value.get('execution_binding') == binding, 'HARMONY_RUN_RESULT_OWNER_BINDING')
    return expected


def source_descriptor(owner_payload_utf8, selected_parent_ids):
    require(type(owner_payload_utf8) is str and len(owner_payload_utf8.encode("utf8")) <= MAX_OWNER_BYTES,
            "HARMONY_ORIGIN_OWNER_BOUND")
    value = {"policy_id": POLICY, "run_owner_payload_utf8": owner_payload_utf8,
             "selected_parent_ids": list(selected_parent_ids)}
    portable_text(value)
    return value


def _origin(identity, parents):
    selected = [p["parent_id"] for p in parents if _extension(p.get("source_structured_harmony"))]
    value = identity.get("harmony_source_authority")
    require((value is not None) == bool(selected), "HARMONY_ORIGIN_AUTHORITY_REQUIRED")
    if not selected:
        return None
    require(type(value) is dict and set(value) == {"policy_id", "run_owner_payload_utf8", "selected_parent_ids"}
        and value["policy_id"] == POLICY and value["selected_parent_ids"] == selected,
        "HARMONY_ORIGIN_AUTHORITY_SCHEMA")
    payload = value["run_owner_payload_utf8"]
    require(type(payload) is str and len(payload.encode("utf8")) <= MAX_OWNER_BYTES
        and digest(payload.encode("utf8")) == identity.get("run_owner_sha256"), "HARMONY_ORIGIN_OWNER_RAW_HASH")
    portable_text(payload)
    owner = parse_json_strict(payload.encode("utf8"))
    expected = validate_run_owner(owner)
    require(expected is not None and set(selected) <= set(expected), "HARMONY_ORIGIN_SELECTED_PARENT")
    plan = owner["plan"]
    require(identity.get("plan_id") == plan["plan_id"] and identity.get("algorithms") == plan["algorithms"]
        and identity.get("resource_binding") == plan["resource_binding"]
        and identity.get("execution_binding_sha256") == canonical_digest(plan["execution_binding"]),
        "HARMONY_ORIGIN_PLAN_RUNTIME_BINDING")
    return expected, plan


def validate_origin_authority(identity, parents):
    checked = _origin(identity, parents)
    if checked is None:
        return
    expected, plan = checked
    if (type(plan.get("algorithms")) is dict
            and plan["algorithms"].get("dispatch") == "composable-music-v1"
            or any("source_composition" in parent for parent in parents)):
        # The immutable harmony descriptor and RUN owner were checked above.
        # Composable origins additionally bind their actual physical allocation
        # through the shared owner, including print_page_layout and page_count.
        from .composition_source_authority import validate_origin_authority as validate_composition_origin
        return validate_composition_origin(identity, parents)
    for parent in parents:
        if not _extension(parent.get("source_structured_harmony")):
            continue
        frozen = expected[parent["parent_id"]]
        require(parent.get("family") == frozen["family"] and parent.get("split") == frozen["split"]
            and parent.get("source_structured_harmony") == frozen["intent"]["harmony"]
            and parent.get("source_page_policy") == frozen["intent"]["page_layout"],
            "HARMONY_ORIGIN_PARENT_REQUEST_BINDING")
        require(parent.get("score_views", []) == [] and "source_view_bundle_policy" not in parent,
                "HARMONY_ORIGIN_FULL_SCORE_SELECTION")
        require([r.get("font_id") for r in parent.get("renders", [])] == frozen["fonts"]
            and all(len(r.get("page_order", [])) == 1 for r in parent.get("renders", [])),
            "HARMONY_ORIGIN_RENDER_SELECTION")


def identity_for_parent(source, parent):
    while source.get("kind") in {"accepted_clean_capture_source_v1", "accepted_clean_capture_scene_source_v1"}:
        source = source["base"]
    if source.get("kind") == "accepted_run_source_set_v1":
        origins = [r for r in source["runs"] if r["origin_id"] == parent.get("source_origin_id")]
        require(len(origins) == 1, "HARMONY_SAMPLE_ORIGIN")
        return origins[0]["identity"]
    return source


def validate_sample_authority(identity, parent, source, selected=None):
    if 'composition' in source or 'source_composition' in parent:
        from .composition_source_authority import validate_sample_authority as validate_composition_sample
        return validate_composition_sample(identity, parent, source, selected)
    plan = source.get('structured_harmony')
    if not _extension(parent.get('source_structured_harmony')) and (not (type(plan) is dict and _extension(plan.get('policy')))):
        return
    value = identity.get('harmony_source_authority', {})
    ids = value.get('selected_parent_ids', []) if type(value) is dict else []
    require(type(ids) is list and all((type(i) is str for i in ids)) and (len(ids) == len(set(ids))), 'HARMONY_SAMPLE_PLAN_AUTHORITY')
    siblings = [{'parent_id': i, 'source_structured_harmony': {'policy_id': EXTENSIONS_POLICY}} for i in ids]
    checked = _origin(identity, siblings)
    require(checked is not None and parent['parent_id'] in checked[0], 'HARMONY_SAMPLE_PLAN_AUTHORITY')
    frozen, owner_plan = (checked[0][parent['parent_id']], checked[1])
    intent = frozen['intent']
    for actual in (source, source if selected is None else selected):
        require(actual.get('input_plan_id') == owner_plan['plan_id'] and actual.get('score_id') == frozen['score_id'] and (actual.get('document_id') == frozen['score_id']) and (type(actual.get('seed')) is int) and (actual['seed'] == frozen['seed']) and (actual.get('family') == frozen['family']) and (actual.get('split') == frozen['split']) and (actual.get('view_projection') is None), 'HARMONY_SAMPLE_SOURCE_IDENTITY')
        require(len(actual.get('parts', [])) == intent['part_count'] and len(actual.get('measures', [])) == intent['measure_count'] and all((s.get('key_fifths') == intent['concert_fifths'] and s.get('meter_count') == 4 and (s.get('meter_unit') == 4) for s in actual.get('state_timeline', []))) and (actual.get('phrase_plan', {}).get('texture') == intent['texture']), 'HARMONY_SAMPLE_INTENT_BINDING')
        voices = [v.get('voice_id') for v in actual.get('voices', [])]
        expected_voices = ['voice_1_1'] if frozen['family'] == 'lead_sheet' else ['voice_1_1', 'voice_2_1', 'voice_3_1']
        if frozen['family'] == 'piano_vocal' and frozen['complexity'] == 'dense':
            expected_voices.append('voice_2_2')
        require(voices == expected_voices, 'HARMONY_SAMPLE_DENSITY_VOICE_BINDING')
    from .structured_harmony import validate_requested_harmony
    validate_requested_harmony(source, source if selected is None else selected, parent.get('source_structured_harmony'))
    controls = source.get('time_controls', [])
    require(len(controls) == len(intent['time_controls']), 'HARMONY_SAMPLE_TIME_CONTROLS')
    for actual, requested in zip(controls, intent['time_controls'], strict=True):
        require(requested_control_matches(actual, requested), 'HARMONY_SAMPLE_TIME_CONTROLS')
