"""Bounded printed donor references over an unchanged, resting target part.

This owner has no composer, native, image, or performance dependency. Cue rows
are view annotations; they are never members of the performed event graph.
"""
from copy import deepcopy
from fractions import Fraction
import re

from score_data_generator.contracts import canonical_sha256

POLICY = 'part-cue-overlay-v1'
ROLE = 'printed_reference'
SCALE = 0.7
_STEPS = 'cdefgab'
_SEMITONES = (0, 2, 4, 5, 7, 9, 11)
_ACCIDENTALS = {-2: 'ff', -1: 'f', 0: 'n', 1: 's', 2: 'ss'}


def require(ok, code):
    if not ok:
        raise ValueError('PART_CUE_' + code)


def _mapping(value):
    return value.as_mapping() if hasattr(value, 'as_mapping') else value


def normalize(value):
    require(type(value) is dict and set(value) == {'policy_id', 'target_part_index', 'cue_scale', 'windows'}, 'SELECTION_FIELDS')
    require(value['policy_id'] == POLICY and type(value['cue_scale']) is float and value['cue_scale'] == SCALE, 'POLICY_OR_SCALE')
    require(type(value['target_part_index']) is int and 1 <= value['target_part_index'] <= 4, 'TARGET_INDEX')
    require(type(value['windows']) is list and 1 <= len(value['windows']) <= 2, 'WINDOW_COUNT')
    for row in value['windows']:
        require(type(row) is dict and set(row) == {'id', 'donor_part_index', 'donor_voice_index', 'start_measure', 'end_measure'}, 'WINDOW_FIELDS')
        require(type(row['id']) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,31}', row['id']), 'WINDOW_ID')
        require(all(type(row[k]) is int for k in ('donor_part_index', 'donor_voice_index', 'start_measure', 'end_measure'))
            and 1 <= row['donor_part_index'] <= 4 and row['donor_part_index'] != value['target_part_index']
            and 1 <= row['donor_voice_index'] <= 4 and 1 <= row['start_measure'] <= row['end_measure'] <= 16
            and row['end_measure'] - row['start_measure'] < 4, 'WINDOW_SCOPE')
    rows = sorted(deepcopy(value['windows']), key=lambda r: (r['start_measure'], r['end_measure'], r['id']))
    require(len({r['id'] for r in rows}) == len(rows)
        and all(a['end_measure'] < b['start_measure'] for a, b in zip(rows, rows[1:])), 'WINDOW_OVERLAP')
    return {**deepcopy(value), 'windows': rows}


def multi_page_context(source):
    """The explicit difficulty/form context supports document allocations."""
    from .difficulty import V2_POLICY
    source = _mapping(source)
    policy = (source.get('score_variation') or {}).get('policy', {})
    return policy.get('policy_id') == V2_POLICY and policy.get('form') is not None


def validate_music_selection(music, family):
    """Admit two sibling views without altering musical source selection."""
    views = music['views']
    selection = normalize(views['cue_overlay'])
    parts = music.get('instrumentation', {}).get('parts', [])
    require(family == 'ensemble_score_bounded' and 2 <= len(parts) <= 4
        and selection['target_part_index'] <= len(parts)
        and all(r['donor_part_index'] <= len(parts) for r in selection['windows']), 'REQUEST_TOPOLOGY')
    require(set(views) <= {'part_indices', 'page_count', 'compress_rests', 'written_policy', 'parent_count', 'page_layout', 'harmony_policy', 'cue_overlay', 'ossia_views'}
        and views['part_indices'] == [selection['target_part_index']] and views['page_count'] == 1
        and type(views['compress_rests']) is bool and views['written_policy'] == 'written'
        and views.get('harmony_policy', 'written') == 'written' and views['parent_count'] is None, 'REQUEST_VIEWS')
    require(all(type(n) is int and 8 <= n <= 16 for n in music['measure_counts'])
        and max(r['end_measure'] for r in selection['windows']) <= min(music['measure_counts'])
        and not music.get('continuity_spans') and not music.get('tie_at_page_boundary')
        and music.get('navigation', 'none') == 'none'
        and not any(k in music for k in ('tablature', 'rhythm_slash', 'measure_repeats', 'beat_repeats')), 'REQUEST_SCOPE')
    return selection


