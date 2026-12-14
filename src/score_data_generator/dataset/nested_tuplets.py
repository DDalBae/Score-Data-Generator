"""Independent depth-two ownership/time validation from public score payloads.

No producer cell builder, native renderer or previously stored PASS is used.
"""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio

FIELDS = {"relation_id", "kind", "event_ids", "note_ids", "staff_id", "voice_id",
          "value", "ratio", "beam_levels", "breaks", "parent_tuplet_id"}


def nested_policy(policy):
    if "nested_tuplet" not in policy:
        return None
    value = policy["nested_tuplet"]
    require(type(value) is dict and set(value) == {"policy_id", "outer_ratio",
        "inner_ratio", "inner_slot", "pattern"} and value["policy_id"] ==
        "nested-tuplet-cells-depth2-v1" and "mixed_tuplet" not in policy, "NESTED_POLICY")
    for name in ("outer_ratio", "inner_ratio"):
        ratio = value[name]
        require(type(ratio) is list and len(ratio) == 2 and all(type(n) is int for n in ratio)
            and ratio in ([3, 2], [5, 4]), "NESTED_RATIO")
    require(type(value["inner_slot"]) is int and 0 <= value["inner_slot"] < value["outer_ratio"][0]
        and value["pattern"] in {"notes", "inner_last_rest"}, "NESTED_SLOT_PATTERN")
    display = policy.get("tuplet_presentation")
    require(type(display) is dict and display.get("bracket") == "visible"
        and display.get("beam_subdivision") == 0, "NESTED_PRESENTATION")
    target = "rhythm:tuplet_" + "_".join(map(str, value["outer_ratio"]))
    require(policy.get("rhythm_targets") == [target] and policy.get("pickup_duration") is None
        and policy.get("key_changes") == [] and policy.get("midbar_clef") is False,
        "NESTED_GRAMMAR_CONJUNCTION")
    return value


def validate_nested_tuplets_source(semantic):
    from score_data_generator.notation.metric_rhythm import selected
    if selected(semantic):
        from .metric_rhythm import validate_windows
        return validate_windows(semantic)
    policy = nested_policy((semantic.get("grammar_plan") or {}).get("policy", {}))
    tagged = [r for r in semantic.get("relations", ()) if "parent_tuplet_id" in r]
    require(policy is not None or not tagged, "NESTED_POLICY_REQUIRED")
    if policy is None:
        return {}
    require(semantic.get("family") == "lead_sheet" and len(semantic["parts"]) == 1
        and len(semantic["staves"]) == len(semantic["voices"]) == 1,
        "NESTED_SINGLE_VOICE_SCOPE")
    require(all((s["meter_count"], s["meter_unit"]) == (4, 4)
        for s in semantic["state_timeline"]), "NESTED_METER_SCOPE")
    require(0 < len(tagged) <= 256 and all(type(r) is dict and set(r) == FIELDS
        and r["kind"] == "tuplet" and type(r["relation_id"]) is str and r["relation_id"]
        and (r["parent_tuplet_id"] is None or type(r["parent_tuplet_id"]) is str)
        and r["value"] is None and not r["note_ids"] and not r["beam_levels"] and not r["breaks"]
        for r in tagged), "NESTED_RELATION_FIELDS")
    groups = {r["relation_id"]: r for r in tagged}
    require(len(groups) == len(tagged) and all(r["relation_id"] in groups
        for r in semantic["relations"] if r["kind"] == "tuplet"), "NESTED_GROUP_IDENTITY")
    roots = [r for r in tagged if r["parent_tuplet_id"] is None]
    require(len(roots) * 2 == len(tagged), "NESTED_DEPTH_OR_CHILD_COUNT")
    events = {e["event_id"]: e for e in semantic["events"]}
    measures = {m["number"]: m for m in semantic["measures"]}
    seen, used = {}, set()
    outer, inner = policy["outer_ratio"], policy["inner_ratio"]
    product = [outer[0] * inner[0], outer[1] * inner[1]]
    outer_base, inner_base = 4 * outer[1], 4 * outer[1] * inner[1]
    slot, count = policy["inner_slot"], inner[0]
    for root in roots:
        children = [r for r in tagged if r["parent_tuplet_id"] == root["relation_id"]]
        require(len(children) == 1, "NESTED_ONE_CHILD")
        child = children[0]
        require(root["ratio"] == outer and child["ratio"] == inner
            and child["relation_id"] != root["relation_id"], "NESTED_DECLARED_RATIO")
        identities = root["event_ids"]
        require(type(identities) is list and len(identities) == outer[0] - 1 + count
            and len(set(identities)) == len(identities) and all(i in events for i in identities)
            and child["event_ids"] == identities[slot:slot + count], "NESTED_ORDERED_MEMBERS")
        rows = [events[i] for i in identities]
        owner = (rows[0]["voice_id"], rows[0]["semantic_staff_id"])
        require(all((r["voice_id"], r["staff_id"]) == owner for r in (root, child))
            and all((e["voice_id"], e["semantic_staff_id"]) == owner
                and e["display_staff_id"] == owner[1]
                and e["measure_index"] == rows[0]["measure_index"] for e in rows), "NESTED_OWNER")
        cursor = start = _ratio(rows[0]["onset"])
        for index, event in enumerate(rows):
            inside = slot <= index < slot + count
            notation = {"base": inner_base if inside else outer_base, "dots": 0,
                        "tuplet_ratio": product if inside else outer}
            ratio = notation["tuplet_ratio"]
            duration = Fraction(ratio[1], notation["base"] * ratio[0])
            identity = child["relation_id"] if inside else root["relation_id"]
            rest = policy["pattern"] == "inner_last_rest" and index == slot + count - 1
            require(event["event_id"] not in seen, "NESTED_OVERLAPPING_ROOTS")
            require(type(event["notated_duration"].get("base")) is int
                and type(event["notated_duration"].get("dots")) is int
                and type(event["measure_index"]) is int
                and event["notated_duration"] == notation and _ratio(event["duration"]) == duration
                and _ratio(event["onset"]) == cursor and event["tuplet_group_id"] == identity
                and event["beam_group_id"] is None and event.get("sound_kind") == "pitched",
                "NESTED_LEAF_TIME_MEMBERSHIP")
            require((event["kind"] == "rest" and not event["notes"]) if rest else
                (event["kind"] == "note" and len(event["notes"]) == 1), "NESTED_LEAF_KIND")
            seen[event["event_id"]] = identity
            cursor += duration
        require(cursor - start == Fraction(1, 4) and 0 <= start and rows[0]["measure_index"] in measures
            and cursor <= _ratio(measures[rows[0]["measure_index"]]["duration"]), "NESTED_EXACT_SPAN")
        used.update((root["relation_id"], child["relation_id"]))
    require(used == set(groups), "NESTED_ORPHAN_CYCLE_OR_DEPTH")
    require(all(e["event_id"] in seen for e in events.values() if e["tuplet_group_id"] in groups),
            "NESTED_UNDECLARED_MEMBER")
    require(all(e["event_id"] in seen for e in events.values()
        if e["notated_duration"].get("tuplet_ratio") == product), "NESTED_ORPHAN_PRODUCT_RATIO")
    return seen


