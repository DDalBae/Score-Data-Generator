"""Explicit piano leaf ownership, independent of staff, pitch and display.

This portable owner resolves a public selection against immutable source events.
It neither composes music nor imports an engraver.  Tie closure is leaf based;
the original attack and every continuation receive one hand together.
"""
from copy import deepcopy
from fractions import Fraction
import re

from score_data_generator.contracts import canonical_sha256

POLICY = 'piano-hand-plan-v1'
PRINT_POLICY = 'piano-hand-labels-v1'
UNASSIGNED = 'UNASSIGNED'
_HANDS = {'left', 'right'}


def _fail(name):
    raise ValueError('PIANO_HAND_' + name)


def _id(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,159}', value)


def _f(value):
    if type(value) is dict:
        return Fraction(value['numerator'], value['denominator'])
    return Fraction(*value)


def _pair(value):
    return [value.numerator, value.denominator]


def _anchor(value):
    if (type(value) is not dict or set(value) != {'measure_index', 'onset'}
            or type(value['measure_index']) is not int or not 1 <= value['measure_index'] <= 64
            or type(value['onset']) is not list or len(value['onset']) != 2
            or any(type(x) is not int for x in value['onset'])
            or value['onset'][0] < 0 or value['onset'][1] <= 0):
        _fail('ANCHOR')
    return {'measure_index': value['measure_index'], 'onset': _pair(_f(value['onset']))}


def normalize(value):
    fields = {'policy_id', 'coverage', 'part_id', 'voice_defaults', 'groups'}
    if (type(value) is not dict or set(value) != fields or value['policy_id'] != POLICY
            or type(value['coverage']) is not str or value['coverage'] not in {'selected', 'complete'} or not _id(value['part_id'])
            or type(value['voice_defaults']) is not list or len(value['voice_defaults']) > 4
            or type(value['groups']) is not list or not 1 <= len(value['groups']) <= 32):
        _fail('SELECTION')
    defaults = []
    seen = set()
    for row in value['voice_defaults']:
        if (type(row) is not dict or set(row) != {'voice_id', 'hand'}
                or not _id(row['voice_id']) or type(row['hand']) is not str or row['hand'] not in _HANDS
                or row['voice_id'] in seen):
            _fail('VOICE_DEFAULT')
        seen.add(row['voice_id'])
        defaults.append(dict(row))
    groups = []
    seen = set()
    for row in value['groups']:
        if (type(row) is not dict or set(row) != {'id', 'hand', 'voice_id', 'kind',
                'start', 'end', 'leaf_indices', 'placement'} or not _id(row['id'])
                or row['id'] in seen or not _id(row['voice_id']) or type(row['hand']) is not str or row['hand'] not in _HANDS
                or type(row['kind']) is not str or row['kind'] not in {'point', 'span'}
                or type(row['placement']) is not str or row['placement'] not in {'above', 'below'}):
            _fail('GROUP')
        seen.add(row['id'])
        start = _anchor(row['start'])
        end = None if row['end'] is None else _anchor(row['end'])
        if row['kind'] == 'point' and end is not None or row['kind'] == 'span' and end is None:
            _fail('GROUP_ENDPOINTS')
        indices = row['leaf_indices']
        if indices != 'all' and (type(indices) is not list or not 1 <= len(indices) <= 4
                or any(type(x) is not int or not 0 <= x <= 3 for x in indices)
                or indices != sorted(set(indices))):
            _fail('LEAF_INDICES')
        groups.append({**row, 'start': start, 'end': end,
            'leaf_indices': indices if indices == 'all' else list(indices)})
    return {**value, 'voice_defaults': defaults, 'groups': groups}


def selected(source):
    return source.get('piano_hand_plan') is not None


def print_policy(source, page_policy=None):
    if page_policy is None:
        page_policy = source.get('composition', {}).get('resolved_presentation', {}).get('piano_hands')
    if page_policy is None:
        return {'policy_id': PRINT_POLICY, 'show': True, 'style': 'abbreviated'}
    if (type(page_policy) is not dict or set(page_policy) != {'policy_id', 'show', 'style'}
            or page_policy['policy_id'] != PRINT_POLICY or type(page_policy['show']) is not bool
            or type(page_policy['style']) is not str or page_policy['style'] not in {'abbreviated', 'full'}):
        _fail('PRINT_SELECTION')
    if source and not selected(source):
        _fail('PRINT_REQUIRES_HAND_PLAN')
    return dict(page_policy)


def label(hand, style='abbreviated'):
    if type(hand) is not str or hand not in _HANDS or type(style) is not str or style not in {'abbreviated', 'full'}:
        _fail('LABEL')
    return {'left': 'l.h.', 'right': 'r.h.'}[hand] if style == 'abbreviated' else hand + ' hand'


