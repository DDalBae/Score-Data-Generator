"""Portable source identities and closed quartet request-to-intent bindings.

These functions do not compose events, compile plans or access resources.  The
compiler and package reader share the public identity formula; the reader still
recomputes every musical observation from actual semantic bytes independently.
"""
from copy import deepcopy
from fractions import Fraction
import re

from score_data_generator.contracts import canonical_sha256
from score_data_generator.contracts.component_seeds import ComponentSeedTree

POLICY = "quartet-source-music-identity-v1"


def _require(value, code):
    if not value:
        raise ValueError("QUARTET_" + code)


def component_seed(root_seed, name):
    return ComponentSeedTree.derive(root_seed, (name,)).seed_for(name)


def source_identity(root_seed, family, local_index, intent):
    _require(type(root_seed) is int and 0 <= root_seed < 2**63
        and family == "ensemble_score_bounded" and type(local_index) is int
        and 0 <= local_index < 1_000_000 and type(intent) is dict
        and "ensemble_interaction" in intent, "SOURCE_IDENTITY_INPUT")
    source_intent = deepcopy(intent)
    source_intent.get("page_layout", {}).pop("part_labels", None)
    source_intent.get("page_layout", {}).pop("text_lanes", None)
    for key in ("part_label_display","tempo_presentation"):
        source_intent.get("page_layout",{}).pop(key,None)
    identity = {"policy_id": POLICY, "root_seed": root_seed, "family": family,
        "local_index": local_index, "intent": source_intent}
    digest = canonical_sha256(identity)
    return "composition-" + digest[:24], component_seed(root_seed, "music/" + digest)


def rank(root_seed, count, name, index):
    _require(type(count) is int and 1 <= count <= 1_000_000
        and type(index) is int and 0 <= index < count, "REQUEST_RANK")
    order = sorted(range(count), key=lambda n: component_seed(root_seed, f"{name}/{n}"))
    return order.index(index)


def _time_controls(values):
    _require(type(values) is list and len(values) <= 12, "REQUEST_TIME_CONTROLS")
    defaults = {"onset": [0, 1], "scope": "global", "part_id": None,
        "placement": "above", "bpm": None, "beat_unit": 4, "beat_dots": 0}
    result = []
    for value in values:
        _require(type(value) is dict and {"kind", "text", "measure_index"} <= set(value)
            and set(value) <= set(defaults) | {"kind", "text", "measure_index"}, "REQUEST_TIME_FIELDS")
        row = {**defaults, **value}
        onset = row["onset"]
        _require(row["kind"] in {"tempo", "expression", "rehearsal"}
            and type(row["text"]) is str and re.fullmatch(r"[A-Za-z0-9 .-]{1,40}", row["text"])
            and type(row["measure_index"]) is int and 1 <= row["measure_index"] <= 8
            and type(onset) is list and len(onset) == 2 and all(type(n) is int for n in onset)
            and onset[1] > 0 and 0 <= Fraction(*onset) < 1
            and row["scope"] in {"global", "part"}
            and row["placement"] in {"above", "below"}
            and (row["part_id"] is None if row["scope"] == "global"
                else row["part_id"] in {"part_1", "part_2", "part_3", "part_4"})
            and type(row["beat_unit"]) is int and row["beat_unit"] == 4
            and type(row["beat_dots"]) is int and row["beat_dots"] == 0
            and (row["bpm"] is None or row["kind"] == "tempo"
                and type(row["bpm"]) is int and 40 <= row["bpm"] <= 200), "REQUEST_TIME_VALUE")
        rational = Fraction(*onset)
        denominator = (rational * 4).denominator
        for prime in (2, 5):
            while denominator % prime == 0:
                denominator //= prime
        _require(denominator == 1, "REQUEST_TIME_DENOMINATOR")
        result.append({**row, "onset": [rational.numerator, rational.denominator]})
    return result