def _plan(value):
    value = _mapping(value)
    if type(value) is not dict:
        return None
    if value.get('policy_id') == POLICY and 'windows' in value:
        return value
    projection = value.get('view_projection')
    return projection.get('cue_overlay') if type(projection) is dict else None


def selected(source):
    return _plan(source) is not None


def blocked_measures(source_or_plan):
    plan = _plan(source_or_plan)
    return set() if plan is None else {n for w in plan['windows'] for n in range(w['start_measure'], w['end_measure'] + 1)}


def cue_rows(source):
    plan = _plan(source)
    return () if plan is None else tuple(e for w in plan['windows'] for e in w['events'])


def target_rest_ids(source):
    plan = _plan(source)
    return () if plan is None else tuple(i for w in plan['windows'] for i in w['target_rest_event_ids'])


def _fraction(value):
    if type(value) is dict and set(value) == {'numerator', 'denominator'}:
        value = [value['numerator'], value['denominator']]
    require(type(value) is list and len(value) == 2 and all(type(n) is int for n in value) and value[1] > 0, 'RATIONAL')
    result = Fraction(*value)
    require([result.numerator, result.denominator] == value, 'RATIONAL_CANONICAL')
    return result


def _pair(value):
    return [value.numerator, value.denominator]


def _position(event):
    return event['measure_index'], _fraction(event['onset']), event.get('event_id', event.get('cue_event_id'))


def _active(source, staff_id, measure, onset):
    rows = [s for s in source['state_timeline'] if s['staff_id'] == staff_id
        and (s['measure_index'], _fraction(s['onset'])) <= (measure, onset)]
    require(rows, 'ACTIVE_STATE')
    return max(rows, key=lambda s: (s['measure_index'], _fraction(s['onset'])))


def _pitch(value):
    require(type(value) is dict and set(value) == {'step', 'octave', 'alter'} and type(value['step']) is str and len(value['step']) == 1 and value['step'] in _STEPS
        and type(value['octave']) is int and type(value['alter']) is int and -2 <= value['alter'] <= 2, 'PITCH')
    midi = 12 * (value['octave'] + 1) + _SEMITONES[_STEPS.index(value['step'])] + value['alter']
    require(0 <= midi <= 127, 'PITCH_RANGE')
    return midi, 7 * value['octave'] + _STEPS.index(value['step'])


def _spell(midi, diatonic):
    octave, step = divmod(diatonic, 7)
    result = {'step': _STEPS[step], 'octave': octave, 'alter': midi - 12 * (octave + 1) - _SEMITONES[step]}
    _pitch(result)
    return result


def _signature(step, fifths):
    return (1 if fifths > 0 else -1) if step in ('fcgdaeb' if fifths > 0 else 'beadgcf')[:abs(fifths)] else 0


def _coverage(rows, measures, *, rests=False):
    for measure in measures:
        local = sorted((e for e in rows if e['measure_index'] == measure['number']), key=_position)
        cursor = Fraction(0)
        require(local, 'EMPTY_MEASURE')
        for event in local:
            onset, duration = _fraction(event['onset']), _fraction(event['duration'])
            require(onset == cursor and duration > 0, 'MONOPHONIC_COVERAGE')
            if rests:
                require(event['kind'] in {'rest', 'mrest'} and not event['notes'], 'TARGET_MUST_REMAIN_REST')
            cursor += duration
        require(cursor == _fraction(measure['duration']), 'COMPLETE_MEASURE_COVERAGE')


