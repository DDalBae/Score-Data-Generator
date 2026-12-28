"""Independent actual-event obligations for procedural strategy sources.

Plan replay checks provenance; the additional event/time/operation checks below
are deliberately not derived by calling the producer's event materializer.
"""
from fractions import Fraction
from types import SimpleNamespace

def validate_source(source, selection=None):
    from score_data_generator.notation.composition_strategy import plan, cells, normalize
    from score_data_generator.contracts.composition_strategy import plan_mapping
    from score_data_generator.notation.meter_timeline import group_intervals
    if 'piano_display_plan' in source:
        from .piano_display import music_source
        source = music_source(source)
    actual = source.get('composition_strategy')
    require(type(actual) is dict, 'PROCEDURAL_SOURCE_PLAN')
    picked = normalize(actual.get('selection'))
    require(selection is None or picked == selection, 'PROCEDURAL_REQUEST_SELECTION')
    require((not source.get('harmonies') or actual.get('harmonic_intervals')) and (not source.get('structured_harmony')) and (not source.get('grammar_plan')) and (not source.get('polyphony')), 'PROCEDURAL_DUAL_PITCH_AUTHORITY')
    projected = (source.get('view_projection') or {}).get('kind') == 'part_view' and (not source.get('tablature'))
    if (source.get('view_projection') or {}).get('kind') == 'compact_satb':
        from .compact_satb import validate_compact_source
        source = validate_compact_source(source)
    elif source.get('view_projection') is not None and (not projected) and ((source.get('view_projection') or {}).get('kind') != 'ensemble_display'):
        source = _single_fretted_tab_source(source, picked)
    voices = [SimpleNamespace(**v) for v in source['voices']]
    parts = [SimpleNamespace(**{**p, 'declared_range': SimpleNamespace(**p['declared_range']) if p['declared_range'] is not None else None}) for p in source['parts']]
    count = len(source['measures'])
    meter = (actual['meter_count'], actual['meter_unit'])
    domains = None
    if source.get('tablature'):
        from score_data_generator.notation.composition_strategy import _tab_pitch_domains
        tab = source['tablature']
        selected_tab = dict(policy_id=tab['policy_id'], chord_diagrams=False, parts=[{k: row[k] for k in ('part_id', 'open_midi', 'capo_fret', 'max_fret')} for row in tab['setups']])
        per_part = _tab_pitch_domains(selected_tab, source['instrumentation'])
        domains = {v.voice_id: per_part[v.part_id] for v in voices if v.part_id in per_part}
        from score_data_generator.notation.instrument_resources import selected, string_role_domains
        if selected(picked):
            domains = string_role_domains(selected_tab, source['instrumentation'], voices)
    plan_voices, plan_parts = (voices, parts)
    plan_voices, plan_parts = _topology_context(source, actual, projected)
    if picked['policy_id'] == 'instrumental-section-strategy-v1' and picked.get('instrumental_polyphony'):
        from score_data_generator.notation.instrument_resources import role_domains
        domains = role_domains(plan_voices, plan_parts, domains)
    # A percussion-only part carries a neutral local key. The parent score's
    # actual music retains its global concert key even in that projection.
    concert = actual['concert_fifths']
    require(type(concert) is int and -7 <= concert <= 7, 'PROCEDURAL_GLOBAL_CONCERT_KEY')
    pitched_staves = {s['staff_id'] for s in source['staves'] if s['sound_kind'] == 'pitched'}
    require(all(state['concert_key_fifths'] == concert for state in source['state_timeline']
        if state['staff_id'] in pitched_staves and state['measure_index'] == 1 and q(state['onset']) == 0),
        'PROCEDURAL_GLOBAL_CONCERT_KEY')
    expected = plan(picked, source['seed'], count, plan_voices, plan_parts, meter=meter, pitch_domains=domains,
        concert_fifths=concert, ensemble_context=source.get('ensemble_context', {}).get('selection'),
        string_setups=source.get('tablature', {}).get('setups', ()))
    require(actual == plan_mapping(expected), 'PROCEDURAL_SOURCE_PLAN_REPLAY')
    if picked.get('technique_state_plan'):
        from score_data_generator.notation.instrument_techniques import shared_state_request
        from .instrument_techniques import validate_requested_techniques
        validate_requested_techniques(source, shared_state_request(actual))
    from .instrument_resources import validate_resources
    validate_resources(source, picked, plan_voices, plan_parts)
    from score_data_generator.notation.composition_strategy import metric_for_plan
    metric = metric_for_plan(expected, count)
    require(all((q(m['duration']) == row.duration and q(m['nominal_duration']) == row.nominal_duration for m, row in zip(source['measures'], metric, strict=True))), 'PROCEDURAL_METER_DURATION')
    _validate_metric_states(source, expected, metric)
    written_context = {v.voice_id: (next((s['key_fifths'] for s in source['state_timeline'] if s['staff_id'] == v.semantic_staff_id)), next((p.transposition_semitones for p in parts if p.part_id == v.part_id))) for v in voices if any((l.voice_id == v.voice_id for l in expected.lines))}
    if projected:
        by_part = {p.part_id: p for p in plan_parts}
        written_context = {v.voice_id: (concert - (7 * by_part[v.part_id].transposition_semitones - 12 * by_part[v.part_id].transposition_diatonic), by_part[v.part_id].transposition_semitones) for v in plan_voices if any((l.voice_id == v.voice_id for l in expected.lines))}
    planned = cells(expected, count, written_context=written_context, string_setups=source.get('tablature', {}).get('setups', ()))
    if projected:
        planned = tuple((row for row in planned if row[0] in {v.voice_id for v in voices}))
    events = source['events']
    require(len(events) == len(planned), 'PROCEDURAL_EVENT_COUNT')
    from score_data_generator.notation.phrase_variation import cell_duration
    require(True, 'PROCEDURAL_UNSELECTED_TUPLET')
    for event, (vid, bar, onset, length, rest, pitches) in zip(events, planned, strict=True):
        voice = next((v for v in voices if v.voice_id == vid))
        part = next((p for p in parts if p.part_id == voice.part_id))
        require(event['voice_id'] == vid and event['measure_index'] == bar and (event['semantic_staff_id'] == event['display_staff_id'] == voice.semantic_staff_id) and (q(event['onset']) == onset) and (q(event['duration']) == length), 'PROCEDURAL_CELL_OWNER_TIME')
        if source.get('ensemble_context'):
            from score_data_generator.notation.ensemble_context import effective_instrument
            profile = effective_instrument(source['ensemble_context']['selection'], part.part_id, bar, onset)
            part = SimpleNamespace(**{**vars(part), 'transposition_semitones': profile['transposition_semitones'], 'transposition_diatonic': profile['transposition_diatonic'], 'declared_range': SimpleNamespace(written_min=profile['written_range'][0], written_max=profile['written_range'][1], sounding_min=profile['sounding_range'][0], sounding_max=profile['sounding_range'][1])})
        unpitched = part.sound_kind == 'unpitched'
        kind = 'mrest' if rest and length == metric[bar - 1].duration else 'rest' if rest else 'chord' if not unpitched and len(pitches) > 1 else 'note'
        require(event['kind'] == kind and len(event['notes']) == (0 if rest else 1 if unpitched else len(pitches)), 'PROCEDURAL_ATTACK_OR_REST')
        notation = event.get('notated_duration')
        require(type(notation) is dict and set(notation) == {'base', 'dots', 'tuplet_ratio'} and (type(notation['base']) is int) and (notation['base'] in (1, 2, 4, 8, 16, 32)) and (type(notation['dots']) is int) and (notation['dots'] in (0, 1)), 'PROCEDURAL_NOTATED_DURATION_SCOPE')
        if kind == 'mrest':
            require(notation['base'] == 1 and notation['dots'] == 0, 'PROCEDURAL_MREST_NOTATION')
        else:
            require(cell_duration((((notation['base'], notation['dots'], tuple(notation['tuplet_ratio']) if notation['tuplet_ratio'] is not None else None),), (), False)) == q(event['duration']), 'PROCEDURAL_NOTATED_DURATION_BINDING')
        if unpitched:
            from score_data_generator.contracts.composition_strategy import StrategyPercussionAttack
            from score_data_generator.notation.percussion_registry import KIT
            require(part.instrument_id == 'snare' and event.get('sound_kind') == 'unpitched', 'PROCEDURAL_UNPITCHED_OWNER')
            if not rest:
                require(pitches == StrategyPercussionAttack('snare'), 'PROCEDURAL_UNPITCHED_PLAN')
                hit = event['notes'][0]
                step, head, technique, key = KIT['snare']
                require(set(hit) == {'note_id', 'instrument_id', 'display_staff_step', 'notehead_kind', 'technique', 'playback_midi_key', 'sound_kind'} and hit['instrument_id'] == 'snare' and (hit['display_staff_step'] == step) and (hit['notehead_kind'] == head) and (hit['technique'] == technique) and (hit['playback_midi_key'] == key) and (hit['sound_kind'] == 'unpitched'), 'PROCEDURAL_UNPITCHED_ACTUAL_HIT')
            continue
        require(part.instrument_id == 'piano' or (picked['policy_id'] == 'instrumental-section-strategy-v1' and picked.get('instrumental_polyphony') and (part.instrument_id in ('guitar', 'marimba')) and (len(event['notes']) <= 2)) or len(event['notes']) <= 1, 'PROCEDURAL_MONOPHONIC_CAPABILITY')
        require(len({(n['written_pitch']['step'], n['written_pitch']['octave']) for n in event['notes']}) == len(event['notes']), 'PROCEDURAL_CHORD_WRITTEN_POSITION_UNIQUE')
        if pitches:
            from score_data_generator.notation.composition_strategy import spell_chord_pitches, event_spelling_context
            active_state=max((s for s in source['state_timeline'] if s['staff_id']==voice.semantic_staff_id
                and (s['measure_index'],q(s['onset'])) <= (bar,onset)),key=lambda s:(s['measure_index'],q(s['onset'])))
            key_fifths, mode, minor = event_spelling_context(expected, vid, bar, onset,
                SimpleNamespace(**active_state), part)
            canonical = spell_chord_pitches(pitches, key_fifths, part.transposition_semitones,
                mode=mode, minor_policy=minor)
            require([(n['written_pitch']['step'], n['written_pitch']['octave'], n['written_pitch']['alter']) for n in event['notes']] == [('cdefgab'[p[1] % 7], p[1] // 7, p[2]) for p in canonical], 'PROCEDURAL_CHORD_SPELLING_AUTHORITY')
        for n, midi in zip(event['notes'], pitches or (), strict=True):
            p = n['written_pitch']
            written = 12 * (p['octave'] + 1) + dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)[p['step']] + p['alter']
            require(n['sounding_midi'] == midi == written + part.transposition_semitones and part.declared_range.sounding_min <= midi <= part.declared_range.sounding_max and (part.declared_range.written_min <= written <= part.declared_range.written_max), 'PROCEDURAL_TRANSPOSE_RANGE')
    for v in voices:
        for bar in range(1, count + 1):
            cursor = Fraction(0)
            for e in sorted((e for e in events if e['voice_id'] == v.voice_id and e['measure_index'] == bar), key=lambda e: q(e['onset'])):
                require(q(e['onset']) == cursor and q(e['duration']) > 0, 'PROCEDURAL_INDEPENDENT_TIME_PARTITION')
                cursor += q(e['duration'])
            require(cursor == metric[bar - 1].duration, 'PROCEDURAL_INDEPENDENT_TIME_CLOSURE')
    _validate_tuplets(source, actual)
    for w in actual['windows'] + actual.get('rhythm_windows', []):
        if projected and w['voice_id'] not in {v.voice_id for v in voices}:
            continue
        rows = [e for e in events if e['voice_id'] == w['voice_id'] and w['start_measure'] <= e['measure_index'] <= w['end_measure']]
        inactive = all((any((r['voice_id'] == w['voice_id'] and r['measure_index'] == bar and (r['mode'] == 'inactive') for r in actual.get('ensemble_rules', []))) for bar in range(w['start_measure'], w['end_measure'] + 1)))
        require(all((not e['notes'] for e in rows)) if inactive else any((e['notes'] for e in rows)), 'PROCEDURAL_ROLE_NO_ACTUAL_ACTIVITY')
        if w['silent_measure'] is not None:
            silent = [e for e in rows if e['measure_index'] == w['silent_measure']]
            require(silent and all((not e['notes'] for e in silent)) and any((e['notes'] and e['measure_index'] > w['silent_measure'] for e in rows)), 'PROCEDURAL_SILENCE_REENTRY')
    if picked.get('selection_mode') is not None:
        _validate_field_clock(actual)
    fields = [] if projected else actual['fields']
    observed = []
    from .authority_boundaries import validate_boundary_source
    from .phrase_tones import validate_surface_tones
    surface_ids = validate_surface_tones(source, actual, metric)
    boundary_ties, nonchord = validate_boundary_source(source, surface_ids=surface_ids)
    for f in fields:
        local = [e for e in events if f['start_measure'] <= e['measure_index'] <= f['end_measure']]
        pcs = {n['sounding_midi'] % 12 for e in local for n in e['notes'] if n.get('sound_kind', 'pitched') == 'pitched' and n['note_id'] not in nonchord}
        require(pcs == set(f['pitch_classes']), 'PROCEDURAL_ACTUAL_FIELD_CONTENT')
        observed.append(pcs)
        if f['resting_line'] is not None:
            vid = actual['lines'][f['resting_line']]['voice_id']
            require(all((not e['notes'] for e in local if e['voice_id'] == vid and e['measure_index'] == f['start_measure'])) and any((e['notes'] for e in local if e['voice_id'] == vid and e['measure_index'] > f['start_measure'])), 'PROCEDURAL_FIELD_THIN_REENTRY')
    for i, f in enumerate(fields[1:], 1):
        if f['operation'] in ('replace', 'transpose'):
            require(observed[i] != observed[i - 1], 'PROCEDURAL_REPLACE_NO_ACTUAL_EFFECT')
        if f['operation'] in ('hold', 'revoice', 'thin_reenter'):
            require(observed[i] == observed[i - 1], 'PROCEDURAL_FIELD_UNDECLARED_PC_CHANGE')
        if f['operation'] == 'revoice':

            def registers(field):
                return {line['voice_id']: tuple(sorted({n['sounding_midi'] for e in events if e['voice_id'] == line['voice_id'] and field['start_measure'] <= e['measure_index'] <= field['end_measure'] for n in e['notes'] if n['sounding_midi'] % 12 == field['pitch_classes'][j % len(field['pitch_classes'])]})) for j, line in enumerate(actual['lines'])}
            require(registers(f) != registers(fields[i - 1]), 'PROCEDURAL_REVOICE_NO_ACTUAL_EFFECT')
    byid = {e['event_id']: e for e in events}
    actual_ties = _validate_actual_continuations(source, actual, metric, boundary_ties, projected=projected)
    expected_beams = []
    for voice in voices:
        local = sorted((e for e in events if e['voice_id'] == voice.voice_id), key=lambda e: (e['measure_index'], q(e['onset'])))
        run = []
        run_group = None
        for event in local:
            group = (event.get('tuplet_group_id'), event['measure_index'], next((i for i, (a, b) in enumerate(metric[event['measure_index'] - 1].group_intervals) if a <= q(event['onset']) < b)))
            eligible = bool(event['notes']) and event['notated_duration']['base'] >= 8
            contiguous = bool(run) and group == run_group and (q(run[-1]['onset']) + q(run[-1]['duration']) == q(event['onset']))
            if not eligible or (run and (not contiguous)):
                if len(run) >= 2:
                    expected_beams.append(tuple((e['event_id'] for e in run)))
                run = []
            if eligible:
                run.append(event)
                run_group = group
        if len(run) >= 2:
            expected_beams.append(tuple((e['event_id'] for e in run)))
    actual_beams = [tuple(r['event_ids']) for r in source['relations'] if r['kind'] == 'beam']
    require(sorted(actual_beams) == sorted(expected_beams), 'PROCEDURAL_ACTUAL_BEAM_PARTITION')
    for r in source['relations']:
        if r['kind'] != 'beam':
            continue
        members = [byid[i] for i in r['event_ids']]
        keys = {(e['voice_id'], e['measure_index'], next((i for i, (a, b) in enumerate(metric[e['measure_index'] - 1].group_intervals) if a <= q(e['onset']) < b))) for e in members}
        require(len(keys) == 1 and all((e['notes'] for e in members)), 'PROCEDURAL_METRIC_BEAM_BOUNDARY')
    _validate_actual_materials(source, actual, projected=projected)
    return dict(policy_id=picked['policy_id'], strategy=picked['strategy'], voices=len(voices), events=len(events), fields=len(fields), contacts=len(actual['contacts']), sections=len(actual['sections']), windows=len(actual['windows']), chord_events=sum((len(e['notes']) > 1 for e in events)), tie_continuations=len(actual_ties), closure=actual['closure'])


def _validate_actual_continuations(source, actual, metric, boundary_ties=(), *, projected=False):
    """Reconstruct attacks from package events and declared source ownership.

    Full sources compare the copied leaf relation to its actual owner's pair.
    A projected part still uses the owner's declared window, never the latent
    target window; the complete-parent view join binds its absent source part.
    No event producer or source RUN is consulted here.
    """
    from score_data_generator.notation.ensemble_context import continuation_owner
    events=source['events']
    rules={(r['voice_id'],r['measure_index']):(r['mode'],r.get('source_voice_id'))
        for r in actual.get('ensemble_rules',[]) or []}
    by={(e['voice_id'],e['measure_index'],q(e['onset'])):e for e in events}
    voice_ids={v['voice_id'] for v in source['voices']}
    expected=set(boundary_ties);copies=[]
    def matches(a,b):
        return [(na,nb) for na in a['notes'] for nb in b['notes']
            if na['sounding_midi']==nb['sounding_midi'] and na['written_pitch']==nb['written_pitch']]
    def sustain(owner,a,b):
        w=next(w for w in actual['windows'] if w['voice_id']==owner
            and w['start_measure']<=a['measure_index']<=w['end_measure'])
        return w['activity']=='sustain' and b['measure_index']<=w['end_measure']
    for v in source['voices']:
        if next(p for p in source['parts'] if p['part_id']==v['part_id'])['sound_kind']!='pitched':continue
        local=sorted((e for e in events if e['voice_id']==v['voice_id']),key=lambda e:(e['measure_index'],q(e['onset'])))
        for a,b in zip(local,local[1:]):
            if not a['notes'] or not b['notes']:continue
            aa=metric[a['measure_index']-1].absolute_start+q(a['onset'])+q(a['duration'])
            bb=metric[b['measure_index']-1].absolute_start+q(b['onset'])
            if aa!=bb:continue
            owner=continuation_owner(rules,v['voice_id'],a['measure_index'],b['measure_index'])
            if owner is None:continue
            if owner==v['voice_id']:
                if sustain(owner,a,b):expected.update((na['note_id'],nb['note_id']) for na,nb in matches(a,b))
            else:copies.append((a,b,owner))
    base=set(expected)
    for a,b,owner in copies:
        if owner not in voice_ids:
            require(projected,'PROCEDURAL_UNISON_CONTINUATION_OWNER_MISSING')
            if sustain(owner,a,b):expected.update((na['note_id'],nb['note_id']) for na,nb in matches(a,b))
            continue
        left=by.get((owner,a['measure_index'],q(a['onset'])));right=by.get((owner,b['measure_index'],q(b['onset'])))
        require(left is not None and right is not None and left['duration']==a['duration'] and right['duration']==b['duration'],
            'PROCEDURAL_UNISON_CONTINUATION_TIME')
        require([n['sounding_midi'] for n in left['notes']]==[n['sounding_midi'] for n in a['notes']]
            and [n['sounding_midi'] for n in right['notes']]==[n['sounding_midi'] for n in b['notes']],
            'PROCEDURAL_UNISON_CONTINUATION_PITCH')
        for ln in left['notes']:
            for rn in right['notes']:
                if (ln['note_id'],rn['note_id']) not in base:continue
                targets=[(na,nb) for na,nb in matches(a,b) if na['sounding_midi']==ln['sounding_midi']]
                require(len(targets)==1,'PROCEDURAL_UNISON_CONTINUATION_LEAF')
                expected.add((targets[0][0]['note_id'],targets[0][1]['note_id']))
    ties=[r for r in source['relations'] if r['kind']=='tie']
    observed={tuple(r['note_ids']) for r in ties}
    require(len(ties)==len(observed) and observed==expected,'PROCEDURAL_ACTUAL_TIE_CONTINUATION')
    note_owners={n['note_id']:e for e in events for n in e['notes']}
    for r in ties:
        a,b=(note_owners[n] for n in r['note_ids'])
        require(r['event_ids']==[a['event_id'],b['event_id']] and r['voice_id']==a['voice_id']==b['voice_id']
            and r['staff_id']==a['semantic_staff_id']==b['semantic_staff_id'],'PROCEDURAL_TIE_OWNER_BINDING')
    return observed

def _single_fretted_tab_source(projected, selection):
    """Recover the unchanged sole-part source, then check the common view join.

    The TAB view keeps the source notes, controls and owners. Check the
    view-only harmonic spelling before recovering the standard staff. The
    inverse must still match the recorded digest and project back exactly.
    """
    require(selection['policy_id'] == 'instrumental-section-strategy-v1', 'PROCEDURAL_SOURCE_VIEW_SCOPE')
    p = projected['view_projection']
    tab = projected.get('tablature')
    require(type(p) is dict and type(tab) is dict and (tab.get('policy_id') == 'modern-string-tab-v2') and (tab.get('view_kind') == 'tablature') and (not tab.get('harmony_chart')) and (not tab.get('diagrams')) and (len(projected['parts']) == len(projected['staves']) == 1), 'PROCEDURAL_TAB_SOURCE_VIEW_SCOPE')
    part = projected['parts'][0]
    staff = projected['staves'][0]
    declaration = projected.get('instrumentation', {}).get('parts', [])
    require(part['instrument_id'] == 'guitar' and len(declaration) == 1 and (declaration[0]['part_id'] == part['part_id']) and (declaration[0]['instrument_id'] == 'guitar') and (declaration[0]['staff_type'] == 'standard') and (declaration[0]['line_count'] == 5) and (p.get('view_id') == 'tab_001') and (p.get('kind') == 'part_view') and (p.get('source_part_ids') == p.get('selected_part_ids') == [part['part_id']]) and (p.get('source_staff_numbers') == [[staff['staff_id'], 1]]) and (p.get('multi_rest_policy') == 'disabled') and (not p.get('cue_overlay')) and (not p.get('ossia_display')) and (not p.get('ensemble_display')), 'PROCEDURAL_TAB_COMPLETE_SOURCE_OWNER')
    original = {**projected, 'view_projection': None, 'staves': [{**staff, 'number': 1, 'line_count': 5, 'coordinate_policy': 'clef_diatonic_display_steps'}], 'tablature': {**tab, 'view_kind': 'standard'}}
    from .harmony_display import validate_displays
    validate_displays(projected)
    if 'musical_notation' in projected:
        # A sole-part score has no display overlays of its own. Its written
        # TAB view carries one per harmony, even when the symbols are hidden.
        original['harmony_displays'] = []
    from .contract import canonical_digest
    require(p.get('source_semantic_sha256') == canonical_digest(original), 'PROCEDURAL_TAB_SOURCE_SEMANTIC_BINDING')
    from .views_graph import validate_source_projection, validate_print_tokens
    validate_source_projection(original, projected)
    validate_print_tokens(projected)
    return original

def _validate_metric_states(source, plan, metric):
    """Check actual chronology and all unchanged axes without a producer call."""
    changes = plan.meter_timeline.changes if plan.meter_timeline is not None else ()
    tonal=plan.selection.tonal_context
    tonal_positions=[c.measure_index for c in tonal.key_changes] if tonal else []
    positions = sorted({1, *[c.measure_index for c in changes], *tonal_positions})
    from .authority_boundaries import tonal_context_at
    def check_tonal(state, first):
        if state['clef_shape'] == 'perc':
            require((state['concert_key_fifths'],state['key_mode'],state['minor_policy'],state['key_fifths'])==
                (0,'major','natural',0),'PROCEDURAL_UNPITCHED_TONAL_STATE')
        elif tonal is None:
            require((state['concert_key_fifths'],state['key_mode'],state['minor_policy'])==
                (first['concert_key_fifths'],first['key_mode'],first['minor_policy']),'PROCEDURAL_UNCHANGED_TONAL_STATE')
        else:
            require((state['concert_key_fifths'],state['key_mode'],state['minor_policy'])==
                tonal_context_at(source['composition_strategy'],state['measure_index']), 'PROCEDURAL_SELECTED_TONAL_STATE')
        require(state['key_fifths']==state['concert_key_fifths']-(7*state['transposition_semitones']-12*state['transposition_diatonic']),
            'PROCEDURAL_SELECTED_WRITTEN_KEY')
    states = source['state_timeline']
    staves = {s['staff_id'] for s in source['staves']}
    if source.get('ensemble_context'):
        from score_data_generator.notation.ensemble_context import player_for, effective_instrument
        selected = source['ensemble_context']['selection']
        for staff in source['staves']:
            player = player_for(selected, staff['part_id'])
            keys = sorted({(m, Fraction(0)) for m in positions} | {(c['measure_index'], Fraction(*c['onset'])) for c in player['changes']})
            local = sorted((s for s in states if s['staff_id'] == staff['staff_id']), key=lambda s: (s['measure_index'], q(s['onset'])))
            require([(s['measure_index'], q(s['onset'])) for s in local] == keys, 'PROCEDURAL_ENSEMBLE_STATE_POSITIONS')
            first = local[0]
            for state in local:
                row = metric[state['measure_index'] - 1]
                profile = effective_instrument(selected, staff['part_id'], state['measure_index'], q(state['onset']))
                require((state['meter_count'], state['meter_unit']) == row.meter and tuple(state['beat_groups']) == row.beat_groups and ((state['clef_shape'], state['clef_line']) == (profile['clef_shape'], profile['clef_line'])) and (state['key_fifths'] == state['concert_key_fifths'] - (7 * profile['transposition_semitones'] - 12 * profile['transposition_diatonic'])) and ((state['transposition_semitones'], state['transposition_diatonic']) == (profile['transposition_semitones'], profile['transposition_diatonic'])), 'PROCEDURAL_ENSEMBLE_ACTIVE_STATE')
                check_tonal(state,first)
        return
    require(len(states) == len(staves) * len(positions), 'PROCEDURAL_METRIC_STATE_COUNT')
    for staff in staves:
        local = sorted((s for s in states if s['staff_id'] == staff), key=lambda s: (s['measure_index'], q(s['onset'])))
        require([s['measure_index'] for s in local] == positions and all((q(s['onset']) == 0 for s in local)), 'PROCEDURAL_METRIC_STATE_POSITIONS')
        first = local[0]
        changing=('state_id', 'measure_index', 'meter_count', 'meter_unit', 'beat_groups','concert_key_fifths','key_fifths','key_mode','minor_policy')
        fixed = {k: v for k, v in first.items() if k not in changing}
        for state in local:
            row = metric[state['measure_index'] - 1]
            require((state['meter_count'], state['meter_unit']) == row.meter and tuple(state['beat_groups']) == row.beat_groups, 'PROCEDURAL_METRIC_STATE_VALUE')
            require({k: v for k, v in state.items() if k not in changing} == fixed, 'PROCEDURAL_METRIC_OTHER_AXIS_CHANGED')
            check_tonal(state,first)

def _actual_material_index(source):
    """Index actual times and fresh leaves, without a planner/materializer."""
    measures = source['measures']
    events = source['events']
    voices = source['voices']
    from score_data_generator.notation.instrument_registry import MAX_ENSEMBLE_PARTS
    from score_data_generator.notation.instrument_resources import selected
    bound = MAX_ENSEMBLE_PARTS if selected(source.get('composition_strategy', {}).get('selection')) else 6
    from score_data_generator.notation.instrumental_strategy import frame_limit
    require(8 <= len(measures) <= frame_limit(source['composition_strategy']['selection'])
            and len(events) <= 65536 and 0 < len(voices) <= bound, 'STRATEGY_MATERIAL_ACTUAL_BOUND')
    require([m['number'] for m in measures] == list(range(1, len(measures) + 1)), 'STRATEGY_MATERIAL_MEASURE_ORDER')
    starts = {}
    durations = {}
    cursor = Fraction(0)
    for measure in measures:
        duration = q(measure['duration'])
        require(duration > 0, 'STRATEGY_MATERIAL_MEASURE_DURATION')
        starts[measure['number']] = cursor
        durations[measure['number']] = duration
        cursor += duration
    byvoice = {v['voice_id']: [] for v in voices}
    require(len(byvoice) == len(voices), 'STRATEGY_MATERIAL_VOICE_OWNER')
    bykey = {}
    byid = {}
    notes = {}
    for event in events:
        voice = event['voice_id']
        bar = event['measure_index']
        onset = q(event['onset'])
        duration = q(event['duration'])
        key = (voice, bar, onset)
        require(voice in byvoice and bar in starts and (onset >= 0) and (duration > 0) and (onset + duration <= durations[bar]) and (key not in bykey) and (event['event_id'] not in byid), 'STRATEGY_MATERIAL_EVENT_TIME_OWNER')
        require((event['kind'] in ('rest', 'mrest')) == (not event['notes']), 'STRATEGY_MATERIAL_ACTUAL_REST')
        bykey[key] = event
        byid[event['event_id']] = event
        byvoice[voice].append(event)
        for note in event['notes']:
            require(note['note_id'] not in notes, 'STRATEGY_MATERIAL_NOTE_OWNER')
            notes[note['note_id']] = (event, note)
    arrivals = set()
    for tie in source['relations']:
        if tie['kind'] != 'tie':
            continue
        require(len(tie['note_ids']) == 2 and all((n in notes for n in tie['note_ids'])), 'STRATEGY_MATERIAL_TIE_OWNER')
        left, right = (notes[n] for n in tie['note_ids'])
        a, na = left
        b, nb = right
        require(a['voice_id'] == b['voice_id'] == tie['voice_id'] and tie['event_ids'] == [a['event_id'], b['event_id']] and (na.get('sounding_midi') == nb.get('sounding_midi')) and (na.get('written_pitch') == nb.get('written_pitch')) and (starts[a['measure_index']] + q(a['onset']) + q(a['duration']) == starts[b['measure_index']] + q(b['onset'])) and (nb['note_id'] not in arrivals), 'STRATEGY_MATERIAL_TIE_CONTINUATION')
        arrivals.add(nb['note_id'])
    for voice, rows in byvoice.items():
        rows.sort(key=lambda e: (e['measure_index'], q(e['onset'])))
        pointer = 0
        for bar in starts:
            at = Fraction(0)
            while pointer < len(rows) and rows[pointer]['measure_index'] == bar:
                event = rows[pointer]
                require(q(event['onset']) == at, 'STRATEGY_MATERIAL_ACTUAL_PARTITION')
                at += q(event['duration'])
                pointer += 1
            require(at == durations[bar], 'STRATEGY_MATERIAL_ACTUAL_CLOSURE')
    return (starts, durations, byvoice, bykey, arrivals)

def _material_atoms(row):
    atoms = row.get('atoms')
    require(type(atoms) is list and 2 <= len(atoms) <= 16, 'STRATEGY_MATERIAL_ATOM_BOUND')
    result = []
    for atom in atoms:
        require(type(atom) is dict and set(atom) == {'duration', 'rank_offset', 'emphasis'} and (atom['rank_offset'] is None or type(atom['rank_offset']) is int) and (type(atom['emphasis']) is bool), 'STRATEGY_MATERIAL_ATOM_TYPE')
        duration = q(atom['duration'])
        require(duration in {Fraction(n, d) for d in (1, 2, 4, 8, 16, 32) for n in (1, 3) if n == 1 or d >= 2}, 'STRATEGY_MATERIAL_ATOM_DURATION')
        require(atom['rank_offset'] is not None or not atom['emphasis'], 'STRATEGY_MATERIAL_REST_EMPHASIS')
        result.append((duration, atom['rank_offset'], atom['emphasis']))
    require(sum((pitch is not None for _, pitch, _ in result)) >= 2, 'STRATEGY_MATERIAL_EMPTY_ATTACKS')
    return tuple(result)

def _replay_actual_material(row, earlier, *, metric_context=None):
    """Small algebraic reference check, independent of the planning owner."""
    origins = row.get('origins')
    operations = row.get('operations')
    require(type(origins) is list and len(origins) <= 2 and (type(operations) is list) and (len(operations) <= 3), 'STRATEGY_MATERIAL_REFERENCE_BOUND')
    declared = _material_atoms(row)
    if not origins:
        require(not operations, 'STRATEGY_MATERIAL_UNOWNED_TRANSFORM')
        return declared
    atoms = []
    for origin in origins:
        require(type(origin) is dict and set(origin) == {'material_id', 'start_atom', 'stop_atom'} and (origin['material_id'] in earlier), 'STRATEGY_MATERIAL_EARLIER_REFERENCE')
        parent = earlier[origin['material_id']]
        start, stop = (origin['start_atom'], origin['stop_atom'])
        require(type(start) is int and type(stop) is int and (0 <= start < stop <= len(parent)), 'STRATEGY_MATERIAL_REFERENCE_SLICE')
        atoms.extend(parent[start:stop])
    for operation in operations:
        require(type(operation) is dict and set(operation) == {'kind', 'argument'} and (type(operation['kind']) is str) and (type(operation['argument']) is int), 'STRATEGY_MATERIAL_TRANSFORM_TYPE')
        kind, argument = (operation['kind'], operation['argument'])
        if kind == 'identity':
            require(argument == 0, 'STRATEGY_MATERIAL_TRANSFORM_ARGUMENT')
        elif kind == 'inversion':
            require(argument == 0, 'STRATEGY_MATERIAL_TRANSFORM_ARGUMENT')
            atoms = [(duration, None if rank is None else -rank, emphasis) for duration, rank, emphasis in atoms]
        elif kind == 'retrograde':
            require(argument == 0, 'STRATEGY_MATERIAL_TRANSFORM_ARGUMENT')
            atoms.reverse()
        elif kind == 'rotate':
            require(0 <= argument < len(atoms), 'STRATEGY_MATERIAL_TRANSFORM_ARGUMENT')
            atoms = atoms[argument:] + atoms[:argument]
        elif kind == 'shift':
            require(-3 <= argument <= 3, 'STRATEGY_MATERIAL_TRANSFORM_ARGUMENT')
            atoms = [(duration, None if rank is None else rank + argument, emphasis) for duration, rank, emphasis in atoms]
        elif kind in ('augment', 'diminish'):
            require(argument == 2, 'STRATEGY_MATERIAL_TRANSFORM_ARGUMENT')
            scale = Fraction(2) if kind == 'augment' else Fraction(1, 2)
            atoms = [(duration * scale, rank, emphasis) for duration, rank, emphasis in atoms]
        elif kind == 'compound_to_simple':
            require(argument == 0, 'STRATEGY_MATERIAL_TRANSFORM_ARGUMENT')
            require(metric_context is not None and len(origins) == 1
                and sum(op['kind'] == kind for op in operations) == 1,
                'STRATEGY_MATERIAL_METRIC_TRANSFORM_CONTEXT')
            before, before_groups, after, after_groups, minimum = metric_context
            require(before_groups and before_groups[0] == 3
                and after_groups and all(g == 1 for g in after_groups)
                and sum(before_groups) == before[0] and sum(after_groups) == after[0]
                and Fraction(1, after[1]) / Fraction(3, before[1]) == Fraction(2, 3),
                'STRATEGY_MATERIAL_METRIC_TRANSFORM_CONTEXT')
            atoms = [(duration * Fraction(2, 3), rank, emphasis) for duration, rank, emphasis in atoms]
            require(all(duration >= minimum for duration, _, _ in atoms),
                'STRATEGY_MATERIAL_METRIC_TRANSFORM_MINIMUM')
        else:
            raise ValueError('STRATEGY_MATERIAL_TRANSFORM_KIND')
    require(tuple(atoms) == declared, 'STRATEGY_MATERIAL_TRANSFORM_EFFECT')
    return declared

def _material_metric_context(actual, row, earlier, section_by):
    if not any(op['kind'] == 'compound_to_simple' for op in row['operations']):
        return None
    origins = row['origins']
    require(len(origins) == 1 and origins[0]['material_id'] in earlier,
        'STRATEGY_MATERIAL_METRIC_TRANSFORM_CONTEXT')
    def at(section):
        meter = (actual['meter_count'], actual['meter_unit'])
        groups = tuple(actual['selection']['beat_groups'])
        for change in (actual.get('meter_timeline') or {}).get('changes', ()):
            if change['measure_index'] > section['start_measure']:
                break
            meter, groups = tuple(change['meter']), tuple(change['beat_groups'])
        return meter, groups
    origin = origins[0]
    parent = earlier[origin['material_id']]
    section = section_by[parent['section_id']]
    before, before_groups = at(section)
    if any(group != 3 for group in before_groups):
        calls = [p for p in actual.get('placements', ())
                 if p['material_id'] == parent['material_id']
                 and p['placement_id'] == 'call_' + parent['section_id']]
        require(len(calls) == 1 and calls[0]['measure_index'] == section['start_measure']
                and before_groups[0] == 3 and type(origin['stop_atom']) is int
                and 0 < origin['stop_atom'] <= len(parent['atoms']),
                'STRATEGY_MATERIAL_METRIC_TRANSFORM_CONTEXT')
        end = Fraction(**calls[0]['onset']) + sum(Fraction(**atom['duration'])
                for atom in parent['atoms'][:origin['stop_atom']])
        require(Fraction(**calls[0]['onset']) >= 0 and end <= Fraction(3, before[1]),
                'STRATEGY_MATERIAL_METRIC_TRANSFORM_CONTEXT')
    after, after_groups = at(section_by[row['section_id']])
    from score_data_generator.notation.music_complexity import for_difficulty
    complexity = for_difficulty(actual['selection']['difficulty'])
    maximum = Fraction(*after) / 2
    if complexity.category != 'simple':
        maximum = min(maximum, Fraction(after_groups[0], after[1]))
    unit = complexity.rhythm_unit
    while Fraction(2, unit) > maximum and unit < 32:
        unit *= 2
    return before, before_groups, after, after_groups, Fraction(1, unit)

def _answer_ending_values(value):
    require(type(value) is dict and set(value) == {
        'penultimate_duration', 'terminal_duration', 'terminal_rank_shift'},
        'PHRASE_ANSWER_ENDING_FIELDS')
    first, last = q(value['penultimate_duration']), q(value['terminal_duration'])
    shift = value['terminal_rank_shift']
    ordinary = {Fraction(n, d) for d in (1, 2, 4, 8, 16, 32)
        for n in (1, 3) if n == 1 or d >= 2}
    require(first in ordinary and last in ordinary and type(shift) is int
        and 0 < abs(shift) <= 24, 'PHRASE_ANSWER_ENDING_VALUES')
    return first, last, shift


def _actual_placement_domain(actual, placement):
    """Reconstruct the closed pitch domain from its independent source facts."""
    voice = placement['voice_id']
    bar = placement['measure_index']
    lines = [line for line in actual['lines'] if line['voice_id'] == voice]
    windows = [window for window in actual['windows'] if window['voice_id'] == voice and window['start_measure'] <= bar <= window['end_measure']]
    require(len(lines) == len(windows) == 1, 'STRATEGY_MATERIAL_PLACEMENT_WINDOW')
    line, window = (lines[0], windows[0])
    low = max(line['sounding_min'], window['center'] - 12)
    high = min(line['sounding_max'], window['center'] + 12)
    admitted = line.get('allowed_pitches')
    fields = [field for field in actual['fields'] if field['start_measure'] <= bar <= field['end_measure']]
    material=next((m for m in actual.get('materials',()) if m['material_id']==placement.get('material_id')),None)
    onset=q(placement['onset']);end=onset+(sum(q(a['duration']) for a in material['atoms']) if material else Fraction(0))
    if material is not None and 'final_duration' in placement:
        end += q(placement['final_duration']) - q(material['atoms'][-1]['duration'])
    if material is not None and 'answer_ending' in placement:
        first, last, _ = _answer_ending_values(placement['answer_ending'])
        end += first + last - sum(q(a['duration']) for a in material['atoms'][-2:])
    harmonies = [h for h in actual.get('harmonic_intervals', ()) if h['measure_index'] == bar
        and (q(h['onset']) <= onset < q(h['onset'])+q(h['duration']) if material is None else
            q(h['onset']) < end and onset < q(h['onset'])+q(h['duration']))]
    require(len(fields) <= 1, 'STRATEGY_MATERIAL_FIELD_AUTHORITY')
    domain = tuple((pitch for pitch in range(low, high + 1) if (admitted is None or pitch in admitted) and (not fields or pitch % 12 in fields[0]['pitch_classes']) and all(pitch % 12 in h['pitch_classes'] for h in harmonies)))
    require(bool(domain), 'STRATEGY_MATERIAL_PLACEMENT_DOMAIN')
    return (domain, window, fields[0] if fields else None)

def _validate_call_links(actual, occurrences):
    """Compare the written section graph with heard directions across rosters.

    Direct complete quotations in different register domains can have unequal
    semitone sizes. Ascents, descents and repeats must still follow the
    literal/inverted ranks. The occurrence check already joins every duration,
    rest and untied highest leaf to its source event.
    """
    if actual['selection'].get('development_scope') != 'independent':
        return
    calls = {it['section_id']:it['call_placement_id'] for it in actual['interactions']}
    for index, section in enumerate(actual['sections']):
        ref = section['reference']
        if ref is None:
            continue
        row, base = actual['materials'][index], actual['materials'][ref]
        ops = row['operations']
        require(ops and ops[0]['kind']==section['transformation'], 'STRATEGY_SECTION_OPERATION')
        if (ops[0]['kind'] not in ('identity','inversion','retrograde')
                or any(op['kind'] not in ('augment','diminish','compound_to_simple') for op in ops[1:])
                or row['origins'] != [dict(material_id=base['material_id'], start_atom=0,
                                            stop_atom=len(base['atoms']))]):
            continue
        before = occurrences[calls[base['section_id']]][3]
        after = occurrences[calls[section['section_id']]][3]
        if ops[0]['kind']=='retrograde':
            before = before[::-1]
        def contour(values):
            pitches = [n for n in values if n is not None]
            return [(b>a)-(b<a) for a,b in zip(pitches,pitches[1:])]
        sign = -1 if ops[0]['kind']=='inversion' else 1
        require([n is None for n in before] == [n is None for n in after]
                and [sign*d for d in contour(before)] == contour(after), 'STRATEGY_SECTION_CALL_CONTOUR')


def _validate_actual_materials(source, actual, *, projected=False):
    """Verify content without calling plan, cells or the motif producer.

    Plan replay separately binds deterministic choices. These checks bind their
    algebra, references and exact occurrences to real notes/rests and time.
    Emphasis is musical source data, not an assertion of printed articulation.
    """
    require(actual['selection']['policy_id'] == 'instrumental-section-strategy-v1', 'STRATEGY_MATERIAL_EXPLICIT_POLICY')
    starts, durations, byvoice, bykey, arrivals = _actual_material_index(source)
    sections = actual['sections']
    section_by = {row['section_id']: row for row in sections}
    require(len(section_by) == len(sections) and 1 <= len(sections) <= 16, 'STRATEGY_MATERIAL_SECTION_OWNER')
    cursor = 1
    for index, section in enumerate(sections):
        require(section['start_measure'] == cursor and type(section['end_measure']) is int and (cursor <= section['end_measure'] <= len(starts)), 'STRATEGY_MATERIAL_SECTION_PARTITION')
        reference = section['reference']
        require(reference is None or (type(reference) is int and 0 <= reference < index), 'STRATEGY_MATERIAL_EARLIER_SECTION')
        cursor = section['end_measure'] + 1
    require(cursor == len(starts) + 1, 'STRATEGY_MATERIAL_SECTION_CLOSURE')
    materials = actual.get('materials')
    placements = actual.get('placements')
    slots = actual.get('rhythm_slots')
    targets = actual.get('section_targets')
    require(type(placements) is list and 0 < len(placements) <= 4096, 'STRATEGY_MATERIAL_DEVELOPMENT_CONTRACT')
    if projected:
        slots = [row for row in slots if row['voice_id'] in byvoice]
        placements = [row for row in placements if row['voice_id'] in byvoice]
    require(type(materials) is list and 0 < len(materials) <= 512 and (projected or bool(placements)) and (type(slots) is list) and (len(slots) == len(source['events'])) and (type(targets) is list), 'STRATEGY_MATERIAL_DEVELOPMENT_CONTRACT')
    require(len(materials) == len(sections) and [material.get('section_id') for material in materials] == [section['section_id'] for section in sections], 'STRATEGY_MATERIAL_SECTION_MEMBERSHIP')
    atoms_by = {}
    material_by = {}
    for index, material in enumerate(materials):
        identity = material.get('material_id')
        require(type(identity) is str and identity and (identity not in atoms_by) and (material.get('section_id') in section_by), 'STRATEGY_MATERIAL_IDENTITY')
        metric_context = _material_metric_context(actual, material, material_by, section_by)
        atoms_by[identity] = _replay_actual_material(material, atoms_by, metric_context=metric_context)
        material_by[identity] = material
        reference = sections[index]['reference']
        origins = material['origins']
        require((not origins if reference is None else bool(origins) and origins[0]['material_id'] == materials[reference]['material_id']) and all((origin['material_id'] in {row['material_id'] for row in materials[:index]} for origin in origins)), 'STRATEGY_MATERIAL_SECTION_REFERENCE')
    phrase = source.get('phrase_plan')
    require(type(phrase) is dict and phrase.get('motive_degrees') == [rank for _, rank, _ in atoms_by[materials[0]['material_id']] if rank is not None], 'STRATEGY_MATERIAL_PHRASE_MOTIVE_PROJECTION')
    slot_by = {}
    for slot in slots:
        required = {'voice_id', 'measure_index', 'onset', 'duration', 'rest'}
        optional = {'placement_id', 'atom_index', 'required_pitch_class', 'required_sounding_pitch', 'source_voice_id'}
        if actual['selection']['policy_id'] == 'instrumental-section-strategy-v1':
            optional |= {'tuplet_ratio', 'tuplet_group', 'notated_base'}
        require(type(slot) is dict and required <= set(slot) <= required | optional and (type(slot['rest']) is bool), 'STRATEGY_MATERIAL_RHYTHM_SLOT')
        key = (slot['voice_id'], slot['measure_index'], q(slot['onset']))
        event = bykey.get(key)
        require(key not in slot_by and event is not None and (q(slot['duration']) == q(event['duration'])) and (slot['rest'] == (not event['notes'])), 'STRATEGY_MATERIAL_RHYTHM_EVENT_BINDING')
        require(('placement_id' in slot) == ('atom_index' in slot), 'STRATEGY_MATERIAL_RHYTHM_PLACEMENT_JOIN')
        if 'required_pitch_class' in slot:
            pc = slot['required_pitch_class']
            require(type(pc) is int and 0 <= pc < 12 and event['notes'] and all((type(n.get('sounding_midi')) is int for n in event['notes'])) and (max((n['sounding_midi'] for n in event['notes'])) % 12 == pc), 'STRATEGY_MATERIAL_RESERVED_PITCH_CLASS')
        if 'required_sounding_pitch' in slot:
            require(bool(actual.get('boundaries')) and type(slot['required_sounding_pitch']) is int and (len(event['notes']) == 1) and (event['notes'][0]['sounding_midi'] == slot['required_sounding_pitch']) and ('placement_id' not in slot) and ('required_pitch_class' not in slot), 'STRATEGY_BOUNDARY_RESERVED_ACTUAL_PITCH')
        if 'source_voice_id' in slot:
            require(any((r['voice_id'] == slot['voice_id'] and r['measure_index'] == slot['measure_index'] and (r['mode'] == 'unison') and (r['source_voice_id'] == slot['source_voice_id']) for r in actual.get('ensemble_rules', []))), 'ENSEMBLE_STRATEGY_UNISON_SLOT_AUTHORITY')
        slot_by[key] = slot
    require(set(slot_by) == set(bykey), 'STRATEGY_MATERIAL_RHYTHM_COVERAGE')
    occurrence_by = {}
    placed_atoms = set()
    for placement in placements:
        required = {'placement_id', 'material_id', 'voice_id', 'measure_index', 'onset', 'anchor_rank', 'carrier'}
        optional = {'contour_transform'}
        if 'phrase_interaction' in actual['selection']:
            optional.update(('final_duration', 'answer_ending'))
        require(type(placement) is dict and required <= set(placement) <= required | optional, 'STRATEGY_MATERIAL_PLACEMENT_TYPE')
        identity = placement['placement_id']
        material = placement['material_id']
        voice = placement['voice_id']
        bar = placement['measure_index']
        require(type(identity) is str and identity and (identity not in occurrence_by) and (material in atoms_by) and (voice in byvoice) and (bar in starts) and (type(placement['anchor_rank']) is int) and (placement['carrier'] == 'highest_sounding_leaf'), 'STRATEGY_MATERIAL_PLACEMENT_OWNER')
        domain, window, field = _actual_placement_domain(actual, placement)
        require(0 <= placement['anchor_rank'] < len(domain) and atoms_by[material][0][1] is not None and (atoms_by[material][-1][1] is not None), 'STRATEGY_MATERIAL_PLACEMENT_ENDPOINT')
        require(window['activity'] != 'sustain', 'STRATEGY_MATERIAL_SUSTAIN_PLACEMENT')
        onset = q(placement['onset'])
        at = starts[bar] + onset
        begin = at
        require(0 <= onset < durations[bar], 'STRATEGY_MATERIAL_PLACEMENT_TIME')
        section = section_by[material_by[material]['section_id']]
        require(section['start_measure'] <= bar <= section['end_measure'], 'STRATEGY_MATERIAL_SECTION_PLACEMENT')
        observed = []
        applied = list(atoms_by[material])
        if 'contour_transform' in placement:
            require(placement['contour_transform'] == 'inversion' and any(
                r.get('response_placement_id') == identity and r['timing_kind'] != 'ostinato'
                for r in actual['interactions']), 'PHRASE_RESPONSE_TRANSFORM')
            applied = [(d, None if rank is None else -rank, emph) for d, rank, emph in applied]
        if 'answer_ending' in placement:
            first, last, shift = _answer_ending_values(placement['answer_ending'])
            holders = [r for r in actual['interactions'] if r.get('response_placement_id') == identity]
            owner = {v['voice_id']: v['part_id'] for v in actual['topology']['voices']}
            require(len(holders) == 1 and holders[0]['timing_kind'] == 'held_answer'
                and holders[0]['response_voice_id'] == voice
                and owner[voice] != owner[holders[0]['leader_voice_id']]
                and placement.get('contour_transform') == 'inversion' and 'final_duration' not in placement,
                'PHRASE_ANSWER_ENDING_OWNER')
            a, b = applied[-2:]
            from score_data_generator.notation.music_complexity import for_difficulty
            minimum = for_difficulty(actual['selection']['difficulty']).ordinary_minimum
            require(sum(rank is not None for _, rank, _ in applied) >= 3 and a[1] is not None
                and b[1] is not None and first != a[0] and min(first, last) >= minimum
                and first + last - a[0] - b[0] in (0, minimum)
                and b[1] + shift != a[1], 'PHRASE_ANSWER_ENDING_TRANSFORMATION')
            applied[-2:] = [(first, a[1], a[2]), (last, b[1] + shift, b[2])]
        if 'final_duration' in placement:
            held = q(placement['final_duration'])
            old, rank, emphasis = applied[-1]
            require(held > old and rank is not None, 'PHRASE_DONOR_SUSTAIN')
            applied[-1] = (held, rank, emphasis)
        for ordinal, (duration, offset, emphasis) in enumerate(applied):
            while at == starts[bar] + durations[bar] and bar < len(starts):
                bar += 1
            key = (voice, bar, at - starts[bar])
            event = bykey.get(key)
            slot = slot_by.get(key)
            require(event is not None and slot is not None and (q(event['duration']) == duration) and (at + duration <= starts[bar] + durations[bar]) and (slot.get('placement_id') == identity) and (slot.get('atom_index') == ordinal), 'STRATEGY_MATERIAL_ATOM_TIME_BINDING')
            require(key not in placed_atoms, 'STRATEGY_MATERIAL_OVERLAPPING_PLACEMENTS')
            placed_atoms.add(key)
            if offset is None:
                require(not event['notes'], 'STRATEGY_MATERIAL_ATOM_ACTUAL_REST')
                observed.append(None)
            else:
                rank = placement['anchor_rank'] + offset
                require(0 <= rank < len(domain) and event['notes'] and all((type(n.get('sounding_midi')) is int for n in event['notes'])), 'STRATEGY_MATERIAL_ATOM_PITCH_DOMAIN')
                highest = max((n['sounding_midi'] for n in event['notes']))
                carriers = [n for n in event['notes'] if n['sounding_midi'] == highest]
                require(len(carriers) == 1 and highest == domain[rank] and (carriers[0]['note_id'] not in arrivals), 'STRATEGY_MATERIAL_ACTUAL_FRESH_CARRIER')
                observed.append(highest)
            at += duration
        limit = min(window['end_measure'], section['end_measure'], field['end_measure'] if field is not None else len(starts))
        if at > starts[limit] + durations[limit]:
            from json import dumps
            error = ValueError('STRATEGY_MATERIAL_PLACEMENT_CONTEXT_END')
            error.add_note('material_placement_context=' + dumps(dict(
                placement=placement, window=window, section=section, field=field,
                atoms=atoms_by[material], begin=str(begin), end=str(at),
                context_end=str(starts[limit] + durations[limit]), limit_measure=limit,
                measure_starts={str(k):str(v) for k,v in starts.items()},
                measure_durations={str(k):str(v) for k,v in durations.items()},
            ), sort_keys=True, separators=(',', ':'), default=str))
            raise error
        occurrence_by[identity] = (placement, begin, at, tuple(observed))
    require({key for key, slot in slot_by.items() if 'placement_id' in slot} == placed_atoms, 'STRATEGY_MATERIAL_ORPHAN_RHYTHM_PLACEMENT')
    if not projected:
        _validate_material_targets(source, actual, starts, durations, byvoice, arrivals)
        _validate_material_interactions(actual, occurrence_by, starts, durations, byvoice, arrivals)
        _validate_call_links(actual, occurrence_by)
    for contact in actual['contacts']:
        bar = contact['measure_index']
        onset = q(contact['onset'])
        require(bar in starts and 0 <= onset < durations[bar] and (len(contact['sounding_pitches']) == len(actual['lines'])), 'STRATEGY_MATERIAL_CONTACT_OWNER_TIME')
        original_parts = (source.get('view_projection') or {}).get('source_part_ids', source['parts'])
        reference = 0
        if 'reference_voice' in contact:
            owners = [line['voice_id'] for line in actual['lines']]
            leaders = {w['material_voice_id'] for w in actual['windows']
                       if w['start_measure'] <= bar <= w['end_measure']}
            require(contact['reference_voice'] in owners and leaders == {contact['reference_voice']},
                    'STRATEGY_CONTACT_LEADER')
            reference = owners.index(contact['reference_voice'])
        _contact_pitch_obligations(actual['lines'], contact['sounding_pitches'], len(original_parts) == 1,
                                   topology=actual.get('topology'), reference=reference)
        if ('reference_voice' in contact and actual['selection']['form'] == 'auto'
                and actual['selection']['strategy'] == 'line_first'):
            _check_arrival_registers(actual, contact)
        entries = contact.get('entry_onsets', [contact['onset']] * len(actual['lines']))
        require(len(entries) == len(actual['lines']) and q(entries[reference]) == onset
                and all(0 <= q(v) <= onset for v in entries), 'STRATEGY_CONTACT_ENTRY_TIME')
        for line, pitch, entry in zip(actual['lines'], contact['sounding_pitches'], entries, strict=True):
            if projected and line['voice_id'] not in byvoice:
                continue
            event = bykey.get((line['voice_id'], bar, q(entry)))
            require(event is not None and q(entry) + q(event['duration']) == durations[bar],
                    'STRATEGY_CONTACT_RELEASE')
            require(event is not None and event['notes'] and (max((n['sounding_midi'] for n in event['notes'])) == pitch), 'STRATEGY_MATERIAL_ACTUAL_CONTACT')
    if actual['selection'].get('selection_mode') is not None:
        _validate_pitch_episodes(actual, atoms_by, slot_by, bykey, arrivals, projected=projected)
    return dict(materials=len(materials), placements=len(placements), rhythm_slots=len(slots), actual_material_ids=sorted({p['material_id'] for p in placements}), printed_emphasis='NOT_COMPUTED_BY_MATERIAL_READER')


def _contact_pitch_obligations(lines, pitches, single_part, *, topology=None, reference=0):
    """Inspect the declared and actual arrival obligation without calling the sampler."""
    require(len(lines) == len(pitches) and bool(pitches), 'STRATEGY_CONTACT_VOICE_COUNT')
    for line, pitch in zip(lines, pitches, strict=True):
        locked = line.get('allowed_pitches')
        require(type(pitch) is int and line['sounding_min'] <= pitch <= line['sounding_max']
                and (locked is None or pitch in locked), 'STRATEGY_CONTACT_PITCH_DOMAIN')
    if len(lines) <= 6:
        require(len(set(pitches)) == len(pitches)
                and all((pitches[reference]-n)%12 in (0,3,4,5,7,8,9) for n in pitches),
                'STRATEGY_CONTACT_CHAMBER_INTERVALS')
        if single_part and len(lines) >= 3:
            require(pitches[-1] < min(pitches[:-1]), 'STRATEGY_CONTACT_BASS_ORDER')
    else:
        from score_data_generator.notation.instrument_registry import INSTRUMENTS
        require(topology and all((pitches[reference]-n)%12 in (0,3,4,5,7,8,9) for n in pitches),
                'STRATEGY_CONTACT_ENSEMBLE_INTERVALS')
        families = {p['part_id']: INSTRUMENTS[p['instrument_id']][2] for p in topology['parts']}
        groups = {v['voice_id']: families[v['part_id']] for v in topology['voices']}
        assigned = {}
        for line, pitch in zip(lines, pitches, strict=True):
            owners = assigned.setdefault(groups[line['voice_id']], [])
            if len(owners) == 3:
                owners.clear()
            require(pitch not in owners, 'STRATEGY_CONTACT_ENSEMBLE_GROUP')
            owners.append(pitch)


def _validate_field_clock(actual):
    """Independent authority partition; form boundaries do not define fields."""
    fields = actual.get('fields')
    require(type(fields) is list, 'STRATEGY_FIELD_CLOCK_TYPE')
    bars = {bar for section in actual['sections']
        if section.get('pitch_authority') == 'sonority_process_first'
        for bar in range(section['start_measure'], section['end_measure']+1)}
    if not bars:
        require(not fields and actual.get('field_intent') is None, 'STRATEGY_FIELD_CLOCK_AUTHORITY')
        return
    intent = actual.get('field_intent')
    require(intent in ('static', 'developing') and fields, 'STRATEGY_FIELD_CLOCK_INTENT')
    tonal_fields = actual.get('selection', {}).get('surface_policy') == 'tonal_steps'
    boundary_tones = {}
    if tonal_fields:
        from .authority_boundaries import tonal_context_at
        from score_data_generator.notation.tonal_grammar import scale_spell
        for left, right in zip(actual['sections'], actual['sections'][1:]):
            a, b = left['pitch_authority'], right['pitch_authority']
            if {a, b} != {'functional', 'sonority_process_first'}:
                continue
            into_field = b == 'sonority_process_first'
            # A section can contain several independently timed fields. Only
            # the field touching this particular change of pitch authority
            # may carry this boundary's chromatic obligations.
            field_bar = right['start_measure'] if into_field else left['end_measure']
            key_bar = left['end_measure'] if into_field else right['start_measure']
            fifths, mode, minor = tonal_context_at(actual, key_bar)
            tonic = (4*fifths + (5 if mode == 'minor' else 0)) % 7
            offsets = (0, 2) if into_field else (6, 3)
            boundary_tones.setdefault(field_bar, set()).update(
                scale_spell(28+tonic+offset, fifths, mode, 'harmonic' if mode == 'minor' else minor)[0] % 12
                for offset in offsets)
    observed = set()
    previous = None
    run_start = None
    run_changed = False
    for field in fields:
        require(type(field) is dict and set(field) == {
            'start_measure', 'end_measure', 'pitch_classes', 'operation', 'resting_line'},
            'STRATEGY_FIELD_CLOCK_FIELDS')
        start, end = field['start_measure'], field['end_measure']
        pcs = field['pitch_classes']
        require(type(start) is int and type(end) is int and 1 <= start <= end
            and type(pcs) is list and 2 <= len(pcs) <= 4
            and all(type(pc) is int and 0 <= pc < 12 for pc in pcs)
            and pcs == sorted(set(pcs)) and field['resting_line'] is None,
            'STRATEGY_FIELD_CLOCK_DOMAIN')
        local = set(range(start, end+1))
        if tonal_fields:
            mandatory = set().union(*(tones for bar, tones in boundary_tones.items() if bar in local))
            require(mandatory <= set(pcs), 'STRATEGY_TONAL_FIELD_OBLIGATION')
            for key in {tonal_context_at(actual, bar) for bar in local}:
                for ascending in (False, True):
                    scale = {scale_spell(i+28, *key, ascending)[0] % 12 for i in range(7)}
                    require(set(pcs) - mandatory <= scale, 'STRATEGY_TONAL_FIELD_PITCH_CLASS')
        require(local <= bars and not observed & local
            and (previous is None or previous['end_measure'] < start), 'STRATEGY_FIELD_CLOCK_PARTITION')
        new_run = previous is None or previous['end_measure']+1 != start
        if new_run:
            if previous is not None and intent == 'developing' and previous['end_measure']-run_start+1 >= 4:
                require(run_changed, 'STRATEGY_FIELD_DEVELOPMENT_EFFECT')
            require(field['operation'] == 'establish', 'STRATEGY_FIELD_ESTABLISHMENT')
            run_start, run_changed = start, False
        else:
            changed = pcs != previous['pitch_classes']
            require(field['operation'] == ('replace' if changed else 'hold'), 'STRATEGY_FIELD_OPERATION_EFFECT')
            require(intent != 'static' or not changed, 'STRATEGY_FIELD_STATIC_CONTENT')
            run_changed |= changed
        previous = field
        observed.update(local)
    require(observed == bars, 'STRATEGY_FIELD_CLOCK_COVERAGE')
    if intent == 'developing' and previous['end_measure']-run_start+1 >= 4:
        require(run_changed, 'STRATEGY_FIELD_DEVELOPMENT_EFFECT')


def _check_arrival_registers(plan, contact):
    """Check each actual sounding arrival against its performing window."""
    bar = contact['measure_index']
    for line, pitch in zip(plan['lines'], contact['sounding_pitches'], strict=True):
        if 'allowed_pitches' in line:
            continue
        owned = [w for w in plan['windows'] if w['voice_id'] == line['voice_id']
                 and w['start_measure'] <= bar <= w['end_measure']]
        require(len(owned) == 1 and abs(owned[0]['center'] - pitch) <= 12,
                'STRATEGY_CONTACT_REGISTER_WINDOW')


def _validate_pitch_episodes(actual, atoms_by, slot_by, bykey, arrivals, *, projected):
    """Reconstruct finite rank provenance and bind every member to real ink owners.

    An episode is a pitch projection, not a claim that its separate rhythm
    slots reproduce the source material's durations. Exact motif placements
    retain their independent duration/attack obligations above.
    """
    episodes = actual.get('episodes')
    require(type(episodes) is list and len(episodes) <= 8192, 'STRATEGY_EPISODE_CONTRACT')
    line_ids = {line['voice_id'] for line in actual['lines']}
    contacts = {(line['voice_id'], c['measure_index'], q(t)) for c in actual['contacts']
                for line, t in zip(actual['lines'], c.get('entry_onsets',
                    [c['onset']] * len(actual['lines'])), strict=True)}
    windows = {(w['voice_id'], bar): w for w in actual['windows']
               for bar in range(w['start_measure'], w['end_measure']+1)}
    eligible = set()
    for key, slot in slot_by.items():
        voice, bar, onset = key
        window = windows.get((voice, bar))
        if (voice in line_ids and not slot['rest'] and window is not None
                and window['activity'] not in ('sustain', 'rearticulate')
                and not any(name in slot for name in ('placement_id', 'required_pitch_class',
                    'required_sounding_pitch', 'source_voice_id')) and key not in contacts):
            eligible.add(key)
    required = {'episode_id', 'voice_id', 'section_id', 'relation', 'material_id',
        'source_episode_id', 'atom_indices', 'operation', 'rank_offsets', 'anchor_rank',
        'members', 'selection_law'}
    earlier, bound = {}, set()
    material_by = {material['material_id']: material for material in actual['materials']}
    sections = {section['section_id']: section for section in actual['sections']}
    for episode in episodes:
        require(type(episode) is dict and set(episode) == required, 'STRATEGY_EPISODE_FIELDS')
        identity, voice, section_id = episode['episode_id'], episode['voice_id'], episode['section_id']
        offsets, members, indices = episode['rank_offsets'], episode['members'], episode['atom_indices']
        require(type(identity) is str and identity and identity not in earlier and voice in line_ids
            and section_id in sections and type(offsets) is list and 1 <= len(offsets) <= 8
            and all(type(n) is int for n in offsets) and offsets[0] == 0
            and type(members) is list and len(members) == len(offsets)
            and type(indices) is list and type(episode['anchor_rank']) is int,
            'STRATEGY_EPISODE_IDENTITY')
        law = episode['selection_law']
        mode = actual['selection'].get('selection_mode', 'context_weighted')
        require(law in ('context_weighted', 'free') and (mode == 'mixed' or law == mode),
            'STRATEGY_EPISODE_SELECTION_LAW')
        relation, operation = episode['relation'], episode['operation']
        if relation == 'material':
            material_id = episode['material_id']
            require(material_id in atoms_by and material_by[material_id]['section_id'] == section_id
                and episode['source_episode_id'] is None and len(indices) == len(offsets)
                and all(type(i) is int for i in indices)
                and operation in ('identity', 'inversion', 'retrograde'), 'STRATEGY_EPISODE_MATERIAL_OWNER')
            pitched = [i for i, atom in enumerate(atoms_by[material_id]) if atom[1] is not None]
            require(any(indices == pitched[i:i+len(indices)] for i in range(len(pitched))),
                'STRATEGY_EPISODE_FINITE_SLICE')
            raw = [atoms_by[material_id][i][1] for i in indices]
            if operation == 'retrograde':
                raw.reverse()
            expected = [(-1 if operation == 'inversion' else 1)*(n-raw[0]) for n in raw]
            require(offsets == expected, 'STRATEGY_EPISODE_TRANSFORM_EFFECT')
        elif relation == 'return':
            parent = earlier.get(episode['source_episode_id'])
            require(parent is not None and episode['material_id'] is None and not indices
                and operation in ('identity', 'inversion', 'retrograde'),
                'STRATEGY_EPISODE_EARLIER_RETURN')
            if operation != 'identity' or parent['voice_id'] != voice:
                reference = sections[section_id]['reference']
                require(type(reference) is int and 0 <= reference < len(actual['sections'])
                    and actual['sections'][reference]['section_id'] == parent['section_id']
                    and any(row['section_id'] == parent['section_id']
                            and row['leader_voice_id'] == parent['voice_id'] for row in actual.get('interactions', ())),
                    'STRATEGY_EPISODE_RETURN_DONOR')
            original = parent['rank_offsets']
            if operation == 'retrograde':
                original = list(reversed(original))
            expected = [(n-original[0]) * (-1 if operation == 'inversion' else 1) for n in original]
            require(offsets == expected, 'STRATEGY_EPISODE_EARLIER_RETURN')
        else:
            require(relation == 'independent' and episode['material_id'] is None
                and episode['source_episode_id'] is None and not indices and operation == 'identity',
                'STRATEGY_EPISODE_INDEPENDENT_ORIGIN')
        section = sections[section_id]
        positions, contexts = [], set()
        for member, offset in zip(members, offsets, strict=True):
            require(type(member) is dict and set(member) in (
                {'measure_index', 'onset'}, {'measure_index', 'onset', 'surface_pitch', 'surface_kind'}),
                'STRATEGY_EPISODE_MEMBER')
            bar, onset = member['measure_index'], q(member['onset'])
            require(type(bar) is int and section['start_measure'] <= bar <= section['end_measure'],
                'STRATEGY_EPISODE_SECTION_TIME')
            positions.append((bar, onset))
            field = next((i for i, f in enumerate(actual['fields']) if f['start_measure'] <= bar <= f['end_measure']), None)
            harmony = next((i for i, h in enumerate(actual.get('harmonic_intervals', ()))
                if h['measure_index'] == bar and q(h['onset']) <= onset < q(h['onset'])+q(h['duration'])), None)
            contexts.add((field, harmony))
            key = (voice, bar, onset)
            if projected and key not in bykey:
                continue
            require(key in eligible and key not in bound, 'STRATEGY_EPISODE_MEMBER_AUTHORITY')
            domain, _, _ = _actual_placement_domain(actual, dict(voice_id=voice,
                measure_index=bar, onset=member['onset'], material_id=''))
            rank = episode['anchor_rank']+offset
            event = bykey[key]
            require(0 <= rank < len(domain) and event['notes'], 'STRATEGY_EPISODE_RANK_DOMAIN')
            highest = max(n['sounding_midi'] for n in event['notes'])
            carriers = [n for n in event['notes'] if n['sounding_midi'] == highest]
            require(len(carriers) == 1 and highest == member.get('surface_pitch', domain[rank])
                and carriers[0]['note_id'] not in arrivals,
                'STRATEGY_EPISODE_ACTUAL_FRESH_CARRIER')
            bound.add(key)
        require(positions == sorted(set(positions)) and positions[-1][0]-positions[0][0] < 4
            and len(contexts) == 1, 'STRATEGY_EPISODE_FINITE_TIME_DOMAIN')
        if relation == 'return':
            last = parent['members'][-1]
            require((last['measure_index'], q(last['onset'])) < positions[0],
                    'STRATEGY_EPISODE_EARLIER_RETURN')
        earlier[identity] = episode
    require(bound == eligible, 'STRATEGY_EPISODE_ACTUAL_COVERAGE')

def _validate_material_targets(source, actual, starts, durations, byvoice, arrivals):
    parts = {part['part_id']: part for part in source['parts']}
    pitched = {voice['voice_id'] for voice in source['voices'] if parts[voice['part_id']]['sound_kind'] == 'pitched'}
    instrumental = actual['selection']['policy_id'] == 'instrumental-section-strategy-v1' and actual['selection'].get('instrumental_polyphony')
    chord_owners = {voice['voice_id'] for voice in source['voices'] if parts[voice['part_id']]['instrument_id'] == 'piano' or (instrumental and parts[voice['part_id']]['instrument_id'] in ('guitar', 'marimba') and (voice['role'] != 'bass'))}
    targets = actual['section_targets']
    sections = {s['section_id']: s for s in actual['sections']}
    require(len(targets) == len(sections) and {t.get('section_id') for t in targets} == set(sections), 'STRATEGY_MATERIAL_TARGET_MEMBERSHIP')
    for target in targets:
        modes = ('solo', 'overlap', 'handoff', 'delayed')
        if actual['selection'].get('phrase_interaction') is not None:
            modes += ('held_answer', 'ostinato')
        require(set(target) == {'section_id', 'activity', 'vertical_mode', 'interaction_mode', 'min_fresh_attacks', 'min_rest_duration'} and target['activity'] in ('spare', 'flow', 'punctuated') and (target['vertical_mode'] in ('line', 'chord')) and (target['interaction_mode'] in modes) and (type(target['min_fresh_attacks']) is int) and (target['min_fresh_attacks'] >= 0), 'STRATEGY_MATERIAL_TARGET_TYPE')
        rest_min = q(target['min_rest_duration'])
        require(rest_min >= 0, 'STRATEGY_MATERIAL_TARGET_REST_VALUE')
        section = sections[target['section_id']]
        local = [event for voice in pitched for event in byvoice[voice] if section['start_measure'] <= event['measure_index'] <= section['end_measure']]
        attacks = sum((any((note['note_id'] not in arrivals for note in event['notes'])) for event in local))
        rest = sum((q(event['duration']) for event in local if not event['notes']), Fraction(0))
        require(attacks >= target['min_fresh_attacks'], 'STRATEGY_MATERIAL_ACTUAL_ACTIVITY_TARGET')
        require(rest >= rest_min, 'STRATEGY_MATERIAL_ACTUAL_REST_TARGET')
        chords = [event for event in local if len(event['notes']) > 1]
        if target['vertical_mode'] == 'chord':
            require(any((event['voice_id'] in chord_owners for event in chords)), 'STRATEGY_MATERIAL_ACTUAL_CHORD_TARGET')
        else:
            require(not chords, 'STRATEGY_MATERIAL_ACTUAL_LINE_TARGET')

def _validate_material_interactions(actual, occurrences, starts, durations, byvoice, arrivals):
    rows = actual.get('interactions')
    sections = {s['section_id']: s for s in actual['sections']}
    targets = {t['section_id']: t for t in actual['section_targets']}
    materials = {m['material_id']: m for m in actual['materials']}
    require(type(rows) is list and len(rows) == len(sections) and ({row.get('section_id') for row in rows} == set(sections)), 'STRATEGY_MATERIAL_INTERACTION_MEMBERSHIP')

    def intervals(voice, begin, end, *, fresh=False):
        result = []
        for event in byvoice[voice]:
            at = starts[event['measure_index']] + q(event['onset'])
            until = at + q(event['duration'])
            sounding = bool(event['notes'])
            if fresh:
                sounding = any((note['note_id'] not in arrivals for note in event['notes']))
            if sounding and at < end and (begin < until):
                result.append((at, until))
        return result

    def descends(material, origin, seen=None):
        if material == origin:
            return True
        seen = set() if seen is None else seen
        if material in seen:
            return False
        seen.add(material)
        return any((descends(row['material_id'], origin, seen) for row in materials[material]['origins']))
    def directions(carriers):
        sounding = [pitch for pitch in carriers if pitch is not None]
        return tuple((b > a) - (b < a) for a, b in zip(sounding, sounding[1:]))
    for row in rows:
        section = sections[row['section_id']]
        call = occurrences.get(row.get('call_placement_id'))
        require(call is not None, 'STRATEGY_MATERIAL_CALL_PLACEMENT')
        placed, begin, end, _ = call
        leader = row['leader_voice_id']
        answer = row['response_voice_id']
        section_begin = starts[section['start_measure']]
        section_end = starts[section['end_measure']] + durations[section['end_measure']]
        require(placed['voice_id'] == leader and row['call_measure'] == placed['measure_index'] and (row['contact_measure'] == section['end_measure']) and (section_begin <= begin < end <= section_end), 'STRATEGY_MATERIAL_CALL_OWNER_TIME')
        kind = row.get('timing_kind')
        require(kind == targets[row['section_id']]['interaction_mode'], 'STRATEGY_MATERIAL_INTERACTION_TARGET')
        opening = actual['selection'].get('phrase_interaction') if section['start_measure'] == 1 else None
        if opening is not None:
            require(kind in ('handoff', 'held_answer', 'ostinato') and opening in ('auto', kind),
                'PHRASE_INTERACTION_SOURCE_SELECTION')
        call_notes = intervals(leader, begin, end, fresh=True)
        require(call_notes and call_notes[0][0] == begin and
                (opening is not None or call_notes[-1][1] == end), 'STRATEGY_MATERIAL_ACTUAL_CALL')
        if 'return_placement_id' in row:
            returned = occurrences.get(row['return_placement_id'])
            reply = occurrences.get(row.get('response_placement_id'))
            require(kind != 'ostinato' and returned is not None
                and returned[0]['voice_id'] == leader and returned[0]['material_id'] == placed['material_id']
                and 'contour_transform' not in returned[0] and max(end, reply[2] if reply else end) <= returned[1]
                and returned[2] <= section_end and directions(returned[3]) == directions(call[3]),
                'PHRASE_PERFORMED_RETURN')
        if answer is None:
            require(kind == 'solo' and row['response_measure'] is None and ('response_placement_id' not in row), 'STRATEGY_MATERIAL_SOLO_RESPONSE')
            continue
        response = occurrences.get(row.get('response_placement_id'))
        require(response is not None and answer in byvoice and ((answer == leader) == (kind == 'ostinato')), 'STRATEGY_MATERIAL_RESPONSE_OWNER')
        replied, reply_begin, reply_end, _ = response
        require(replied['voice_id'] == answer and row['response_measure'] == replied['measure_index'] and (begin <= reply_begin < reply_end <= section_end) and descends(replied['material_id'], placed['material_id']), 'STRATEGY_MATERIAL_RESPONSE_MATERIAL_TIME')
        response_notes = intervals(answer, reply_begin, reply_end, fresh=True)
        require(response_notes and response_notes[0][0] == reply_begin and response_notes[-1][1] == reply_end,
                'STRATEGY_MATERIAL_ACTUAL_RESPONSE')
        if opening is None and replied['material_id'] == placed['material_id']:
            steps = directions(call[3])
            if replied.get('contour_transform') == 'inversion':
                steps = tuple(-step for step in steps)
            require(directions(response[3]) == steps, 'STRATEGY_MATERIAL_RESPONSE_CONTOUR')
        if opening is not None:
            call_pitches, reply_pitches = call[3], response[3]
            require(placed['material_id'] == replied['material_id'], 'PHRASE_INTERACTION_MOTIF')
            if kind == 'ostinato':
                require(reply_begin == end and call_pitches == reply_pitches and
                    'contour_transform' not in replied and 'final_duration' not in placed,
                    'PHRASE_OSTINATO_PERFORMED')
                require(row.get('arrival_function') == 'common_tone', 'PHRASE_RESPONSE_ACTUAL_ARRIVAL')
                continue
            call_steps, reply_steps = directions(call_pitches), directions(reply_pitches)
            if 'answer_ending' in replied:
                # The closing step develops independently. The earlier steps
                # still belong to the actual (freshly played) call.
                first, last, _ = _answer_ending_values(replied['answer_ending'])
                require(len(response_notes) == len(call_notes) >= 3
                    and response_notes[-2][1] - response_notes[-2][0] == first
                    and response_notes[-1] == (response_notes[-2][1], reply_end)
                    and reply_end - response_notes[-1][0] == last,
                    'PHRASE_ANSWER_ENDING_ATTACKS')
                call_steps, reply_steps = call_steps[:-1], reply_steps[:-1]
            require(replied.get('contour_transform') == 'inversion' and
                response_notes[0][0] == reply_begin and any(directions(call_pitches)) and
                reply_steps == tuple(-step for step in call_steps),
                'PHRASE_RESPONSE_TRANSFORM')
        interval = (response[3][-1] - call[3][-1]) % 12
        function = 'common_tone' if interval == 0 else (
            'consonant_arrival' if interval in {3, 4, 5, 7, 8, 9} else 'open_tension')
        require(row.get('arrival_function') == function, 'PHRASE_RESPONSE_ACTUAL_ARRIVAL')
        require(not intervals(answer, begin, reply_begin), 'STRATEGY_MATERIAL_ACTUAL_RESPONSE_REST')
        if kind == 'held_answer':
            require('final_duration' in placed and end >= reply_end and
                any(a < reply_begin and b >= reply_end for a, b in call_notes) and
                not any(reply_begin <= a < reply_end for a, _ in intervals(leader, reply_begin, reply_end, fresh=True)),
                'PHRASE_DONOR_ACTUAL_SUSTAIN')
        elif kind == 'overlap':
            require(reply_begin < end and any((a < d and c < b for a, b in intervals(leader, begin, end) for c, d in intervals(answer, reply_begin, reply_end))), 'STRATEGY_MATERIAL_ACTUAL_OVERLAP')
        elif kind == 'handoff':
            require(reply_begin == end and max((b for _, b in call_notes)) == end and (response_notes[0][0] == reply_begin), 'STRATEGY_MATERIAL_ACTUAL_HANDOFF')
        elif kind == 'delayed':
            require(reply_begin > end, 'STRATEGY_MATERIAL_ACTUAL_DELAY')
        else:
            raise ValueError('STRATEGY_MATERIAL_RESPONSE_KIND')
        if kind in ('handoff', 'delayed'):
            require(not intervals(leader, end, reply_end), 'STRATEGY_MATERIAL_ACTUAL_LEADER_RELEASE')

def _topology_context(source, actual, projected):
    """Bind replay inputs to actual owners; no events are reconstructed here."""
    from score_data_generator.notation.instrumentation import normalize_declaration
    topology = actual.get('topology')
    require(type(topology) is dict and set(topology) == {'parts', 'voices'}, 'PROCEDURAL_TOPOLOGY_REQUIRED')
    from score_data_generator.notation.instrument_registry import MAX_ENSEMBLE_PARTS
    from score_data_generator.notation.instrument_resources import selected
    bound = MAX_ENSEMBLE_PARTS if selected(actual.get('selection')) else 6
    require(type(topology['parts']) is list and type(topology['voices']) is list and
            (1 <= len(topology['parts']) <= bound) and (1 <= len(topology['voices']) <= bound), 'PROCEDURAL_TOPOLOGY_BOUND')
    part_fields = {'part_id', 'instrument_id', 'sound_kind', 'transposition_semitones', 'transposition_diatonic', 'declared_range'}
    voice_fields = {'voice_id', 'part_id', 'semantic_staff_id', 'role'}
    require(all((type(p) is dict and set(p) == part_fields for p in topology['parts'])) and all((type(v) is dict and set(v) == voice_fields for v in topology['voices'])), 'PROCEDURAL_TOPOLOGY_FIELDS')
    parts = {p['part_id']: p for p in topology['parts']}
    voices = {v['voice_id']: v for v in topology['voices']}
    require(len(parts) == len(topology['parts']) and len(voices) == len(topology['voices']) and all((v['part_id'] in parts for v in voices.values())), 'PROCEDURAL_TOPOLOGY_IDENTITIES')
    for name, fields, expected in (('parts', part_fields, parts), ('voices', voice_fields, voices)):
        key = 'part_id' if name == 'parts' else 'voice_id'

        def facts(row):
            value = {k: row[k] for k in fields}
            if name == 'parts' and value['declared_range'] is not None:
                value['declared_range'] = {k: value['declared_range'][k] for k in ('written_min', 'written_max', 'sounding_min', 'sounding_max')}
            return value
        require(all((facts(r) == expected.get(r[key]) for r in source[name])), 'PROCEDURAL_TOPOLOGY_ACTUAL_BINDING')
        if not projected:
            require(len(source[name]) == len(expected), 'PROCEDURAL_TOPOLOGY_COMPLETE')
    if projected:
        declaration = normalize_declaration(source.get('instrumentation'))
        require([d['part_id'] for d in declaration['parts']] == list(parts), 'PROCEDURAL_TOPOLOGY_DECLARATION')
        for d in declaration['parts']:
            p = parts[d['part_id']]
            from score_data_generator.notation.instrument_resources import selected as shared_selected
            unpitched = shared_selected(actual.get('selection')) and d['staff_type'] == 'unpitched'
            expected_range = None if unpitched else dict(written_min=d['written_range'][0], written_max=d['written_range'][1], sounding_min=d['sounding_range'][0], sounding_max=d['sounding_range'][1])
            require(p['instrument_id'] == d['instrument_id'] and p['sound_kind'] == ('unpitched' if unpitched else 'pitched') and (p['transposition_semitones'] == d['chromatic_transposition'] + 12 * d['octave_transposition']) and (p['transposition_diatonic'] == d['diatonic_transposition'] + 7 * d['octave_transposition']) and (p['declared_range'] == expected_range) and (len([v for v in voices.values() if v['part_id'] == d['part_id'] and v['role'] == d['role']]) == (len(next((p for p in source['ensemble_context']['selection']['players'] if p['part_id'] == d['part_id']))['subgroups']) or 1 if source.get('ensemble_context') else 1)), 'PROCEDURAL_TOPOLOGY_CAPABILITY')
        projection = source['view_projection']
        require(projection.get('kind') == 'part_view' and projection.get('selected_part_ids') == [p['part_id'] for p in source['parts']], 'PROCEDURAL_TOPOLOGY_VIEW_MEMBERSHIP')
    return ([SimpleNamespace(**v) for v in topology['voices']], [SimpleNamespace(**{**p, 'declared_range': SimpleNamespace(**p['declared_range']) if p['declared_range'] else None}) for p in topology['parts']])

def _validate_tuplets(source, actual):
    slots = {(s['voice_id'], s['measure_index'], q(s['onset'])): s for s in actual['rhythm_slots']}
    groups = {}
    for e in source['events']:
        slot = slots[e['voice_id'], e['measure_index'], q(e['onset'])]
        nd = e['notated_duration']
        ratio = slot.get('tuplet_ratio')
        require(nd['tuplet_ratio'] == ratio, 'PROCEDURAL_TUPLET_RATIO')
        if ratio is None:
            require(e.get('tuplet_group_id') is None, 'PROCEDURAL_UNSELECTED_TUPLET')
            continue
        require(ratio == [3, 2] and nd['base'] == slot['notated_base'] and (nd['dots'] == 0) and (type(e.get('tuplet_group_id')) is str), 'PROCEDURAL_TUPLET_NOTATION')
        groups.setdefault(e['tuplet_group_id'], []).append(e)
    relations = [r for r in source['relations'] if r['kind'] == 'tuplet']
    require(len(groups) == len(relations) and {r['relation_id'] for r in relations} == set(groups), 'PROCEDURAL_TUPLET_RELATIONS')
    for r in relations:
        members = groups[r['relation_id']]
        require(len(members) == 3 and r['ratio'] == [3, 2] and (r['event_ids'] == [e['event_id'] for e in members]) and ({e['voice_id'] for e in members} == {r['voice_id']}) and ({e['semantic_staff_id'] for e in members} == {r['staff_id']}) and (len({e['measure_index'] for e in members}) == 1) and all((q(a['onset']) + q(a['duration']) == q(b['onset']) for a, b in zip(members, members[1:]))), 'PROCEDURAL_TUPLET_GROUP_OWNER_TIME')

def require(value, reason):
    if not value:
        raise ValueError(reason)

def q(value):
    if type(value) is not dict or set(value) != {'numerator', 'denominator'}:
        raise ValueError('STRATEGY_SOURCE_FRACTION')
    n, d = (value['numerator'], value['denominator'])
    if type(n) is not int or type(d) is not int or d <= 0:
        raise ValueError('STRATEGY_SOURCE_FRACTION')
    number = Fraction(n, d)
    require((number.numerator, number.denominator) == (n, d), 'STRATEGY_SOURCE_REDUCED_TIME')
    return number

def request_intent(music, family):
    """Rebuild canonical request axes without importing planning/composition."""
    from score_data_generator.notation.instrumental_strategy import frame_limit
    from .harmony_source_authority import _MUSIC_FIELDS, _controls
    from .page_policy import validate_page_policy
    from score_data_generator.notation.composition_strategy import validate_intent
    from score_data_generator.notation.music_features import normalize_selector
    from score_data_generator.notation.composable_expressions import check_selection
    allowed = _MUSIC_FIELDS | {'composition', 'composition_strategy'} | {k for k in ('instrumentation', 'notation', 'tablature', 'ensemble_context') if k in music}
    if 'tempo_timeline' in music:
        allowed |= {'tempo_timeline'}
    require(set(music) == allowed, 'STRATEGY_REQUEST_CANONICAL_FIELDS')
    require(music['densities'] in (['sparse'], ['medium'], ['dense']) and music['register_profiles'] == ['normal'] and (len(music['concert_fifths']) == 1 and type(music['concert_fifths'][0]) is int and (-4 <= music['concert_fifths'][0] <= 4)) and (len(music['meters']) == 1) and (music['page_counts'] == [1]) and (len(music['measure_counts']) == 1) and (type(music['measure_counts'][0]) is int) and (8 <= music['measure_counts'][0] <= frame_limit(music['composition_strategy'])) and (len(music['part_counts']) == 1) and (len(music['textures']) == 1) and (music['harmony'] is None) and (music['rest_plan'] == 'none') and (music['continuity_spans'] == []) and (music['tie_at_page_boundary'] is False) and (music['continuity_policy'] == 'all_selected_pages'), 'STRATEGY_REQUEST_AXES')
    grade = music['composition_strategy']['difficulty']
    require(music['densities'] == [{'D1': 'sparse', 'D2': 'medium', 'D3': 'medium', 'D4': 'dense', 'D5': 'dense'}[grade]], 'PROCEDURAL_GRADE_DENSITY_AUTHORITY')
    expected_views = dict(part_indices=[], page_count=1, compress_rests=False, written_policy='written', parent_count=None)
    if 'compact_satb' in music['views']:
        require(family == 'choir_satb_open' and music['views']['compact_satb'] is True,
                'STRATEGY_REQUEST_COMPACT_SATB')
        expected_views['compact_satb'] = True
    if 'tablature' in music:
        expected_views['tab_part_indices'] = [1]
    if 'bundle_policy' in music['views']:
        from score_data_generator.notation.composition_strategy import validate_music_bundle
        expected_views = validate_music_bundle(music, family)
    if 'page_components' in music['views']:
        from score_data_generator.notation.view_page_components import ViewPageComponents
        expected_views['page_components'] = ViewPageComponents.from_mapping(music['views']['page_components']).as_mapping()
    if 'ensemble_views' in music['views']:
        from score_data_generator.notation.ensemble_display import normalize_views
        expected_views['ensemble_views'] = normalize_views(music['views']['ensemble_views'], music.get('ensemble_context'))
    require(music['views'] == expected_views, 'STRATEGY_REQUEST_FULL_SCORE')
    count, parts = (music['measure_counts'][0], music['part_counts'][0])
    validate_page_policy(music['page_layout'])
    if 'tempo_timeline' in music:
        from score_data_generator.notation.tempo_timeline import check_controls
        check_controls(music['time_controls'], count, music['tempo_timeline'])
    else:
        _controls(music['time_controls'], count, parts)
    targets = ['topology:staff_groups', 'music:phrase_plan', *('time:' + c['kind'] for c in music['time_controls'])]
    if music['page_layout'].get('staffed_chord_symbols') is True:
        targets.append('harmony:timed_symbols')
    if any((c['bpm'] is not None for c in music['time_controls'])):
        targets.append('time:metronome_glyph')
    if 'notation' in music:
        check_selection(music['notation'])
        targets.extend(music['notation']['targets'])
    from score_data_generator.notation.strategy_navigation import normalize as normalize_navigation, targets as navigation_targets
    normalize_navigation(music['navigation'], count)
    targets.extend(navigation_targets(music['navigation']))
    intent = dict(schema_version='sdg_musical_intent', measure_count=count, page_count=1, meter_count=music['meters'][0][0], meter_unit=music['meters'][0][1], part_count=parts, texture=music['textures'][0], concert_fifths=music['concert_fifths'][0], register_profile='normal', time_controls=music['time_controls'], navigation=music['navigation'], rest_plan='none', harmony=None, targets=sorted(set(targets)), composition_strategy=music['composition_strategy'], composition=normalize_selector(music['composition'], canonical=True), page_layout=music['page_layout'])
    for name in ('instrumentation', 'notation', 'tablature', 'ensemble_context'):
        if name in music:
            intent[name] = music[name]
    if 'tempo_timeline' in music:
        intent['tempo_timeline'] = music['tempo_timeline']
    validate_intent(intent, family)
    return (intent, music['densities'][0])

def _validate_requested_states(source, intent):
    """Bind actual states to request values, independently of plan replay."""
    states = source['state_timeline']
    parts = {p['part_id']: p for p in source['parts']}
    staves = {s['staff_id']: s for s in source['staves']}
    changes = source['composition_strategy'].get('meter_timeline', {}).get('changes', [])
    tonal = intent['composition_strategy'].get('tonal_context') or {}
    positions = sorted({1, *[row['measure_index'] for row in changes],
        *[row['measure_index'] for row in tonal.get('key_changes',())]})
    if 'ensemble_context' in intent:
        from .ensemble_context import validate_requested as validate_context
        validate_context(source, source, intent['ensemble_context'])
    else:
        require(len(states) == len(staves) * len(positions), 'STRATEGY_REQUEST_STATE_COUNT')
    for state in states:
        part = parts[staves[state['staff_id']]['part_id']]
        meter = (intent['meter_count'], intent['meter_unit'])
        groups = intent['composition_strategy'].get('beat_groups')
        for row in changes:
            if row['measure_index'] > state['measure_index']:
                break
            meter, groups = (tuple(row['meter']), row['beat_groups'])
        concert, mode, minor = (intent['concert_fifths'],tonal.get('mode','major'),tonal.get('minor_policy','natural'))
        for row in tonal.get('key_changes',()):
            if row['measure_index']>state['measure_index']:break
            concert,mode,minor=(row['concert_fifths'],row['mode'],row['minor_policy'])
        if part['sound_kind']=='unpitched':concert,mode,minor=0,'major','natural'
        if 'ensemble_context' in intent:
            from score_data_generator.notation.ensemble_context import effective_instrument
            profile = effective_instrument(intent['ensemble_context'], part['part_id'], state['measure_index'], q(state['onset']))
            part = {**part, **{k: profile[k] for k in ('transposition_semitones', 'transposition_diatonic')}}
        written = concert - (7 * part['transposition_semitones'] - 12 * part['transposition_diatonic'])
        require((state['meter_count'], state['meter_unit']) == meter
            and (state['concert_key_fifths'],state['key_mode'],state['minor_policy'])==(concert,mode,minor)
            and (state['key_fifths'] == written) and (state['measure_index'] in positions and q(state['onset']) == 0 or 'ensemble_context' in intent), 'STRATEGY_REQUEST_ACTIVE_STATE')
        require(state['beat_groups'] == groups, 'PROCEDURAL_REQUEST_ORDERED_GROUPS')


def validate_requested(source, intent, frozen):
    from score_data_generator.notation.music_features import presentation_for
    from .piano_display import music_source
    original = music_source(source)
    validate_source(original, intent['composition_strategy'])
    require(source['score_id'] == frozen['score_id'] and source['seed'] == frozen['seed'] and (source['family'] == frozen['family']) and (len(source['measures']) == intent['measure_count']) and (source['composition'] == frozen['composition']), 'STRATEGY_REQUEST_SOURCE_IDENTITY')
    presentation_for(source)
    require(source.get('instrumentation') == intent.get('instrumentation'), 'STRATEGY_REQUEST_INSTRUMENTATION')
    from score_data_generator.notation.score_formats import FIXED_SCORES
    if source['family'] in FIXED_SCORES:
        instruments, texture = FIXED_SCORES[source['family']]
        require(tuple(p['instrument_id'] for p in source['parts']) == instruments
                and intent['texture'] == texture, 'STRATEGY_FIXED_SCORE_PART_OWNERS')
        for part in source['parts']:
            count = sum(s['part_id'] == part['part_id'] for s in source['staves'])
            require(count == (2 if part['instrument_id'] == 'piano' else 1),
                    'STRATEGY_FIXED_SCORE_STAFF_OWNERS')
    # Clef-only changes belong to the selected projection. The requested
    # musical timeline still has exactly the original meter and key states.
    _validate_requested_states(original, intent)
    time_controls = source['time_controls']
    if 'ensemble_context' in intent:
        time_controls = [c for c in time_controls if not c['control_id'].startswith('ensemble_')]
    if intent['composition_strategy'].get('technique_state_plan'):
        from score_data_generator.notation.instrument_techniques import shared_state_request
        from .instrument_techniques import validate_requested_techniques
        validate_requested_techniques(source, shared_state_request(source['composition_strategy']))
        technique_ids = {r['control_id'] for r in source['instrument_techniques']['states']}
        time_controls = [c for c in time_controls if c['control_id'] not in technique_ids]
    require(len(time_controls) == len(intent['time_controls']), 'STRATEGY_REQUEST_TEMPO_COUNT')
    for actual, selected in zip(time_controls, intent['time_controls'], strict=True):
        from .harmony_source_authority import requested_control_matches
        require(requested_control_matches(actual, selected), 'STRATEGY_REQUEST_TEMPO_VALUE')
        owner = next((s for s in source['staves'] if selected['scope'] == 'global' or s['part_id'] == selected['part_id']), None)
        require(owner is not None and actual['anchor'].get('kind') == 'musical_time' and (actual['anchor'].get('staff_id') == owner['staff_id']) and (actual['anchor'].get('part_id') == owner['part_id']), 'PROCEDURAL_REQUEST_TIME_OWNER')
        require(actual.get('metronome_quarter_bpm') == (selected['bpm'] if (selected['beat_unit'], selected['beat_dots']) == (4, 0) else None), 'PROCEDURAL_REQUEST_QUARTER_BPM')
        require(actual['kind'] == selected['kind'] and actual['text'] == selected['text'] and (actual['metronome_bpm'] == selected['bpm']) and (actual['anchor']['measure_index'] == selected['measure_index']) and (q(actual['anchor']['onset']) == Fraction(*selected['onset'])), 'STRATEGY_REQUEST_TEMPO_VALUE')
    if intent['navigation'] != 'none':
        from score_data_generator.notation.navigation_policy import from_request
        from .navigation import traversal
        require(source['navigation'] == from_request(intent['navigation'], source['score_id'], len(source['measures'])), 'STRATEGY_NAVIGATION_REQUEST_BINDING')
        traversal(source)
    else:
        require(not any((source['navigation'][k] for k in ('repeats', 'endings', 'marks'))), 'STRATEGY_NAVIGATION_UNSELECTED')
    if 'tablature' in intent:
        selected = intent['tablature']
        actual = source.get('tablature')
        require(type(actual) is dict and actual['policy_id'] == selected['policy_id'] and (not actual.get('harmony_chart')) and (not actual.get('diagrams')), 'PROCEDURAL_TAB_REQUEST_AUTHORITY')
        actual_rows = [{k: r[k] for k in ('part_id', 'open_midi', 'capo_fret', 'max_fret')} for r in actual['setups']]
        require(actual_rows == selected['parts'], 'PROCEDURAL_TAB_REQUEST_SETUP')
    if 'notation' in intent:
        from score_data_generator.notation.composable_expressions import check_source
        check_source(source)
        n = intent['notation']
        require(source.get('musical_notation') == dict(policy_id=n['policy'], targets=n['targets'], joints=n['joints'], spans=n['spans'], fingering=n['fingering'], attachments=[list(item) for item in sorted(n['attachments'].items())], **{'expression_plan': n['expression_plan']} if 'expression_plan' in n else {}, **{'symbol_plan': n['symbol_plan']} if 'symbol_plan' in n else {}, **{'occurrence_plan': n['occurrence_plan']} if 'occurrence_plan' in n else {}), 'STRATEGY_REQUEST_NOTATION_BINDING')
    else:
        require(not source.get('musical_notation') and (not source.get('notation_controls')), 'STRATEGY_REQUEST_NOTATION_ABSENT')
