"""Document-global checks over existing actual page/system fragments.

No line is synthesized between fragments. Endings retain native part copies;
repeat navigation remains semantic graph edges, not duplicated performed ink.
"""
from collections import Counter
from dataclasses import asdict
from fractions import Fraction
from score_data_generator.core.notation import active_state
from score_data_generator.core.wire import json_value
from score_data_generator.visual.geometry import envelope_for_shapes

CONVENTIONS = {
    "tie": "native_tie_curves_with_clipped_system_boundaries",
    "slur": "native_slur_curves_with_clipped_system_boundaries",
    "hairpin": "native_wedge_fragments",
    "ottava": "native_octave_label_dashed_line_and_endpoint_hook",
    "pedal": "native_pedal_line_and_endpoint_hooks",
    "glissando": "native_straight_line_with_note_endpoints_and_clipped_system_boundaries",
    "trill_extender": "native_trill_waveform_with_initial_glyph_and_optional_auxiliary_accidental",
    "navigation_ending": "native_part_brackets_repeated_numbers_open_or_closed_end",
}


def _sources(score, compact_staves):
    events = {e.event_id: e for e in score.events}
    rows = []
    for relation in (*score.relations, *getattr(score, "notation_controls", ())):
        kind = "trill_extender" if (relation.kind, relation.value) == ("ornament", "trill_extender") else relation.kind
        if kind not in CONVENTIONS or relation.kind == "pedal" and relation.value != "span":
            continue
        first, last = (events[relation.event_ids[i]] for i in (0, -1))
        identity = getattr(relation, "relation_id", None) or relation.control_id
        semantic_staff = relation.staff_id
        if compact_staves is not None:
            # Compact notation controls are attached to a printed surface.
            # The source owner is still the voice of their two event anchors.
            if (relation.voice_id not in compact_staves or first.voice_id != relation.voice_id
                    or last.voice_id != relation.voice_id or first.semantic_staff_id != last.semantic_staff_id
                    or relation.staff_id != (first.semantic_staff_id if hasattr(relation, 'relation_id')
                        else compact_staves[relation.voice_id])):
                raise ValueError('COMPACT_CONTINUATION_SOURCE_VOICE_STAFF')
            semantic_staff = first.semantic_staff_id
        rows.append(dict(relation_id=identity, kind=kind,
            start_measure=first.measure_index, end_measure=last.measure_index,
            start_event_id=first.event_id, end_event_id=last.event_id,
            semantic_staff_id=semantic_staff, voice_id=relation.voice_id))
        if getattr(relation, "span", None) is not None:
            rows[-1]["span_form"] = relation.value
    for ending in getattr(getattr(score, "navigation", None), "endings", ()):
        rows.append(dict(relation_id=ending.ending_id, kind="navigation_ending",
            start_measure=ending.start_measure, end_measure=ending.end_measure,
            start_event_id=None, end_event_id=None, semantic_staff_id=None, voice_id=None))
    timeline=getattr(getattr(score,"musical",None),"pedal_timeline",None)
    if timeline is not None and timeline.part_id in {p.part_id for p in score.parts}:
        from score_data_generator.notation.pedal_policy import intervals
        for start,end in intervals(timeline):
            rows.append(dict(relation_id=start.control_id,kind="pedal",start_measure=start.anchor.measure_index,
                end_measure=end.anchor.measure_index,start_event_id=None,end_event_id=None,
                semantic_staff_id=timeline.staff_id,voice_id=None,start_anchor=json_value(start.anchor),
                end_anchor=json_value(end.anchor),pedal_policy=timeline.policy_id))
    return rows