def _source_scope(source):
    require(type(source) is dict and source.get('family') == 'ensemble_score_bounded'
        and source.get('temporal_domain') is None and source.get('view_projection') is None
        and 2 <= len(source['parts']) <= 4 and 8 <= len(source['measures']) <= 16, 'SOURCE_SCOPE')
    require([m['number'] for m in source['measures']] == list(range(1, len(source['measures']) + 1))
        and all(m['kind'] == 'complete' for m in source['measures']) and not source.get('grace_groups'), 'GLOBAL_COMPLETE_NO_GRACE')
    require(not source.get('rhythm_slash') and not source.get('measure_repeats') and not source.get('beat_repeats')
        and not any(source.get('navigation', {}).get(k) for k in ('repeats', 'endings', 'marks')), 'SOURCE_RHYTHM_OR_NAVIGATION')
    # One shared bar duration rules out local/part clocks without reading a
    # producer's claimed grammar policy.
    for measure in source['measures']:
        for staff in source['staves']:
            state = _active(source, staff['staff_id'], measure['number'], Fraction(0))
            require(Fraction(state['meter_count'], state['meter_unit']) == _fraction(measure['duration']), 'GLOBAL_METER')


def resolve(full_source, selection, view_id):
    """Bind ordinary donor events as immutable reference rows, without RNG."""
    source = _mapping(full_source)
    selection = normalize(selection)
    _source_scope(source)
    require(view_id == f"part_{selection['target_part_index']:03d}_cue", 'VIEW_ID')
    parts = source['parts']
    require(selection['target_part_index'] <= len(parts), 'TARGET_INDEX')
    target = parts[selection['target_part_index'] - 1]
    staves = [s for s in source['staves'] if s['part_id'] == target['part_id']]
    voices = [v for v in source['voices'] if v['part_id'] == target['part_id']]
    require(len(staves) == len(voices) == 1 and staves[0].get('sound_kind', 'pitched') == 'pitched'
        and staves[0]['line_count'] == 5, 'TARGET_SINGLE_PITCHED_STAFF_VOICE')
    staff, voice = staves[0], voices[0]
    windows = []
    for declared in selection['windows']:
        require(declared['donor_part_index'] <= len(parts) and declared['end_measure'] <= len(source['measures']), 'DONOR_OR_MEASURE_INDEX')
        donor = parts[declared['donor_part_index'] - 1]
        donors = sorted((v for v in source['voices'] if v['part_id'] == donor['part_id']), key=lambda v: (v['number'], v['voice_id']))
        require(declared['donor_voice_index'] <= len(donors), 'DONOR_VOICE_INDEX')
        donor_voice = donors[declared['donor_voice_index'] - 1]
        donor_staff = donor_voice['semantic_staff_id']
        first, last = declared['start_measure'], declared['end_measure']
        measures = source['measures'][first - 1:last]
        target_events = sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id'] and first <= e['measure_index'] <= last), key=_position)
        _coverage(target_events, measures, rests=True)
        donor_events = sorted((e for e in source['events'] if e['voice_id'] == donor_voice['voice_id'] and first <= e['measure_index'] <= last), key=_position)
        _coverage(donor_events, measures)
        ids = {e['event_id'] for e in donor_events}
        events_by_id = {e['event_id']: e for e in source['events']}
        relations = []
        for relation in source['relations']:
            members = set(relation['event_ids'])
            if relation['kind'] == 'ottava' and relation['staff_id'] in {donor_staff, staff['staff_id']}:
                positions = [events_by_id[i]['measure_index'] for i in relation['event_ids']]
                require(not positions or max(positions) < first or min(positions) > last, 'OTTAVA_UNSUPPORTED')
            if not members & ids:
                continue
            require(relation['kind'] != 'tuplet', 'TUPLET_UNSUPPORTED')
            if relation['kind'] in {'tie', 'beam'}:
                require(members <= ids, 'BOUNDARY_RELATION')
                relations.append(relation)
        cue_id = 'cue_' + source['score_id'] + '_' + declared['id']
        event_ids = {e['event_id']: f'{cue_id}_event_{i:03d}' for i, e in enumerate(donor_events, 1)}
        note_ids = {n['note_id']: event_ids[e['event_id']] for e in donor_events for n in e['notes']}
        relation_ids = {r['relation_id']: f'{cue_id}_relation_{i:03d}' for i, r in enumerate(relations, 1)}
        tied = {r['note_ids'][-1] for r in relations if r['kind'] == 'tie'}
        cache, events = {}, []
        for event in donor_events:
            require(event['kind'] in {'note', 'rest', 'mrest'} and len(event['notes']) == (1 if event['kind'] == 'note' else 0)
                and event.get('sound_kind', 'pitched') == 'pitched' and event['display_staff_id'] == donor_staff
                and event['semantic_staff_id'] == donor_staff and event.get('tuplet_group_id') is None, 'DONOR_ORDINARY_MONOPHONIC')
            duration = event['notated_duration']
            require(set(duration) == {'base', 'dots', 'tuplet_ratio'} and duration['tuplet_ratio'] is None
                and type(duration['base']) is int and duration['base'] in {1, 2, 4, 8, 16, 32, 64}
                and type(duration['dots']) is int and 0 <= duration['dots'] <= 3, 'NOTATED_DURATION')
            if event['kind'] != 'mrest':
                require(sum((Fraction(1, duration['base'] * 2**d) for d in range(duration['dots'] + 1)), Fraction(0)) == _fraction(event['duration']), 'DURATION_BINDING')
            onset = _fraction(event['onset'])
            ds = _active(source, donor_staff, event['measure_index'], onset)
            ts = _active(source, staff['staff_id'], event['measure_index'], onset)
            notes = []
            for note in event['notes']:
                midi, diatonic = _pitch(note['written_pitch'])
                sounding = midi + ds['transposition_semitones']
                require(type(note['sounding_midi']) is int and sounding == note['sounding_midi'], 'DONOR_SOUNDING_BINDING')
                concert = _spell(sounding, diatonic + ds['transposition_diatonic'])
                written = _spell(sounding - ts['transposition_semitones'], _pitch(concert)[1] - ts['transposition_diatonic'])
                key = event['measure_index'], ts['key_fifths'], written['step'], written['octave']
                prior = cache.get(key, _signature(written['step'], ts['key_fifths']))
                continuation = note['note_id'] in tied
                visible = _ACCIDENTALS[written['alter']] if not continuation and prior != written['alter'] else None
                if not continuation:
                    cache[key] = written['alter']
                notes.append({'cue_note_id': event_ids[event['event_id']], 'donor_note_id': note['note_id'],
                    'donor_written_pitch': deepcopy(note['written_pitch']), 'sounding_pitch': concert,
                    'sounding_midi': sounding, 'written_pitch': written, 'visible_accidental': visible})
            require(event.get('beam_group_id') is None or event['beam_group_id'] in relation_ids, 'BEAM_OWNER')
            events.append({'cue_event_id': event_ids[event['event_id']], 'donor_event_id': event['event_id'],
                'measure_id': source['measures'][event['measure_index'] - 1]['measure_id'], 'measure_index': event['measure_index'],
                'onset': _pair(onset), 'duration': _pair(_fraction(event['duration'])), 'notated_duration': deepcopy(duration),
                'kind': event['kind'], 'donor_state_id': ds['state_id'], 'target_state_id': ts['state_id'],
                'donor_transposition_semitones': ds['transposition_semitones'], 'donor_transposition_diatonic': ds['transposition_diatonic'],
                'target_transposition_semitones': ts['transposition_semitones'], 'target_transposition_diatonic': ts['transposition_diatonic'],
                'cue_beam_id': relation_ids.get(event.get('beam_group_id')), 'notes': notes})
        copied_relations = [{'cue_relation_id': relation_ids[r['relation_id']], 'donor_relation_id': r['relation_id'], 'kind': r['kind'],
            'event_ids': [event_ids[i] for i in r['event_ids']], 'note_ids': [note_ids[i] for i in r['note_ids']],
            'beam_levels': deepcopy(r['beam_levels']), 'breaks': [{'after_event_id': event_ids[b['after_event_id']],
                'remaining_levels': b['remaining_levels']} for b in r['breaks']]} for r in relations]
        require(type(donor['abbreviation']) is str and donor['abbreviation'].strip(), 'DONOR_LABEL')
        windows.append({'id': declared['id'], 'cue_id': cue_id, 'donor_part_id': donor['part_id'], 'donor_staff_id': donor_staff,
            'donor_voice_id': donor_voice['voice_id'], 'label': donor['abbreviation'], 'start_measure': first, 'end_measure': last,
            'target_rest_event_ids': [e['event_id'] for e in target_events], 'events': events, 'relations': copied_relations})
    return {'policy_id': POLICY, 'role': ROLE, 'cue_scale': SCALE, 'source_score_id': source['score_id'],
        'source_semantic_sha256': canonical_sha256(source), 'view_id': view_id, 'selection': selection,
        'target_part_id': target['part_id'], 'target_staff_id': staff['staff_id'], 'target_voice_id': voice['voice_id'],
        'cue_layer_number': max(v['number'] for v in voices) + 1, 'windows': windows}


