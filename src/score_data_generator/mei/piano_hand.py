"""Native direction text for explicit source-owned piano hand groups."""
from score_data_generator.notation.piano_hand_plan import selected, print_policy, label, return_label_required


def printed_labels(source, page_policy=None):
    """Return source leaf anchors only; line/page boundaries add no instruction."""
    if not selected(source):
        if page_policy is not None:
            raise ValueError('PIANO_HAND_PRINT_REQUIRES_HAND_PLAN')
        return []
    policy = print_policy(source, page_policy)
    if not policy['show']:
        return []
    result = []
    for group in source['piano_hand_plan']['groups']:
        result.append({'carrier_id': group['group_id'], 'group_id': group['group_id'],
            'note_id': group['start_note_id'], 'hand': group['hand'],
            'placement': group['placement'], 'is_return': False,
            'text': label(group['hand'], policy['style'])})
        if return_label_required(source, group):
            result.append({'carrier_id': group['group_id'] + '_return', 'group_id': group['group_id'],
                'note_id': group['return_note_id'], 'hand': group['return_hand'],
                'placement': group['placement'], 'is_return': True,
                'text': label(group['return_hand'], policy['style'])})
    return result


def hand_controls(measure, score, number, node, engraving=None, *, source=None):
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving or {}
    page = mapping.get('page_layout', {}).get('piano_hands')
    if getattr(score, 'piano_hand_plan', None) is None:
        if page is not None:
            raise ValueError('PIANO_HAND_PRINT_REQUIRES_HAND_PLAN')
        return
    source = score.as_mapping() if source is None else source
    rows = printed_labels(source, page)
    if not rows:
        return
    events = {n['note_id']: e for e in source['events'] for n in e.get('notes', ())}
    staves = {s['staff_id']: s['number'] for s in source['staves']}
    voices = {v['voice_id']: v['number'] for v in source['voices']}
    for row in rows:
        event = events[row['note_id']]
        if event['measure_index'] != number:
            continue
        node(measure, 'dir', row['carrier_id'], {'startid': '#' + row['note_id'],
            'staff': staves[event['display_staff_id']], 'layer': voices[event['voice_id']],
            'place': row['placement'], 'type': 'piano-hand-return' if row['is_return'] else 'piano-hand',
            'corresp': '#' + row['group_id']}, row['text'])
