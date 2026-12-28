"""Portable identity/endpoint joins over stored graphs, not generation validation."""
from score_data_generator.contracts.score_schema import score_profile
from .contract import canonical_digest, require


def _ids(rows, key, code):
    values = [item[key] for item in rows]
    require(all(isinstance(value, str) and value for value in values) and len(values) == len(set(values)), code)
    return set(values)


def source_relation_ids(semantic):
    """The common relation/notation/time/navigation ownership namespace."""
    ids = _ids(semantic["relations"], "relation_id", "DUPLICATE_SEMANTIC_RELATION")
    for key, identity in (("notation_controls", "control_id"), ("grace_groups", "group_id"), ("time_controls", "control_id")):
        more = _ids(semantic.get(key, []), identity, "DUPLICATE_SEMANTIC_RELATION")
        require(not ids.intersection(more), "DUPLICATE_SEMANTIC_RELATION")
        ids.update(more)
    navigation = semantic.get("navigation", {})
    for key, identity in (("repeats", "repeat_id"), ("endings", "ending_id"), ("marks", "mark_id")):
        more = _ids(navigation.get(key, []), identity, "DUPLICATE_SEMANTIC_RELATION")
        require(not ids.intersection(more), "DUPLICATE_SEMANTIC_RELATION")
        ids.update(more)
    ids.update(repeat["repeat_id"] + "_count" for repeat in navigation.get("repeats", []) if repeat.get("times",0) > 2)
    if semantic.get("pedal_timeline") is not None:
        more=_ids(semantic["pedal_timeline"]["actions"],"control_id","DUPLICATE_SEMANTIC_RELATION")
        require(not ids.intersection(more),"DUPLICATE_SEMANTIC_RELATION")
        ids.update(more)
    if 'piano_hand_plan' in semantic:
        from .piano_hand import validate_source
        plan = validate_source(semantic)
        more = _ids(plan['groups'], 'group_id', 'DUPLICATE_SEMANTIC_RELATION')
        require(not ids.intersection(more), 'DUPLICATE_SEMANTIC_RELATION')
        ids.update(more)
    if 'fingering_plan' in semantic:
        from .fingering import validate_source
        plan = validate_source(semantic)
        more = _ids(plan['groups'], 'group_id', 'DUPLICATE_SEMANTIC_RELATION')
        require(not ids.intersection(more), 'DUPLICATE_SEMANTIC_RELATION')
        ids.update(more)
    from .part_cue_overlay import reference_ids
    more = reference_ids(semantic)
    require(len(more) == len(set(more)) and not ids.intersection(more), 'CUE_REFERENCE_RELATION_IDENTITIES')
    ids.update(more)
    return ids


def semantic_links(semantic):
    """Reusable source-only joins; results contain only immutable identifiers."""
    events = _ids(semantic["events"], "event_id", "DUPLICATE_SEMANTIC_EVENT")
    note_rows = [note for event in semantic["events"] for note in event["notes"]]
    note_rows.extend(note for group in semantic.get("grace_groups", []) for note in group["notes"])
    notes = _ids(note_rows, "note_id", "DUPLICATE_SEMANTIC_NOTE")
    # Sound type is preserved, never inferred from a backend playback locator.
    for note in note_rows:
        if note.get("sound_kind") == "unpitched":
            require("written_pitch" not in note and "sounding_midi" not in note, "UNPITCHED_FAKE_PITCH")
    ids = source_relation_ids(semantic)
    for relation in (*semantic["relations"], *semantic.get("notation_controls", [])):
        require(set(relation.get("event_ids", [])) <= events and set(relation.get("note_ids", [])) <= notes, "UNRESOLVED_SEMANTIC_RELATION")
    return frozenset(events), frozenset(notes), frozenset(ids)


def document_links(document, events, ids, page_order):
    """Source document continuity independent of any child geometry or arrays."""
    _ids(document.get("chains", []), "relation_id", "DUPLICATE_DOCUMENT_CHAIN")
    page_ordinals = {}
    for ordinal, page_id in enumerate(page_order):
        page_ordinals.setdefault(page_id, ordinal)
    for chain in document.get("chains", []):
        require(chain["relation_id"] in ids, "UNRESOLVED_CONTINUATION_RELATION")
        for key in ("start_event_id", "end_event_id", "semantic_start_event_id", "semantic_end_event_id"):
            if chain.get(key) is not None:
                require(chain[key] in events, "UNRESOLVED_CONTINUATION_ENDPOINT")
        ordinals = []
        for fragment in chain["fragments"]:
            require(fragment["page_id"] in page_ordinals, "CONTINUATION_PAGE")
            ordinals.append(page_ordinals[fragment["page_id"]])
        require(ordinals == sorted(ordinals), "CONTINUATION_PAGE_ORDER")
        _ids(chain["fragments"], "fragment_id", "DUPLICATE_CONTINUATION_FRAGMENT")
    return True


