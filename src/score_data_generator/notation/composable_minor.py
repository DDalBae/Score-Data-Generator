"""Pure eligibility for selected minor music in the common composable engine.

These checks inspect actual request, intent and source facts. They are neither
an authorization token nor musical/native qualification. Source has no page
policy; its A4 binding is checked independently by request-to-parent authority.
"""
from .meter_timeline import GROUPED_METERS, normalize_groups, normalize_timeline
from .phrase_continuity import normalize_continuity

_EXCLUDED = ('instrumentation', 'tablature', 'techniques', 'rhythm_section', 'repedal', 'measure_repeats', 'beat_repeats', 'ensemble_interaction')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _grammar(value, meter=None, measures=None):
    message = "COMPOSABLE_MINOR_CONTEXT_SCOPE"
    defaults = {"policy_id": "planned-tonal-rhythm-v1", "style": "naturalistic",
        "minor_policy": "natural", "beat_groups": None, "meter_display": "numeric",
        "rhythm_targets": [], "pickup_duration": None, "key_changes": [], "midbar_clef": False}
    _require(type(value) is dict and not set(value) - (set(defaults) | {
        "mode", "continuity", "meter_timeline"}), message)
    row = {**defaults, **value}
    _require(all(type(row.get(k)) is str for k in ("mode", "policy_id", "style", "minor_policy", "meter_display"))
        and row["mode"] == "minor" and row["policy_id"] == "planned-tonal-rhythm-v1"
        and row["style"] in {"naturalistic", "notation_stress"}
        and row["minor_policy"] in {"natural", "harmonic", "melodic"}
        and row["meter_display"] == "numeric" and row["rhythm_targets"] == []
        and row["pickup_duration"] is None and row["key_changes"] == []
        and row["midbar_clef"] is False, message)
    continuity = normalize_continuity(row.get("continuity"))
    _require(continuity["policy_id"] == "role-aware-phrase-continuity-v3"
        and continuity["phrase_measures"] in {2, 4} and continuity["register_radius"] == 12, message)
    row["continuity"] = continuity
    timeline = row.get("meter_timeline")
    _require(type(timeline) is dict and timeline.get("policy_id") == "bar-meter-timeline-v2", message)
    row["meter_timeline"] = normalize_timeline(timeline, initial_meter=meter,
        measure_count=measures, **({"initial_groups": row["beat_groups"]} if meter is not None else {}))
    if meter is not None:
        row["beat_groups"] = list(normalize_groups(meter, row["beat_groups"]))
    return row


def check_context(family, intent, *, grammar=None):
    """Check a complete scalar frame, with its actual selected components."""
    message = 'COMPOSABLE_MINOR_CONTEXT_SCOPE'
    _require(type(intent) is dict and family == 'piano_grand_staff', message)
    from .music_features import normalize_selector
    selector = intent.get('composition')
    _require(type(selector) is dict, message)
    normalize_selector(selector, canonical='harmony_display_selection' in selector, display_explicit=type(intent.get('harmony')) is dict and 'display' in intent['harmony'])
    if 'notation' in intent:
        from .composable_expressions import check_context as check_expressions
        check_expressions(family, intent)
    values = (intent.get('measure_count'), intent.get('page_count'), intent.get('part_count'), 0, intent.get('concert_fifths'), intent.get('meter_count'), intent.get('meter_unit'))
    _require(all((type(n) is int for n in values)), message)
    measures, pages, parts, verses, fifths, count, unit = values
    meter = (count, unit)
    _require(4 <= measures <= 8 and pages == parts == 1 and (verses == 0) and (-3 <= fifths <= 3) and (meter in GROUPED_METERS) and (intent.get('texture') == 'broken_chord_bass') and (intent.get('register_profile') == 'normal') and (intent.get('rest_plan') == intent.get('navigation') == 'none') and (not any((k in intent for k in _EXCLUDED))), message)
    page = intent.get('page_layout')
    _require(type(page) is dict and page.get('policy_id') == 'printable-score-page-v1' and (page.get('profile') == 'standard') and (page.get('length_mode') == 'fixed') and (page.get('page_format') == 'A4_portrait') and ('part_labels' not in page), message)
    actual = _grammar(intent.get('grammar'), meter, measures)
    if grammar is not None:
        _require(actual == _grammar(grammar, meter, measures), message)
    from .accompaniment_patterns import normalize_policy
    poly = normalize_policy(intent.get('polyphony'))
    voiced = 'voicing' in intent
    if voiced:
        from .voicing import normalize_policy as normalize_voicing
        normalize_voicing(intent['voicing'], intent.get('harmony'))
        _require('piano_layout' not in intent, message)
    _require(poly['policy_id'] == ('grouped-piano-accompaniment-v2' if voiced else 'grouped-piano-accompaniment-v1') and poly['piano_voice_count'] == 3 and (poly['chord_size'] == (4 if voiced else 3)), message)
    from .structured_harmony import SUPPORTED_POLICIES, normalize_policy as normalize_harmony
    harmony = normalize_harmony(intent.get('harmony'))
    _require(harmony['policy_id'] in SUPPORTED_POLICIES, message)
    if 'piano_layout' in intent:
        from .piano_layout import normalize_policy as normalize_hands
        normalize_hands(intent['piano_layout'])
    if 'harmony_response' in intent:
        from .harmony_response import normalize_policy as normalize_response
        normalize_response(intent['harmony_response'])
    if 'harmony_bass' in intent:
        from .harmony_bass import normalize_policy as normalize_bass
        normalize_bass(intent['harmony_bass'], harmony)