def _part_fragments(fragment, context, score):
    """Split validated native per-part ending brackets by their actual ink band.

    navigation._ending_numbers already proves ordered bracket/part cardinality
    and number ownership. Staff copies are not duplicate semantic relations.
    """
    index = context["index"]
    numbers = set(fragment["shape_numbers"])
    shapes = [s for s in index.shapes if s.shape_number in numbers]
    horizontals = [s for s in shapes if s.points and len(s.points) >= 2
        and index.ancestor(s.element, "omr-text-outline") is None
        and max(p[1] for p in s.points) - min(p[1] for p in s.points) < 1e-7
        and max(p[0] for p in s.points) - min(p[0] for p in s.points) > 1e-7]
    baselines = sorted((s.points[0][1] for s in horizontals))
    if len(baselines) != len(score.parts):
        raise ValueError("CONTINUATION_ENDING_PART_CARDINALITY")
    groups = [[] for _ in score.parts]
    for shape in shapes:
        if shape.bbox is None:
            raise ValueError("CONTINUATION_ENDING_WITHOUT_ACTUAL_INK")
        center = (shape.bbox[1] + shape.bbox[3]) / 2
        ordinal = min(range(len(baselines)), key=lambda n: abs(center - baselines[n]))
        groups[ordinal].append(shape)
    result = []
    for part, owned in zip(score.parts, groups):
        staff = min((s for s in score.staves if s.part_id == part.part_id), key=lambda s: s.number)
        result.append(_staff_reference({**fragment, "fragment_id": fragment["fragment_id"] + "." + part.part_id,
            "part_id": part.part_id, "display_staff_id": staff.staff_id,
            "geometry": envelope_for_shapes(index, owned),
            "shape_numbers": [s.shape_number for s in owned]}, context,
            "native_part_bracket_order_top_staff_reference"))
    return result


def _staff_reference(fragment, context, ownership_basis):
    """Join actual printed surfaces without claiming bbox-derived staff ownership.

    A system-level slur/control may have only a semantic staff anchor. Its
    reference can name an existing printed surface, but that does not prove
    that every fragment's ink belongs uniquely to that display staff.
    """
    fragment["display_staff_ownership_basis"] = ownership_basis
    truth = context.get("staff_truth")
    fragment["staff_instance_ids"] = []
    fragment["staff_instance_reference_basis"] = "NOT_COMPUTED_WITHOUT_STAFF_TRUTH"
    if truth is not None:
        candidates = [surface for surface in truth["surfaces"]
            if surface["system_id"] == fragment.get("system_id")
            and surface["page_id"] == fragment["page_id"]
            and surface["display_staff_id"] == fragment["display_staff_id"]]
        if len(candidates) != 1:
            raise ValueError("CONTINUATION_PRINTED_STAFF_REFERENCE_MISSING_OR_AMBIGUOUS")
        fragment["staff_instance_ids"] = [candidates[0]["surface_id"]]
        fragment["staff_instance_reference_basis"] = "actual_final_svg_system_and_staff_reference_not_ink_ownership"
    return fragment


