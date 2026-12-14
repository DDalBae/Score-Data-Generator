"""Public occurrence selection and portable replay over canonical source facts.

The common registry owns symbol meanings. This module resolves only explicit
attachments; it cannot compose, edit pitches, create rests or render carriers.
"""
from copy import deepcopy
from fractions import Fraction
import re

from .registry import control_spec

POLICY = 'notation-occurrences-v1'
_IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_.-]{0,63}\Z')
_FIELDS = {'id', 'target', 'anchors', 'attachment', 'placement', 'priority',
           'strokes', 'text', 'modifiers', 'auxiliary_upper', 'auxiliary_lower', 'delayed', 'grace'}
_DEFAULTS = {'attachment': 'event', 'placement': 'above', 'priority': 0,
             'strokes': None, 'text': None, 'modifiers': [], 'auxiliary_upper': None,
             'auxiliary_lower': None, 'delayed': False}
_KINDS = {'dynamic', 'articulation', 'fermata', 'breath', 'ornament', 'arpeggio',
          'tremolo_single', 'tremolo_pair', 'rehearsal', 'direction', 'hairpin', 'grace', 'editorial'}
PERCUSSION_TARGETS = frozenset({
    'tremolo_single:measured', 'tremolo_single:unmeasured',
    'articulation:accent', 'fermata:normal', 'fermata:angular', 'fermata:square',
    'breath:comma', 'breath:caesura', 'rehearsal:text', 'direction:text',
    *('dynamic:' + value for value in ('ppp', 'pp', 'p', 'mp', 'mf', 'f', 'ff', 'fff', 'sfz', 'fp', 'sfp', 'sffz', 'rfz', 'niente'))})


def selected(notation):
    return type(notation) is dict and 'occurrence_plan' in notation


def _require(condition, code):
    if not condition:
        raise ValueError('NOTATION_OCCURRENCE_' + code)


