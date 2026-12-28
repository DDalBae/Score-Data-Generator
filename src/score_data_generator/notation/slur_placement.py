"""Optional source-bound native slur sides; music and final gates are unchanged."""
from dataclasses import asdict, dataclass

POLICY = "outer-voice-guitar-slur-v1"
STRING_POLICY = "outer-voice-guitar-slur-v2"
STRING_ALGORITHM = "source-string-sustain-native-slur-routing-v2"


@dataclass(frozen=True, slots=True)
class SlurPlacement:
    policy_id: str = POLICY

    def validate(self):
        if self.policy_id not in (POLICY, STRING_POLICY):
            raise ValueError("SLUR_PLACEMENT_POLICY")

    def as_mapping(self):
        self.validate()
        return {"policy_id": self.policy_id}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {"policy_id"}:
            raise ValueError("SLUR_PLACEMENT_FIELDS")
        result = cls(value["policy_id"])
        result.validate()
        return result

    def validate_source(self, score):
        """Closed new chart context only; standard and its own TAB share choice."""
        self.validate()
        from .guitar_realization import selected
        # Consumer source is already a portable mapping. Do not reconstruct a
        # producer Score merely to check this small selection context. Typed
        # production projects the same facts without copying all event data.
        if type(score) is dict:
            graph = score
        else:
            tab = getattr(getattr(score, "musical", None), "tablature", None)
            chart = getattr(tab, "harmony_chart", None)
            graph = dict(tablature=dict(harmony_chart=dict(policy=asdict(chart.policy)))
                if chart is not None else None,
                parts=[dict(instrument_id=p.instrument_id) for p in score.parts],
                staves=[dict(coordinate_policy=s.coordinate_policy, line_count=s.line_count)
                    for s in score.staves], voices=[{} for _ in score.voices])
        tab = graph.get('tablature')
        chart = tab.get('harmony_chart') if type(tab) is dict else None
        policy = chart.get('policy') if type(chart) is dict else None
        parts, staves, voices = (graph.get(name) for name in ('parts','staves','voices'))
        if (type(policy) is not dict or not selected(policy)
                or type(parts) is not list or len(parts) != 1 or type(parts[0]) is not dict
                or parts[0].get('instrument_id') != 'guitar'
                or type(staves) is not list or len(staves) != 1 or type(staves[0]) is not dict
                or type(voices) is not list or len(voices) != 2):
            raise ValueError("SLUR_PLACEMENT_SOURCE_CONTEXT")
        staff = staves[0]
        if ((staff.get('coordinate_policy'), staff.get('line_count')) not in {
                ("clef_diatonic_display_steps", 5), ("tablature_string_lines", 6)}):
            raise ValueError("SLUR_PLACEMENT_STAFF_CONTEXT")


def merge_readability_hints(score, engraving, report):
    """Compose a selected display side with existing shared readability hints.

    A same-staff down-stem voice can start immediately below another voice's
    sounding note. Select its exterior native lane before engraving, retaining
    logical endpoints and all source pitches/times. This is a routing predicate,
    not a claim that actual ink has passed. Explicit slur directions win.
    """
    report = _context_hints(score, report)
    if engraving is None:
        return report
    mapping = engraving.as_mapping() if hasattr(engraving, "as_mapping") else engraving
    raw = mapping.get("page_layout", {}).get("slur_placement")
    if raw is None:
        return report
    policy = SlurPlacement.from_mapping(raw)
    policy.validate_source(score)
    if score.staves[0].coordinate_policy != "clef_diatonic_display_steps":
        return (_string_hints(score, report) if policy.policy_id == STRING_POLICY else report)
    # The new goal allocator can move either voice between structural attacks.
    # Its exterior lane therefore needs the entire sounding span, not just the
    # first attack's close neighbour. Historical realization keeps its routing.
    from .guitar_realization import selected_goal
    if (policy.policy_id == STRING_POLICY and selected_goal(
            asdict(score.musical.tablature.harmony_chart.policy))):
        return _goal_standard_hints(score, report)
    events = {e.event_id: e for e in score.events}
    tones = {n.note_id: (e, n) for e in score.events for n in e.notes}
    voices = {v.voice_id: v for v in score.voices}
    rows = list(report["slur_overrides"])
    already = {r["relation_id"] for r in rows}
    def anchor(identity):
        found = tones.get(identity)
        if found is not None:
            return found
        event = events.get(identity)
        return (event, event.notes[0]) if event is not None and len(event.notes) == 1 else (None, None)
    for relation in score.relations:
        if (relation.kind != "slur" or relation.value is not None
                or relation.relation_id in already):
            continue
        anchors = relation.note_ids or relation.event_ids
        first, note = anchor(anchors[0])
        last, _ = anchor(anchors[-1])
        voice = voices.get(relation.voice_id)
        if (first is None or last is None or voice is None or voice.stem_direction != "down"
                or first.voice_id != relation.voice_id or last.voice_id != relation.voice_id
                or first.display_staff_id != last.display_staff_id):
            continue
        obstacles = sorted(other.note_id for event in score.events
            if event.voice_id != first.voice_id
            and event.display_staff_id == first.display_staff_id
            and event.measure_index == first.measure_index
            and event.onset <= first.onset < event.onset + event.duration
            for other in event.notes if other.note_id not in anchors
            and 1 <= other.written_pitch.diatonic - note.written_pitch.diatonic <= 3)
        if obstacles:
            rows.append({"relation_id": relation.relation_id,
                "source_curvedir": "above", "curvedir": "below",
                "mixed_beam_ids": [], "obstacle_note_ids": obstacles,
                "native_type": POLICY, "native_corresp_ids": obstacles,
                "reason": "same_staff_down_stem_voice_with_foreign_upper_departure"})
    return {**report, "slur_overrides": sorted(rows, key=lambda row: row["relation_id"])}