def validate_nested_tuplet_links(semantic, visual, alignment):
    from score_data_generator.notation.rational_tuplets import selected as rational_selected
    rational = rational_selected(semantic)
    groups = {r["relation_id"]: r for r in semantic.get("relations", ()) if "parent_tuplet_id" in r}
    if not groups:
        require(not any("parent_tuplet_id" in r for r in visual.get("relations", ())), "NESTED_UNDECLARED_VISUAL")
        return
    expected = {identity for identity, r in groups.items()
                if set(r["event_ids"]) & set(alignment["event_ids"])}
    rows = {r["relation_id"]: r for r in visual["relations"] if r["relation_id"] in groups}
    aligned = {r["relation_id"]: r for r in alignment["relations"] if r["relation_id"] in groups}
    require(set(rows) == set(aligned) == expected, "NESTED_ACTUAL_PAGE_MEMBERSHIP")
    by_shape = {o["source_shape_number"]: o for o in visual["objects"] if "source_shape_number" in o}
    claimed = set()
    for identity, row in rows.items():
        declaration = groups[identity]; other = aligned[identity]
        parent = declaration["parent_tuplet_id"]
        require("parent_tuplet_id" in row and "parent_tuplet_id" in other
            and row["parent_tuplet_id"] == other["parent_tuplet_id"] == parent
            and row["event_ids"] == other["event_ids"] == declaration["event_ids"]
            and row["ratio"] == other["ratio"] == declaration["ratio"], "NESTED_ACTUAL_SOURCE_BINDING")
        require(parent is None or parent in rows, "NESTED_ACTUAL_PARENT_PAGE")
        if 'logical_leaves' in declaration:
            from .rational_boundaries import validate_fragments
            shapes=validate_fragments(semantic,declaration,row,other,alignment,by_shape,groups)
            require(not claimed.intersection(shapes),'GLOBAL_TUPLET_EXCLUSIVE_FRAGMENT_INK')
            claimed.update(shapes)
            continue
        require(len(row["fragments"]) == 1, "NESTED_ONE_BAR_FRAGMENT")
        measure = row["fragments"][0].get("tuplet_presentation", {})
        require("native_parent_tuplet_id" in measure and measure["native_parent_tuplet_id"] == parent,
                "NESTED_ACTUAL_NATIVE_PARENT")
        shapes = measure["digit_shape_numbers"] + measure["bracket_shape_numbers"]
        require(shapes and len(set(shapes)) == len(shapes) and not claimed.intersection(shapes),
                "NESTED_EXCLUSIVE_RELATION_INK")
        chain = [identity] + ([parent] if parent is not None else [])
        if rational and parent is not None:
            ancestor = groups[parent]['parent_tuplet_id']
            while ancestor is not None:
                require(ancestor not in chain and len(chain) < 4, 'RATIONAL_INK_PARENT_CYCLE_OR_DEPTH')
                chain.append(ancestor)
                ancestor = groups[ancestor]['parent_tuplet_id']
        require(all(n in by_shape and [r for r in by_shape[n]["relation_ids"] if r in groups] == chain
            for n in shapes), "NESTED_CLOSEST_INK_OWNER")
        claimed.update(shapes)
