"""Independent SMF and timing-file verification against actual source leaves.

No MIDI writer, composer, renderer, native library or stored PASS is imported.
"""
from score_data_generator.contracts.metrical_preview import ENSEMBLE_FAMILIES
from score_data_generator.notation.rule_sampling import POLICIES as RULE_SAMPLING_POLICIES
import hashlib
import struct
from decimal import Decimal,localcontext,ROUND_HALF_EVEN
from fractions import Fraction
from .contract import require
from .tempo_curve import validate_curve_source,timing_projection,seconds_v2,validate_hold_source


def parse_midi(payload, *, local_time=False, program_timeline=False):
    require(type(payload) is bytes and 14<=len(payload)<=4*1024*1024
        and payload[:8]==b'MThd\x00\x00\x00\x06','PERFORMANCE_MIDI_HEADER')
    fmt,count,ppq=struct.unpack('>HHH',payload[8:14])
    require(fmt==1 and 2<=count<=16 and ppq==(32767 if local_time else 10000),'PERFORMANCE_MIDI_FORMAT_OR_GRID')
    cursor=14;tracks=[]
    for number in range(count):
        require(payload[cursor:cursor+4]==b'MTrk' and cursor+8<=len(payload),'PERFORMANCE_MIDI_TRACK_HEADER')
        length=int.from_bytes(payload[cursor+4:cursor+8],'big');cursor+=8
        data=payload[cursor:cursor+length];cursor+=length
        require(len(data)==length,'PERFORMANCE_MIDI_TRUNCATED_TRACK')
        at=0;tick=0;events=[];ended=False
        def take(n):
            nonlocal at
            require(at+n<=len(data),'PERFORMANCE_MIDI_TRUNCATED_EVENT')
            row=data[at:at+n];at+=n;return row
        def vlq():
            value=0
            for i in range(4):
                byte=take(1)[0];value=(value<<7)|(byte&127)
                if not byte&128:return value
            require(False,'PERFORMANCE_MIDI_VLQ')
        while at<len(data):
            require(not ended,'PERFORMANCE_MIDI_TRAILING_TRACK_EVENT')
            tick+=vlq();status=take(1)[0]
            require(status>=128,'PERFORMANCE_MIDI_EXPLICIT_STATUS')
            if status==255:
                kind=take(1)[0];body=take(vlq())
                require(kind in {0x51,0x2f},'PERFORMANCE_MIDI_UNEXPECTED_META')
                if kind==0x51:
                    tempo=500000 if local_time else 1000000
                    require(number==0 and tick==0 and body==tempo.to_bytes(3,'big'),'PERFORMANCE_MIDI_TEMPO')
                    events.append(('tempo',tick,tempo))
                else:
                    require(not body,'PERFORMANCE_MIDI_END_TRACK')
                    if local_time:require(tick==(events[-1][1] if events else 0),'LOCAL_PERFORMANCE_MIDI_END_TICK')
                    ended=True
            elif status>>4==12:
                value=take(1)[0]
                require(number>0 and (tick==0 or program_timeline and not local_time) and value<128,'PERFORMANCE_MIDI_PROGRAM')
                events.append(('program',tick,status&15,value))
            else:
                require(number>0 and status>>4 in {8,9},'PERFORMANCE_MIDI_EVENT_KIND')
                pitch,velocity=take(2)
                require(pitch<128 and velocity==(80 if status>>4==9 else 0),'PERFORMANCE_MIDI_PITCH_OR_VELOCITY')
                events.append(('on' if status>>4==9 else 'off',tick,status&15,pitch,velocity))
        require(ended,'PERFORMANCE_MIDI_END_TRACK_MISSING');tracks.append(events)
    require(cursor==len(payload) and tracks[0]==[('tempo',0,500000 if local_time else 1000000)],'PERFORMANCE_MIDI_FILE_OR_TEMPO_CARDINALITY')
    return tracks


def _q(value):
    require(type(value) is dict and set(value)=={'numerator','denominator'}
        and all(type(n) is int for n in value.values()) and value['denominator']>0,'PERFORMANCE_RATIONAL')
    v=Fraction(value['numerator'],value['denominator'])
    require((v.numerator,v.denominator)==(value['numerator'],value['denominator']),'PERFORMANCE_CANONICAL_RATIONAL')
    return v


def _decimal(value):
    if type(value) is Fraction:return Decimal(value.numerator)/Decimal(value.denominator)
    if type(value) is Decimal:return value
    if type(value) is dict and set(value)=={'numerator','denominator'}:return _decimal(_q(value))
    require(type(value) is dict and set(value)=={'decimal_seconds','precision'} and value['precision']==50
        and type(value['decimal_seconds']) is str,'PERFORMANCE_SECONDS_REPRESENTATION')
    v=Decimal(value['decimal_seconds']);require(v.is_finite(),'PERFORMANCE_FINITE_SECONDS');return v


def _boundary_clock(source):
    """Count actual quarters and integrate each printed interval independently."""
    from score_data_generator.notation.tempo_timeline import BAR_POLICY, validate_source
    require(source.get('family') in ENSEMBLE_FAMILIES
            and source.get('composition_strategy', {}).get('selection', {}).get('policy_id')
            == 'instrumental-section-strategy-v1'
            and source.get('tempo_timeline') == {'policy_id': BAR_POLICY}, 'PERFORMANCE_BAR_CONTEXT')
    validate_source(source)
    points = {c['anchor']['measure_index']: c for c in source['time_controls']}
    quarter = elapsed = Fraction(0)
    segments = []
    def rational(value):
        return {'numerator': value.numerator, 'denominator': value.denominator}
    for index, measure in enumerate(source['measures'], 1):
        if index in points:
            row = points[index]
            period = Fraction(15 * row['beat_unit'], row['metronome_bpm'])
            if row['beat_dots']:
                period *= Fraction(2, 3)
            start = elapsed
            segments.append(dict(control_id=row['control_id'], transition_id=None,
                law='linear_quarter_period', start_quarter=rational(quarter),
                start_quarter_period_seconds=rational(period), end_quarter_period_seconds=rational(period),
                start_seconds=rational(start)))
        beats = 4 * _q(measure['duration'])
        quarter += beats
        elapsed += beats * period
        segments[-1].update(end_quarter=rational(quarter), end_seconds=rational(elapsed),
                            duration_seconds=rational(elapsed-start))
    return dict(policy_id=BAR_POLICY, segments=segments, total_seconds=rational(elapsed))


