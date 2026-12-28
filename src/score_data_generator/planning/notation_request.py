"""Small explicit request boundary for source notation and required joints."""
from dataclasses import asdict
from score_data_generator.core.musical_notation import (JOINT_TARGETS, MusicalNotation,
    COMMON_POLICY, POLICY, SpanRequest, FingeringRequest, NotationCombination, decode_expression_plan, target_scope,
    span_request_from_mapping, encode_span_request, PhraseGraceSelection)


def normalize_notation(value, family, *, measure_count=8):
    if type(value) is not dict:
        raise ValueError("MUSICAL_NOTATION_REQUEST_FIELDS")
    common = value.get("policy") == COMMON_POLICY
    if (set(value) - ({"targets", "joints", "policy", "spans", "fingering", "attachments", "expression_plan", "combination_policy", "grace_selection", "occurrence_plan", "symbol_plan"} if common else {"targets", "joints"})):
        raise ValueError("MUSICAL_NOTATION_REQUEST_FIELDS")
    rows = {"targets": value.get("targets", []), "joints": value.get("joints", [])}
    if any(type(items) is not list or any(type(item) is not str for item in items)
           or len(items) != len(set(items)) for items in rows.values()):
        raise ValueError("MUSICAL_NOTATION_REQUEST_LIST")
    if not set(rows["joints"]) <= set(JOINT_TARGETS):
        raise ValueError("UNSUPPORTED_REQUIRED_MUSICAL_JOINT")
    targets = set(rows["targets"])
    targets.update(t for joint in rows["joints"] for t in JOINT_TARGETS[joint])
    options = {}
    if common:
        spans = value.get("spans", [])
        if type(spans) is not list or any(type(row) is not dict or "target" not in row
                or set(row) - set(SpanRequest.__dataclass_fields__) for row in spans):
            raise ValueError("MUSICAL_NOTATION_SPAN_FIELDS")
        typed_spans = tuple(sorted((span_request_from_mapping(row) for row in spans), key=lambda row: row.target))
        # A selected span can use its bounded default; spelling all defaults in
        # the normalized request makes the immutable policy binding explicit.
        present = {s.target for s in typed_spans}
        typed_spans = tuple(sorted((*typed_spans, *(SpanRequest(target) for target in targets - present
            if target in {"glissando:straight", "glissando:wavy", "ornament:trill_extender"})), key=lambda row: row.target))
        fingering = value.get("fingering")
        if fingering is not None:
            if (type(fingering) is not dict or set(fingering) - set(FingeringRequest.__dataclass_fields__)
                    or type(fingering.get("hands", ["right"])) is not list
                    or any(type(hand) is not str for hand in fingering.get("hands", ["right"]))):
                raise ValueError("MUSICAL_NOTATION_FINGERING_FIELDS")
            fingering = FingeringRequest(**{**fingering, "hands": tuple(sorted(fingering.get("hands", ["right"])))})
        elif any(t.startswith("fingering:") for t in targets):
            fingering = FingeringRequest()
        attachments = value.get("attachments", {})
        if type(attachments) is not dict or any(type(k) is not str or type(v) is not str for k, v in attachments.items()):
            raise ValueError("MUSICAL_NOTATION_ATTACHMENT_FIELDS")
        options = dict(policy_id=COMMON_POLICY, spans=typed_spans, fingering=fingering, attachments=tuple(sorted(attachments.items())))
        if 'symbol_plan' in value:
            from score_data_generator.notation.context_symbols import ContextSymbolPlan, normalize
            from score_data_generator.core.wire import _wire_value
            options['symbol_plan'] = _wire_value(ContextSymbolPlan, normalize(value['symbol_plan']), 'notation.symbol_plan')
        if 'occurrence_plan' in value:
            from score_data_generator.core.notation_occurrences import NotationOccurrencePlan
            from score_data_generator.core.wire import _wire_value
            from score_data_generator.notation.occurrences import check_selection
            options['occurrence_plan'] = _wire_value(NotationOccurrencePlan,
                check_selection(value, measure_count=measure_count), 'notation.occurrence_plan')
        if "combination_policy" in value:
            from score_data_generator.notation.span_context import check_selection
            check_selection(value)
            options["combination_policy"] = NotationCombination(**value["combination_policy"])
        if "grace_selection" in value:
            from score_data_generator.notation.span_context import normalize_grace_selection
            options["grace_selection"] = PhraseGraceSelection(**normalize_grace_selection(value["grace_selection"]))
        if "expression_plan" in value:
            from score_data_generator.notation.expression_plan import normalize_plan
            from score_data_generator.core.wire import _wire_value
            from score_data_generator.notation.attachment_plan import expression_targets
            options["expression_plan"] = decode_expression_plan(normalize_plan(value["expression_plan"], expression_targets(value), measure_count=measure_count))
    result = MusicalNotation(tuple(sorted(targets)), tuple(sorted(rows["joints"])), **options)
    result.validate(measure_count=measure_count)
    if common:
        from .musical_request import MUSICAL_FAMILIES
        percussion = family in {'drumset', 'percussion_single_line'}
        explicit = result.occurrence_plan is not None
        if percussion:
            from score_data_generator.notation.occurrences import PERCUSSION_TARGETS
            if not explicit or not set(result.targets) <= PERCUSSION_TARGETS or result.spans:
                raise ValueError('PERCUSSION_OCCURRENCE_CAPABILITY_REQUIRED')
        if family not in (*MUSICAL_FAMILIES, "piano_grand_staff") and not percussion:
            raise ValueError("COMMON_NOTATION_REQUIRES_PITCHED_MUSICAL_TOPOLOGY")
        # A shared ensemble may contain an actual piano. This contextual
        # pedal is bound to that part by the plan/source owners, never by the
        # family name. Other piano-only marks keep their historical boundary.
        from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT
        part_pedal = (family == 'ensemble_score_bounded'
            and getattr(result.expression_plan, 'policy_id', None) == RESOURCE_CONTEXT)
        if family not in {"piano_vocal", "piano_grand_staff"} and (result.joints or any(target_scope(t) == "piano_grand_staff"
                and not (explicit and t.startswith('tremolo_pair:'))
                and not (part_pedal and t == 'pedal:span') for t in result.targets)):
            raise ValueError("NOTATION_TARGET_REQUIRES_PIANO_CAPABILITY")
        if any(target_scope(t) == "percussion" for t in result.targets):
            raise ValueError("NOTATION_TARGET_INAPPLICABLE_PITCHED_REQUEST")
        normalized = {"targets": list(result.targets), "joints": list(result.joints), "policy": COMMON_POLICY,
            "spans": [encode_span_request(s) for s in result.spans], "fingering": None if result.fingering is None else {
                **asdict(result.fingering), "hands": list(result.fingering.hands)}, "attachments": dict(result.attachments)}
        if result.expression_plan is not None:
            from score_data_generator.core.wire import json_value
            normalized["expression_plan"] = json_value(result.expression_plan)
        if result.combination_policy is not None:
            normalized["combination_policy"] = asdict(result.combination_policy)
        if result.grace_selection is not None:
            normalized["grace_selection"] = asdict(result.grace_selection)
        if result.symbol_plan is not None:
            from score_data_generator.core.wire import json_value
            normalized['symbol_plan'] = json_value(result.symbol_plan)
        if result.occurrence_plan is not None:
            from score_data_generator.core.wire import json_value
            normalized['occurrence_plan'] = json_value(result.occurrence_plan)
        return normalized
    if (result.targets or result.joints) and family != "piano_vocal":
        raise ValueError("MUSICAL_NOTATION_TARGET_REQUIRES_PIANO")
    return {"targets": list(result.targets), "joints": list(result.joints)}


