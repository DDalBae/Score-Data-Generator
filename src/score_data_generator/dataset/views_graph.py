"""Independent portable source/projection/printed-token joins; no generator imports."""
from score_data_generator.contracts.score_schema import score_profile
from fractions import Fraction

from .contract import canonical_digest, require
from .grouped_graph import _index, _ratio, _paired_rows, _fragments
from .harmony_display import POLICIES, projected_display, validate_displays


def selected_view(parent, view_id):
    if view_id in {None, "full_score"}:
        return parent
    matches = [v for v in parent.get("score_views", []) if v.get("view_id") == view_id]
    require(len(matches) == 1, "VIEW_MANIFEST_MEMBERSHIP")
    return matches[0]


def validate_view_manifest_count(views,bundle,source,read_source):
    from score_data_generator.notation.ossia import view_index
    require(type(views) is list and all(type(v) is dict for v in views),'VIEW_MANIFEST_IDS')
    auxiliary=[v for v in views if view_index(v.get('view_id')) is not None]
    limit = 4 if bundle else 2
    primary = [v for v in views if view_index(v.get('view_id')) is None]
    if len(primary) > limit:
        if callable(source):
            source = source()
        from score_data_generator.notation.ensemble_display import is_view
        from score_data_generator.notation.instrument_resources import selected, validate_parts
        from score_data_generator.notation.composition_strategy import INSTRUMENTAL_POLICY
        from score_data_generator.notation.rhythm_section import band_document_source
        strategy = (source.get('composition_strategy') or {}).get('selection', {})
        shared = bundle and strategy.get('policy_id') == INSTRUMENTAL_POLICY and selected(strategy)
        band = not bundle and band_document_source(source)
        displays = [v for v in primary if is_view(v.get('view_id'))]
        if shared or band:
            from score_data_generator.notation.instrumentation import normalize_declaration
            declaration = normalize_declaration(source.get('instrumentation'))
            require(source.get('family') == 'ensemble_score_bounded' and not source.get('view_projection')
                and declaration == source['instrumentation'], 'VIEW_COMPLETE_SOURCE_DECLARATION')
            rows = declaration['parts']
            if shared:
                validate_parts(rows)
            declared = [(row['part_id'], row['instrument_id']) for row in rows]
            require([(p['part_id'], p['instrument_id']) for p in source['parts']] == declared,
                'VIEW_COMPLETE_SOURCE_PARTS')
            ids = [p for p, _ in declared]
            require(not displays or shared and bool(source.get('ensemble_context')) and len(displays) <= 2
                and all(v.get('part_order') == ids for v in displays), 'VIEW_COMPLETE_DISPLAY_SELECTION')
            originals = primary[:len(ids)]
            require(primary == originals + displays and len(originals) == len(ids)
                and all(v.get('view_id') == f'part_{i:03d}' and v.get('part_order') == [part]
                        for i, (v, part) in enumerate(zip(originals, ids), 1)), 'VIEW_COMPLETE_ORIGINAL_PARTS')
            limit = len(ids) + len(displays)
        elif bundle:
            from score_data_generator.notation.rule_music import instrumental_route
            from score_data_generator.notation.capability_routing import MIXED_POLICY
            route = instrumental_route(source, source.get('family'))
            require(route is not None and route.policy_id == MIXED_POLICY, 'VIEW_MIXED_ROUTE_REQUIRED')
            limit = len(route.parts)
    require(len(auxiliary)<=4 and len(views)-len(auxiliary)<=limit
        and len({v.get('view_id') for v in views})==len(views),'VIEW_MANIFEST_IDS')
    if auxiliary and callable(source):source=source()
    for view in auxiliary:
        projected=read_source(view['semantic'])
        projection=validate_source_projection(source,projected)
        require(projection.get('view_id')==view['view_id'] and 'ossia_display' in projection,
            'VIEW_MANIFEST_AUXILIARY_SELECTION')