def return_label_required(source, group):
    """An adjacent explicit entry already states the returning hand once."""
    if (group['return_note_id'] is None or group['return_hand'] not in _HANDS
            or group['return_hand'] == group['hand']):
        return False
    return not any(other['start_note_id'] == group['return_note_id']
        and other['hand'] == group['return_hand']
        for other in source['piano_hand_plan']['groups'])


def music_projection(source):
    """All actual music, including existing annotation, tempo and exact IDs.

Only request/source/presentation identities and this new annotation are removed.
This is deliberately stronger than a performance-only pitch/time projection.
"""
    if 'piano_display_plan' in source:
        from .piano_display import origin_source as display_origin
        source = display_origin(source)
    if 'fingering_plan' in source:
        from .fingering_plan import origin_source as finger_origin
        source = finger_origin(source)
    return {key: deepcopy(value) for key, value in source.items() if key not in {
        'piano_hand_plan', 'hand_fingering_plan', 'score_id', 'document_id',
        'input_plan_id', 'composition'}}


def leaf_inventory(source, selection):
    """Exact metrical leaves and whole tie chains shared by hand and finger owners."""
    if source.get('family') != 'piano_grand_staff' or source.get('temporal_domain') is not None:
        _fail('PIANO_METRICAL_SCOPE')
    parts = source['parts']
    if len(parts) != 1 or parts[0]['part_id'] != selection['part_id'] or parts[0]['instrument_id'] != 'piano':
        _fail('PART_SCOPE')
    if len(source['staves']) != 2 or not 4 <= len(source['measures']) <= 64:
        _fail('GRAND_STAFF_SCOPE')
    voices = {v['voice_id']: v for v in source['voices']}
    if any(row['voice_id'] not in voices for row in selection['voice_defaults'] + selection['groups']):
        _fail('UNKNOWN_VOICE')
    prefix = [Fraction(0)]
    for measure in source['measures']:
        prefix.append(prefix[-1] + _f(measure['duration']))
    events = {e['event_id']: e for e in source['events']}
    notes = {}
    for event in source['events']:
        if event['kind'] not in {'note', 'chord'} or event.get('sound_kind') != 'pitched':
            continue
        a = prefix[event['measure_index'] - 1] + _f(event['onset'])
        b = a + _f(event['duration'])
        if b <= a:
            _fail('METRICAL_LEAF_REQUIRED')
        for leaf_index, note in enumerate(event['notes']):
            if note['note_id'] in notes:
                _fail('DUPLICATE_NOTE_ID')
            notes[note['note_id']] = (event, note, a, b, leaf_index)
    parent = {n: n for n in notes}

    def root(n):
        while parent[n] != n:
            n = parent[n]
        return n

    incoming = set()
    for relation in source['relations']:
        if relation['kind'] != 'tie':
            continue
        ids = relation['note_ids']
        if len(ids) != 2 or any(n not in notes for n in ids):
            _fail('TIE_LEAVES')
        first, last = (notes[n] for n in ids)
        if (first[0]['voice_id'] != last[0]['voice_id'] or first[1]['sounding_midi'] != last[1]['sounding_midi']
                or first[3] != last[2]):
            _fail('TIE_OWNERSHIP_TIME')
        parent[root(ids[1])] = root(ids[0])
        incoming.add(ids[1])
    chains = {}
    for n in notes:
        chains.setdefault(root(n), []).append(n)
    closure = {n: tuple(chain) for chain in chains.values() for n in chain}
    return voices, prefix, events, notes, closure, incoming


