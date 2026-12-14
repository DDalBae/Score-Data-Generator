"""Closed pre-event accompaniment activity selection, without I/O or producers."""
from dataclasses import replace

POLICY = "no-chord-accompaniment-rest-v1"


def normalize_policy(value):
    if type(value) is not dict or set(value) != {"policy_id"} or value["policy_id"] != POLICY:
        raise ValueError("HARMONY_RESPONSE_FIELDS_OR_POLICY")
    return {"policy_id": POLICY}


def selected(mapping):
    if "harmony_response" not in mapping:
        return False
    normalize_policy(mapping["harmony_response"])
    return True


def no_chord(harmony):
    return (harmony.get("harmony_kind", harmony.get("kind")) if type(harmony) is dict
        else getattr(harmony, "harmony_kind", None)) == "no_chord"


def rest_cells(cells):
    """Keep every prescribed duration and cell; plan rests before pitches."""
    return tuple(replace(cell, beam=False, rest_indices=tuple(range(len(cell.durations)))) for cell in cells)


def check_context(family, intent):
    if not selected(intent):
        return
    from .sectional_form import selected_v2
    policies = {"structured-harmony-v1", "structured-harmony-extensions-v1"}
    if selected_v2(intent.get('grammar', {})):
        policies.add('structured-harmony-timeline-v1')
    if (family != "piano_grand_staff" or intent.get("composition", {}).get("policy_id") != "composable-music-v1"
            or intent.get("harmony", {}).get("policy_id") not in {
                *policies}
            or intent.get("grammar", {}).get("continuity", {}).get("register_radius") != 12
            or intent.get("polyphony", {}).get("policy_id") not in {
                "piano-accompaniment-patterns-v1", "grouped-piano-accompaniment-v1", "grouped-piano-accompaniment-v2"}
            or intent["polyphony"].get("piano_voice_count") != 3):
        raise ValueError("HARMONY_RESPONSE_COMPOSABLE_PLANNED_PIANO_REQUIRED")
