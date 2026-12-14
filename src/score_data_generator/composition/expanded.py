"""Common Core-v2 assembly; no renderer, fixtures, files or reference reads."""
from score_data_generator.core.score import Score
from score_data_generator.core.score_features import NotationFeatures, ScoreProfile
from score_data_generator.composition.expanded_controls import add_controls, add_relations
from score_data_generator.composition.expanded_events import events_for_intent
from score_data_generator.composition.expanded_structure import layout, structure
from score_data_generator.composition.intent import validate_intent
from score_data_generator.core.navigation import navigation_for_profile


def compose_with_intent(request):
    from score_data_generator.contracts.composition_request import validate_request_fields
    validate_request_fields(request)
    from score_data_generator.composition.general import _family
    intent, family = request["intent"], request["family"]
    validate_intent(intent, family)
    if request["page_count"] != intent["layout"]["page_count"]:
        raise ValueError("REQUEST_INTENT_PAGE_BUDGET_MISMATCH")
    parts, staves, voices = _family(family)
    measures, states = structure(request["score_id"], intent, parts, staves)
    events, relations = events_for_intent(request["score_id"], request["seed"], family,
        request["complexity"], intent, measures, voices, states)
    score = Score(request["score_id"], request["score_id"], request["input_plan_id"], request["seed"],
        family, request["split"], parts, staves, voices, measures, events, states, relations,
        profile=ScoreProfile.VOCAL if family == 'vocal_solo' else ScoreProfile.NOTATED,
        notation=NotationFeatures(navigation=navigation_for_profile(
            intent["navigation"], request["score_id"], len(measures))))
    score = add_controls(add_relations(score, intent), intent)
    if request.get("continuity") is not None:
        from score_data_generator.composition.continuation import extend_document_spans
        score = extend_document_spans(score, request["continuity"], intent)
    score.validate()
    engraving = layout(score, intent, request["engraving_seed"])
    engraving.validate(score)
    return score, engraving