def document_continuity(score, engraving, page_contexts):
    """Reject missing/extra/reordered middle fragments using printed intervals."""
    systems = list(engraving.systems)
    graph = score.as_mapping()
    from score_data_generator.notation.sustain_carriers import allocate, selected
    sustain_plan = allocate(score, engraving)
    represented_sustain = set(sustain_plan['represented_relation_ids'])
    system_by_id = {s.system_id: s for s in systems}
    staff_ids = {staff.staff_id for staff in score.staves}
    if [c["visual_truth"]["page_no"] for c in page_contexts] != list(range(1, engraving.page_count + 1)):
        raise ValueError("CONTINUATION_PAGE_ORDER_OR_MEMBERSHIP")
    actual = {}
    state_rows = []
    for context in page_contexts:
        visual = context["visual_truth"]
        for row in visual["relations"]:
            for fragment in row["fragments"]:
                if fragment["page_no"] != visual["page_no"]:
                    raise ValueError("CONTINUATION_FRAGMENT_PAGE_OWNER")
                actual.setdefault(row["relation_id"], []).append((fragment, context))
        for state in visual["notation_states"]:
            candidates = [s for s in score.state_timeline if s.state_id == state["state_id"]]
            if len(candidates) != 1 or candidates[0].staff_id != state["display_staff_id"]:
                raise ValueError("DOCUMENT_STATE_SOURCE_OWNER")
            declared = candidates[0]
            onset = (Fraction(**state["onset"]) if state.get("onset") else Fraction(0)) if (
                getattr(score, "piano_display_plan", None) is not None) else declared.onset
            expected = active_state(score, declared.staff_id, state["notation_measure_number"], onset)
            if expected.state_id != declared.state_id or state["validation"] != "PASSED":
                raise ValueError("DOCUMENT_STATE_RESET_OR_DISCONTINUITY")
    chains = []
    from score_data_generator.notation.score_display import compact_voice_staves
    compact_staves = compact_voice_staves(graph)
    for source in _sources(score, compact_staves):
        if source['relation_id'] in represented_sustain:
            if source['relation_id'] in actual:
                raise ValueError('DOCUMENT_SUSTAIN_DUPLICATE_RELATION_INK')
            continue
        end_measure = source['end_measure']
        if source.get('pedal_policy') == 'piano-independent-pedals-v2':
            from score_data_generator.notation.pedal_policy import printed_measures
            end_measure = printed_measures(source['start_anchor'], source['end_anchor'], source['pedal_policy'])[-1]
        expected = [s for s in systems if any(source["start_measure"] <= m <= end_measure
                    for m in s.measure_numbers)]
        pairs = actual.get(source["relation_id"], [])
        fragments = []
        for fragment, context in pairs:
            if fragment["engraving_system_id"] not in system_by_id or not fragment.get("shape_numbers"):
                raise ValueError("CONTINUATION_ACTUAL_FRAGMENT_OWNER_OR_GEOMETRY")
            system = system_by_id[fragment["engraving_system_id"]]
            geometry = fragment.get("geometry", {})
            if (system.page_number != fragment["page_no"]
                    or fragment.get("display_staff_id") is not None and fragment["display_staff_id"] not in staff_ids
                    or geometry.get("frame") != "CLEAN_PX"
                    or geometry.get("kind") in {None, "NOT_COMPUTED"}
                    or not geometry.get("bbox_xyxy")):
                raise ValueError("CONTINUATION_ACTUAL_FRAGMENT_FRAME_OR_OWNERSHIP")
            if source["kind"] == "navigation_ending":
                fragments.extend(_part_fragments(fragment, context, score))
            else:
                native_owner = fragment.get("display_staff_id")
                from score_data_generator.notation.ensemble_display import span_reference_staff
                mapped = (span_reference_staff(graph,source['voice_id'],
                    [m for m in system.measure_numbers if source['start_measure']<=m<=end_measure])
                    if native_owner is None else None)
                compact_staff = None if compact_staves is None else compact_staves[source['voice_id']]
                if compact_staff is not None and native_owner is not None and native_owner != compact_staff:
                    raise ValueError('COMPACT_CONTINUATION_NATIVE_STAFF')
                fragments.append(_staff_reference({**fragment, "part_id": None,
                    "display_staff_id": native_owner or compact_staff or mapped or source["semantic_staff_id"]}, context,
                    fragment.get("display_staff_ownership_basis") or (
                        "native_svg_staff_ancestor" if native_owner else
                        "compact_voice_projection_reference_not_measured_display_staff" if compact_staff else
                        "ensemble_allocation_reference_not_measured_display_staff" if mapped else
                        "semantic_anchor_reference_not_measured_display_staff")))
        part_ids = [p.part_id for p in score.parts] if source["kind"] == "navigation_ending" else [None]
        expected_keys = [(s.system_id, part) for s in expected for part in part_ids]
        actual_keys = [(f["engraving_system_id"], f["part_id"]) for f in fragments]
        if actual_keys != expected_keys:
            raise ValueError("DOCUMENT_REQUIRED_FRAGMENT_MISSING_DUPLICATED_OR_REORDERED:" + source["relation_id"])
        ids = [f["fragment_id"] for f in fragments]
        if len(set(ids)) != len(ids):
            raise ValueError("DOCUMENT_DUPLICATE_FRAGMENT_ID")
        for fragment in fragments:
            system = system_by_id[fragment["engraving_system_id"]]
            start, end = source["start_measure"] in system.measure_numbers, end_measure in system.measure_numbers
            fragment["boundary_role"] = "SINGLE" if start and end else "START" if start else "END" if end else "CONTINUE"
            fragment["semantic_start_present"] = start
            fragment["semantic_end_present"] = end
            fragment["visual_start_boundary"] = "semantic_anchor" if start else "clipped_printed_system_boundary"
            fragment["visual_end_boundary"] = "semantic_anchor" if end else "clipped_printed_system_boundary"
            if source.get('pedal_policy') == 'piano-independent-pedals-v2' and end and end_measure != source['end_measure']:
                fragment['visual_end_boundary'] = 'release_at_following_measure_start'
        convention = ("native_repeated_wavy_glyphs_with_leaf_endpoints_and_clipped_system_boundaries"
            if source.get("span_form") == "wavy" else CONVENTIONS[source["kind"]])
        chains.append({**source, "native_convention": convention,
            "ordered_fragment_ids": ids, "expected_printed_system_ids": [s.system_id for s in expected],
            "fragments": fragments, "status": "PASSED"})
    for system in systems:
        from score_data_generator.core.compact_satb import typed_display_staves
        from score_data_generator.notation.ensemble_display import system_topology
        visible=system_topology(graph,system.measure_numbers)['staff_ids']
        for staff in typed_display_staves(score):
            if staff.staff_id not in visible:continue
            state = active_state(score, staff.staff_id, system.measure_numbers[0])
            context = page_contexts[system.page_number - 1]
            from score_data_generator.core.tablature import is_tab_view
            if is_tab_view(score):
                physical_systems = {r["system_id"] for r in context["visual_truth"]["objects"]
                    if r["engraving_system_id"] == system.system_id}
                surfaces = [s for s in context["staff_truth"]["surfaces"]
                    if s["display_staff_id"] == staff.staff_id and s["system_id"] in physical_systems]
                if len(physical_systems) != 1 or len(surfaces) != 1 or surfaces[0]["line_count"] != staff.line_count:
                    raise ValueError("DOCUMENT_TAB_SYSTEM_STRING_LINES_MISSING")
                state_rows.append({"page_no": system.page_number, "engraving_system_id": system.system_id,
                    "display_staff_id": staff.staff_id, "state": json_value(asdict(state)),
                    "actual_clef_source_svg_id": None,
                    "clef_display_policy": "source_clef_key_preserved_without_tab_symbols",
                    "actual_staff_surface_id": surfaces[0]["surface_id"]})
                continue
            clefs = [r for r in context["visual_truth"]["notation_states"]
                if r["engraving_system_id"] == system.system_id and r["display_staff_id"] == staff.staff_id
                and r["kind"] == "clef" and not r["cautionary"] and not r.get("onset")
                and r["measure_number"] == system.measure_numbers[0]]
            if len(clefs) != 1 or clefs[0]["state_id"] != state.state_id:
                raise ValueError("DOCUMENT_SYSTEM_START_STATE_MISSING_OR_RESET")
            state_rows.append({"page_no": system.page_number, "engraving_system_id": system.system_id,
                "display_staff_id": staff.staff_id, "state": json_value(asdict(state)),
                "actual_clef_source_svg_id": clefs[0]["source_svg_id"]})
    result = {"schema_version": "omr_document_continuity_v1", "status": "PASSED",
        "score_id": score.score_id, "semantic_sha256": score.semantic_sha256,
        "chains": chains, "system_states": state_rows,
        "accidental_scope": "measure_key_voice_display_staff_octave_not_page",
        "repeat_navigation": json_value(asdict(score.navigation)) if score.profile.expanded_notation else None,
        "repeat_policy": "printed_target_edges_not_performance_glyph_copies",
        "observed_chain_counts": dict(sorted(Counter(c["kind"] for c in chains).items()))}
    source = score.as_mapping()
    if selected(engraving):
        result['represented_sustain_relations'] = sustain_plan['represented_relation_ids']
    if source.get('tempo_timeline', {}).get('policy_id') in {'anchored-tempo-curve-v1','anchored-tempo-curve-v2'}:
        result['tempo_curve_chains'] = _tempo_curve_chains(source, engraving, page_contexts)
    if source.get('piano_hand_plan') is not None:
        result['piano_hand_chains'] = _piano_hand_chains(source, engraving, page_contexts)
    if source.get('fingering_plan') is not None:
        result['fingering_subset_chains'] = _fingering_subset_chains(source, engraving, page_contexts)
    return result


