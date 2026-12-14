"""Bounded display allocation over unchanged ensemble source owners.

This is a pure mapping contract shared by planning and independent readers.
It does not generate pitches, rewrite source events, or infer players from ink.
"""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json

from .ensemble_context import normalize_display, selection, effective_instrument, require


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def view_id(display):
    return 'ensemble_' + digest(normalize_display(display))[:12]


def is_view(identity):
    import re
    return type(identity) is str and re.fullmatch(r'ensemble_[0-9a-f]{12}', identity) is not None


def normalize_views(value, context):
    require(context is not None and type(value) is list and 1<=len(value)<=2, 'DISPLAY_VIEW_COUNT')
    rows=[normalize_display(row) for row in value]
    require(len({view_id(row) for row in rows})==len(rows), 'DISPLAY_DUPLICATE_VIEW')
    return rows


def q(value):
    return Fraction(**value) if type(value) is dict else Fraction(*value)


def _events(graph, voice, start, end):
    return sorted((e for e in graph['events'] if e['voice_id']==voice and start<=e['measure_index']<=end),
        key=lambda e:(e['measure_index'], q(e['onset'])))


def _event_shape(e, pitch=False):
    shape=[e['measure_index'],e['onset'],e['duration'],e['notated_duration'], e['kind']]
    if pitch:shape.append([(n['written_pitch'],n['sounding_midi'],n.get('accidental_display','auto')) for n in e['notes']])
    return shape


def _attachments(graph, events):
    positions={e['event_id']:i for i,e in enumerate(events)}
    notes={n['note_id']:(i,j) for i,e in enumerate(events) for j,n in enumerate(e['notes'])}
    result=[]
    for collection in ('relations','notation_controls'):
        for r in graph.get(collection,()):
            members=r.get('event_ids',())
            if not set(members)&positions.keys():continue
            # A relation crossing the allocation window cannot be merged from
            # a locally identical prefix. Keep its original staff instead.
            if not set(members)<=positions.keys():return None
            result.append({k:([positions[x] for x in v] if k=='event_ids' else
                [notes[x] for x in v] if k=='note_ids' else v) for k,v in r.items()
                if k not in {'relation_id','control_id','voice_id','staff_id','semantic_staff_id','part_id'}})
    if any(g['anchor_event_id'] in positions for g in graph.get('grace_groups',())):return None
    return result


def compatibility(graph, voices, start, end):
    context=selection(graph);by_voice={v['voice_id']:v for v in graph['voices']}
    reasons=[];left,right=[_events(graph,v,start,end) for v in voices]
    owners=[by_voice[v] for v in voices]
    for m in range(start,end+1):
        active=[effective_instrument(context,v['part_id'],m) for v in owners]
        if any(active[0][k]!=active[1][k] for k in ('instrument_id','transposition_semitones','transposition_diatonic')):
            reasons.append('INCOMPATIBLE_INSTRUMENT')
        for onset in {q(s['onset']) for s in graph['state_timeline'] if s['measure_index']==m} | {Fraction(0)}:
            states=[max((s for s in graph['state_timeline'] if s['staff_id']==v['semantic_staff_id']
                and (s['measure_index'],q(s['onset']))<=(m,onset)),key=lambda s:(s['measure_index'],q(s['onset']))) for v in owners]
            axes=('clef_shape','clef_line','key_fifths','transposition_semitones','transposition_diatonic',
                'meter_count','meter_unit','beat_groups')
            if any(states[0].get(k)!=states[1].get(k) for k in axes):reasons.append('INCOMPATIBLE_STATE')
    local_ids = {e['event_id'] for e in (*left, *right)}
    if any(c.get('occurrence') and local_ids.intersection(c['event_ids']) for c in graph.get('notation_controls', ())):
        # Boundary/editorial occurrences have their own exact native anchor
        # contract. Keep those surfaces separate rather than overwrite it
        # with a plural corresp attribute.
        reasons.append('INDEPENDENT_OCCURRENCE_ATTACHMENT')
    techniques=graph.get('instrument_techniques') or {}
    if any(start<=s['anchor']['measure_index']<=end and s['anchor']['part_id'] in {v['part_id'] for v in owners}
            for s in techniques.get('states',())):reasons.append('TECHNIQUE_BOUNDARY')
    for v in owners:
        if any(e['display_staff_id']!=v['semantic_staff_id'] for e in _events(graph,v['voice_id'],start,end)):
            reasons.append('CROSS_STAFF_SOURCE')
    same_rhythm=[_event_shape(e) for e in left]==[_event_shape(e) for e in right]
    attachments=[_attachments(graph,rows) for rows in (left,right)]
    mergeable=(same_rhythm and attachments[0] is not None and attachments[0]==attachments[1])
    # A different expression stays in its own voice; it is never silently
    # merged merely because both noteheads currently overlap.
    same_music=mergeable and [_event_shape(e,True) for e in left]==[_event_shape(e,True) for e in right]
    if reasons:return 'separate',sorted(set(reasons))
    if same_music:return 'a2',[]
    if mergeable:return 'shared_stem',[]
    if any(r['kind']=='tuplet' for r in graph.get('relations',()) if set(r['event_ids']) & {e['event_id'] for e in (*left,*right)}):
        return 'separate',['INDEPENDENT_TUPLET_OR_ATTACHMENT']
    return 'two_voice',[]


