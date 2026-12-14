"""Portable reconstruction of cross-bar rational leaves and tied carriers."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio
from .nested_tuplets import FIELDS


def validate_window(source,window,groups):
    prefixes={};end=Fraction(0)
    for m in source['measures']:
        prefixes[m['number']]=end;end+=_ratio(m['duration'])
    lengths={m['number']:_ratio(m['duration']) for m in source['measures']}
    start=prefixes[window['measure_index']]+Fraction(*window['onset'])
    finish=start+Fraction(*window['span'])
    require(start+Fraction(*window['span'])>prefixes[window['measure_index']]+lengths[window['measure_index']]
        and finish<=end,'RATIONAL_GLOBAL_WINDOW_BOUNDARY')
    absolute=lambda e:prefixes[e['measure_index']]+_ratio(e['onset'])
    rows=sorted((e for e in source['events'] if e['voice_id']==window['voice_id'] and start<=absolute(e)<finish),key=absolute)
    roots=[g for g in groups.values() if g.get('parent_tuplet_id') is None and g['event_ids']==[e['event_id'] for e in rows]]
    require(len(roots)==1 and rows,'RATIONAL_GLOBAL_ROOT')
    root=roots[0]['relation_id'];ordinal=0;cursor=start;position=0;used=set();owned={};logical=[];expected_ties=set()
    def visit(identity,parent,ratio,children,product,depth):
        nonlocal ordinal,cursor,position
        require(identity in groups and identity not in used and depth<=4,'RATIONAL_GLOBAL_TREE')
        used.add(identity);g=groups[identity]
        require(set(g)==FIELDS|{'logical_leaves'} and g['ratio']==ratio and g['parent_tuplet_id']==parent
            and g['staff_id']==rows[0]['semantic_staff_id'] and g['voice_id']==window['voice_id']
            and not g['note_ids'] and not g['beam_levels'] and not g['breaks'] and g['value'] is None,
            'RATIONAL_GLOBAL_GROUP_AUTHORITY')
        factor=product[0]*ratio[0],product[1]*ratio[1];lo=position;leaf_lo=ordinal
        for index,node in enumerate(children):
            if node['kind']=='group':
                visit(identity+'_'+str(index),identity,node['ratio'],node['children'],factor,depth+1);continue
            duration=Fraction(1,node['base'])*(2-Fraction(1,2**node['dots']))*Fraction(factor[1],factor[0])
            limit=cursor+duration;members=[]
            while cursor<limit:
                require(position<len(rows),'RATIONAL_GLOBAL_LEAF_MISSING')
                e=rows[position];d=_ratio(e['duration']);n=e['notated_duration']
                require(set(n)=={'base','dots','tuplet_ratio'} and type(n['base']) is int and n['base'] in {1,2,4,8,16,32,64}
                    and type(n['dots']) is int and 0<=n['dots']<=2 and n['tuplet_ratio']==list(factor)
                    and d==Fraction(1,n['base'])*(2-Fraction(1,2**n['dots']))*Fraction(factor[1],factor[0])
                    and absolute(e)==cursor and cursor+d<=limit and _ratio(e['onset'])+d<=lengths[e['measure_index']]
                    and e['voice_id']==g['voice_id'] and e['semantic_staff_id']==g['staff_id']
                    and e['tuplet_group_id']==identity and e['beam_group_id']==(root+'_beam' if window.get('beam')=='continuous' else None)
                    and e['event_id'] not in owned and e['kind']==('rest' if node['rest'] else 'note')
                    and len(e['notes'])==int(not node['rest']),'RATIONAL_GLOBAL_FRAGMENT_TIME_OWNER')
                members.append(e);owned[e['event_id']]=identity;cursor+=d;position+=1
            require(cursor==limit,'RATIONAL_GLOBAL_LEAF_DURATION')
            for a,b in zip(members,members[1:]):
                if node['rest']:continue
                na,nb=a['notes'][0],b['notes'][0]
                require(na['written_pitch']==nb['written_pitch'] and na['sounding_midi']==nb['sounding_midi'],
                    'RATIONAL_GLOBAL_TIED_PITCH')
                expected_ties.add((na['note_id'],nb['note_id']))
            logical.append({'logical_leaf_id':root+f'_leaf_{ordinal:03d}',
                'notated_duration':{'base':node['base'],'dots':node['dots'],'tuplet_ratio':list(factor)},
                'rest':node['rest'],'fragment_event_ids':[e['event_id'] for e in members]})
            ordinal+=1
        require(g['event_ids']==[e['event_id'] for e in rows[lo:position]] and g['logical_leaves']==logical[leaf_lo:ordinal],
            'RATIONAL_GLOBAL_LOGICAL_LEAF_AUTHORITY')
    visit(root,None,window['ratio'],window['children'],(1,1),1)
    require(position==len(rows) and cursor==finish,'RATIONAL_GLOBAL_EXACT_CLOSURE')
    all_ties=[tuple(r['note_ids']) for r in source['relations'] if r['kind']=='tie']
    require(all(all_ties.count(pair)==1 for pair in expected_ties),'RATIONAL_GLOBAL_TIE_ATTACK_CONTINUATION')
    if window.get('beam')=='continuous':
        beam=next((r for r in source['relations'] if r['relation_id']==root+'_beam'),None)
        require(beam=={'relation_id':root+'_beam','kind':'beam','event_ids':[e['event_id'] for e in rows],
            'note_ids':[],'staff_id':rows[0]['semantic_staff_id'],'voice_id':window['voice_id'],'value':None,'ratio':None,
            'beam_levels':[e['notated_duration']['base'].bit_length()-3 for e in rows],'breaks':[],
            'fragment_policy':'source-owned-beam-fragments-v1'},'GLOBAL_BEAM_SOURCE_AUTHORITY')
    return used,owned


def validate_fragments(source,declaration,row,other,alignment,by_shape,groups):
    events={e['event_id']:e for e in source['events']}
    expected={events[i]['measure_index'] for i in declaration['event_ids'] if i in alignment['event_ids']}
    numbers=[];all_shapes=[]
    for fragment in row['fragments']:
        matches=[f for f in other['fragments'] if f['fragment_id']==fragment['fragment_id']]
        require(len(matches)==1 and matches[0].get('tuplet_presentation')==fragment.get('tuplet_presentation'),
            'GLOBAL_TUPLET_FRAGMENT_ALIGNMENT')
        p=fragment.get('tuplet_presentation',{});f=p.get('global_fragment',{})
        number=f.get('source_measure_index');numbers.append(number)
        require(number in expected,'GLOBAL_TUPLET_FRAGMENT_PAGE')
        ids=[i for i in declaration['event_ids'] if events[i]['measure_index']==number]
        prefix=sum((_ratio(m['duration']) for m in source['measures'] if m['number']<number),Fraction(0))
        start=prefix+_ratio(events[ids[0]]['onset']);end=prefix+_ratio(events[ids[-1]]['onset'])+_ratio(events[ids[-1]]['duration'])
        require(f=={'native_fragment_id':f"{declaration['relation_id']}__bar_{number:03d}",
            'source_event_ids':ids,'source_measure_index':number,
            'absolute_start':{'numerator':start.numerator,'denominator':start.denominator},
            'absolute_end':{'numerator':end.numerator,'denominator':end.denominator},
            'basis':'actual_native_tuplet_fragment_of_one_global_source_group'},'GLOBAL_TUPLET_FRAGMENT_PREFIX')
        parent=declaration['parent_tuplet_id'];chain=[declaration['relation_id']]
        while parent is not None:
            require(parent in groups and parent not in chain and len(chain)<4,'GLOBAL_TUPLET_FRAGMENT_PARENT')
            chain.append(parent);parent=groups[parent]['parent_tuplet_id']
        require(p.get('native_parent_tuplet_id')==declaration['parent_tuplet_id'],'GLOBAL_TUPLET_NATIVE_PARENT')
        shapes=p.get('digit_shape_numbers',[])+p.get('bracket_shape_numbers',[])
        require(shapes and len(shapes)==len(set(shapes)) and not set(shapes).intersection(all_shapes)
            and all(i in by_shape and [r for r in by_shape[i]['relation_ids'] if r in groups]==chain for i in shapes),
            'GLOBAL_TUPLET_FRAGMENT_ACTUAL_SHAPE_OWNERS')
        all_shapes+=shapes
    require(set(numbers)==expected and len(numbers)==len(expected),'GLOBAL_TUPLET_EXACT_PAGE_FRAGMENTS')
    return all_shapes


def validate_mei(source,payload):
    """Independent check of the retained public MEI carrier partition."""
    from xml.etree import ElementTree as ET
    groups=[r for r in source['relations'] if 'logical_leaves' in r or 'fragment_policy' in r]
    if not groups:return
    root=ET.fromstring(payload);idkey='{http://www.w3.org/XML/1998/namespace}id'
    by_id={n.get(idkey):n for n in root.iter() if n.get(idkey)}
    parents={c:n for n in root.iter() for c in n};events={e['event_id']:e for e in source['events']}
    for g in groups:
        for number in dict.fromkeys(events[i]['measure_index'] for i in g['event_ids']):
            identity=f"{g['relation_id']}__bar_{number:03d}";node=by_id.get(identity)
            require(node is not None and node.tag.rsplit('}',1)[-1]==g['kind'],'GLOBAL_TUPLET_MEI_FRAGMENT')
            ids=[i for i in g['event_ids'] if events[i]['measure_index']==number]
            require([n.get(idkey) for n in node.iter() if n.get(idkey) in events]==ids,'GLOBAL_TUPLET_MEI_MEMBERS_RATIO')
            if g['kind']=='beam':
                require(parents[node].get(idkey)==f"{g['relation_id'][:-5]}__bar_{number:03d}",'GLOBAL_BEAM_MEI_PARENT')
                continue
            require([node.get('num'),node.get('numbase')]==list(map(str,g['ratio']))
                and node.get('num.format')=='ratio' and node.get('bracket.visible')=='true','GLOBAL_TUPLET_MEI_MEMBERS_RATIO')
            parent=parents[node]
            while parent is not None and parent.tag.rsplit('}',1)[-1]!='tuplet':parent=parents.get(parent)
            require((parent.get(idkey) if parent is not None else None)==
                (f"{g['parent_tuplet_id']}__bar_{number:03d}" if g['parent_tuplet_id'] else None),
                'GLOBAL_TUPLET_MEI_PARENT')


def validate_beam_links(source,visual,alignment):
    groups={r['relation_id']:r for r in source['relations'] if 'fragment_policy' in r}
    if not groups:return
    events={e['event_id']:e for e in source['events']}
    rows={r['relation_id']:r for r in visual['relations']}
    aligned={r['relation_id']:r for r in alignment['relations']}
    objects={o['source_shape_number']:o for o in visual['objects'] if 'source_shape_number' in o}
    for identity,g in groups.items():
        expected={events[i]['measure_index'] for i in g['event_ids'] if i in alignment['event_ids']}
        require((identity in rows)==bool(expected) and (identity in aligned)==bool(expected),'GLOBAL_BEAM_PAGE_MEMBERSHIP')
        if not expected:continue
        row=rows[identity];other=aligned[identity];numbers=[]
        require(row['event_ids']==other['event_ids']==g['event_ids'],'GLOBAL_BEAM_SOURCE_MEMBERS')
        for f in row['fragments']:
            match=[a for a in other['fragments'] if a['fragment_id']==f['fragment_id']]
            require(len(match)==1 and match[0].get('global_beam_fragment')==f.get('global_beam_fragment'),
                'GLOBAL_BEAM_FRAGMENT_ALIGNMENT')
            evidence=f.get('global_beam_fragment',{});n=evidence.get('source_measure_index');numbers.append(n)
            ids=[i for i in g['event_ids'] if events[i]['measure_index']==n]
            require(n in expected and len(ids)>=2,'GLOBAL_BEAM_FRAGMENT_MEMBERS')
            prefix=sum((_ratio(m['duration']) for m in source['measures'] if m['number']<n),Fraction(0))
            start=prefix+_ratio(events[ids[0]]['onset']);end=prefix+_ratio(events[ids[-1]]['onset'])+_ratio(events[ids[-1]]['duration'])
            require(evidence=={'native_fragment_id':f'{identity}__bar_{n:03d}','source_event_ids':ids,
                'source_measure_index':n,'absolute_start':{'numerator':start.numerator,'denominator':start.denominator},
                'absolute_end':{'numerator':end.numerator,'denominator':end.denominator},
                'basis':'actual_native_beam_fragment_of_one_global_source_group'},'GLOBAL_BEAM_FRAGMENT_PREFIX')
            require(f.get('beam_level_measurements')==[{'event_id':i,'observed_levels':g['beam_levels'][g['event_ids'].index(i)]} for i in ids]
                and f.get('beam_break_measurements')==[],'GLOBAL_BEAM_LEVELS')
            require(f['shape_numbers'] and all(i in objects and identity in objects[i]['relation_ids'] for i in f['shape_numbers']),
                'GLOBAL_BEAM_ACTUAL_INK_OWNER')
        require(set(numbers)==expected and len(numbers)==len(expected),'GLOBAL_BEAM_EXACT_FRAGMENTS')