def _context_hints(score, report):
    """Exterior native lanes for the explicit contextual expression owner.

    The lower boundary staff and a declared down-stem voice normally use the
    lower lane. In TAB the rhythm beam sits outside all six string lines.
    This is source-derived routing, not a waiver of the final silhouette gate.
    Historical expression selections and explicit relation directions survive.
    """
    notation = getattr(getattr(score, 'musical', None), 'notation', None)
    selection = getattr(notation, 'expression_plan', None)
    from .expression_plan import CONTEXT_POLICIES
    if getattr(selection, 'policy_id', None) not in CONTEXT_POLICIES:
        return report
    from score_data_generator.core.wire import json_value
    from .expression_plan import context_slurs
    selected = {r['relation_id'] for r in context_slurs(score, json_value(selection))}
    return _place_context_slurs(score, report, selected)


def _place_context_slurs(score, report, selected):
    """Route an exact selected set independently of optional legato sampling."""
    from fractions import Fraction
    events = {e.event_id: e for e in score.events}
    leaves = {n.note_id: e for e in score.events for n in e.notes}
    staves = {s.staff_id: s for s in score.staves}
    voices = {v.voice_id: v for v in score.voices}
    tab = getattr(score.musical, 'tablature', None)
    courses = ({a.note_id: a.string_number for a in tab.assignments}
               if getattr(tab, 'view_kind', None) == 'tablature' else {})
    prefix = {}; clock = Fraction(0)
    for measure in score.measures:
        prefix[measure.number] = clock
        clock += measure.duration
    def bounds(event):
        start = prefix[event.measure_index] + event.onset
        return start, start + event.duration
    rows = list(report['slur_overrides']); already = {r['relation_id'] for r in rows}
    for relation in score.relations:
        if (relation.relation_id not in selected or relation.value is not None
                or relation.relation_id in already):
            continue
        anchors = relation.note_ids or relation.event_ids
        first = leaves.get(anchors[0], events.get(anchors[0]))
        last = leaves.get(anchors[-1], events.get(anchors[-1]))
        if first.display_staff_id != last.display_staff_id:
            continue
        staff = staves[first.display_staff_id]
        siblings = [s for s in score.staves if s.part_id == staff.part_id]
        start, end = bounds(first)[0], bounds(last)[1]
        local = [e for e in score.events if e.display_staff_id == staff.staff_id
            and e.notes and max(start, bounds(e)[0]) < min(end, bounds(e)[1])]
        own = [e for e in local if e.voice_id == relation.voice_id]
        other = [e for e in local if e.voice_id != relation.voice_id]
        order = set(); owners = set()
        for a in own:
            for b in other:
                if max(bounds(a)[0], bounds(b)[0]) >= min(bounds(a)[1], bounds(b)[1]):
                    continue
                for left in a.notes:
                    for right in b.notes:
                        order.add(left.written_pitch.diatonic < right.written_pitch.diatonic)
                        owners.add(right.note_id)
        lower_boundary = not other and len(siblings) > 1 and staff.number == max(s.number for s in siblings)
        down_voice = voices[relation.voice_id].stem_direction == 'down'
        peak = ()
        if not other and len(siblings) == 1 and sum(v.semantic_staff_id == staff.staff_id
                for v in score.voices) == 1:
            peak = _boundary_peak_obstacles(own, first, last)
        if order == {True} or lower_boundary or down_voice or peak:
            # A lower-layer phrase can sound on the top string while the
            # other layer rests. A deep lower arc can return through its own
            # down beam. Use the free exterior lane from the native MEI step.
            top = (bool(courses) and not other and down_voice
                and staff.coordinate_policy == 'tablature_string_lines' and staff.line_count == 6
                and first.measure_index == last.measure_index and first.beam_group_id is not None
                and all(e.beam_group_id == first.beam_group_id for e in own)
                and all(len(e.notes) == 1 and courses.get(e.notes[0].note_id) == 1
                        for e in (first, last)))
            rows.append(dict(relation_id=relation.relation_id, source_curvedir='above',
                curvedir='above' if top else 'below',
                mixed_beam_ids=[], obstacle_note_ids=sorted(owners.union(peak)),
                native_type='strategy-context-slur-routing-v1', native_corresp_ids=list(anchors),
                reason=('contextual_top_string_over_down_beam' if top else
                    'contextual_motif_upper_leap_at_anchor' if peak else
                    'contextual_motif_declared_stem_or_boundary_lane')))
    return {**report, 'slur_overrides': sorted(rows, key=lambda r: r['relation_id'])}