def _preserve_span_staff(graph, plans, *, automatic):
    """Keep a source span on one routed surface without changing its music.

    A locally legal two-voice phrase can move the follower to another staff
    halfway through a tie or other span. The current native carrier contract
    cannot represent that transition. Only automatic phrases may fall back to
    their original surfaces; declared modes fail rather than silently change.
    """
    voices={v['voice_id']:v for v in graph['voices']}
    events={e['event_id']:e for e in graph['events']}
    spans=[]
    for row in (*graph.get('relations',()), *graph.get('notation_controls',())):
        members=[events[i] for i in row.get('event_ids',())]
        if len(members)<2:continue
        # Cross-voice relations retain their existing contract. This routing
        # constraint is for one actual source voice, not a guessed ink owner.
        ids={e['voice_id'] for e in members}
        if len(ids)!=1:continue
        start=min(e['measure_index'] for e in members)
        end=max(e['measure_index'] for e in members)
        if start<end:spans.append((next(iter(ids)),start,end))
    while True:
        changed=set()
        for voice,start,end in spans:
            original=voices[voice]['semantic_staff_id']
            routes=[];moved=set()
            for measure in range(start,end+1):
                staff=original
                for index,plan in enumerate(plans):
                    if (plan['mode']!='separate' and voice in plan['voice_ids']
                            and plan['start_measure']<=measure<=plan['end_measure']):
                        staff=voices[plan['voice_ids'][0]]['semantic_staff_id']
                        if staff!=original:moved.add(index)
                routes.append(staff)
            if len(set(routes))>1:
                require(automatic,'DECLARED_CONDENSING_SPAN_STAFF_TRANSITION')
                changed.update(moved)
        if not changed:return
        # Every pass removes at least one remapping, so closure is bounded by
        # the finite phrase list. A newly exposed neighbouring span is checked
        # on the next pass, without changing boundaries, notes, ties or IDs.
        for index in sorted(changed):
            plan=plans[index]
            plan['mode']='separate'
            plan['reasons']=sorted(set((*plan['reasons'],'SOURCE_SPAN_STAFF_CONTINUITY')))


