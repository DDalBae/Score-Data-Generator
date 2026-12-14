"""Actual rendered ownership, duration and notation state validation."""

from __future__ import annotations

import re
from fractions import Fraction

from score_data_generator.core.notation import note_notation_rows, notation_context

ACCIDENTALS = {"E260": "f", "E261": "n", "E262": "s", "E263": "ss", "E264": "ff", "E269": "ss"}


def source_id(element) -> str | None:
    return element.get("data-id", element.get("id")) if element is not None else None


def nearest_source_id(index, element) -> str | None:
    while element is not None:
        if source_id(element):
            return source_id(element)
        element = index.parents.get(element)
    return None


def codepoint(element) -> str | None:
    if element.get("data-music-codepoint"):
        return element.get("data-music-codepoint")
    href = element.get("href") or element.get("{http://www.w3.org/1999/xlink}href", "")
    match = re.search(r"E[0-9A-Fa-f]{3,5}", href)
    return match[0].upper() if match else None


def validate_rendered_events(index, score, engraving: dict, page_no: int) -> dict:
    from score_data_generator.notation.rational_tuplets import selected as rational_selected
    graph = score.as_mapping()
    from .part_cue import validate_carriers
    cue_join = validate_carriers(index, graph, engraving, page_no)
    from .ossia import validate_carriers as validate_ossia_carriers
    ossia_join = validate_ossia_carriers(index, score, engraving, page_no)
    nested_groups = {r["relation_id"]: r for r in graph["relations"] if "parent_tuplet_id" in r}
    tab = graph.get("tablature")
    tab_view = tab is not None and tab["view_kind"] == "tablature"
    tab_assignments = {r["note_id"]: r for r in tab["assignments"]} if tab_view else {}
    from score_data_generator.notation.tab_rest_placement import native_hints as tab_rest_hints
    rest_lanes = tab_rest_hints(graph, engraving)
    events = {row["event_id"]: row for row in graph["events"]}
    from score_data_generator.notation.ensemble_display import carrier_maps, bindings_at
    ensemble_events,ensemble_notes,ensemble_relations=carrier_maps(graph)
    from score_data_generator.notation.sustain_carriers import allocate, carrier_maps as sustain_maps, printed_event
    sustain_plan = allocate(graph, engraving)
    sustain_events, sustain_notes = sustain_maps(sustain_plan)
    if set(sustain_events) & set(ensemble_events):
        raise ValueError('SUSTAIN_ENSEMBLE_DUAL_PRINT_AUTHORITY')
    ensemble_events = {**ensemble_events, **sustain_events}
    ensemble_notes = {**ensemble_notes, **sustain_notes}
    virtual_events={r['carrier_id']:events[r['event_ids'][0]] for r in ensemble_events.values()}
    note_rows = {row["note_id"]: row for row in note_notation_rows(score)}
    note_owners = {note["note_id"]: event for event in graph["events"] for note in event["notes"]}
    rhythm_owners = {event["event_id"]: event for event in graph["events"] if event["kind"] == "rhythm"}
    typed_events = {event.event_id: event for event in score.events}
    grace_ids = set()
    for group in graph.get("grace_groups", ()):
        anchor = events[group["anchor_event_id"]]
        context = notation_context(score, typed_events[group["anchor_event_id"]])
        for ordinal, note in enumerate(group["notes"]):
            identity = note["note_id"]
            grace_ids.add(identity)
            note_owners[identity] = {**anchor, "grace_group_id": group["group_id"], "grace_order": ordinal}
            note_rows[identity] = {**context, **note} if note.get("sound_kind")=="unpitched" else {**context, "note_id": identity, "written_pitch": note["written_pitch"],
                "visible_accidental": {-2: "ff", -1: "f", 0: "n", 1: "s", 2: "ss"}[note["written_pitch"]["alter"]]}
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    staffs = staff_numbers(graph)
    voices = {i: row["layer_number"] for i, row in voice_bindings(graph).items()}
    measures = {row["number"]: row["measure_id"] for row in graph["measures"]}
    from score_data_generator.notation.repeat_display import printed_measure_ids, printed_tokens
    printed_measures = printed_measure_ids(graph, engraving)
    paired_measures = {n for t in printed_tokens(graph, engraving) if t['kind']=='measure_repeat'
        for n in t['source_measure_numbers']}
    page_measures = {number for row in engraving["systems"] if row["page_number"] == page_no
                     for number in row["measure_numbers"]}
    from score_data_generator.notation.ensemble_display import system_topology
    omitted_empty={e for row in engraving['systems'] if row['page_number']==page_no
        for e in system_topology(graph,row['measure_numbers'])['omitted_event_ids']}
    from .measure_repeats import validate_repeat_carriers
    repeat_carriers = validate_repeat_carriers(index, score, page_measures, engraving=engraving)
    represented = {e for r in (graph.get("measure_repeats") or {}).get("repeats", [])
        if r["repeat_id"] in repeat_carriers for e in r["target_event_ids"]}
    from .beat_repeats import validate_beat_repeat_carriers
    beat_repeat_carriers = validate_beat_repeat_carriers(index, score, page_measures, engraving=engraving)
    represented.update(e for row in (graph.get("beat_repeats") or {}).get("repeats", [])
        if row["repeat_id"] in beat_repeat_carriers for e in row["target_event_ids"])
    from score_data_generator.mei.score_views import collapsed_event_carriers
    collapsed = collapsed_event_carriers(score)
    if getattr(score, "view_projection", None) is not None:
        from .score_views import validate_multirest_carriers
        carriers = validate_multirest_carriers(index, score, page_measures)
    else:
        carriers = {}
    if "notation_controls" in graph:
        logical_measures = {row["measure_id"]: row for row in graph["measures"]}
        for node in index.elements:
            if index.hidden[node]:
                continue
            if node.get("class") == "measure":
                expected = logical_measures.get(source_id(node))
                if (expected is None or node.get("data-n") != str(expected["number"])
                        or node.get("data-label") != expected["display_number"]
                        or (node.get("data-metcon") == "false") != (expected["kind"] in {"pickup", "segmented"})):
                    raise ValueError("RENDERED_LOGICAL_MEASURE_NUMBER_OR_PICKUP_MISMATCH")
            if "mNum" in node.get("class", "").split():
                measure = index.ancestor(node, "measure")
                expected = logical_measures.get(source_id(measure))
                texts = [child.get("data-text") for child in node.iter()
                         if "omr-text-outline" in child.get("class", "").split()]
                if expected is None or texts != [expected["display_number"]]:
                    raise ValueError("RENDERED_MEASURE_NUMBER_TEXT_OWNER_MISMATCH")
                if expected["display_number"] != str(expected["number"]) and source_id(node) != expected["measure_id"] + "_number":
                    raise ValueError("PICKUP_MEASURE_NUMBER_WITHOUT_EXPLICIT_SOURCE_OWNER")
        for system in engraving["systems"]:
            if system["page_number"] != page_no:
                continue
            number = system["measure_numbers"][0]
            expected = next(row for row in graph["measures"] if row["number"] == number)
            if number != 1 and expected["display_number"] != str(number):
                nodes = [node for node in index.source_instances(expected["measure_id"] + "_number")
                         if not index.hidden[node] and "mNum" in node.get("class", "").split()]
                if len(nodes) != 1:
                    raise ValueError("MISSING_REQUIRED_PICKUP_SYSTEM_MEASURE_NUMBER")
    harmonic_rows = {r["control_id"]+"_touch":r for r in graph.get("instrument_techniques",{}).get("harmonics",[])}
    harmonic_events = {"harmonic_chord_"+r["event_id"]:events[r["event_id"]] for r in harmonic_rows.values()}
    actual = {}
    for element in index.elements:
        kind = _event_class(element)
        if kind not in ({"note", "chord", "rest", "space", "mRest", "tabGrp"} if tab_view else {"note", "chord", "rest", "space", "mRest"}) or index.hidden[element]:
            continue
        identity = source_id(element)
        if cue_join is not None and identity in cue_join['actual']:
            continue  # Independently validated printed references are not attacks.
        if ossia_join is not None and (identity in ossia_join['actual']
                or identity in ossia_join['spacers']):
            continue  # Validated alternatives and print spacers are not body attacks.
        rest_leaf = tab_view and kind == "rest" and identity.endswith("_tab_rest")
        expected = (note_owners.get(identity) or rhythm_owners.get(identity)) if kind == "note" else events.get(
            identity.removesuffix("_tab_group") if kind == "tabGrp" else identity.removesuffix("_tab_rest") if rest_leaf else identity)
        if expected is None:expected=virtual_events.get(identity)
        if identity in harmonic_rows:expected=events[harmonic_rows[identity]["event_id"]]
        if identity in harmonic_events:expected=harmonic_events[identity]
        if rest_leaf:
            from .tablature import validate_tab_rest_carrier
            validate_tab_rest_carrier(index, element, expected, rest_lanes.get(expected['event_id']) if expected else None)
        tab_members = sustain_events.get(expected['event_id']) if expected else None
        if kind == "tabGrp" and (expected is None or identity != expected["event_id"] + "_tab_group"
                or element.get("data-corresp") != ' '.join('#'+i for i in
                    (tab_members['event_ids'] if tab_members else [expected['event_id']]))):
            raise ValueError("TAB_RENDERED_EVENT_CARRIER_BINDING")
        if expected is None:
            raise ValueError(f"UNOWNED_RENDERED_EVENT:{identity}")
        if identity in actual:
            raise ValueError(f"DUPLICATE_RENDERED_EVENT:{identity}")
        actual[identity] = element
        measure = index.ancestor(element, "measure")
        staff = index.ancestor(element, "staff")
        layer = index.ancestor(element, "layer")
        if source_id(measure) != printed_measures[measures[expected["measure_index"]]]:
            raise ValueError(f"RENDERED_MEASURE_MISMATCH:{identity}")
        if staff is None or layer is None:
            raise ValueError(f"MISSING_RENDERED_OWNERSHIP:{identity}")
        dynamic=bindings_at(graph,expected['measure_index'])
        binding=dynamic[expected['voice_id']] if dynamic else None
        if int(layer.get("data-n", "0")) != (binding['layer_number'] if binding else voices[expected["voice_id"]]):
            raise ValueError(f"RENDERED_VOICE_MISMATCH:{identity}")
        if int(staff.get("data-n", "0")) != staffs[binding['display_staff_id'] if binding else expected["semantic_staff_id"]]:
            raise ValueError(f"RENDERED_SEMANTIC_STAFF_MISMATCH:{identity}")
        declared_display = element.get("data-staff")
        if declared_display is None and kind == "note":
            chord = index.ancestor(element, "chord")
            declared_display = chord.get("data-staff") if chord is not None else None
        display = int(declared_display) if declared_display else int(staff.get("data-n", "0"))
        if display != staffs[binding['display_staff_id'] if binding else expected["display_staff_id"]]:
            raise ValueError(f"RENDERED_DISPLAY_STAFF_MISMATCH:{identity}")
        if kind != "space" and not index.descendant_shapes(element):
            raise ValueError(f"EVENT_WITHOUT_ACTUAL_INK:{identity}")
    physical_actual=dict(actual)
    ensemble_note_actual={}
    for row in {r['carrier_id']:r for r in ensemble_events.values()}.values():
        if row['measure_index'] not in page_measures:continue
        native=physical_actual.get(row['carrier_id'] + ('_tab_group' if tab_view else ''))
        if native is None or native.get('data-corresp')!=' '.join('#'+x for x in row['event_ids']):
            raise ValueError('ENSEMBLE_RENDERED_EVENT_OWNER_MEMBERSHIP')
        for identity in row['event_ids']:
            if identity!=row['carrier_id'] and identity in actual and identity not in ensemble_notes:
                raise ValueError('ENSEMBLE_DUPLICATED_SOURCE_EVENT_INK')
            actual[identity]=native
            if tab_view:actual[identity + '_tab_group']=native
        for note in row['notes']:
            leaf=physical_actual.get(note['carrier_id'])
            if leaf is None or leaf.get('data-corresp')!=' '.join('#'+x for x in note['note_ids']):
                raise ValueError('ENSEMBLE_RENDERED_NOTE_OWNER_MEMBERSHIP')
            for identity in note['note_ids']:
                if identity!=note['carrier_id'] and identity in physical_actual:
                    raise ValueError('ENSEMBLE_DUPLICATED_SOURCE_NOTE_INK')
                ensemble_note_actual[identity]=leaf
    tab_dots = []
    for event in graph["events"]:
        if event["measure_index"] not in page_measures:
            continue
        identity = event["event_id"]
        if identity in omitted_empty:
            if identity in actual or event['notes']:raise ValueError('ENSEMBLE_EMPTY_STAFF_INVENTED_INK')
            continue
        if identity in represented:
            continue
        if identity in collapsed:
            token, carrier = collapsed[identity]
            if carrier not in carriers or identity in actual or event["kind"] != "mrest":
                raise ValueError("VIEW_COLLAPSED_EVENT_SOURCE_BINDING")
            continue
        tab_group = tab_view and event["kind"] != "mrest"
        harmonic_carrier = "harmonic_chord_" + identity if "harmonic_chord_" + identity in harmonic_events and not tab_view else None
        element = actual.get(harmonic_carrier or (identity + "_tab_group" if tab_group else identity))
        if element is None:
            raise ValueError(f"MISSING_RENDERED_EVENT:{identity}")
        expected_kind = "chord" if harmonic_carrier else event["kind"]
        merged=ensemble_events.get(identity)
        if merged and merged['mode']=='shared_stem' and event['notes']:
            expected_kind='chord'
        paired_mrest = expected_kind == 'mrest' and event['measure_index'] in paired_measures
        allowed_kind = "tabGrp" if tab_group else "note" if expected_kind == "rhythm" else expected_kind
        if _event_class(element) not in ({'rest'} if paired_mrest else
                {allowed_kind, "mRest" if expected_kind in {"rest", "mrest"} else allowed_kind}):
            raise ValueError(f"RENDERED_KIND_MISMATCH:{identity}")
        printed_event={**event, **{key:ensemble_relations[event[key]]['carrier_id']
            for key in ('beam_group_id','tuplet_group_id') if event.get(key) in ensemble_relations}}
        if identity in sustain_events:
            from score_data_generator.notation.sustain_carriers import printed_event as sustain_printed_event
            printed_event = sustain_printed_event(printed_event, sustain_events[identity])
        _duration_and_groups(index, element, printed_event, graph.get("notation_controls", ()),
            nested_groups=nested_groups, paired_mrest=paired_mrest,
            rational_depth=4 if rational_selected(graph) else 2)
        if expected_kind == "rhythm":
            from .rhythm_slash import validate_rendered_rhythm
            validate_rendered_rhythm(index, element, event)
        if tab_group and (identity not in sustain_events or identity == sustain_events[identity]['carrier_id']):
            from .tablature import tab_augmentation_dots
            tab_dots.extend(tab_augmentation_dots(index, element, printed_event,
                source_event_ids=sustain_events[identity]['event_ids'] if identity in sustain_events else None))
        if tab_group and expected_kind == "rest" and identity + "_tab_rest" not in actual:
            raise ValueError("TAB_MISSING_RENDERED_REST_LEAF")
        for note in event["notes"]:
            leaf = ensemble_note_actual.get(note['note_id'],actual.get(note["note_id"]))
            if tab_view:
                from .tablature import validate_tab_note
                print_id = sustain_events[identity]['carrier_id'] if identity in sustain_events else identity
                if leaf is None or source_id(index.ancestor(leaf, "tabGrp")) != print_id + "_tab_group":
                    raise ValueError("TAB_RENDERED_GROUP_LEAF_MEMBERSHIP")
                validate_tab_note(index, leaf, note_rows[note["note_id"]], tab_assignments[note["note_id"]])
                continue
            if leaf is not None:
                chord = source_id(index.ancestor(leaf, "chord"))
                expected_chord=(harmonic_carrier or (merged['carrier_id'] if merged else identity)) if expected_kind=='chord' else None
                if chord != expected_chord:
                    raise ValueError("RENDERED_CHORD_MEMBERSHIP_MISMATCH")
            note_row = note_rows[sustain_notes[note['note_id']]['carrier_id']] if note['note_id'] in sustain_notes else note_rows[note['note_id']]
            _note(index, leaf, {**note_row,
                  "accidental_display": note.get("accidental_display", "auto")})
    for group in graph.get("grace_groups", ()):
        if events[group["anchor_event_id"]]["measure_index"] not in page_measures:
            continue
        for note in group["notes"]:
            leaf = actual.get(note["note_id"])
            _note(index, leaf, note_rows[note["note_id"]])
            if source_id(index.ancestor(leaf, "graceGrp")) != group["group_id"]:
                raise ValueError("ACTUAL_GRACE_GROUP_OWNER_MISMATCH")
            if (int(leaf.get("data-dur", "0")), int(leaf.get("data-dots", "0"))) != (note["notated_duration"]["base"], note["notated_duration"]["dots"]):
                raise ValueError("ACTUAL_GRACE_DISPLAY_DURATION_MISMATCH")
            if group["slashed"] != (leaf.get("data-stem.mod") == "1slash"):
                raise ValueError("ACTUAL_GRACE_SLASH_METADATA_MISMATCH")
    from .harmonics import validate_carriers as validate_harmonics
    harmonic_join = validate_harmonics(index, graph, actual, page_measures)
    return {"harmonic_join":harmonic_join, "events": {**virtual_events,**events,**harmonic_events}, "note_owners": note_owners, "notation_rows": note_rows,
            "sustain_plan": sustain_plan,
            "ensemble_event_carriers":ensemble_events,"ensemble_note_carriers":ensemble_notes,
            "ensemble_relation_carriers":ensemble_relations,
            "ensemble_omitted_event_ids":sorted(omitted_empty),
            "cue_join": cue_join,
            "ossia_join": ossia_join,
            "rhythm_carriers": {identity: actual[identity] for identity in rhythm_owners if identity in actual},
            "repeat_carriers": repeat_carriers, "beat_repeat_carriers": beat_repeat_carriers,
            "represented_event_ids": represented,
            "grace_ids": grace_ids,
            **({"tab_augmentation_dots": frozenset(tab_dots),
                "tab_event_carriers": {event["event_id"]: actual[event["event_id"] + "_tab_group"]
                for event in graph["events"] if event["measure_index"] in page_measures and event["kind"] != "mrest"}} if tab_view else {}),
            "actual": actual, "page_event_ids": [row["event_id"] for row in graph["events"]
                                                  if row["measure_index"] in page_measures]}


