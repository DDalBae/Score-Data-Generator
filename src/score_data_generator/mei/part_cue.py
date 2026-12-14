"""Native reference layers over a validated resting part, without music events."""
def overlay(source):
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    return (source.get('view_projection') or {}).get('cue_overlay')


def apply_cue_layers(root, score, node):
    plan = overlay(score)
    if plan is None:
        return
    from score_data_generator.notation.part_cue_overlay import validate_view
    from score_data_generator.notation.score_display import staff_numbers
    validate_view(score.as_mapping())
    number = staff_numbers(score.as_mapping())[plan['target_staff_id']]
    measures = {item.get('xml:id'): item for item in root.iter('measure')}
    target_ids = {identity for window in plan['windows'] for identity in window['target_rest_event_ids']}
    from score_data_generator.notation.part_cue_overlay import multi_page_context
    metric_rest_lane = multi_page_context(score.as_mapping())
    for item in root.iter():
        if (item.tag == 'mRest' or item.tag == 'rest' and metric_rest_lane) and item.get('xml:id') in target_ids:
            # A separate full-size lower voice remains real, printed silence.
            item.set('loc', '0')
    for window in plan['windows']:
        groups = {row['cue_relation_id']: row for row in window['relations'] if row['kind'] == 'beam'}
        breaks = {row['after_event_id']: row['remaining_levels']
            for group in groups.values() for row in group['breaks']}
        for measure_number in range(window['start_measure'], window['end_measure'] + 1):
            events = [event for event in window['events'] if event['measure_index'] == measure_number]
            if not events:
                raise ValueError('CUE_MEI_EMPTY_MEASURE')
            measure = measures[events[0]['measure_id']]
            staffs = [item for item in measure if item.tag == 'staff' and item.get('n') == str(number)]
            if len(staffs) != 1:
                raise ValueError('CUE_MEI_TARGET_STAFF')
            layer = node(staffs[0], 'layer', f"{window['cue_id']}_m{measure_number:03d}_layer",
                {'n': plan['cue_layer_number'], 'type': 'part-cue', 'corresp': '#' + window['cue_id']})
            cursor = 0
            while cursor < len(events):
                event = events[cursor]
                group = groups.get(event['cue_beam_id'])
                destination = layer
                members = [event]
                if group is not None:
                    members = events[cursor:cursor + len(group['event_ids'])]
                    if [row['cue_event_id'] for row in members] != group['event_ids']:
                        raise ValueError('CUE_MEI_BEAM_MEMBERSHIP')
                    destination = node(layer, 'beam', group['cue_relation_id'],
                        {'type': 'part-cue', 'corresp': '#' + group['donor_relation_id']})
                for member in members:
                    _event(destination, member, breaks, node)
                cursor += len(members)
        first = window['events'][0]
        node(measures[first['measure_id']], 'dir', window['cue_id'] + '_label',
            {'startid': '#' + first['cue_event_id'], 'staff': number, 'layer': plan['cue_layer_number'],
             'place': 'above', 'type': 'part-cue-label', 'corresp': '#' + window['donor_part_id']},
            text=window['label'])
        by_id = {event['cue_event_id']: event for event in window['events']}
        for relation in window['relations']:
            if relation['kind'] != 'tie':
                continue
            first = by_id[relation['event_ids'][0]]
            node(measures[first['measure_id']], 'tie', relation['cue_relation_id'],
                {'startid': '#' + relation['note_ids'][0], 'endid': '#' + relation['note_ids'][-1],
                 'staff': number, 'layer': plan['cue_layer_number'], 'type': 'part-cue',
                 'corresp': '#' + relation['donor_relation_id']})


def _event(parent, event, breaks, node):
    notation = event['notated_duration']
    attrs = {'cue': 'true', 'type': 'part-cue', 'corresp': '#' + event['donor_event_id']}
    if event['kind'] != 'mrest':
        attrs.update(dur=notation['base'], dots=notation['dots'] or None)
    if event['kind'] == 'note':
        if len(event['notes']) != 1 or event['notes'][0]['cue_note_id'] != event['cue_event_id']:
            raise ValueError('CUE_MEI_SINGLE_NATIVE_ALIAS')
        note = event['notes'][0]
        pitch = note['written_pitch']
        attrs.update(pname=pitch['step'], oct=pitch['octave'], accid=note['visible_accidental'])
        attrs['accid.ges'] = {-2: 'ff', -1: 'f', 0: 'n', 1: 's', 2: 'ss'}[pitch['alter']]
        attrs['stem.dir'] = 'up'
        attrs['breaksec'] = breaks.get(event['cue_event_id'])
        node(parent, 'note', note['cue_note_id'], attrs)
    elif event['kind'] in {'rest', 'mrest'}:
        # A cue rest is an actual donor rest, not a synthetic pitch carrier.
        attrs['loc'] = '8'
        node(parent, 'mRest' if event['kind'] == 'mrest' else 'rest', event['cue_event_id'], attrs)
    else:
        raise ValueError('CUE_MEI_EVENT_KIND')
