"""Bounded displayed beat units and their exact quarter-note tempo meaning."""
from fractions import Fraction

BEAT_GLYPHS = {(4, 0): ("ECA5",), (8, 0): ("ECA7",), (4, 1): ("ECA5", "ECB7")}
GLYPH_CLASSES = {"ECA5": "metronome_quarter_note", "ECA7": "metronome_eighth_note",
                 "ECA3": "metronome_half_note", "ECB7": "metronome_augmentation_dot"}
EXTENDED_BEAT_GLYPHS = {(u,d): ({2:'ECA3',4:'ECA5',8:'ECA7'}[u],) + (('ECB7',) if d else ())
    for u in (2,4,8) for d in (0,1)}
DISPLAY_POLICY = "native_metrend_beat_glyph_v2"


def quarter_equivalent(beat_unit, beat_dots, bpm):
    if bpm is None:
        return None
    if (beat_unit, beat_dots) not in EXTENDED_BEAT_GLYPHS:
        raise ValueError("UNSUPPORTED_METRONOME_BEAT")
    return Fraction(4 * bpm, beat_unit) * (Fraction(3, 2) if beat_dots else 1)


def decimal_bpm(value):
    if value.denominator not in {1, 2}:
        raise ValueError("UNSUPPORTED_METRONOME_DECIMAL")
    return str(value.numerator) if value.denominator == 1 else str(value.numerator // 2) + ".5"


def glyphs_for(control):
    unit, dots = (control["beat_unit"], control["beat_dots"]) if isinstance(control, dict) else (control.beat_unit, control.beat_dots)
    if (unit, dots) not in EXTENDED_BEAT_GLYPHS:
        raise ValueError("UNSUPPORTED_METRONOME_BEAT")
    return EXTENDED_BEAT_GLYPHS[(unit, dots)]


def metric_relation(control):
    from dataclasses import asdict, is_dataclass
    row = control.get('metric_relation') if isinstance(control,dict) else getattr(control,'metric_relation',None)
    return asdict(row) if is_dataclass(row) else row


def all_glyphs_for(control):
    relation = metric_relation(control)
    result = glyphs_for(control)
    if relation:
        result += EXTENDED_BEAT_GLYPHS[(relation['old_beat_unit'],relation['old_beat_dots'])]
        result += EXTENDED_BEAT_GLYPHS[(relation['new_beat_unit'],relation['new_beat_dots'])]
    return result