def _event_class(element):
    value = element.get("class")
    # Explicit MEI type is echoed as an additional native class token.
    # No arbitrary class is accepted as a source event.
    if value in {"note harmonic-touch-reference", "chord harmonic-base-and-touch",
            "rest source-owned-tab-rest-lanes-v1"}:
        expected = value.split()[0]
        if element.get("data-class") == expected:
            return expected
    return value


def _duration_and_groups(index, element, event, controls=(), *, nested_groups=None, paired_mrest=False, rational_depth=2) -> None:
    if event["kind"] == "mrest":
        if paired_mrest:
            expected = {(1,1):(1,0), (3,4):(2,1)}.get((event['duration']['numerator'],event['duration']['denominator']))
            if expected is None or element.get('class')!='rest' or (
                    int(element.get('data-dur','0')),int(element.get('data-dots','0'))) != expected:
                raise ValueError('RENDERED_TWO_BAR_CONTEXTUAL_REST_DURATION')
        elif element.get("class") != "mRest" or element.get("data-dur") is not None or element.get("data-dots") is not None:
            raise ValueError("CONTEXTUAL_MREST_HAS_NOTATED_DURATION_OVERRIDE")
        if any(event.get(key) is not None for key in ("beam_group_id", "tuplet_group_id")):
            raise ValueError("CONTEXTUAL_MREST_HAS_RHYTHMIC_GROUP")
        return
    notation = event["notated_duration"]
    base, dots = int(element.get("data-dur", "0")), int(element.get("data-dots", "0"))
    pair = next((control for control in controls if control["kind"] == "tremolo_pair" and event["event_id"] in control["event_ids"]), None)
    expected_base = notation["base"] // 2 if pair else notation["base"]
    if (base, dots) != (expected_base, notation["dots"]):
        raise ValueError(f"RENDERED_DURATION_MISMATCH:{event['event_id']}")
    ratio = notation.get("tuplet_ratio")
    for kind, key in (("beam", "beam_group_id"), ("tuplet", "tuplet_group_id")):
        group = index.ancestor(element, kind)
        if source_id(group) != event.get(key):
            raise ValueError(f"RENDERED_{kind.upper()}_MEMBERSHIP_MISMATCH:{event['event_id']}")
        if kind == "tuplet" and ratio:
            if nested_groups and event[key] in nested_groups:
                from .nested_tuplets import validate_native_chain
                validate_native_chain(index, element, event, nested_groups, max_depth=rational_depth)
            elif (int(group.get("data-num", "0")), int(group.get("data-numbase", "0"))) != tuple(ratio):
                raise ValueError("RENDERED_TUPLET_RATIO_MISMATCH")
    duration = Fraction(1, base) * sum((Fraction(1, 2 ** dot) for dot in range(dots + 1)), Fraction(0))
    if ratio:
        duration *= Fraction(ratio[1], ratio[0])
    if pair:
        if pair.get("display_policy") != "paired_tremolo_each_note_shows_combined_duration":
            raise ValueError("PAIRED_TREMOLO_DISPLAY_POLICY_MISSING")
        duration /= 2
    if duration != Fraction(**event["duration"]):
        raise ValueError("RENDERED_EFFECTIVE_DURATION_MISMATCH")