def normalize(value, targets=None, *, measure_count=8):
    _require(type(value) is dict and set(value) == {'policy_id', 'occurrences'}, 'FIELDS')
    _require(value['policy_id'] == POLICY and type(value['occurrences']) is list
             and 1 <= len(value['occurrences']) <= 64, 'POLICY_OR_COUNT')
    identities, output, features = set(), [], set()
    for raw in value['occurrences']:
        _require(type(raw) is dict and {'id', 'target', 'anchors'} <= set(raw) <= _FIELDS, 'ROW_FIELDS')
        row = {**deepcopy(_DEFAULTS), **deepcopy(raw)}
        _require(type(row['id']) is str and _IDENTIFIER.fullmatch(row['id'])
                 and row['id'] not in identities, 'ID')
        identities.add(row['id'])
        _require(type(row['target']) is str and row['target'].count(':') == 1, 'TARGET')
        kind, token = row['target'].split(':')
        spec = control_spec(kind, token)
        _require(kind in _KINDS and not (kind == 'ornament' and token == 'trill_extender'), 'TARGET_SCOPE')
        _require(type(row['anchors']) is list and 1 <= len(row['anchors']) <= 2, 'ANCHOR_COUNT')
        _require(type(row['attachment']) is str and row['attachment'] in {'event', 'chord', 'chord_leaf', 'note_leaf', 'rest', 'boundary', 'span', 'simultaneous_chords'}, 'ATTACHMENT')
        simultaneous = row['attachment'] == 'simultaneous_chords'
        _require((kind == 'arpeggio' and simultaneous and len(row['anchors']) == 2)
                 or spec.min_events <= len(row['anchors']) <= spec.max_events, 'CARDINALITY')
        _require((len(row['anchors']) == 2) == (row['attachment'] in {'span', 'simultaneous_chords'}), 'SPAN_CARDINALITY')
        _require(not simultaneous or kind == 'arpeggio', 'SIMULTANEOUS_SCOPE')
        _require(type(row['placement']) is str and row['placement'] in {'above', 'below'} and type(row['priority']) is int
                 and 0 <= row['priority'] <= 7, 'PLACEMENT_PRIORITY')
        _require(not kind.startswith('tremolo_') or row['placement'] == 'above' and row['priority'] == 0,
            'TREMOLO_STEM_OWNED_PLACEMENT')
        _require(type(row['modifiers']) is list
                 and all(type(item) is str and item in {'subito', 'sempre', 'poco', 'molto'} for item in row['modifiers'])
                 and len(set(row['modifiers'])) == len(row['modifiers'])
                 and (not row['modifiers'] or kind == 'dynamic'), 'MODIFIERS')
        _require(not {'poco', 'molto'} <= set(row['modifiers']), 'CONTRADICTORY_MODIFIERS')
        _require((type(row['text']) is str and 1 <= len(row['text']) <= 64
                  and all(32 <= ord(char) <= 126 for char in row['text']))
                 if kind in {'rehearsal', 'direction'} else row['text'] is None, 'TEXT')
        _require(all(row[key] is None or type(row[key]) is str and row[key] in {'natural', 'sharp', 'flat'} for key in ('auxiliary_upper', 'auxiliary_lower'))
                 and not (row['auxiliary_upper'] and row['auxiliary_lower'])
                 and (kind == 'ornament' or not (row['auxiliary_upper'] or row['auxiliary_lower'])), 'AUXILIARY')
        _require(type(row['delayed']) is bool and (not row['delayed'] or kind == 'ornament' and token.startswith('turn')), 'DELAYED')
        _require((type(row['strokes']) is int and 1 <= row['strokes'] <= 3)
                 if kind.startswith('tremolo_') else row['strokes'] is None, 'STROKES')
        if kind == 'grace':
            style = row.get('grace')
            _require(type(style) is dict and set(style) == {'pitches', 'duration_base', 'slashed'}
                and type(style['pitches']) is list and 1 <= len(style['pitches']) <= 4
                and type(style['duration_base']) is int and style['duration_base'] in {8, 16, 32}
                and type(style['slashed']) is bool and row['attachment'] == 'event', 'GRACE_STYLE')
            for pitch in style['pitches']:
                _require(type(pitch) is dict and set(pitch) == {'step', 'octave', 'alter'}
                    and type(pitch['step']) is str and pitch['step'] in tuple('cdefgab')
                    and type(pitch['octave']) is int and 0 <= pitch['octave'] <= 9
                    and type(pitch['alter']) is int and -2 <= pitch['alter'] <= 2, 'GRACE_PITCH')
        else:
            _require('grace' not in row, 'GRACE_NONMEMBER')
        anchors = []
        for anchor in row['anchors']:
            _require(type(anchor) is dict and {'part_id', 'voice_role', 'measure_index', 'event_selector'}
                     <= set(anchor) <= {'part_id', 'voice_role', 'measure_index', 'event_selector', 'index', 'leaf_index'}, 'ANCHOR_FIELDS')
            anchor = {'index': 0, 'leaf_index': None, **anchor}
            _require(all(type(anchor[key]) is str and _IDENTIFIER.fullmatch(anchor[key])
                         for key in ('part_id', 'voice_role'))
                     and type(anchor['measure_index']) is int and 1 <= anchor['measure_index'] <= measure_count
                     and type(anchor['event_selector']) is str and anchor['event_selector'] in {'pitched_attack', 'rest', 'first_event', 'last_event'}
                     and type(anchor['index']) is int and 0 <= anchor['index'] <= 255
                     and (anchor['leaf_index'] is None or type(anchor['leaf_index']) is int
                          and 0 <= anchor['leaf_index'] <= 4), 'ANCHOR_VALUE')
            _require(anchor['event_selector'] != 'rest' or row['attachment'] in {'rest', 'boundary'}, 'REST_ATTACHMENT')
            _require(anchor['leaf_index'] is None or row['attachment'] in {'chord_leaf', 'note_leaf'}, 'LEAF_ATTACHMENT')
            anchors.append(anchor)
        row['anchors'] = anchors
        _require((row['attachment'] == 'note_leaf') == (kind == 'editorial'), 'EDITORIAL_ATTACHMENT')
        features.add(row['target'])
        output.append(row)
    if targets is not None:
        _require(type(targets) in (list, tuple) and len(targets) == len(set(targets))
                 and set(targets) == features, 'TARGET_UNION')
    return {'policy_id': POLICY, 'occurrences': sorted(output, key=lambda row: row['id'])}


