"""Explicit key/meter/measure state and density/register-aware encoded layout."""
from __future__ import annotations
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.layout import LayoutFeatures, SystemLayout, LayoutDecision
from dataclasses import replace
from fractions import Fraction
import math
from score_data_generator.composition.intent import fraction_from_intent
from score_data_generator.core.notation_features import DisplayMeasure, TonalState
from score_data_generator.core.notation import accidental_decisions, notation_context
from score_data_generator.mei.readability_hints import native_policy_for_score


def structure(score_id, intent, parts, staves):
    meter, key = intent["meter"], intent["key"]
    nominal = Fraction(meter["count"], meter["unit"])
    pickup = fraction_from_intent(intent["pickup_duration"])
    measures = tuple(DisplayMeasure(f"m_{score_id}_{n:03d}", n, pickup if n == 1 and pickup else nominal,
        "pickup" if n == 1 and pickup else "complete", nominal, str(n - int(pickup is not None)))
        for n in range(1, intent["measure_count"] + 1))
    states = []
    for staff in staves:
        part = next(p for p in parts if p.part_id == staff.part_id)
        bass = part.instrument_id == "cello" or part.instrument_id == "piano" and staff.number == 2
        initial = TonalState(f"state_{score_id}_s{staff.number}_m001", 1, Fraction(0), staff.staff_id,
            "F" if bass else "G", 4 if bass else 2, key["concert_fifths"] + (2 if part.instrument_id == "clarinet_bb" else 0),
            meter["count"], meter["unit"], part.transposition_semitones, part.transposition_diatonic,
            key["mode"], key["minor_policy"], key["concert_fifths"], tuple(meter["beat_groups"]), meter["display"])
        local = [initial]
        for change in key["changes"]:
            n = change["measure_index"]
            local.append(replace(initial, state_id=f"state_{score_id}_s{staff.number}_m{n:03d}",
                measure_index=n, key_fifths=change["concert_fifths"] + (2 if part.instrument_id == "clarinet_bb" else 0),
                concert_key_fifths=change["concert_fifths"], key_mode=change["mode"], minor_policy=change["minor_policy"]))
        if intent["midbar_clef"] and (staff.number == len(staves) or len(staves) == 1):
            # A finite common event boundary; only a clef change is encoded.
            previous = max((s for s in local if s.measure_index <= 2), key=lambda s: s.measure_index)
            local.append(replace(previous, state_id=f"state_{score_id}_s{staff.number}_m002_mid",
                measure_index=2, onset=nominal / 2, clef_shape="C" if bass else "F", clef_line=4))
        states.extend(local)
    return measures, tuple(states)


def layout(score, intent, engraving_seed):
    if "page_layout" in intent:
        from score_data_generator.core.printable_layout import printable_engraving
        return printable_engraving(score, intent["page_layout"], intent["layout"]["page_count"], engraving_seed)
    desired = intent["layout"]["measures_per_system"]
    # A separate engraving seed chooses a normal 2--4-bar packing target
    # within the caller's maximum, never a different note, font or page count.
    # There is one direct finite choice, not a render-and-search fallback.
    selected = min(desired, 2 + engraving_seed % max(1, desired - 1))
    pages = intent["layout"]["page_count"]
    # Simultaneous voices align horizontally: their event counts must not be
    # added as if they were successive melody notes. Visible accidentals and
    # chord/grace/control complexity add an explicit conservative column cost.
    accidentals = accidental_decisions(score)
    events = {e.event_id: e for e in score.events}
    costs = {}
    for measure in score.measures:
        local = [e for e in score.events if e.measure_index == measure.number]
        accidental_cost = sum(accidentals[n.note_id] is not None for e in local for n in e.notes)
        grace_cost = sum(len(g.notes) for g in score.grace_groups if events[g.anchor_event_id].measure_index == measure.number)
        controls = sum(events[c.event_ids[0]].measure_index == measure.number for c in score.notation_controls)
        costs[measure.number] = len({e.onset for e in local}) + 2 + math.ceil(accidental_cost / 3) + grace_cost + math.ceil(controls / 2)
    # The requested page boundary is established before grouping. In the
    # two-page ending profile, bars 3 and 4 therefore remain on opposite pages.
    page_measures = [tuple(m.number for m in score.measures
        if min(pages - 1, (m.number - 1) * pages // len(score.measures)) == p) for p in range(pages)]
    page_groups = []
    for measures in page_measures:
        groups, current = [], []
        weight = 0
        for number in measures:
            if current and (len(current) >= selected or weight + costs[number] > 96):
                groups.append(tuple(current))
                current, weight = [], 0
            current.append(number)
            weight += costs[number]
        if current:
            groups.append(tuple(current))
        page_groups.append(groups)
    system_columns = max(sum(costs[n] for n in group) for groups in page_groups for group in groups)
    vertical = max(sum(_system_vertical_units(score, group) for group in groups) for groups in page_groups)
    # A3 is a normal large-format score page, not an unbounded canvas or a
    # hidden extra page. The actual native clipping gate remains authoritative.
    large_format = system_columns > 64 or vertical > 2700
    width, height, page_format = (2970, 4200, "A3_portrait") if large_format else (2100, 2970, "A4_portrait")
    if system_columns > 96 or vertical > 3930:
        raise ValueError("UNSATISFIED_LAYOUT_DENSITY_BUDGET")
    systems = []
    for page_number, groups in enumerate(page_groups, 1):
        for group in groups:
            index = len(systems) + 1
            systems.append(SystemLayout(f"sys_{score.score_id}_{index:03d}", index, page_number, group))
    decision = LayoutDecision(desired, tuple(costs[m.number] for m in score.measures),
        system_columns, vertical, page_format, selected_measures_per_system=selected)
    return EngravingPlan(score.score_id, score.semantic_sha256, 'bravura', 'Bravura', tuple(systems), page_width=width, page_height=height, layout=LayoutFeatures(engraving_seed=engraving_seed, layout_decision=decision, native_readability=native_policy_for_score(score)), profile='modern_full_score_core_v2')


def _system_vertical_units(score, measures):
    """Finite written staff envelope; not an assertion of native collision QA."""
    total = 80  # Inter-system separation at the pinned native unit size.
    for staff in score.staves:
        positions = [-4, 4]
        for event in score.events:
            if event.measure_index not in measures or event.display_staff_id != staff.staff_id:
                continue
            context = notation_context(score, event)
            clef_pitch = {"G": 4 * 7 + 4, "F": 3 * 7 + 3, "C": 4 * 7}[context["clef_shape"]]
            middle = clef_pitch + 2 * (3 - context["clef_line"])
            positions.extend(n.written_pitch.diatonic - middle for n in event.notes)
            positions.extend(n.written_pitch.diatonic - middle for g in score.grace_groups
                if g.anchor_event_id == event.event_id for n in g.notes)
        sides = {c.placement for c in score.notation_controls if c.staff_id == staff.staff_id
            and any(e.event_id in c.event_ids and e.measure_index in measures for e in score.events)}
        total += 9 * (max(positions) - min(positions) + 12 + 3 * len(sides))
    return total
