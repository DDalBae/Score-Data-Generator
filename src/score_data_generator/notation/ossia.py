"""Bounded musical alternatives over exact intervals of one unchanged body.

Alternatives are source music, not cues and not additional performing parts.
This module is portable: it has no composer, native, image or filesystem owner.
"""
from copy import deepcopy
from dataclasses import asdict, dataclass
from fractions import Fraction
import re

from score_data_generator.contracts import canonical_sha256

POLICY = 'ossia-alternatives-v1'
DISPLAY = 'partial-ossia-staves-v1'
SCALE = 0.7
STAGE = {'stage_id': 'ossia', 'algorithm': POLICY, 'owner': 'notation.ossia',
    'requires': ['events'], 'produces': ['alternative_events', 'replacement_windows']}


@dataclass(frozen=True, slots=True)
class OssiaDisplayChoice:
    window_id: str
    alternative_id: str


@dataclass(frozen=True, slots=True)
class OssiaDisplay:
    policy_id: str
    placement: str
    choices: tuple[OssiaDisplayChoice, ...]

    def as_mapping(self):
        return display_policy({'policy_id': self.policy_id, 'placement': self.placement,
            'choices': [asdict(c) for c in self.choices]})

    @classmethod
    def from_mapping(cls, value):
        row = display_policy(value)
        return cls(row['policy_id'], row['placement'], tuple(OssiaDisplayChoice(**c) for c in row['choices']))

    def validate(self):
        self.as_mapping()


def require(ok, code):
    if not ok:
        raise ValueError('OSSIA_' + code)


def fraction(value):
    if type(value) is dict and set(value) == {'numerator', 'denominator'}:
        value = [value['numerator'], value['denominator']]
    require(type(value) is list and len(value) == 2 and all(type(n) is int for n in value)
        and 0 < value[1] <= 1048576, 'RATIONAL')
    q = Fraction(*value)
    require([q.numerator, q.denominator] == value, 'RATIONAL_CANONICAL')
    return q


def pair(q):
    return [q.numerator, q.denominator]


def rational(q):
    return {'numerator': q.numerator, 'denominator': q.denominator}


