"""Explicit notation policy on new musical sources, independent of wire age."""
from dataclasses import dataclass
from .notation_occurrences import NotationOccurrencePlan
from score_data_generator.notation.context_symbols import ContextSymbolPlan


POLICY = "musical-notation-v1"
COMMON_POLICY = "common-pitched-notation-v1"
PIANO_TARGETS = frozenset({"ottava:up", "ottava:down", "pedal:span", "relation:tie",
    "relation:slur", "cross_staff:beam", "tremolo_pair:measured", "glissando:straight",
    "arpeggio:down", *(f"fingering:{n}" for n in range(1, 6))})
JOINT_TARGETS = {
    "cross_staff_paired_tremolo_other_voice_slur": ("tremolo_pair:measured", "relation:slur"),
    "cross_staff_beam_paired_tremolo_other_voice_slur": ("cross_staff:beam", "tremolo_pair:measured", "relation:slur"),
}


@dataclass(frozen=True, slots=True)
class SpanEndpointSelection:
    policy_id: str
    voice_id: str
    start_onset: tuple[int, int]
    end_onset: tuple[int, int]
    start_leaf_index: int
    end_leaf_index: int

    def validate(self):
        from fractions import Fraction
        if (self.policy_id != "explicit-pitched-endpoints-v1" or type(self.voice_id) is not str
                or not self.voice_id or len(self.voice_id) > 128
                or any(type(n) is not int or n < 0 for n in (self.start_leaf_index, self.end_leaf_index))):
            raise ValueError("PITCHED_ENDPOINT_SELECTION_VALUE")
        for ratio in (self.start_onset, self.end_onset):
            if (type(ratio) is not tuple or len(ratio) != 2 or any(type(n) is not int for n in ratio)
                    or ratio[0] < 0 or ratio[1] <= 0
                    or (Fraction(*ratio).numerator, Fraction(*ratio).denominator) != ratio):
                raise ValueError("PITCHED_ENDPOINT_SELECTION_TIME")


@dataclass(frozen=True, slots=True)
class SpanRequest:
    target: str
    measure_span: int = 1
    start_measure: int | None = None
    direction: str | None = None
    label: str | None = None
    auxiliary_upper: str | None = None
    auxiliary_lower: str | None = None
    endpoint_selection: SpanEndpointSelection | None = None

    def validate(self, *, bounded_ottava=False):
        if (self.target not in ({"glissando:straight", "glissando:wavy", "ornament:trill_extender"}
                | ({"ottava:up", "ottava:down"} if bounded_ottava else set()))
                or type(self.measure_span) is not int or not 1 <= self.measure_span <= 4
                or self.start_measure is not None and (type(self.start_measure) is not int or not 1 <= self.start_measure <= 16)
                or self.direction not in {None, "up", "down"} or self.label not in {None, "gliss."}
                or self.auxiliary_upper not in {None, "natural", "sharp", "flat"}
                or self.auxiliary_lower not in {None, "natural", "sharp", "flat"}
                or self.auxiliary_upper is not None and self.auxiliary_lower is not None
                or self.target.startswith("glissando:") and (self.auxiliary_upper or self.auxiliary_lower)
                or self.target == "ornament:trill_extender" and (self.direction or self.label)):
            raise ValueError("UNSUPPORTED_PITCHED_SPAN_REQUEST")
        if self.endpoint_selection is not None:
            if (type(self.endpoint_selection) is not SpanEndpointSelection
                    or not self.target.startswith("glissando:") or self.start_measure is None):
                raise ValueError("PITCHED_ENDPOINT_SELECTION_SCOPE")
            self.endpoint_selection.validate()
            if self.measure_span == 1:
                from fractions import Fraction
                if Fraction(*self.endpoint_selection.start_onset) >= Fraction(*self.endpoint_selection.end_onset):
                    raise ValueError("PITCHED_ENDPOINT_SELECTION_ORDER")


