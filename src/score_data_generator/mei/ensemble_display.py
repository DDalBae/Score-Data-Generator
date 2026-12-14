"""Apply an explicit many-owner print allocation to the common MEI tree.

All leaves originate in the ordinary EventWriter. This pass only combines
compatible carriers, retains their source references and routes display layers.
"""
from copy import deepcopy

from score_data_generator.notation.ensemble_display import selected, carrier_maps, bindings_at, system_topology


def apply(root,score,engraving,node):
    graph=score.as_mapping();plan=selected(graph)
    if plan is None:return
    from score_data_generator.dataset.ensemble_display import validate_projection
    validate_projection(graph)
    events={e['event_id']:e for e in graph['events']}
    voices={v['voice_id']:v for v in graph['voices']}
    numbers={s['staff_id']:s['number'] for s in graph['staves']}
    eventmap,notemap,relationmap=carrier_maps(graph)
    layout=engraving.as_mapping() if hasattr(engraving,'as_mapping') else engraving
    visible={m:set(system_topology(graph,s['measure_numbers'])['staff_ids'])
        for s in layout['systems'] for m in s['measure_numbers']}
    ids={n.get('xml:id'):n for n in root.iter() if n.get('xml:id')}
    parents={c:p for p in root.iter() for c in p}
    # References are mapped only after each corresponding carrier is proven
    # present. Shared stems have a true chord container with original leaves.
    mapping={identity:r['carrier_id'] for identity,r in notemap.items()}
    mapping.update((identity,r['carrier_id']) for identity,r in eventmap.items())
    mapping.update((identity,r['carrier_id']) for identity,r in relationmap.items())
    for row in plan['carriers']:
        left,right=[events[x] for x in row['event_ids']]
        left_id=left['notes'][0]['note_id'] if left['kind']=='note' else left['event_id']
        right_id=right['notes'][0]['note_id'] if right['kind']=='note' else right['event_id']
        a,b=ids.get(left_id),ids.get(right_id)
        if a is None or b is None:raise ValueError('ENSEMBLE_MEI_MISSING_MERGE_SOURCE')
        if row['mode']=='shared_stem' and left['notes']:
            container=node(parents[a],'chord',row['carrier_id'],{
                **{k:a.get(k) for k in ('dur','dots','breaksec')},
                'corresp':' '.join('#'+x for x in row['event_ids'])})
            # Restore the original chronological position in its beam/layer.
            parent=parents[a];parent.remove(container);parent.insert(list(parent).index(a),container)
            for leaf in row['notes']:
                original=ids[leaf['carrier_id']]
                copied=deepcopy(original)
                for attr in ('dur','dots','breaksec','stem.dir','staff'):copied.attrib.pop(attr,None)
                copied.set('corresp',' '.join('#'+x for x in leaf['note_ids']))
                container.append(copied)
            parent.remove(a)
        else:
            a.set('corresp',' '.join('#'+x for x in row['event_ids']))
            for leaf in row['notes']:
                ids[leaf['carrier_id']].set('corresp',' '.join('#'+x for x in leaf['note_ids']))
        parents[b].remove(b)
    original_ids = ids
    ids = {n.get('xml:id'):n for n in root.iter() if n.get('xml:id')}
    parents = {c:p for p in root.iter() for c in p}
    controls = {c['control_id']: c for c in graph.get('notation_controls', ())}
    # Identical expressions/grouping become one carrier, never two
    # coincident drawings. Nonidentical expressions have separate voices.
    for row in plan['relation_carriers']:
        primary=ids.get(row['carrier_id'])
        if primary is None:raise ValueError('ENSEMBLE_MEI_RELATION_CARRIER')
        primary.set('corresp',' '.join('#'+x for x in row['source_ids']))
        control = controls.get(row['carrier_id'])
        if control is not None and control['kind'] == 'articulation' and not control['note_ids']:
            event = eventmap.get(control['event_ids'][0])
            if event and event['mode'] == 'shared_stem' and event['notes']:
                # Event-wide articulation belongs to the shared chord once;
                # copying a note subtree must not duplicate its glyph.
                parents[primary].remove(primary)
                ids[event['carrier_id']].append(primary)
        for identity in row['source_ids'][1:]:
            other=ids.get(identity)
            if identity not in original_ids:raise ValueError('ENSEMBLE_MEI_RELATION_SOURCE')
            if other is not None and other in list(parents[other]):
                parents[other].remove(other)
    # Use stable original staff numbers. Native condense hides empty layers;
    # no source rest is removed and no staff-number-to-player inference occurs.
    for measure in root.iter('measure'):
        m=int(measure.get('n'));bindings=bindings_at(graph,m)
        staffs={int(s.get('n')):s for s in measure.findall('staff')}
        layers={v:list(staffs[numbers[r['semantic_staff_id']]].findall('layer'))[0]
            for v,r in voices.items()}
        for voice,binding in bindings.items():
            layer=layers[voice];original=staffs[numbers[voices[voice]['semantic_staff_id']]]
            target=staffs[numbers[binding['display_staff_id']]]
            if any(p['mode'] in {'a2','shared_stem'} and p['start_measure']<=m<=p['end_measure']
                    and voice in p['voice_ids'][1:] for p in plan['phrases']):
                original.remove(layer)
                continue
            layer.set('n',str(binding['layer_number']))
            for element in layer.iter():
                if element.tag in {'note','chord'} and ('dur' in element.attrib or element.tag=='chord'):
                    if binding['stem_direction'] in {'up','down'}:element.set('stem.dir',binding['stem_direction'])
                    else:element.attrib.pop('stem.dir',None)
            if original is not target:
                original.remove(layer);target.append(layer)
        # Route explicit annotations using their source owner, not proximity.
        controls={r.get('control_id',r.get('relation_id')):r for r in (*graph['relations'],*graph.get('notation_controls',()))}
        for element in measure:
            control=controls.get(element.get('xml:id'))
            if control is not None and control.get('voice_id') in bindings:
                binding=bindings[control['voice_id']]
                if 'staff' in element.attrib:element.set('staff',str(numbers[binding['display_staff_id']]))
                if 'layer' in element.attrib:element.set('layer',str(binding['layer_number']))
        for p in plan['phrases']:
            if p['start_measure']!=m or p['mode']=='separate':continue
            staff=numbers[bindings[p['voice_ids'][0]]['display_staff_id']]
            text='a2' if p['mode']=='a2' else '1. / 2.' if p['mode']=='two_voice' else '1. + 2.'
            node(measure,'dir',f"ensemble_mode_{m}_{p['voice_ids'][0]}",
                {'staff':staff,'tstamp':1,'place':'above','type':'ensemble_display_mode'},text)
        # Native first-system auto-condensing can retain an empty staff's
        # lines. Declare the exact source-bound print surfaces, as with the
        # existing partial auxiliary-staff path; source rests remain intact.
        for identity,number in numbers.items():
            if identity not in visible[m]:
                staffs[number].set('visible','false')
            elif not staffs[number].findall('layer'):
                # This system needs the surface for a later measure, but its
                # current events share another staff's carrier. A native
                # measure space preserves the header at the system start;
                # it is neither a source rest nor a second performed event.
                stem=f'ensemble_surface_space_{score.score_id}_{m}_{number}'
                layer=node(staffs[number],'layer',stem+'_layer',{'n':1})
                node(layer,'mSpace',stem,{'type':'ensemble-display-spacer'})
    for element in root.iter():
        control=controls.get(element.get('xml:id'))
        anchors = None
        if control is not None:
            source_anchors = control.get('note_ids') or control.get('event_ids')
            selected_map = notemap if control.get('note_ids') else eventmap
            anchors = [selected_map[i]['carrier_id'] if i in selected_map else i for i in source_anchors]
        for attr in ('startid','endid','plist'):
            if attr in element.attrib:
                if anchors and attr in {'startid', 'endid'}:
                    element.set(attr, '#'+anchors[0 if attr=='startid' else -1])
                else:
                    lookup = notemap if attr == 'plist' else None
                    element.set(attr,' '.join('#'+(lookup[x.removeprefix('#')]['carrier_id']
                        if lookup and x.removeprefix('#') in lookup else
                        mapping.get(x.removeprefix('#'),x.removeprefix('#')))
                        for x in element.get(attr).split()))
    # Explicit print context authorizes native removal only for its unused
    # source staves. Actual systems/surfaces are independently joined later.
    states={s['state_id']:s for s in graph['state_timeline']}
    for staff in root.iter('staffDef'):
        staff.set('optimize','true')
        state=states[staff.get('xml:id')]
        staff.set('visible','true' if state['staff_id'] in visible[state['measure_index']] else 'false')
    # Measure-level visibility does not suppress first-system group labels in
    # the native provider. Staff definitions carry the same print selection.
    # Later surface-only changes are separate from semantic state changes.
    parents={c:p for p in root.iter() for c in p}
    measures={int(m.get('n')):m for m in root.iter('measure')}
    prior=visible[1]
    for system in layout['systems'][1:]:
        start=system['measure_numbers'][0];current=visible[start]
        changed=[s for s in graph['staves'] if (s['staff_id'] in prior)!=(s['staff_id'] in current)]
        if changed:
            measure=measures[start];parent=parents[measure]
            definition=node(parent,'scoreDef',f"ensemble_surface_{score.score_id}_{start}",
                {'type':'ensemble-display-surface'})
            parent.remove(definition);parent.insert(list(parent).index(measure),definition)
            group=node(definition,'staffGrp',None,{})
            for staff in changed:
                attrs={'n':staff['number'], 'visible':'true' if staff['staff_id'] in current else 'false'}
                if staff['staff_id'] in current:
                    # A previously hidden surface must acquire its actual
                    # header at this system, even if its first measure's
                    # events are represented on another condensed staff.
                    # This is a display restatement, never a new source state.
                    from score_data_generator.core.notation import active_state
                    state=active_state(score,staff['staff_id'],start)
                    attrs.update({'clef.shape':state.clef_shape,'clef.line':state.clef_line})
                    if state.clef_shape!='perc':
                        attrs['key.sig']=str(abs(state.key_fifths))+('s' if state.key_fifths>0 else 'f') if state.key_fifths else '0'
                node(group,'staffDef',None,attrs)
        prior=current