def bind(source, selection, *, origin_score_id, origin_music_content_key):
    selection = normalize(selection)
    if not _id(origin_score_id) or (type(origin_music_content_key) is not str
            or not re.fullmatch('[0-9a-f]{64}', origin_music_content_key)):
        _fail('ORIGIN_IDENTITY')
    voices, prefix, events, notes, closure, incoming = leaf_inventory(source, selection)
    order = lambda n: (notes[n][2], notes[n][0]['voice_id'], notes[n][4], n)
    defaults = {r['voice_id']: r['hand'] for r in selection['voice_defaults']}
    hands = {n: defaults.get(row[0]['voice_id'], UNASSIGNED) for n, row in notes.items()}
    owners = {}
    groups = []

    def event_at(anchor, voice):
        index = anchor['measure_index']
        if index > len(source['measures']) or _f(anchor['onset']) >= _f(source['measures'][index - 1]['duration']):
            _fail('ANCHOR_OUTSIDE_MEASURE')
        found = [e for e in source['events'] if e['voice_id'] == voice and e['measure_index'] == index
            and _f(e['onset']) == _f(anchor['onset'])]
        if len(found) != 1 or not found[0].get('notes') or found[0]['kind'] not in {'note', 'chord'}:
            _fail('EXACT_PITCHED_ATTACK_REQUIRED')
        return found[0]

    for group in selection['groups']:
        first = event_at(group['start'], group['voice_id'])
        last = first if group['kind'] == 'point' else event_at(group['end'], group['voice_id'])
        a = prefix[first['measure_index'] - 1] + _f(first['onset'])
        b = prefix[last['measure_index'] - 1] + _f(last['onset'])
        if a > b or group['kind'] == 'span' and a == b:
            _fail('ORDERED_SPAN')
        chosen = []
        for event in source['events']:
            if event['voice_id'] != group['voice_id'] or not event.get('notes'):
                continue
            at = prefix[event['measure_index'] - 1] + _f(event['onset'])
            if not a <= at <= b:
                continue
            indices = range(len(event['notes'])) if group['leaf_indices'] == 'all' else group['leaf_indices']
            if any(i >= len(event['notes']) for i in indices):
                _fail('LEAF_SUBSET_CARDINALITY')
            for i in indices:
                n = event['notes'][i]['note_id']
                if n not in notes:
                    _fail('GRACE_TARGET_UNSUPPORTED')
                if (n in incoming and min(notes[c][2] for c in closure[n]) < a
                        and any(hands[c] != group['hand'] for c in closure[n])):
                    _fail('MID_TIE_HANDOFF_UNSUPPORTED')
                chosen.extend(closure[n])
        chosen = sorted(set(chosen), key=order)
        if not chosen:
            _fail('EMPTY_GROUP')
        identity = 'hand_' + origin_score_id + '_' + group['id']
        if any(n in owners for n in chosen):
            _fail('DUPLICATE_OVERRIDE')
        for n in chosen:
            hands[n] = group['hand']
            owners[n] = identity
        start = min(notes[n][2] for n in chosen)
        end = max(notes[n][3] for n in chosen)
        end_note = max(chosen, key=lambda n: (notes[n][3], order(n)))
        groups.append({'group_id': identity, 'hand': group['hand'], 'voice_id': group['voice_id'],
            'part_id': selection['part_id'], 'kind': group['kind'], 'placement': group['placement'],
            'event_ids': list(dict.fromkeys(notes[n][0]['event_id'] for n in chosen)),
            'note_ids': chosen, 'start_note_id': chosen[0], 'end_note_id': end_note,
            'start': _pair(start), 'end': _pair(end), 'return_note_id': None, 'return_hand': None})
    if selection['coverage'] == 'complete' and UNASSIGNED in hands.values():
        _fail('INCOMPLETE_COVERAGE')
    for group in groups:
        candidates = sorted([n for n in notes if notes[n][0]['voice_id'] == group['voice_id']
            and notes[n][2] >= _f(group['end']) and n not in incoming], key=order)
        if candidates:
            n = candidates[0]
            fresh = [c for c in candidates if notes[c][2] == notes[n][2]]
            if len({hands[c] for c in fresh}) != 1:
                _fail('AMBIGUOUS_RETURN_CHORD_HAND')
            group['return_note_id'] = n
            group['return_hand'] = hands[n]
    assignments = [{'note_id': n, 'event_id': notes[n][0]['event_id'],
        'voice_id': notes[n][0]['voice_id'], 'part_id': selection['part_id'],
        'semantic_staff': notes[n][0]['semantic_staff_id'], 'display_staff': notes[n][0]['display_staff_id'],
        'hand': hands[n], 'group_id': owners.get(n),
        'provenance': ('request_declared_group' if n in owners else
            'request_declared_voice_default' if hands[n] != UNASSIGNED else 'unassigned')}
        for n in sorted(notes, key=order)]
    return {'policy_id': POLICY, 'selection': selection, 'origin_score_id': origin_score_id,
        'origin_music_content_key': origin_music_content_key,
        'origin_music_sha256': canonical_sha256(music_projection(source)),
        'assignments': assignments, 'groups': groups}


def validate_source(source):
    if 'piano_display_plan' in source:
        from .piano_display import origin_source as display_origin
        source = display_origin(source)
    if 'fingering_plan' in source:
        from .fingering_plan import origin_source as finger_origin
        source = finger_origin(source)
    plan = source.get('piano_hand_plan')
    if plan is None:
        return
    if type(plan) is not dict:
        _fail('TYPED_PLAN')
    try:
        expected = bind(source, plan['selection'], origin_score_id=plan['origin_score_id'],
            origin_music_content_key=plan['origin_music_content_key'])
    except (KeyError, TypeError) as exc:
        raise ValueError('PIANO_HAND_SOURCE_STRUCTURE') from exc
    if plan != expected:
        _fail('SOURCE_RECONSTRUCTION')
    from .music_features import piano_hand_music_key, piano_hand_source_identity
    composition = source.get('composition', {})
    key = piano_hand_music_key(plan['origin_music_content_key'], plan['selection'])
    if (plan['origin_score_id'] != 'composition-' + plan['origin_music_content_key'][:24]
            or composition.get('music_content_key') != key
            or composition.get('principal_music_content_key') != plan['origin_music_content_key']
            or source.get('score_id') != piano_hand_source_identity(key,
                composition.get('resolved_presentation', {}).get('piano_hands'))
            or source.get('document_id') != source.get('score_id')):
        _fail('SOURCE_LINEAGE')
    stages = composition.get('resolved_music', {}).get('stages', [])
    stage = {'stage_id': 'piano_hand_plan', 'algorithm': POLICY,
        'owner': 'notation.piano_hand_plan', 'requires': ['events'],
        'produces': ['piano_hand_assignments', 'piano_hand_groups']}
    if (not stages or stages[-1] != stage or sum(s.get('stage_id') == 'piano_hand_plan' for s in stages) != 1
            or composition['resolved_music'].get('binding_sha256') != canonical_sha256(stages)):
        _fail('SOURCE_STAGE_BINDING')