def check_music(family, music, *, grammar=None):
    """Check every raw/canonical axis, without mutating request defaults."""
    message = 'COMPOSABLE_MINOR_REQUEST_SCOPE'
    _require(type(music) is dict and family == 'piano_grand_staff', message)
    for key, kind, allowed in (('concert_fifths', int, set(range(-3, 4))), ('measure_counts', int, set(range(4, 9))), ('page_counts', int, {1}), ('part_counts', int, {1}), ('register_profiles', str, {'normal'}), ('textures', str, {'broken_chord_bass'})):
        values = music.get(key)
        _require(type(values) is list and values and all((type(n) is kind and n in allowed for n in values)) and (len(values) == len(set(values))), message)
    meters = music.get('meters')
    _require(type(meters) is list and meters and all((type(m) is list and len(m) == 2 and all((type(n) is int for n in m)) and (tuple(m) in GROUPED_METERS) for m in meters)) and (len({tuple(m) for m in meters}) == len(meters)), message)
    views = music.get('views')
    _require(type(views) is dict, message)
    views = {'part_indices': [], 'page_count': 1, 'compress_rests': True, 'written_policy': 'written', 'parent_count': None, **views}
    if 'notation' in music:
        from .composable_expressions import check_selection
        check_selection(music['notation'])
        if 'harmony_policy' in views:
            _require(views['harmony_policy'] == 'written', message)
            views = {k: v for k, v in views.items() if k != 'harmony_policy'}
    _require(views == {'part_indices': [], 'page_count': 1, 'compress_rests': False, 'written_policy': 'written', 'parent_count': None} and type(views['page_count']) is int and (views['compress_rests'] is False) and (music.get('continuity_spans') == []) and (music.get('tie_at_page_boundary') is False), message)
    common = {k: music[k] for k in ('composition', 'grammar', 'polyphony', 'page_layout', 'harmony', 'rest_plan', 'navigation', *_EXCLUDED, 'notation', 'piano_layout', 'harmony_response', 'harmony_bass', 'voicing') if k in music}
    for meter in meters:
        for measures in music['measure_counts']:
            for fifths in music['concert_fifths']:
                check_context(family, {**common, 'measure_count': measures, 'page_count': 1, 'part_count': 1, 'texture': 'broken_chord_bass', 'register_profile': 'normal', 'concert_fifths': fifths, 'meter_count': meter[0], 'meter_unit': meter[1]}, grammar=grammar)


