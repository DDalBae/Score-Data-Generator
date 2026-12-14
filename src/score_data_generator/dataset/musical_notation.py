"""Independent portable source checks for explicit musical notation policy."""
from collections import defaultdict
from fractions import Fraction

from .contract import require
from .grouped_graph import _ratio, _paired_rows, _fragments

JOINTS = ("cross_staff_paired_tremolo_other_voice_slur", "cross_staff_beam_paired_tremolo_other_voice_slur")
TARGETS = {"ottava:up", "ottava:down", "pedal:span", "relation:tie", "relation:slur",
    "cross_staff:beam", "tremolo_pair:measured", "glissando:straight", "arpeggio:down",
    *(f"fingering:{n}" for n in range(1, 6))}


def _wire(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def validate_notation_source(semantic):
    from .ossia import validate_source as validate_ossia
    validate_ossia(semantic)
    from score_data_generator.notation.score_display import compact
    if compact(semantic):
        # The four original voices own the music. The verified inverse checks
        # every event and control against its actual two-staff display binding.
        from .compact_satb import validate_compact_source
        semantic = validate_compact_source(semantic)
    from .piano_display import music_source
    semantic = music_source(semantic)
    if 'fingering_plan' in semantic:
        from .fingering import validate_source
        from score_data_generator.notation.fingering_plan import origin_source
        validate_source(semantic)
        semantic = origin_source(semantic)
    from score_data_generator.notation.composable_expressions import check_source
    check_source(semantic)
    declaration = semantic.get("musical_notation")
    if declaration is None:
        return {"features": {}, "joints": {key: [] for key in JOINTS}}
    if 'occurrence_plan' in declaration:
        from score_data_generator.notation.occurrences import validate_source
        controls = validate_source(semantic)
        from score_data_generator.notation.attachment_plan import selected, validate_source as validate_combined
        combined = validate_combined(semantic) if selected(declaration) else None
        if combined is not None:
            controls = combined['controls']
        features = defaultdict(list)
        for control in controls:
            features[control['kind'] + ':' + control['value']].append(control['control_id'])
        from score_data_generator.notation.occurrence_grace import validate_source as validate_grace
        for group in (combined['graces'] if combined is not None else validate_grace(semantic, declaration['occurrence_plan'])):
            features['grace:' + group['placement']].append(group['group_id'])
        if combined is not None:
            for slur in combined['slurs']:
                features['relation:slur'].append(slur['relation_id'])
        from .spans_graph import validate_requested_spans
        validate_requested_spans(semantic)
        for control in semantic.get('notation_controls', ()):
            if control.get('span') and control['control_id'] not in features[control['kind'] + ':' + control['value']]:
                features[control['kind'] + ':' + control['value']].append(control['control_id'])
        return {'features': dict(features), 'joints': {key: [] for key in JOINTS}}
    common = type(declaration) is dict and declaration.get("policy_id") == "common-pitched-notation-v1"
    planned = common and "expression_plan" in declaration
    combination = common and "combination_policy" in declaration
    require(type(declaration) is dict and set(declaration) == (({"targets", "joints", "policy_id", "spans", "fingering", "attachments"}
        | ({"expression_plan"} if planned else set()) | ({"combination_policy"} if combination else set())
        | ({"grace_selection"} if "grace_selection" in declaration else set())
        | ({'symbol_plan'} if 'symbol_plan' in declaration else set()))
        if common else {"targets", "joints", "policy_id"})
        and declaration["policy_id"] in {"musical-notation-v1", "common-pitched-notation-v1"}, "MUSICAL_NOTATION_POLICY")
    if planned:
        from score_data_generator.notation.expression_plan import normalize_plan
        from score_data_generator.notation.planned_ottava import expression_targets
        from score_data_generator.notation.sectional_form import selected_v2
        from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
        require((semantic.get("composition") or {}).get("policy_id") == "composable-music-v1"
            and normalize_plan(declaration["expression_plan"], expression_targets(declaration),
                measure_count=len(semantic['measures']) if selected_v2(semantic) or beat_v2(semantic.get('beat_repeats', {}).get('policy')) else 8) == declaration["expression_plan"],
            "MUSICAL_EXPRESSION_PLAN_DECLARATION")
    allowed_targets = TARGETS
    if common:
        from score_data_generator.notation.registry import control_vocabulary
        allowed_targets = TARGETS | {s.feature_key for s in control_vocabulary(
            include_percussion=True, include_piano_marks=True, include_opt_in=True) if s.common_request}
        if planned:
            allowed_targets |= {"hairpin:cres", "hairpin:dim"}
            from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT, RESOURCE_POINTS
            if declaration['expression_plan'].get('policy_id') == RESOURCE_CONTEXT:
                allowed_targets |= RESOURCE_POINTS
        from .notation_policy import validate_common_declaration
        validate_common_declaration(declaration)
    for key, allowed in (("targets", allowed_targets), ("joints", set(JOINTS))):
        rows = declaration[key]
        require(type(rows) is list and all(type(v) is str for v in rows)
            and rows == sorted(set(rows)) and set(rows) <= allowed, "MUSICAL_NOTATION_DECLARATION")
    require(combination or not {"ottava:up", "ottava:down"} <= set(declaration["targets"]), "MUSICAL_NOTATION_OTTAVA_CONFLICT")
    if combination:
        from .span_context import validate_source
        validate_source(semantic)
    implied = {"tremolo_pair:measured", "relation:slur"} if declaration["joints"] else set()
    if JOINTS[1] in declaration["joints"]:
        implied.add("cross_staff:beam")
    require(implied <= set(declaration["targets"]), "MUSICAL_NOTATION_JOINT_TARGETS")
    parts = {p["part_id"]: p for p in semantic["parts"]}
    staves = {s["staff_id"]: s for s in semantic["staves"]}
    piano = {p["part_id"] for p in parts.values() if p["instrument_id"] == "piano"}
    if not piano and not common:
        require(not declaration["targets"] or semantic.get("view_projection") is not None,
            "MUSICAL_NOTATION_REQUIRES_PIANO")
        return {"features": {}, "joints": {key: [] for key in JOINTS}}
    events = {e["event_id"]: e for e in semantic["events"]}
    notes = {n["note_id"]: (e, n) for e in events.values() for n in e["notes"]}
    offsets, cursor = {}, Fraction(0)
    for measure in semantic["measures"]:
        offsets[measure["number"]] = cursor
        cursor += _ratio(measure["duration"])
    intervals = {i: (offsets[e["measure_index"]] + _ratio(e["onset"]),
        offsets[e["measure_index"]] + _ratio(e["onset"]) + _ratio(e["duration"])) for i, e in events.items()}
    def owner(event):
        return staves[event["semantic_staff_id"]]["part_id"]
    def pitched(event):
        return bool(event["notes"]) and all("written_pitch" in n for n in event["notes"])
    def span(ids):
        return min(intervals[i][0] for i in ids), max(intervals[i][1] for i in ids)
    def overlap(*ranges):
        low, high = max(r[0] for r in ranges), min(r[1] for r in ranges)
        return [_wire(low), _wire(high)] if low < high else None
    features = defaultdict(list)
    from score_data_generator.notation.context_symbols import validate_source as validate_symbols
    for group in validate_symbols(semantic)['graces']:
        features['grace:'+group['placement']].append(group['group_id'])
    relations = semantic["relations"]
    for relation in relations:
        members = [events[i] for i in relation["event_ids"]]
        if not members or (not common and owner(members[0]) not in piano) or common and not all(pitched(e) for e in members):
            continue
        identity, kind = relation["relation_id"], relation["kind"]
        features["relation:" + kind].append(identity)
        if kind == "ottava":
            require(relation["value"] in {"1", "-1"} and not relation["note_ids"] and relation["voice_id"] is None
                and all(e["display_staff_id"] == relation["staff_id"] for e in members), "MUSICAL_OTTAVA_SOURCE_OWNER")
            features["ottava:" + ("up" if relation["value"] == "1" else "down")].append(identity)
        if kind == "tie":
            require(len(members) == len(relation["note_ids"]) == 2, "MUSICAL_TIE_CARDINALITY")
            (a, x), (b, y) = (notes[i] for i in relation["note_ids"])
            require([a, b] == members and a["voice_id"] == b["voice_id"] == relation["voice_id"]
                and relation["staff_id"] == a["semantic_staff_id"] and x["written_pitch"] == y["written_pitch"]
                and x["sounding_midi"] == y["sounding_midi"] and intervals[a["event_id"]][1] == intervals[b["event_id"]][0],
                "MUSICAL_TIE_PITCH_TIME_OWNER")
        if kind == "beam" and any(e["display_staff_id"] != e["semantic_staff_id"] for e in members):
            require(len(members) >= 2 and relation["value"] == "mixed" and len({e["display_staff_id"] for e in members}) >= 2
                and all(e["voice_id"] == relation["voice_id"] and e["semantic_staff_id"] == relation["staff_id"]
                    and e["beam_group_id"] == identity and e["notes"] for e in members)
                and all(intervals[a["event_id"]][1] == intervals[b["event_id"]][0] for a, b in zip(members, members[1:])),
                "MUSICAL_CROSS_STAFF_BEAM_SOURCE")
            features["cross_staff:beam"].append(identity)
    ottavas = [r for r in relations if r["kind"] == "ottava"]
    for event in events.values():
        if not event["notes"] or common and not pitched(event):
            continue
        position = (event["measure_index"], _ratio(event["onset"]))
        states = [s for s in semantic["state_timeline"] if s["staff_id"] == event["semantic_staff_id"]
            and (s["measure_index"], _ratio(s["onset"])) <= position]
        require(bool(states), "MUSICAL_NOTATION_ACTIVE_STATE")
        state = max(states, key=lambda s: (s["measure_index"], _ratio(s["onset"])))
        shift = sum(int(r["value"]) for r in ottavas if r["staff_id"] == event["display_staff_id"]
            and intervals[r["event_ids"][0]][0] <= intervals[event["event_id"]][0] <= intervals[r["event_ids"][-1]][0])
        for note in event["notes"]:
            pitch = note["written_pitch"]
            midi = (pitch["octave"] + 1) * 12 + dict(zip("cdefgab", (0, 2, 4, 5, 7, 9, 11)))[pitch["step"]] + pitch["alter"]
            from score_data_generator.notation.harmonics import mapping_offset
            require(note["sounding_midi"] == midi + state["transposition_semitones"] + 12 * shift + mapping_offset(semantic,note["note_id"]),
                "MUSICAL_NOTATION_SOUNDING_PITCH")
    controls = semantic.get("notation_controls", ())
    for control in controls:
        members = [events[i] for i in control["event_ids"]]
        if not members or not common and owner(members[0]) not in piano:
            continue
        if common:
            from score_data_generator.notation.registry import control_spec
            spec = control_spec(control["kind"], control["value"])
            require(all(pitched(e) for e in members) and len({owner(e) for e in members}) == 1,
                "COMMON_NOTATION_PITCHED_SOURCE_OWNER")
            require(spec.request_scope != "piano_grand_staff" or owner(members[0]) in piano,
                "COMMON_NOTATION_PIANO_CAPABILITY")
        require(all(e["voice_id"] == control["voice_id"] for e in members)
            and control["staff_id"] == members[0]["display_staff_id"], "MUSICAL_CONTROL_SOURCE_OWNER")
        features[control["kind"] + ":" + control["value"]].append(control["control_id"])
        if control["kind"] == "tremolo_pair":
            require(len(members) == 2 and all(e["notes"] and not e["beam_group_id"] and not e["tuplet_group_id"] for e in members),
                "MUSICAL_TREMOLO_LEGAL_GROUP")
            a, b = members
            require(a["measure_index"] == b["measure_index"] and intervals[a["event_id"]][1] == intervals[b["event_id"]][0]
                and _ratio(a["duration"]) == _ratio(b["duration"]) and a["notated_duration"] == b["notated_duration"]
                and a["notated_duration"]["base"] >= 2 and control["strokes"] in {1, 2, 3}
                and control["display_policy"] == "paired_tremolo_each_note_shows_combined_duration", "MUSICAL_TREMOLO_TIME")
    joints = {key: [] for key in JOINTS}
    slurs = [r for r in relations if r["kind"] == "slur"]
    beams = [r for r in relations if r["relation_id"] in features["cross_staff:beam"]]
    for control in controls:
        if control["kind"] != "tremolo_pair":
            continue
        members = [events[i] for i in control["event_ids"]]
        for slur in slurs:
            if any(events[i]["voice_id"] == control["voice_id"] or owner(events[i]) != owner(members[0]) for i in slur["event_ids"]):
                continue
            for event in members:
                interval = overlap(intervals[event["event_id"]], span(slur["event_ids"]))
                if event["display_staff_id"] != event["semantic_staff_id"] and interval:
                    joints[JOINTS[0]].append({"tremolo_control_id": control["control_id"], "cross_staff_event_id": event["event_id"],
                        "slur_relation_id": slur["relation_id"], "overlap_whole_note_interval": interval})
            for beam in beams:
                interval = overlap(span(beam["event_ids"]), span(control["event_ids"]), span(slur["event_ids"]))
                if owner(events[beam["event_ids"][0]]) == owner(members[0]) and interval:
                    joints[JOINTS[1]].append({"beam_relation_id": beam["relation_id"], "tremolo_control_id": control["control_id"],
                        "slur_relation_id": slur["relation_id"], "overlap_whole_note_interval": interval})
    # A part view carries the full immutable source declaration while projecting
    # only controls whose actual event/leaf owners belong to that part.
    if not common or semantic.get("view_projection") is None:
        covered = {key for key, ids in features.items() if ids}
        if combination and semantic.get("pedal_timeline") is not None:
            from .pedal_timeline import validate_pedal_source
            validate_pedal_source(semantic)
            covered.add("pedal:span")
        from score_data_generator.notation.expression_trajectory import required_targets
        require(set(required_targets(semantic, declaration["targets"])) <= covered, "MUSICAL_NOTATION_SOURCE_TARGET_MISSING")
        require(all(joints[key] for key in declaration["joints"]), "MUSICAL_NOTATION_REQUIRED_SOURCE_JOINT_MISSING")
    if common:
        from score_data_generator.notation.attachment import validate_requested_points
        from .spans_graph import validate_requested_spans
        validate_requested_points(semantic)
        validate_requested_spans(semantic)
    return {"features": dict(features), "joints": joints}


def notation_row_matches(source, row, frame="CLEAN_PX", *, semantic=None):
    """The portable and admission gates share the same source-field comparison."""
    control = "control_id" in source
    if control and semantic is not None and (semantic.get('view_projection') or {}).get('kind') == 'compact_satb':
        from score_data_generator.notation.score_display import compact_voice_staves
        visible = compact_voice_staves(semantic)
        voice = next((v for v in semantic['voices'] if v['voice_id'] == source['voice_id']), None)
        if voice is None or source['staff_id'] != visible[voice['voice_id']]:
            return False
        source = {**source, 'staff_id': voice['semantic_staff_id']}
    rename = {"control_id": "relation_id", "staff_id": "semantic_staff_id", "breaks": "beam_breaks"}
    if any(row.get(rename.get(key, key)) != value for key, value in source.items()):
        return False
    printed = None
    if semantic is not None:
        from .ensemble_display import fragment_expectation
        printed = fragment_expectation(semantic, source)
    carrier = (printed['carrier_id'] if printed else source['note_ids'][0]
        if (source.get('kind'), source.get('value')) == ('editorial', 'notehead_parentheses')
        else row["relation_id"])
    aliases = (printed['source_ids'] if printed and len(printed['source_ids']) > 1 else None)
    return (row.get("source_endpoint_validation") == "PASSED" and bool(row.get("fragments"))
        and (not control or row.get("actual_symbol_validation") == "PASSED")
        and all(f.get("source_svg_id") == carrier
            and (not printed or (f.get('source_relation_ids') == aliases
                and f.get('display_staff_id') == printed['display_staff_id']))
            and f.get("shape_numbers")
            and f.get("geometry", {}).get("frame") == frame
            and f["geometry"].get("kind") not in {None, "NOT_COMPUTED"} for f in row["fragments"]))


def validate_notation_links(semantic, visual, alignment, *, engraving=None):
    facts = validate_notation_source(semantic)
    if semantic.get("musical_notation") is None:
        return
    ids = {identity for feature, values in facts["features"].items()
        if not feature.startswith('grace:') for identity in values}
    sources = {r.get("control_id", r.get("relation_id")): r
        for r in (*semantic["relations"], *semantic.get("notation_controls", ()))
        if r.get("control_id", r.get("relation_id")) in ids}
    from score_data_generator.notation.measure_repeats import represented_event_ids
    represented = represented_event_ids(semantic, engraving)
    from score_data_generator.notation.beat_repeats import represented_event_ids as beat_represented, selected_v2
    if selected_v2(semantic.get('beat_repeats', {}).get('policy')):
        represented = represented | beat_represented(semantic, engraving)
    # Copied ordinary beams remain in the complete music source but have no
    # individual ink in an abbreviated token. Expanded siblings require them.
    # Other relations and partially hidden beams retain their required checks.
    suppressed = {identity for identity, source in sources.items()
        if source['kind'] == 'beam' and source['event_ids']
        and set(source['event_ids']) <= represented}
    from .sustain_carriers import expectation as sustain_expectation
    suppressed.update(sustain_expectation(semantic, engraving)['represented_relation_ids'])
    sources = {identity: source for identity, source in sources.items() if identity not in suppressed}
    events = {e["event_id"]: e for e in semantic["events"]}
    measures = {o["measure_number"] for o in visual["objects"] if o.get("measure_number") is not None}
    measures.update(n for token in visual.get("printed_tokens", ()) for n in token["source_measure_numbers"])
    expected = {identity for identity, source in sources.items() if any(
        min(events[e]["measure_index"] for e in source["event_ids"]) <= number
            <= max(events[e]["measure_index"] for e in source["event_ids"]) for number in measures)}
    filtered = lambda document: {**document, "relations": [r for r in document["relations"] if r["relation_id"] in ids]}
    rows = _paired_rows(filtered(visual), filtered(alignment), "relations", "relation_id", expected)
    all_ids = set()
    for identity, row in rows.items():
        require(notation_row_matches(sources[identity], row, visual["coordinate_space"], semantic=semantic), "MUSICAL_NOTATION_ACTUAL_SOURCE")
        _fragments(row, visual, all_ids)
    from .notation_occurrences import validate_links
    validate_links(semantic, visual, alignment)