def validate_view_capture_lineage(row, transform, visual_payload):
    expected = row["view_id"] if row["view_id"] != "full_score" else None
    require(transform.get("view_id") == visual_payload.get("view_id") == expected, "VIEW_CAPTURE_LINEAGE")


def validate_source_projection(source, projected):
    if (projected.get('view_projection') or {}).get('kind')=='ensemble_display':
        from .ensemble_display import validate_projection
        return validate_projection(projected,source)
    if (projected.get("view_projection") or {}).get("kind") == "compact_satb":
        from .compact_satb import validate_compact_source
        validate_compact_source(projected, source)
        return projected["view_projection"]
    p = projected.get("view_projection")
    require(type(p) is dict and set(p) == {"view_id", "source_score_id", "source_semantic_sha256", "source_part_ids",
        "selected_part_ids", "source_staff_numbers", "printed_tokens", "inherited_control_ids", "page_count", "kind",
        "written_policy", "multi_rest_policy", "harmony_policy"} | ({"cue_overlay"} if "cue_overlay" in p else set())
        | ({'ossia_display'} if 'ossia_display' in p else set()), "VIEW_PROJECTION_SCHEMA")
    require(score_profile(source) == score_profile(projected) == "musical"
        and source.get("view_projection") is None and p["source_semantic_sha256"] == canonical_digest(source)
        and p["source_score_id"] == source["score_id"] == projected["score_id"], "VIEW_SOURCE_SEMANTIC_BINDING")
    from score_data_generator.notation.sectional_form import selected as form_selected
    form = source.get('grammar_plan', {}).get('policy', {}).get('section_form', {})
    page_limit = 16 if form.get('policy_id') == 'sectional-form-plan-v2' else 6 if form_selected(source) else 4
    require(p["kind"] == "part_view" and p["written_policy"] == "written"
        and p["harmony_policy"] in (POLICIES if source.get("musical_notation") else {"concert_symbols_hidden_on_transposing_written_part"})
        and p["multi_rest_policy"] in {"disabled", "complete_part_silence_2_to_8_boundary_split_v1"}
        and type(p["page_count"]) is int and 1 <= p["page_count"] <= page_limit, "VIEW_POLICY")
    require(p["source_part_ids"] == [r["part_id"] for r in source["parts"]]
        and len(p["selected_part_ids"]) == 1 and p["selected_part_ids"][0] in p["source_part_ids"], "VIEW_PART_MEMBERSHIP")
    part_id = p["selected_part_ids"][0]
    part = next(r for r in source["parts"] if r["part_id"] == part_id)
    tab_view = (projected.get("tablature") or {}).get("view_kind") == "tablature"
    index=p['source_part_ids'].index(part_id)+1
    expected_id=('tab_' if tab_view else 'part_')+f'{index:03d}'
    if 'ossia_display' in p:
        require(not tab_view and 'cue_overlay' not in p and source.get('ossia_plan') is not None,'OSSIA_VIEW_CONTEXT')
        expected_id=f'part_{index:03d}_ossia_'+canonical_digest(p['ossia_display'])[:12]
    if 'cue_overlay' in p:
        require(not tab_view, 'CUE_STANDARD_PART_VIEW')
        expected_id += '_cue'
    if p['view_id'].endswith('_uncompressed'):
        from score_data_generator.notation.part_silence import require_control_view
        require(not tab_view,'VIEW_CONTROL_STANDARD_ONLY')
        expected_id=require_control_view(source,index,compressed=p['multi_rest_policy']!='disabled')
    if p['view_id'].endswith('_repeat_expanded'):
        repeat = source.get("measure_repeats", {}).get("policy", {})
        require(not tab_view and repeat.get("policy_id") == "previous-measure-repeat-v2"
            and repeat.get("blocks") and all(block.get("part_id") == part_id for block in repeat["blocks"]),
            "VIEW_REPEAT_EXPANDED_SELECTED_OWNER")
        expected_id += "_repeat_expanded"
    require(p['view_id']==expected_id and projected['parts']==[part],'VIEW_IDENTITY')
    staves = [s for s in source["staves"] if s["part_id"] == part_id]
    staff_ids = {s["staff_id"] for s in staves}
    expected_staves = [{**s, "number": i} for i, s in enumerate(staves, 1)]
    if tab_view:
        setups = [s for s in (source.get("tablature") or {}).get("setups", []) if s["part_id"] == part_id]
        require(len(setups) == 1 and len(staves) == 1 and p["multi_rest_policy"] == "disabled", "TAB_VIEW_SOURCE_SETUP")
        expected_staves = [{**s, "line_count": len(setups[0]["open_midi"]), "coordinate_policy": "tablature_string_lines"} for s in expected_staves]
    ensemble=source.get('ensemble_context')
    require(1 <= len(staves) <= (3 if ensemble is not None else 2)
        and (len(staves) == 1 or part["instrument_id"] == "piano" or ensemble is not None)
        and p["source_staff_numbers"] == [[s["staff_id"], s["number"]] for s in staves]
        and projected["staves"] == expected_staves, "VIEW_STAFF_NUMBERING")
    voices = [v for v in source["voices"] if v["part_id"] == part_id]
    voice_ids = {v["voice_id"] for v in voices}
    events = [e for e in source["events"] if e["voice_id"] in voice_ids]
    event_ids = {e["event_id"] for e in events}
    expected = {"parts": [part], "staves": projected["staves"], "voices": voices, "events": events,
        "state_timeline": [s for s in source["state_timeline"] if s["staff_id"] in staff_ids],
        "grace_groups": [g for g in source["grace_groups"] if g["anchor_event_id"] in event_ids]}
    for key in ("relations", "notation_controls"):
        require(all(not (set(r["event_ids"]) & event_ids) or set(r["event_ids"]) <= event_ids for r in source[key]), "VIEW_RELATION_PARTIAL_SELECTION")
        expected[key] = [r for r in source[key] if set(r["event_ids"]) <= event_ids and r["staff_id"] in staff_ids]
    expected["time_controls"], inherited = [], []
    for c in source["time_controls"]:
        if c["scope"] == "global" or c["anchor"]["part_id"] == part_id:
            if c["anchor"]["staff_id"] not in staff_ids:
                inherited.append(c["control_id"])
                c = {**c, "anchor": {**c["anchor"], "part_id": part_id, "staff_id": staves[0]["staff_id"]}}
            expected["time_controls"].append(c)
    require(p["inherited_control_ids"] == inherited, "VIEW_INHERITED_GLOBAL_CONTROLS")
    expected["harmonies"] = [{**h, "anchor": h["anchor"] if h["anchor"]["staff_id"] in staff_ids else {
        **h["anchor"], "part_id": part_id, "staff_id": staves[0]["staff_id"]},
        "display": False if part["transposition_semitones"] and not source.get("musical_notation") else h["display"]} for h in source["harmonies"]
        if h["scope"] == "global" or h["anchor"]["part_id"] == part_id]
    if source.get("musical_notation"):
        validate_displays(source)
        expected["harmony_displays"] = [projected_display(h, part, p["harmony_policy"]) for h in expected["harmonies"]]
    expected["staff_groups"] = _groups(source["staff_groups"], staff_ids)
    if source.get("instrument_techniques") is not None:
        feature = source["instrument_techniques"]
        controls = {c["control_id"] for c in expected["notation_controls"]}
        expected["instrument_techniques"] = {**feature,
            "states": [c for c in feature["states"] if c["anchor"]["part_id"] == part_id],
            "bowing_control_ids": [i for i in feature["bowing_control_ids"] if i in controls]}
        if "harmonics" in feature:
            expected["instrument_techniques"]["harmonics"] = [h for h in feature["harmonics"] if h["part_id"] == part_id]
        if "double_stops" in feature:
            expected["instrument_techniques"]["double_stops"]=[d for d in feature["double_stops"] if d["part_id"]==part_id]
    if source.get("ensemble_interaction") is not None:
        feature = source["ensemble_interaction"]
        expected["ensemble_interaction"] = {**feature,
            "cells": [cell for cell in feature["cells"] if cell["part_id"] == part_id],
            "coupling_bindings": [], "crossing_witnesses": [],
            "projection": {"source_score_id": source["score_id"],
                "source_semantic_sha256": canonical_digest(source),
                "source_plan_sha256": canonical_digest(feature), "selected_part_ids": [part_id]}}
    if source.get("measure_repeats", {}).get("policy", {}).get("policy_id") == "previous-measure-repeat-v2":
        from .measure_repeats import projected_repeat_component, validate_repeat_source
        validate_repeat_source(source)
        expected["measure_repeats"] = projected_repeat_component(source, [part_id])
    if source.get("beat_repeats", {}).get("policy", {}).get("policy_id") == "previous-beat-repeat-v2":
        from .beat_repeats import projected_repeat_component, validate_repeat_source
        validate_repeat_source(source)
        expected["beat_repeats"] = projected_repeat_component(source, [part_id])
    if tab_view:
        expected["tablature"] = {**source["tablature"], "view_kind": "tablature"}
    if 'ossia_plan' in source:
        from .ossia import validate_projection
        validate_projection(source,projected)
        expected['ossia_plan']=projected.get('ossia_plan')
    require(set(source)-({'ossia_plan'} if 'ossia_plan' not in projected else set()) == set(projected), "VIEW_SEMANTIC_SCHEMA_KEYS")
    for key in source:
        if key != "view_projection" and not (key=='ossia_plan' and key not in projected):
            require(projected[key] == expected.get(key, source[key]), "VIEW_REQUIRED_SOURCE_MEMBER:" + key)
    from score_data_generator.notation.part_silence import selection
    if selection(source) is not None:validate_print_tokens(projected)
    from .part_cue_overlay import validate_view
    validate_view(projected, source)
    return p


