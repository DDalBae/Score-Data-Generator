"""Source-owned notation gates with actual same-page/system conjunctions."""
from score_data_generator.dataset.musical_notation import validate_notation_source, notation_row_matches


def observe_notation(semantic, pages):
    """Run after native truth validation; never use source declarations as ink."""
    facts = validate_notation_source(semantic)
    sources = {r.get("control_id", r.get("relation_id")): r
        for r in (*semantic["relations"], *semantic.get("notation_controls", ()))}
    actual_ids, witnesses = set(), []
    joints = {key: [] for key in facts["joints"]}
    view = semantic.get("view_projection")
    view_id = view["view_id"] if view else "full_score"
    events = {e["event_id"]: e for e in semantic["events"]}
    explicit_graces = {}
    if 'occurrence_plan' in (semantic.get('musical_notation') or {}):
        from score_data_generator.notation.occurrence_grace import validate_source
        explicit_graces = {g['group_id']: g for g in validate_source(
            semantic, semantic['musical_notation']['occurrence_plan'])}
    for page in pages:
        visual = page["visual_truth"]
        if explicit_graces:
            from score_data_generator.dataset.notation_occurrences import validate_links
            validate_links(semantic, visual, page['alignment'])
            # Only independently joined actual groups contribute coverage.
            # The declaration alone does not make an on/after grace visible.
            for row in visual['relations']:
                if row['relation_id'] in explicit_graces and row.get('fragments'):
                    actual_ids.add(row['relation_id'])
                    witnesses.append({'control_id': row['relation_id'],
                        'feature': row['notation_feature_key'], 'view_id': view_id,
                        'page_id': visual['page_id'], 'page_no': visual['page_no'],
                        'fragments': row['fragments']})
        rows = {r["relation_id"]: r for r in visual["relations"]
            if r["relation_id"] in sources and notation_row_matches(sources[r["relation_id"]], r, semantic=semantic)}
        actual_ids.update(rows)
        if (semantic.get("musical_notation") or {}).get("policy_id") == "common-pitched-notation-v1":
            for row in rows.values():
                if "notation_feature_key" not in row:
                    continue
                witnesses.append({"control_id": row["relation_id"], "feature": row["notation_feature_key"],
                    "view_id": view_id, "page_id": visual["page_id"], "page_no": visual["page_no"],
                    **{key: row[key] for key in ("span", "endpoint_pitch", "expression_owner", "piano_mark_owner", "label_region_ids") if key in row},
                    "fragments": [{key: f[key] for key in ("fragment_id", "system_id", "engraving_system_id", "boundary_role", "shape_numbers", "observed_glyphs") if key in f}
                        for f in row["fragments"]]})
        staff = {r["tone_id"]: r for r in page["staff_truth"]["notehead_staff_alignment"]
            if r.get("pitch_geometry", {}).get("status") == "PASSED"}
        objects = {identity: o for o in visual["objects"] for identity in o.get("semantic_event_ids", ())}
        for key, candidates in facts["joints"].items():
            for candidate in candidates:
                ids = {value for name, value in candidate.items() if name.endswith(("control_id", "relation_id"))}
                if not ids <= set(rows):
                    continue
                systems = set.intersection(*({f["system_id"] for f in rows[identity]["fragments"]
                    if f["page_id"] == visual["page_id"]} for identity in ids))
                members = {e for identity in ids for e in sources[identity]["event_ids"]}
                if not members <= set(objects):
                    continue
                # Every participating event must bind actual ink on that same system,
                # including the displayed cross-staff tremolo member itself.
                systems &= {objects[e]["system_id"] for e in members} if len({objects[e]["system_id"] for e in members}) == 1 else set()
                if any(n["note_id"] not in staff for e in members for n in events[e]["notes"]):
                    continue
                if any(staff[n["note_id"]]["display_staff_id"] != events[e]["display_staff_id"]
                        for e in members for n in events[e]["notes"]):
                    continue
                for system_id in sorted(systems):
                    joints[key].append({**candidate, "view_id": view_id, "page_id": visual["page_id"],
                        "page_no": visual["page_no"], "system_id": system_id})
    features = {key for key, ids in facts["features"].items() if ids and set(ids) <= actual_ids}
    if "combination_policy" in (semantic.get("musical_notation") or {}) and semantic.get("pedal_timeline"):
        from score_data_generator.dataset.pedal_timeline import validate_pedal_links
        timeline = semantic["pedal_timeline"]
        from score_data_generator.notation.pedal_policy import intervals
        required = {a["control_id"] for a,b in intervals(timeline)}
        actual = set()
        for page in pages:
            validate_pedal_links(semantic, page["visual_truth"], page["alignment"])
            actual.update(r["relation_id"] for r in page["visual_truth"]["relations"]
                if r.get("value") == "time_change_span")
        if required and required <= actual:
            features.add("pedal:span")
            witnesses.append({"feature":"pedal:span", "owner":"pedal_timeline", "actual_interval_ids":sorted(required)})
    features.update("joint:" + key for key, witnesses in joints.items() if witnesses)
    return {"feature_keys": sorted(features), "actual_notation_ids": sorted(actual_ids),
        "notation_joint_witnesses": joints,
        **({"common_notation_witnesses": witnesses} if (semantic.get("musical_notation") or {}).get("policy_id") == "common-pitched-notation-v1" else {}),
        "basis": "source_owned_actual_fragments_and_positive_time_overlap_on_one_view_page_system"}