def _boundary_peak_obstacles(own, first, last):
    """Interior octave peaks immediately next to a short boundary attack.

    A monophonic same-bar phrase can need a lower slur even with no second
    voice. The adjacent upper leap can push an above ribbon away from its
    actual head. Check both ends, and keep the default side if a deeper
    lower excursion would put that route under equal pressure.
    """
    from fractions import Fraction
    if first.measure_index != last.measure_index or len(own) < 3:
        return ()
    ordered = sorted(own, key=lambda event: event.onset)
    if ordered[0] != first or ordered[-1] != last or any(
            len(event.notes) != 1 or event.semantic_staff_id != event.display_staff_id
            for event in ordered):
        return ()
    pitches = [event.notes[0].written_pitch.diatonic for event in ordered]
    below = max(0, min(pitches[0], pitches[-1]) - min(pitches[1:-1]))
    peaks = []
    for outer, inner in ((0, 1), (-1, -2)):
        time = abs(ordered[inner].onset - ordered[outer].onset)
        rise = pitches[inner] - pitches[outer]
        if 0 < time <= Fraction(1, 8) and rise >= 7 and rise > below:
            peaks.append(ordered[inner].notes[0].note_id)
    return tuple(peaks)


def _goal_standard_hints(score, report):
    """Route an ordered down-stem voice below its actual simultaneous neighbours.

    Half-open sustained intervals determine the lane. Explicit directions,
    existing hints, cross-bar spans and interleaved voices are not guessed.
    Interior unisons retain the lower lane only when both source endpoints
    have strictly higher simultaneous neighbours and no voice crosses above.
    The normal final ink gate still verifies the resulting native ribbon.
    """
    events = {e.event_id: e for e in score.events}
    tones = {n.note_id: e for e in score.events for n in e.notes}
    voices = {v.voice_id: v for v in score.voices}
    rows = list(report['slur_overrides'])
    already = {r['relation_id'] for r in rows}
    for relation in score.relations:
        voice = voices.get(relation.voice_id)
        if (relation.kind != 'slur' or relation.value is not None
                or relation.relation_id in already or voice is None
                or voice.stem_direction != 'down'):
            continue
        anchors = relation.note_ids or relation.event_ids
        first = tones.get(anchors[0], events.get(anchors[0]))
        last = tones.get(anchors[-1], events.get(anchors[-1]))
        if (first is None or last is None or first.measure_index != last.measure_index
                or first.display_staff_id != last.display_staff_id
                or first.voice_id != relation.voice_id or last.voice_id != relation.voice_id):
            continue
        start, end = first.onset, last.onset + last.duration
        local = [e for e in score.events if e.measure_index == first.measure_index
            and e.display_staff_id == first.display_staff_id and e.notes
            and max(start, e.onset) < min(end, e.onset + e.duration)]
        own = [e for e in local if e.voice_id == relation.voice_id]
        foreign = [e for e in local if e.voice_id != relation.voice_id]
        directions, owners = set(), set()
        endpoint_orders = {first.event_id: set(), last.event_id: set()}
        for a in own:
            for b in foreign:
                if max(start, a.onset, b.onset) >= min(end, a.onset+a.duration, b.onset+b.duration):
                    continue
                for left in a.notes:
                    for right in b.notes:
                        difference = left.written_pitch.diatonic - right.written_pitch.diatonic
                        order = -1 if difference < 0 else 1 if difference > 0 else 0
                        directions.add(order)
                        if (a.event_id in endpoint_orders
                                and b.onset <= a.onset < b.onset + b.duration):
                            endpoint_orders[a.event_id].add(order)
                        owners.add(right.note_id)
        interior_unison = directions == {-1, 0} and all(
            orders == {-1} for orders in endpoint_orders.values())
        if directions == {-1} or interior_unison:
            rows.append(dict(relation_id=relation.relation_id, source_curvedir='above',
                curvedir='below', mixed_beam_ids=[], obstacle_note_ids=sorted(owners),
                native_type=STRING_POLICY, native_corresp_ids=sorted(owners),
                reason=('goal_realization_weakly_ordered_sustains_strict_endpoints_exterior_lane'
                    if interior_unison else 'goal_realization_ordered_sustains_exterior_lane')))
    return {**report, 'slur_overrides': sorted(rows, key=lambda row: row['relation_id'])}