def _initial_clock(source, *, reference=False, printed_direction_ids=()):
    """Independent reconstruction of the exact initial tempo, without writer imports."""
    beat_chain=source.get('beat_repeats',{}).get('policy',{}).get('policy_id')=='previous-beat-repeat-v2'
    register=source.get('register_plan',{}).get('policy',{}).get('policy_id')=='role-aware-register-plan-v1'
    if 'rhythm_slash' in source:
        from .rhythm_slash import validate_source
        validate_source(source)
        require(source['rhythm_slash']['status'] == 'EXPLICITLY_REALIZED', 'UNRESOLVED_PITCH_REALIZATION')
    require((reference or beat_chain or register or 'ossia_plan' in source or source.get('rhythm_slash', {}).get('status') == 'EXPLICITLY_REALIZED'
        or source.get('structured_harmony',{}).get('policy',{}).get('policy_id') == 'structured-harmony-timeline-v1')
        and 'tempo_timeline' not in source, 'PERFORMANCE_EXPLICIT_TEMPO_V2_REQUIRED')
    if beat_chain:
        from .beat_repeats import validate_repeat_source
        validate_repeat_source(source)
    if register:
        from .register_plan import validate_source
        validate_source(source)
    controls=source.get('time_controls',[])
    if source.get('ensemble_context') is not None:
        from .ensemble_context import validate_source
        from score_data_generator.notation.ensemble_context import context_labels
        validate_source(source)
        label_ids={r['control_id'] for r in context_labels(source['ensemble_context'],source['staves'])}
        controls=[c for c in controls if c['control_id'] not in label_ids]
    if printed_direction_ids:
        controls = [c for c in controls if c['control_id'] not in printed_direction_ids]
    require(len(controls)==1, 'PERFORMANCE_INITIAL_POINT_TEMPO_REQUIRED')
    row=controls[0];anchor=row.get('anchor',{})
    require(row.get('kind')=='tempo' and row.get('scope')=='global'
        and anchor.get('measure_index')==1 and _q(anchor['onset'])==0
        and anchor.get('staff_id')==source['staves'][0]['staff_id']
        and anchor.get('part_id')==source['parts'][0]['part_id']
        and type(row.get('metronome_bpm')) is int and row['metronome_bpm']>0
        and type(row.get('beat_unit')) is int and row['beat_unit'] in (2,4,8,16)
        and type(row.get('beat_dots')) is int and 0<=row['beat_dots']<=2,
        'PERFORMANCE_INITIAL_POINT_TEMPO_REQUIRED')
    quarters=4*sum((_q(m['duration']) for m in source['measures']),Fraction(0))
    unit=Fraction(4,row['beat_unit'])*Fraction(2**(row['beat_dots']+1)-1,2**row['beat_dots'])
    seconds_per_quarter=Fraction(60,row['metronome_bpm'])/unit
    require(quarters>0,'PERFORMANCE_POSITIVE_SOURCE_TIME')
    wire=lambda q:{'numerator':q.numerator,'denominator':q.denominator}
    total=quarters*seconds_per_quarter
    return {'policy_id':'source-initial-point-clock-v1','segments':[{
        'control_id':row['control_id'],'transition_id':None,'law':'linear_quarter_period',
        'start_quarter':wire(Fraction(0)),'end_quarter':wire(quarters),
        'start_quarter_period_seconds':wire(seconds_per_quarter),'end_quarter_period_seconds':wire(seconds_per_quarter),
        'start_seconds':wire(Fraction(0)),'duration_seconds':wire(total),'end_seconds':wire(total)}],
        'total_seconds':wire(total)}


def _part_reference_scope(source):
    """A printed reference never participates in this original-event clock."""
    from .part_cue_overlay import selected, normalize_selection, _active
    from .instrumentation import STRING_VOICES_POLICY, validate_instrumentation
    from score_data_generator.notation.guitar_realization import selected as realized
    strings = source.get('instrumentation', {}).get('policy_id') == STRING_VOICES_POLICY
    cardinalities = {'note': (1,), 'rest': (0,), 'mrest': (0,)}
    if strings:
        chart = (source.get('tablature') or {}).get('harmony_chart', {})
        require(realized(chart.get('policy')) and not source.get('view_projection')
                and 1 <= len(source['voices']) <= 2, 'PERFORMANCE_STANDARD_GUITAR_SCOPE')
        validate_instrumentation(source)
        cardinalities['chord'] = range(2, 7)
    variation = source.get('score_variation', {}).get('policy', {})
    development_context=variation.get('policy_id')=='rule-sampled-development-music-v1'
    tonal_context = variation.get('policy_id') in ('rule-sampled-tonal-music-v1','rule-sampled-advanced-tonal-music-v1','rule-sampled-varied-tonal-music-v1','rule-sampled-varied-tonal-music-v2','rule-sampled-varied-tonal-music-v3','rule-sampled-varied-tonal-music-v4') or development_context
    if tonal_context:
        from .tonal_grammar import validate
        validate(source)
    if development_context:
        from .music_development import validate
        validate(source)
    register_context = (source.get('instrumentation', {}).get('policy_id') == 'declarative-instruments-register-v3'
        and (variation.get('policy_id') == 'difficulty-conditioned-variation-v2' and variation.get('form') is not None
            or tonal_context))
    if register_context:
        from .register_plan import validate_source
        validate_source(source)
    require(source.get('family') == 'ensemble_score_bounded' and 'temporal_domain' not in source
        and source.get('composition', {}).get('policy_id') == 'composable-music-v1'
        and (register_context or strings or source.get('instrumentation', {}).get('policy_id') in {'declarative-instruments-v1', 'declarative-instruments-v2'})
        and 1 <= len(source.get('parts', [])) <= 4 and 8 <= len(source.get('measures', [])) <= (128 if development_context else 16)
        and [m['number'] for m in source['measures']] == list(range(1, len(source['measures']) + 1))
        and all(m['kind'] == 'complete' and _q(m['duration']) > 0 for m in source['measures'])
        and not any(source.get(k) for k in ('grace_groups', 'rhythm_slash', 'measure_repeats', 'beat_repeats', 'tempo_timeline'))
        and all(len(e.get('notes', [])) in cardinalities.get(e.get('kind'), ())
            for e in source.get('events', [])), 'PERFORMANCE_PART_REFERENCE_SCOPE')
    for measure in source['measures']:
        for staff in source['staves']:
            state = _active(source, staff['staff_id'], {'measure_index': measure['number'], 'onset': [0, 1]})
            require(Fraction(state['meter_count'], state['meter_unit']) == _q(measure['duration']),
                'PERFORMANCE_PART_REFERENCE_GLOBAL_METER')
        for voice in source['voices']:
            cursor = Fraction(0)
            rows = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id']
                and e['measure_index'] == measure['number']), key=lambda e: (_q(e['onset']), e['event_id']))
            for event in rows:
                require(_q(event['onset']) == cursor and _q(event['duration']) > 0,
                    'PERFORMANCE_PART_REFERENCE_MONOPHONIC_TIME')
                cursor += _q(event['duration'])
            require(cursor == _q(measure['duration']), 'PERFORMANCE_PART_REFERENCE_MONOPHONIC_TIME')
    cue = selected(source); excluded = []
    if cue is not None:
        require(cue['selection'] == normalize_selection(cue['selection']) and cue['role'] == 'printed_reference'
            and source['view_projection']['view_id'] == cue['view_id']
            and source['view_projection']['source_score_id'] == cue['source_score_id'] == source['score_id']
            and source['view_projection']['source_semantic_sha256'] == cue['source_semantic_sha256'],
            'PERFORMANCE_CUE_VIEW_BINDING')
        excluded = [n['cue_note_id'] for w in cue['windows'] for e in w['events'] for n in e['notes']]
        performed = {n['note_id'] for e in source['events'] for n in e['notes']}
        require(len(set(excluded)) == len(excluded) and not performed.intersection(excluded),
            'PERFORMANCE_CUE_PERFORMED_COLLISION')
    result = {'policy_id': 'global-metrical-part-reference-preview-v1',
        'cue_performance': 'PRINTED_REFERENCE_NOT_PERFORMED', 'excluded_cue_note_ids': excluded}
    if source.get('tablature'):
        tab = source['tablature']
        harmonics = source.get('instrument_techniques', {}).get('harmonics', [])
        require(source.get('score_variation', {}).get('policy', {}).get('policy_id') in RULE_SAMPLING_POLICIES
            and len(source['parts']) == 1 and source['parts'][0]['instrument_id'] == 'guitar'
            and tab.get('view_kind') == 'standard'
            and not tab.get('techniques') and not tab.get('bends')
            and all(strings and item.get('kind') == 'finger'
                    and item.get('performance') == 'NOT_COMPUTED_TECHNIQUE_EXECUTION'
                    for item in tab.get('instructions', ()))
            and all(strings and row.get('kind') == 'natural_octave' for row in harmonics),
            'PERFORMANCE_STANDARD_GUITAR_SCOPE')
        from .tablature_graph import _source
        _source(source)
        result['tablature_performance'] = 'SOURCE_NOTE_PITCH_AND_METRICAL_TIME_ONLY'
        if harmonics:
            from .harmonics import validate_harmonics
            validate_harmonics(source)
            result['conventional_harmonics'] = [
                dict(control_id=h['control_id'], note_id=h['note_id'],
                     sounding_midi=h['base_sounding_midi'] + 12, performance_policy=h['performance_policy'])
                for h in harmonics]
        if tab.get('instructions'):
            result['unperformed_fingering_ids'] = [item['instruction_id'] for item in tab['instructions']]
    return result


