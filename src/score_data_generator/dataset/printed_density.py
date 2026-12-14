"""Actual printed page/system density joined to exact source-time observations."""
from collections import Counter
from math import isfinite

from score_data_generator.notation.score_display import display_staves
from score_data_generator.geometry.control_fragment_ownership import ControlFragmentBindings

from .contract import canonical_digest, require
from .graph import source_relation_ids
from .music_density import measure_source_density, validate_polyphony_density, requested


def measure_printed_density(semantic, engraving, visual, staff):
    require(visual.get("source") == "actual_final_svg" and visual.get("coordinate_space") == "CLEAN_PX"
        and visual["score_id"] == semantic["score_id"] == engraving["score_id"]
        and visual["page_id"] == staff["page_id"]
        and visual["raster_size"] == staff["frames"]["raster_size"], "PRINTED_DENSITY_SOURCE_FRAME")
    expected_view = (semantic.get("view_projection") or {}).get("view_id", "full_score")
    require(visual.get("view_id", "full_score") == expected_view, "PRINTED_DENSITY_VIEW")
    page_no = visual["page_no"]
    require(visual["page_id"] == f"{semantic['score_id']}_p{page_no:03d}", "PRINTED_DENSITY_PAGE")
    systems = [s for s in engraving["systems"] if s["page_number"] == page_no]
    require(systems, "PRINTED_DENSITY_SYSTEMS")
    expected_staves = {s["staff_id"] for s in display_staves(semantic)}
    auxiliary_ids = set()
    references = {}
    if semantic.get('ossia_plan') is not None or 'ossias' in visual:
        from .ossia_geometry import validate_clean
        alignment = {**visual, 'links': [{**o, 'event_ids': o['semantic_event_ids'],
            'note_ids': o['tone_ids']} for o in visual['objects']]}
        references['ossia_alternative'] = validate_clean(semantic,engraving,visual,alignment,staff)
        auxiliary_ids = {s['display_staff_id'] for w in visual.get('ossias',[]) for s in w['staves']}
    if (semantic.get('view_projection') or {}).get('cue_overlay') is not None or 'cues' in visual:
        from .cue_geometry import validate_clean
        alignment = {**visual, 'links': [{**o, 'event_ids': o['semantic_event_ids'],
            'note_ids': o['tone_ids']} for o in visual['objects']]}
        references['printed_reference'] = validate_clean(semantic,engraving,visual,alignment,staff)
    actual = {f"{visual['page_id']}.system_{i:03d}": {"system": s, "event_ids": set(), "note_ids": set(),
        "symbols": Counter(), "relations": set(), "spacing": [], "staff_ids": set(), "printed_staff_ids": set()}
        for i, s in enumerate(systems, 1)}
    events = {e["event_id"]: e for e in semantic["events"]}
    notes = {n["note_id"]: e["event_id"] for e in semantic["events"] for n in e["notes"]}
    for group in semantic.get("grace_groups", []):
        notes.update({n["note_id"]: group["anchor_event_id"] for n in group["notes"]})
    controls=ControlFragmentBindings(semantic,visual)
    def owner(row):
        identity = row.get("system_id")
        require(identity in actual and row.get("page_id") == visual["page_id"], "PRINTED_DENSITY_SYSTEM_OWNER")
        local = actual[identity]
        require(row.get("engraving_system_id") == local["system"]["system_id"], "PRINTED_DENSITY_ENGRAVING_OWNER")
        return local
    seen_visual = set()
    for obj in visual["objects"]:
        require(obj["visual_id"] not in seen_visual, "PRINTED_DENSITY_DUPLICATE_OBJECT")
        seen_visual.add(obj["visual_id"])
        local = owner(obj)
        ids, tones = obj.get("semantic_event_ids", []), obj.get("tone_ids", [])
        numbers = local["system"]["measure_numbers"]
        local_owners=all(identity in events and events[identity]["measure_index"] in numbers for identity in ids)
        require(all(identity in events for identity in ids) and all(tone in notes and notes[tone] in ids for tone in tones)
            and (local_owners or controls.owns(obj,numbers,events,notes)), "PRINTED_DENSITY_SOURCE_CARRIERS")
        key = obj["class_key"]
        local["symbols"][key] += 1
        if obj.get('owner_kind') in {'ossia_alternative','printed_reference'}:
            require(references.get(obj['owner_kind']) is not None and not ids and not tones,
                'PRINTED_DENSITY_REFERENCE_NOT_BODY_MUSIC')
            continue
        if key == "staff_line":
            require(obj.get("display_staff_id") in expected_staves
                and obj.get("geometry", {}).get("frame") == "CLEAN_PX"
                and obj["geometry"].get("kind") not in {None, "NOT_COMPUTED"}, "PRINTED_DENSITY_STAFF_INK")
            local["printed_staff_ids"].add(obj["display_staff_id"])
        rhythm_head = key in {'rhythm_slash_black', 'rhythm_slash_half', 'rhythm_slash_whole'}
        if rhythm_head:
            require('rhythm_slash' in semantic and ids and not tones
                and all(events[identity]['kind'] == 'rhythm' for identity in ids),
                'PRINTED_DENSITY_RHYTHM_INSTRUCTION')
        if rhythm_head or key.startswith(("notehead_", "rest_")) or key in {"tablature_fret", "multi_rest_bar", "multi_rest_number"}:
            require(ids and (not key.startswith("notehead_") and key != "tablature_fret" or tones), "PRINTED_DENSITY_EMPTY_CARRIER")
            local["event_ids"].update(ids)
            local["note_ids"].update(tones)
    for token in visual.get("printed_tokens", []):
        require(token.get("source_alignment") == "PASSED", "PRINTED_DENSITY_TOKEN_ALIGNMENT")
        for fragment in token["fragments"]:
            local = owner(fragment)
            require(all(identity in events and events[identity]["measure_index"] in local["system"]["measure_numbers"]
                for identity in token["source_event_ids"]), "PRINTED_DENSITY_TOKEN_EVENTS")
            local["event_ids"].update(token["source_event_ids"])
    relation_map = {r["relation_id"]: r for r in semantic["relations"]}
    declared_relations = source_relation_ids(semantic)
    actual_relations = {}
    for relation in visual["relations"]:
        identity = relation["relation_id"]
        require(identity in declared_relations and identity not in actual_relations, "PRINTED_DENSITY_RELATION_ID")
        actual_relations[identity] = relation["kind"]
        for fragment in relation["fragments"]:
            owner(fragment)["relations"].add(relation["relation_id"])
    for surface in staff["surfaces"]:
        require(surface["system_id"] in actual and surface["page_id"] == visual["page_id"], "PRINTED_DENSITY_STAFF_OWNER")
        local = actual[surface["system_id"]]
        if surface['display_staff_id'] in auxiliary_ids:
            local.setdefault('auxiliary_staff_ids',set()).add(surface['display_staff_id'])
            continue
        require(surface["display_staff_id"] not in local["staff_ids"], "PRINTED_DENSITY_DUPLICATE_STAFF")
        local["staff_ids"].add(surface["display_staff_id"])
        spacing = [pair[1] for pair in surface["local_spacing_px"]]
        require(spacing and all(type(v) in (int, float) and isfinite(v) and v > 0 for v in spacing), "PRINTED_DENSITY_STAFF_SPACE")
        local["spacing"].extend(spacing)
    rows, page_numbers = [], []
    for identity, local in actual.items():
        numbers = local["system"]["measure_numbers"]
        from score_data_generator.notation.ensemble_display import selected as ensemble_selected, system_topology
        topology=system_topology(semantic,numbers)
        expected = {key for key, event in events.items() if event["measure_index"] in numbers}
        expected_notes = {note for note, event in notes.items() if event in expected}
        require(local["event_ids"] == expected-set(topology['omitted_event_ids']) and local["note_ids"] == expected_notes, "PRINTED_DENSITY_MISSING_MUSIC")
        require(local["spacing"], "PRINTED_DENSITY_MISSING_STAFF")
        require(local["staff_ids"] == local["printed_staff_ids"] == (set(topology['staff_ids']) if ensemble_selected(semantic) else expected_staves),
            "PRINTED_DENSITY_DISPLAY_STAFF_MEMBERSHIP")
        expected_tuplets = {key for key, relation in relation_map.items() if relation["kind"] == "tuplet"
            and set(relation["event_ids"]) <= expected}
        require(expected_tuplets <= local["relations"], "PRINTED_DENSITY_MISSING_TUPLET_INK")
        measured = measure_source_density(semantic, measure_numbers=numbers)
        page_numbers.extend(numbers)
        rows.append({"system_id": identity, "engraving_system_id": local["system"]["system_id"],
            "source_measure_numbers": numbers, "source_measure_count": len(numbers),
            "display_staff_count": len(local["staff_ids"]), "minimum_staff_space_px": min(local["spacing"]),
            "actual_event_count": len(expected), "actual_note_leaf_count": len(expected_notes),
            "actual_symbol_class_counts": dict(sorted(local["symbols"].items())),
            "actual_relation_kind_counts": dict(sorted(Counter(actual_relations[key] for key in local["relations"]).items())),
            "max_simultaneously_active_voices": measured["max_simultaneously_active_voices"],
            "complete_tuplet_ratio_counts": measured["complete_tuplet_ratio_counts"],
            "voices": [{key: voice[key] for key in ("voice_id", "role", "pitched_onsets", "event_attacks",
                "onsets_per_quarter", "attacks_per_quarter", "active_duration", "fast_duration", "longest_fast_run")}
                for voice in measured["voices"]]})
        if references:
            rows[-1]['auxiliary_display_staff_ids'] = sorted(local.get('auxiliary_staff_ids',()))
            rows[-1]['performed_body_count_excludes_reference_and_alternative_ink'] = True
        if ensemble_selected(semantic):
            rows[-1]['unprinted_empty_staff_rest_event_ids']=topology['omitted_event_ids']
            rows[-1]['event_count_includes_unprinted_source_rests']=True
    require(len(page_numbers) == len(set(page_numbers)), "PRINTED_DENSITY_DUPLICATE_MEASURE")
    from .phrase_texture import observe
    phrases=observe(semantic)
    return {"schema_version": "omr_printed_music_density_v1", "status": "PASSED",
        **({'phrase_music':phrases} if phrases is not None else {}),
        "page_id": visual["page_id"], "page_no": page_no, "view_id": expected_view,
        "raster_size": visual["raster_size"], "source_requirement": validate_polyphony_density(semantic),
        "page_window": measure_source_density(semantic, measure_numbers=sorted(page_numbers)),
        "actual_system_count": len(rows), "systems": rows,
        "scope": "actual_source_bound_printed_carriers_and_systems; source_requirement_and_page_windows_are_distinct; not_glyph_ink_density"}


