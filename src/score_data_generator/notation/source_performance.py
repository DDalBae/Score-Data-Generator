"""Source-timed note preview: exact metrical music, explicit synthetic clock.

This writes SMF bytes without native rendering, synthesis, or score mutation.
The fixed microsecond grid represents performed seconds, not notated bars.
"""
from score_data_generator.contracts.metrical_preview import ENSEMBLE_FAMILIES
from score_data_generator.notation.rule_sampling import POLICIES as RULE_SAMPLING_POLICIES
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
from fractions import Fraction
import struct

from score_data_generator.contracts import canonical_sha256
from .tempo_timeline import expressive_curve_selected, validate_curve_source, curve_timing_projection, validate_holds
from .tempo_math import add, decimal, integral, unwire, wire

POLICY='source-timed-performance-v1'
METRICAL_PROFILE='metrical-notes-with-uncomputed-graces-v1'
METRICAL_POLICY='source-timed-metrical-preview-v1'
REFERENCE_PROFILE='global-metrical-part-reference-preview-v1'
REFERENCE_POLICY='source-timed-part-reference-preview-v1'
KIT_PROFILE='global-metrical-two-voice-kit-preview-v1'
KIT_POLICY='source-timed-unpitched-preview-v1'
ENSEMBLE_PROFILE = 'ensemble-metrical-notes-and-hits'
ENSEMBLE_POLICY = 'source-timed-ensemble-preview'
GRID='PERFORMED_TIME_GRID_NOT_NOTATED_BAR_GRID'
PPQ=10000
from .metrical_visits import PROFILE as VISIT_PROFILE, POLICY as VISIT_POLICY


def _q(row):return Fraction(row['numerator'],row['denominator'])


def _reference_scope(source):
    """The opt-in instrumental preview consumes performed events only."""
    from .part_cue_overlay import multi_page_context
    from .guitar_realization import selected as realized
    from .instrumentation import STRING_VOICES_POLICY
    tab = source.get('tablature') or {}
    string_voices = (source.get('instrumentation', {}).get('policy_id') == STRING_VOICES_POLICY
        and realized(tab.get('harmony_chart', {}).get('policy'))
        and len(source.get('voices', ())) in (1, 2) and not source.get('view_projection'))
    # Each voice owns one duration at a time. A realized chord can contribute
    # multiple actual leaves at that instant, never the chart's extra tones.
    def playable(event):
        count = len(event.get('notes', ()))
        if event.get('kind') == 'chord':
            return string_voices and 2 <= count <= 6
        return event.get('kind') in {'note','rest','mrest'} and count == (event['kind'] == 'note')
    policy=source.get('score_variation',{}).get('policy',{}).get('policy_id')
    development_context=policy=='rule-sampled-development-music-v1'
    tonal_context = policy in ('rule-sampled-tonal-music-v1','rule-sampled-advanced-tonal-music-v1','rule-sampled-varied-tonal-music-v1','rule-sampled-varied-tonal-music-v2','rule-sampled-varied-tonal-music-v3','rule-sampled-varied-tonal-music-v4') or development_context
    if tonal_context:
        from score_data_generator.dataset.tonal_grammar import validate
        validate(source)
    if development_context:
        from score_data_generator.dataset.music_development import validate
        validate(source)
    register_context = (source.get('instrumentation', {}).get('policy_id') == 'declarative-instruments-register-v3'
        and (multi_page_context(source) or tonal_context))
    if register_context:
        from score_data_generator.dataset.register_plan import validate_source
        validate_source(source)
    if (source.get('family') != 'ensemble_score_bounded' or 'temporal_domain' in source
            or source.get('composition', {}).get('policy_id') != 'composable-music-v1'
            or not (register_context or string_voices or source.get('instrumentation', {}).get('policy_id') in {'declarative-instruments-v1', 'declarative-instruments-v2'})
            or not 8 <= len(source.get('measures', [])) <= (128 if development_context else 16) or not 1 <= len(source.get('parts', [])) <= 4
            or any(m.get('kind') != 'complete' for m in source['measures'])
            or [m['number'] for m in source['measures']] != list(range(1, len(source['measures']) + 1))
            or any(source.get(k) for k in ('grace_groups', 'rhythm_slash', 'measure_repeats', 'beat_repeats', 'tempo_timeline'))
            or not all(playable(e) for e in source.get('events', []))):
        raise ValueError('PERFORMANCE_PART_REFERENCE_SCOPE')
    for measure in source['measures']:
        for staff in source['staves']:
            states = [s for s in source['state_timeline'] if s['staff_id'] == staff['staff_id']
                and (s['measure_index'], _q(s['onset'])) <= (measure['number'], Fraction(0))]
            if not states:raise ValueError('PERFORMANCE_PART_REFERENCE_GLOBAL_METER')
            state = max(states, key=lambda s: (s['measure_index'], _q(s['onset'])))
            if Fraction(state['meter_count'], state['meter_unit']) != _q(measure['duration']):
                raise ValueError('PERFORMANCE_PART_REFERENCE_GLOBAL_METER')
        for voice in source['voices']:
            rows = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id'] and e['measure_index'] == measure['number']),
                key=lambda e: (_q(e['onset']), e['event_id']))
            cursor = Fraction(0)
            for event in rows:
                if _q(event['onset']) != cursor or _q(event['duration']) <= 0:
                    raise ValueError('PERFORMANCE_PART_REFERENCE_MONOPHONIC_TIME')
                cursor += _q(event['duration'])
            if cursor != _q(measure['duration']):raise ValueError('PERFORMANCE_PART_REFERENCE_MONOPHONIC_TIME')
    from .part_cue_overlay import selected, validate_view, cue_rows
    if selected(source):validate_view(source)
    result = {'policy_id': REFERENCE_PROFILE, 'cue_performance': 'PRINTED_REFERENCE_NOT_PERFORMED',
        'excluded_cue_note_ids': [n['cue_note_id'] for e in cue_rows(source) for n in e['notes']]}
    if tab:
        fingers = tab.get('instructions', [])
        harmonics = source.get('instrument_techniques', {}).get('harmonics', [])
        if (source.get('score_variation', {}).get('policy', {}).get('policy_id') not in RULE_SAMPLING_POLICIES
                or len(source['parts']) != 1 or source['parts'][0]['instrument_id'] != 'guitar'
                or tab.get('view_kind') != 'standard'
                or tab.get('techniques') or tab.get('bends')
                or any(not string_voices or item.get('kind') != 'finger'
                       or item.get('performance') != 'NOT_COMPUTED_TECHNIQUE_EXECUTION'
                       for item in fingers)
                or any(not string_voices or row.get('kind') != 'natural_octave' for row in harmonics)):
            raise ValueError('PERFORMANCE_STANDARD_GUITAR_SCOPE')
        from score_data_generator.core.score import Score
        Score.from_mapping(source)
        result['tablature_performance'] = 'SOURCE_NOTE_PITCH_AND_METRICAL_TIME_ONLY'
        if harmonics:
            # The attack is the sounding leaf, not the stopped pitch or an
            # extra note at the printed touch reference.
            from score_data_generator.dataset.harmonics import validate_harmonics
            validate_harmonics(source)
            result['conventional_harmonics'] = [
                {key: row[key] for key in ('control_id','note_id','sounding_midi','performance_policy')}
                for row in harmonics]
        if fingers:
            result['unperformed_fingering_ids'] = [item['instruction_id'] for item in fingers]
    return result


