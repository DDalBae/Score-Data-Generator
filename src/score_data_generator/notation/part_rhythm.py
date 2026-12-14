"""Closed part/bar rhythm declarations and exact pre-event packet meanings."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import re

POLICY = "part-rhythm-cells-v1"
AUTO_POLICY = "part-rhythm-cells-v2"
BUNDLE = "instrumental-all-parts-v2"
PACKETS = frozenset({"pulse", "eighths", "sixteenths", "offbeat_eighths", "triplet_then_tail", "burst32"})
AUTO_PACKETS = PACKETS | {"group_rest"}


def require(ok, code):
    if not ok:
        raise ValueError("PART_RHYTHM_" + code)


def selected(value):
    grammar = value.get("grammar", value.get("grammar_plan", {}).get("policy", {}))
    return isinstance(grammar, dict) and "part_rhythm_plan" in grammar


def normalize_plan(value, *, part_ids=None, measure_count=None, group_count=None, canonical=False, beat_repeats=None):
    automatic = type(value) is dict and value.get("policy_id") == AUTO_POLICY
    from .beat_repeats import selected_v2, normalize_policy
    beat_chain = selected_v2(beat_repeats) and not automatic
    if beat_chain:
        normalize_policy(beat_repeats, measure_count=measure_count)
    maximum = 32 if beat_chain else 8
    silence = value.get('silence_windows') if type(value) is dict else None
    if silence is not None:
        from .part_silence import normalize
        require(automatic, 'SILENCE_REQUIRES_AUTOMATIC_PLAN')
        silence=normalize(silence,part_ids=part_ids,measure_count=measure_count or 8)
    if automatic and not canonical:
        require(set(value) == ({"policy_id"}|({'silence_windows'} if silence is not None else set())), "AUTOMATIC_EXPLICIT_PLAN_CONFLICT")
        require(measure_count in (None, 8), "AUTOMATIC_EIGHT_MEASURES")
        return {"policy_id": AUTO_POLICY,**({'silence_windows':silence} if silence is not None else {})}
    fields = {"policy_id", "parts", "selection_seed"} if automatic else {"policy_id", "parts"}
    if silence is not None:fields.add('silence_windows')
    require(type(value) is dict and set(value) == fields
        and value["policy_id"] in ({AUTO_POLICY} if automatic else {POLICY}) and type(value["parts"]) is list
        and 2 <= len(value["parts"]) <= 4, "PLAN_FIELDS")
    if automatic:
        require(type(value["selection_seed"]) is int and 0 <= value["selection_seed"] < 2**64
            and measure_count in (None, 8), "AUTOMATIC_SELECTION_SEED_OR_LENGTH")
    ids = []
    for part in value["parts"]:
        require(type(part) is dict and set(part) == {"part_id", "bars"}
            and type(part["part_id"]) is str and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,39}", part["part_id"])
            and type(part["bars"]) is list and (len(part["bars"]) == 8 if automatic else 4 <= len(part["bars"]) <= maximum), "PART_FIELDS")
        ids.append(part["part_id"])
        numbers = []
        for bar in part["bars"]:
            require(type(bar) is dict and set(bar) == {"measure_index", "cells"}
                and type(bar["measure_index"]) is int and 1 <= bar["measure_index"] <= maximum
                and type(bar["cells"]) is list and len(bar["cells"]) in ({2, 3, 4} if beat_chain else {2, 4})
                and all(type(c) is str and c in (AUTO_PACKETS if automatic else PACKETS) for c in bar["cells"]), "BAR_FIELDS")
            require(group_count is None or len(bar["cells"]) == group_count, "PACKET_GROUP_COUNT")
            numbers.append(bar["measure_index"])
        require(sorted(numbers) == list(range(1, (measure_count or len(numbers)) + 1)), "EXACT_BAR_MEMBERSHIP")
    require(len(ids) == len(set(ids)) and (part_ids is None or set(ids) == set(part_ids)), "EXACT_PART_MEMBERSHIP")
    parts = deepcopy(value["parts"])
    for part in parts:
        part["bars"].sort(key=lambda r: r["measure_index"])
    return {"policy_id": value["policy_id"], "parts": sorted(parts, key=lambda r: r["part_id"]),
        **({"selection_seed": value["selection_seed"]} if automatic else {}),
        **({'silence_windows':silence} if silence is not None else {})}


def packet(name, span, *, policy_id=POLICY):
    """Return cells (notated base,dots,ratio; rest indices; beam), before events."""
    require(policy_id in {POLICY, AUTO_POLICY} and name in (AUTO_PACKETS if policy_id == AUTO_POLICY else PACKETS)
        and span in (Fraction(1, 4), Fraction(3, 8)), "PACKET_SPAN")
    eighths = int(span * 8)
    def cell(base, count, *, dots=0, ratio=None, rests=(), beam=True):
        return (tuple((base, dots, ratio) for _ in range(count)), rests, beam and count > 1)
    if name == "group_rest":
        return (cell(4, 1, dots=int(span == Fraction(3, 8)), rests=(0,), beam=False),)
    if name == "pulse":
        return (cell(4, 1, dots=int(span == Fraction(3, 8)), beam=False),)
    if name == "eighths":
        return (cell(8, eighths),)
    if name == "offbeat_eighths":
        # The existing beam contract contains pitched members only. Keep the
        # initial rest separate while preserving the complete group packet.
        return (cell(8, 1, rests=(0,), beam=False), cell(8, eighths - 1))
    if name == "sixteenths":
        return (cell(16, eighths * 2),)
    if name == "triplet_then_tail":
        return (cell(8, 3, ratio=(3, 2)),) + ((cell(8, 1),) if eighths == 3 else ())
    return (cell(32, 4), cell(8, eighths - 1))


def resolve_auto(*, source_seed, phrase_variation, part_ids, meter, measure_count=8, silence_windows=None, phrase_distribution=None, repeat_policy=None):
    """Resolve a complete part/bar packet table before event materialization.

    The shared phrase selection fixes section function and reprise relationships.
    Each part has its own finite activity plan; accompaniment is not a shifted
    copy of melody. Readers can replay this pure table without importing a
    composer, typed Score, renderer or native dependency.
    """
    if phrase_distribution is not None:
        from .phrase_distribution import resolve_rhythm
        require(silence_windows is None and measure_count == 8, "DISTRIBUTION_AUTHORITY")
        return resolve_rhythm(source_seed=source_seed, selection=phrase_distribution, part_ids=part_ids,
            meter=meter, repeat_policy=repeat_policy)
    from .phrase_variation import normalize, resolve
    selection = normalize(phrase_variation)
    require(type(source_seed) is int and 0 <= source_seed < 2**64
        and measure_count == 8 and tuple(meter) in {(4, 4), (6, 8)}, "AUTOMATIC_FRAME")
    require(type(part_ids) in {list, tuple} and 2 <= len(part_ids) <= 4
        and all(type(p) is str and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,39}", p) for p in part_ids)
        and len(set(part_ids)) == len(part_ids), "AUTOMATIC_PARTS")
    form = resolve(source_seed, selection)
    groups = 4 if tuple(meter) == (4, 4) else 2
    # These are functional activities, subsequently realized as complete group
    # packets. The last section explicitly reprises the first section's motive.
    activities = {
        "statement": (("theme", "triplet", "eighths"), ("pulse", "answer", "offbeat"),
            ("offbeat", "pulse", "theme"), ("pulse", "offbeat", "triplet")),
        "varied_answer": (("answer", "pause"), ("triplet", "theme"),
            ("theme", "offbeat"), ("answer", "pulse")),
        "contrast": (("burst", "pulse"), ("triplet", "rapid"),
            ("pulse", "offbeat"), ("rapid", "triplet")),
        "build": (("burst", "rapid"), ("rapid", "triplet"),
            ("triplet", "burst"), ("burst", "rapid")),
        "varied_return_cadence": (("reprise", "pulse"), ("reprise", "offbeat"),
            ("reprise", "pulse"), ("reprise", "pulse")),
        "release_return": (("reprise", "pause", "pulse"), ("reprise", "pulse", "offbeat"),
            ("reprise", "offbeat", "pulse"), ("reprise", "theme", "pulse")),
    }
    result = []
    for index, identity in enumerate(part_ids):
        stream = hashlib.sha256(f"{source_seed}:{AUTO_POLICY}:{selection['form']}:{selection['variation_seed']}:{identity}".encode()).digest()
        theme = ["eighths" if (group + stream[0]) % 2 == 0 else "pulse" for group in range(groups)]
        answer = list(reversed(theme))
        answer[-1] = "triplet_then_tail"
        def pattern(activity):
            if activity == "theme": return list(theme)
            if activity == "answer": return list(answer)
            if activity == "pause": return ["group_rest", *(["pulse"] * (groups - 1))]
            if activity == "triplet": return ["triplet_then_tail", *(["eighths"] * (groups - 1))]
            if activity == "burst": return ["burst32", *(["sixteenths"] * (groups - 1))]
            return [{"rapid": "sixteenths", "offbeat": "offbeat_eighths",
                "pulse": "pulse", "eighths": "eighths"}[activity]] * groups
        bars = []
        original = pattern(activities["statement"][index][0])
        for section in form["sections"]:
            choices = activities[section["function"]][index]
            for measure in range(section["start_measure"], section["end_measure"] + 1):
                activity = choices[(measure - section["start_measure"]) % len(choices)]
                cells = (list(reversed(original)) if section["transform"] == "retrograde" else list(original)) if activity == "reprise" else pattern(activity)
                # Keep real entry/rest/re-entry and reserve the expression bars.
                # A complete group rest is never silently changed to a mrest.
                rest_measure = (4, 1, 1, 4)[index]
                if measure == rest_measure and "group_rest" not in cells:
                    cells[-1] = "group_rest"
                require(measure not in {2, 3, 6} or any(c != "group_rest" for c in cells), "EXPRESSION_ATTACK_RESERVATION")
                bars.append({"measure_index": measure, "cells": cells})
        result.append({"part_id": identity, "bars": bars})
    return normalize_plan({"policy_id": AUTO_POLICY, "selection_seed": source_seed, "parts": result,
        **({'silence_windows':silence_windows} if silence_windows is not None else {})},
        part_ids=part_ids, measure_count=measure_count, group_count=groups, canonical=True)


def check_context(family, intent):
    from .navigation_policy import selected as navigation_selected, from_request
    navigation = navigation_selected(intent.get('navigation'))
    if navigation:
        from_request(intent['navigation'], 'context', intent['measure_count'])
    from .instrumental_views import instrumentation
    rows = instrumentation(intent.get('instrumentation'), ensemble_context=intent.get('ensemble_context'), rule_selection=intent.get('score_variation'), guitar_chart=intent.get('tablature', {}).get('harmony_chart'))
    grammar = intent.get('grammar', {})
    page = intent.get('page_layout', {})
    tonal = 'tonal_context' in grammar
    from .tonal_context import extended
    wide = extended(grammar)
    require(family == 'ensemble_score_bounded' and selected(intent) and (intent.get('composition', {}).get('policy_id') == 'composable-music-v1'), 'COMPOSABLE_INSTRUMENTAL_REQUIRED')
    from .tempo_timeline import curve_selected, check_controls
    curve = curve_selected(intent.get('tempo_timeline'))
    from .measure_repeats import selected_v2, check_context as repeat_context
    repeat_blocks = selected_v2(intent.get('measure_repeats'))
    from .beat_repeats import selected_v2 as beat_v2, check_context as beat_context
    beat_chain = beat_v2(intent.get('beat_repeats'))
    if beat_chain:
        beat_context(family, intent)
    if repeat_blocks:
        repeat_context(family, intent)
    from .occurrences import selected as occurrence_selected
    explicit_occurrences = occurrence_selected(intent.get('notation'))
    require(not set(intent).intersection({'polyphony', 'piano_layout', 'harmony_bass', 'harmony_response', *([] if curve else ['tempo_timeline']), 'ensemble_interaction', 'tablature', 'rhythm_section', 'repedal', *([] if repeat_blocks else ['measure_repeats']), *([] if beat_chain else ['beat_repeats'])}), 'CLOSED_COMPONENTS')
    if 'techniques' in intent:
        t = intent['techniques']
        require([r['instrument_id'] for r in rows] == ['flute', 'clarinet_bb', 'cello'] and 'state_context' in grammar and ('phrase_variation' in grammar) and (explicit_occurrences or intent.get('notation', {}).get('expression_plan', {}).get('policy_id') == 'anchored-expression-plan-v2') and (t.get('policy_id') == 'instrument-techniques-v1') and (len(t.get('states', [])) <= 6) and (len(t.get('bowings', [])) <= 6) and all((r.get('part_id') == rows[2]['part_id'] and r.get('axis') == 'bowing_mode' and (r.get('value') in {'pizzicato', 'arco'}) for r in t.get('states', []))) and all((r.get('part_id') == rows[2]['part_id'] for r in t.get('bowings', []))), 'SELECTED_CELLO_TECHNIQUES')
    require(type(intent.get('measure_count')) is int and 4 <= intent['measure_count'] <= (32 if beat_chain else 8) and (type(intent.get('concert_fifths')) is int) and (-7 <= intent['concert_fifths'] <= 7 if wide else -4 <= intent['concert_fifths'] <= 4 if tonal else -2 <= intent['concert_fifths'] <= 2) and ((intent.get('page_count'), intent.get('part_count'), 0) == (1, len(rows), 0)) and (intent.get('texture') == 'roles') and (intent.get('register_profile') == 'normal') and (intent.get('rest_plan') == 'none') and (navigation or intent.get('navigation') == 'none'), 'FRAME')
    meter = (intent.get('meter_count'), intent.get('meter_unit'))
    groups = [1] * meter[0] if beat_chain and meter[1] == 4 else [1, 1, 1, 1] if meter == (4, 4) else [3, 3]
    require(meter in ({(2, 4), (3, 4), (4, 4), (6, 8)} if beat_chain else {(4, 4), (6, 8)}) and grammar.get('beat_groups') == groups and (tonal or (grammar.get('mode') == 'major' and grammar.get('minor_policy') == 'natural')) and (grammar.get('style') == 'naturalistic') and (grammar.get('meter_display') == 'numeric') and (not grammar.get('rhythm_targets')) and (grammar.get('pickup_duration') is None) and (not grammar.get('key_changes') or 'state_context' in grammar or tonal) and (grammar.get('midbar_clef') is False) and (not set(grammar).intersection({'continuity', 'meter_timeline', 'mixed_tuplet', 'nested_tuplet', 'tuplet_presentation'})), 'GRAMMAR_SCOPE')
    if tonal:
        from .tonal_context import grammar_scope
        grammar_scope(grammar, family=family, meter=meter, measures=intent['measure_count'], fifths=intent['concert_fifths'], **{'phrase_distribution': intent['phrase_distribution']} if 'phrase_distribution' in intent and (not tonal) else {})
    if 'state_context' in grammar:
        from .tonal_context import grammar_scope as tonal_scope
        from .state_context import grammar_scope as legacy_scope
        grammar_scope = tonal_scope if tonal else legacy_scope
        grammar_scope(grammar, family=family, meter=meter, measures=intent['measure_count'], fifths=intent['concert_fifths'], **{'phrase_distribution': intent['phrase_distribution']} if 'phrase_distribution' in intent and (not tonal) else {})
        require([r['instrument_id'] for r in rows] == ['flute', 'clarinet_bb', 'cello'], 'STATE_CONTEXT_TRIO_SCOPE')
    rhythm_plan = grammar['part_rhythm_plan']
    automatic = type(rhythm_plan) is dict and rhythm_plan.get('policy_id') == AUTO_POLICY
    if automatic:
        from .phrase_variation import normalize
        normalize(grammar.get('phrase_variation'))
        require(intent['measure_count'] == 8, 'AUTOMATIC_EIGHT_MEASURES')
    else:
        require('phrase_variation' not in grammar, 'EXPLICIT_AUTOMATIC_AUTHORITY_CONFLICT')
    normalize_plan(rhythm_plan, part_ids=[r['part_id'] for r in rows], measure_count=intent['measure_count'], group_count=len(groups), canonical=automatic and 'parts' in rhythm_plan, beat_repeats=intent.get('beat_repeats'))
    harmony = intent['harmony']
    if wide:
        from .harmony_timeline import normalize
        require(harmony == normalize(harmony), 'TIMELINE_HARMONY')
    else:
        require(set(harmony) == {'qualities', 'slash_bass', 'display'} and harmony['display'] is False and (type(harmony['slash_bass']) is bool) and harmony['qualities'] and (set(harmony['qualities']) <= {'major', 'minor', 'dominant7', 'major7', 'minor7', 'diminished', 'sus4'}), 'BASIC_HARMONY')
    controls = intent.get('time_controls')
    from .part_silence import selection
    if curve:
        require(selection(intent) is not None and [r['instrument_id'] for r in rows] == ['flute', 'clarinet_bb', 'cello'], 'TEMPO_CURVE_SILENCE_TRIO_REQUIRED')
        check_controls(controls, intent['measure_count'], intent['tempo_timeline'], meter=meter)
    else:
        require(initial_control(controls, silence=selection(intent) is not None, navigation=navigation) == controls, 'INITIAL_TEMPO')
    require(page.get('policy_id') == 'printable-score-page-v1' and page.get('profile') == 'standard' and (page.get('length_mode') == 'fixed') and (page.get('page_format') == 'A4_portrait'), 'PAGE_SCOPE')
    if 'notation' in intent:
        from .composable_expressions import check_selection
        from .expression_plan import PART_POLICY
        check_selection(intent['notation'], measure_count=intent['measure_count'] if beat_chain else 8)
        plan = intent['notation'].get('expression_plan', {})
        roles = {r['part_id']: r['role'] for r in rows}
        if explicit_occurrences:
            anchors = [a for row in intent['notation']['occurrence_plan']['occurrences'] for a in row['anchors']]
        else:
            require(plan.get('policy_id') == PART_POLICY, 'PART_EXPRESSION_REQUIRED')
            anchors = [row[key] for name in ('points', 'hairpins') for row in plan[name] for key in (('anchor',) if name == 'points' else ('start', 'end'))]
        for a in anchors:
            require(a['part_id'] in roles and a['voice_role'] == roles[a['part_id']] and (a['measure_index'] <= intent['measure_count']), 'EXPRESSION_OWNER')
    from .music_features import resolve_presentation
    resolve_presentation(intent)


def validate_music_selection(music, family):
    from .metric_rhythm import selected as metric_selected, validate_music_selection as validate_metric
    if metric_selected(music):
        validate_metric(music, family)
        return music["views"].get("bundle_policy")
    from .instrumental_views import instrumentation
    rows = instrumentation(music.get("instrumentation"), ensemble_context=music.get('ensemble_context'), rule_selection=music.get('score_variation'), guitar_chart=music.get('tablature',{}).get('harmony_chart')); views = music["views"]
    if 'ensemble_views' in views:
        from .ensemble_display import normalize_views
        normalize_views(views['ensemble_views'],music.get('ensemble_context'))
    from .part_silence import selection, normalize
    silence=selection(music)
    if silence is not None:
        normalize(silence,part_ids=[r['part_id'] for r in rows])
        require('ensemble_context' in music or [r['instrument_id'] for r in rows]==['flute','clarinet_bb','cello'],'SILENCE_TRIO_SCOPE')
    if 'uncompressed_control_part' in views:
        require(silence is not None and type(views['uncompressed_control_part']) is int
            and views['uncompressed_control_part']==2 and views['compress_rests'] is True,'UNCOMPRESSED_CONTROL_SELECTION')
    if 'repeat_expanded_control_part' in views:
        from .measure_repeats import normalize_policy, selected_v2, selected_owner
        from .repeat_display import POLICY as DISPLAY_POLICY
        index=views['repeat_expanded_control_part']
        policy=music.get('measure_repeats')
        require(selected_v2(policy) and type(index) is int and 1<=index<=len(rows)
            and views.get('bundle_policy')=={'policy_id':BUNDLE}
            and silence is None and views['compress_rests'] is False
            and not any(k in views for k in ('uncompressed_control_part','compact_satb','tab_part_indices'))
            and 'tablature' not in music, 'REPEAT_CONTROL_SELECTION')
        policy=normalize_policy(policy,8)
        require(selected_owner(policy)[0]==rows[index-1]['part_id'], 'REPEAT_CONTROL_SELECTED_PART')
        for page in (music.get('page_layout',{}),views.get('page_layout',{})):
            require(page.get('repeat_display',{'policy_id':DISPLAY_POLICY,'mode':'abbreviated'})
                =={'policy_id':DISPLAY_POLICY,'mode':'abbreviated'}, 'REPEAT_CONTROL_BASE_DISPLAY')
    require(family == "ensemble_score_bounded" and selected(music)
        and music.get("composition", {}).get("policy_id") == "composable-music-v1", "BUNDLE_CONTEXT")
    if 'cue_overlay' in views:
        from .part_cue_overlay import validate_music_selection as validate_cues
        validate_cues(music, family)
        return None
    if 'ensemble_views' in views and 'bundle_policy' not in views:
        require(len(views['part_indices']) <= 2 and all(type(i) is int and 1 <= i <= len(rows) for i in views['part_indices'])
            and views['page_count'] == 1 and views['compress_rests'] is False
            and views['written_policy'] == 'written' and views.get('harmony_policy', 'written') == 'written'
            and views['parent_count'] is None and not music['continuity_spans']
            and music['tie_at_page_boundary'] is False, 'ENSEMBLE_ORIGINAL_PART_SUBSET')
        return None
    if ('ossia_views' in views or 'ossia_plan' in music) and 'bundle_policy' not in views:
        from .ossia import normalize, normalize_views
        normalize(music.get('ossia_plan'))
        if 'ossia_views' in views:
            normalize_views(views['ossia_views'],music['ossia_plan'])
        require(len(views['part_indices'])<=2 and all(type(i) is int and 1<=i<=len(rows) for i in views['part_indices'])
            and views['page_count']==1 and views['compress_rests'] is False and views['written_policy']=='written'
            and views.get('harmony_policy','written')=='written' and views['parent_count'] is None
            and not music['continuity_spans'] and music['tie_at_page_boundary'] is False,'OSSIA_ORIGINAL_PART_SUBSET')
        return None
    from .navigation_policy import selected as navigation_selected
    if 'bundle_policy' not in views and navigation_selected(music.get('navigation')):
        require(views['part_indices'] == [] and views['page_count'] == 1
            and views['compress_rests'] is False and views['written_policy'] == 'written'
            and views.get('harmony_policy', 'written') == 'written'
            and views['parent_count'] is None and not music['continuity_spans']
            and music['tie_at_page_boundary'] is False, 'NAVIGATION_FULL_SCORE_SELECTION')
        return None
    if 'bundle_policy' not in views and 'techniques' in music:
        require(views['part_indices']==[3] and [r['instrument_id'] for r in rows]==['flute','clarinet_bb','cello']
            and views['page_count']==1 and views['compress_rests'] is False and views['written_policy']=='written'
            and views.get('harmony_policy','written')=='written' and views['parent_count'] is None
            and not music['continuity_spans'] and music['tie_at_page_boundary'] is False,'TECHNIQUE_ORIGINAL_CELLO_SUBSET')
        return None
    require(views.get("bundle_policy") == {"policy_id": BUNDLE}
        and set(views) <= {"bundle_policy", "part_indices", "page_count", "compress_rests", "written_policy", "parent_count", "page_layout", "page_components", "harmony_policy", "uncompressed_control_part", "repeat_expanded_control_part", "ossia_views", "ensemble_views"}
        and views["part_indices"] == list(range(1, len(rows) + 1))
        and all(type(n) is int for n in views["part_indices"])
        and views["page_count"] == 1 and (type(views['compress_rests']) is bool if silence is not None else views["compress_rests"] is False)
        and views["written_policy"] == "written" and views.get("harmony_policy", "written") == "written" and views["parent_count"] is None
        and not music["continuity_spans"] and music["tie_at_page_boundary"] is False, "BUNDLE_ALL_PARTS")
    return {"policy_id": BUNDLE}


def validate_manifest_selection(parent, source):
    from .instrumental_views import validate_manifest_selection as old_membership
    from .metric_rhythm import selected as metric_selected
    # Reuse the established topology predicate on a local dispatch-only copy;
    # the actual new authority is checked separately by the common compositor.
    require(parent.get("source_view_bundle_policy") == {"policy_id": BUNDLE}
        and (selected(source) or metric_selected(source)) and source.get("composition", {}).get("policy_id") == "composable-music-v1", "BUNDLE_SOURCE")
    views=parent.get('score_views',[])
    from .ensemble_display import is_view as ensemble_view
    ensemble=[v for v in views if ensemble_view(v.get('view_id'))]
    if ensemble:
        require(source.get('ensemble_context') is not None and all(v.get('part_order')==[p['part_id'] for p in source['parts']]
            for v in ensemble),'ENSEMBLE_MANIFEST_PART_OWNERS')
        views=[v for v in views if v not in ensemble]
    controls=[v for v in views if v.get('view_id','').endswith('_uncompressed')]
    repeat_controls=[v for v in views if v.get('view_id','').endswith('_repeat_expanded')]
    require(not (controls and repeat_controls), 'CONTROL_MANIFEST_COLLISION')
    if controls:
        from .part_silence import require_control_view
        require(len(controls)==1 and views[-1] is controls[0]
            and controls[0]['view_id']==require_control_view(source,2)
            and controls[0].get('part_order')==[source['parts'][1]['part_id']], 'CONTROL_MANIFEST_MEMBERSHIP')
        from .document_context import DocumentContext
        expected=DocumentContext.from_mapping(controls[0].get('source_page_policy',{}).get('document_context')).page_count
        require(controls[0].get('renders') and all(len(r.get('page_order',[]))==expected for r in controls[0]['renders']), 'CONTROL_DOCUMENT_PAGE_COUNT')
    if repeat_controls:
        from .measure_repeats import selected_owner
        from .repeat_display import POLICY as DISPLAY_POLICY
        part_id=selected_owner(source['measure_repeats']['policy'])[0]
        index=next(i for i,p in enumerate(source['parts'],1) if p['part_id']==part_id)
        control=repeat_controls[0]
        require(len(repeat_controls)==1 and views[-1] is control
            and control.get('view_id')==require_repeat_control_view(source,index)
            and control.get('part_order')==[part_id], 'REPEAT_CONTROL_MANIFEST_MEMBERSHIP')
        normal=next((v for v in views if v.get('view_id')==f'part_{index:03d}'),None)
        require(normal is not None, 'REPEAT_CONTROL_ORIGINAL_VIEW')
        expected=deepcopy(normal.get('source_page_policy',{}))
        expected['repeat_display']={'policy_id':DISPLAY_POLICY,'mode':'expanded'}
        require(control.get('source_page_policy')==expected and control.get('renders')
            and all(len(r.get('page_order',[]))==1 for r in control['renders']), 'REPEAT_CONTROL_MANIFEST_DISPLAY')
        require(all(v.get('source_page_policy',{}).get('repeat_display',{}).get('mode','abbreviated')=='abbreviated'
            for v in (parent,*views) if v not in repeat_controls), 'REPEAT_CONTROL_BASE_DISPLAY')
    old_membership({**parent, 'score_views':[v for v in views if v not in controls+repeat_controls],
        "source_view_bundle_policy": {"policy_id": "instrumental-all-parts-v1"}}, source)


def require_repeat_control_view(source,part_index,*,compressed=False):
    """Name a selected part's print comparison without a second music source."""
    from .instrumental_views import instrumentation
    from .measure_repeats import normalize_policy, selected_v2, selected_owner
    policy=source.get('measure_repeats',{}).get('policy')
    rows=instrumentation(source.get('instrumentation'), rule_selection=source.get('score_variation'), guitar_chart=source.get('tablature',{}).get('harmony_chart',{}).get('policy'))
    require(source.get('family')=='ensemble_score_bounded' and selected(source)
        and source.get('composition',{}).get('policy_id')=='composable-music-v1'
        and selected_v2(policy) and type(part_index) is int and 1<=part_index<=len(rows)
        and compressed is False and 'tablature' not in source, 'REPEAT_CONTROL_SOURCE_SCOPE')
    owner=selected_owner(normalize_policy(policy,8))
    require(rows[part_index-1]['part_id']==owner[0]
        and any(p['part_id']==owner[0] for p in source['parts'])
        and [(v['part_id'],v['voice_id']) for v in source['voices'] if v['part_id']==owner[0]]==[owner]
        and len([s for s in source['staves'] if s['part_id']==owner[0]])==1,
        'REPEAT_CONTROL_SELECTED_PART')
    return f'part_{part_index:03d}_repeat_expanded'


