"""Grouped targets require actual typed heads, source groups/text and silence."""
from collections import Counter
from dataclasses import asdict


def _observed_grace_heads(score, pages, rows):
    """Bind nonmetrical leaves to their source owner and actual page fragments."""
    from score_data_generator.core.polyphony import METER_POLYPHONY_POLICY
    policy=getattr(getattr(score, 'musical', None), 'polyphony', None)
    explicit = getattr(score.musical_notation, 'occurrence_plan', None) is not None
    contextual = getattr(score.musical_notation, 'symbol_plan', None) is not None
    if not explicit and not contextual and (policy is None or policy.policy.policy_id not in {METER_POLYPHONY_POLICY, "sustained-piano-polyphony-v3"}):
        return set(), True
    if contextual:
        from score_data_generator.notation.context_symbols import validate_source
        validate_source(score.as_mapping())
    if explicit:
        from score_data_generator.notation.occurrence_grace import validate_source
        source = score.as_mapping()
        validate_source(source, source['musical_notation']['occurrence_plan'])
    events={e.event_id:e for e in score.events}
    relations=[r for p in pages for r in p['visual_truth']['relations']]
    expected=set()
    for group in score.grace_groups:
        ids=[n.note_id for n in group.notes]
        anchor=events[group.anchor_event_id]
        actual=[r for r in relations if r['relation_id']==group.group_id]
        if len(actual)!=1:return set(), False
        relation=actual[0]
        if (relation.get('kind')!='grace_group' or relation.get('event_ids')!=[anchor.event_id]
            or relation.get('note_ids')!=ids or relation.get('start_event_id')!=anchor.event_id
            or relation.get('end_event_id')!=anchor.event_id
            or relation.get('value')!=('slashed' if group.slashed else 'unslashed')
            or relation.get('source_endpoint_validation')!='PASSED'
            or relation.get('actual_symbol_validation')!='PASSED'):return set(), False
        for order,identity in enumerate(ids):
            selected=[r for r in rows if r['tone_id']==identity]
            if len(selected)!=1:return set(), False
            row=selected[0]
            if (row.get('note_id')!=identity or row.get('event_id')!=anchor.event_id
                or row.get('source_event_id')!=anchor.event_id or row.get('grace_group_id')!=group.group_id
                or row.get('grace_order')!=order or row.get('measure_number')!=anchor.measure_index
                or row.get('semantic_staff_id')!=anchor.semantic_staff_id
                or row.get('display_staff_id')!=anchor.display_staff_id or row.get('voice_id')!=anchor.voice_id
                or not any(f.get('source_svg_id')==group.group_id and f.get('shape_numbers')
                    and all(f.get(k)==row.get(k) for k in ('page_id','system_id','measure_number','display_staff_id'))
                    for f in relation.get('fragments',()))):return set(), False
        expected.update(ids)
    return expected, True


def _semantic(score):
    pitched = [(e, n) for e in score.events for n in e.notes if getattr(n, "sound_kind", None) != "unpitched"]
    hits = [(e, n) for e in score.events for n in e.notes if getattr(n, "sound_kind", None) == "unpitched"]
    features = {"topology:staff_groups"} if score.staff_groups else set()
    if any(e.kind == "mrest" for e in score.events):
        features.add("rest:full_measure")
    if pitched and hits:
        features.add("sound:mixed")
    if any(p.transposition_semitones for p in score.parts):
        features.add("part:transposing")
    if any(s.line_count == 1 for s in score.staves):
        features.add("staff:single_line")
    features.update("time:" + c.kind for c in score.time_controls)
    if any(c.metronome_quarter_bpm is not None for c in score.time_controls):
        features.add("time:metronome")
    beat_repeats = getattr(getattr(score, "musical", None), "beat_repeats", None)
    if beat_repeats is not None and beat_repeats.repeats:
        features.add("repeat:previous_beat")
    return {"feature_keys": sorted(features), "part_count": len(score.parts), "staff_count": len(score.staves),
        "staff_group_count": len(score.staff_groups), "metrical_note_count": len(pitched), "unpitched_hit_count": len(hits),
        "full_measure_rests": sum(e.kind == "mrest" for e in score.events),
        "time_control_values": sorted({c.text for c in score.time_controls}),
        "declared_ranges": {p.part_id: asdict(p.declared_range) for p in score.parts if p.declared_range is not None}}