def encode_span_request(span):
    from .wire import json_value
    value = json_value(span)
    if span.endpoint_selection is None:
        value.pop("endpoint_selection")
    return value


def span_request_from_mapping(value):
    from .wire import _wire_value
    if "endpoint_selection" not in value:
        return SpanRequest(**value)
    if value["endpoint_selection"] is None:
        raise ValueError("PITCHED_ENDPOINT_SELECTION_NULL")
    return SpanRequest(**{**value, "endpoint_selection": _wire_value(
        SpanEndpointSelection, value["endpoint_selection"], "span.endpoint_selection")})


@dataclass(frozen=True, slots=True)
class FingeringRequest:
    hands: tuple[str, ...] = ("right",)
    attachment: str = "chord_leaf"
    cross_staff: bool = False

    def validate(self):
        if (type(self.hands) is not tuple or not self.hands
                or self.hands != tuple(sorted(set(self.hands)))
                or not set(self.hands) <= {"left", "right"}
                or self.attachment not in {"note", "chord_leaf"} or type(self.cross_staff) is not bool):
            raise ValueError("UNSUPPORTED_FINGERING_REQUEST")


def common_targets():
    """Requestability comes from the same metadata used by composition/support."""
    from score_data_generator.notation.registry import control_vocabulary
    return PIANO_TARGETS | {spec.feature_key for spec in control_vocabulary(
        include_percussion=True, include_piano_marks=True, include_opt_in=True) if spec.common_request}


def target_scope(target):
    from score_data_generator.notation.registry import control_spec
    if target.startswith(("ottava:", "cross_staff:", "tremolo_pair:")):
        return "piano_grand_staff"
    if target.startswith("relation:"):
        return "pitched"
    return control_spec(*target.split(":", 1)).request_scope


@dataclass(frozen=True, slots=True)
class ExpressionAnchor:
    voice_role: str
    measure_index: int
    event_selector: str


@dataclass(frozen=True, slots=True)
class ExpressionPoint:
    id: str
    target: str
    anchor: ExpressionAnchor


@dataclass(frozen=True, slots=True)
class ExpressionHairpin:
    id: str
    target: str
    start: ExpressionAnchor
    end: ExpressionAnchor


@dataclass(frozen=True, slots=True)
class ExpressionPlan:
    policy_id: str
    points: tuple[ExpressionPoint, ...]
    hairpins: tuple[ExpressionHairpin, ...]

    def validate(self, targets, *, measure_count=8):
        from .wire import json_value
        from score_data_generator.notation.expression_plan import normalize_plan
        part_aware = self.policy_id == "anchored-expression-plan-v2"
        point, hairpin, anchor = ((PartExpressionPoint, PartExpressionHairpin, PartExpressionAnchor) if part_aware else (ExpressionPoint, ExpressionHairpin, ExpressionAnchor))
        if (type(self.points) is not tuple or type(self.hairpins) is not tuple
                or any(type(row) is not point or type(row.anchor) is not anchor for row in self.points)
                or any(type(row) is not hairpin or type(row.start) is not anchor
                    or type(row.end) is not anchor for row in self.hairpins)):
            raise ValueError("EXPRESSION_PLAN_TYPED_OCCURRENCES")
        value = json_value(self)
        if normalize_plan(value, targets, measure_count=measure_count) != value:
            raise ValueError("NONCANONICAL_EXPRESSION_PLAN")


@dataclass(frozen=True, slots=True)
class PartExpressionAnchor(ExpressionAnchor):
    part_id: str


@dataclass(frozen=True, slots=True)
class PartExpressionPoint(ExpressionPoint):
    anchor: PartExpressionAnchor


@dataclass(frozen=True, slots=True)
class PartExpressionHairpin(ExpressionHairpin):
    start: PartExpressionAnchor
    end: PartExpressionAnchor