def _metrical_scope(source, profile):
    """Inventory retained nonmetrical notes without assigning them any time."""
    if profile is None:
        return None
    if type(profile) is not str or profile != METRICAL_PROFILE:
        raise ValueError('PERFORMANCE_PREVIEW_PROFILE')
    composition = source.get('composition')
    if type(composition) is not dict or type(composition.get('resolved_presentation')) is not dict:
        raise ValueError('PERFORMANCE_METRICAL_PROFILE_SOURCE_SCOPE')
    presentation = composition['resolved_presentation']
    plan = source.get('polyphony')
    parts = source.get('parts', [])
    if (source.get('family') != 'piano_grand_staff' or 'temporal_domain' in source
            or composition.get('policy_id') != 'composable-music-v1'
            or presentation.get('piano_engraving') != {'policy_id': 'piano-beam-clearance-v1'}
            or type(plan) is not dict or type(plan.get('policy')) is not dict
            or plan.get('policy', {}).get('policy_id') != 'sustained-piano-polyphony-v3'
            or type(parts) is not list or len(parts) != 1 or type(parts[0]) is not dict
            or parts[0].get('instrument_id') != 'piano' or type(parts[0].get('transposition_semitones')) is not int
            or parts[0].get('transposition_semitones') != 0):
        raise ValueError('PERFORMANCE_METRICAL_PROFILE_SOURCE_SCOPE')
    events = {e['event_id']: e for e in source['events']}
    occupied = set(events) | {n['note_id'] for e in source['events'] for n in e.get('notes', [])}
    for rows, field in (('measures', 'measure_id'), ('state_timeline', 'state_id'),
            ('relations', 'relation_id'), ('notation_controls', 'control_id'), ('time_controls', 'control_id')):
        occupied.update(row[field] for row in source.get(rows, []))
    groups = source.get('grace_groups')
    if type(groups) is not list:
        raise ValueError('PERFORMANCE_GRACE_GROUPS')
    inventory, anchors = [], set()
    for group in groups:
        if (type(group) is not dict or set(group) != {'group_id', 'anchor_event_id', 'placement',
                'slashed', 'performance_policy', 'notes'}
                or type(group['group_id']) is not str or not group['group_id']
                or group['group_id'] in occupied or type(group['anchor_event_id']) is not str
                or group['anchor_event_id'] not in events or group['anchor_event_id'] in anchors
                or not events[group['anchor_event_id']].get('notes')
                or group['placement'] != 'before' or group['slashed'] is not True
                or group['performance_policy'] != 'NOT_COMPUTED_PERFORMANCE'
                or type(group['notes']) is not list or len(group['notes']) != 2):
            raise ValueError('PERFORMANCE_GRACE_SOURCE_OWNERSHIP')
        occupied.add(group['group_id']); anchors.add(group['anchor_event_id'])
        ids = []
        for note in group['notes']:
            if (type(note) is not dict or set(note) != {'note_id', 'notated_duration', 'written_pitch', 'sounding_midi'}
                    or type(note['note_id']) is not str or not note['note_id'] or note['note_id'] in occupied):
                raise ValueError('PERFORMANCE_GRACE_NOTE_IDENTITY')
            pitch, duration = note['written_pitch'], note['notated_duration']
            if (type(duration) is not dict or duration != {'base': 16, 'dots': 0, 'tuplet_ratio': None}
                    or type(duration['base']) is not int or type(duration['dots']) is not int
                    or type(pitch) is not dict or set(pitch) != {'step', 'alter', 'octave'}
                    or type(pitch['step']) is not str or pitch['step'] not in ('c', 'd', 'e', 'f', 'g', 'a', 'b')
                    or type(pitch['alter']) is not int or pitch['alter'] not in (-2, -1, 0, 1, 2)
                    or type(pitch['octave']) is not int or not 0 <= pitch['octave'] <= 9
                    or type(note['sounding_midi']) is not int or not 0 <= note['sounding_midi'] <= 127
                    or note['sounding_midi'] != 12 * (pitch['octave'] + 1)
                        + {'c': 0, 'd': 2, 'e': 4, 'f': 5, 'g': 7, 'a': 9, 'b': 11}[pitch['step']] + pitch['alter']):
                raise ValueError('PERFORMANCE_GRACE_NOTE_SOURCE')
            occupied.add(note['note_id']); ids.append(note['note_id'])
        inventory.append({'group_id': group['group_id'], 'anchor_event_id': group['anchor_event_id'], 'note_ids': ids})
    from score_data_generator.dataset.polyphony import validate_polyphony_source
    validate_polyphony_source(source)
    return {'policy_id': METRICAL_PROFILE, 'grace_timing': 'NOT_COMPUTED_PERFORMANCE', 'excluded_graces': inventory}