def allocate(graph, display):
    """Reconstruct a finite phrase schedule and all print-to-source references."""
    display=normalize_display(display);context=selection(graph)
    require(context is not None,'DISPLAY_CONTEXT_REQUIRED')
    voices={v['voice_id']:v for v in graph['voices']};count=len(graph['measures'])
    plans=[];grouped_parts=set()
    for group in display['groups']:
        grouped_parts.update(group['part_ids'])
        pairs=[[v['voice_id'] for v in graph['voices'] if v['part_id']==part] for part in group['part_ids']]
        require(all(len(v)==1 for v in pairs),'CONDENSE_INDIVIDUAL_VOICES')
        ids=[v[0] for v in pairs]
        require(all(b<=count for b in group['boundaries']),'DISPLAY_PHRASE_BOUNDS')
        for i,start in enumerate(group['boundaries']):
            end=(group['boundaries'][i+1]-1) if i+1<len(group['boundaries']) else count
            automatic,reasons=compatibility(graph,ids,start,end)
            mode=automatic if display['selection']=='bounded_auto' else group['modes'][i]
            require(mode=='separate' or mode==automatic or mode=='two_voice' and automatic in {'a2','shared_stem','two_voice'},
                'DECLARED_CONDENSING_INCOMPATIBLE')
            plans.append({'start_measure':start,'end_measure':end,'voice_ids':ids,'mode':mode,'reasons':reasons})
    if display['section_mode']=='shared':
        for player in context['players']:
            if player['kind']!='section':continue
            require(player['part_id'] not in grouped_parts,'SECTION_PAIR_AUTHORITY')
            ids=[v['voice_id'] for v in graph['voices'] if v['part_id']==player['part_id']]
            # Section subgroups keep independent layers, including their
            # unison return. Players are not inferred from display layers.
            plans.append({'start_measure':1,'end_measure':count,'voice_ids':ids,
                'mode':'two_voice','reasons':['DECLARED_SECTION_SUBGROUPS']})
    _preserve_span_staff(graph,plans,automatic=display['selection']=='bounded_auto')
    bindings=[];carriers=[];aliases=[]
    for m in range(1,count+1):
        local={v:{'voice_id':v,'display_staff_id':row['semantic_staff_id'],'layer_number':row['number'],
            'stem_direction':row['stem_direction'],'lyric_verse_offset':0} for v,row in voices.items()}
        for p in plans:
            if not p['start_measure']<=m<=p['end_measure'] or p['mode']=='separate':continue
            ids=p['voice_ids'];staff=voices[ids[0]]['semantic_staff_id']
            for i,v in enumerate(ids):
                local[v].update(display_staff_id=staff,layer_number=(i+1 if p['mode']=='two_voice' else 1),
                    stem_direction=('up' if i==0 else 'down') if p['mode']=='two_voice' else 'auto')
            if p['mode'] in {'a2','shared_stem'}:
                rows=[_events(graph,v,m,m) for v in ids]
                for left,right in zip(*rows,strict=True):
                    note_groups=[]
                    for e in (left,right):
                        for n in e['notes']:
                            found=next((g for g in note_groups if g['pitch']==n['written_pitch']),None)
                            if found is None:
                                note_groups.append({'carrier_id':n['note_id'],'pitch':n['written_pitch'],'note_ids':[n['note_id']]})
                            else:found['note_ids'].append(n['note_id'])
                    identity=left['event_id'] if p['mode']=='a2' or left['kind'] in {'rest','mrest'} else 'ensemble_chord_'+digest([left['event_id'],right['event_id']])[:16]
                    carriers.append({'measure_index':m,'mode':p['mode'],'carrier_id':identity,
                        'event_ids':[left['event_id'],right['event_id']],'notes':note_groups,
                        'display_staff_id':staff,'layer_number':1})
                for collection,key in (('relations','relation_id'),('notation_controls','control_id')):
                    leader=_events(graph,ids[0],p['start_measure'],p['end_measure'])
                    follower=_events(graph,ids[1],p['start_measure'],p['end_measure'])
                    position={e['event_id']:i for i,e in enumerate(leader)}
                    other={e['event_id']:i for i,e in enumerate(follower)}
                    def signature(r,lookup):
                        if not set(r.get('event_ids',()))<=lookup.keys():return None
                        return (r['kind'],r.get('value'),[lookup[e] for e in r.get('event_ids',())])
                    originals=[r for r in graph.get(collection,()) if r.get('event_ids') and set(r['event_ids'])<=position.keys()]
                    for r in graph.get(collection,()):
                        if not r.get('event_ids') or not set(r['event_ids'])<=other.keys():continue
                        matches=[a for a in originals if signature(a,position)==signature(r,other)]
                        require(len(matches)==1,'MERGED_RELATION_OWNER')
                        row={'carrier_id':matches[0][key],'source_ids':[matches[0][key],r[key]]}
                        if row not in aliases:aliases.append(row)
        bindings.append({'measure_index':m,'voice_bindings':list(local.values())})
    return {'policy_id':display['policy_id'],'selection':deepcopy(display),'phrases':plans,
        'measures':bindings,'carriers':carriers,'relation_carriers':aliases}


def selected(graph):
    return (graph.get('view_projection') or {}).get('ensemble_display')


def bindings_at(graph, measure):
    plan=selected(graph)
    return ({r['voice_id']:r for r in plan['measures'][measure-1]['voice_bindings']} if plan else None)


def span_reference_staff(graph, voice_id, measures):
    """Source-bound surface reference, not an assertion of native ink ownership."""
    if selected(graph) is None:
        return None
    rows=[bindings_at(graph,m) for m in measures]
    require(bool(rows) and all(voice_id in r for r in rows),'SPAN_REFERENCE_VOICE')
    owners={r[voice_id]['display_staff_id'] for r in rows}
    require(len(owners)==1,'SPAN_REFERENCE_AMBIGUOUS_DISPLAY_STAFF')
    return next(iter(owners))


def carrier_maps(graph):
    plan=selected(graph)
    events={};notes={};relations={}
    if plan:
        for r in plan['carriers']:
            events.update((e,r) for e in r['event_ids'])
            for n in r['notes']:notes.update((identity,n) for identity in n['note_ids'])
        for r in plan['relation_carriers']:relations.update((i,r) for i in r['source_ids'])
    return events,notes,relations