@dataclass(frozen=True, slots=True)
class PartExpressionPlan(ExpressionPlan):
    points: tuple[PartExpressionPoint, ...]
    hairpins: tuple[PartExpressionHairpin, ...]


@dataclass(frozen=True, slots=True)
class ContextExpressionPlan(ExpressionPlan):
    density: str
    technique_targets: tuple[str, ...]


def decode_expression_plan(value):
    from .wire import _wire_value
    from score_data_generator.notation.expression_plan import CONTEXT_POLICIES
    cls = (ContextExpressionPlan if type(value) is dict and value.get('policy_id') in CONTEXT_POLICIES
        else PartExpressionPlan if type(value) is dict and value.get("policy_id") == "anchored-expression-plan-v2" else ExpressionPlan)
    return _wire_value(cls, value, "notation.expression_plan")


@dataclass(frozen=True, slots=True)
class NotationCombination:
    policy_id: str


@dataclass(frozen=True, slots=True)
class PhraseGraceSelection:
    policy_id: str
    measure_index: int

    def validate(self):
        from .wire import json_value
        from score_data_generator.notation.span_context import normalize_grace_selection
        normalize_grace_selection(json_value(self))


@dataclass(frozen=True, slots=True)
class MusicalNotation:
    targets: tuple[str, ...] = ()
    joints: tuple[str, ...] = ()
    policy_id: str = POLICY
    spans: tuple[SpanRequest, ...] = ()
    fingering: FingeringRequest | None = None
    attachments: tuple[tuple[str, str], ...] = ()
    expression_plan: ExpressionPlan | None = None
    combination_policy: NotationCombination | None = None
    grace_selection: PhraseGraceSelection | None = None
    occurrence_plan: NotationOccurrencePlan | None = None
    symbol_plan: ContextSymbolPlan | None = None

    def validate(self, *, measure_count=8):
        if self.occurrence_plan is not None and self.expression_plan is not None:
            from .wire import json_value
            from score_data_generator.notation.attachment_plan import check_selection
            if (type(self.occurrence_plan) is not NotationOccurrencePlan
                    or type(self.expression_plan) is not ContextExpressionPlan
                    or self.combination_policy is not None or self.grace_selection is not None
                    or self.symbol_plan is not None and type(self.symbol_plan) is not ContextSymbolPlan):
                raise ValueError('ATTACHMENT_PLAN_TYPED_CONTEXT')
            declaration = {'policy_id': self.policy_id, 'targets': list(self.targets),
                'joints': list(self.joints), 'spans': list(self.spans), 'fingering': self.fingering,
                'attachments': list(self.attachments), 'occurrence_plan': json_value(self.occurrence_plan),
                'expression_plan': json_value(self.expression_plan)}
            if self.symbol_plan is not None:
                declaration['symbol_plan'] = json_value(self.symbol_plan)
            check_selection(declaration, measure_count=measure_count)
            self.occurrence_plan.validate(tuple(sorted({row.target for row in self.occurrence_plan.occurrences})),
                measure_count=measure_count)
            if self.targets != tuple(sorted(set(self.targets))):
                raise ValueError('ATTACHMENT_PLAN_TARGET_ORDER')
            return
        if self.symbol_plan is not None:
            from .wire import json_value
            from score_data_generator.notation.context_symbols import normalize
            if type(self.symbol_plan) is not ContextSymbolPlan or self.occurrence_plan is not None or self.combination_policy is not None or self.grace_selection is not None or self.expression_plan is None:
                raise ValueError('CONTEXT_SYMBOL_SINGLE_AUTHORITY')
            normalize(json_value(self.symbol_plan))
        if self.occurrence_plan is not None:
            from .wire import json_value
            from score_data_generator.notation.occurrences import check_selection
            if type(self.occurrence_plan) is not NotationOccurrencePlan or self.expression_plan is not None or self.combination_policy is not None or self.grace_selection is not None:
                raise ValueError('NOTATION_OCCURRENCE_TYPED_CONTEXT')
            check_selection({'policy_id': self.policy_id, 'targets': list(self.targets),
                'joints': list(self.joints), 'spans': list(self.spans), 'fingering': self.fingering,
                'attachments': list(self.attachments), 'occurrence_plan': json_value(self.occurrence_plan)}, measure_count=measure_count)
            self.occurrence_plan.validate(tuple(sorted({r.target for r in self.occurrence_plan.occurrences})), measure_count=measure_count)
            for span in self.spans:
                span.validate()
            if self.targets != tuple(sorted(set(self.targets))):
                raise ValueError('NOTATION_OCCURRENCE_TARGET_ORDER')
            return
        planned_ottava = (self.combination_policy is not None
            and self.combination_policy.policy_id == 'planned-expression-ottava-v1')
        from score_data_generator.notation.expression_plan import RESOURCE_CONTEXT, RESOURCE_POINTS
        resource_targets = RESOURCE_POINTS if getattr(self.expression_plan,'policy_id',None) == RESOURCE_CONTEXT else set()
        if (self.policy_id not in {POLICY, COMMON_POLICY} or type(self.targets) is not tuple or type(self.joints) is not tuple
                or any(type(v) is not str for v in (*self.targets, *self.joints))
                or self.targets != tuple(sorted(set(self.targets))) or self.joints != tuple(sorted(set(self.joints)))
                or not set(self.targets) <= (common_targets() | resource_targets | {"hairpin:cres", "hairpin:dim"}
                    if self.policy_id == COMMON_POLICY and self.expression_plan is not None else
                    common_targets() if self.policy_id == COMMON_POLICY else PIANO_TARGETS)
                or not set(self.joints) <= set(JOINT_TARGETS)
                or any(not set(JOINT_TARGETS[key]) <= set(self.targets) for key in self.joints)):
            raise ValueError("INVALID_MUSICAL_NOTATION_POLICY")
        if self.combination_policy is not None:
            from .wire import json_value
            from score_data_generator.notation.span_context import check_selection
            if type(self.combination_policy) is not NotationCombination or self.expression_plan is not None and not planned_ottava:
                raise ValueError("PITCHED_SPAN_CONTEXT_TYPED_SELECTION")
            mapping = json_value(self)
            if not planned_ottava:
                mapping.pop("expression_plan")
            if self.grace_selection is None:
                mapping.pop("grace_selection")
            check_selection(mapping)
        if self.grace_selection is not None:
            if type(self.grace_selection) is not PhraseGraceSelection or self.combination_policy is None:
                raise ValueError("PHRASE_GRACE_SELECTION_CONTEXT")
            self.grace_selection.validate()
        if self.combination_policy is None and {"ottava:up", "ottava:down"} <= set(self.targets):
            raise ValueError("CONFLICTING_PIANO_OTTAVA_DIRECTIONS")
        if self.policy_id == POLICY:
            if self.spans or self.fingering is not None or self.attachments or self.expression_plan is not None or self.combination_policy is not None:
                raise ValueError("LEGACY_NOTATION_OPTIONS_FORBIDDEN")
            return
        if self.expression_plan is not None:
            if (type(self.expression_plan) not in {ExpressionPlan, PartExpressionPlan, ContextExpressionPlan} or self.joints or self.spans and not planned_ottava
                    or self.fingering is not None or self.attachments):
                raise ValueError("EXPRESSION_PLAN_NOTATION_OPTIONS")
            targets = tuple(t for t in self.targets if not t.startswith('ottava:')) if planned_ottava else self.targets
            self.expression_plan.validate(targets, measure_count=measure_count)
        if (type(self.spans) is not tuple or any(type(s) is not SpanRequest for s in self.spans)
                or tuple(s.target for s in self.spans) != tuple(sorted({s.target for s in self.spans}))
                or not {s.target for s in self.spans} <= set(self.targets)):
            raise ValueError("COMMON_NOTATION_SPAN_MEMBERSHIP")
        for span in self.spans:
            span.validate(bounded_ottava=self.combination_policy is not None)
        if self.fingering is not None:
            if type(self.fingering) is not FingeringRequest or not any(t.startswith("fingering:") for t in self.targets):
                raise ValueError("COMMON_NOTATION_FINGERING_MEMBERSHIP")
            self.fingering.validate()
        if (type(self.attachments) is not tuple or any(type(row) is not tuple or len(row) != 2 for row in self.attachments)
                or tuple(k for k, _ in self.attachments) != tuple(sorted({k for k, _ in self.attachments}))
                or not {k for k, _ in self.attachments} <= set(self.targets)):
            raise ValueError("COMMON_NOTATION_ATTACHMENT_MEMBERSHIP")
        from score_data_generator.notation.registry import control_spec
        for target, attachment in self.attachments:
            spec = control_spec(*target.split(":", 1))
            if spec.min_events != 1 or spec.max_events != 1 or attachment not in spec.attachments:
                raise ValueError("UNSUPPORTED_NOTATION_ATTACHMENT:" + target)