def notation_for_intent(intent):
    value = intent.get("notation")
    if value is None:
        return None
    options = {}
    if value.get("policy") == COMMON_POLICY:
        finger = value["fingering"]
        options = {"policy_id": COMMON_POLICY, "spans": tuple(span_request_from_mapping(s) for s in value["spans"]),
            "fingering": None if finger is None else FingeringRequest(**{**finger, "hands": tuple(finger["hands"])}),
            "attachments": tuple(sorted(value["attachments"].items()))}
        if "expression_plan" in value:
            from score_data_generator.core.wire import _wire_value
            options["expression_plan"] = decode_expression_plan(value["expression_plan"])
        if "combination_policy" in value:
            options["combination_policy"] = NotationCombination(**value["combination_policy"])
        if "grace_selection" in value:
            options["grace_selection"] = PhraseGraceSelection(**value["grace_selection"])
        if 'symbol_plan' in value:
            from score_data_generator.notation.context_symbols import ContextSymbolPlan, normalize
            from score_data_generator.core.wire import _wire_value
            options['symbol_plan'] = _wire_value(ContextSymbolPlan, normalize(value['symbol_plan']), 'notation.symbol_plan')
        if 'occurrence_plan' in value:
            from score_data_generator.core.notation_occurrences import NotationOccurrencePlan
            from score_data_generator.core.wire import _wire_value
            options['occurrence_plan'] = _wire_value(NotationOccurrencePlan, value['occurrence_plan'], 'notation.occurrence_plan')
    result = MusicalNotation(tuple(value["targets"]), tuple(value["joints"]), **options)
    from score_data_generator.notation.sectional_form import selected_v2
    from score_data_generator.notation.beat_repeats import selected_v2 as beat_v2
    from score_data_generator.notation.rhythm_section import timed_band
    result.validate(measure_count=intent['measure_count'] if 'composition_strategy' in intent
        or selected_v2(intent) or beat_v2(intent.get('beat_repeats'))
        or timed_band(intent.get('rhythm_section')) else 8)
    return result


def algorithms_for_notation(algorithms, parents):
    # Composable parents declare their actual point stage themselves. A selected
    # sibling must not replace the common composer/tempo algorithms globally.
    if (any('composition' in parent.get('intent',{}) for parent in parents)
            and any('composition' not in parent.get('intent',{}) and
                'notation' in parent.get('intent',{}) for parent in parents)):
        raise ValueError('COMPOSABLE_AND_LEGACY_PARENTS_CANNOT_MIX')
    parents=[parent for parent in parents if 'composition' not in parent.get('intent',{})]
    if any('occurrence_plan' in parent.get('intent', {}).get('notation', {}) for parent in parents):
        return {**algorithms, 'composition': 'source-owned-notation-occurrences-v1',
            'mei': 'notation-occurrences-mei-v1', 'render': 'notation-occurrences-layout-v1',
            'visual_truth': 'notation-occurrences-truth-v1'}
    if any(parent.get("intent", {}).get("notation", {}).get("policy") == COMMON_POLICY for parent in parents):
        return {**algorithms, "composition": "common-pitched-notation-composition-v1",
            "mei": "source-owned-pitched-spans-expressions-mei-v1", "render": "qualified-pitched-notation-layout-v1",
            "visual_truth": "source-view-pitched-notation-truth-v1"}
    if not any("notation" in parent.get("intent", {}) for parent in parents):
        return dict(algorithms)
    return {**algorithms, "composition": "phrase-role-harmony-notation-v1",
        "mei": "source-owned-musical-notation-mei-v1", "render": "qualified-musical-notation-layout-v1",
        "visual_truth": "source-view-notation-joint-truth-v1"}