def check_selection(notation, *, measure_count=8):
    from .attachment_plan import selected as combined, check_selection as check_combined
    if combined(notation):
        return check_combined(notation, measure_count=measure_count)
    _require(type(notation) is dict and notation.get('policy', notation.get('policy_id')) == 'common-pitched-notation-v1'
             and set(notation) <= {'policy', 'policy_id', 'targets', 'joints', 'spans', 'fingering', 'attachments', 'occurrence_plan'}
             and not notation.get('joints') and not notation.get('fingering')
             and not notation.get('attachments'), 'SINGLE_AUTHORITY')
    spans = notation.get('spans', ())
    span_targets = {s['target'] if type(s) is dict else s.target for s in spans}
    _require(span_targets <= {'glissando:straight', 'glissando:wavy', 'ornament:trill_extender'}
        and len(span_targets) == len(spans), 'SPAN_AUTHORITY')
    return normalize(notation['occurrence_plan'], [t for t in notation['targets'] if t not in span_targets], measure_count=measure_count)


def _fraction(value):
    if isinstance(value, Fraction):
        return value
    return Fraction(value['numerator'], value['denominator'])


def resolve_anchor(source, value):
    """Resolve one declared attachment without composing or rewriting an event."""
    staves = {s['staff_id']: s for s in source['staves']}
    candidates = [v for v in source['voices'] if v['role'] == value['voice_role']
        and staves[v['semantic_staff_id']]['part_id'] == value['part_id']]
    _require(len(candidates) == 1, 'VOICE_NOT_UNIQUE')
    tied = {n for r in source.get('relations', ()) if r['kind'] == 'tie' for n in r.get('note_ids', ())[1:]}
    items = [e for e in source['events'] if e['voice_id'] == candidates[0]['voice_id']
        and e['measure_index'] == value['measure_index']]
    if value['event_selector'] == 'pitched_attack':
        items = [e for e in items if e.get('sound_kind', 'pitched') == 'pitched'
            and any(n['note_id'] not in tied for n in e['notes'])]
    elif value['event_selector'] == 'rest':
        items = [e for e in items if e['kind'] in {'rest', 'mrest'} and not e['notes']]
    items.sort(key=lambda e: (_fraction(e['onset']), e['event_id']), reverse=value['event_selector'] == 'last_event')
    _require(value['index'] < len(items), 'ANCHOR_UNAVAILABLE')
    event = items[value['index']]
    _require(value['leaf_index'] is None or value['leaf_index'] < len(event['notes']), 'LEAF_UNAVAILABLE')
    return event