def validate_graph_links(semantic, visual, alignment, document, row, page_order, *,
                         _session=None, _content_keys=None, _engraving=None, _staff=None):
    parent_id = row["parent_id"]
    require(semantic["score_id"] == parent_id and semantic["split"] == row["split"], "SEMANTIC_LINEAGE")
    require(visual["score_id"] == parent_id and alignment["score_id"] == parent_id and document["score_id"] == parent_id, "GRAPH_PARENT")
    require(visual["page_id"] == row["page_id"] and alignment["page_id"] == row["page_id"], "GRAPH_PAGE")
    if _session is None or _content_keys is None:
        events, notes, ids = semantic_links(semantic)
    else:
        # Verified file identities do not prove that a custom JSON consumer has
        # returned those same current values. Bind the actual mutable graph too.
        semantic_digest = canonical_digest(semantic)
        events, notes, ids = _session.invariant(("semantic", _content_keys[0], semantic_digest),
            lambda: semantic_links(semantic))
    require(len(alignment["event_ids"]) == len(set(alignment["event_ids"])) and set(alignment["event_ids"]) <= events, "UNRESOLVED_ALIGNMENT_EVENT")
    objects, links = visual["objects"], alignment["links"]
    from .sustain_carriers import validate_links as validate_sustain_links
    validate_sustain_links(semantic, _engraving, visual, alignment)
    visual_ids = _ids(objects, "visual_id", "DUPLICATE_VISUAL_ID")
    require(_ids(links, "visual_id", "DUPLICATE_ALIGNMENT_ID") == visual_ids, "VISUAL_ALIGNMENT_MEMBERSHIP")
    by_visual = {obj["visual_id"]: obj for obj in objects}
    for link in links:
        obj = by_visual[link["visual_id"]]
        require(obj["page_id"] == link["page_id"] == row["page_id"], "OBJECT_PAGE")
        for obj_key, link_key, declared in (("semantic_event_ids", "event_ids", events), ("tone_ids", "note_ids", notes), ("relation_ids", "relation_ids", ids)):
            require(obj[obj_key] == link[link_key] and set(obj[obj_key]) <= declared, "OBJECT_ALIGNMENT_ENDPOINT")
    visual_relations = visual["relations"]
    relation_ids = _ids(visual_relations, "relation_id", "DUPLICATE_VISUAL_RELATION")
    require(relation_ids <= ids and _ids(alignment["relations"], "relation_id", "DUPLICATE_ALIGNMENT_RELATION") == relation_ids,
            "VISUAL_RELATION_MEMBERSHIP")
    aligned = {relation["relation_id"]: relation for relation in alignment["relations"]}
    fragments = []
    for relation in visual_relations:
        other = aligned[relation["relation_id"]]
        require(set(relation.get("event_ids", [])) <= events and set(relation.get("note_ids", [])) <= notes, "UNRESOLVED_VISUAL_RELATION")
        for key in ("kind", "event_ids", "note_ids", "start_event_id", "end_event_id", "target_id"):
            require(relation.get(key) == other.get(key), "RELATION_ALIGNMENT_ENDPOINT")
        for key in ("start_event_id", "end_event_id"):
            require(relation.get(key) is None or relation[key] in events, "UNRESOLVED_VISUAL_RELATION")
        if relation.get("target_id") is not None:
            require(relation["target_id"] in ids, "UNRESOLVED_NAVIGATION_TARGET")
        require([f["fragment_id"] for f in relation["fragments"]] == [f["fragment_id"] for f in other["fragments"]], "RELATION_FRAGMENT_MEMBERSHIP")
        for fragment in relation["fragments"]:
            require(fragment["page_id"] == row["page_id"], "RELATION_FRAGMENT_PAGE")
        fragments.extend(relation["fragments"])
    _ids(fragments, "fragment_id", "DUPLICATE_VISUAL_FRAGMENT")
    from .notation_graph import validate_notation_links
    validate_notation_links(semantic, visual, alignment, engraving=_engraving)
    from .rational_boundaries import validate_beam_links
    validate_beam_links(semantic,visual,alignment)
    from .piano_hand import validate_links as validate_hand_links, validate_document as validate_hand_document
    validate_hand_links(semantic, visual, alignment, engraving=_engraving)
    validate_hand_document(semantic, _engraving, document, visual, alignment)
    from .fingering_geometry import validate_links as validate_finger_links, validate_document as validate_finger_document
    validate_finger_links(semantic, _engraving, visual, alignment)
    validate_finger_document(semantic, _engraving, document, visual, alignment)
    if score_profile(semantic) != "musical":
        from .measure_repeat_ink import validate_repeat_links
        validate_repeat_links(semantic, visual, alignment, engraving=_engraving)
    from .document_context import validate_document_context
    validate_document_context(semantic, _engraving, document, visual, alignment, staff=_staff)
    from .expression_plan_graph import validate_expression_document
    validate_expression_document(semantic, visual, alignment, document, _engraving)
    if semantic.get("kit_map_id") == "omr-bounded-drum-kit-tom-v2":
        from .percussion_graph import validate_beam_marks, validate_metered_percussion
        validate_beam_marks(visual)
        validate_metered_percussion(semantic, visual, alignment)
        if semantic.get('percussion_groove') is not None:
            from .percussion_groove import validate_source,validate_time_links
            validate_source(semantic)
            validate_time_links(semantic, visual, alignment, page_policy=(_engraving or {}).get('page_layout'))
    if _session is None or _content_keys is None:
        document_links(document, events, ids, page_order)
    else:
        _session.invariant(("document", *_content_keys, semantic_digest, canonical_digest(document), tuple(page_order)),
            lambda: document_links(document, events, ids, page_order))
    if score_profile(semantic) in {"grouped", "musical"}:
        from .grouped_graph import validate_grouped_links
        validate_grouped_links(semantic, visual, alignment, engraving=_engraving)
    if score_profile(semantic) == "musical":
        from .views_graph import validate_view_links
        from .musical_graph import validate_musical_links
        validate_view_links(semantic, visual, alignment)
        validate_musical_links(semantic, visual, alignment, engraving=_engraving)
