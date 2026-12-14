"""Explicit TAB point symbols attached to the same native fret owner."""
PREFIX = 'tab-point-articulation-v1-'


def binding(graph, control):
    from .rule_sampling import selected
    from .instrumental_strategy import ALGORITHM as INSTRUMENTAL_ALGORITHM
    from .instrument_resources import ALGORITHM as RESOURCE_ALGORITHM
    structure = (graph.get('composition_strategy') or {}).get('algorithm') in {
        INSTRUMENTAL_ALGORITHM, RESOURCE_ALGORITHM}
    if (not (selected(graph.get('score_variation')) or structure) or
            (graph.get('tablature') or {}).get('view_kind') != 'tablature' or
            control['kind'] != 'articulation'):
        return None
    if len(control['event_ids']) != 1 or len(control['note_ids']) > 1:
        raise ValueError('TAB_POINT_PITCHED_OWNER_REQUIRED')
    event = next((e for e in graph['events'] if e['event_id'] == control['event_ids'][0]), None)
    if event is None or not event['notes']:
        raise ValueError('TAB_POINT_PITCHED_OWNER_REQUIRED')
    anchor = (control['note_ids'] or [event['notes'][0]['note_id']])[0]
    if anchor not in {n['note_id'] for n in event['notes']}:
        raise ValueError('TAB_POINT_LEAF_OWNER')
    return dict(anchor=anchor, event_id=event['event_id'], type=PREFIX+control['value'])


def actual(index, node, graph, control):
    selected = binding(graph, control)
    if selected is None or node.get('data-type') != selected['type']:
        return None
    if ('dir' not in node.get('class', '').split() or node.get('data-startid') != '#'+selected['anchor'] or
            node.get('data-corresp') != '#'+selected['event_id']):
        raise ValueError('ACTUAL_TAB_POINT_NATIVE_OWNER')
    leaves = [n for n in index.source_instances(selected['anchor'])
        if n.get('class') == 'note' and not index.hidden[n]]
    if len(leaves) != 1:
        raise ValueError('ACTUAL_TAB_POINT_NATIVE_FRET')
    group = index.ancestor(leaves[0], 'tabGrp')
    if group is None or group.get('data-id') != selected['event_id']+'_tab_group':
        raise ValueError('ACTUAL_TAB_POINT_GROUP')
    staff = next(s for s in graph['staves'] if s['staff_id']==control['staff_id'])
    voice = next(v for v in graph['voices'] if v['voice_id']==control['voice_id'])
    if (node.get('data-staff') != str(staff['number']) or
            node.get('data-layer') != str(voice['number']) or node.get('data-place') != control['placement']):
        raise ValueError('ACTUAL_TAB_POINT_STAFF_VOICE_PLACE')
    return dict(kind='chord_leaf' if control['note_ids'] else
        'chord' if len(next(e for e in graph['events'] if e['event_id']==selected['event_id'])['notes'])>1 else 'event',
        anchor_ids=control['note_ids'] or control['event_ids'])


EVENT_ANCHOR_POLICY = 'tab-event-control-anchor-v1'


def event_binding(graph, control):
    """Map event-owned directions to carriers actually emitted by TAB MEI.

    A chord has no native element with its semantic event ID. Its first
    source leaf is a time carrier, not a change from whole-event attachment.
    Explicit leaf targets and the historical single-note alias stay intact.
    This does not admit new musical targets or change any source control.
    """
    if (graph is None or (graph.get('tablature') or {}).get('view_kind') != 'tablature'
            or control['kind'] not in {'dynamic', 'hairpin'} or control['note_ids']
            or control.get('occurrence') is not None or control.get('span') is not None):
        return None
    identities = control['event_ids']
    if len(identities) != (1 if control['kind'] == 'dynamic' else 2):
        raise ValueError('TAB_EVENT_CONTROL_ENDPOINT_COUNT')
    events = {event['event_id']: event for event in graph['events']}
    anchors, classes = [], []
    for identity in identities:
        event = events.get(identity)
        if (event is None or event['voice_id'] != control['voice_id']
                or event['display_staff_id'] != control['staff_id']):
            raise ValueError('TAB_EVENT_CONTROL_SOURCE_OWNER')
        if event['kind'] in {'note', 'chord'}:
            leaves = [note['note_id'] for note in event['notes']]
            if not leaves or len(set(leaves)) != len(leaves):
                raise ValueError('TAB_EVENT_CONTROL_SOURCE_LEAVES')
            anchors.append(leaves[0]); classes.append('note')
        elif event['kind'] == 'rest' and not event['notes']:
            anchors.append(identity + '_tab_rest'); classes.append('rest')
        elif event['kind'] == 'mrest' and not event['notes']:
            anchors.append(identity); classes.append('mRest')
        else:
            raise ValueError('TAB_EVENT_CONTROL_SOURCE_CARRIER')
    if anchors == list(identities):
        return None
    return {'policy_id': EVENT_ANCHOR_POLICY, 'event_ids': list(identities),
        'anchor_ids': anchors, 'native_classes': classes}


def event_attributes(graph, control, selected):
    staff = next(s for s in graph['staves'] if s['staff_id'] == control['staff_id'])
    voice = next(v for v in graph['voices'] if v['voice_id'] == control['voice_id'])
    return {'type': selected['policy_id'],
        'corresp': ' '.join('#' + identity for identity in selected['event_ids']),
        'startid': '#' + selected['anchor_ids'][0],
        **({'endid': '#' + selected['anchor_ids'][-1]} if control['kind'] == 'hairpin' else {}),
        'staff': str(staff['number']), 'layer': str(voice['number']), 'place': control['placement']}


def actual_event(index, node, graph, control):
    """Bind actual native refs, leaf membership and staff to semantic endpoints.

    A hairpin continuation may have endpoints outside this page. Endpoints
    whose source measure is present still require their actual native leaf.
    The ordinary source/visual join independently checks all local events.
    """
    selected = event_binding(graph, control)
    if selected is None:
        return None
    attributes = event_attributes(graph, control, selected)
    actual_attributes = {key: node.get('data-' + key) for key in attributes}
    if actual_attributes != attributes:
        raise ValueError('ACTUAL_TAB_EVENT_CONTROL_ATTRIBUTES')
    events = {event['event_id']: event for event in graph['events']}
    measures = {int(n.get('data-n')) for n in index.elements
        if 'measure' in n.get('class', '').split() and n.get('data-n', '').isdigit()}
    for identity, anchor, native_class in zip(selected['event_ids'], selected['anchor_ids'],
            selected['native_classes'], strict=True):
        leaves = [n for n in index.source_instances(anchor)
            if native_class in n.get('class', '').split() and not index.hidden[n]]
        local = events[identity]['measure_index'] in measures or control['kind'] == 'dynamic'
        if (local and len(leaves) != 1) or len(leaves) > 1:
            raise ValueError('ACTUAL_TAB_EVENT_CONTROL_CARRIER')
        for leaf in leaves:
            if native_class == 'mRest':
                continue
            group = index.ancestor(leaf, 'tabGrp')
            if (group is None or group.get('data-id') != identity + '_tab_group'
                    or group.get('data-corresp') != '#' + identity):
                raise ValueError('ACTUAL_TAB_EVENT_CONTROL_GROUP')
    return {**selected, 'native_attributes': actual_attributes}