def initial_control(values, *, silence=False, navigation=False):
    """Closed canonical initial tempo; values remain in the shared time owner."""
    from .instrumental_views import initial_control as quarter_control
    if silence or navigation:
        require(type(values) is list and 1<=len(values)<=2 and all(type(r) is dict for r in values),'SILENCE_TEMPO')
        numbers=[r.get('measure_index') for r in values]
        require(all(type(n) is int and 1<=n<=8 for n in numbers) and numbers==sorted(set(numbers)) and numbers[0]==1,'SILENCE_TEMPO_BARS')
        return [{**initial_control([{**r,'measure_index':1}])[0],'measure_index':n} for r,n in zip(values,numbers,strict=True)]
    require(type(values) is list and len(values) == 1 and type(values[0]) is dict, "INITIAL_TEMPO")
    row = values[0]
    beat = row.get("beat_unit", 4), row.get("beat_dots", 0)
    require(all(type(n) is int for n in beat) and beat in {(4, 0), (8, 0), (4, 1)}, "INITIAL_TEMPO_BEAT")
    canonical = quarter_control([{**row, "beat_unit": 4, "beat_dots": 0}])[0]
    canonical.update(beat_unit=beat[0], beat_dots=beat[1])
    return [canonical]


def source_views(music, family):
    """Replay the public v2 selection without a composer or request compiler."""
    validate_music_selection(music, family)
    spec = music["views"]
    result=[{"view_id": f"part_{i:03d}", "part_index": i, "page_count": 1,
        "compress_rests": spec['compress_rests'], "written_policy": "written", **({"bundle_policy": {"policy_id": BUNDLE}} if 'bundle_policy' in spec else {}),
        **({"harmony_policy": spec["harmony_policy"]} if "harmony_policy" in spec else {}),
        **({"page_layout": deepcopy(spec["page_layout"])} if "page_layout" in spec else {})}
        for i in spec["part_indices"]]
    if 'tab_part_indices' in spec:
        # validate_music_selection admits this field only for the explicit
        # capability-routed fretted context. Preserve standard view semantics.
        result.extend({'view_id': f'tab_{i:03d}', 'part_index': i, 'page_count': spec['page_count'],
            'compress_rests': False, 'written_policy': 'written', 'notation_representation': 'tablature',
            **({'page_layout': deepcopy(spec['page_layout'])} if 'page_layout' in spec else {})}
            for i in spec['tab_part_indices'])
    if 'cue_overlay' in spec:
        base = result[0]
        result.insert(0, {**deepcopy(base), 'view_id': base['view_id'] + '_cue', 'cue_overlay': deepcopy(spec['cue_overlay'])})
    if 'uncompressed_control_part' in spec:
        base=next(v for v in result if v['part_index']==spec['uncompressed_control_part'])
        result.append({**deepcopy(base),'view_id':base['view_id']+'_uncompressed','compress_rests':False})
    if 'repeat_expanded_control_part' in spec:
        from .repeat_display import POLICY as DISPLAY_POLICY
        base=next(v for v in result if v['part_index']==spec['repeat_expanded_control_part'])
        page=deepcopy(base.get('page_layout',music['page_layout']))
        page['repeat_display']={'policy_id':DISPLAY_POLICY,'mode':'expanded'}
        result.append({**deepcopy(base),'view_id':base['view_id']+'_repeat_expanded','page_layout':page})
    from .view_page_components import apply_views
    return apply_views(music, result)