def _kit_scope(source):
    """Explicit typed playback locators; never assign a melodic drum pitch."""
    from score_data_generator.core.score import Score
    Score.from_mapping(source)
    from .percussion_grace import preview_context
    from .percussion_techniques import validate_source as technique_controls
    has_grace_selection = 'percussion_grace_plan' in source or bool(source.get('grace_groups'))
    explicit_graces = has_grace_selection and preview_context(source)
    owned = technique_controls(source)
    if (source.get('family')!='drumset' or source.get('sound_kind')!='unpitched'
            or len(source['voices'])!=2 or len(source['parts'])!=1
            or source['parts'][0]['instrument_id']!='drumset'
            or 'temporal_domain' in source or has_grace_selection and not explicit_graces
            or any(c['kind'] not in {'articulation', 'sticking'} and c['control_id'] not in owned
                   for c in source['notation_controls'])
            or any(e.get('sound_kind')!='unpitched' or any(type(n.get('playback_midi_key')) is not int
                or 'sounding_midi' in n or 'written_pitch' in n for n in e['notes']) for e in source['events'])):
        raise ValueError('PERFORMANCE_TWO_VOICE_KIT_SCOPE')
    result = {'policy_id':KIT_PROFILE,'locator_semantics':'UNPITCHED_PLAYBACK_KEY_NOT_MELODIC_PITCH',
        'native_printed_midi':'NOT_QUALIFIED'}
    if explicit_graces:
        from .percussion_grace import excluded_preview_inventory
        result.update(grace_timing='NOT_COMPUTED_PERFORMANCE', excluded_graces=excluded_preview_inventory(source))
    return result


def _printed_directions(source):
    """Expression/rehearsal time anchors are not tempo points."""
    rows = []
    for c in source.get('time_controls', ()):
        if c['kind'] not in {'expression', 'rehearsal'}:
            continue
        if (c.get('performance_policy') != 'NOT_COMPUTED_EXPRESSIVE_TIMING'
                or c.get('metronome_bpm') is not None or c.get('metronome_quarter_bpm') is not None):
            raise ValueError('PERFORMANCE_PRINTED_DIRECTION_CLOCK')
        rows.append({k: c[k] for k in ('control_id', 'kind', 'text', 'anchor')})
    return rows


