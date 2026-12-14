"""Measured Core-v2 target evidence; requested flags never count as observed.

Metrical notes, grace leaves, unique ledger ink and physical note/ink links
remain separate. A parent earns an accepted feature only when every selected
font has independently validated its actual final-SVG truth.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from dataclasses import asdict
from fractions import Fraction
from score_data_generator.contracts import canonical_sha256
from score_data_generator.core.navigation import navigation_ids, navigation_for_profile, playback_traversal
from score_data_generator.core.notation import active_state, notation_context, signature_alter
from score_data_generator.core.wire import rational
from score_data_generator.geometry.pitch_alignment import expected_staff_step
from score_data_generator.planning.allocator import requested_targets


def written_midi(pitch):
    return 12 * (pitch.octave + 1) + {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[pitch.step] + pitch.alter


def pitch_bin(value):
    return "below_C3" if value < 48 else "C3_B3" if value < 60 else "C4_B4" if value < 72 else "C5_B5" if value < 84 else "C6_B6" if value < 96 else "C7_plus"


def written_bin(pitch):
    # Register names are notation spelling, not enharmonic MIDI bins: B#5
    # remains in the written fifth octave, whereas Cb6 is in the sixth.
    return "below_C3" if pitch.octave < 3 else "C3_B3" if pitch.octave == 3 else "C4_B4" if pitch.octave == 4 else "C5_B5" if pitch.octave == 5 else "C6_B6" if pitch.octave == 6 else "C7_plus"


def semantic_breadth(score):
    if score.profile.is_percussion:
        from .percussion_observed import semantic_percussion
        return semantic_percussion(score)
    features, registers = set(), defaultdict(list)
    tonal_witnesses = defaultdict(set)
    previous_pitch = {}
    for state in score.state_timeline:
        features |= {f"key_fifths:{state.concert_key_fifths}", "mode:" + state.key_mode,
            f"meter:{state.meter_count}/{state.meter_unit}", "meter_display:" + state.meter_display,
            "meter_group:" + "+".join(map(str, state.beat_groups)) + "/" + str(state.meter_unit)}
        if state.onset:
            features.add("state:midbar_clef")
    for staff in score.staves:
        states = [s for s in score.state_timeline if s.staff_id == staff.staff_id]
        if len({s.key_fifths for s in states}) > 1:
            features.add("state:key_change")
    ordered_events = sorted(score.events, key=lambda e: (e.measure_index, e.onset, e.voice_id, e.event_id))
    for event in ordered_events:
        if getattr(event, "sound_kind", "pitched") == "unpitched":
            continue
        context = notation_context(score, event)
        state = active_state(score, event.display_staff_id, event.measure_index, event.onset)
        if event.notes and state.key_mode == "minor":
            pitch = event.notes[0].written_pitch
            degree = (pitch.diatonic - (4 * state.key_fifths + 5)) % 7
            signature = signature_alter(pitch.step, state.key_fifths)
            prior = previous_pitch.get(event.voice_id)
            if degree in {5, 6}:
                if state.minor_policy == "natural" and pitch.alter == signature:
                    tonal_witnesses["natural"].add("unraised_sixth_or_seventh")
                if state.minor_policy == "harmonic" and degree == 6 and pitch.alter == signature + 1:
                    tonal_witnesses["harmonic"].add("raised_leading_tone")
                if state.minor_policy == "melodic" and prior is not None:
                    if pitch.diatonic > prior and pitch.alter == signature + 1:
                        tonal_witnesses["melodic"].add("raised_ascending_sixth_or_seventh")
                    if pitch.diatonic < prior and pitch.alter == signature:
                        tonal_witnesses["melodic"].add("natural_descending_sixth_or_seventh")
        if event.notes:
            previous_pitch[event.voice_id] = event.notes[0].written_pitch.diatonic
        for note in event.notes:
            registers[event.voice_id].append({"note_id": note.note_id, "event_id": event.event_id,
                "measure_index": event.measure_index, "onset": rational(event.onset),
                "written_pitch": asdict(note.written_pitch), "written_midi": written_midi(note.written_pitch),
                "sounding_midi": note.sounding_midi, "written_bin": written_bin(note.written_pitch),
                "sounding_bin": pitch_bin(note.sounding_midi),
                "display_staff_id": event.display_staff_id, "clef": context["clef_shape"] + str(context["clef_line"]),
                "expected_staff_step": expected_staff_step(asdict(note.written_pitch), context)})
            if note.written_pitch.alter in {-2, 2}:
                features.add("accidental:double_sharp" if note.written_pitch.alter == 2 else "accidental:double_flat")
            if note.accidental_display == "cautionary":
                features.add("accidental:cautionary")
        if event.notated_duration.dots == 2:
            features.add("rhythm:dots_2")
        if score.musical is not None and score.musical.grammar_plan is not None and event.notated_duration.base in {32, 64}:
            features.add("rhythm:base_" + str(event.notated_duration.base))
        # Crossing an internal declared beat boundary is a notated syncopation,
        # not merely an offbeat attack or a descriptive scenario label.
        boundaries, cursor = [], Fraction(0)
        for group in state.beat_groups[:-1]:
            cursor += Fraction(group, state.meter_unit)
            boundaries.append(cursor)
        if event.kind != "rest" and event.onset not in {Fraction(0), *boundaries} and any(event.onset < b < event.onset + event.duration for b in boundaries):
            features.add("rhythm:syncopation")
    if any(m.duration < m.nominal_duration for m in score.measures):
        features.add("rhythm:pickup")
    for relation in score.relations:
        features.add("relation:" + relation.kind)
        if relation.kind == "tuplet":
            features.add("rhythm:tuplet_" + "_".join(map(str, relation.ratio)))
        if relation.kind == "ottava":
            features.add("ottava:" + ("up" if int(relation.value) > 0 else "down"))
        if relation.kind == "beam":
            members = [e for e in score.events if e.event_id in relation.event_ids]
            if len({e.display_staff_id for e in members}) > 1:
                features.add("cross_staff:beam")
    features.update(f"{c.kind}:{c.value}" for c in score.notation_controls)
    if (score.musical is not None and score.musical.notation is not None
            and score.musical.notation.combination_policy is not None
            and score.musical.pedal_timeline is not None):
        from score_data_generator.dataset.pedal_timeline import validate_pedal_source
        validate_pedal_source(score.as_mapping())
        features.add("pedal:span")
    if score.grace_groups:
        features.add("grace:before")
    for profile in ("basic_repeat", "combined_repeat", "ending", "dc_al_fine", "ds_al_coda"):
        try:
            if score.navigation == navigation_for_profile(profile, score.score_id, len(score.measures)):
                features |= {"navigation:any", "navigation:" + profile}
        except ValueError:
            continue
    for voice_id, notes in registers.items():
        for side in ("upper", "lower"):
            relevant = [n for n in notes if (n["expected_staff_step"] >= 6 and n["written_pitch"]["octave"] >= 6
                if side == "upper" else n["expected_staff_step"] <= -6)]
            event_ids = {n["event_id"] for n in relevant}
            length = current = 0
            for event in ordered_events:
                if event.voice_id != voice_id:
                    continue
                current = current + 1 if event.event_id in event_ids and event.notes else 0
                length = max(length, current)
            if len(relevant) >= 6 and length >= 4:
                features.add("register:" + side)
                if side == "upper" and any(n["written_pitch"] == {"step": "c", "octave": 7, "alter": 0} for n in relevant):
                    features.add("register:reach_c7")
    rows = [r for values in registers.values() for r in values]
    for policy, needed in {"natural": {"unraised_sixth_or_seventh"},
            "harmonic": {"raised_leading_tone"}, "melodic": {
                "raised_ascending_sixth_or_seventh", "natural_descending_sixth_or_seventh"}}.items():
        if needed <= tonal_witnesses[policy]:
            features.add("minor_policy:" + policy)
    return {"feature_keys": sorted(features), "notes_by_voice": dict(registers),
        "tonal_witnesses": {k: sorted(v) for k, v in sorted(tonal_witnesses.items())},
        "written_bins": dict(sorted(Counter(r["written_bin"] for r in rows).items())),
        "sounding_bins": dict(sorted(Counter(r["sounding_bin"] for r in rows).items())),
        "written_min": min((r["written_midi"] for r in rows), default=None),
        "written_max": max((r["written_midi"] for r in rows), default=None),
        "sounding_min": min((r["sounding_midi"] for r in rows), default=None),
        "sounding_max": max((r["sounding_midi"] for r in rows), default=None),
        "metrical_note_count": len(rows), "grace_note_count": sum(len(g.notes) for g in score.grace_groups),
        "chord_cardinalities": sorted({len(e.notes) for e in score.events if e.kind == "chord"}),
        "rest_bases": sorted({e.notated_duration.base for e in score.events if e.kind == "rest"}),
        "grace_group_sizes": sorted({len(g.notes) for g in score.grace_groups}),
        "tremolo_strokes": sorted({c.strokes for c in score.notation_controls if c.strokes is not None}),
        "key_states": [dict(concert_fifths=s.concert_key_fifths, written_fifths=s.key_fifths,
            staff_id=s.staff_id, measure_index=s.measure_index, mode=s.key_mode, minor_policy=s.minor_policy,
            transposition_semitones=s.transposition_semitones) for s in score.state_timeline],
        "traversal": playback_traversal(score)}


def _actual_font(score, parent, semantic, pages):
    relations = [r for p in pages for r in p["visual_truth"]["relations"]]
    by_id = defaultdict(list)
    for relation in relations:
        if relation["fragments"]:
            by_id[relation["relation_id"]].append(relation)
    features = set(semantic["feature_keys"])
    features.difference_update(k for k in features.copy() if k.startswith(("navigation:", "register:")))
    # These semantic facts count only once all actual notes/states are aligned
    # by the shared page gates. New controls additionally require strict native
    # glyph, shape, value, source and endpoint validation for each identity.
    for control in score.notation_controls:
        rows = by_id[control.control_id]
        if not rows or any(r.get("actual_symbol_validation") != "PASSED" for r in rows):
            features.discard(f"{control.kind}:{control.value}")
    for relation in score.relations:
        if relation.relation_id not in by_id:
            features.discard("relation:" + relation.kind)
            if relation.kind == "tuplet":
                features.discard("rhythm:tuplet_" + "_".join(map(str, relation.ratio)))
            if relation.kind == "ottava":
                features.discard("ottava:" + ("up" if int(relation.value) > 0 else "down"))
            if relation.kind == "beam":
                features.discard("cross_staff:beam")
    if any(not by_id[g.group_id] for g in score.grace_groups):
        features.discard("grace:before")
    nav_ids = set(navigation_ids(score.navigation))
    nav_actual = bool(nav_ids) and nav_ids <= set(by_id) and all(
        r.get("actual_symbol_validation") == "PASSED" for i in nav_ids for r in by_id[i])
    nav_bound = score.navigation == navigation_for_profile(parent["intent"]["navigation"], score.score_id, len(score.measures))
    if nav_ids and nav_actual and nav_bound:
        nav = parent['intent']['navigation']
        features |= {"navigation:any", "navigation:" + (nav['policy_id'] if type(nav) is dict else nav)}
        if any(len({f["page_id"] for r in by_id[e.ending_id] for f in r["fragments"]}) > 1 for e in score.navigation.endings):
            features.add("navigation:cross_page_ending")
    linked = {r["tone_id"]: r for p in pages for r in p["staff_truth"]["ledger_alignment"]["note_links"]}
    register_checks = []
    for intent in parent["intent"]["registers"]:
        notes = semantic["notes_by_voice"].get(intent["voice_id"], [])
        in_range = bool(notes) and all(intent["written_min"] <= n["written_midi"] <= intent["written_max"]
            and intent["sounding_min"] <= n["sounding_midi"] <= intent["sounding_max"] for n in notes)
        side = intent["ledger_direction"]
        actual = [n for n in notes if n["note_id"] in linked and linked[n["note_id"]]["side"] == side
            and linked[n["note_id"]]["status"] == "PASSED"
            and (side != "upper" or n["written_pitch"]["octave"] >= 6)] if side != "none" else []
        # Require a phrase of successive metrical events, not grace duplication
        # or a solitary decorative outlier appended to ordinary low music.
        event_order = sorted((e for e in score.events if e.voice_id == intent["voice_id"]),
            key=lambda e: (e.measure_index, e.onset, e.event_id))
        target_events = {n["event_id"] for n in actual}
        longest = current = 0
        for event in event_order:
            current = current + 1 if event.event_id in target_events and event.notes else 0
            longest = max(longest, current)
        achieved = in_range and len(actual) >= intent["target_min_notes"] and (side == "none" or longest >= 4)
        register_checks.append({"voice_id": intent["voice_id"], "all_notes_in_planned_range": in_range,
            "direction": side, "actual_ledger_notes": len(actual), "longest_target_event_phrase": longest,
            "target_min_notes": intent["target_min_notes"], "status": "PASSED" if achieved else "FAILED"})
        if side != "none" and achieved:
            features.add("register:" + side)
        if side == "upper" and achieved and any(n["written_pitch"] == {"step": "c", "octave": 7, "alter": 0} for n in actual):
            features.add("register:reach_c7")
        # Observe qualifying ranges outside the deliberately assigned challenge
        # slots as well. Otherwise real high flute phrases would appear emitted
        # but falsely unaligned merely because their target flag was absent.
        for observed_side in ("upper", "lower"):
            witnessed = [n for n in notes if n["note_id"] in linked
                and linked[n["note_id"]]["status"] == "PASSED"
                and linked[n["note_id"]]["side"] == observed_side
                and (observed_side != "upper" or n["written_pitch"]["octave"] >= 6)]
            identities = {n["event_id"] for n in witnessed}
            length = consecutive = 0
            for event in event_order:
                consecutive = consecutive + 1 if event.notes and event.event_id in identities else 0
                length = max(length, consecutive)
            if in_range and len(witnessed) >= 6 and length >= 4:
                features.add("register:" + observed_side)
                if observed_side == "upper" and any(n["written_pitch"] == {"step": "c", "octave": 7, "alter": 0} for n in witnessed):
                    features.add("register:reach_c7")
    bins = Counter(r["side"] + ":" + r["observed_bin"] for r in linked.values())
    for key, count in bins.items():
        if count:
            features.add("ledger:" + key)
    systems = defaultdict(set)
    for page in pages:
        for obj in page["visual_truth"]["objects"]:
            if obj.get("measure_id"):
                systems[obj["system_id"]].add(obj["measure_id"])
    occupancy = Counter(map(len, systems.values()))
    if any(n > 1 for n in occupancy):
        features.add("layout:multi_measure_system")
    fragment_counts = Counter()
    for r in relations:
        fragment_counts[r.get("notation_feature_key", "relation:" + r["kind"])] += len(r["fragments"])
    objects = [o for p in pages for o in p["visual_truth"]["objects"]]
    return {"feature_keys": sorted(features), "register_checks": register_checks,
        "actual_class_counts": dict(sorted(Counter(o["class_key"] for o in objects).items())),
        "actual_role_counts": dict(sorted(Counter(o.get("notation_role", "unspecified") for o in objects).items())),
        "ledger_note_bins": dict(sorted(bins.items())),
        "unique_ledger_ink": sum(p["staff_truth"]["ledger_alignment"]["summary"]["unique_ink_count"] for p in pages),
        "unique_pitched_ledger_ink": sum(p["staff_truth"]["ledger_alignment"]["summary"].get("unique_note_ink_count", 0) for p in pages),
        "unique_rest_support_ink": sum(p["staff_truth"]["ledger_alignment"]["summary"].get("unique_rest_support_ink_count", 0) for p in pages),
        "rest_ledger_links": sum(p["staff_truth"]["ledger_alignment"]["summary"].get("rest_link_count", 0) for p in pages),
        "note_ledger_links": sum(p["staff_truth"]["ledger_alignment"]["summary"]["note_link_count"] for p in pages),
        "relation_row_count": len(relations), "relation_fragment_counts": dict(sorted(fragment_counts.items())),
        "system_measure_counts": dict(sorted((str(k), v) for k, v in occupancy.items())),
        "navigation_actual": nav_actual, "navigation_relation_ids": sorted(nav_ids & set(by_id)),
        "actual_relation_ids": sorted(by_id)}


def observe_breadth(score, parent, pages_by_font, *, engravings=None):
    if score.profile.is_musical:
        from .musical_observed import observe_musical
        return observe_musical(score, parent, pages_by_font, engravings=engravings)
    if score.profile.is_grouped:
        from .grouped_observed import observe_grouped
        return observe_grouped(score, parent, pages_by_font)
    if score.profile.is_percussion:
        from .percussion_observed import observe_percussion
        return observe_percussion(score, parent, pages_by_font)
    semantic = semantic_breadth(score)
    fonts = {font: _actual_font(score, parent, semantic, pages_by_font[font]) for font in parent["fonts"]}
    accepted = set.intersection(*(set(row["feature_keys"]) for row in fonts.values()))
    requested = requested_targets(parent)
    missing = sorted(set(requested) - accepted)
    range_failures = [font + ":" + r["voice_id"] for font, row in fonts.items()
        for r in row["register_checks"] if r["status"] != "PASSED"]
    summary = {k: v for k, v in semantic.items() if k != "notes_by_voice"}
    summary["voice_registers"] = {voice: {"metrical_notes": len(notes),
        "written_min": min(n["written_midi"] for n in notes), "written_max": max(n["written_midi"] for n in notes),
        "sounding_min": min(n["sounding_midi"] for n in notes), "sounding_max": max(n["sounding_midi"] for n in notes),
        "written_bins": dict(sorted(Counter(n["written_bin"] for n in notes).items())),
        "sounding_bins": dict(sorted(Counter(n["sounding_bin"] for n in notes).items())),
        "clefs": sorted({n["clef"] for n in notes})} for voice, notes in semantic["notes_by_voice"].items()}
    return {"schema_version": "omr_notation_breadth_core_v2", "semantic": summary, "fonts": fonts,
        "allocation": {"complexity": parent["complexity"], "lane": parent["intent"]["lane"], "texture": parent["intent"]["texture"]},
        "requested_targets": requested, "accepted_feature_keys": sorted(accepted),
        "missing_targets": missing, "register_failures": range_failures,
        "status": "PASSED" if not missing and not range_failures else "FAILED",
        "basis": "validated_semantics_and_actual_selected_font_alignment", "training_admitted": False}


def validate_breadth_binding(metadata, parent):
    """Bind actual accepted notation to immutable source and print requirements."""
    if "intent" not in parent:
        return
    from score_data_generator.planning.allocator import requested_targets
    from score_data_generator.notation.document_presentation import print_required_targets
    from score_data_generator.filesystem.safety import IntegrityError
    declared = requested_targets(parent)
    required = print_required_targets(declared, parent["intent"].get("page_layout"),
        parent["intent"].get("time_controls"))
    breadth = metadata.get("breadth", {})
    hidden = set(declared) - set(required)
    if (breadth.get("status") != "PASSED" or breadth.get("missing_targets") != []
            or breadth.get("register_failures") != []
            or breadth.get("requested_targets") != required
            or not set(required) <= set(breadth.get("accepted_feature_keys", ()))
            or bool(set(breadth.get("source_only_targets", ())) - hidden)
            or required != declared and (breadth.get("source_requested_targets") != declared
                or breadth.get("source_only_targets") != sorted(set(declared) - set(required))
                or breadth.get("source_only_target_state") != "SOURCE_ONLY_NOT_PRINTED"
                or bool(hidden & set(breadth.get("accepted_feature_keys", ())))
                or any(hidden & set(row.get("feature_keys", ()))
                    for row in breadth.get("fonts", {}).values()))
            or metadata.get("quality", {}).get("validated_breadth_sha256") != canonical_sha256(breadth)):
        raise IntegrityError("PREPUBLICATION_NOTATION_TARGET_BINDING_MISMATCH")


def _printed_quota_projection(outcomes, quotas, plan_parents):
    from score_data_generator.planning.allocator import requested_targets
    from score_data_generator.notation.document_presentation import print_required_targets
    from score_data_generator.filesystem.safety import IntegrityError
    if plan_parents is None:
        return None
    planned = {p["score_id"]: p for p in plan_parents}
    if len(planned) != len(plan_parents):
        raise IntegrityError("COVERAGE_PRINT_PROJECTION_DUPLICATE_PARENT")
    visible, hidden = defaultdict(list), defaultdict(list)
    for identity, parent in planned.items():
        declared = requested_targets(parent) if "intent" in parent else []
        required = print_required_targets(declared, parent.get("intent", {}).get("page_layout"),
            parent.get("intent", {}).get("time_controls"))
        for target in set(required):
            visible[target].append(identity)
        for target in set(declared) - set(required):
            hidden[target].append(identity)
    if not hidden:
        # No projection is added to historical results. A claimed exemption
        # must still be bound to an actual immutable selection before returning.
        for identity, outcome in outcomes.items():
            if outcome["status"] == "PASSED" and outcome["metadata"]["breadth"].get("source_only_targets"):
                if identity not in planned:
                    raise IntegrityError("COVERAGE_PRINT_PROJECTION_UNKNOWN_PARENT")
                validate_breadth_binding(outcome["metadata"], planned[identity])
        return None
    if not set(outcomes) <= set(planned):
        raise IntegrityError("COVERAGE_PRINT_PROJECTION_UNKNOWN_PARENT")
    for identity, outcome in outcomes.items():
        if outcome["status"] != "PASSED":
            continue
        parent = planned[identity]
        validate_breadth_binding(outcome["metadata"], parent)
        expected = sorted(target for target, ids in hidden.items() if identity in ids)
        if outcome["metadata"]["breadth"].get("source_only_targets", []) != expected:
            raise IntegrityError("COVERAGE_PRINT_PROJECTION_SOURCE_ONLY_BINDING")
    printed = dict(quotas)
    projection = {}
    for target, identities in sorted(hidden.items()):
        if target not in quotas:
            continue
        printed[target] = min(quotas[target], len(visible[target]))
        projection[target] = {"state": "SOURCE_ONLY_NOT_PRINTED", "source_quota": quotas[target],
            "print_quota": printed[target], "planned_parent_ids": sorted(identities),
            "accepted_parent_ids": sorted(identity for identity in identities
                if outcomes.get(identity, {}).get("status") == "PASSED"),
            "actual_printed_parents_in_source_only_subset": 0}
    return printed, projection


def breadth_coverage(outcomes, quotas, *, plan_parents=None):
    parents = {i: r["metadata"] for i, r in outcomes.items() if r["status"] == "PASSED"}
    counts = Counter(k for p in parents.values() for k in p["breadth"]["accepted_feature_keys"])
    projected = _printed_quota_projection(outcomes, quotas, plan_parents)
    printed_quotas = quotas if projected is None else projected[0]
    debt = {k: {"required_parents": n, "accepted_parents": counts[k], "missing_parents": n-counts[k]}
            for k, n in sorted(printed_quotas.items()) if counts[k] < n}
    axes = defaultdict(Counter)
    for p in parents.values():
        axes["family_split"][p["music"]["family"] + ":" + p["split"]] += 1
        for name, value in p["breadth"].get("allocation", {}).items():
            axes["split_" + name][p["split"] + ":" + value] += 1
        for feature in p["breadth"]["accepted_feature_keys"]:
            axes["split_feature"][p["split"] + ":" + feature] += 1
        for font, row in p["breadth"]["fonts"].items():
            axes["font_split"][font + ":" + p["split"]] += 1
            for feature in row["feature_keys"]:
                axes["font_feature"][font + ":" + feature] += 1
    return {"status": "SATISFIED" if not debt else "DEBT_REMAINING", "parent_target_counts": dict(sorted(counts.items())),
        "target_quotas": quotas, "coverage_debt": debt,
        **({"printed_target_quotas": printed_quotas, "source_only_target_projection": projected[1]}
            if projected is not None else {}),
        "axes": {axis: dict(sorted(values.items())) for axis, values in axes.items()},
        "parent_details": {i: p["breadth"] for i, p in parents.items()},
        "feature_unit": "distinct_composition_parent_not_font_or_degradation"}