def resolve(source, plan):
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    plan = normalize(plan, measure_count=len(source['measures']))
    events = {event['event_id']: event for event in source['events']}
    staves = {staff['staff_id']: staff for staff in source['staves']}
    voices = {voice['voice_id']: voice for voice in source['voices']}
    parts = {part['part_id']: part for part in source['parts']}
    tied = {identity for relation in source.get('relations', ()) if relation['kind'] == 'tie'
            for identity in relation.get('note_ids', ())[1:]}

    def anchor(value):
        candidates = [voice for voice in voices.values() if voice['role'] == value['voice_role']
                      and staves[voice['semantic_staff_id']]['part_id'] == value['part_id']]
        _require(len(candidates) == 1, 'VOICE_NOT_UNIQUE')
        items = [event for event in events.values() if event['voice_id'] == candidates[0]['voice_id']
                 and event['measure_index'] == value['measure_index']]
        if value['event_selector'] == 'pitched_attack':
            items = [event for event in items if event.get('sound_kind', 'pitched') == 'pitched'
                     and any(note['note_id'] not in tied for note in event['notes'])]
        elif value['event_selector'] == 'rest':
            items = [event for event in items if event['kind'] in {'rest', 'mrest'} and not event['notes']]
        items.sort(key=lambda event: (_fraction(event['onset']), event['event_id']))
        if value['event_selector'] == 'last_event':
            items.reverse()
        _require(value['index'] < len(items), 'ANCHOR_UNAVAILABLE')
        event = items[value['index']]
        _require(value['leaf_index'] is None or value['leaf_index'] < len(event['notes']), 'LEAF_UNAVAILABLE')
        return event

    resolved, occupied = [], {}
    for row in plan['occurrences']:
        if row['target'].startswith('grace:'):
            continue
        if any(value['part_id'] not in parts for value in row['anchors']):
            _require(source.get('view_projection') is not None, 'PART_ABSENT')
            continue
        members = [anchor(value) for value in row['anchors']]
        kind, token = row['target'].split(':')
        first = members[0]
        spec = control_spec(kind, token)
        from .attachment_plan import active_instrument
        instrument = active_instrument(source, first)['instrument_id']
        unpitched = first.get('sound_kind') == 'unpitched'
        _require(not unpitched or row['target'] in PERCUSSION_TARGETS, 'UNPITCHED_CAPABILITY')
        _require(spec.request_scope != 'percussion' or unpitched, 'PERCUSSION_CAPABILITY')
        if spec.request_scope == 'wind_brass':
            _require(instrument in {'flute','oboe','clarinet_bb','alto_sax_eb','trumpet_bb','horn_f'}
                and first['kind']=='note' and len(first['notes'])==1 and not unpitched
                and row['attachment']=='event', 'WIND_BRASS_GESTURE_CAPABILITY')
        if kind == 'articulation' and token in {'upbow', 'downbow'}:
            from .instrument_techniques import BOW_DIRECTION_INSTRUMENTS
            _require(instrument in BOW_DIRECTION_INSTRUMENTS and source.get('instrument_techniques') is not None,
                'BOWED_STRING_CAPABILITY')
        if kind == 'tremolo_pair':
            from .instrument_techniques import BOWED_STRINGS
            _require(instrument == 'piano' or instrument in BOWED_STRINGS, 'PAIRED_TREMOLO_CAPABILITY')
        keys = [(event['measure_index'], _fraction(event['onset'])) for event in members]
        if row['attachment'] == 'simultaneous_chords':
            _require(keys[0] == keys[1] and members[0]['event_id'] != members[1]['event_id']
                     and members[0]['display_staff_id'] != members[1]['display_staff_id']
                     and len({staves[event['semantic_staff_id']]['part_id'] for event in members}) == 1,
                     'SIMULTANEOUS_CHORD_OWNER_TIME')
        elif len(members) == 2:
            _require(keys[0] < keys[1] and len({event['voice_id'] for event in members}) == 1,
                     'SPAN_ORDER_OWNER')
        if kind == 'arpeggio':
            _require(all(event['kind'] == 'chord' for event in members)
                or row['attachment'] == 'simultaneous_chords'
                and all(event['notes'] and event.get('sound_kind', 'pitched') == 'pitched' for event in members)
                and sum(len(event['notes']) for event in members) >= 2, 'ARPEGGIO_CHORD')
            note_ids = [note['note_id'] for event in members for note in event['notes']]
        elif row['attachment'] == 'note_leaf':
            _require(first['notes'] and first.get('sound_kind', 'pitched') == 'pitched'
                and row['anchors'][0]['leaf_index'] is not None, 'EDITORIAL_PITCHED_LEAF')
            note_ids = [first['notes'][row['anchors'][0]['leaf_index']]['note_id']]
        elif row['attachment'] == 'chord_leaf':
            _require(first['kind'] == 'chord' and row['anchors'][0]['leaf_index'] is not None
                     and kind == 'articulation', 'CHORD_LEAF_SCOPE')
            note_ids = [first['notes'][row['anchors'][0]['leaf_index']]['note_id']]
        else:
            note_ids = []
        if row['attachment'] == 'rest':
            _require(kind in {'fermata', 'breath'} and not first['notes'], 'REST_SCOPE')
        if row['attachment'] == 'chord':
            _require(first['kind'] == 'chord', 'CHORD_REQUIRED')
        if row['attachment'] == 'boundary':
            _require(kind in {'breath', 'fermata', 'rehearsal', 'direction'}, 'BOUNDARY_SCOPE')
        if kind in {'articulation', 'ornament'}:
            _require(bool(first['notes']), 'PITCHED_REQUIRED')
        if kind.startswith('tremolo_'):
            if not all(event['notes'] and not event.get('beam_group_id') and not event.get('tuplet_group_id') for event in members):
                # A failed planned roll needs its actual fresh-attack selection,
                # not a guess that the pre-event ungrouped carrier was absent.
                import json
                local = [event for event in events.values()
                    if event['voice_id'] == first['voice_id']
                    and event['measure_index'] == first['measure_index']]
                local.sort(key=lambda event: (_fraction(event['onset']), event['event_id']))
                def observed(event):
                    return {key: event.get(key) for key in (
                        'event_id', 'voice_id', 'semantic_staff_id', 'measure_index',
                        'onset', 'duration', 'beam_group_id', 'tuplet_group_id')} | dict(
                        note_ids=[note['note_id'] for note in event['notes']],
                        tied_continuations=[note['note_id'] for note in event['notes']
                            if note['note_id'] in tied])
                error = ValueError('NOTATION_OCCURRENCE_TREMOLO_UNGROUPED')
                error.add_note('tremolo_carrier=' + json.dumps(dict(
                    occurrence=row, selected=[observed(event) for event in members],
                    local_events=[observed(event) for event in local[:16]],
                    omitted_local_events=max(0, len(local) - 16)),
                    sort_keys=True, separators=(',', ':')))
                raise error
            if len(members) == 2:
                _require(first['measure_index'] == members[1]['measure_index']
                         and _fraction(first['onset']) + _fraction(first['duration']) == _fraction(members[1]['onset'])
                         and first['duration'] == members[1]['duration']
                         and first['notated_duration'] == members[1]['notated_duration']
                         and first['notated_duration']['base'] >= 2, 'TREMOLO_TIME')
        occupied_key = (first['event_id'], tuple(note_ids), kind)
        prior = occupied.setdefault(occupied_key, set())
        if prior:
            _require(kind == 'articulation' and (prior | {token}) <= {'staccato', 'tenuto'}
                or kind == 'editorial' and token != next(iter(prior))
                and len(prior) == 1 and 'notehead_parentheses' in prior | {token}, 'CONFLICT')
        _require(token not in prior, 'DUPLICATE')
        prior.add(token)
        presentation = {'policy_id': POLICY, 'occurrence_id': row['id'],
                        **{key: row[key] for key in ('attachment', 'priority', 'text', 'modifiers', 'auxiliary_upper', 'auxiliary_lower', 'delayed')}}
        if kind == 'editorial' and token != 'notehead_parentheses':
            presentation['editorial_pitch_alter'] = first['notes'][row['anchors'][0]['leaf_index']]['written_pitch']['alter']
        control = {'control_id': 'occurrence_' + source.get('composition', {}).get('principal_source_id', source['score_id']) + '_' + row['id'],
                   'kind': kind, 'value': token, 'event_ids': [event['event_id'] for event in members], 'note_ids': note_ids,
                   'staff_id': first['display_staff_id'], 'voice_id': first['voice_id'], 'placement': row['placement'],
                   'strokes': row['strokes'], 'performance_policy': spec.performance_policy,
                   'display_policy': ('paired_tremolo_each_note_shows_combined_duration'
                        if kind == 'tremolo_pair' else 'notation_occurrence_v1'), 'occurrence': presentation}
        resolved.append(control)
    from .attachment_plan import Occupancy
    occupied = Occupancy(source)
    for control in resolved:
        occupied.control(control)
    return resolved


