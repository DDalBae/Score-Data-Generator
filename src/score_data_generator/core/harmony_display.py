"""View spelling overlays retain the original concert harmony unchanged."""
from dataclasses import dataclass, replace

from .musical import harmony_text

POLICIES = frozenset({"written", "concert", "none"})
_STEPS = "cdefgab"
_SEMITONES = (0, 2, 4, 5, 7, 9, 11)


@dataclass(frozen=True, slots=True)
class HarmonyDisplay:
    harmony_id: str
    part_id: str
    policy: str
    root_step: str | None
    root_alter: int
    bass_step: str | None
    bass_alter: int
    display: bool
    transposition_semitones: int
    transposition_diatonic: int


def written_spelling(step, alter, semitones, diatonic):
    """Instrument transposition maps written to concert; invert both axes."""
    source = _STEPS.index(step)
    target = source - diatonic
    octave, target = divmod(target, 7)
    accidental = _SEMITONES[source] + alter - semitones - (_SEMITONES[target] + 12 * octave)
    if accidental not in {-1, 0, 1}:
        raise ValueError("UNSUPPORTED_WRITTEN_HARMONY_SPELLING")
    return _STEPS[target], accidental


def harmony_display(harmony, part, policy):
    if policy not in POLICIES:
        raise ValueError("UNSUPPORTED_HARMONY_DISPLAY_POLICY")
    semitones = part.transposition_semitones if policy == "written" else 0
    diatonic = part.transposition_diatonic if policy == "written" else 0
    root = (None, 0) if getattr(harmony, "harmony_kind", None) == "no_chord" else written_spelling(
        harmony.root_step, harmony.root_alter, semitones, diatonic)
    bass = written_spelling(harmony.bass_step, harmony.bass_alter, semitones, diatonic) if harmony.bass_step else (None, 0)
    return HarmonyDisplay(harmony.harmony_id, part.part_id, policy, *root, *bass,
        harmony.display and policy != "none", semitones, diatonic)


def display_for(score, harmony):
    return next((d for d in score.harmony_displays if d.harmony_id == harmony.harmony_id), None)


def is_displayed(score, harmony):
    overlay = display_for(score, harmony)
    return overlay.display if overlay is not None else harmony.display


def displayed_text(score, harmony):
    overlay = display_for(score, harmony)
    return harmony_text(replace(harmony, root_step=overlay.root_step, root_alter=overlay.root_alter,
        bass_step=overlay.bass_step, bass_alter=overlay.bass_alter)) if overlay else harmony_text(harmony)


def validate_harmony_displays(score):
    rows = score.harmony_displays
    if not rows:
        if score.view_projection is not None and score.view_projection.harmony_policy in POLICIES and score.harmonies:
            raise ValueError("REQUIRED_HARMONY_DISPLAY_OVERLAYS")
        return
    if score.musical_notation is None or score.view_projection is None or len(score.parts) != 1:
        raise ValueError("HARMONY_DISPLAY_REQUIRES_EXPLICIT_PART_PROFILE")
    if type(rows) is not tuple or any(type(row) is not HarmonyDisplay or type(row.display) is not bool
            or any(type(value) is not int for value in (row.root_alter, row.bass_alter,
                row.transposition_semitones, row.transposition_diatonic)) for row in rows):
        raise ValueError("HARMONY_DISPLAY_FIELD_TYPE")
    expected = tuple(harmony_display(h, score.parts[0], score.view_projection.harmony_policy) for h in score.harmonies)
    if rows != expected:
        raise ValueError("HARMONY_DISPLAY_SOURCE_SPELLING_BINDING")
