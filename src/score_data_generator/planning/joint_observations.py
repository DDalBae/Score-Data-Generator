"""Small actual conjunctions, not unions of requested feature marginals.

Source witnesses are not render admission. Publication binds them and each
page's actual ink facts; only accepted metadata supplies observed conjunctions.
"""
from collections import defaultdict
from fractions import Fraction

SOURCE_KEYS = ("cross_staff_paired_tremolo_other_voice_slur",
    "cross_staff_beam_paired_tremolo_other_voice_slur",
    "grouped_transposing_pitched_unpitched")
STRONG_MODELS = ("book_curl_strong", "multi_crease_strong")
PAGE_FEATURES = ('upper_ledger', 'lower_ledger', 'single_line_staff')
JOINT_KEYS = SOURCE_KEYS + tuple(f"strong_{model}__{feature}" for model in STRONG_MODELS for feature in PAGE_FEATURES)
MAX_WITNESSES = 8


def _fraction(value):
    return Fraction(value["numerator"], value["denominator"])


def _wire(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def _add(facts, key, witness):
    row = facts[key]
    row["witness_count"] += 1
    row["status"] = "SOURCE_OBSERVED"
    if len(row["witnesses"]) < MAX_WITNESSES:
        row["witnesses"].append(witness)


def source_joint_facts(score, parent):
    facts = {key: {'status': 'SUPPORTED_UNOBSERVED', 'witness_count': 0, 'witnesses': []} for key in SOURCE_KEYS}
    events = {e['event_id']: e for e in score['events']}
    parts = {p['part_id']: p for p in score['parts']}
    staves = {s['staff_id']: s for s in score['staves']}
    offsets, cursor = ({}, Fraction(0))
    for measure in sorted(score['measures'], key=lambda m: m['number']):
        offsets[measure['number']] = cursor
        cursor += _fraction(measure['duration'])
    intervals = {i: (offsets[e['measure_index']] + _fraction(e['onset']), offsets[e['measure_index']] + _fraction(e['onset']) + _fraction(e['duration'])) for i, e in events.items()}

    def span(ids):
        return (min((intervals[i][0] for i in ids)), max((intervals[i][1] for i in ids)))

    def overlap(*ranges):
        low, high = (max((r[0] for r in ranges)), min((r[1] for r in ranges)))
        return [_wire(low), _wire(high)] if low < high else None

    def owner(event):
        return staves[event['semantic_staff_id']]['part_id']
    from score_data_generator.notation.score_display import cross_staff_event_ids
    crossed = set(cross_staff_event_ids(score))
    slurs = [r for r in score['relations'] if r['kind'] == 'slur']
    beams = [r for r in score['relations'] if r['kind'] == 'beam' and crossed.intersection(r['event_ids'])]
    for control in score.get('notation_controls', ()):
        if control['kind'] != 'tremolo_pair':
            continue
        members = [events[i] for i in control['event_ids']]
        for slur in slurs:
            if any((events[i]['voice_id'] == members[0]['voice_id'] for i in slur['event_ids'])):
                continue
            if any((owner(events[i]) != owner(members[0]) for i in slur['event_ids'])):
                continue
            for event in members:
                joint = overlap(intervals[event['event_id']], span(slur['event_ids']))
                if event['event_id'] in crossed and joint:
                    _add(facts, SOURCE_KEYS[0], {'tremolo_control_id': control['control_id'], 'cross_staff_event_id': event['event_id'], 'slur_relation_id': slur['relation_id'], 'overlap_whole_note_interval': joint})
            for beam in beams:
                if owner(events[beam['event_ids'][0]]) != owner(members[0]):
                    continue
                joint = overlap(span(beam['event_ids']), span(control['event_ids']), span(slur['event_ids']))
                if joint:
                    _add(facts, SOURCE_KEYS[1], {'beam_relation_id': beam['relation_id'], 'tremolo_control_id': control['control_id'], 'slur_relation_id': slur['relation_id'], 'overlap_whole_note_interval': joint})
    groups = {g['group_id']: g for g in score.get('staff_groups', ())}

    def leaves(group):
        return set(group['staff_ids']) or set().union(*(leaves(groups[i]) for i in group['child_group_ids']))
    pitched = [e for e in events.values() if e['notes'] and e.get('sound_kind', 'pitched') == 'pitched' and (parts[owner(e)]['transposition_semitones'] != 0)]
    hits = [e for e in events.values() if e['notes'] and e.get('sound_kind') == 'unpitched']
    for group in groups.values():
        members = leaves(group)
        a = next((e for e in pitched if e['semantic_staff_id'] in members), None)
        b = next((e for e in hits if e['semantic_staff_id'] in members), None)
        if a and b:
            _add(facts, SOURCE_KEYS[2], {'group_id': group['group_id'], 'transposing_pitched_event_id': a['event_id'], 'unpitched_event_id': b['event_id']})
    return {'schema_version': 'sdg_actual_source_conjunctions', 'basis': 'actual_source_owners_and_rational_time_not_requested_feature_flags', 'witness_limit_per_fact': MAX_WITNESSES, 'facts': facts, 'render_admission': False}


def page_joint_facts(staff, visual):
    if visual['coordinate_space'] != 'CLEAN_PX':
        raise ValueError('JOINT_PAGE_REQUIRES_ACTUAL_CLEAN_TRUTH')
    surfaces = {s['surface_id']: s for s in staff['surfaces']}
    feature_surfaces = {key: set() for key in PAGE_FEATURES}
    ledger = defaultdict(set)
    for row in staff.get('ledger_alignment', {}).get('note_links', ()):
        if row.get('status') == 'PASSED' and row.get('observed_ink_ids') and (row.get('side') in {'upper', 'lower'}):
            surface = row['surface_id']
            if surface in surfaces:
                feature_surfaces[row['side'] + '_ledger'].add(surface)
                ledger[row['side']].add(row['tone_id'])
    for surface in surfaces.values():
        if surface['line_count'] == 1 and len(surface['ordered_line_curves_px']) == 1:
            feature_surfaces['single_line_staff'].add(surface['surface_id'])
    result = {'schema_version': 'sdg_actual_page_conjunctions', 'page_id': visual['page_id'],
        'frame': 'CLEAN_PX', 'feature_surface_ids': {k: sorted(v) for k, v in feature_surfaces.items()},
        'aligned_pitched_ledger_notes': {side: len(ledger[side]) for side in ('upper', 'lower')},
        'basis': 'actual_final_svg_staff_and_source_owned_geometry_not_parent_marginals'}
    if visual.get('schema_version') == 'omr_visual_truth_core_v6':
        from .musical_coverage import musical_page_facts
        result['musical'] = musical_page_facts(visual)
    return result


def joint_observations(metadata):
    """Source conjunctions require all-font evidence; capture facts join one page/surface."""
    cells = {key: [] for key in JOINT_KEYS}
    source = metadata.get("joint_source_facts", {}).get("facts", {})
    breadth = metadata.get("breadth", {})
    accepted = set(breadth.get("accepted_feature_keys", ()))
    fonts = breadth.get("fonts", {})
    if breadth.get("status") != "PASSED" or not fonts:
        return {"status": "SUPPORTED_UNOBSERVED", "cells": cells}
    actual_ids = set.intersection(*(set(row.get("actual_relation_ids", ())) for row in fonts.values()))
    for key in SOURCE_KEYS[:2]:
        if any("notation_joint_witnesses" in row for row in fonts.values()):
            if all(row.get("notation_joint_witnesses", {}).get(key) for row in fonts.values()):
                cells[key].extend({**witness, "font_id": font} for font, row in fonts.items()
                    for witness in row["notation_joint_witnesses"][key])
            continue
        for witness in source.get(key, {}).get("witnesses", ()):
            ids = {v for k, v in witness.items() if k.endswith(("control_id", "relation_id"))}
            if ids <= actual_ids and "tremolo_pair:measured" in accepted and "relation:slur" in accepted:
                cells[key].append(witness)
    if {"topology:staff_groups", "sound:mixed", "part:transposing"} <= accepted:
        cells[SOURCE_KEYS[2]].extend(source.get(SOURCE_KEYS[2], {}).get("witnesses", ()))
    pages = {(r["font_id"], p["page_no"]): p.get("joint_page_facts", {})
        for r in metadata["renders"] for p in r["pages"]}
    for child in metadata["children"]:
        model = child["preset"]
        geometry, pixels = child.get("strong_geometry_quality", {}), child.get("strong_pixel_quality", {})
        if (model not in STRONG_MODELS or geometry.get("status") != "MEASURED"
                or geometry.get("target_status") != "WITHIN_ENGINEERING_TARGET" or pixels.get("status") != "MEASURED"
                or pixels.get("actual_png_dark_pixels_on_nonignored_staff_target", 0) <= 0
                or pixels.get("amodal_frame_change_l1_u8", 0) <= 0):
            continue
        page = pages.get((child["font_id"], child["page_no"]), {})
        low, high = geometry["planned_target_staff_spaces"]
        qualifying = {s["surface_id"] for s in geometry["surfaces"] if low <= s["staff_bow_staff_spaces"] <= high
            and s["clipping"] == "NONE"}
        for feature in PAGE_FEATURES:
            joint = sorted(qualifying & set(page.get("feature_surface_ids", {}).get(feature, ())))
            key = f"strong_{model}__{feature}"
            if joint and len(cells[key]) < MAX_WITNESSES:
                cells[key].append({"child_id": child["child_id"], "font_id": child["font_id"], "page_no": child["page_no"],
                    "severity": child["severity"], "view": child["view"], "qualified_surface_ids": joint[:MAX_WITNESSES]})
    return {"status": "ACCEPTED_OBSERVED" if any(cells.values()) else "SUPPORTED_UNOBSERVED", "cells": cells,
        "scope": "same_source_parent_and_for_capture_same_font_page_actual_surface",
        "not_visible_ink_attribution_or_model_accuracy": True}