def _fingering_subset_chains(source, engraving, page_contexts):
    """Each chord subset has one source event and at most one printed bracket."""
    from score_data_generator.notation.fingering_plan import printed_groups
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    groups = printed_groups(source, mapping.get('page_layout', {}).get('fingering'))
    actual = {}
    for context in page_contexts:
        visual = context['visual_truth']
        for row in visual.get('fingering_subsets', ()):
            identity = row['group_id']
            if identity in actual:
                raise ValueError('DOCUMENT_FINGERING_SUBSET_DUPLICATE_GROUP')
            if any(f['page_id'] != visual['page_id'] or f['page_no'] != visual['page_no'] for f in row['fragments']):
                raise ValueError('DOCUMENT_FINGERING_SUBSET_FRAGMENT_PAGE')
            actual[identity] = row
    if set(actual) != {g['group_id'] for g in groups}:
        raise ValueError('DOCUMENT_FINGERING_SUBSET_MEMBERSHIP')
    events = {e['event_id']: e for e in source['events']}
    chains = []
    for group in groups:
        row = actual[group['group_id']]
        status = 'PRINTED' if group['printed'] else 'SOURCE_ONLY_NOT_PRINTED'
        layout = next(s for s in mapping['systems'] if events[group['event_id']]['measure_index'] in s['measure_numbers'])
        fragments = row['fragments']
        if ({key: row[key] for key in group} != group or row['status'] != status
                or len(fragments) != int(group['printed'])
                or any(f['engraving_system_id'] != layout['system_id'] or f['page_no'] != layout['page_number']
                    for f in fragments)):
            raise ValueError('DOCUMENT_FINGERING_SUBSET_SOURCE_OR_FRAGMENT')
        chains.append({**group, 'status': 'PASSED', 'print_status': status, 'fragments': fragments})
    return chains