def _metrical_grace_scope(source):
    """Rebuild the excluded inventory from source, without the preview producer."""
    composition = source.get('composition')
    require(type(composition) is dict and composition.get('policy_id') == 'composable-music-v1'
        and type(composition.get('resolved_presentation')) is dict
        and composition['resolved_presentation'].get('piano_engraving') == {'policy_id': 'piano-beam-clearance-v1'}
        and source.get('family') == 'piano_grand_staff' and 'temporal_domain' not in source,
        'PERFORMANCE_METRICAL_PROFILE_SOURCE_SCOPE')
    plan, parts = source.get('polyphony'), source.get('parts')
    require(type(plan) is dict and type(plan.get('policy')) is dict
        and plan['policy'].get('policy_id') == 'sustained-piano-polyphony-v3'
        and type(parts) is list and len(parts) == 1 and type(parts[0]) is dict
        and parts[0].get('instrument_id') == 'piano'
        and type(parts[0].get('transposition_semitones')) is int and parts[0]['transposition_semitones'] == 0,
        'PERFORMANCE_METRICAL_PROFILE_SOURCE_SCOPE')
    groups = source.get('grace_groups')
    require(type(groups) is list, 'PERFORMANCE_GRACE_GROUPS')
    events = {row['event_id']: row for row in source['events']}
    source_ids = set(events)
    source_ids.update(n['note_id'] for row in source['events'] for n in row.get('notes', []))
    for table, key in (('measures', 'measure_id'), ('state_timeline', 'state_id'), ('relations', 'relation_id'),
            ('notation_controls', 'control_id'), ('time_controls', 'control_id')):
        source_ids.update(row[key] for row in source.get(table, []))
    grace_ids, anchor_ids = [], []
    semitones = (0, 2, 4, 5, 7, 9, 11)
    for row in groups:
        require(type(row) is dict and set(row) == {'group_id', 'anchor_event_id', 'placement',
            'slashed', 'performance_policy', 'notes'}, 'PERFORMANCE_GRACE_GROUP_FIELDS')
        require(type(row['anchor_event_id']) is str and row['anchor_event_id'] in events
            and bool(events[row['anchor_event_id']].get('notes')) and row['placement'] == 'before'
            and row['slashed'] is True and row['performance_policy'] == 'NOT_COMPUTED_PERFORMANCE'
            and type(row['notes']) is list and len(row['notes']) == 2,
            'PERFORMANCE_GRACE_SOURCE_OWNERSHIP')
        anchor_ids.append(row['anchor_event_id']); grace_ids.append(row['group_id'])
        for note in row['notes']:
            require(type(note) is dict and set(note) == {'note_id', 'notated_duration', 'written_pitch', 'sounding_midi'},
                'PERFORMANCE_GRACE_NOTE_FIELDS')
            grace_ids.append(note['note_id'])
            duration, pitch = note['notated_duration'], note['written_pitch']
            require(type(duration) is dict and set(duration) == {'base', 'dots', 'tuplet_ratio'}
                and type(duration['base']) is int and duration['base'] == 16
                and type(duration['dots']) is int and duration['dots'] == 0 and duration['tuplet_ratio'] is None,
                'PERFORMANCE_GRACE_DISPLAY_DURATION')
            require(type(pitch) is dict and set(pitch) == {'step', 'alter', 'octave'}
                and type(pitch['step']) is str and pitch['step'] in ('c', 'd', 'e', 'f', 'g', 'a', 'b')
                and type(pitch['alter']) is int and -2 <= pitch['alter'] <= 2
                and type(pitch['octave']) is int and 0 <= pitch['octave'] <= 9
                and type(note['sounding_midi']) is int and 0 <= note['sounding_midi'] <= 127,
                'PERFORMANCE_GRACE_PITCH')
            expected = 12 + pitch['octave'] * 12 + semitones['cdefgab'.index(pitch['step'])] + pitch['alter']
            require(note['sounding_midi'] == expected, 'PERFORMANCE_GRACE_SOUNDING_PITCH')
    require(all(type(value) is str and value for value in grace_ids), 'PERFORMANCE_GRACE_IDENTITY')
    require(len(set(grace_ids)) == len(grace_ids) and not set(grace_ids).intersection(source_ids)
        and len(set(anchor_ids)) == len(anchor_ids), 'PERFORMANCE_GRACE_IDENTITY_OR_ANCHOR_COLLISION')
    from .polyphony import validate_polyphony_source
    validate_polyphony_source(source)
    return {'policy_id': 'metrical-notes-with-uncomputed-graces-v1',
        'grace_timing': 'NOT_COMPUTED_PERFORMANCE', 'excluded_graces': [
            {'group_id': group['group_id'], 'anchor_event_id': group['anchor_event_id'],
                'note_ids': [note['note_id'] for note in group['notes']]} for group in groups]}