def _note(index, element, notation) -> None:
    if element is None:
        raise ValueError("MISSING_RENDERED_CHORD_TONE")
    if notation.get("sound_kind") == "unpitched":
        from .percussion import validate_rendered_hit
        validate_rendered_hit(index, element, notation)
        return
    pitch = notation["written_pitch"]
    if element.get("data-pname") != pitch["step"] or int(element.get("data-oct", "-1")) != pitch["octave"]:
        raise ValueError(f"RENDERED_WRITTEN_PITCH_MISMATCH:{notation['note_id']}")
    actual_accidentals = []
    for shape in index.descendant_shapes(element):
        if index.ancestor(shape.element, "accid") is not None and codepoint(shape.element) in ACCIDENTALS:
            actual_accidentals.append(ACCIDENTALS[codepoint(shape.element)])
    expected = [] if notation["visible_accidental"] is None else [notation["visible_accidental"]]
    if actual_accidentals != expected:
        raise ValueError(f"RENDERED_ACCIDENTAL_STATE_MISMATCH:{notation['note_id']}:{actual_accidentals}:{expected}")
    if notation.get("accidental_display") == "cautionary":
        groups = [node for node in element.iter() if node.get("class") == "accid"
                  and source_id(node) == notation["note_id"] + "_cautionary"]
        if len(groups) != 1 or groups[0].get("data-enclose") != "paren":
            raise ValueError("MISSING_RENDERED_CAUTIONARY_ACCIDENTAL_OWNER")
        glyphs = [codepoint(shape.element) for shape in index.descendant_shapes(groups[0])
                  if codepoint(shape.element)]
        if len(glyphs) != 3 or glyphs[0] != "E26A" or glyphs[-1] != "E26B":
            raise ValueError("MISSING_RENDERED_CAUTIONARY_PARENTHESIS_INK")
    effective = {-2: "ff", -1: "f", 0: "n", 1: "s", 2: "ss"}[pitch["alter"]]
    rendered_effective = element.get("data-accid.ges") or element.get("data-accid")
    if rendered_effective is None:
        rendered_effective = next((node.get("data-accid.ges") for node in element
            if node.get("class") == "accid" and node.get("data-accid.ges")), None)
    if rendered_effective and rendered_effective != effective:
        raise ValueError(f"RENDERED_EFFECTIVE_ACCIDENTAL_MISMATCH:{notation['note_id']}")
    displayed_octave = int(element.get("data-oct.ges", element.get("data-oct", "-1")))
    if displayed_octave != pitch["octave"] + notation["ottava_octaves"] + notation.get("harmonic_octaves",0):
        raise ValueError(f"RENDERED_OTTAVA_PITCH_MISMATCH:{notation['note_id']}")
