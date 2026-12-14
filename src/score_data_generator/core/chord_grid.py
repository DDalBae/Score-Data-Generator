"""A staffless harmony display projected from the original lead-sheet score."""
from fractions import Fraction

from score_data_generator.contracts.harmony_chart import HarmonyChart, symbol_text
from .musical import harmony_text


def project_chord_grid(score):
    eventless = isinstance(score, HarmonyChart)
    if eventless:
        # Direct dataclass construction has the same validation as JSON input.
        score = HarmonyChart.from_mapping(score.as_mapping())
    elif score.family != 'lead_sheet' or score.view_projection is not None or not score.harmonies:
        raise ValueError('CHORD_GRID_REQUIRES_LEAD_SHEET_HARMONY')
    by_measure = {m.number: [] for m in score.measures}
    for chord in score.harmonies:
        by_measure[chord.anchor.measure_index].append(chord)
    start = Fraction()
    bars = []
    for bar in score.measures:
        entries = []
        for chord in sorted(by_measure[bar.number], key=lambda h: h.anchor.onset):
            entries.append(dict(harmony_id=chord.harmony_id, onset=chord.anchor.onset,
                duration=chord.duration, text=symbol_text(chord.as_mapping()) if eventless else harmony_text(chord)))
        bars.append(dict(measure_id=bar.measure_id, measure_index=bar.number,
            display_number=str(getattr(bar, 'display_number', bar.number)),
            start=start, duration=bar.duration, harmonies=entries))
        start += bar.duration
    from .wire import json_value
    return json_value(dict(view_kind='chord_grid', parent_score_id=score.score_id,
        source_semantic_sha256=score.semantic_sha256, measures=bars))
