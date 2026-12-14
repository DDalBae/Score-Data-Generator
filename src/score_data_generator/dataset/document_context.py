"""Independent full-document intervals, local fragments and carried state."""
from .contract import require
from .grouped_graph import _ratio
from score_data_generator.notation.document_context import page_measures


def validate_document_context(source, engraving, document, visual, alignment, *, staff=None):
    if page_measures(engraving, visual.get('page_no')) is None:
        return
    _validate_tempo_curve_chains(source, engraving, document, visual, alignment)
    systems = engraving['systems']
    events = {e['event_id']:e for e in source['events']}
    from score_data_generator.notation.score_display import compact_voice_staves, display_staves
    compact_staves = compact_voice_staves(source)
    wanted = {}
    from .sustain_carriers import expectation, selected
    sustain = expectation(source, engraving)['represented_relation_ids']
    if selected(engraving):
        require(document.get('represented_sustain_relations') == sustain, 'DOCUMENT_SUSTAIN_REPRESENTED_RELATIONS')
    else:
        require('represented_sustain_relations' not in document, 'DOCUMENT_UNSELECTED_SUSTAIN')
    for row in [*source['relations'], *source.get('notation_controls', [])]:
        if row.get('relation_id') in sustain:
            continue
        kind = 'trill_extender' if (row['kind'],row.get('value')) == ('ornament','trill_extender') else row['kind']
        if kind not in {'tie','slur','hairpin','ottava','pedal','glissando','trill_extender'} or kind=='pedal' and row.get('value')!='span':
            continue
        first,last=(events[row['event_ids'][i]] for i in (0,-1))
        semantic_staff = row['staff_id']
        if compact_staves is not None:
            voice = row['voice_id']
            require(voice in compact_staves and first['voice_id'] == last['voice_id'] == voice
                and first['semantic_staff_id'] == last['semantic_staff_id']
                and row['staff_id'] == (first['semantic_staff_id'] if 'relation_id' in row else compact_staves[voice]),
                'DOCUMENT_COMPACT_SOURCE_VOICE_STAFF')
            semantic_staff = first['semantic_staff_id']
        wanted[row.get('relation_id',row.get('control_id'))] = {
            'kind':kind,'start_measure':first['measure_index'],'end_measure':last['measure_index'],
            'start_event_id':first['event_id'],'end_event_id':last['event_id'],
            'semantic_staff_id':semantic_staff,'voice_id':row['voice_id']}
    pedal = source.get('pedal_timeline')
    if pedal is not None and pedal['part_id'] in {p['part_id'] for p in source['parts']}:
        from score_data_generator.notation.pedal_policy import intervals
        for a,b in intervals(pedal):
            wanted[a['control_id']] = {'kind':'pedal','start_measure':a['anchor']['measure_index'],
                'end_measure':b['anchor']['measure_index'],'start_event_id':None,'end_event_id':None,
                'semantic_staff_id':pedal['staff_id'],'voice_id':None,'start_anchor':a['anchor'],
                'end_anchor':b['anchor'],'pedal_policy':pedal['policy_id']}
    require(not source.get('navigation',{}).get('endings'), 'DOCUMENT_CONTEXT_NAVIGATION_SCOPE')
    chains = {c['relation_id']:c for c in document.get('chains', [])}
    require(len(chains)==len(document.get('chains', [])) and chains.keys()==wanted.keys(), 'DOCUMENT_CONTEXT_CHAIN_MEMBERSHIP')
    local_carriers = {r['relation_id']:r for r in alignment['relations']}
    seen = set()
    for identity, expected in wanted.items():
        chain = chains[identity]
        end_measure = expected['end_measure']
        if expected.get('pedal_policy') == 'piano-independent-pedals-v2' and _ratio(expected['end_anchor']['onset']) == 0:
            end_measure -= 1
        interval = [s for s in systems if any(expected['start_measure']<=n<=end_measure for n in s['measure_numbers'])]
        fragments = chain.get('fragments', [])
        require(all(chain.get(k)==v for k,v in expected.items()) and chain.get('status')=='PASSED'
            and chain.get('expected_printed_system_ids')==[s['system_id'] for s in interval]
            and len(fragments)==len(interval)
            and chain.get('ordered_fragment_ids')==[f['fragment_id'] for f in fragments], 'DOCUMENT_CONTEXT_SOURCE_INTERVAL')
        for fragment,system in zip(fragments,interval,strict=True):
            start = expected['start_measure'] in system['measure_numbers']
            end = end_measure in system['measure_numbers']
            page = system['page_number']; ordinal = [s for s in systems if s['page_number']==page].index(system)+1
            require(fragment['fragment_id'] not in seen and fragment.get('engraving_system_id')==system['system_id']
                and fragment.get('page_no')==page and fragment.get('native_system_number')==ordinal
                and fragment.get('system_id')==fragment['page_id']+f'.system_{ordinal:03d}'
                and fragment.get('boundary_role')==('SINGLE' if start and end else 'START' if start else 'END' if end else 'CONTINUE')
                and fragment.get('semantic_start_present') is start and fragment.get('semantic_end_present') is end
                and fragment.get('visual_start_boundary')==('semantic_anchor' if start else 'clipped_printed_system_boundary')
                and fragment.get('visual_end_boundary')==(('release_at_following_measure_start'
                    if end_measure != expected['end_measure'] else 'semantic_anchor') if end else 'clipped_printed_system_boundary'),
                'DOCUMENT_CONTEXT_FRAGMENT_CONTINUITY')
            seen.add(fragment['fragment_id'])
        local = [f for f in fragments if f['page_no']==visual['page_no']]
        actual = local_carriers.get(identity,{}).get('fragments', [])
        require(len(actual)==len(local), 'DOCUMENT_CONTEXT_LOCAL_FRAGMENT_COUNT')
        for a,b in zip(local,actual,strict=True):
            from score_data_generator.notation.ensemble_display import span_reference_staff
            system=next(s for s in interval if s['system_id']==a['engraving_system_id'])
            mapped=span_reference_staff(source,expected['voice_id'],
                [m for m in system['measure_numbers'] if expected['start_measure']<=m<=end_measure]) if b.get('display_staff_id') is None else None
            if compact_staves is not None:
                surface = compact_staves[expected['voice_id']]
                require(b.get('display_staff_id') in (None, surface) and a.get('display_staff_id') == surface,
                    'DOCUMENT_COMPACT_ACTUAL_VOICE_SURFACE')
                basis = b.get('display_staff_ownership_basis') or (
                    'native_svg_staff_ancestor' if b.get('display_staff_id') is not None
                    else 'compact_voice_projection_reference_not_measured_display_staff')
                require(a.get('display_staff_ownership_basis') == basis
                    and all(a.get(k) == v for k,v in b.items() if k != 'display_staff_id'),
                    'DOCUMENT_COMPACT_ACTUAL_FRAGMENT')
                if staff is not None:
                    matches = [s['surface_id'] for s in staff['surfaces']
                        if s['system_id'] == a['system_id'] and s['page_id'] == a['page_id']
                        and s['display_staff_id'] == surface]
                    require(len(matches) == 1 and a.get('staff_instance_ids') == matches
                        and a.get('staff_instance_reference_basis')
                        == 'actual_final_svg_system_and_staff_reference_not_ink_ownership',
                        'DOCUMENT_COMPACT_PRINTED_SURFACE_REFERENCE')
                continue
            require(all(a.get(k)==v for k,v in b.items() if k!='display_staff_id')
                and (a.get('display_staff_id')==b.get('display_staff_id') or b.get('display_staff_id') is None
                    and a.get('display_staff_id')==(mapped or expected['semantic_staff_id'])
                    and a.get('display_staff_ownership_basis')==('ensemble_allocation_reference_not_measured_display_staff'
                        if mapped else 'semantic_anchor_reference_not_measured_display_staff')),
                'DOCUMENT_CONTEXT_ACTUAL_FRAGMENT')
    states = document.get('system_states', [])
    keys = [(r['engraving_system_id'],r['display_staff_id']) for r in states]
    from score_data_generator.notation.ensemble_display import selected, system_topology
    if selected(source) is not None:
        expected_keys = [(s['system_id'],staff_id) for s in systems
            for staff_id in system_topology(source,s['measure_numbers'])['staff_ids']]
    else:
        expected_keys = [(s['system_id'],st['staff_id']) for s in systems for st in display_staves(source)]
    require(keys==expected_keys, 'DOCUMENT_CONTEXT_SYSTEM_STATE_MEMBERSHIP')
    by_system = {s['system_id']:s for s in systems}
    for row in states:
        system = by_system[row['engraving_system_id']]
        eligible = [s for s in source['state_timeline'] if s['staff_id']==row['display_staff_id']
            and (s['measure_index'],_ratio(s['onset']))<=(system['measure_numbers'][0],0)]
        require(bool(eligible), 'DOCUMENT_CONTEXT_ACTIVE_STATE_REQUIRED')
        state = max(eligible,key=lambda s:(s['measure_index'],_ratio(s['onset'])))
        require(row.get('state')==state and row.get('page_no')==system['page_number'], 'DOCUMENT_CONTEXT_STATE_CARRY')
        if system['page_number']!=visual['page_no']:continue
        if row.get('clef_display_policy')=='source_clef_key_preserved_without_tab_symbols':
            require((source.get('tablature') or {}).get('view_kind')=='tablature', 'DOCUMENT_CONTEXT_TAB_STATE')
        else:
            actual=[r for r in visual.get('notation_states', []) if r.get('source_svg_id')==row.get('actual_clef_source_svg_id')
                and r.get('kind')=='clef' and not r.get('cautionary') and r.get('engraving_system_id')==system['system_id']
                and r.get('display_staff_id')==row['display_staff_id'] and r.get('state_id')==state['state_id']
                and r.get('measure_number')==system['measure_numbers'][0]]
            require(len(actual)==1, 'DOCUMENT_CONTEXT_ACTUAL_START_STATE')