def _string_hints(score, report):
    """Exterior native lanes from simultaneous source string assignments.

    This changes only the native side, never a final ribbon endpoint/tangent.
    Inspect all sustained leaves, not just attacks or the first source anchor.
    A released leaf does not constrain an attack at the same Fraction time.
    Crossing/interleaved courses have no guessed exterior lane.
    """
    events = {e.event_id: e for e in score.events}
    tones = {n.note_id: e for e in score.events for n in e.notes}
    assignments = {a.note_id: a.string_number for a in score.musical.tablature.assignments}
    rows = list(report['slur_overrides'])
    already = {r['relation_id'] for r in rows}
    for relation in score.relations:
        if relation.kind != 'slur' or relation.value is not None or relation.relation_id in already:
            continue
        anchors = relation.note_ids or relation.event_ids
        first = tones.get(anchors[0], events.get(anchors[0]))
        last = tones.get(anchors[-1], events.get(anchors[-1]))
        # Cross-bar ordering needs a duration-prefix owner; do not infer it here.
        if (first is None or last is None or first.measure_index != last.measure_index
                or first.display_staff_id != last.display_staff_id
                or first.voice_id != relation.voice_id or last.voice_id != relation.voice_id):
            continue
        start, end = first.onset, last.onset + last.duration
        own = [e for e in score.events if e.voice_id == relation.voice_id
            and e.measure_index == first.measure_index and e.display_staff_id == first.display_staff_id
            and max(e.onset, start) < min(e.onset + e.duration, end) and e.notes]
        foreign = [e for e in score.events if e.voice_id != relation.voice_id
            and e.measure_index == first.measure_index and e.display_staff_id == first.display_staff_id
            and max(e.onset, start) < min(e.onset + e.duration, end) and e.notes]
        directions, owners = set(), set()
        for left in own:
            for right in foreign:
                if max(start, left.onset, right.onset) >= min(end, left.onset + left.duration, right.onset + right.duration):
                    continue
                for a in left.notes:
                    for b in right.notes:
                        if a.note_id not in assignments or b.note_id not in assignments:
                            raise ValueError('SLUR_PLACEMENT_STRING_ASSIGNMENT_REQUIRED')
                        ac, bc = assignments[a.note_id], assignments[b.note_id]
                        if type(ac) is not int or type(bc) is not int or not 1 <= ac <= 6 or not 1 <= bc <= 6:
                            raise ValueError('SLUR_PLACEMENT_STRING_ASSIGNMENT_REQUIRED')
                        directions.add('below' if ac > bc else 'above' if ac < bc else 'interleaved')
                        owners.add(b.note_id)
        if len(directions) != 1 or 'interleaved' in directions:
            continue
        side = next(iter(directions))
        if side == 'above':
            continue  # Historical default already selects this native side.
        rows.append(dict(relation_id=relation.relation_id, source_curvedir='above', curvedir=side,
            mixed_beam_ids=[], obstacle_note_ids=sorted(owners), native_type=STRING_POLICY,
            native_corresp_ids=sorted(owners), reason='source_string_sustains_consistent_exterior_lane'))
    return {**report, 'slur_overrides': sorted(rows, key=lambda row: row['relation_id'])}