def _kit_scope(source):
    from score_data_generator.notation.percussion_registry import kit_mapping
    from score_data_generator.notation.percussion_grace import preview_context
    from score_data_generator.notation.percussion_techniques import validate_source as technique_controls, expected_hit_map
    owned = technique_controls(source)
    selected_hits = expected_hit_map(source)
    has_grace_selection = 'percussion_grace_plan' in source or bool(source.get('grace_groups'))
    explicit_graces = has_grace_selection and preview_context(source)
    require(source.get('family')=='drumset' and source.get('sound_kind')=='unpitched'
        and 'temporal_domain' not in source and len(source.get('voices',[]))==2
        and len(source.get('parts',[]))==1 and source['parts'][0]['instrument_id']=='drumset'
        and (not has_grace_selection or explicit_graces)
        and all(c['kind'] in {'articulation', 'sticking'} or c['control_id'] in owned
                for c in source.get('notation_controls', [])),
        'PERFORMANCE_TWO_VOICE_KIT_SCOPE')
    mapping=kit_mapping(source['kit_map_id']);seen=set()
    for event in source['events']:
        require(event.get('sound_kind')=='unpitched' and event['kind'] in {'note','chord','rest','mrest'},
            'PERFORMANCE_KIT_EVENT')
        for note in event['notes']:
            require(note.get('sound_kind')=='unpitched' and note['note_id'] not in seen
                and 'sounding_midi' not in note and 'written_pitch' not in note
                and note['instrument_id'] in mapping
                and type(note.get('playback_midi_key')) is int
                and tuple(note[k] for k in ('display_staff_step','notehead_kind','technique','playback_midi_key'))
                    ==selected_hits.get(note['note_id'], mapping[note['instrument_id']]), 'PERFORMANCE_KIT_LOCATOR')
            seen.add(note['note_id'])
    for measure in source['measures']:
        for voice in source['voices']:
            cursor=Fraction(0)
            for event in sorted((e for e in source['events'] if e['measure_index']==measure['number']
                    and e['voice_id']==voice['voice_id']),key=lambda e:_q(e['onset'])):
                require(_q(event['onset'])==cursor and _q(event['duration'])>0,'PERFORMANCE_KIT_TIME_COVERAGE')
                cursor+=_q(event['duration'])
            require(cursor==_q(measure['duration']),'PERFORMANCE_KIT_TIME_COVERAGE')
    result = {'policy_id':'global-metrical-two-voice-kit-preview-v1',
        'locator_semantics':'UNPITCHED_PLAYBACK_KEY_NOT_MELODIC_PITCH','native_printed_midi':'NOT_QUALIFIED'}
    if explicit_graces:
        from .percussion_graph import validate_grace_source
        validate_grace_source(source)
        if 'percussion_groove' in source:
            from .percussion_groove import validate_source as validate_groove
            validate_groove(source)
        if 'score_variation' in source:
            from .score_variation import validate_source as validate_variation
            validate_variation(source)
        inventory = []
        for group, occurrence in zip(source['grace_groups'], source['percussion_grace_plan']['occurrences'], strict=True):
            ids = [note['note_id'] for note in group['notes']]
            require(not seen.intersection(ids), 'PERFORMANCE_KIT_GRACE_EVENT_COLLISION')
            seen.update(ids)
            inventory.append({'group_id': group['group_id'], 'anchor_event_id': group['anchor_event_id'],
                              'note_ids': ids, 'kind': occurrence['kind']})
        result.update(grace_timing='NOT_COMPUTED_PERFORMANCE', excluded_graces=inventory)
    return result


