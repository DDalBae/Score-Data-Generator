"""Native harmony/time symbols retain their independent musical-time owner."""
from score_data_generator.core.harmony_display import is_displayed, displayed_text
from score_data_generator.core.metronome import DISPLAY_POLICY, decimal_bpm, glyphs_for
from .grouped import time_stamp


def harmony_controls(measure, score, number, node):
    staves = {s.staff_id: s.number for s in score.staves}
    for harmony in getattr(score, "harmonies", ()):
        if harmony.anchor.measure_index == number and is_displayed(score, harmony):
            node(measure, "harm", harmony.harmony_id, {"tstamp": time_stamp(harmony.anchor, score),
                "staff": staves[harmony.anchor.staff_id], "place": "above", "type": "chord-symbol", "vo": "2vu"}, displayed_text(score, harmony))


def musical_time_control(measure, score, control, attrs, node, *, engraving=None):
    from score_data_generator.notation.document_presentation import page,tempo_projection
    projection=tempo_projection(control,page(engraving))
    if control.metronome_bpm is not None and control.display_policy == DISPLAY_POLICY:
        attrs.update({"mm": control.metronome_bpm, "mm.unit": control.beat_unit,
            "mm.dots": control.beat_dots, "midi.bpm": decimal_bpm(control.quarter_equivalent_bpm)})
    if projection is not None and not projection["metronome_printed"]:
        for key in ("mm","mm.unit","mm.dots"):attrs.pop(key,None)
    element = node(measure, {"tempo": "tempo", "expression": "dir", "rehearsal": "reh"}[control.kind],
        control.control_id, attrs, control.text if projection is None or projection["word_printed"] else "")
    if control.metronome_bpm is not None and (projection is None or projection["metronome_printed"]):
        element.text += " "
        for i, codepoint in enumerate(glyphs_for(control)):
            glyph = node(element, "symbol", control.control_id + ("_beat" if i == 0 else "_beat_dot"),
                {"glyph.auth": "smufl", "glyph.num": "U+" + codepoint})
        glyph.tail = " = " + str(control.metronome_bpm)
        from score_data_generator.notation.metronome import metric_relation, EXTENDED_BEAT_GLYPHS
        relation=metric_relation(control)
        if relation:
            glyph.tail += " ; "
            for side in ('old','new'):
                for i,cp in enumerate(EXTENDED_BEAT_GLYPHS[(relation[side+'_beat_unit'],relation[side+'_beat_dots'])]):
                    glyph=node(element,'symbol',relation['relation_id']+'_'+side+str(i),
                        {'glyph.auth':'smufl','glyph.num':'U+'+cp})
                if side=='old':glyph.tail=' = '
    return element