def control_binding(graph, control):
    """Physical carrier facts, separate from the unchanged source control.

    The exact allocation is replayed by the portable view validator. A source
    control row is never replaced by this print-only projection.
    """
    if selected(graph) is None:
        return None
    emap, nmap, rmap = carrier_maps(graph)
    events = {e['event_id']: e for e in graph['events']}
    first = events[control['event_ids'][0]]
    binding = bindings_at(graph, first['measure_index'])[first['voice_id']]
    alias = rmap.get(control['control_id'])
    mapped_events = [emap[i]['carrier_id'] if i in emap else i for i in control['event_ids']]
    mapped_notes = [nmap[i]['carrier_id'] if i in nmap else i for i in control['note_ids']]
    chord = first['kind'] == 'chord' or (
        first['event_id'] in emap and emap[first['event_id']]['mode'] == 'shared_stem' and bool(first['notes']))
    attachment = ('chord_leaf' if chord else 'note') if mapped_notes else ('chord' if chord else 'event')
    return {'carrier_id': alias['carrier_id'] if alias else control['control_id'],
        'source_control_ids': list(alias['source_ids']) if alias else [control['control_id']],
        'event_ids': mapped_events, 'note_ids': mapped_notes,
        'display_staff_id': binding['display_staff_id'], 'layer_number': binding['layer_number'],
        'attachment': {'kind': attachment, 'anchor_ids': mapped_notes or mapped_events}}


def system_topology(graph, numbers):
    """Expected physical staves, including source-bound empty-staff omission.

    A routed staff is kept when any event sounds or a reference/span/control
    needs its surface. The first original staff survives a wholly silent
    system. Empty source rests retain their IDs and get no invented geometry.
    """
    plan=selected(graph)
    if plan is None:return {'staff_ids':[s['staff_id'] for s in graph['staves']], 'omitted_event_ids':[]}
    local=[e for e in graph['events'] if e['measure_index'] in numbers]
    bindings={m:bindings_at(graph,m) for m in numbers}
    routed=lambda e:bindings[e['measure_index']][e['voice_id']]['display_staff_id']
    candidates={routed(e) for e in local}
    keep=set(candidates)
    if plan['selection']['hide_empty']:
        keep={routed(e) for e in local if e['kind'] not in {'rest','mrest'}}
        events={e['event_id']:e for e in graph['events']}
        for r in (*graph['relations'],*graph.get('notation_controls',())):
            members=[events[i] for i in r.get('event_ids',())]
            if members and min(e['measure_index'] for e in members)<=max(numbers) and max(e['measure_index'] for e in members)>=min(numbers):
                for e in members:
                    m=max(min(numbers),min(max(numbers),e['measure_index']))
                    keep.add(bindings[m][e['voice_id']]['display_staff_id'])
        for control in graph.get('time_controls',()):
            if control['anchor']['measure_index'] in numbers:keep.add(control['anchor']['staff_id'])
        # These existing optional overlays carry ink even over body rests.
        for row in ((graph.get('view_projection') or {}).get('cue_overlay') or {}).get('windows',()):
            if row['start_measure']<=max(numbers) and row['end_measure']>=min(numbers):
                keep.update(s['staff_id'] for s in graph['staves'] if s['part_id']==row['target_part_id'])
        if graph.get('ossia_plan') is not None:keep.update(candidates)
        if not keep:keep.add(next(s['staff_id'] for s in graph['staves'] if s['staff_id'] in candidates))
    omitted=[e['event_id'] for e in local if routed(e) not in keep]
    require(all(e['kind'] in {'rest','mrest'} for e in local if e['event_id'] in omitted),'EMPTY_STAFF_SOUNDS')
    return {'staff_ids':[s['staff_id'] for s in graph['staves'] if s['staff_id'] in keep],
        'omitted_event_ids':omitted}


def labels(graph):
    plan=selected(graph)
    if plan is None:return []
    return [{'label_id':f"ensemble_mode_{p['start_measure']}_{p['voice_ids'][0]}",
        'mode':p['mode'],'voice_ids':p['voice_ids'],'measure_index':p['start_measure'],
        'display_staff_id':bindings_at(graph,p['start_measure'])[p['voice_ids'][0]]['display_staff_id'],
        'text':'a2' if p['mode']=='a2' else '1. / 2.' if p['mode']=='two_voice' else '1. + 2.'}
        for p in plan['phrases'] if p['mode']!='separate']