def validate_source(source):
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    notation = source.get('musical_notation') or {}
    from .attachment_plan import selected as combined, validate_source as validate_combined
    if combined(notation):
        return [c for c in validate_combined(source)['controls'] if 'occurrence' in c]
    if 'symbol_plan' in notation:
        from .context_symbols import validate_source as validate_symbols
        return [c for c in validate_symbols(source)['controls'] if 'occurrence' in c]
    if not selected(notation):
        _require(not any('occurrence' in control for control in source.get('notation_controls', ())), 'DECLARATION_MISSING')
        return []
    normalized = check_selection(notation, measure_count=len(source['measures']))
    _require(normalized == notation['occurrence_plan'], 'NONCANONICAL')
    expected = resolve(source, normalized)
    actual = [control for control in source.get('notation_controls', ()) if 'occurrence' in control]
    _require(actual == expected, 'SOURCE_REPLAY')
    from .occurrence_grace import validate_source as validate_grace
    validate_grace(source, normalized)
    return expected


def attributes(control):
    """MEI form facts; the reader still checks actual carrier evidence."""
    result = dict(control_spec(control['kind'], control['value']).mei_attributes)
    if control['kind'] not in {'editorial', 'tremolo_single', 'tremolo_pair'}:
        result['place'] = control['placement']
    occurrence = control.get('occurrence')
    if occurrence is not None:
        accidentals = {'natural': 'n', 'sharp': 's', 'flat': 'f'}
        for name in ('upper', 'lower'):
            value = occurrence['auxiliary_' + name]
            if value is not None:
                result['accid' + name] = accidentals[value]
        if occurrence['delayed']:
            result['delayed'] = 'true'
        if 'editorial_pitch_alter' in occurrence:
            result['accid'] = {-2: 'ff', -1: 'f', 0: 'n', 1: 's', 2: 'ss'}[occurrence['editorial_pitch_alter']]
    return result