def _ensemble_scope(source):
    """Source-time metrical preview with explicit typed percussion locators."""
    from score_data_generator.core.score import Score
    from .percussion_registry import kit_mapping, KIT_MAP_ID, METERED_KIT_MAP_ID
    from .instrument_registry import ENSEMBLE_GM_PROGRAMS
    Score.from_mapping(source)
    if (source['family'] not in ENSEMBLE_FAMILIES
            or source.get('temporal_domain')
            or source.get('view_projection') or not 1 <= len(source['parts']) <= 12):
        raise ValueError('PERFORMANCE_ENSEMBLE_METRICAL_SCOPE')
    parts = {p['part_id']: p['instrument_id'] for p in source['parts']}
    instrument_for_voice = {v['voice_id']: parts[v['part_id']] for v in source['voices']}
    hits = kit_mapping(source.get('kit_map_id') or (METERED_KIT_MAP_ID if source.get('rhythm_section') else KIT_MAP_ID))
    for event in source['events']:
        instrument = instrument_for_voice[event['voice_id']]
        unpitched = instrument in {'snare', 'drumset'}
        if (not unpitched and instrument not in ENSEMBLE_GM_PROGRAMS
                or event.get('sound_kind', 'pitched') != ('unpitched' if unpitched else 'pitched')):
            raise ValueError('PERFORMANCE_ENSEMBLE_INSTRUMENT_BINDING')
        if unpitched:
            for note in event['notes']:
                identity = note['instrument_id']
                if (identity not in hits or instrument == 'snare' and identity != 'snare'
                        or type(note.get('playback_midi_key')) is not int
                        or note['playback_midi_key'] != hits[identity][3] or 'sounding_midi' in note):
                    raise ValueError('PERFORMANCE_ENSEMBLE_HIT_BINDING')
    excluded = []
    for group in source.get('grace_groups', ()):
        if group['performance_policy'] != 'NOT_COMPUTED_PERFORMANCE':
            raise ValueError('PERFORMANCE_ENSEMBLE_GRACE_REALIZATION')
        excluded.append({'group_id':group['group_id'], 'anchor_event_id':group['anchor_event_id'],
                         'note_ids':[n['note_id'] for n in group['notes']]})
    directions = _printed_directions(source)
    untimed = []
    for control in source.get('notation_controls', ()):
        if control['kind'] == 'tremolo_single':
            # The source note determines the clock. Three printed strokes
            # do not specify three attacks or a subdivision of this beat.
            if (control['value'] != 'unmeasured'
                    or not (source.get('musical_notation') or {}).get('occurrence_plan')
                    or control.get('performance_policy') != 'UNRESOLVED_UNMEASURED_PERFORMANCE'
                    or instrument_for_voice.get(control.get('voice_id')) != 'marimba'
                    or (control.get('occurrence') or {}).get('attachment') != 'event'
                    or len(control['event_ids']) != 1 or control['note_ids']):
                raise ValueError('PERFORMANCE_ENSEMBLE_ROLL_SCOPE')
            untimed.append({key:control[key] for key in (
                'control_id', 'kind', 'event_ids', 'note_ids', 'staff_id', 'voice_id',
                'value', 'strokes', 'performance_policy')})
            continue
        if control['kind'] not in {'arpeggio', 'pedal', 'fermata', 'glissando'}:
            continue
        if control['kind'] == 'fermata' and expressive_curve_selected(source.get('tempo_timeline')):
            continue  # The explicit hold validator binds this control to performed seconds.
        if control.get('performance_policy') != 'NOT_COMPUTED_PERFORMANCE':
            raise ValueError('PERFORMANCE_ENSEMBLE_UNRESOLVED_EXPRESSION')
        item = {k: control[k] for k in ('control_id', 'kind', 'event_ids', 'note_ids')}
        if control['kind'] == 'glissando':
            # Score.from_mapping above checks the ordered source leaves, instrument and direction.
            # The metrical preview plays both written endpoints; continuous pitch is unperformed.
            span = control.get('span')
            if type(span) is not dict or span.get('policy_id') != 'pitched-span-v1':
                raise ValueError('PERFORMANCE_ENSEMBLE_TYPED_GLISSANDO_REQUIRED')
            item.update(value=control['value'], span=dict(span), staff_id=control['staff_id'],
                        voice_id=control['voice_id'], continuous_pitch_motion='NOT_COMPUTED_PERFORMANCE')
        untimed.append(item)
    tab = source.get('tablature')
    if tab is not None:
        from .instrumental_strategy import VOICES
        from .instrument_registry import POLICY as SINGLE
        # The two types of guitar staff share a single sounding stream per
        # voice. TAB is a second view of those attacks, never another track.
        instrumentation = source.get('instrumentation', {})
        expected = {SINGLE: 1, VOICES: 2}.get(instrumentation.get('policy_id'))
        selection = (source.get('composition_strategy') or {}).get('selection', {})
        if (not selection or list(parts.values()) != ['guitar']
                or expected != len(instrument_for_voice)
                or (expected == 1 and (selection.get('instrumental_polyphony') is not False
                    or source['voices'][0]['role'] != 'melody'
                    or any(len(e['notes']) > 1 for e in source['events'])))
                or tab.get('view_kind') != 'standard'
                or tab.get('policy_id') != 'modern-string-tab-v2'
                or set(tab) != {'policy_id', 'view_kind', 'setups', 'assignments', 'diagrams'}
                or source.get('instrument_techniques')):
            raise ValueError('PERFORMANCE_ENSEMBLE_GUITAR_SCOPE')
    return {'policy_id': ENSEMBLE_PROFILE, 'excluded_graces':excluded,
            **({'tablature_performance':'SOURCE_NOTE_PITCH_AND_METRICAL_TIME_ONLY'} if tab else {}),
            **({'printed_directions': directions} if directions else {}),
            **({'unperformed_notation': untimed} if untimed else {}),
            'notated_fermata_duration':'NOT_COMPUTED_WITHOUT_EXPLICIT_HOLD', 'locator_semantics': 'UNPITCHED_PLAYBACK_KEY_NOT_MELODIC_PITCH',
            'printed_midi': 'NOT_QUALIFIED'}


