"""Normalize sequential held notation in the existing common MEI tree."""
from score_data_generator.notation.sustain_carriers import allocate, carrier_maps


def apply(root, score, engraving):
    plan = allocate(score, engraving)
    if not plan['carriers']:
        return
    emap, nmap = carrier_maps(plan)
    ids = {n.get('xml:id'): n for n in root.iter() if n.get('xml:id')}
    parents = {c:p for p in root.iter() for c in p}
    events = {e.event_id:e for e in score.events}
    tab = getattr(getattr(score.musical, 'tablature', None), 'view_kind', None) == 'tablature'
    represented = set(plan['represented_relation_ids'])
    # Unwrap exactly those beam containers whose every leaf becomes one hold.
    for identity in represented:
        node = ids.get(identity)
        if node is None:
            raise ValueError('SUSTAIN_MEI_SOURCE_RELATION_MISSING')
        parent = parents[node]
        position = list(parent).index(node)
        parent.remove(node)
        if node.tag == 'beam':
            for offset, child in enumerate(list(node)):
                parent.insert(position+offset, child)
                parents[child] = parent
        elif node.tag != 'tie':
            raise ValueError('SUSTAIN_MEI_UNSUPPORTED_REPRESENTATION')
    for row in plan['carriers']:
        identity = row['carrier_id']
        node = ids[identity + '_tab_group' if tab else identity]
        notation = row['notated_duration']
        if row['mode'] == 'whole_measure_rest':
            # Do not absorb any grouping, directive or layer change into
            # the measure rest, even if the parent event IDs look valid.
            members = [ids[i] for i in row['event_ids']]
            parent = parents[node]
            start = list(parent).index(node)
            if (parent.tag != 'layer' or list(parent)[start:start+len(members)] != members
                    or any(e.tag != 'rest' or len(e) or set(e.attrib) - {'xml:id', 'dur', 'dots'}
                           for e in members)):
                raise ValueError('MEASURE_REST_UNCLAIMED_CARRIERS_REQUIRED')
            node.tag = 'mRest'
            node.attrib.pop('dur')
            node.attrib.pop('dots', None)
        else:
            node.set('dur', str(notation['base']))
            node.attrib.pop('dots', None)
            node.attrib.pop('breaksec', None)
            if notation['dots']:node.set('dots', str(notation['dots']))
        node.set('corresp', ' '.join('#'+i for i in row['event_ids']))
        for leaf in row['notes']:
            ids[leaf['carrier_id']].set('corresp', ' '.join('#'+i for i in leaf['note_ids']))
        for other in row['event_ids'][1:]:
            removed = ids[other + '_tab_group' if tab else other]
            parents[removed].remove(removed)
    # Every surviving source relation keeps its ID, but points at its actual
    # print leaf. Internal ties are accounted for by the typed allocation.
    for node in root.iter():
        for name in ('startid','endid','plist'):
            if name not in node.attrib:continue
            mapped = []
            for ref in node.get(name).split():
                identity = ref.removeprefix('#')
                owner = nmap.get(identity) or emap.get(identity)
                mapped.append('#'+(owner['carrier_id'] if owner else identity))
            node.set(name, ' '.join(mapped))