def _shape(plan):
    """Close the reference wire without loading the typed producer graph."""
    def keys(row, fields):
        require(type(row) is dict and set(row) == set(fields.split()), 'REFERENCE_FIELDS')
    def strings(row, fields):
        require(all(type(row[k]) is str and bool(row[k]) for k in fields.split()), 'REFERENCE_ID')
    def integers(row, fields):
        require(all(type(row[k]) is int for k in fields.split()), 'REFERENCE_INTEGER')
    def ids(value):
        require(type(value) is list and all(type(i) is str and bool(i) for i in value), 'REFERENCE_IDS')
    keys(plan, 'policy_id role cue_scale source_score_id source_semantic_sha256 view_id selection target_part_id target_staff_id target_voice_id cue_layer_number windows')
    strings(plan, 'policy_id role source_score_id source_semantic_sha256 view_id target_part_id target_staff_id target_voice_id')
    require(type(plan['cue_scale']) is float and plan['cue_scale'] == SCALE
        and re.fullmatch('[0-9a-f]{64}', plan['source_semantic_sha256'])
        and type(plan['cue_layer_number']) is int and type(plan['windows']) is list, 'REFERENCE_HEADER')
    for window in plan['windows']:
        keys(window, 'id cue_id donor_part_id donor_staff_id donor_voice_id label start_measure end_measure target_rest_event_ids events relations')
        strings(window, 'id cue_id donor_part_id donor_staff_id donor_voice_id label')
        integers(window, 'start_measure end_measure')
        ids(window['target_rest_event_ids'])
        require(type(window['events']) is list and type(window['relations']) is list, 'REFERENCE_ROWS')
        for event in window['events']:
            keys(event, 'cue_event_id donor_event_id measure_id measure_index onset duration notated_duration kind donor_state_id target_state_id donor_transposition_semitones donor_transposition_diatonic target_transposition_semitones target_transposition_diatonic cue_beam_id notes')
            strings(event, 'cue_event_id donor_event_id measure_id kind donor_state_id target_state_id')
            integers(event, 'measure_index donor_transposition_semitones donor_transposition_diatonic target_transposition_semitones target_transposition_diatonic')
            _fraction(event['onset']); _fraction(event['duration'])
            duration = event['notated_duration']
            keys(duration, 'base dots tuplet_ratio'); integers(duration, 'base dots')
            require(duration['tuplet_ratio'] is None and type(event['notes']) is list
                and (event['cue_beam_id'] is None or type(event['cue_beam_id']) is str), 'REFERENCE_EVENT_TYPES')
            for note in event['notes']:
                keys(note, 'cue_note_id donor_note_id donor_written_pitch sounding_pitch sounding_midi written_pitch visible_accidental')
                strings(note, 'cue_note_id donor_note_id'); integers(note, 'sounding_midi')
                for name in ('donor_written_pitch', 'sounding_pitch', 'written_pitch'):
                    _pitch(note[name])
                require(note['visible_accidental'] in (None, 'n', 's', 'f', 'ss', 'ff'), 'REFERENCE_ACCIDENTAL')
        for relation in window['relations']:
            keys(relation, 'cue_relation_id donor_relation_id kind event_ids note_ids beam_levels breaks')
            strings(relation, 'cue_relation_id donor_relation_id kind')
            ids(relation['event_ids']); ids(relation['note_ids'])
            require(type(relation['beam_levels']) is list and all(type(n) is int for n in relation['beam_levels'])
                and type(relation['breaks']) is list, 'REFERENCE_BEAM_TYPES')
            for split in relation['breaks']:
                keys(split, 'after_event_id remaining_levels'); strings(split, 'after_event_id'); integers(split, 'remaining_levels')