def check_source(source):
    """Check actual minor source topology/state; page authority lives upstream."""
    message = 'COMPOSABLE_MINOR_SOURCE_SCOPE'
    _require(type(source) is dict and source.get('family') == 'piano_grand_staff', message)
    from .music_features import presentation_for
    _require(presentation_for(source) is not None, message)
    plan, poly = (source.get('grammar_plan'), source.get('polyphony'))
    _require(type(plan) is dict and type(poly) is dict, message)
    policy = _grammar(plan.get('policy'))
    from .accompaniment_patterns import normalize_policy
    accompaniment = normalize_policy(poly.get('policy'))
    voiced = 'voicing' in source
    _require(accompaniment['policy_id'] == ('grouped-piano-accompaniment-v2' if voiced else 'grouped-piano-accompaniment-v1') and accompaniment['piano_voice_count'] == 3 and (accompaniment['chord_size'] == (4 if voiced else 3)) and (not voiced or source.get('piano_layout') is None), message)
    parts, staves, voices = (source.get('parts'), source.get('staves'), source.get('voices'))
    measures, states = (source.get('measures'), source.get('state_timeline'))
    _require(type(parts) is list and len(parts) == 1 and (type(parts[0]) is dict) and (parts[0].get('instrument_id') == 'piano') and (parts[0].get('sound_kind') == 'pitched') and (parts[0].get('family') == 'keyboard') and (parts[0].get('role') == 'piano') and all((type(parts[0].get(k)) is int for k in ('transposition_semitones', 'transposition_diatonic'))) and (parts[0].get('transposition_semitones') == parts[0].get('transposition_diatonic') == 0) and (type(staves) is list) and (len(staves) == 2) and all((type(s) is dict for s in staves)) and (type(voices) is list) and (len(voices) == 3) and all((type(v) is dict for v in voices)) and (type(measures) is list) and (4 <= len(measures) <= 8) and all((type(m) is dict and m.get('kind') == 'complete' for m in measures)) and (type(states) is list) and states and all((type(s) is dict for s in states)) and (source.get('view_projection') is None), message)
    part_id = parts[0].get('part_id')
    _require(all((type(s.get('staff_id')) is str for s in staves)) and all((type(v.get('voice_id')) is str and type(v.get('role')) is str for v in voices)), message)
    staff_ids = {s.get('staff_id') for s in staves}
    _require(type(part_id) is str and len(staff_ids) == 2 and all((type(s) is str for s in staff_ids)) and all((s.get('part_id') == part_id and type(s.get('line_count')) is int and (s['line_count'] == 5) and (s.get('sound_kind') == 'pitched') for s in staves)) and (sorted((v.get('role', '') for v in voices)) == ['bass', 'broken_chord', 'melody']) and (len({v.get('voice_id') for v in voices}) == 3) and all((v.get('part_id') == part_id and type(v.get('semantic_staff_id')) is str and (v['semantic_staff_id'] in staff_ids) for v in voices)), message)
    _require(all((type(s.get('concert_key_fifths')) is int and -3 <= s['concert_key_fifths'] <= 3 and all((type(s.get(k)) is int for k in ('key_fifths', 'transposition_semitones', 'transposition_diatonic'))) and (s.get('key_fifths') == s['concert_key_fifths']) and (s.get('key_mode') == 'minor') and (s.get('minor_policy') == policy['minor_policy']) and (type(s.get('staff_id')) is str) and (s['staff_id'] in staff_ids) and (s.get('transposition_semitones') == s.get('transposition_diatonic') == 0) for s in states)) and len({s['concert_key_fifths'] for s in states}) == 1, message)
    for state in states:
        normalize_groups((state.get('meter_count'), state.get('meter_unit')), state.get('beat_groups'))
    first = states[0]
    _grammar(plan['policy'], (first['meter_count'], first['meter_unit']), len(measures))
    from .structured_harmony import normalize_policy as normalize_harmony
    structured = source.get('structured_harmony')
    _require(type(structured) is dict and type(structured.get('policy')) is dict, message)
    normalize_harmony(structured['policy'])
    _require(not any((source.get(k) for k in ('tablature', 'instrumentation', 'instrument_techniques', 'pedal_timeline', 'ensemble_interaction', 'measure_repeats', 'beat_repeats', 'grace_groups'))), message)
    if source.get('musical_notation') is not None:
        from .composable_expressions import check_source as check_expressions
        check_expressions(source)
    navigation = source.get('navigation')
    _require(type(navigation) is dict and all((navigation.get(k) == [] for k in ('repeats', 'endings', 'marks'))) and (type(source.get('relations')) is list) and all((type(r) is dict for r in source['relations'])) and (not any((r.get('kind') == 'tie' for r in source['relations']))), message)