def validate_scope(source, *, profile=None):
    if 'piano_display_plan' in source:
        from .piano_display import origin_source
        source = origin_source(source)
    if profile == VISIT_PROFILE:
        from .metrical_visits import scope as visit_scope
        scope = visit_scope(source)
    elif profile == ENSEMBLE_PROFILE:
        scope = _ensemble_scope(source)
    else:
        scope = _kit_scope(source) if profile == KIT_PROFILE else _reference_scope(source) if profile == REFERENCE_PROFILE else _metrical_scope(source, profile)
    finger_controls = set()
    if 'piano_hand_plan' in source:
        from .piano_hand_plan import validate_source
        validate_source(source)
    if 'fingering_plan' in source:
        from .fingering_plan import validate_source
        validate_source(source)
        finger_controls = {c['control_id'] for c in source['fingering_plan']['controls']}
    if 'rhythm_slash' in source:
        from score_data_generator.dataset.rhythm_slash import validate_source
        validate_source(source)
        if source['rhythm_slash']['status'] == 'UNSPECIFIED_BY_NOTATION':
            raise ValueError('UNRESOLVED_PITCH_REALIZATION')
    if expressive_curve_selected(source.get('tempo_timeline')):
        validate_curve_source(source)
    else:
        point_clock(source, profile=profile)
    tab_reference = profile in (REFERENCE_PROFILE, ENSEMBLE_PROFILE) and scope.get('tablature_performance') == 'SOURCE_NOTE_PITCH_AND_METRICAL_TIME_ONLY'
    # _kit_scope checks the exact legend and editorial IDs against snare
    # occurrences. A legend never introduces another timed note or effect.
    allowed = {'dynamic', 'articulation', 'hairpin', 'fermata'}
    if profile == ENSEMBLE_PROFILE:
        allowed.update({'sticking', 'breath', 'ornament', 'arpeggio', 'pedal', 'glissando', 'tremolo_single'})
    unknown = profile != KIT_PROFILE and any(
        c['kind'] not in allowed and not (c['kind'] == 'fingering' and c.get('control_id') in finger_controls)
        for c in source.get('notation_controls', []))
    if (source.get('grace_groups') and scope is None or source.get('tablature') and not tab_reference or unknown
            or any(r['kind'] in {'gliss', 'glissando', 'trill', 'ottava', 'pedal'} for r in source.get('relations', []))):
        raise ValueError('PERFORMANCE_CONTROL_NOT_SUPPORTED')
    if profile not in (KIT_PROFILE, ENSEMBLE_PROFILE) and any((e.get('sound_kind', 'pitched') != 'pitched' for e in source['events'])):
        raise ValueError('PERFORMANCE_UNPITCHED_NOT_SUPPORTED')
    navigation = source.get('navigation', {})
    if profile != VISIT_PROFILE and any((navigation.get(k) for k in ('repeats', 'endings', 'marks'))):
        raise ValueError('PERFORMANCE_NAVIGATION_NOT_SUPPORTED')
    from .tempo_timeline import hold_notation_controls
    if (profile != ENSEMBLE_PROFILE or expressive_curve_selected(source.get('tempo_timeline'))) and [c for c in source.get('notation_controls', []) if c['kind'] == 'fermata'] != (hold_notation_controls(source) if expressive_curve_selected(source.get('tempo_timeline')) else []):
        raise ValueError('PERFORMANCE_UNBOUND_FERMATA')
    return scope


def point_clock(source, *, profile=None):
    """Global tempo points for the metrical seconds grid.

    No annotation is inserted in the score and legacy unselected preview scope
    retains its refusal. The existing seconds-grid writer consumes this clock.
    """
    if profile == VISIT_PROFILE:
        from .metrical_visits import scope, clock
        return clock(source, scope(source)['traversal']['visits'])
    from .tempo_timeline import BAR_POLICY, timing_projection
    if (profile == ENSEMBLE_PROFILE and source.get('family') in ENSEMBLE_FAMILIES
            and source.get('tempo_timeline') == {'policy_id': BAR_POLICY}
            and source.get('composition_strategy', {}).get('selection', {}).get('policy_id')
            == 'instrumental-section-strategy-v1'):
        # Use the existing global points. Neither the second printed tempo
        # nor intervening rests can be dropped from the performance clock.
        clock = timing_projection(source)
        segments = []
        for row in clock['segments']:
            period = wire(60 / _q(row['quarter_equivalent_bpm']))
            segments.append(dict(control_id=row['control_id'], transition_id=None,
                law='linear_quarter_period', start_quarter=wire(4 * _q(row['start_whole_note'])),
                end_quarter=wire(4 * _q(row['end_whole_note'])),
                start_quarter_period_seconds=period, end_quarter_period_seconds=dict(period),
                start_seconds=row['start_seconds'], end_seconds=row['end_seconds'],
                duration_seconds=row['duration_seconds']))
        return {**clock, 'segments': segments}
    beat_chain = source.get('beat_repeats', {}).get('policy', {}).get('policy_id') == 'previous-beat-repeat-v2'
    register = source.get('register_plan', {}).get('policy', {}).get('policy_id') == 'role-aware-register-plan-v1'
    reference = profile in (REFERENCE_PROFILE, KIT_PROFILE, ENSEMBLE_PROFILE)
    if profile == KIT_PROFILE:
        _kit_scope(source)
    elif profile == REFERENCE_PROFILE:
        _reference_scope(source)
    if (not reference and not beat_chain and not register and 'ossia_plan' not in source and source.get('rhythm_slash', {}).get('status') != 'EXPLICITLY_REALIZED'
            and source.get('structured_harmony', {}).get('policy', {}).get('policy_id') != 'structured-harmony-timeline-v1'
            or 'tempo_timeline' in source):
        raise ValueError('PERFORMANCE_EXPLICIT_TEMPO_V2_REQUIRED')
    if beat_chain:
        from score_data_generator.dataset.beat_repeats import validate_repeat_source
        validate_repeat_source(source)
    if register:
        from score_data_generator.dataset.register_plan import validate_source
        validate_source(source)
    controls = source.get('time_controls', [])
    if source.get('ensemble_context') is not None:
        from score_data_generator.dataset.ensemble_context import validate_source
        from .ensemble_context import context_labels
        validate_source(source)
        label_ids={r['control_id'] for r in context_labels(source['ensemble_context'],source['staves'])}
        controls=[c for c in controls if c['control_id'] not in label_ids]
    if profile == ENSEMBLE_PROFILE:
        excluded = {c['control_id'] for c in _printed_directions(source)}
        controls = [c for c in controls if c['control_id'] not in excluded]
    if len(controls) != 1:
        raise ValueError('PERFORMANCE_INITIAL_POINT_TEMPO_REQUIRED')
    c = controls[0]; anchor = c.get('anchor', {})
    if (c.get('kind') != 'tempo' or c.get('scope') != 'global'
            or anchor.get('measure_index') != 1 or anchor.get('onset') != wire(Fraction(0))
            or type(c.get('metronome_bpm')) is not int or c['metronome_bpm'] <= 0
            or type(c.get('beat_unit')) is not int or c['beat_unit'] not in (2, 4, 8, 16)
            or type(c.get('beat_dots')) is not int or not 0 <= c['beat_dots'] <= 2
            or anchor.get('staff_id') != source['staves'][0]['staff_id']
            or anchor.get('part_id') != source['parts'][0]['part_id']):
        raise ValueError('PERFORMANCE_INITIAL_POINT_TEMPO_REQUIRED')
    beats = Fraction(4, c['beat_unit']) * sum((Fraction(1, 2**n) for n in range(c['beat_dots'] + 1)), Fraction(0))
    period = Fraction(60, c['metronome_bpm']) / beats
    length = 4 * sum((_q(m['duration']) for m in source['measures']), Fraction(0))
    if length <= 0: raise ValueError('PERFORMANCE_POSITIVE_SOURCE_TIME')
    return {'policy_id': 'source-initial-point-clock-v1', 'segments': [{
        'control_id': c['control_id'], 'transition_id': None, 'law': 'linear_quarter_period',
        'start_quarter': wire(Fraction(0)), 'end_quarter': wire(length),
        'start_quarter_period_seconds': wire(period), 'end_quarter_period_seconds': wire(period),
        'start_seconds': wire(Fraction(0)), 'duration_seconds': wire(length*period),
        'end_seconds': wire(length*period)}], 'total_seconds': wire(length*period)}