def _validate_tempo_curve_chains(source, engraving, document, visual, alignment):
    """Replay source time and document ownership; ink is checked page by page."""
    from .tempo_curve import selected, validate_curve_source
    if not selected(source):
        require('tempo_curve_chains' not in document, 'DOCUMENT_CONTEXT_UNREQUESTED_TEMPO_CURVES')
        return
    checked = validate_curve_source(source)
    ramps = source['tempo_timeline']['ramps']
    chains = document.get('tempo_curve_chains')
    require(type(chains) is list and all(type(c) is dict for c in chains)
        and [c.get('transition_id') for c in chains] == [r['transition_id'] for r in ramps],
        'DOCUMENT_CONTEXT_TEMPO_CURVE_MEMBERSHIP')
    controls = {c['control_id']: c for c in source['time_controls'] if c['kind'] == 'tempo'}
    starts = checked['measure_starts']
    systems = engraving['systems']
    fields = {'transition_id', 'start_control_id', 'end_control_id', 'marking', 'law',
        'source_start', 'source_end', 'expected_printed_system_ids', 'ordered_fragment_ids', 'fragments', 'status'}
    seen = set()

    def source_fields(value):
        # Child geometry is checked against the independently validated clean
        # parent by load_tempo_curves; this join retains every nongeometry field.
        if type(value) is dict:
            if 'kind' in value and 'frame' in value:
                return {'geometry': 'REQUIRES_CLEAN_PARENT_CAPTURE_REPLAY'}
            return {k: source_fields(v) for k, v in value.items()}
        if type(value) is list:
            return [source_fields(v) for v in value]
        return value

    def anchor_at(position, owner):
        number = next((n for n in range(1, len(starts)) if starts[n - 1] <= position < starts[n]), None)
        require(number is not None, 'DOCUMENT_CONTEXT_TEMPO_CURVE_TIME')
        onset = position - starts[number - 1]
        return {**owner, 'measure_index': number,
            'onset': {'numerator': onset.numerator, 'denominator': onset.denominator}}

    for ramp, chain in zip(ramps, chains, strict=True):
        first, last = (controls[ramp[k]]['anchor'] for k in ('start_control_id', 'end_control_id'))
        a = starts[first['measure_index'] - 1] + _ratio(first['onset'])
        b = starts[last['measure_index'] - 1] + _ratio(last['onset'])
        expected = []
        for system in systems:
            numbers = system['measure_numbers']
            lo, hi = starts[min(numbers) - 1], starts[max(numbers)]
            left, right = max(a, lo), min(b, hi)
            endpoint_only = lo == b and last['measure_index'] in numbers
            if left >= right and not endpoint_only:
                continue
            if endpoint_only:
                left = right = b
            begins = not endpoint_only and left == a and first['measure_index'] in numbers
            ends = right == b and last['measure_index'] in numbers
            expected.append((system, begins, ends, endpoint_only, anchor_at(left, first), anchor_at(right, last)))
        fragments = chain.get('fragments')
        require(set(chain) == fields and all(chain.get(k) == v for k, v in ramp.items())
            and chain.get('law') == ramp.get('law',source['tempo_timeline'].get('law'))
            and chain.get('source_start') == first and chain.get('source_end') == last
            and chain.get('status') == 'PASSED' and type(fragments) is list
            and all(type(f) is dict for f in fragments) and len(fragments) == len(expected)
            and chain.get('expected_printed_system_ids') == [e[0]['system_id'] for e in expected]
            and chain.get('ordered_fragment_ids') == [f.get('fragment_id') for f in fragments],
            'DOCUMENT_CONTEXT_TEMPO_CURVE_SOURCE_INTERVAL')
        for index, (fragment, (system, begins, ends, endpoint_only, left, right)) in enumerate(
                zip(fragments, expected, strict=True), 1):
            page = system['page_number']
            ordinal = [s for s in systems if s['page_number'] == page].index(system) + 1
            page_id = f"{source['score_id']}_p{page:03d}"
            system_id = f'{page_id}.system_{ordinal:03d}'
            identity = f"{system_id}.{ramp['transition_id']}.tempo_curve"
            require(fragment.get('fragment_id') == identity and identity not in seen
                and fragment.get('transition_id') == ramp['transition_id']
                and fragment.get('page_id') == page_id and type(fragment.get('page_no')) is int
                and fragment['page_no'] == page and fragment.get('system_id') == system_id
                and fragment.get('engraving_system_id') == system['system_id']
                and type(fragment.get('native_system_number')) is int and fragment['native_system_number'] == ordinal
                and type(fragment.get('fragment_index')) is int and fragment['fragment_index'] == index
                and fragment.get('measure_numbers') == system['measure_numbers']
                and type(fragment.get('semantic_start_present')) is bool and fragment['semantic_start_present'] == begins
                and type(fragment.get('semantic_end_present')) is bool and fragment['semantic_end_present'] == ends
                and type(fragment.get('endpoint_only')) is bool and fragment['endpoint_only'] == endpoint_only
                and fragment.get('source_start') == left and fragment.get('source_end') == right
                and fragment.get('start_anchor_kind') == ('native_control' if begins else 'staff_start')
                and fragment.get('end_anchor_kind') == ('native_control' if ends else 'staff_end'),
                'DOCUMENT_CONTEXT_TEMPO_CURVE_FRAGMENT')
            seen.add(identity)
        local = [f for f in fragments if f['page_no'] == visual['page_no']]
        rows = alignment.get('tempo_curves')
        visual_rows = visual.get('tempo_curves')
        graph_bound = (source_fields(rows) == source_fields(visual_rows)
            if visual.get('coordinate_space') == 'DEGRADED_PX' else rows == visual_rows)
        require(type(rows) is list and all(type(r) is dict for r in rows)
            and type(visual_rows) is list and all(type(r) is dict for r in visual_rows) and graph_bound,
            'DOCUMENT_CONTEXT_TEMPO_CURVE_LOCAL_GRAPH')
        actual = [r for r in rows if r.get('transition_id') == ramp['transition_id']]
        observed = actual[0].get('fragments') if len(actual) == 1 else None
        # Alignment is the clean graph for both clean and capture rows. Its
        # document join remains exact; child visual geometry is replayed by
        # load_tempo_curves against this independently checked clean parent.
        require(len(actual) == bool(local) and (not local or observed == local
            and all(actual[0].get(k) == v for k, v in ramp.items())
            and actual[0].get('law') == ramp.get('law',source['tempo_timeline'].get('law'))),
            'DOCUMENT_CONTEXT_TEMPO_CURVE_LOCAL_FRAGMENTS')
    rows = alignment.get('tempo_curves')
    require(type(rows) is list and [r.get('transition_id') for r in rows]
        == [r['transition_id'] for r, c in zip(ramps, chains, strict=True)
            if any(f['page_no'] == visual['page_no'] for f in c['fragments'])],
        'DOCUMENT_CONTEXT_TEMPO_CURVE_LOCAL_MEMBERSHIP')