def _piano_hand_chains(source, engraving, page_contexts):
    """One source group owns every actual printed fragment across all pages."""
    from score_data_generator.mei.piano_hand import printed_labels
    from score_data_generator.notation.piano_hand_plan import print_policy, fragment_specs
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    policy = print_policy(source, mapping.get('page_layout', {}).get('piano_hands'))
    specs = fragment_specs(source, mapping)
    groups = {g['group_id']: g for g in source['piano_hand_plan']['groups']}
    actual = {identity: {'fragments': [], 'return_labels': []} for identity in groups}
    for context in page_contexts:
        visual = context['visual_truth']
        seen = set()
        for row in visual.get('piano_hands', ()):
            identity = row['group_id']
            if identity not in actual or identity in seen:
                raise ValueError('DOCUMENT_PIANO_HAND_UNKNOWN_OR_DUPLICATE_GROUP')
            seen.add(identity)
            if ({k: row[k] for k in groups[identity]} != groups[identity]
                    or row['status'] != ('PRINTED' if policy['show'] else 'SOURCE_ONLY_NOT_PRINTED')):
                raise ValueError('DOCUMENT_PIANO_HAND_SOURCE_OR_PRINT_POLICY')
            for fragment in row['fragments']:
                if fragment['page_no'] != visual['page_no'] or fragment['page_id'] != visual['page_id']:
                    raise ValueError('DOCUMENT_PIANO_HAND_FRAGMENT_PAGE')
                actual[identity]['fragments'].append(fragment)
            for label in row['return_labels']:
                if label['page_id'] != visual['page_id']:
                    raise ValueError('DOCUMENT_PIANO_HAND_RETURN_PAGE')
                actual[identity]['return_labels'].append(label)
    labels = printed_labels(source, policy)
    chains = []
    for identity, group in groups.items():
        group_specs = [s for s in specs if s['group_id'] == identity]
        expected = group_specs if policy['show'] else []
        fragments = actual[identity]['fragments']
        keys = [(f['engraving_system_id'], f['fragment_index'], f['semantic_start_present'],
            f['semantic_end_present'], f['start'], f['end']) for f in fragments]
        wanted = [(s['layout']['system_id'], s['fragment_index'], s['begins'], s['ends'],
            s['start'], s['end']) for s in expected]
        ids = [f['fragment_id'] for f in fragments]
        if keys != wanted or len(ids) != len(set(ids)):
            raise ValueError('DOCUMENT_PIANO_HAND_FRAGMENT_MISSING_DUPLICATED_OR_REORDERED')
        expected_returns = [r for r in labels if r['group_id'] == identity and r['is_return']]
        returns = actual[identity]['return_labels']
        if ([(r['note_id'], r['hand'], r['text']) for r in returns]
                != [(r['note_id'], r['hand'], r['text']) for r in expected_returns]):
            raise ValueError('DOCUMENT_PIANO_HAND_RETURN_LABEL_CARDINALITY')
        chains.append({**group, 'status': 'PASSED',
            'print_status': 'PRINTED' if policy['show'] else 'SOURCE_ONLY_NOT_PRINTED',
            'source_system_ids': [s['layout']['system_id'] for s in group_specs],
            'expected_printed_system_ids': [s['layout']['system_id'] for s in expected],
            'ordered_fragment_ids': ids, 'fragments': fragments, 'return_labels': returns})
    return chains