def origin_source(source):
    """Validated music-only origin for the existing private MIDI projection.

    Public hand annotations and original printed products are never rewritten.
    The exact origin identity is retained separately from the event namespace.
    """
    if 'piano_display_plan' in source:
        from .piano_display import origin_source as display_origin
        source = display_origin(source)
    if 'fingering_plan' in source:
        from .fingering_plan import origin_source as finger_origin
        source = finger_origin(source)
    validate_source(source)
    if not selected(source):
        return deepcopy(source)
    from .music_features import presentation_for, piano_hand_music_key
    presentation_for(source)
    row = deepcopy(source)
    plan = row.pop('piano_hand_plan')
    composition = row['composition']
    stages = composition['resolved_music']['stages']
    expected = {'stage_id': 'piano_hand_plan', 'algorithm': POLICY,
        'owner': 'notation.piano_hand_plan', 'requires': ['events'],
        'produces': ['piano_hand_assignments', 'piano_hand_groups']}
    if (not stages or stages[-1] != expected
            or sum(s.get('stage_id') == 'piano_hand_plan' for s in stages) != 1
            or source['document_id'] != source['score_id']
            or plan['origin_score_id'] != 'composition-' + plan['origin_music_content_key'][:24]
            or composition['music_content_key'] != piano_hand_music_key(plan['origin_music_content_key'], plan['selection'])
            or composition['resolved_music']['binding_sha256']
            != canonical_sha256(stages) or composition.get('principal_music_content_key')
            != plan['origin_music_content_key']):
        _fail('ORIGIN_STAGE_BINDING')
    stages.pop()
    composition['resolved_music']['binding_sha256'] = canonical_sha256(stages)
    composition['resolved_presentation'].pop('piano_hands', None)
    composition['music_content_key'] = plan['origin_music_content_key']
    composition.pop('principal_music_content_key')
    extended = (row.get('tempo_timeline', {}).get('policy_id') == 'anchored-tempo-curve-v2'
        or row.get('voicing', {}).get('policy', {}).get('policy_id') == 'constrained-spelled-voicing-v2')
    if not extended:
        if composition.get('principal_source_id') != plan['origin_score_id']:
            _fail('ORIGIN_PRINCIPAL_SOURCE')
        composition.pop('principal_source_id', None)
    row['score_id'] = row['document_id'] = plan['origin_score_id']
    if canonical_sha256(music_projection(row)) != plan['origin_music_sha256']:
        _fail('ORIGIN_MUSIC_BINDING')
    return row


def fragment_specs(source, engraving):
    if not selected(source):
        return []
    prefix = [Fraction(0)]
    for measure in source['measures']:
        prefix.append(prefix[-1] + _f(measure['duration']))
    events = {e['event_id']: e for e in source['events']}
    note_events = {n['note_id']: e for e in source['events'] for n in e.get('notes', ())}
    result = []
    for group in source['piano_hand_plan']['groups']:
        count = 0
        a, b = _f(group['start']), _f(group['end'])
        for layout in engraving['systems']:
            lo = prefix[min(layout['measure_numbers']) - 1]
            hi = prefix[max(layout['measure_numbers'])]
            left, right = max(a, lo), min(b, hi)
            if left >= right:
                continue
            # Point labels belong to the original attack, even when a tie sustains.
            if group['kind'] == 'point' and not lo <= a < hi:
                continue
            count += 1
            local_events = [e for e in group['event_ids'] if events[e]['measure_index'] in layout['measure_numbers']]
            local_notes = [n for n in group['note_ids'] if note_events[n]['measure_index'] in layout['measure_numbers']]
            result.append({'group_id': group['group_id'], 'layout': layout, 'fragment_index': count,
                'begins': left == a, 'ends': right == b or group['kind'] == 'point',
                'start': _pair(left), 'end': _pair(right), 'note_ids': local_notes, 'event_ids': local_events})
    return result