def load_printed_density(dataset, row, render, semantic, json, *, _inputs=None):
    owned = None
    if _inputs is not None:
        from .clean_observation_inputs import CleanObservationInputs
        require(type(_inputs) is CleanObservationInputs, "CLEAN_OBSERVATION_INPUT_OWNER")
        owned = _inputs.values()
        semantic = owned["semantic"]
    if not requested(semantic):
        require("music_density" not in render, "UNREQUESTED_PRINTED_DENSITY")
        return None
    require("engraving" in render and "music_density" in render, "PRINTED_DENSITY_REQUIRED")
    recorded = render["music_density"][row["page_no"] - 1]
    if owned is None:
        clean = dataset.by_id[row["clean_parent_id"]]
        engraving = json(render["engraving"])
        visual, staff = json(clean["roles"]["visual"]), json(clean["roles"]["staff_truth"])
    else:
        engraving, visual, staff = (owned[k] for k in ("engraving", "visual", "staff"))
    from .page_policy import validate_document_engraving
    def verify():
        validate_document_engraving(engraving, semantic, render)
        actual = measure_printed_density(semantic, engraving, visual, staff)
        require(canonical_digest(actual) == canonical_digest(recorded), "PRINTED_DENSITY_ACTUAL_MISMATCH")
        return actual
    session = getattr(dataset, "session", None)
    if session is None:
        actual = verify()
    else:
        from .validation_session import clean_observation_binding
        key = clean_observation_binding(dataset, row, render, semantic, engraving, visual, staff, recorded, inputs=_inputs)
        actual = session.validated_json(("printed_density", key), verify)
    return {"measurement_frame": "CLEAN_PX", "clean_parent_id": row["clean_parent_id"], "actual": actual}