def _ensemble_scope(source):
    from score_data_generator.notation.percussion_registry import kit_mapping, KIT_MAP_ID, METERED_KIT_MAP_ID
    from score_data_generator.notation.instrument_registry import ENSEMBLE_GM_PROGRAMS
    require(source.get('family') in ENSEMBLE_FAMILIES
            and not source.get('temporal_domain') and not source.get('view_projection')
            and 1 <= len(source['parts']) <= 12,
            'PERFORMANCE_ENSEMBLE_METRICAL_SCOPE')
    parts = {p['part_id']: p for p in source['parts']}
    staff_parts = {s['staff_id']: s['part_id'] for s in source['staves']}
    instrument_for_voice = {}
    for v in source['voices']:
        part_id = staff_parts[v['semantic_staff_id']]
        require(v['part_id'] == part_id, 'PERFORMANCE_ENSEMBLE_PART_OWNER')
        instrument_for_voice[v['voice_id']] = parts[part_id]['instrument_id']
    mapping = kit_mapping(source.get('kit_map_id') or (METERED_KIT_MAP_ID if source.get('rhythm_section') else KIT_MAP_ID))
    lengths = {m['number']: _q(m['duration']) for m in source['measures']}
    intervals = {}
    for event in source['events']:
        instrument = instrument_for_voice[event['voice_id']]
        percussion = instrument in {'snare', 'drumset'}
        require((percussion or instrument in ENSEMBLE_GM_PROGRAMS)
                and event.get('sound_kind','pitched') == ('unpitched' if percussion else 'pitched'),
                'PERFORMANCE_ENSEMBLE_INSTRUMENT_BINDING')
        on, dur = _q(event['onset']), _q(event['duration'])
        require(dur > 0 and event['measure_index'] in lengths, 'PERFORMANCE_ENSEMBLE_EVENT')
        intervals.setdefault((event['voice_id'],event['measure_index']), []).append((on, on + dur))
        for note in event['notes']:
            if percussion:
                name = note.get('instrument_id')
                require(name in mapping and (instrument != 'snare' or name == 'snare')
                        and 'sounding_midi' not in note and 'written_pitch' not in note
                        and type(note.get('playback_midi_key')) is int
                        and tuple(note.get(k) for k in ('display_staff_step','notehead_kind','technique','playback_midi_key')) == mapping[name],
                        'PERFORMANCE_ENSEMBLE_HIT_BINDING')
            else:
                require(type(note.get('sounding_midi')) is int and 'playback_midi_key' not in note,
                        'PERFORMANCE_ENSEMBLE_PITCH_BINDING')
    for voice in instrument_for_voice:
        for bar, length in lengths.items():
            cursor = Fraction(0)
            for on, off in sorted(intervals.get((voice,bar), ())):
                require(on == cursor, 'PERFORMANCE_ENSEMBLE_TIME_COVERAGE')
                cursor = off
            require(cursor == length, 'PERFORMANCE_ENSEMBLE_TIME_COVERAGE')
    live = {event['event_id']:event for event in source['events']}
    excluded = []
    occupied = {n['note_id'] for event in live.values() for n in event['notes']}
    for group in source.get('grace_groups', ()):
        anchor, notes = group['anchor_event_id'], group['notes']
        require(group['performance_policy']=='NOT_COMPUTED_PERFORMANCE' and anchor in live
                and live[anchor]['notes'] and notes, 'PERFORMANCE_ENSEMBLE_GRACE_OWNERSHIP')
        ids = [n['note_id'] for n in notes]
        require(len(set(ids)) == len(ids) and not occupied.intersection(ids),'PERFORMANCE_ENSEMBLE_GRACE_IDS')
        occupied.update(ids)
        excluded.append(dict(group_id=group['group_id'], anchor_event_id=anchor, note_ids=ids))
    from .metronome import validate_source as validate_metronome
    from .graph import source_relation_ids
    source_relation_ids(source)
    directions = []
    for c in source.get('time_controls', ()):
        if c['kind'] not in {'expression', 'rehearsal'}:
            continue
        anchor = c['anchor']
        require(c.get('performance_policy') == 'NOT_COMPUTED_EXPRESSIVE_TIMING'
                and c.get('metronome_bpm') is None and c.get('metronome_quarter_bpm') is None
                and anchor.get('kind') == 'musical_time' and anchor['staff_id'] in staff_parts
                and staff_parts[anchor['staff_id']] == anchor.get('part_id')
                and anchor['measure_index'] in lengths and 0 <= _q(anchor['onset']) < lengths[anchor['measure_index']],
                'PERFORMANCE_PRINTED_DIRECTION_CLOCK')
        validate_metronome(c, c.get('display_policy') == 'native_metrend_beat_glyph_v2')
        directions.append({k:c[k] for k in ('control_id', 'kind', 'text', 'anchor')})
    untimed = []
    curve = source.get('tempo_timeline', {}).get('policy_id') == 'anchored-tempo-curve-v2'
    declared = ((source.get('musical_notation') or {}).get('occurrence_plan') or {}).get('occurrences', ())
    if any(row.get('target') == 'tremolo_single:unmeasured' for row in declared):
        from score_data_generator.notation.occurrences import validate_source as occurrences
        occurrences(source)
    for c in source.get('notation_controls', ()):
        if c['kind'] == 'tremolo_single':
            ids = c['event_ids']
            event = live.get(ids[0]) if len(ids) == 1 else None
            oid = (c.get('occurrence') or {}).get('occurrence_id')
            require(event and event['notes'] and not c['note_ids']
                and event['display_staff_id'] == c['staff_id'] and event['voice_id'] == c['voice_id']
                and instrument_for_voice[event['voice_id']] == 'marimba'
                and c.get('value') == 'unmeasured'
                and c.get('performance_policy') == 'UNRESOLVED_UNMEASURED_PERFORMANCE'
                and any(row['id'] == oid and row['target'] == 'tremolo_single:unmeasured'
                        and row['attachment'] == 'event' and row['strokes'] == c['strokes']
                        for row in declared), 'PERFORMANCE_ENSEMBLE_ROLL_OWNER')
            untimed.append(dict(control_id=c['control_id'], kind=c['kind'], staff_id=c['staff_id'],
                voice_id=c['voice_id'], event_ids=ids, note_ids=[], value=c['value'],
                strokes=c['strokes'], performance_policy=c['performance_policy']))
            continue
        if c['kind'] not in {'arpeggio', 'pedal', 'fermata', 'glissando'} or c['kind'] == 'fermata' and curve:
            continue
        event_ids, note_ids = c['event_ids'], c['note_ids']
        require(c.get('performance_policy') == 'NOT_COMPUTED_PERFORMANCE' and event_ids
                and all(e in live for e in event_ids) and len(set(event_ids)) == len(event_ids)
                and c['voice_id'] in instrument_for_voice and c['staff_id'] in staff_parts
                and any(live[e]['voice_id'] == c['voice_id'] for e in event_ids)
                and any(c['staff_id'] in (live[e]['semantic_staff_id'], live[e]['display_staff_id']) for e in event_ids)
                and len(set(note_ids)) == len(note_ids)
                and set(note_ids) <= {n['note_id'] for e in event_ids for n in live[e]['notes']},
                'PERFORMANCE_ENSEMBLE_UNTIMED_OWNER')
        if c['kind'] == 'arpeggio':
            require(len({n['note_id'] for e in event_ids for n in live[e]['notes']}) >= 2,
                    'PERFORMANCE_ENSEMBLE_ARPEGGIO_OWNER')
        item = {k:c[k] for k in ('control_id', 'kind', 'event_ids', 'note_ids')}
        if c['kind'] == 'glissando':
            from .spans_graph import validate_span_source
            owner, _, _, _ = validate_span_source(source, c)
            item.update(value=c['value'], span=dict(c['span']), staff_id=owner['display_staff_id'],
                        voice_id=owner['voice_id'], continuous_pitch_motion='NOT_COMPUTED_PERFORMANCE')
        untimed.append(item)
    tab = source.get('tablature')
    if tab is not None:
        from .instrumentation import validate_instrumentation
        from .tablature_graph import _source
        from score_data_generator.notation.instrumental_strategy import VOICES
        from score_data_generator.notation.instrument_registry import POLICY as SINGLE
        selector = (source.get('composition_strategy') or {}).get('selection', {})
        policy = source.get('instrumentation', {}).get('policy_id')
        solo = (policy == SINGLE and len(source['voices']) == 1
                and source['voices'][0]['role'] == 'melody'
                and selector.get('instrumental_polyphony') is False
                and all(len(event['notes']) <= 1 for event in source['events']))
        require((solo or (policy == VOICES and len(source['voices']) == 2))
                and selector and len(parts) == 1 and source['parts'][0]['instrument_id'] == 'guitar'
                and tab.get('view_kind') == 'standard' and tab.get('policy_id') == 'modern-string-tab-v2'
                and set(tab) == {'policy_id', 'view_kind', 'setups', 'assignments', 'diagrams'}
                and not source.get('instrument_techniques'), 'PERFORMANCE_ENSEMBLE_GUITAR_SCOPE')
        validate_instrumentation(source)
        _source(source)
    return {'policy_id':'ensemble-metrical-notes-and-hits','excluded_graces':excluded,
            **({'tablature_performance':'SOURCE_NOTE_PITCH_AND_METRICAL_TIME_ONLY'} if tab else {}),
            **({'printed_directions': directions} if directions else {}),
            **({'unperformed_notation': untimed} if untimed else {}),
            'notated_fermata_duration':'NOT_COMPUTED_WITHOUT_EXPLICIT_HOLD',
            'locator_semantics':'UNPITCHED_PLAYBACK_KEY_NOT_MELODIC_PITCH', 'printed_midi':'NOT_QUALIFIED'}