def validate_view(projected_source, full_source=None):
    """Check target invariants locally and replay donor authority when present."""
    source = _mapping(projected_source)
    plan = _plan(source)
    require(plan is not None, 'OVERLAY_REQUIRED')
    _shape(plan)
    selection = normalize(plan['selection'])
    projection = source['view_projection']
    require(plan['policy_id'] == POLICY and plan['role'] == ROLE and plan['cue_scale'] == SCALE
        and selection == plan['selection'] and projection['view_id'] == plan['view_id'] == f"part_{selection['target_part_index']:03d}_cue"
        and plan['source_score_id'] == projection['source_score_id'] == source['score_id']
        and plan['source_semantic_sha256'] == projection['source_semantic_sha256']
        and selection['target_part_index'] <= len(projection['source_part_ids'])
        and projection['source_part_ids'][selection['target_part_index'] - 1] == plan['target_part_id'], 'VIEW_BINDING')
    require(len(source['parts']) == len(source['staves']) == len(source['voices']) == 1
        and plan['target_part_id'] == source['parts'][0]['part_id']
        and plan['target_staff_id'] == source['staves'][0]['staff_id']
        and plan['target_voice_id'] == source['voices'][0]['voice_id']
        and plan['cue_layer_number'] == max(v['number'] for v in source['voices']) + 1
        and not source.get('grace_groups'), 'TARGET_BINDING')
    require(len(plan['windows']) == len(selection['windows']), 'WINDOW_MEMBERSHIP')
    all_ids = {e['event_id'] for e in source['events']} | {n['note_id'] for e in source['events'] for n in e['notes']}
    for window, declared in zip(plan['windows'], selection['windows'], strict=True):
        first, last = declared['start_measure'], declared['end_measure']
        cue_id = 'cue_' + source['score_id'] + '_' + declared['id']
        require(window['id'] == declared['id'] and window['cue_id'] == cue_id
            and window['start_measure'] == first and window['end_measure'] == last and last <= len(source['measures'])
            and declared['donor_part_index'] <= len(projection['source_part_ids'])
            and window['donor_part_id'] == projection['source_part_ids'][declared['donor_part_index'] - 1]
            and window['donor_part_id'] != plan['target_part_id'] and bool(window['label'].strip()), 'WINDOW_BINDING')
        target = sorted((e for e in source['events'] if first <= e['measure_index'] <= last), key=_position)
        measures = source['measures'][first - 1:last]
        _coverage(target, measures, rests=True)
        require(window['target_rest_event_ids'] == [e['event_id'] for e in target], 'TARGET_REST_REFERENCES')
        events = window['events']
        require(events == sorted(events, key=_position) and len({e['donor_event_id'] for e in events}) == len(events), 'DONOR_EVENT_ORDER')
        _coverage(events, measures)
        ids = {e['cue_event_id'] for e in events}
        require(len(ids) == len(events) and not ids & all_ids, 'CUE_ID_ALIAS')
        all_ids.update(ids)
        ties = {r['note_ids'][-1] for r in window['relations'] if r['kind'] == 'tie' and r['note_ids']}
        cache = {}
        for ordinal, event in enumerate(events, 1):
            require(event['cue_event_id'] == f'{cue_id}_event_{ordinal:03d}'
                and event['measure_id'] == source['measures'][event['measure_index'] - 1]['measure_id']
                and event['kind'] in {'note', 'rest', 'mrest'} and len(event['notes']) == (event['kind'] == 'note'), 'CUE_EVENT_BINDING')
            duration = event['notated_duration']
            require(duration['tuplet_ratio'] is None and duration['base'] in {1, 2, 4, 8, 16, 32, 64}
                and 0 <= duration['dots'] <= 3 and (event['kind'] == 'mrest' or
                sum((Fraction(1, duration['base'] * 2**d) for d in range(duration['dots'] + 1)), Fraction(0)) == _fraction(event['duration'])), 'DURATION_BINDING')
            state = _active(source, plan['target_staff_id'], event['measure_index'], _fraction(event['onset']))
            require(event['target_state_id'] == state['state_id'] and all(event['target_' + key] == state[key]
                for key in ('transposition_semitones', 'transposition_diatonic')), 'TARGET_STATE_BINDING')
            for note in event['notes']:
                midi, diatonic = _pitch(note['donor_written_pitch'])
                concert = _spell(midi + event['donor_transposition_semitones'], diatonic + event['donor_transposition_diatonic'])
                sounding, concert_diatonic = _pitch(concert)
                written = _spell(sounding - state['transposition_semitones'], concert_diatonic - state['transposition_diatonic'])
                require(note['cue_note_id'] == event['cue_event_id'] and note['sounding_midi'] == sounding
                    and note['sounding_pitch'] == concert and note['written_pitch'] == written, 'WRITTEN_SOUNDING_BINDING')
                key = event['measure_index'], state['key_fifths'], written['step'], written['octave']
                prior = cache.get(key, _signature(written['step'], state['key_fifths']))
                tied = note['cue_note_id'] in ties
                require(note['visible_accidental'] == (_ACCIDENTALS[written['alter']] if not tied and prior != written['alter'] else None), 'ACCIDENTAL_BINDING')
                if not tied:
                    cache[key] = written['alter']
        by_id = {e['cue_event_id']: e for e in events}
        for ordinal, relation in enumerate(window['relations'], 1):
            require(relation['cue_relation_id'] == f'{cue_id}_relation_{ordinal:03d}' and relation['kind'] in {'beam', 'tie'}
                and relation['event_ids'] and set(relation['event_ids']) <= ids and set(relation['note_ids']) <= ids, 'RELATION_BINDING')
            if relation['kind'] == 'tie':
                require(len(relation['event_ids']) == len(relation['note_ids']) == 2
                    and relation['event_ids'] == relation['note_ids'] and not relation['beam_levels'] and not relation['breaks'], 'TIE_BINDING')
                a, b = (by_id[i] for i in relation['event_ids'])
                require(a['notes'] and b['notes'] and a['notes'][0]['sounding_midi'] == b['notes'][0]['sounding_midi']
                    and a['notes'][0]['written_pitch'] == b['notes'][0]['written_pitch']
                    and (a['measure_index'] == b['measure_index'] and _fraction(a['onset']) + _fraction(a['duration']) == _fraction(b['onset'])
                        or b['measure_index'] == a['measure_index'] + 1 and _fraction(b['onset']) == 0
                        and _fraction(a['onset']) + _fraction(a['duration']) == _fraction(source['measures'][a['measure_index'] - 1]['duration'])), 'TIE_TIME_OR_PITCH')
            else:
                require(len(relation['event_ids']) >= 2 and len(relation['beam_levels']) == len(relation['event_ids'])
                    and not relation['note_ids']
                    and all(by_id[i]['cue_beam_id'] == relation['cue_relation_id'] for i in relation['event_ids'])
                    and relation['beam_levels'] == [max(0, by_id[i]['notated_duration']['base'].bit_length() - 3) for i in relation['event_ids']]
                    and all(by_id[i]['notes'] for i in relation['event_ids'])
                    and all(b['after_event_id'] in relation['event_ids'][:-1] and b['remaining_levels'] >= 1 for b in relation['breaks']), 'BEAM_BINDING')
        beam_ids = {r['cue_relation_id'] for r in window['relations'] if r['kind'] == 'beam'}
        require(all(e['cue_beam_id'] is None or e['cue_beam_id'] in beam_ids for e in events), 'BEAM_OWNER')
    if full_source is not None:
        require(resolve(full_source, selection, plan['view_id']) == plan, 'DONOR_SOURCE_BINDING')
    return plan