def _clock(projection,q):
    row=next(s for s in reversed(projection['segments']) if _q(s['start_quarter'])<=4*q)
    start,end=_q(row['start_quarter']),_q(row['end_quarter'])
    return add(unwire(row['start_seconds']),integral(row['law'],end-start,4*q-start,
        60/_q(row['start_quarter_period_seconds']),60/_q(row['end_quarter_period_seconds'])))


def _tick(seconds):
    with localcontext() as ctx:
        ctx.prec=50
        tick=int((decimal(seconds)*PPQ).to_integral_value(rounding=ROUND_HALF_EVEN))
        if tick<0 or tick>=2**28 or abs(Decimal(tick)/PPQ-decimal(seconds))>Decimal('0.00005'):
            raise ValueError('PERFORMANCE_TICK_BOUND_OR_ERROR')
        return tick


def schedule(source, *, realization=None, profile=None, ossia_choices=None, performance_source=None):
    """One attack per tie chain; a chord grid requires its exact concrete parent."""
    if (performance_source is not None or source.get('view_kind') == 'chord_grid'
            or source.get('schema_version') == 'sdg_harmony_chart'):
        from score_data_generator.dataset.chord_grid import performance_authority
        source = performance_authority(source, performance_source)
    actual_source = source
    if 'piano_display_plan' in source:
        from .piano_display import origin_source
        source = origin_source(source)
    if 'temporal_domain' in source:
        if profile is not None:raise ValueError('PERFORMANCE_METRICAL_PROFILE_SOURCE_SCOPE')
        from .temporal_performance import schedule as temporal_schedule
        return temporal_schedule(source,realization)
    if realization is not None:raise ValueError('PERFORMANCE_UNEXPECTED_REALIZATION')
    scope = validate_scope(source, profile=profile)
    choices = None
    if 'ossia_plan' in source:
        from .ossia import performance_projection
        source, choices = performance_projection(source, ossia_choices)
    elif ossia_choices is not None:
        raise ValueError('OSSIA_PERFORMANCE_WITHOUT_PLAN')
    kit = profile==KIT_PROFILE
    ensemble = profile == ENSEMBLE_PROFILE
    from .instrument_registry import performance_programs, ENSEMBLE_GM_PROGRAMS
    GM_PROGRAMS = ENSEMBLE_GM_PROGRAMS if ensemble else performance_programs(source)
    starts=[Fraction(0)]
    for m in source['measures']:starts.append(starts[-1]+_q(m['duration']))
    parts={p['part_id']:p for p in source['parts']}
    staves={s['staff_id']:s for s in source['staves']}
    channels=[i for i in range(16) if i!=9]
    if len(source['voices'])>len(channels):raise ValueError('PERFORMANCE_CHANNEL_CAP')
    voices=[]
    melodic_channels = iter(channels)
    for i,v in enumerate(source['voices']):
        part=parts[staves[v['semantic_staff_id']]['part_id']]
        percussion = kit or ensemble and part['instrument_id'] in {'snare', 'drumset'}
        if not percussion and part['instrument_id'] not in GM_PROGRAMS:raise ValueError('PERFORMANCE_PROGRAM_NOT_REGISTERED')
        voices.append({'voice_id':v['voice_id'],'part_id':part['part_id'],'staff_id':v['semantic_staff_id'],
            'instrument_id':part['instrument_id'],'program':None if percussion else GM_PROGRAMS[part['instrument_id']],'channel':9 if percussion else next(melodic_channels),'track':i+1})
    voice_map={v['voice_id']:v for v in voices}
    leaves={n['note_id']:(e,n) for e in source['events'] for n in e.get('notes',[])}
    following,previous={},{}
    for r in source.get('relations',[]):
        if r['kind']!='tie':continue
        if len(r['note_ids'])!=2:raise ValueError('PERFORMANCE_TIE_CARDINALITY')
        a,b=r['note_ids']
        if a not in leaves or b not in leaves or a in following or b in previous:raise ValueError('PERFORMANCE_TIE_OWNER')
        ea,na=leaves[a];eb,nb=leaves[b]
        aend=starts[ea['measure_index']-1]+_q(ea['onset'])+_q(ea['duration'])
        bstart=starts[eb['measure_index']-1]+_q(eb['onset'])
        if 'sounding_midi' not in na or 'sounding_midi' not in nb or ea['voice_id']!=eb['voice_id'] or na['sounding_midi']!=nb['sounding_midi'] or aend!=bstart:
            raise ValueError('PERFORMANCE_TIE_TIME_OR_PITCH')
        following[a]=b;previous[b]=a
    if profile == VISIT_PROFILE:
        projection=point_clock(source, profile=profile);holds=[]
    elif expressive_curve_selected(source.get('tempo_timeline')):
        projection=curve_timing_projection(source);holds=validate_holds(source,source['tempo_timeline'])
    else:
        projection=point_clock(source, profile=profile);holds=[]
    def timed(q,leaf,attack):
        value=_clock(projection,q)
        for h in holds:
            if h['position']<q or h['position']==q and (attack or leaf in h['note_ids']):
                value=add(value,_q(h['extra_seconds']))
        return value
    rows=[];consumed=set()
    for nid,(event,note) in leaves.items():
        if nid in previous:continue
        chain=[nid]
        while chain[-1] in following:
            target=following[chain[-1]]
            if target in chain:raise ValueError('PERFORMANCE_TIE_CYCLE')
            chain.append(target)
        consumed.update(chain)
        last=leaves[chain[-1]][0]
        a=starts[event['measure_index']-1]+_q(event['onset'])
        b=starts[last['measure_index']-1]+_q(last['onset'])+_q(last['duration'])
        binding=voice_map[event['voice_id']]
        pitch_key = 'playback_midi_key' if binding['channel'] == 9 else 'sounding_midi'
        selected_visits = ([v for v in scope['traversal']['visits'] if v['measure_index'] == event['measure_index']]
            if profile == VISIT_PROFILE else [None])
        for visit in selected_visits:
            shift = _q(visit['offset']) - starts[event['measure_index']-1] if visit else Fraction(0)
            on,off=timed(a+shift,nid,True),timed(b+shift,chain[-1],False)
            if off<=on:raise ValueError('PERFORMANCE_NOTE_DURATION')
            rows.append({'note_ids':chain,'event_ids':[leaves[n][0]['event_id'] for n in chain],
                'voice_id':event['voice_id'],'part_id':binding['part_id'],'channel':binding['channel'],'track':binding['track'],
                pitch_key:note[pitch_key],'onset_whole':wire(a),'end_whole':wire(b),
                'onset_seconds':wire(on),'end_seconds':wire(off),'note_on_tick':_tick(on),'note_off_tick':_tick(off),'velocity':80,
                **({'visit_id': visit['visit_id'], 'performed_onset_whole': wire(a+shift),
                    'performed_end_whole': wire(b+shift)} if visit else {})})
    if consumed!=set(leaves):raise ValueError('PERFORMANCE_TIE_ORPHAN_OR_CYCLE')
    def midi_key(row):
        return row['playback_midi_key' if row['channel'] == 9 else 'sounding_midi']
    rows.sort(key=lambda r:(r['note_on_tick'],r['track'],midi_key(r),r['note_ids']))
    active={}
    for r in rows:
        key=r['channel'],midi_key(r)
        if active.get(key,-1)>r['note_on_tick']:raise ValueError('PERFORMANCE_SAME_VOICE_PITCH_OVERLAP')
        active[key]=r['note_off_tick']
    result = {'policy_id':ENSEMBLE_POLICY if ensemble else VISIT_POLICY if profile == VISIT_PROFILE else KIT_POLICY if kit else REFERENCE_POLICY if profile == REFERENCE_PROFILE else POLICY if scope is None else METRICAL_POLICY,'grid':GRID,'source_sha256':canonical_sha256(actual_source),'source_id':actual_source['score_id'],
        'ticks_per_quarter':PPQ,'tempo_us_per_quarter':1000000,'velocity':80,
        'dynamics_articulation_audio_status':'NOT_APPLIED_BY_TEMPO_ONLY_PREVIEW',
        'timing':projection,'holds':[dict(h,position=wire(h['position'])) for h in holds],
        'voices':voices,'notes':rows}
    if scope is not None:
        result['performance_scope'] = scope
    if choices is not None:
        result['ossia_selection'] = choices
    if source.get('ensemble_context') is not None:
        from score_data_generator.dataset.ensemble_context import validate_source
        validate_source(source)
        if profile not in (REFERENCE_PROFILE,VISIT_PROFILE,ENSEMBLE_PROFILE):
            raise ValueError('ENSEMBLE_PROGRAM_PREVIEW_SCOPE')
        changes=[]
        for voice in voices:
            player=next(p for p in source['ensemble_context']['selection']['players'] if p['part_id']==voice['part_id'])
            selections = [(c, None, None) for c in player['changes']]
            if profile == VISIT_PROFILE:
                selections = []
                for visit in scope['traversal']['visits']:
                    number = visit['measure_index']
                    active = max((c for c in player['changes']
                        if (c['measure_index'], Fraction(*c['onset'])) <= (number, Fraction(0))),
                        key=lambda c: (c['measure_index'], Fraction(*c['onset'])))
                    selections.append((active, visit, Fraction(0)))
                    selections.extend((c, visit, Fraction(*c['onset'])) for c in player['changes']
                        if c['measure_index'] == number and Fraction(*c['onset']) > 0)
            for change, visit, local in selections:
                instance=next(i for i in player['instruments'] if i['instance_id']==change['instance_id'])
                instrument=instance['instrument_id']
                if ensemble and voice['channel'] == 9 and instrument == voice['instrument_id']:
                    continue
                if instrument not in GM_PROGRAMS:raise ValueError('PERFORMANCE_PROGRAM_NOT_REGISTERED')
                whole=starts[change['measure_index']-1]+Fraction(*change['onset'])
                performed = _q(visit['offset']) + local if visit is not None else whole
                seconds=timed(performed,None,True)
                changes.append({'voice_id':voice['voice_id'],'part_id':voice['part_id'],'player_id':player['player_id'],
                    'instance_id':instance['instance_id'],'instrument_id':instrument,'program':GM_PROGRAMS[instrument],
                    'track':voice['track'],'channel':voice['channel'],'measure_index':change['measure_index'],
                    'onset_whole':wire(whole),'seconds':wire(seconds),'tick':_tick(seconds),
                    **({'visit_id':visit['visit_id'],'performed_onset_whole':wire(performed)} if visit else {})})
        result['program_timeline']={'policy_id':('source-player-visit-program-timeline-v1'
            if profile == VISIT_PROFILE else 'source-player-program-timeline-v1'),'changes':changes}
    return result