def validate_bytes(source, midi, timing, *, performance_source=None):
    if (performance_source is not None or source.get('view_kind') == 'chord_grid'
            or source.get('schema_version') == 'sdg_harmony_chart'):
        from .chord_grid import performance_authority
        source = performance_authority(source, performance_source)
    ossia_source = source
    ossia = 'ossia_plan' in source
    if ossia:
        from .ossia import validate_source as validate_ossia
        validate_ossia(source)
    if 'piano_display_plan' in source:
        from copy import deepcopy
        from .contract import canonical_digest
        from .piano_display import music_source, validate_source
        validate_source(source)
        require(type(timing) is dict and timing.get('source_id') == source['score_id'] and (timing.get('source_sha256') == canonical_digest(source)), 'PIANO_DISPLAY_PERFORMANCE_SOURCE_BINDING')
        origin = music_source(source)
        musical_timing = deepcopy(timing)
        musical_timing['source_id'] = origin['score_id']
        musical_timing['source_sha256'] = canonical_digest(origin)
        result = validate_bytes(origin, midi, musical_timing)
        return {**result, 'source_id': source['score_id']}
    finger_controls = set()
    if 'piano_hand_plan' in source:
        from .piano_hand import validate_source
        validate_source(source)
    if 'fingering_plan' in source:
        from .fingering import validate_source
        validate_source(source)
        finger_controls = {c['control_id'] for c in source['fingering_plan']['controls']}
    if 'temporal_domain' in source:
        from .temporal_performance import validate_bytes as temporal_validate
        return temporal_validate(source, midi, timing)
    visiting = type(timing) is dict and timing.get('policy_id') == 'source-timed-metrical-visits-v1'
    visit_scope, visit_time = (None, None)
    if visiting:
        from .metrical_visits import projection as visit_projection
        visit_scope, visit_time = visit_projection(source)
    metrical = type(timing) is dict and timing.get('policy_id') == 'source-timed-metrical-preview-v1'
    reference = type(timing) is dict and timing.get('policy_id') == 'source-timed-part-reference-preview-v1'
    kit = type(timing) is dict and timing.get('policy_id') == 'source-timed-unpitched-preview-v1'
    ensemble = type(timing) is dict and timing.get('policy_id') == 'source-timed-ensemble-preview'
    scope = _ensemble_scope(source) if ensemble else visit_scope if visiting else _kit_scope(source) if kit else _part_reference_scope(source) if reference else _metrical_grace_scope(source) if metrical else None
    from score_data_generator.contracts import canonical_sha256
    from score_data_generator.notation.instrument_registry import performance_programs
    from score_data_generator.notation.instrument_registry import ENSEMBLE_GM_PROGRAMS
    GM_PROGRAMS = ENSEMBLE_GM_PROGRAMS if ensemble else performance_programs(source)
    curve = source.get('tempo_timeline', {}).get('policy_id') == 'anchored-tempo-curve-v2'
    if curve:
        validate_curve_source(source)
    elif ensemble and source.get('tempo_timeline') == {'policy_id': 'bar-boundary-tempo-v2'}:
        initial_time = _boundary_clock(source)
    elif not visiting:
        printed = {c['control_id'] for c in scope.get('printed_directions', ())} if ensemble else ()
        initial_time = _initial_clock(source, reference=reference or kit or ensemble, printed_direction_ids=printed)
    require(type(timing) is dict and set(timing) == {'policy_id', 'grid', 'source_sha256', 'source_id', 'ticks_per_quarter', 'tempo_us_per_quarter', 'velocity', 'dynamics_articulation_audio_status', 'timing', 'holds', 'voices', 'notes', 'midi_sha256'} | ({'performance_scope'} if metrical or reference or kit or visiting or ensemble else set()) | ({'ossia_selection'} if ossia else set()) | ({'program_timeline'} if source.get('ensemble_context') is not None else set()), 'PERFORMANCE_TIMING_FIELDS')
    require(timing['policy_id'] == ('source-timed-ensemble-preview' if ensemble else 'source-timed-metrical-visits-v1' if visiting else 'source-timed-unpitched-preview-v1' if kit else 'source-timed-part-reference-preview-v1' if reference else 'source-timed-metrical-preview-v1' if metrical else 'source-timed-performance-v1') and timing['grid'] == 'PERFORMED_TIME_GRID_NOT_NOTATED_BAR_GRID' and (timing['source_sha256'] == canonical_sha256(source)) and (timing['source_id'] == source['score_id']) and (type(timing['ticks_per_quarter']) is int) and (timing['ticks_per_quarter'] == 10000) and (type(timing['tempo_us_per_quarter']) is int) and (timing['tempo_us_per_quarter'] == 1000000) and (type(timing['velocity']) is int) and (timing['velocity'] == 80) and (timing['dynamics_articulation_audio_status'] == 'NOT_APPLIED_BY_TEMPO_ONLY_PREVIEW') and (timing['midi_sha256'] == hashlib.sha256(midi).hexdigest()), 'PERFORMANCE_BINDING_OR_GRID')
    if metrical or reference or kit or visiting or ensemble:
        require(timing['performance_scope'] == scope, 'PERFORMANCE_METRICAL_SCOPE_BINDING')
    tab_reference = (reference or ensemble) and scope.get('tablature_performance') == 'SOURCE_NOTE_PITCH_AND_METRICAL_TIME_ONLY'
    # The kit has already reconstructed the technique/legend owners and
    # playback keys above. Other profiles retain their own control scope.
    allowed = {'dynamic', 'articulation', 'hairpin', 'fermata'}
    if ensemble:
        allowed.update({'sticking', 'ornament', 'breath', 'arpeggio', 'pedal', 'glissando', 'tremolo_single'})
    require((metrical or ((kit or ensemble) and scope.get('excluded_graces')) or not source.get('grace_groups'))
            and (not source.get('tablature') or tab_reference)
            and (visiting or not any(source.get('navigation', {}).get(k) for k in ('repeats', 'endings', 'marks')))
            and (kit or all(c['kind'] in allowed or (c['kind'] == 'fingering' and c.get('control_id') in finger_controls)
                            for c in source.get('notation_controls', [])))
            and (ensemble or all(e.get('sound_kind', 'pitched') == ('unpitched' if kit else 'pitched')
                                 for e in source['events']))
            and not any(r['kind'] in {'gliss', 'glissando', 'trill', 'ottava', 'pedal'} for r in source.get('relations', [])),
            'PERFORMANCE_UNSUPPORTED_CONTROL')
    expected_time = visit_time if visiting else timing_projection(source) if curve else initial_time

    def numeric_tree(actual, expected):
        if type(expected) is dict and ('decimal_seconds' in expected or set(expected) == {'numerator', 'denominator'}):
            require(type(actual) is dict and set(actual) == set(expected), 'PERFORMANCE_TIME_TYPE')
            require(abs(_decimal(actual) - _decimal(expected)) <= Decimal('0.000001'), 'PERFORMANCE_TIME_INTEGRAL')
        elif type(expected) is dict:
            require(type(actual) is dict and set(actual) == set(expected), 'PERFORMANCE_TIME_FIELDS')
            for k, v in expected.items():
                numeric_tree(actual[k], v)
        elif type(expected) is list:
            require(type(actual) is list and len(actual) == len(expected), 'PERFORMANCE_TIME_LIST')
            for a, b in zip(actual, expected):
                numeric_tree(a, b)
        else:
            require(type(actual) is type(expected) and actual == expected, 'PERFORMANCE_TIME_VALUE')
    with localcontext() as ctx:
        ctx.prec = 80
        numeric_tree(timing['timing'], expected_time)
        holds = validate_hold_source(source) if curve else []
        fermatas = []
        for hold in holds:
            targets = set(hold['note_ids'])
            ending_events = [e for e in source['events'] if any((n['note_id'] in targets for n in e.get('notes', [])))]
            for i, e in enumerate(ending_events, 1):
                fermatas.append({'control_id': f"{hold['hold_id']}_fermata_{i}", 'kind': 'fermata', 'value': 'normal', 'event_ids': [e['event_id']], 'note_ids': [], 'staff_id': e['display_staff_id'], 'voice_id': e['voice_id'], 'placement': 'above', 'strokes': None, 'performance_policy': 'NOT_COMPUTED_PERFORMANCE', 'display_policy': 'ordinary'})
        declared_fermatas = [c for c in source.get('notation_controls', []) if c['kind'] == 'fermata']
        if ensemble and not curve:
            require(all(c.get('performance_policy')=='NOT_COMPUTED_PERFORMANCE' for c in declared_fermatas),
                    'PERFORMANCE_ENSEMBLE_UNRESOLVED_HOLD')
        else:
            require(declared_fermatas == fermatas, 'PERFORMANCE_FERMATA_SOURCE_BINDING')
        expected_holds = [{**h, 'position': {'numerator': h['position'].numerator, 'denominator': h['position'].denominator}} for h in holds]
        numeric_tree(timing['holds'], expected_holds)
        if ossia:
            from .ossia import performed_source
            source = performed_source(ossia_source, timing['ossia_selection'])
        starts = [Fraction(0)]
        for m in source['measures']:
            starts.append(starts[-1] + _q(m['duration']))
        leaves = {n['note_id']: (e, n) for e in source['events'] for n in e.get('notes', [])}
        next_note = {}
        incoming = {}
        for r in source.get('relations', []):
            if r['kind'] == 'tie':
                require(len(r['note_ids']) == 2, 'PERFORMANCE_TIE_CARDINALITY')
                a, b = r['note_ids']
                require(a in leaves and b in leaves and (a not in next_note) and (b not in incoming), 'PERFORMANCE_TIE_LINK')
                ae, an = leaves[a]
                be, bn = leaves[b]
                require('sounding_midi' in an and 'sounding_midi' in bn and ae['voice_id'] == be['voice_id'] and an['sounding_midi'] == bn['sounding_midi'] and (starts[ae['measure_index'] - 1] + _q(ae['onset']) + _q(ae['duration']) == starts[be['measure_index'] - 1] + _q(be['onset'])), 'PERFORMANCE_TIE_TIME_OR_PITCH')
                next_note[a] = b
                incoming[b] = a
        channels = [n for n in range(16) if n != 9]
        require(len(source['voices']) <= len(channels), 'PERFORMANCE_CHANNEL_CAP')
        staffparts = {s['staff_id']: s['part_id'] for s in source['staves']}
        instruments = {p['part_id']: p['instrument_id'] for p in source['parts']}
        voices = []
        melodic_voice_count = 0
        for i, v in enumerate(source['voices']):
            part = staffparts[v['semantic_staff_id']]
            instrument = instruments[part]
            percussion = kit or ensemble and instrument in {'drumset', 'snare'}
            require(percussion or instrument in GM_PROGRAMS, 'PERFORMANCE_PROGRAM_NOT_REGISTERED')
            voices.append({'voice_id': v['voice_id'], 'part_id': part, 'staff_id': v['semantic_staff_id'], 'instrument_id': instrument, 'program': None if percussion else GM_PROGRAMS[instrument], 'channel': 9 if percussion else channels[melodic_voice_count], 'track': i + 1})
            if not percussion:
                melodic_voice_count += 1
        numeric_tree(timing['voices'], voices)
        by_voice = {v['voice_id']: v for v in voices}
        clock = {}
        seen = set()
        expected_midi = [[] for _ in voices]
        rows = timing['notes']
        require(type(rows) is list, 'PERFORMANCE_NOTES')
        expected_roots = set(leaves) - set(incoming)
        visit_map = {v['visit_id']: v for v in scope['traversal']['visits']} if visiting else {}
        expected_attacks = {(identity, n) for identity, v in visit_map.items() for n in expected_roots if leaves[n][0]['measure_index'] == v['measure_index']} if visiting else expected_roots
        seen_attacks = set()
        for row in rows:
            require(type(row) is dict and row.get('voice_id') in by_voice, 'PERFORMANCE_NOTE_VOICE')
            require(type(row) is dict and type(row.get('voice_id')) is str
                    and row['voice_id'] in by_voice, 'PERFORMANCE_NOTE_VOICE')
            pitch_key = 'playback_midi_key' if by_voice[row['voice_id']]['channel'] == 9 else 'sounding_midi'
            require(type(row) is dict and set(row) == {'note_ids', 'event_ids', 'voice_id', 'part_id', 'channel', 'track', pitch_key, 'onset_whole', 'end_whole', 'onset_seconds', 'end_seconds', 'note_on_tick', 'note_off_tick', 'velocity'} | ({'visit_id', 'performed_onset_whole', 'performed_end_whole'} if visiting else set()), 'PERFORMANCE_NOTE_FIELDS')
            ids = row['note_ids']
            require(type(ids) is list and ids and (ids[0] in expected_roots), 'PERFORMANCE_ATTACK_CARDINALITY')
            chain = [ids[0]]
            while chain[-1] in next_note:
                target = next_note[chain[-1]]
                require(target not in chain, 'PERFORMANCE_TIE_CYCLE')
                chain.append(target)
            attack_key = (row['visit_id'], ids[0]) if visiting else ids[0]
            require(ids == chain and attack_key in expected_attacks and (attack_key not in seen_attacks) and (visiting or not seen.intersection(ids)), 'PERFORMANCE_TIE_CHAIN_OR_DUPLICATE')
            seen.update(ids)
            seen_attacks.add(attack_key)
            first, note = leaves[ids[0]]
            last = leaves[ids[-1]][0]
            voice = by_voice[first['voice_id']]
            require(all((type(row[k]) is type(voice[k]) and row[k] == voice[k] for k in ('voice_id', 'part_id', 'channel', 'track'))) and type(row['velocity']) is int and (row['velocity'] == 80) and (type(row[pitch_key]) is int) and (row[pitch_key] == note[pitch_key]) and (row['event_ids'] == [leaves[n][0]['event_id'] for n in ids]), 'PERFORMANCE_NOTE_SOURCE_BINDING')
            begin = starts[first['measure_index'] - 1] + _q(first['onset'])
            end = starts[last['measure_index'] - 1] + _q(last['onset']) + _q(last['duration'])
            require(_q(row['onset_whole']) == begin and _q(row['end_whole']) == end, 'PERFORMANCE_NOTATED_TIME_UNCHANGED')
            if visiting:
                visit = visit_map[row['visit_id']]
                shift = _q(visit['offset']) - starts[first['measure_index'] - 1]
                begin, end = (begin + shift, end + shift)
                require(_q(row['performed_onset_whole']) == begin and _q(row['performed_end_whole']) == end, 'PERFORMANCE_VISIT_TIME')
            ticks = []
            for q, leaf, attack, key in ((begin, ids[0], True, 'onset'), (end, ids[-1], False, 'end')):
                if q not in clock:
                    clock[q] = _decimal(seconds_v2(expected_time, 4 * q))
                seconds = clock[q] + sum((_decimal(_q(h['extra_seconds'])) for h in holds if h['position'] < q or (h['position'] == q and (attack or leaf in h['note_ids']))), Decimal(0))
                require(abs(_decimal(row[key + '_seconds']) - seconds) <= Decimal('0.000001'), 'PERFORMANCE_NOTE_SECONDS')
                tick = int((seconds * 10000).to_integral_value(rounding=ROUND_HALF_EVEN))
                stored = row['note_on_tick' if attack else 'note_off_tick']
                require(type(stored) is int and stored == tick and (abs(Decimal(tick) / 10000 - seconds) <= Decimal('0.00005')), 'PERFORMANCE_TICK_ROUNDING')
                ticks.append(tick)
            require(ticks[1] > ticks[0], 'PERFORMANCE_NOTE_DURATION')
            expected_midi[voice['track'] - 1].extend([('on', ticks[0], voice['channel'], note[pitch_key], 80), ('off', ticks[1], voice['channel'], note[pitch_key], 0)])
        require(seen_attacks == expected_attacks and len(rows) == len(expected_attacks) and (visiting or seen == set(leaves)), 'PERFORMANCE_NOTE_MISSING_OR_DUPLICATE')
        programs = None
        if source.get('ensemble_context') is not None:
            from .ensemble_context import validate_source
            validate_source(source)
            require(reference or visiting or ensemble, 'ENSEMBLE_PROGRAM_PREVIEW_SCOPE')
            changes = []
            for voice in voices:
                player = next((p for p in source['ensemble_context']['selection']['players'] if p['part_id'] == voice['part_id']))
                selections = [(c, None, None) for c in player['changes']]
                if visiting:
                    by_position = {(c['measure_index'], Fraction(*c['onset'])): c for c in player['changes']}
                    selections = []
                    for visit in visit_map.values():
                        number = visit['measure_index']
                        entry = max((p for p in by_position if p <= (number, Fraction(0))))
                        selections.append((by_position[entry], visit, Fraction(0)))
                        selections.extend(((by_position[p], visit, p[1]) for p in sorted(by_position) if p[0] == number and p[1] > 0))
                for change, visit, local in selections:
                    instance = next((i for i in player['instruments'] if i['instance_id'] == change['instance_id']))
                    instrument = instance['instrument_id']
                    if ensemble and voice['channel'] == 9 and instrument == voice['instrument_id']:
                        continue
                    require(instrument in GM_PROGRAMS, 'PERFORMANCE_PROGRAM_NOT_REGISTERED')
                    whole = starts[change['measure_index'] - 1] + Fraction(*change['onset'])
                    performed = _q(visit['offset']) + local if visit is not None else whole
                    seconds = seconds_v2(expected_time, 4 * performed)
                    tick = int((_decimal(seconds) * 10000).to_integral_value(rounding=ROUND_HALF_EVEN))
                    changes.append({'voice_id': voice['voice_id'], 'part_id': voice['part_id'], 'player_id': player['player_id'], 'instance_id': instance['instance_id'], 'instrument_id': instrument, 'program': GM_PROGRAMS[instrument], 'track': voice['track'], 'channel': voice['channel'], 'measure_index': change['measure_index'], 'onset_whole': {'numerator': whole.numerator, 'denominator': whole.denominator}, 'seconds': {'numerator': seconds.numerator, 'denominator': seconds.denominator} if isinstance(seconds, Fraction) else {'decimal_seconds': str(seconds), 'precision': 50}, 'tick': tick, **({'visit_id': visit['visit_id'], 'performed_onset_whole': {'numerator': performed.numerator, 'denominator': performed.denominator}} if visit else {})})
            programs = {'policy_id': 'source-player-visit-program-timeline-v1' if visiting else 'source-player-program-timeline-v1', 'changes': changes}
            numeric_tree(timing['program_timeline'], programs)
        actual = parse_midi(midi, program_timeline=programs is not None)
        require(len(actual) == len(voices) + 1, 'PERFORMANCE_TRACK_COUNT')
        for v, events, track in zip(voices, expected_midi, actual[1:]):
            if programs is not None:
                events.extend((('program', p['tick'], v['channel'], p['program']) for p in programs['changes'] if p['track'] == v['track']))
                events.sort(key=lambda e: (e[1], {'off': 0, 'program': 1, 'on': 2}[e[0]], e[3]))
                require(track == events, 'PERFORMANCE_ACTUAL_MIDI_EVENTS')
            else:
                events.sort(key=lambda e: (e[1], e[0] == 'on', e[3]))
                require(track == ([] if kit or ensemble and v['channel'] == 9 else [('program', 0, v['channel'], v['program'])]) + events, 'PERFORMANCE_ACTUAL_MIDI_EVENTS')
    result = {'status': 'SOURCE_TIMED_PERFORMANCE_MIDI_VERIFIED_SCOPED', 'source_id': source['score_id'], 'midi_sha256': timing['midi_sha256'], 'tracks': len(actual), 'attacks': len(rows), 'note_leaves': len(leaves), 'native_printed_midi': 'NOT_QUALIFIED', 'expression_audio': 'NOT_APPLIED_BY_TEMPO_ONLY_PREVIEW'}
    if ensemble:
        result.update(status='SOURCE_TIMED_ENSEMBLE_MIDI_VERIFIED_SCOPED', performance_profile=scope['policy_id'],
                      percussion_attacks=sum(r['channel'] == 9 for r in rows))
        glissandi = [row for row in scope.get('unperformed_notation', ()) if row['kind'] == 'glissando']
        if glissandi:
            result.update(unperformed_glissandi=len(glissandi),
                          continuous_pitch_motion='NOT_COMPUTED_PERFORMANCE')
        rolls = [r for r in scope.get('unperformed_notation', ()) if r['kind'] == 'tremolo_single']
        if rolls:
            result.update(unperformed_rolls=len(rolls),
                          roll_subdivision='UNRESOLVED_UNMEASURED_PERFORMANCE')
    if visiting:
        result.update(performance_profile=scope['policy_id'], playback_visits=len(visit_map), state_replay='VERIFIED_AGAINST_PRINTED_SOURCE_AT_EACH_VISIT')
    if metrical:
        result.update(status='SOURCE_TIMED_METRICAL_MIDI_VERIFIED_SCOPED', performance_profile=scope['policy_id'], grace_timing=scope['grace_timing'], excluded_grace_groups=len(scope['excluded_graces']), excluded_grace_note_leaves=sum((len(group['note_ids']) for group in scope['excluded_graces'])))
    if reference:
        result.update(status='SOURCE_TIMED_PART_REFERENCE_MIDI_VERIFIED_SCOPED', performance_profile=scope['policy_id'], cue_performance=scope['cue_performance'], excluded_cue_note_leaves=len(scope['excluded_cue_note_ids']), cue_added_attacks=0)
    if kit:
        result.update(status='SOURCE_TIMED_UNPITCHED_MIDI_VERIFIED_SCOPED', performance_profile=scope['policy_id'], locator_semantics=scope['locator_semantics'])
        if scope.get('excluded_graces'):
            result.update(grace_timing=scope['grace_timing'], excluded_grace_groups=len(scope['excluded_graces']),
                          excluded_grace_note_leaves=sum(len(group['note_ids']) for group in scope['excluded_graces']))
    return result