def _groups(rows, selected):
    groups = {g["group_id"]: g for g in rows}
    found = {}
    def visit(g):
        staff_ids = [s for s in g["staff_ids"] if s in selected]
        children = [c for c in g["child_group_ids"] if visit(groups[c])]
        if not staff_ids and not children:
            return False
        found[g["group_id"]] = {**g, "staff_ids": staff_ids, "child_group_ids": children,
            "symbol": g["symbol"] if len(staff_ids) > 1 or len(children) > 1 else "none"}
        return True
    visit(next(g for g in rows if g["parent_group_id"] is None))
    return [found[g["group_id"]] for g in rows if g["group_id"] in found]


def _boundaries(semantic):
    blocked = {s["measure_index"] for s in semantic["state_timeline"]
        if s["measure_index"] != 1 or _ratio(s["onset"])}
    blocked.update(c["anchor"]["measure_index"] for c in semantic["time_controls"])
    from .tempo_curve import selected as curve_selected, validate_curve_source
    if curve_selected(semantic):
        checked = validate_curve_source(semantic)
        points = {p['control_id']: p for p in checked['points']}
        for ramp in semantic['tempo_timeline']['ramps']:
            blocked.update(range(points[ramp['start_control_id']]['measure_index'],
                points[ramp['end_control_id']]['measure_index'] + 1))
    displays = validate_displays(semantic)
    blocked.update(h["anchor"]["measure_index"] for h in semantic["harmonies"]
        if displays.get(h["harmony_id"], h)["display"])
    events = {e["event_id"]: e for e in semantic["events"]}
    for r in (*semantic["relations"], *semantic["notation_controls"]):
        numbers = [events[e]["measure_index"] for e in r["event_ids"]]
        if numbers:
            blocked.update(range(min(numbers), max(numbers) + 1))
    blocked.update(events[g["anchor_event_id"]]["measure_index"] for g in semantic["grace_groups"])
    for key in ("repeats", "endings"):
        for row in semantic["navigation"][key]:
            blocked.update((row["start_measure"], row["end_measure"]))
    blocked.update(m["measure_index"] for m in semantic["navigation"]["marks"])
    from .part_cue_overlay import blocked_measures
    blocked.update(blocked_measures(semantic))
    if semantic.get('ossia_plan') is not None:
        from .ossia import validate_source
        for window in validate_source(semantic)['windows']:
            blocked.update(e['measure_index'] for e in window['alternatives'][0]['events'])
    return blocked