def observe_grouped(score, parent, pages_by_font):
    if not pages_by_font or any(not pages for pages in pages_by_font.values()):
        raise ValueError("GROUPED_OBSERVATION_FONT_PAGES_REQUIRED")
    from score_data_generator.core.wire import json_value
    from score_data_generator.core.tablature import is_tab_view
    tab_view = is_tab_view(score)
    semantic = _semantic(score)
    semantic_heads = {n.note_id: (e, n) for e in score.events for n in e.notes}
    repeat_source = score.as_mapping() if score.measure_repeats is not None else None
    repeat_engraving = None
    if repeat_source is not None:
        from score_data_generator.notation.measure_repeats import individually_printed_note_ids
        repeat_engraving = next(iter(pages_by_font.values()))[0].get('engraving')
        if score.measure_repeats.policy.policy_id == 'previous-measure-repeat-v2' and repeat_engraving is None:
            raise ValueError('MEASURE_REPEAT_OBSERVATION_ENGRAVING_REQUIRED')
        printed = set(individually_printed_note_ids(repeat_source, engraving=repeat_engraving))
        semantic_heads = {identity: pair for identity, pair in semantic_heads.items() if identity in printed}
    beat_source = score.as_mapping() if getattr(getattr(score, "musical", None), "beat_repeats", None) is not None else None
    beat_engraving = None
    if beat_source is not None:
        from score_data_generator.notation.beat_repeats import represented_event_ids
        beat_engraving = next(iter(pages_by_font.values()))[0].get('engraving')
        if beat_source["beat_repeats"]["policy"]["policy_id"] == "previous-beat-repeat-v2" and beat_engraving is None:
            raise ValueError('BEAT_REPEAT_OBSERVATION_ENGRAVING_REQUIRED')
        represented = represented_event_ids(beat_source, beat_engraving)
        semantic_heads = {identity: pair for identity, pair in semantic_heads.items()
            if pair[0].event_id not in represented}
    mrests = {e.event_id for e in score.events if e.kind == "mrest"}
    controls = {c.control_id: c for c in score.time_controls}
    fonts, failures = {}, []
    for font, pages in pages_by_font.items():
        if repeat_source is not None:
            from score_data_generator.dataset.measure_repeat_ink import validate_repeat_links
            for page in pages:
                from score_data_generator.notation.repeat_display import print_expanded
                if print_expanded(page.get('engraving')) != print_expanded(repeat_engraving):
                    raise ValueError('MEASURE_REPEAT_OBSERVATION_DISPLAY_MISMATCH')
                validate_repeat_links(repeat_source, page["visual_truth"], page["alignment"], engraving=page.get('engraving'))
        if beat_source is not None:
            from score_data_generator.dataset.beat_repeat_ink import validate_beat_repeat_links
            for page in pages:
                from score_data_generator.notation.repeat_display import print_expanded
                if print_expanded(page.get('engraving')) != print_expanded(beat_engraving):
                    raise ValueError('BEAT_REPEAT_OBSERVATION_DISPLAY_MISMATCH')
                validate_beat_repeat_links(beat_source, page["visual_truth"], page["alignment"], engraving=page.get('engraving'))
        objects = [o for p in pages for o in p["visual_truth"]["objects"]]
        groups = [g for p in pages for g in p["visual_truth"].get("staff_groups", [])]
        actual_controls = [c for p in pages for c in p["visual_truth"].get("time_controls", [])]
        rows = [r for p in pages for r in p["staff_truth"]["notehead_staff_alignment"]]
        valid = {r["tone_id"] for r in rows if (r.get("tablature_geometry", {}) if tab_view else
            r.get("pitch_geometry", r.get("unpitched_geometry", {}))).get("status") == "PASSED"}
        features = set()
        # The independent reader above has checked every declared carrier,
        # represented event and actual shape on each page of this font.
        if beat_source is not None and any(page["visual_truth"].get("beat_repeats") for page in pages):
            features.add("repeat:previous_beat")
        grace_heads, grace_bound = _observed_grace_heads(score, pages, rows)
        if (not grace_bound or valid != set(semantic_heads) | grace_heads
                or len(rows) != len(semantic_heads) + len(grace_heads)):
            failures.append(font + ":typed_notehead_alignment")
        else:
            pitched = [pair for pair in semantic_heads.values() if getattr(pair[1], "sound_kind", None) != "unpitched"]
            hits = [pair for pair in semantic_heads.values() if getattr(pair[1], "sound_kind", None) == "unpitched"]
            if pitched and hits:
                features.add("sound:mixed")
            transposing = {s.staff_id for s in score.staves if any(p.part_id == s.part_id and p.transposition_semitones for p in score.parts)}
            if any(e.semantic_staff_id in transposing for e, _ in pitched):
                features.add("part:transposing")
        good_groups = {g["group_id"] for g in groups if g.get("source_alignment") == "PASSED"}
        from score_data_generator.core.compact_satb import typed_display_groups
        page_layout = (pages[0].get("engraving") or {}).get("page_layout", {}) if pages else {}
        label_policy = page_layout.get("part_label_display")
        expected_groups = {g.group_id: json_value(asdict(g))
                           for g in typed_display_groups(score, part_label_display=label_policy)}
        complete_groups = all(len(p["visual_truth"].get("staff_groups", [])) == len(expected_groups)
            and {g["group_id"] for g in p["visual_truth"].get("staff_groups", [])} == set(expected_groups)
            and all(g.get("source_alignment") == "PASSED" and g.get("fragments")
                and all(f.get("source_staff_instances") for f in g["fragments"])
                and all(g.get(key) == value for key, value in expected_groups[g["group_id"]].items())
                for g in p["visual_truth"].get("staff_groups", [])) for p in pages)
        if getattr(score.view_projection, 'kind', None) == 'ensemble_display':
            # Source groups may have no physical surface in a selected system.
            # Check that exact allocation instead of crediting invisible ink.
            from score_data_generator.dataset.grouped_graph import validate_grouped_links
            for page in pages:
                validate_grouped_links(score.as_mapping(), page['visual_truth'], page['alignment'],
                    engraving=page.get('engraving'))
            complete_groups = True
        if complete_groups:
            features.add("topology:staff_groups")
        actual_rest_ids = {e for o in objects if o["class_key"] == "rest_1" for e in o["semantic_event_ids"]}
        if mrests and mrests <= actual_rest_ids:
            features.add("rest:full_measure")
        if any(s["line_count"] == 1 for p in pages for s in p["staff_truth"]["surfaces"]):
            features.add("staff:single_line")
        control_counts = Counter(c["control_id"] for c in actual_controls)
        valid_controls = {c["control_id"] for c in actual_controls if c["control_id"] in controls
            and control_counts[c["control_id"]] == 1 and c.get("source_alignment") == "PASSED" and c.get("fragments")
            and all(c.get(key) == value for key, value in json_value(asdict(controls[c["control_id"]])).items())}
        for kind in {c.kind for c in score.time_controls}:
            required = {c.control_id for c in score.time_controls if c.kind == kind}
            if required <= valid_controls:
                features.add("time:" + kind)
        metronome_ids = {c.control_id for c in score.time_controls if c.metronome_quarter_bpm is not None}
        if metronome_ids and metronome_ids <= valid_controls:
            features.add("time:metronome")
        features &= set(semantic["feature_keys"])
        fonts[font] = {"feature_keys": sorted(features), "register_checks": [], "checked_typed_heads": len(valid),
            "actual_class_counts": dict(sorted(Counter(o["class_key"] for o in objects).items())),
            "actual_group_ids": sorted(good_groups), "actual_time_control_ids": sorted(c["control_id"] for c in actual_controls),
            "actual_relation_ids": sorted({r["relation_id"] for p in pages for r in p["visual_truth"]["relations"]})}
    accepted = set.intersection(*(set(f["feature_keys"]) for f in fonts.values()))
    missing = sorted(set(parent["intent"]["targets"]) - accepted)
    return {"schema_version": "omr_notation_breadth_core_v5", "semantic": semantic, "fonts": fonts,
        "allocation": {"complexity": parent["complexity"], "lane": "bounded_grouped", "texture": parent["intent"]["texture"]},
        "requested_targets": parent["intent"]["targets"], "accepted_feature_keys": sorted(accepted),
        "missing_targets": missing, "register_failures": failures,
        "status": "PASSED" if not missing and not failures else "FAILED",
        "basis": "typed_semantics_and_actual_source_group_time_lyric_head_alignment", "training_admitted": False}
