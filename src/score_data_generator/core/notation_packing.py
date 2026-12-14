"""Finite source-column packing for explicitly enabled musical profiles.

Costs estimate spacing pressure before rendering. They never certify actual ink
clearance or permit changing music. The final SVG quality gates remain decisive.
"""
from collections import defaultdict


def measure_pressures(score, *, tuplet_labels=False):
    """Integer column/accidental/chord/voice/relationship pressure by source bar."""
    columns = defaultdict(lambda: defaultdict(list))
    for event in score.events:
        columns[event.measure_index][event.onset].append(event)
    relations = defaultdict(int)
    grammar = getattr(getattr(score, "musical", None), "grammar_plan", None)
    presentation = getattr(getattr(grammar, "policy", None), "tuplet_presentation", None)
    event_measures = {e.event_id: e.measure_index for e in score.events}
    event_columns = {e.event_id: (e.measure_index, e.onset) for e in score.events}
    for relation in score.relations:
        for number in {event_measures[e] for e in relation.event_ids if e in event_measures}:
            relations[number] += 3 if relation.kind in {"tuplet", "slur", "tie"} else 1
            if tuplet_labels and presentation is not None and relation.kind == "tuplet":
                # Printed digits/colon and bracket ends occupy horizontal
                # space even when a mixed cell has few sounding attacks.
                # Use the same column unit as notes; this is a packing cost,
                # never a claim that the final glyphs clear other ink.
                label = (":".join(str(n) for n in relation.ratio)
                         if presentation.number_format == "ratio" else str(relation.ratio[0]))
                relations[number] += 12 * (len(label) + (2 if presentation.bracket == "visible" else 0))
    result = {}
    for measure in score.measures:
        pressure = 20 + relations[measure.number]
        for onset, events in columns[measure.number].items():
            notes = [n for event in events for n in event.notes]
            # Simultaneous chord leaves share a column, but extra accidentals,
            # lateral chord offsets and opposing voice lanes need real space.
            accidentals = sum(n.written_pitch.alter != 0 for n in notes if hasattr(n, "written_pitch"))
            largest = max((len(e.notes) for e in events), default=0)
            voices = len({e.voice_id for e in events})
            pressure += 12 + min(18, 3 * accidentals) + 2 * max(0, largest - 1) + 2 * max(0, voices - 1)
        result[measure.number] = pressure
    return result


from score_data_generator.notation.packing import balanced_token_lines