def validate_print_tokens(semantic):
    p=semantic["view_projection"]
    tokens=_index(p["printed_tokens"],"token_id","VIEW_PRINT_TOKEN_IDS")
    measures={m["number"]:m for m in semantic["measures"]}
    ordered, blocked = [], _boundaries(semantic)
    for token in tokens.values():
        require(set(token) == {"token_id", "kind", "source_measure_ids", "source_measure_numbers", "source_measure_durations",
            "source_event_ids", "staff_ids", "duration"}, "VIEW_PRINT_TOKEN_SCHEMA")
        numbers = token["source_measure_numbers"]
        require(numbers and all(type(n) is int and n in measures for n in numbers)
            and numbers == list(range(numbers[0], numbers[-1] + 1)), "VIEW_PRINT_TOKEN_ORDER")
        ordered.extend(numbers)
        require(token["token_id"] == f"print_{semantic['score_id']}_{p['view_id']}_{numbers[0]:03d}"
            and token["source_measure_ids"] == [measures[n]["measure_id"] for n in numbers]
            and token["source_measure_durations"] == [measures[n]["duration"] for n in numbers]
            and _ratio(token["duration"]) == sum((_ratio(measures[n]["duration"]) for n in numbers), Fraction(0))
            and token["staff_ids"] == [s["staff_id"] for s in semantic["staves"]], "VIEW_PRINT_TOKEN_TIME_MAPPING")
        expected_events = [e for n in numbers for e in semantic["events"] if e["measure_index"] == n]
        require(token["source_event_ids"] == [e["event_id"] for e in expected_events], "VIEW_PRINT_TOKEN_EVENT_MAPPING")
        if token["kind"] == "multi_rest":
            require(p["multi_rest_policy"] != "disabled" and 2 <= len(numbers) <= 8 and not set(numbers) & blocked,
                "VIEW_MULTIREST_HIDDEN_BOUNDARY")
            for n in numbers:
                local = [e for e in expected_events if e["measure_index"] == n]
                require(measures[n]["kind"] == "complete" and len(local) == len(semantic["voices"])
                    and {e["voice_id"] for e in local} == {v["voice_id"] for v in semantic["voices"]}
                    and all(e["kind"] == "mrest" and not e["notes"] and _ratio(e["onset"]) == 0
                        and _ratio(e["duration"]) == _ratio(measures[n]["duration"]) for e in local), "VIEW_MULTIREST_NOT_COMPLETE_SILENCE")
        else:
            require(token["kind"] == "measure" and len(numbers) == 1, "VIEW_PRINT_TOKEN_KIND")
    require(ordered == list(measures), "VIEW_SOURCE_MEASURE_PARTITION")
    return tokens