def _tempo_curve_chains(source, engraving, page_contexts):
    """Join actual curve fragments through every positive-length printed span."""
    from fractions import Fraction
    def fraction(value):
        return Fraction(value['numerator'], value['denominator'])
    prefix = [Fraction(0)]
    for measure in source['measures']:
        prefix.append(prefix[-1] + fraction(measure['duration']))
    def position(anchor):
        return prefix[anchor['measure_index'] - 1] + fraction(anchor['onset'])
    controls = {row['control_id']: row for row in source['time_controls']}
    ramps = source['tempo_timeline']['ramps']
    actual = {row['transition_id']: [] for row in ramps}
    for context in page_contexts:
        visual = context['visual_truth']
        for row in visual.get('tempo_curves', []):
            identity = row['transition_id']
            if identity not in actual:
                raise ValueError('DOCUMENT_TEMPO_CURVE_UNREQUESTED_TRANSITION')
            for fragment in row['fragments']:
                if fragment['page_no'] != visual['page_no']:
                    raise ValueError('DOCUMENT_TEMPO_CURVE_PAGE_OWNER')
                actual[identity].append(fragment)
    chains = []
    for ramp in ramps:
        start = controls[ramp['start_control_id']]['anchor']
        end = controls[ramp['end_control_id']]['anchor']
        a, b = position(start), position(end)
        expected = [system for system in engraving.systems
            if max(a, prefix[min(system.measure_numbers) - 1])
            < min(b, prefix[max(system.measure_numbers)])
            or prefix[min(system.measure_numbers) - 1] == b]
        fragments = actual[ramp['transition_id']]
        if ([f['engraving_system_id'] for f in fragments] != [s.system_id for s in expected]
                or [f['fragment_index'] for f in fragments] != list(range(1, len(expected) + 1))
                or sum(f['semantic_start_present'] is True for f in fragments) != 1
                or sum(f['semantic_end_present'] is True for f in fragments) != 1
                or not fragments[0]['semantic_start_present']
                or not fragments[-1]['semantic_end_present']):
            raise ValueError('DOCUMENT_TEMPO_CURVE_FRAGMENT_MISSING_DUPLICATED_OR_REORDERED')
        ids = [f['fragment_id'] for f in fragments]
        if len(ids) != len(set(ids)):
            raise ValueError('DOCUMENT_TEMPO_CURVE_DUPLICATE_FRAGMENT_ID')
        chains.append({**ramp, 'law': ramp.get('law',source['tempo_timeline'].get('law')),
            'source_start': start, 'source_end': end,
            'expected_printed_system_ids': [s.system_id for s in expected],
            'ordered_fragment_ids': ids, 'fragments': fragments, 'status': 'PASSED'})
    return chains