def _vlq(n):
    if type(n) is not int or not 0<=n<2**28:raise ValueError('MIDI_VLQ_BOUND')
    value=[n&127];n>>=7
    while n:value.append(128|(n&127));n>>=7
    return bytes(reversed(value))


def midi_bytes(timing):
    """SMF type 1, fixed 1 s per quarter; sorted note-off precedes note-on."""
    local=timing['policy_id']=='local-time-performance-v1'
    kit=timing['policy_id']==KIT_POLICY
    ppq=32767 if local else PPQ
    tempo=500000 if local else 1000000
    if timing['ticks_per_quarter']!=ppq or timing['tempo_us_per_quarter']!=tempo:raise ValueError('PERFORMANCE_WRITER_GRID')
    tracks=[b'\x00\xff\x51\x03'+tempo.to_bytes(3,'big')+b'\x00\xff\x2f\x00']
    for voice in timing['voices']:
        channel=voice['channel'];events=[]
        percussion = kit or timing['policy_id'] == ENSEMBLE_POLICY and channel == 9
        pitch_key = 'playback_midi_key' if percussion else 'sounding_midi'
        program_timeline=timing.get('program_timeline')
        if program_timeline is not None:
            expected_policy = ('source-player-visit-program-timeline-v1' if timing['policy_id']==VISIT_POLICY
                else 'source-player-program-timeline-v1')
            if kit or local or program_timeline.get('policy_id')!=expected_policy:
                raise ValueError('PERFORMANCE_PROGRAM_TIMELINE_POLICY')
            for n in timing['notes']:
                if n['track']==voice['track']:
                    events.extend([(n['note_off_tick'],0,n[pitch_key],bytes([0x80|channel,n[pitch_key],0])),
                        (n['note_on_tick'],2,n[pitch_key],bytes([0x90|channel,n[pitch_key],80]))])
            events.extend((p['tick'],1,p['program'],bytes([0xc0|channel,p['program']]))
                for p in program_timeline['changes'] if p['track']==voice['track'])
            body=bytearray();previous=0
            for tick,_,_,event in sorted(events):
                body+=_vlq(tick-previous)+event;previous=tick
            body+=b'\x00\xff\x2f\x00';tracks.append(bytes(body))
            continue
        for n in timing['notes']:
            if n['track']==voice['track']:
                events.extend([(n['note_off_tick'],0,n[pitch_key]), (n['note_on_tick'],1,n[pitch_key])])
        body=bytearray() if percussion else bytearray([0,0xc0|channel,voice['program']]);previous=0
        for tick,on,pitch in sorted(events):
            body+=_vlq(tick-previous)+bytes([(0x90 if on else 0x80)|channel,pitch,80 if on else 0]);previous=tick
        body+=b'\x00\xff\x2f\x00';tracks.append(bytes(body))
    result=b'MThd'+struct.pack('>IHHH',6,1,len(tracks),ppq)
    for body in tracks:result+=b'MTrk'+struct.pack('>I',len(body))+body
    if len(result)>4*1024*1024:raise ValueError('PERFORMANCE_MIDI_BYTE_CAP')
    return result


def preview(source, *, realization=None, profile=None, ossia_choices=None, performance_source=None):
    """Return metrical MIDI; graces require an explicit, inventoried preview profile."""
    timing = schedule(source, realization=realization, profile=profile, ossia_choices=ossia_choices,
        performance_source=performance_source)
    payload = midi_bytes(timing)
    import hashlib
    return payload,{**timing,'midi_sha256':hashlib.sha256(payload).hexdigest()}