def validate_view_links(semantic, visual, alignment):
    p = semantic.get("view_projection")
    expected_view = p["view_id"] if p else "full_score"
    require(visual.get("view_id") == alignment.get("view_id") == expected_view, "VIEW_VISUAL_IDENTITY")
    if not p:
        require(visual.get("printed_tokens") == alignment.get("printed_tokens") == [], "VIEW_FULL_SCORE_NO_COMPRESSION")
        return
    tokens = _index(p["printed_tokens"], "token_id", "VIEW_PRINT_TOKEN_IDS")
    measures = {m["number"]: m for m in semantic["measures"]}
    events = {e["event_id"]: e for e in semantic["events"]}
    from score_data_generator.notation.score_display import staff_numbers
    local_numbers = staff_numbers(semantic)
    auxiliary = {}
    if semantic.get('ossia_plan') is not None:
        from .ossia_geometry import _selected
        for window, alternative, staves in _selected(semantic):
            for staff in staves:
                auxiliary[staff['display_staff_id']] = (staff['number'], window, alternative)
    for owner in (*visual["objects"], *alignment.get("links", [])):
        staff = owner.get("display_staff_id")
        require(staff is None or staff in local_numbers or staff in auxiliary, "VIEW_ACTUAL_DISPLAY_STAFF")
        if staff in auxiliary:
            number, window, alternative = auxiliary[staff]
            require(owner.get('owner_kind') == 'ossia_alternative'
                and owner.get('ossia_window_id') == window['window_id']
                and owner.get('ossia_alternative_id') == alternative['alternative_id']
                and owner.get('host_part_id') == window['host_part_id'], 'VIEW_AUXILIARY_SOURCE_OWNER')
            relation_id=owner.get('alternative_relation_id')
            if relation_id and owner.get('alternative_event_id') is None:
                # Native slur/tie fragments are measure siblings, not children
                # of <staff>. Their physical ancestor number is therefore None;
                # the separately declared display host must still be exact.
                relation=next((r for r in alternative['relations']
                    if r['relation_id']==relation_id and r['kind'] in {'tie','slur'}),None)
                require(relation is not None and staff=='ossia_'+window['window_id']+'_'+relation['staff_id'],
                    'VIEW_AUXILIARY_RELATION_HOST')
                number=None
        else:
            number = local_numbers.get(staff)
        require("view_local_staff_number" in owner and owner["view_local_staff_number"] == number,
            "VIEW_ACTUAL_LOCAL_STAFF_NUMBER")
    validate_print_tokens(semantic)
    printed = {t["source_measure_numbers"][0]: t for t in tokens.values()}
    observed = {o["measure_number"] for o in visual["objects"] if o.get("measure_number") is not None}
    require(observed and all(type(n) is int and n in printed for n in observed), "VIEW_ACTUAL_PRINTED_MEASURE_MEMBERSHIP")
    page_measures = {n for first in observed for n in printed[first]["source_measure_numbers"]}
    require(alignment["event_ids"] == [e["event_id"] for e in semantic["events"] if e["measure_index"] in page_measures],
        "VIEW_PAGE_REQUIRED_SOURCE_EVENTS")
    expected = {k: t for k, t in tokens.items() if t["kind"] == "multi_rest" and t["source_measure_numbers"][0] in page_measures}
    actual = _paired_rows(visual, alignment, "printed_tokens", "token_id", expected)
    fragment_ids = set()
    for key, row in actual.items():
        token = tokens[key]
        require(all(row.get(k) == v for k, v in token.items()) and row.get("source_alignment") == "PASSED"
            and row.get("measure_count") == len(token["source_measure_ids"]) and row.get("view_id") == p["view_id"], "VIEW_PRINTED_TOKEN_BINDING")
        fragments = _fragments(row, visual, fragment_ids)
        require([f["semantic_staff_id"] for f in fragments] == token["staff_ids"], "VIEW_MULTIREST_STAFF_MEMBERSHIP")
        for f, staff in zip(fragments, semantic["staves"]):
            ids = [e for e in token["source_event_ids"] if events[e]["semantic_staff_id"] == staff["staff_id"]]
            require(f["source_svg_id"] == key + "_s" + str(staff["number"])
                and f["source_event_ids"] == ids and f["display_staff_id"] == staff["staff_id"]
                and f.get("view_local_staff_number") == staff["number"]
                and f["measure_id"] == token["source_measure_ids"][0]
                and f["actual_count"] == len(token["source_measure_ids"]) and f["actual_symbol_validation"] == "PASSED"
                and f["geometry"]["kind"] != "NOT_COMPUTED", "VIEW_MULTIREST_ACTUAL_CARRIER")
            objects = [o for o in visual["objects"] if o.get("printed_token_id") == key
                and o.get("semantic_staff_id") == staff["staff_id"]]
            require(objects and any(o["class_key"] == "multi_rest_bar" for o in objects)
                and all(o["semantic_event_ids"] == ids and o.get("owner_kind") == "printed_multi_rest" for o in objects), "VIEW_MULTIREST_OBJECT_ALIGNMENT")