def encode_notation(value):
    from .wire import json_value
    if value.policy_id == POLICY:
        return {"targets": list(value.targets), "joints": list(value.joints), "policy_id": value.policy_id}
    result = json_value(value)
    result["spans"] = [encode_span_request(span) for span in value.spans]
    if value.expression_plan is None:
        result.pop("expression_plan")
    if value.combination_policy is None:
        result.pop("combination_policy")
    if value.grace_selection is None:
        result.pop("grace_selection")
    if value.occurrence_plan is None:
        result.pop('occurrence_plan')
    if value.symbol_plan is None:
        result.pop('symbol_plan')
    return result


def decode_notation(value, *, measure_count=8):
    from .wire import _wire_value
    if type(value) is dict and value.get("policy_id") == POLICY:
        if set(value) != {"targets", "joints", "policy_id"}:
            raise ValueError("LEGACY_NOTATION_WIRE_FIELDS")
        result = MusicalNotation(_wire_value(tuple[str, ...], value["targets"], "notation.targets"),
            _wire_value(tuple[str, ...], value["joints"], "notation.joints"))
    else:
        if type(value) is not dict or "expression_plan" in value and value["expression_plan"] is None:
            raise ValueError("MUSICAL_NOTATION_EXPRESSION_PLAN_WIRE")
        if "combination_policy" in value and value["combination_policy"] is None:
            raise ValueError("MUSICAL_NOTATION_COMBINATION_POLICY_WIRE")
        if "grace_selection" in value and value["grace_selection"] is None:
            raise ValueError("PHRASE_GRACE_SELECTION_NULL")
        if 'occurrence_plan' in value and value['occurrence_plan'] is None:
            raise ValueError('NOTATION_OCCURRENCE_NULL')
        if 'symbol_plan' in value and value['symbol_plan'] is None:
            raise ValueError('CONTEXT_SYMBOL_NULL')
        value = {"combination_policy": None, "grace_selection": None, "occurrence_plan": None, 'symbol_plan': None, **value}
        if type(value.get("spans")) is list:
            if any(type(s) is dict and "endpoint_selection" in s and s["endpoint_selection"] is None for s in value["spans"]):
                raise ValueError("PITCHED_ENDPOINT_SELECTION_NULL")
            value = {**value, "spans": [{"endpoint_selection": None, **s} if type(s) is dict else s for s in value["spans"]]}
        if "expression_plan" in value:
            from dataclasses import replace
            result = _wire_value(MusicalNotation, {**value, "expression_plan": None}, "notation")
            result = replace(result, expression_plan=decode_expression_plan(value["expression_plan"]))
        else:
            result = _wire_value(MusicalNotation, {"expression_plan": None, **value}, "notation")
    result.validate(measure_count=measure_count)
    return result
