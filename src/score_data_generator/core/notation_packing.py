"""Finite source-column packing for explicitly enabled musical profiles.

Costs estimate spacing pressure before rendering. They never certify actual ink
clearance or permit changing music. The final SVG quality gates remain decisive.
"""
from collections import defaultdict


def measure_pressures(score, *, tuplet_labels=False, part_id=None, tablature=False):
    """Integer column/accidental/chord/voice/relationship pressure by source bar."""
    voice_ids = None
    if part_id is not None:
        staves = {s.staff_id for s in score.staves if s.part_id == part_id}
        voice_ids = {v.voice_id for v in score.voices if v.semantic_staff_id in staves}
        if not voice_ids:
            raise ValueError("PACKING_UNKNOWN_PART")
    frets = None
    musical = getattr(score, "musical", None)
    if tablature:
        tab = getattr(musical, "tablature", None)
        if tab is None or part_id is None:
            raise ValueError("PACKING_TAB_OWNER")
        frets = {a.note_id: a.fret for a in tab.assignments if a.part_id == part_id}
    columns = defaultdict(lambda: defaultdict(list))
    event_measures = {}
    for event in score.events:
        if voice_ids is None or event.voice_id in voice_ids:
            columns[event.measure_index][event.onset].append(event)
            event_measures[event.event_id] = event.measure_index
    relations = defaultdict(int)
    grammar = getattr(musical, "grammar_plan", None)
    presentation = getattr(getattr(grammar, "policy", None), "tuplet_presentation", None)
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
            if frets is None:
                accidentals = sum(n.written_pitch.alter != 0 for n in notes if hasattr(n, "written_pitch"))
                symbols = min(18, 3 * accidentals)
            else:
                # Courses share horizontal space. Only the widest displayed
                # fret in a simultaneous column needs an extra digit.
                if any(n.note_id not in frets for n in notes):
                    raise ValueError("PACKING_TAB_UNASSIGNED_LEAF")
                symbols = 6 * max((len(str(frets[n.note_id])) - 1 for n in notes), default=0)
            largest = max((len(e.notes) for e in events), default=0)
            voices = len({e.voice_id for e in events})
            pressure += 12 + symbols + 2 * max(0, largest - 1) + 2 * max(0, voices - 1)
        result[measure.number] = pressure
    return result


from score_data_generator.notation.packing import balanced_token_lines
