"""Explicit grammar boundary; omitted requests retain historical identities."""
from fractions import Fraction
from score_data_generator.composition.intent import METERS
from score_data_generator.core.grammar import GRAMMAR_POLICY, GrammarPolicy, GrammarKeyChange

RHYTHM_TARGETS = ("rhythm:base_32", "rhythm:base_64", "rhythm:dots_2",
    "rhythm:tuplet_3_2", "rhythm:tuplet_5_4", "rhythm:tuplet_6_4",
    "rhythm:syncopation", "relation:tie")
EXTENDED_RHYTHM_TARGETS = (*RHYTHM_TARGETS, "rhythm:tuplet_9_8", "rhythm:tuplet_7_4")


def normalize_grammar(value, *, meter=None, measure_count=None, family=None, fifths=None, music_context=None):
    if type(value) is dict and "metric_rhythm" in value:
        from score_data_generator.notation.metric_rhythm import normalize_grammar_context
        return normalize_grammar_context(value, meter=meter, measure_count=measure_count,
            family=family, fifths=fifths, music_context=music_context)
    defaults = dict(policy_id=GRAMMAR_POLICY, style="naturalistic", mode="major", minor_policy="natural",
        beat_groups=None, meter_display="numeric", rhythm_targets=[], pickup_duration=None,
        key_changes=[], midbar_clef=False)
    if type(value) is not dict or set(value) - (set(defaults) | {"tuplet_presentation", "mixed_tuplet", "nested_tuplet", "continuity", "meter_timeline", "part_rhythm_plan", "phrase_variation", "state_context", "tonal_context"}):
        raise ValueError("GRAMMAR_POLICY_FIELDS")
    row = {**defaults, **value}
    tonal = "tonal_context" in row
    if tonal:
        from score_data_generator.notation.tonal_context import normalize_policy
        row["tonal_context"] = normalize_policy(row["tonal_context"])
    if (any(type(row[k]) is not str for k in ("policy_id", "style", "mode", "minor_policy", "meter_display"))
            or row["policy_id"] != GRAMMAR_POLICY or row["style"] not in {"naturalistic", "notation_stress"}
            or row["mode"] not in {"major", "minor"} or row["minor_policy"] not in {"natural", "harmonic", "melodic"}
            or row["mode"] == "major" and row["minor_policy"] != "natural"
            or row["meter_display"] not in {"numeric", "common", "cut", "additive"}
            or type(row["midbar_clef"]) is not bool):
        raise ValueError("GRAMMAR_POLICY_VALUE")
    targets = row["rhythm_targets"]
    if type(targets) is not list or any(type(t) is not str or t not in EXTENDED_RHYTHM_TARGETS for t in targets) or len(set(targets)) != len(targets):
        raise ValueError("GRAMMAR_RHYTHM_TARGETS")
    from score_data_generator.notation.phrase_continuity import METERED_POLICY, GROUPED_POLICY
    from score_data_generator.notation.meter_timeline import selected, GROUPED_METERS
    grouped = selected(row)
    grouped_continuity = (type(row.get("continuity")) is dict
        and row["continuity"].get("policy_id") == GROUPED_POLICY)
    if grouped != grouped_continuity:
        from score_data_generator.contracts.request_context import attach_request_context
        path = "grammar.continuity" if grouped else "grammar.meter_timeline"
        required = GROUPED_POLICY if grouped else "bar-meter-timeline-v2"
        raise attach_request_context(ValueError("GROUPED_METER_CONTINUITY_DEPENDENCY"),
            request_path=path, owner="planning.grammar_request.normalize_grammar",
            dependencies=[{"request_path": path, "policy_id": required,
                "state": "CONFLICTING_OR_MISSING_SELECTION"}])
    metered = (type(row.get("continuity")) is dict
        and row["continuity"].get("policy_id") == METERED_POLICY)
    if metered and "meter_timeline" not in row:
        raise ValueError("METERED_CONTINUITY_REQUIRES_TIMELINE")
    if row["mode"] == "minor" and music_context is not None and not tonal:
        from score_data_generator.notation.composable_minor import check_context, check_music
        if type(music_context) is dict and "measure_counts" in music_context:
            check_music(family, music_context, grammar=row)
            if (fifths is not None and (type(fifths) is not int or fifths not in music_context["concert_fifths"])
                    or meter is not None and (type(meter) not in (list, tuple)
                        or any(type(n) is not int for n in meter) or list(meter) not in music_context["meters"])
                    or measure_count is not None and (type(measure_count) is not int
                        or measure_count not in music_context["measure_counts"])):
                raise ValueError("COMPOSABLE_MINOR_REQUEST_SCOPE")
        else:
            check_context(family, music_context, grammar=row)
            if any(actual is not None and (type(actual) is not int or actual != music_context.get(key)) for actual, key in (
                    (fifths, "concert_fifths"), (measure_count, "measure_count"))):
                raise ValueError("COMPOSABLE_MINOR_CONTEXT_SCOPE")
            if meter is not None and (type(meter) not in (list, tuple) or any(type(n) is not int for n in meter)
                    or tuple(meter) != (music_context["meter_count"], music_context["meter_unit"])):
                raise ValueError("COMPOSABLE_MINOR_CONTEXT_SCOPE")
    if "meter_timeline" in row:
        from score_data_generator.notation.meter_timeline import normalize_timeline
        row["meter_timeline"] = normalize_timeline(row["meter_timeline"],
            initial_meter=meter, measure_count=measure_count,
            **({"initial_groups": row["beat_groups"]} if grouped and meter is not None else {}))
        if (any(k in row for k in ("nested_tuplet", "mixed_tuplet", "tuplet_presentation"))
                or "continuity" in row and not (metered or grouped)
                or row["pickup_duration"] is not None or row["key_changes"] and not tonal or row["midbar_clef"]
                or row["mode"] != "major" and music_context is None or row["meter_display"] != "numeric"
                or family not in ({None, "piano_grand_staff"} if metered or grouped else {None, "lead_sheet"})
                or (metered or grouped) and targets
                or "relation:tie" in targets or any(t.startswith("rhythm:tuplet_") for t in targets)):
            raise ValueError("METER_TIMELINE_GRAMMAR_COMBINATION_NOT_IMPLEMENTED")
    if "continuity" in row:
        from score_data_generator.core.continuity import normalize_continuity
        row["continuity"] = normalize_continuity(row["continuity"])
        if (any(k in row for k in ("nested_tuplet", "mixed_tuplet", "tuplet_presentation"))
                or row["pickup_duration"] is not None or row["key_changes"] and not tonal or row["midbar_clef"]
                or "relation:tie" in targets or any(t.startswith("rhythm:tuplet_") for t in targets)
                or family not in {None, "lead_sheet", "piano_grand_staff"}
                or meter is not None and tuple(meter) not in (GROUPED_METERS if grouped else
                    {(4, 4), (3, 4)} if metered else {(4, 4)})
                or measure_count is not None and not 4 <= measure_count <= 64):
            raise ValueError("CONTINUITY_COMBINATION_NOT_IMPLEMENTED")
    if "nested_tuplet" in row:
        from score_data_generator.core.nested_tuplets import normalize_nested
        row["nested_tuplet"] = normalize_nested(row["nested_tuplet"])
        target = "rhythm:tuplet_" + "_".join(map(str, row["nested_tuplet"]["outer_ratio"]))
        if ("mixed_tuplet" in row or targets != [target] or row["pickup_duration"] is not None
                or row["key_changes"] or row["midbar_clef"]
                or family not in {None, "lead_sheet"} or meter is not None and tuple(meter) != (4, 4)):
            raise ValueError("NESTED_TUPLET_CONJUNCTION_NOT_IMPLEMENTED")
        row.setdefault("tuplet_presentation", {"number_format": "ratio", "bracket": "visible", "beam_subdivision": 0})
    if "mixed_tuplet" in row:
        from score_data_generator.core.mixed_tuplets import normalize_mixed
        row["mixed_tuplet"] = normalize_mixed(row["mixed_tuplet"])
        if not any(t.startswith("rhythm:tuplet_") for t in targets):
            raise ValueError("MIXED_TUPLET_REQUIRES_REQUESTED_RATIO")
        row.setdefault("tuplet_presentation", {"number_format": "ratio", "bracket": "visible", "beam_subdivision": 0})
    if "tuplet_presentation" in row:
        value = row["tuplet_presentation"]
        defaults_display = dict(number_format="number", bracket="visible", beam_subdivision=0)
        if type(value) is not dict or set(value) - set(defaults_display):
            raise ValueError("GRAMMAR_TUPLET_PRESENTATION_FIELDS")
        display = {**defaults_display, **value}
        if (type(display["number_format"]) is not str or type(display["bracket"]) is not str
                or display["number_format"] not in {"number", "ratio"} or display["bracket"] not in {"auto", "visible", "hidden"}
                or type(display["beam_subdivision"]) is not int or display["beam_subdivision"] not in {0, 2, 3}):
            raise ValueError("GRAMMAR_TUPLET_PRESENTATION_VALUE")
        row["tuplet_presentation"] = display
        if "nested_tuplet" in row and (display["beam_subdivision"] != 0 or display["bracket"] != "visible"):
            raise ValueError("NESTED_TUPLET_REQUIRES_VISIBLE_UNBEAMED_PRESENTATION")
        if "mixed_tuplet" in row and (display["beam_subdivision"] != 0 or display["bracket"] != "visible"):
            raise ValueError("MIXED_TUPLET_REQUIRES_VISIBLE_UNBEAMED_PRESENTATION")
    row["rhythm_targets"] = sorted(targets)
    groups = row["beat_groups"]
    if groups is not None and (type(groups) is not list or not groups or any(type(g) is not int or g < 1 for g in groups)):
        raise ValueError("GRAMMAR_BEAT_GROUPS")
    if metered and groups is not None and any(g != 1 for g in groups):
        raise ValueError("METERED_PIANO_QUARTER_BEAT_GROUPS")
    pickup = row["pickup_duration"]
    if pickup is not None:
        if type(pickup) is not list or len(pickup) != 2 or any(type(n) is not int for n in pickup) or pickup[0] <= 0 or pickup[1] <= 0:
            raise ValueError("GRAMMAR_PICKUP_DURATION")
        rational = Fraction(*pickup)
        from score_data_generator.core.music_types import binary_durations as durations_for
        durations_for(rational)
        row["pickup_duration"] = [rational.numerator, rational.denominator]
    changes = row["key_changes"]
    from score_data_generator.notation.tonal_context import extended
    if type(changes) is not list or len(changes) > (16 if extended(row) else 3):
        raise ValueError("GRAMMAR_KEY_CHANGES")
    canonical = []
    for change in changes:
        if type(change) is not dict or set(change) - {"measure_index", "concert_fifths", "mode", "minor_policy"} or not {"measure_index", "concert_fifths"} <= set(change):
            raise ValueError("GRAMMAR_KEY_CHANGE_FIELDS")
        item = {"mode": row["mode"], "minor_policy": row["minor_policy"], **change}
        if (type(item["measure_index"]) is not int or item["measure_index"] < 2
                or type(item["concert_fifths"]) is not int or not -7 <= item["concert_fifths"] <= 7
                or type(item["mode"]) is not str or type(item["minor_policy"]) is not str
                or item["mode"] not in {"major", "minor"} or item["minor_policy"] not in {"natural", "harmonic", "melodic"}
                or item["mode"] == "major" and item["minor_policy"] != "natural"):
            raise ValueError("GRAMMAR_KEY_CHANGE_VALUE")
        canonical.append(item)
    if len({c["measure_index"] for c in canonical}) != len(canonical):
        raise ValueError("GRAMMAR_DUPLICATE_KEY_CHANGE")
    if extended(row) and canonical != sorted(canonical,key=lambda c:c['measure_index']):
        raise ValueError('MODULATION_KEY_ORDER')
    row["key_changes"] = sorted(canonical, key=lambda c: c["measure_index"])
    if meter is not None:
        meter = tuple(meter)
        if meter not in METERS or groups is not None and sum(groups) != meter[0]:
            raise ValueError("GRAMMAR_METER_GROUPS")
        if row["meter_display"] == "common" and meter != (4, 4) or row["meter_display"] == "cut" and meter != (2, 2):
            raise ValueError("GRAMMAR_METER_DISPLAY")
        row["beat_groups"] = groups or ([3] * (meter[0] // 3) if meter[1] == 8 and meter[0] % 3 == 0
            else [2, 3] if meter == (5, 8) else [2, 2, 3] if meter == (7, 8) else [1] * meter[0])
        if pickup is not None and Fraction(*row["pickup_duration"]) >= Fraction(*meter):
            raise ValueError("GRAMMAR_PICKUP_NOT_SHORTER")
        if "rhythm:syncopation" in targets and len(row["beat_groups"]) < 2:
            raise ValueError("GRAMMAR_SYNCOPATION_NEEDS_INTERNAL_BEAT")
    if meter is not None and "mixed_tuplet" in row and Fraction(*row["mixed_tuplet"]["span"]) > Fraction(*meter):
        raise ValueError("MIXED_TUPLET_SPAN_EXCEEDS_MEASURE")
    if measure_count is not None:
        if any(c["measure_index"] > measure_count for c in canonical):
            raise ValueError("GRAMMAR_KEY_CHANGE_OUTSIDE_SCORE")
        # Mandatory packets are placed once each in active complete bars. The
        # finite capacity is checked before any renderer/native allocation.
        packets = len([t for t in targets if t != "relation:tie"])
        if packets > measure_count - bool(pickup):
            raise ValueError("GRAMMAR_REQUIRED_PACKET_BUDGET")
    if tonal:
        from score_data_generator.notation.tonal_context import grammar_scope
        grammar_scope(row, family=family, meter=meter, measures=measure_count, fifths=fifths)
    if "state_context" in row:
        if tonal:
            from score_data_generator.notation.state_context import normalize
            row["state_context"] = normalize(row["state_context"])
        else:
            from score_data_generator.notation.state_context import grammar_scope
            row["state_context"] = grammar_scope(row, family=family, meter=meter, measures=measure_count, fifths=fifths,
                **({"phrase_distribution": music_context["phrase_distribution"]} if music_context and "phrase_distribution" in music_context else {}))
    if "part_rhythm_plan" in row:
        from score_data_generator.notation.part_rhythm import normalize_plan, require
        from score_data_generator.notation.beat_repeats import selected_v2
        beat_policy = (music_context or {}).get("beat_repeats")
        beat_chain = selected_v2(beat_policy)
        require(family in {None, "ensemble_score_bounded"}
            and not set(row).intersection({"continuity", "meter_timeline", "mixed_tuplet", "nested_tuplet", "tuplet_presentation"})
            and row["style"] == "naturalistic" and (tonal or row["mode"] == "major" and row["minor_policy"] == "natural")
            and row["meter_display"] == "numeric" and not row["rhythm_targets"]
            and row["pickup_duration"] is None and (not row["key_changes"] or "state_context" in row or tonal) and row["midbar_clef"] is False
            and (meter is None or tuple(meter) in ({(2, 4), (3, 4), (4, 4), (6, 8)} if beat_chain else {(4, 4), (6, 8)})), "GRAMMAR_SCOPE")
        row["part_rhythm_plan"] = normalize_plan(row["part_rhythm_plan"], measure_count=measure_count,
            group_count=len(row["beat_groups"]) if row["beat_groups"] else None, beat_repeats=beat_policy)
    if "phrase_variation" in row:
        from score_data_generator.notation.phrase_variation import normalize
        row["phrase_variation"] = normalize(row["phrase_variation"])
        if (family not in {None, "piano_grand_staff", "ensemble_score_bounded"}
                or measure_count is not None and measure_count != 8
                or any(k in row for k in ("continuity", "meter_timeline", "mixed_tuplet", "nested_tuplet"))
                or row["mode"] != "major" and not tonal or row["pickup_duration"] is not None
                or row["key_changes"] and "state_context" not in row and not tonal or row["midbar_clef"]):
            raise ValueError("PHRASE_VARIATION_GRAMMAR_SCOPE")
    all_keys = ([fifths] if fifths is not None else []) + [c["concert_fifths"] for c in canonical]
    if family == "ensemble_score_bounded" and any(k > 5 for k in all_keys):
        raise ValueError("GRAMMAR_WRITTEN_KEY_TRANSPOSITION_RANGE")
    return row


def typed_grammar(intent, *, source_seed=None):
    value = intent.get("grammar")
    if value is None:
        return None
    if "metric_rhythm" in value:
        from score_data_generator.core.grammar import decode_metric_policy
        from score_data_generator.notation.metric_rhythm import pickup_selected, pickup_duration_from_grammar
        if pickup_selected(value):
            from score_data_generator.core.wire import rational
            value = {**value, "pickup_duration": rational(pickup_duration_from_grammar(value))}
        return decode_metric_policy(value)
    if value.get("part_rhythm_plan", {}).get("policy_id") == "part-rhythm-cells-v2":
        from score_data_generator.notation.part_rhythm import resolve_auto
        value = {**value, "part_rhythm_plan": resolve_auto(source_seed=source_seed,
            phrase_variation=value["phrase_variation"],
            part_ids=[p["part_id"] for p in intent["instrumentation"]["parts"]],
            meter=(intent["meter_count"], intent["meter_unit"]), measure_count=intent["measure_count"],
            silence_windows=value['part_rhythm_plan'].get('silence_windows'),
            phrase_distribution=intent.get('phrase_distribution'), repeat_policy=intent.get('measure_repeats'))}
    policy = GrammarPolicy(value["policy_id"], value["style"], value["mode"], value["minor_policy"],
        tuple(value["beat_groups"]), value["meter_display"], tuple(value["rhythm_targets"]),
        Fraction(*value["pickup_duration"]) if value["pickup_duration"] else None,
        tuple(GrammarKeyChange(**c) for c in value["key_changes"]), value["midbar_clef"])
    if "part_rhythm_plan" in value:
        from score_data_generator.core.grammar import PartRhythmGrammarPolicy
        from score_data_generator.core.part_rhythm import PartRhythmPlan, AutomaticPartRhythmPlan, SilentAutomaticPartRhythmPlan
        from score_data_generator.core.wire import _wire_value
        policy = PartRhythmGrammarPolicy(**{k: getattr(policy, k) for k in GrammarPolicy.__dataclass_fields__},
            part_rhythm_plan=_wire_value(SilentAutomaticPartRhythmPlan if 'silence_windows' in value['part_rhythm_plan'] else AutomaticPartRhythmPlan if "selection_seed" in value["part_rhythm_plan"] else PartRhythmPlan, value["part_rhythm_plan"], "grammar.part_rhythm_plan"))
    if "meter_timeline" in value:
        from score_data_generator.core.grammar import MeterChange, MeterTimelinePolicy, MeterTimelineGrammarPolicy
        from score_data_generator.core.grammar import (GroupedMeterChange,
            GroupedMeterTimelinePolicy, GroupedMeterTimelineGrammarPolicy)
        from score_data_generator.notation.meter_timeline import selected
        timeline = value["meter_timeline"]
        if selected(timeline):
            policy = GroupedMeterTimelineGrammarPolicy(**{k: getattr(policy, k) for k in GrammarPolicy.__dataclass_fields__},
                meter_timeline=GroupedMeterTimelinePolicy(timeline["policy_id"],
                    tuple(GroupedMeterChange(c["measure_index"], tuple(c["meter"]), tuple(c["beat_groups"]))
                          for c in timeline["changes"])))
        else:
            policy = MeterTimelineGrammarPolicy(**{k: getattr(policy, k) for k in GrammarPolicy.__dataclass_fields__},
                meter_timeline=MeterTimelinePolicy(timeline["policy_id"],
                    tuple(MeterChange(c["measure_index"], tuple(c["meter"])) for c in timeline["changes"])))
    if "tuplet_presentation" in value:
        from dataclasses import asdict
        from score_data_generator.core.grammar import PresentedGrammarPolicy, TupletPresentation
        policy = PresentedGrammarPolicy(**{k: getattr(policy, k) for k in GrammarPolicy.__dataclass_fields__},
            tuplet_presentation=TupletPresentation(**value["tuplet_presentation"]))
    if "mixed_tuplet" in value:
        from score_data_generator.core.grammar import MixedGrammarPolicy
        from score_data_generator.core.mixed_tuplets import MixedTupletPolicy
        mixed = value["mixed_tuplet"]
        policy = MixedGrammarPolicy(**{k: getattr(policy, k) for k in PresentedGrammarPolicy.__dataclass_fields__},
            mixed_tuplet=MixedTupletPolicy(mixed["policy_id"], Fraction(*mixed["span"]), mixed["pattern"]))
    if "nested_tuplet" in value:
        from score_data_generator.core.grammar import NestedGrammarPolicy
        from score_data_generator.core.nested_tuplets import NestedTupletPolicy
        nested = value["nested_tuplet"]
        policy = NestedGrammarPolicy(**{k: getattr(policy, k) for k in PresentedGrammarPolicy.__dataclass_fields__},
            nested_tuplet=NestedTupletPolicy(nested["policy_id"], tuple(nested["outer_ratio"]),
                tuple(nested["inner_ratio"]), nested["inner_slot"], nested["pattern"]))
    if "continuity" in value:
        from score_data_generator.core.grammar import ContinuityGrammarPolicy, MeterContinuityGrammarPolicy
        from score_data_generator.core.grammar import GroupedMeterContinuityGrammarPolicy
        from score_data_generator.core.continuity import ContinuityPolicy
        from score_data_generator.notation.meter_timeline import selected
        cls = GroupedMeterContinuityGrammarPolicy if selected(value) else (
            MeterContinuityGrammarPolicy if "meter_timeline" in value else ContinuityGrammarPolicy)
        policy = cls(**{k: getattr(policy, k) for k in GrammarPolicy.__dataclass_fields__},
            **({"meter_timeline": policy.meter_timeline} if "meter_timeline" in value else {}),
            continuity=ContinuityPolicy(**value["continuity"]))
    if "phrase_variation" in value:
        from score_data_generator.core.grammar import (PhraseVariationSelection, PhraseGrammarPolicy,
            PhrasePresentedGrammarPolicy, PhrasePartRhythmGrammarPolicy)
        cls = PhrasePartRhythmGrammarPolicy if "part_rhythm_plan" in value else (
            PhrasePresentedGrammarPolicy if "tuplet_presentation" in value else PhraseGrammarPolicy)
        policy = cls(**{k: getattr(policy, k) for k in type(policy).__dataclass_fields__},
            phrase_variation=PhraseVariationSelection(**value["phrase_variation"]))
    if "state_context" in value:
        from score_data_generator.core.grammar import with_state_context
        policy = with_state_context(policy, value["state_context"])
    if "tonal_context" in value:
        from dataclasses import replace
        from score_data_generator.core.grammar import TonalContext
        from score_data_generator.core.wire import _wire_value
        policy = replace(policy, tonal_context=_wire_value(TonalContext,value['tonal_context'],'grammar.tonal_context'))
    return policy


def algorithms_for_grammar(algorithms, parents):
    if not any("grammar" in p.get("intent", {}) for p in parents):
        return algorithms
    result = {**algorithms, "musical_grammar": GRAMMAR_POLICY}
    if any(p.get("intent", {}).get("grammar", {}).get("tuplet_presentation") is not None
            or set(p.get("intent", {}).get("grammar", {}).get("rhythm_targets", ())) & {"rhythm:tuplet_9_8", "rhythm:tuplet_7_4"}
            for p in parents):
        result["tuplet_policy"] = "complete-quarter-tuplets-3-5-6-7-9-v1"
    if any("grammar" in p.get("intent", {}) and p["intent"].get("notation", {}).get("joints") for p in parents):
        result["planned_piano_joint"] = "half_bar_piano_joint_cells_v1"
    if any("mixed_tuplet" in p.get("intent", {}).get("grammar", {}) for p in parents):
        result["mixed_tuplet_policy"] = "mixed-duration-tuplet-cells-v1"
    if any("nested_tuplet" in p.get("intent", {}).get("grammar", {}) for p in parents):
        result["nested_tuplet_policy"] = "nested-tuplet-cells-depth2-v1"
    if any("continuity" in p.get("intent", {}).get("grammar", {}) for p in parents):
        from score_data_generator.notation.phrase_continuity import POLICY, METERED_POLICY, GROUPED_POLICY
        result["phrase_continuity"] = GROUPED_POLICY if any(
            p.get("intent", {}).get("grammar", {}).get("continuity", {}).get("policy_id") == GROUPED_POLICY
            for p in parents) else METERED_POLICY if any(
            p.get("intent", {}).get("grammar", {}).get("continuity", {}).get("policy_id") == METERED_POLICY
            for p in parents) else POLICY
    if any("meter_timeline" in p.get("intent", {}).get("grammar", {}) for p in parents):
        from score_data_generator.notation.meter_timeline import POLICY, GROUPED_POLICY, selected
        result["meter_timeline"] = GROUPED_POLICY if any(selected(p.get("intent", {})) for p in parents) else POLICY
    return result


def grammar_targets(value, meter, fifths):
    return ["music:grammar_plan", "mode:" + value["mode"], f"key_fifths:{fifths}",
        f"meter:{meter[0]}/{meter[1]}", "meter_display:" + value["meter_display"],
        "meter_group:" + "+".join(map(str, value["beat_groups"])) + f"/{meter[1]}",
        *(["minor_policy:" + value["minor_policy"]] if value["mode"] == "minor" else []),
        *value["rhythm_targets"], *(["rhythm:pickup"] if value["pickup_duration"] else []),
        *(["state:key_change"] if value["key_changes"] else []),
        *(["state:midbar_clef"] if value["midbar_clef"] else []),
        *(["state:bar_meter_timeline"] if "meter_timeline" in value else []),
        *(["state:pitched_context"] if "state_context" in value else [])]
