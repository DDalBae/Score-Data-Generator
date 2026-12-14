"""Explicit conjunction of structured recipes with planned tonal time slots.

Recipes stay in their requested order. The tonal owner determines roots and
cadence timing; this contract never rewrites a requested chord to a triad.
"""
POLICY = "planned-structured-harmony-v1"
TEXT_LAYOUT_POLICY = "planned-harmony-outlined-clearance-v1"


def check_grammar(grammar, harmony, *, response=False):
    if (type(grammar) is not dict or grammar.get("policy_id") != "planned-tonal-rhythm-v1"
            or type(grammar.get("rhythm_targets")) is not list
            or any(type(t) is not str for t in grammar["rhythm_targets"])):
        raise ValueError("PLANNED_HARMONY_GRAMMAR_REQUIRED")
    tonal = 'tonal_context' in grammar
    if tonal:
        from .tonal_context import grammar_scope
        grammar_scope(grammar)
    if (any(k in grammar for k in ("nested_tuplet", "mixed_tuplet", "tuplet_presentation"))
            or grammar.get("pickup_duration") is not None or (not tonal and grammar.get("key_changes") != [])
            or grammar.get("midbar_clef") is not False
            or any(t == "relation:tie" or t.startswith("rhythm:tuplet_") for t in grammar["rhythm_targets"])):
        raise ValueError("PLANNED_HARMONY_CONJUNCTION_NOT_IMPLEMENTED")
    if not response and any(s["kind"] == "no_chord" for s in harmony["symbols"]):
        raise ValueError("PLANNED_NO_CHORD_CADENCE_NOT_IMPLEMENTED")