def required_glyphs(control):
    result = list(control_spec(control['kind'], control['value']).glyphs(control['placement'], control.get('strokes')))
    occurrence = control.get('occurrence')
    if occurrence is not None:
        result.extend({'natural': 'E261', 'sharp': 'E262', 'flat': 'E260'}[occurrence[key]]
            for key in ('auxiliary_upper', 'auxiliary_lower') if occurrence[key] is not None)
        if 'editorial_pitch_alter' in occurrence:
            result.extend(('E26A', {-2: 'E264', -1: 'E260', 0: 'E261', 1: 'E262', 2: 'E269'}[occurrence['editorial_pitch_alter']], 'E26B'))
    return result


def native_attributes(control):
    """Attributes actually retained by the pinned native carrier.

    Native moves func=edit accidentals into an above-note drawing group and
    does not echo its accid/func/enclose attributes there. Its declared ID,
    actual glyphs, note ancestor and above-head geometry remain mandatory.
    The source func remains authoritative; absent native attributes are not
    replaced with claimed observations.
    """
    if (control['kind'], control['value']) == ('editorial', 'editorial_accidental'):
        return {}
    return attributes(control)


def text(control):
    occurrence = control.get('occurrence')
    if occurrence is not None and occurrence['text'] is not None:
        return occurrence['text']
    if control['kind'] == 'dynamic':
        return 'n' if control['value'] == 'niente' else control['value']
    return control_spec(control['kind'], control['value']).mei_text


def priority_groups(controls):
    """Lower priority stays nearer the target on the declared side.

    Priorities resolve concurrent point carriers, not musical or playback
    order. Structural arpeggios, tremolos and editorial note geometry are
    constrained by their own owners and never translated as point lanes.
    """
    groups = {}
    for control in controls:
        occurrence = control.get('occurrence')
        if (occurrence is None or len(control['event_ids']) != 1
                or control['kind'] not in {'articulation', 'dynamic', 'fermata', 'breath',
                    'ornament', 'direction', 'rehearsal'}):
            continue
        key = (control['event_ids'][0], control['staff_id'], control['placement'])
        groups.setdefault(key, []).append(control)
    return [sorted(rows, key=lambda c: (c['occurrence']['priority'], c['control_id']))
        for rows in groups.values() if len({c['occurrence']['priority'] for c in rows}) > 1]


def priority_shifts(boxes, priorities, placement, clearance):
    """Minimal outward shifts; equal-priority carriers keep native placement."""
    result, placed = [], []
    for box, priority in zip(boxes, priorities):
        dy = 0.
        for prior, level in placed:
            if level == priority:
                continue
            if placement == 'above':
                dy = min(dy, prior[1] - clearance - box[3])
            else:
                dy = max(dy, prior[3] + clearance - box[1])
        result.append(dy)
        placed.append(([box[0], box[1] + dy, box[2], box[3] + dy], priority))
    return result