def validate_topology(source):
    from .instrumental_views import instrumentation
    from .metric_rhythm import selected as metric_selected
    ensemble = source.get('ensemble_context', {}).get('selection')
    declarations = instrumentation(source.get('instrumentation'), ensemble_context=ensemble, rule_selection=source.get('score_variation'), guitar_chart=source.get('tablature', {}).get('harmony_chart', {}).get('policy'))
    ids = [r['part_id'] for r in declarations]
    parts, staves, voices = (source['parts'], source['staves'], source['voices'])
    actual = [r['part_id'] for r in parts]
    require(source.get('family') == 'ensemble_score_bounded' and (selected(source) or metric_selected(source)) and (source.get('composition', {}).get('policy_id') == 'composable-music-v1') and (len(actual) == len(set(actual))) and all((i in ids for i in actual)) and (source.get('view_projection') is not None or actual == ids), 'SOURCE_CONTEXT')
    from .ensemble_context import player_for
    count = lambda pid: len(player_for(ensemble, pid)['subgroups']) or 1 if ensemble is not None else 1
    from .guitar_realization import selected as event_selected
    guitar_event = event_selected(source.get('tablature', {}).get('harmony_chart', {}).get('policy'))
    if guitar_event:
        require(len(parts) == len(staves) == 1 and len(voices) == 2 and all((v['part_id'] == parts[0]['part_id'] and v['semantic_staff_id'] == staves[0]['staff_id'] for v in voices)) and (staves[0]['part_id'] == parts[0]['part_id']), 'GUITAR_EVENT_SOURCE_TOPOLOGY')
    else:
        require(len(staves) == len(voices) == sum((count(p['part_id']) for p in parts)) and all((len([s for s in staves if s['part_id'] == p['part_id']]) == count(p['part_id']) and len([v for v in voices if v['part_id'] == p['part_id']]) == count(p['part_id']) for p in parts)), 'SOURCE_TOPOLOGY')
    by_part = {r['part_id']: r for r in declarations}
    from .rule_music import instrumental_route
    route = instrumental_route(source, source.get('family'))
    tab = source.get('tablature') or {}
    tab_view = route is not None and route.logical_family == 'fretted_guitar' and (tab.get('view_kind') == 'tablature') and (len(actual) == 1) and ((source.get('view_projection') or {}).get('view_id') == f'tab_{ids.index(actual[0]) + 1:03d}')
    strings = {r['part_id']: len(r['open_midi']) for r in tab.get('setups', [])} if tab_view else {}
    from .capability_routing import MIXED_POLICY
    unpitched = {p.part_id for p in route.parts if p.pitch_kind == 'unpitched'} if route is not None and route.policy_id == MIXED_POLICY else set()
    role_match = [v['role'] for v in voices] == [by_part[parts[0]['part_id']]['role'], 'bass'] if guitar_event else all((v['role'] == by_part[v['part_id']]['role'] for v in voices))
    require(role_match and all((s['line_count'] == (strings.get(s['part_id']) if tab_view else 1 if s['part_id'] in unpitched else 5) and s['sound_kind'] == ('unpitched' if s['part_id'] in unpitched else 'pitched') and (not tab_view or s['coordinate_policy'] == 'tablature_string_lines') for s in staves)), 'SOURCE_ROLES')
