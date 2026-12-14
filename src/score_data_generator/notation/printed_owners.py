"""Body and explicitly printed alternative owners for common geometry consumers.

This read-only index never adds alternative events to performed body music.
IDs, original staff and window/alternative lineage remain explicit. No renderer,
composer or persisted validation receipt supplies this source authority.
"""
from .ossia import printed_windows
from .score_display import display_staves


def tables(source):
    events = {e['event_id']: e for e in source['events']}
    notes = {n['note_id']: (e, None) for e in events.values() for n in e['notes']}
    for g in source.get('grace_groups', ()):
        notes.update({n['note_id']: (events[g['anchor_event_id']], g['group_id']) for n in g['notes']})
    relations = {r['relation_id']: r for r in source['relations']}
    staves = {s['staff_id']: dict(s) for s in display_staves(source)}
    auxiliary = {}
    for row in printed_windows(source):
        local = {s['host_staff_id']: s for s in row['staves']}
        lineage = dict(window_id=row['window']['window_id'], alternative_id=row['alternative']['alternative_id'])
        for s in local.values():
            staves[s['display_staff_id']] = {**s, 'staff_id': s['display_staff_id'],
                'scale': row['scale'], **lineage}
        for original in row['alternative']['events']:
            event = {**original, 'display_staff_id': local[original['display_staff_id']]['display_staff_id']}
            identity = event['event_id']
            if identity in events:
                raise ValueError('PRINTED_OWNER_DUPLICATE_EVENT')
            events[identity] = event
            auxiliary[identity] = {**lineage, 'host_staff_id': original['semantic_staff_id']}
            for note in event['notes']:
                if note['note_id'] in notes:
                    raise ValueError('PRINTED_OWNER_DUPLICATE_NOTE')
                notes[note['note_id']] = (event, None)
                auxiliary[note['note_id']] = auxiliary[identity]
        for original in row['alternative']['relations']:
            identity = original['relation_id']
            if identity in relations:
                raise ValueError('PRINTED_OWNER_DUPLICATE_RELATION')
            relations[identity] = {**original, 'staff_id':
                local[original['staff_id']]['display_staff_id'] if original.get('staff_id') else None}
            auxiliary[identity] = lineage
    return events, notes, relations, staves, auxiliary


def motion_host(source, staff_id):
    """Move an auxiliary staff rigidly with its selected original host staff."""
    staves = tables(source)[3]
    if staff_id not in staves:
        raise ValueError('PRINTED_OWNER_UNKNOWN_STAFF')
    return staves[staff_id].get('host_staff_id', staff_id)