def intent_and_views(music, root_seed, count, local_index):
    """Replay this closed opt-in's actual musical axes and display selection."""
    from .ensemble_interaction import normalize_policy, check_context
    from .view_bundles import quartet_instrumentation, validate_music_selection
    fields = {'densities', 'register_profiles', 'concert_fifths', 'meters', 'measure_counts', 'page_counts', 'part_counts', 'textures', 'time_controls', 'navigation', 'rest_plan', 'harmony', 'views', 'continuity_spans', 'tie_at_page_boundary', 'continuity_policy', 'instrumentation', 'ensemble_interaction'}
    _require(type(music) is dict and set(music) - {'page_layout'} == fields, 'REQUEST_MUSIC_FIELDS')
    quartet_instrumentation(music['instrumentation'])
    policy = normalize_policy(music['ensemble_interaction'])
    _require(policy == music['ensemble_interaction'], 'REQUEST_INTERACTION_CANONICAL')
    closed_axes = {'measure_counts': [8], 'page_counts': [1], 'meters': [[4, 4]], 'part_counts': [4], 'textures': ['roles'], 'register_profiles': ['normal']}
    _require(all((music[k] == v for k, v in closed_axes.items())) and all((type(music[k]) is list and all((type(n) is int for n in music[k])) for k in ('measure_counts', 'page_counts', 'part_counts'))) and (type(music['meters']) is list) and all((type(row) is list and all((type(n) is int for n in row)) for row in music['meters'])) and (music['navigation'] == 'none') and (music['rest_plan'] == 'none') and (music['continuity_spans'] == []) and (music['tie_at_page_boundary'] is False) and (music['continuity_policy'] in {'all_selected_pages', 'multi_page_only'}), 'REQUEST_MUSIC_SCOPE')
    for key, allowed in (('densities', {'sparse', 'medium', 'dense'}), ('concert_fifths', set(range(-2, 3)))):
        choices = music[key]
        _require(type(choices) is list and choices and (len(choices) == len(set(choices))) and all(((type(v) is int if key == 'concert_fifths' else type(v) is str) and v in allowed for v in choices)), 'REQUEST_AXIS')
    choose = lambda key: music[key][rank(root_seed, count, 'ensemble_score_bounded/' + key, local_index) % len(music[key])]
    harmony = music['harmony']
    _require(type(harmony) is dict and set(harmony) == {'qualities', 'slash_bass', 'display'} and (type(harmony['qualities']) is list) and harmony['qualities'] and (len(harmony['qualities']) == len(set(harmony['qualities']))) and all((q in {'major', 'minor', 'dominant7', 'major7', 'minor7', 'diminished', 'sus4'} for q in harmony['qualities'])) and all((type(harmony[k]) is bool for k in ('slash_bass', 'display'))), 'REQUEST_HARMONY')
    controls = _time_controls(music['time_controls'])
    targets = {'topology:staff_groups', 'music:phrase_plan'}
    targets.update(('time:' + c['kind'] for c in controls))
    if any((c['bpm'] for c in controls)):
        targets.add('time:metronome_glyph')
    if harmony['display']:
        targets.add('harmony:timed_symbols')
    intent = {'schema_version': 'sdg_musical_intent', 'measure_count': 8, 'page_count': 1, 'meter_count': 4, 'meter_unit': 4, 'part_count': 4, 'texture': 'roles', 'concert_fifths': choose('concert_fifths'), 'register_profile': 'normal', 'time_controls': controls, 'navigation': 'none', 'rest_plan': 'none', 'harmony': deepcopy(harmony), 'targets': sorted(targets), 'instrumentation': deepcopy(music['instrumentation']), 'ensemble_interaction': policy}
    if 'page_layout' in music:
        page = music['page_layout']
        _require(page['profile'] == 'standard' and page['length_mode'] == 'fixed' and (page['page_format'] == 'A4_portrait') and ('text_lanes' not in page) and (not page['exact_breaks'] or (len(page['exact_breaks']) == 1 and sum(page['exact_breaks'][0]) == 8)), 'REQUEST_PAGE_SCOPE')
        intent['page_layout'] = deepcopy(page)
    check_context(family='ensemble_score_bounded', instrumentation=music['instrumentation'], meter=(4, 4), measure_count=8, page_count=1, texture='roles', register_profile='normal', rest_plan='none', navigation='none')
    spec = music['views']
    view_fields = {'part_indices', 'page_count', 'compress_rests', 'written_policy', 'parent_count'}
    _require(type(spec) is dict and set(spec) - {'bundle_policy', 'page_layout'} == view_fields and (type(spec['part_indices']) is list) and (len(set(spec['part_indices'])) == len(spec['part_indices'])) and all((type(n) is int and 1 <= n <= 4 for n in spec['part_indices'])) and (type(spec['page_count']) is int) and (spec['page_count'] == 1) and (type(spec['compress_rests']) is bool) and (spec['written_policy'] == 'written') and (spec['parent_count'] is None or (type(spec['parent_count']) is int and 0 <= spec['parent_count'] <= count)), 'REQUEST_VIEW_SCOPE')
    if 'bundle_policy' in spec:
        validate_music_selection(music, 'ensemble_score_bounded')
    else:
        _require(len(spec['part_indices']) <= 2, 'REQUEST_VIEW_CAP')
    if 'page_layout' in spec:
        _require(spec['page_layout'] == music.get('page_layout'), 'REQUEST_VIEW_PAGE_BINDING')
    selected = [] if spec['parent_count'] is not None and local_index >= spec['parent_count'] else [{'view_id': f'part_{n:03d}', 'part_index': n, 'page_count': 1, 'compress_rests': spec['compress_rests'], 'written_policy': 'written', **({'bundle_policy': deepcopy(spec['bundle_policy'])} if 'bundle_policy' in spec else {}), **({'page_layout': deepcopy(spec['page_layout'])} if 'page_layout' in spec else {})} for n in spec['part_indices']]
    return (intent, selected, choose('densities'))