def identifier(value):
    require(type(value) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', value), 'ID')
    return value


def anchor(value):
    require(type(value) is dict and set(value) == {'measure', 'onset'}
        and type(value['measure']) is int and 1 <= value['measure'] <= 129
        and type(value['onset']) is list
        and fraction(value['onset']) >= 0, 'ANCHOR')
    return deepcopy(value)


def normalize(value):
    require(type(value) is dict and set(value) == {'policy_id', 'windows'}
        and value['policy_id'] == POLICY and type(value['windows']) is list
        and 1 <= len(value['windows']) <= 8, 'SELECTION')
    result = deepcopy(value)
    ids = []
    for window in result['windows']:
        require(type(window) is dict and set(window) == {'id', 'host_part_index', 'voice_ids',
            'start', 'end', 'alternatives', 'endpoint_mappings'}, 'WINDOW_FIELDS')
        ids.append(identifier(window['id']))
        require(type(window['host_part_index']) is int and 1 <= window['host_part_index'] <= 8
            and type(window['voice_ids']) is list and 1 <= len(window['voice_ids']) <= 4
            and len(set(window['voice_ids'])) == len(window['voice_ids']), 'HOST')
        for voice in window['voice_ids']:
            identifier(voice)
        anchor(window['start']); anchor(window['end'])
        require((window['start']['measure'], fraction(window['start']['onset']))
            < (window['end']['measure'], fraction(window['end']['onset'])), 'EMPTY_WINDOW')
        require(type(window['alternatives']) is list and 1 <= len(window['alternatives']) <= 2,
            'ALTERNATIVE_COUNT')
        alternatives = []
        for alt in window['alternatives']:
            require(type(alt) is dict and set(alt) == {'id', 'label', 'events', 'relations'}, 'ALTERNATIVE_FIELDS')
            alternatives.append(identifier(alt['id']))
            require(type(alt['label']) is str and 1 <= len(alt['label']) <= 64
                and all(ord(c) >= 32 for c in alt['label']), 'LABEL')
            require(type(alt['events']) is list and 1 <= len(alt['events']) <= 256
                and type(alt['relations']) is list and len(alt['relations']) <= 256, 'ALTERNATIVE_SIZE')
            event_ids = []
            for event in alt['events']:
                require(type(event) is dict and set(event) == {'id', 'voice_id', 'measure', 'onset',
                    'base', 'dots', 'pitches'}, 'EVENT_FIELDS')
                event_ids.append(identifier(event['id']))
                require(event['voice_id'] in window['voice_ids'] and type(event['base']) is int
                    and event['base'] in {1, 2, 4, 8, 16, 32, 64} and type(event['dots']) is int
                    and 0 <= event['dots'] <= 3, 'EVENT_DURATION_OR_VOICE')
                anchor({'measure': event['measure'], 'onset': event['onset']})
                require(type(event['pitches']) is list and len(event['pitches']) <= 4, 'NOTE_COUNT')
                for pitch in event['pitches']:
                    require(type(pitch) is dict and set(pitch) == {'step', 'octave', 'alter'}
                        and pitch['step'] in tuple('cdefgab') and type(pitch['octave']) is int
                        and 0 <= pitch['octave'] <= 9 and type(pitch['alter']) is int
                        and -2 <= pitch['alter'] <= 2, 'WRITTEN_PITCH')
            require(len(set(event_ids)) == len(event_ids), 'EVENT_ID_DUPLICATE')
            relation_ids = []
            for relation in alt['relations']:
                require(type(relation) is dict and set(relation) == {'id', 'kind', 'event_ids', 'value'}, 'RELATION_FIELDS')
                relation_ids.append(identifier(relation['id']))
                require(relation['kind'] in {'beam', 'tie', 'slur'} and type(relation['event_ids']) is list
                    and 2 <= len(relation['event_ids']) <= 256 and len(set(relation['event_ids'])) == len(relation['event_ids'])
                    and set(relation['event_ids']) <= set(event_ids)
                    and relation['value'] in (None, 'above', 'below'), 'RELATION')
            require(len(set(relation_ids)) == len(relation_ids), 'RELATION_ID_DUPLICATE')
        require(len(set(alternatives)) == len(alternatives), 'ALTERNATIVE_ID_DUPLICATE')
        require(type(window['endpoint_mappings']) is list and len(window['endpoint_mappings']) <= 32, 'ENDPOINT_MAP')
        for mapping in window['endpoint_mappings']:
            require(type(mapping) is dict and set(mapping) == {'alternative_id', 'body_note_id', 'alternative_event_id', 'note_index'}
                and mapping['alternative_id'] in alternatives and type(mapping['note_index']) is int
                and 0 <= mapping['note_index'] < 4, 'ENDPOINT_MAP_FIELDS')
            identifier(mapping['alternative_event_id'])
            require(type(mapping['body_note_id']) is str and bool(mapping['body_note_id']), 'BODY_ENDPOINT_ID')
    require(len(set(ids)) == len(ids), 'WINDOW_ID_DUPLICATE')
    return result


def display_policy(value, selection=None):
    require(type(value) is dict and set(value) == {'policy_id', 'placement', 'choices'}
        and value['policy_id'] == DISPLAY and value['placement'] in {'above', 'below', 'hidden'}
        and type(value['choices']) is list and 1 <= len(value['choices']) <= 8, 'DISPLAY')
    for row in value['choices']:
        require(type(row) is dict and set(row) == {'window_id', 'alternative_id'}, 'DISPLAY_CHOICE')
        identifier(row['window_id']); identifier(row['alternative_id'])
    require(len({r['window_id'] for r in value['choices']}) == len(value['choices']), 'DISPLAY_DUPLICATE')
    if selection is not None:
        windows = {w['id']: {a['id'] for a in w['alternatives']} for w in normalize(selection)['windows']}
        require({r['window_id'] for r in value['choices']} == set(windows)
            and all(r['alternative_id'] in windows[r['window_id']] for r in value['choices']), 'DISPLAY_SELECTION')
    return deepcopy(value)


def default_display(selection):
    return {'policy_id': DISPLAY, 'placement': 'above', 'choices': [
        {'window_id': w['id'], 'alternative_id': w['alternatives'][0]['id']}
        for w in normalize(selection)['windows']]}


def offsets(source):
    starts = [Fraction(0)]
    for m in source['measures']:
        starts.append(starts[-1] + fraction(m['duration']))
    return starts


def absolute(source, position):
    anchor(position)
    m, q = position['measure'], fraction(position['onset'])
    starts = offsets(source)
    require(m <= len(starts) and (q == 0 if m == len(starts) else q < starts[m] - starts[m-1]), 'ANCHOR_RANGE')
    return starts[m-1] + q


def active(source, staff_id, measure, onset):
    rows = [s for s in source['state_timeline'] if s['staff_id'] == staff_id
        and (s['measure_index'], fraction(s['onset'])) <= (measure, onset)]
    require(bool(rows), 'ACTIVE_STATE')
    return max(rows, key=lambda s: (s['measure_index'], fraction(s['onset'])))


def written_midi(pitch):
    return 12 * (pitch['octave'] + 1) + dict(zip('cdefgab', (0, 2, 4, 5, 7, 9, 11)))[pitch['step']] + pitch['alter']


def bind(source, selection, display=None):
    """Resolve explicit alternative events once; never alter a body event."""
    selection = normalize(selection)
    display = display_policy(display or default_display(selection), selection)
    require(not source.get('ossia_plan') and not source.get('view_projection')
        and not source.get('local_time') and not source.get('temporal_domain'), 'SOURCE_CONTEXT')
    voices = {v['voice_id']: v for v in source['voices']}
    parts = {p['part_id']: p for p in source['parts']}
    # Hands/fingers and display are reversible annotations of this same body.
    # Alternative IDs retain the original music namespace through those layers.
    namespace = source.get('piano_hand_plan', {}).get('origin_score_id',
        source.get('piano_display_plan', {}).get('origin_score_id', source['score_id']))
    starts = offsets(source)
    windows, intervals = [], []
    for selected in selection['windows']:
        require(selected['host_part_index'] <= len(source['parts']), 'HOST_PART')
        host = source['parts'][selected['host_part_index']-1]
        require(all(v in voices and voices[v]['part_id'] == host['part_id'] for v in selected['voice_ids']), 'HOST_VOICES')
        staff_ids = list(dict.fromkeys(voices[v]['semantic_staff_id'] for v in selected['voice_ids']))
        require(1 <= len(staff_ids) <= 2 and (len(staff_ids) == 1 or host['instrument_id'] == 'piano'), 'HOST_STAVES')
        start, end = absolute(source, selected['start']), absolute(source, selected['end'])
        axes=('clef_shape','clef_line','key_fifths','transposition_semitones','transposition_diatonic')
        for staff_id in staff_ids:
            initial=active(source,staff_id,selected['start']['measure'],fraction(selected['start']['onset']))
            require(all(tuple(row.get(k) for k in axes)==tuple(initial.get(k) for k in axes)
                for row in source['state_timeline'] if row['staff_id']==staff_id
                and start < starts[row['measure_index']-1]+fraction(row['onset']) < end),
                'WINDOW_NOTATION_STATE_CHANGE_UNSUPPORTED')
        require(not any(start < b and a < end for a, b in intervals), 'WINDOW_OVERLAP')
        intervals.append((start, end))
        body = [e for e in source['events'] if e['voice_id'] in selected['voice_ids']
            and starts[e['measure_index']-1] + fraction(e['onset']) < end
            and starts[e['measure_index']-1] + fraction(e['onset']) + fraction(e['duration']) > start]
        for voice in selected['voice_ids']:
            cursor = start
            for event in sorted((e for e in body if e['voice_id'] == voice), key=lambda e: (e['measure_index'], fraction(e['onset']))):
                t = starts[event['measure_index']-1] + fraction(event['onset'])
                require(t == cursor and t + fraction(event['duration']) <= end, 'BODY_INTERVAL_BOUNDARY')
                cursor += fraction(event['duration'])
            require(cursor == end, 'BODY_INTERVAL_COVERAGE')
        body_ids = {e['event_id'] for e in body}
        crossing = [r for r in (*source['relations'], *source.get('notation_controls', []))
            if set(r['event_ids']) & body_ids and not set(r['event_ids']) <= body_ids]
        require(all(r['kind'] == 'tie' for r in crossing), 'AMBIGUOUS_CROSSING_RELATION')
        alternatives = []
        for alt in selected['alternatives']:
            prefix = 'ossia_' + namespace.replace('composition-', '') + '_' + selected['id'] + '_' + alt['id']
            events = []
            for declaration in alt['events']:
                voice = voices[declaration['voice_id']]
                staff_id = voice['semantic_staff_id']
                onset = fraction(declaration['onset'])
                duration = Fraction(1, declaration['base']) * sum((Fraction(1, 2**n) for n in range(declaration['dots']+1)), Fraction(0))
                measure = declaration['measure']
                require(measure <= len(source['measures']) and onset + duration <= fraction(source['measures'][measure-1]['duration']), 'ALTERNATIVE_MEASURE_COVERAGE')
                state = active(source, staff_id, measure, onset)
                identity = prefix + '_' + declaration['id']
                notes = []
                for i, pitch in enumerate(declaration['pitches']):
                    sounding = written_midi(pitch) + state['transposition_semitones']
                    bounds = host.get('declared_range')
                    require(bounds is not None and bounds['written_min'] <= written_midi(pitch) <= bounds['written_max']
                        and bounds['sounding_min'] <= sounding <= bounds['sounding_max'], 'DECLARED_INSTRUMENT_RANGE')
                    require(host['instrument_id'] == 'piano' or len(declaration['pitches']) <= 1, 'MONOPHONIC_INSTRUMENT')
                    notes.append({'note_id': identity if len(declaration['pitches']) == 1 else identity + f'_n{i+1}',
                        'written_pitch': deepcopy(pitch), 'sounding_midi': sounding, 'accidental_display': 'auto'})
                require(len({n['sounding_midi'] for n in notes}) == len(notes), 'CHORD_DUPLICATE')
                events.append({'event_id': identity, 'source_event_id': identity, 'measure_index': measure,
                    'onset': rational(onset), 'duration': rational(duration), 'notated_duration': {'base': declaration['base'],
                    'dots': declaration['dots'], 'tuplet_ratio': None}, 'kind': 'chord' if len(notes) > 1 else 'note' if notes else 'rest',
                    'notes': notes, 'semantic_staff_id': staff_id, 'display_staff_id': staff_id, 'voice_id': declaration['voice_id'],
                    'beam_group_id': None, 'tuplet_group_id': None, 'articulations': [], 'sound_kind': 'pitched'})
            by_decl = dict(zip((e['id'] for e in alt['events']), events))
            for voice in selected['voice_ids']:
                cursor = start
                for event in sorted((e for e in events if e['voice_id'] == voice), key=lambda e: (e['measure_index'], fraction(e['onset']))):
                    t = starts[event['measure_index']-1] + fraction(event['onset'])
                    require(t == cursor and t + fraction(event['duration']) <= end, 'ALTERNATIVE_INTERVAL_COVERAGE')
                    cursor += fraction(event['duration'])
                require(cursor == end, 'ALTERNATIVE_INTERVAL_COVERAGE')
            relations = []
            for r in alt['relations']:
                members = [by_decl[i] for i in r['event_ids']]
                require(len({e['voice_id'] for e in members}) == len({e['display_staff_id'] for e in members}) == 1,
                    'RELATION_OWNER')
                require(all(e['notes'] for e in members), 'RELATION_PITCHED_ENDPOINTS')
                require(members == sorted(members, key=lambda e: (e['measure_index'], fraction(e['onset']))), 'RELATION_ORDER')
                identity = prefix + '_rel_' + r['id']
                note_ids, levels = [], []
                if r['kind'] == 'beam':
                    require(len({e['measure_index'] for e in members}) == 1 and all(e['notated_duration']['base'] >= 8 for e in members), 'BEAM_SCOPE')
                    for left, right in zip(members, members[1:]):
                        require(fraction(left['onset']) + fraction(left['duration']) == fraction(right['onset']), 'BEAM_CONTIGUOUS')
                    for e in members:
                        require(e['beam_group_id'] is None, 'BEAM_DUPLICATE')
                        e['beam_group_id'] = identity
                    levels = [e['notated_duration']['base'].bit_length()-3 for e in members]
                elif r['kind'] == 'tie':
                    require(len(members) == 2 and all(len(e['notes']) == 1 for e in members), 'TIE_SINGLE_LEAF')
                    a, b = members
                    require(a['notes'][0]['written_pitch'] == b['notes'][0]['written_pitch']
                        and a['notes'][0]['sounding_midi'] == b['notes'][0]['sounding_midi']
                        and starts[a['measure_index']-1] + fraction(a['onset']) + fraction(a['duration'])
                        == starts[b['measure_index']-1] + fraction(b['onset']), 'TIE_TIME_PITCH')
                    note_ids = [e['notes'][0]['note_id'] for e in members]
                relations.append({'relation_id': identity, 'kind': r['kind'], 'event_ids': [e['event_id'] for e in members],
                    'note_ids': note_ids, 'staff_id': members[0]['semantic_staff_id'], 'voice_id': members[0]['voice_id'],
                    'value': r['value'], 'ratio': None, 'beam_levels': levels, 'breaks': []})
            endpoint_map = []
            body_notes = {n['note_id']: (e, n) for e in source['events'] for n in e['notes']}
            for m in selected['endpoint_mappings']:
                if m['alternative_id'] != alt['id']:
                    continue
                require(m['body_note_id'] in body_notes and m['alternative_event_id'] in by_decl, 'ENDPOINT_SOURCE')
                e = by_decl[m['alternative_event_id']]
                require(m['note_index'] < len(e['notes']), 'ENDPOINT_LEAF')
                n = e['notes'][m['note_index']]
                original_event, original = body_notes[m['body_note_id']]
                require(n['sounding_midi'] == original['sounding_midi'] and n['written_pitch'] == original['written_pitch'], 'ENDPOINT_PITCH')
                require(e['voice_id'] == original_event['voice_id'], 'ENDPOINT_VOICE')
                for relation in crossing:
                    if m['body_note_id'] not in relation['note_ids']:
                        continue
                    edge = relation['note_ids'].index(m['body_note_id'])
                    boundary = lambda ev: (starts[ev['measure_index']-1] + fraction(ev['onset'])
                        + (fraction(ev['duration']) if edge == 0 else Fraction(0)))
                    require(boundary(e) == boundary(original_event), 'ENDPOINT_TIME')
                endpoint_map.append({'body_note_id': m['body_note_id'], 'alternative_note_id': n['note_id']})
            required = {n for r in crossing for n in r['note_ids'] if any(n == note['note_id'] for e in body for note in e['notes'])}
            require({m['body_note_id'] for m in endpoint_map} == required
                and len(endpoint_map) == len(required), 'ENDPOINT_MAPPING_COVERAGE')
            alternatives.append({'alternative_id': alt['id'], 'label': alt['label'], 'events': events,
                'relations': relations, 'endpoint_mappings': endpoint_map})
        windows.append({'window_id': selected['id'], 'host_part_id': host['part_id'],
            'host_voice_ids': selected['voice_ids'], 'host_staff_ids': staff_ids,
            'start': selected['start'], 'end': selected['end'], 'start_time': pair(start), 'end_time': pair(end),
            'body_event_ids': [e['event_id'] for e in body], 'crossing_relation_ids': [r['relation_id'] for r in crossing],
            'alternatives': alternatives, 'performance_choice': 'body'})
    return {'policy_id': POLICY, 'selection': selection, 'display': display,
        'body_music_sha256': body_digest(source), 'windows': windows}


def body_digest(source):
    return canonical_sha256({k: source[k] for k in ('parts', 'staves', 'voices', 'measures', 'events',
        'state_timeline', 'relations')})


def validate_source(source):
    plan = source.get('ossia_plan')
    if plan is None:
        return None
    require(type(plan) is dict and set(plan) == {'policy_id', 'selection', 'display', 'body_music_sha256', 'windows'}, 'PLAN_FIELDS')
    base = {k: v for k, v in source.items() if k != 'ossia_plan'}
    # Projection retains only the selected host windows. Its full-source link
    # is checked by the view reader; local intervals still replay exactly.
    if source.get('view_projection'):
        base['view_projection'] = None
    expected = bind(base, plan['selection'], plan['display'])
    for w, e in zip(plan['windows'], expected['windows'], strict=True):
        require(w.get('performance_choice') == 'body' or w.get('performance_choice') in {a['alternative_id'] for a in e['alternatives']}, 'PERFORMANCE_CHOICE')
        e['performance_choice'] = w['performance_choice']
    require(plan == expected, 'SOURCE_REPLAY')
    return plan


def printed_windows(source):
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    plan = source.get('ossia_plan')
    if plan is None or plan['display']['placement'] == 'hidden':
        return ()
    choices = {c['window_id']: c['alternative_id'] for c in plan['display']['choices']}
    number = max(s['number'] for s in source['staves'])
    rows = []
    for window in plan['windows']:
        alt = next(a for a in window['alternatives'] if a['alternative_id'] == choices[window['window_id']])
        staffs = []
        for staff in window['host_staff_ids']:
            number += 1
            staffs.append({'host_staff_id': staff, 'number': number,
                'display_staff_id': 'ossia_' + window['window_id'] + '_' + staff})
        rows.append({'window': window, 'alternative': alt, 'staves': staffs,
            'placement': plan['display']['placement'], 'scale': SCALE})
    return tuple(rows)


def view_id(part_index, display):
    return f'part_{part_index:03d}_ossia_' + canonical_sha256(display)[:12]


def view_index(identity):
    """Recognize only the bounded public projection token, not its authority."""
    match = re.fullmatch(r'part_(00[1-8])_ossia_[0-9a-f]{12}', identity) if type(identity) is str else None
    return int(match[1]) if match else None


def complete_piano_view(source):
    """Narrow structural context; exact source equality is checked by projection."""
    projection=source.get('view_projection')
    return (source.get('family')=='piano_grand_staff' and source.get('ossia_plan') is not None
        and type(projection) is dict and projection.get('kind')=='part_view'
        and len(source.get('parts',[]))==1 and source['parts'][0]['instrument_id']=='piano'
        and projection.get('source_part_ids')==projection.get('selected_part_ids')==[source['parts'][0]['part_id']]
        and projection.get('multi_rest_policy')=='disabled')


def normalize_views(value, selection):
    require(type(value) is list and 1 <= len(value) <= 4, 'VIEW_COUNT')
    rows=[]
    for item in value:
        require(type(item) is dict and set(item)=={'part_index','display'},'VIEW_FIELDS')
        index=item['part_index']
        require(type(index) is int and 1<=index<=8,'VIEW_PART')
        local={**normalize(selection),'windows':[w for w in normalize(selection)['windows'] if w['host_part_index']==index]}
        require(local['windows'],'VIEW_HOST_WINDOWS')
        rows.append({'part_index':index,'display':display_policy(item['display'],local)})
    require(len({view_id(r['part_index'],r['display']) for r in rows})==len(rows),'VIEW_DUPLICATE')
    return rows


def projected_plan(source, selected, display=None):
    """Project alternative music with its host part, preserving alternative IDs."""
    if source.ossia_plan is None:
        require(display is None,'VIEW_WITHOUT_ALTERNATIVES')
        return None
    from score_data_generator.core.ossia import OssiaPlan
    original=source.ossia_plan.as_mapping()
    index=next(i for i,p in enumerate(source.parts,1) if p.part_id==selected.parts[0].part_id)
    windows=[{**deepcopy(w),'host_part_index':1} for w in original['selection']['windows'] if w['host_part_index']==index]
    if not windows:
        require(display is None,'VIEW_WITHOUT_HOST_WINDOWS')
        return None
    selection={**original['selection'],'windows':windows}
    choices=[c for c in original['display']['choices'] if c['window_id'] in {w['id'] for w in windows}]
    policy=display if display is not None else {**original['display'],'choices':choices}
    mapping=selected.as_mapping();mapping.pop('ossia_plan',None);mapping.pop('view_projection',None)
    plan=bind(mapping,selection,policy)
    for w in plan['windows']:
        original_window=next(x for x in original['windows'] if x['window_id']==w['window_id'])
        require(w['alternatives']==original_window['alternatives'],'VIEW_ALTERNATIVE_INVARIANCE')
        w['performance_choice']=original_window['performance_choice']
    return OssiaPlan.from_mapping(plan)


def performance_projection(source, choices=None):
    """Select one alternative per window, replacing rather than overlaying music."""
    plan = validate_source(source)
    require(plan is not None, 'PERFORMANCE_WITHOUT_PLAN')
    choices = ({w['window_id']: w['performance_choice'] for w in plan['windows']}
        if choices is None else choices)
    require(type(choices) is dict and set(choices) == {w['window_id'] for w in plan['windows']}, 'PERFORMANCE_WINDOWS')
    result = deepcopy(source)
    for w in plan['windows']:
        choice = choices[w['window_id']]
        require(choice in {'body', *(a['alternative_id'] for a in w['alternatives'])}, 'PERFORMANCE_CHOICE')
        if choice == 'body':
            continue
        alt = next(a for a in w['alternatives'] if a['alternative_id'] == choice)
        old = set(w['body_event_ids'])
        mapping = {m['body_note_id']: m['alternative_note_id'] for m in alt['endpoint_mappings']}
        event_by_note = {n['note_id']: e['event_id'] for e in alt['events'] for n in e['notes']}
        result['events'] = [e for e in result['events'] if e['event_id'] not in old] + deepcopy(alt['events'])
        kept = []
        for r in result['relations']:
            if r['event_ids'] and set(r['event_ids']) <= old:
                continue
            if set(r['event_ids']) & old:
                require(r['kind'] == 'tie', 'PERFORMANCE_CROSSING')
                r = deepcopy(r)
                r['note_ids'] = [mapping.get(n,n) for n in r['note_ids']]
                r['event_ids'] = [event_by_note.get(n,e) for n,e in zip(r['note_ids'],r['event_ids'],strict=True)]
            kept.append(r)
        result['relations'] = kept + deepcopy(alt['relations'])
    result['events'].sort(key=lambda e:(e['measure_index'], fraction(e['onset']),e['voice_id'],e['event_id']))
    return result, deepcopy(choices)
