"""Join actual native tuplet fragments to one source group without new ink."""
import json
from fractions import Fraction


def bind_native_fragments(root,score):
    groups={g.relation_id:g for g in score.relations if hasattr(g,'logical_leaves') or hasattr(g,'fragment_policy')}
    if not groups:return
    from score_data_generator.dataset.rational_tuplets import validate_windows
    validate_windows(score.as_mapping())
    events={e.event_id:e for e in score.events}
    by_id={n.get('data-id',n.get('id')):n for n in root.iter() if n.get('data-id',n.get('id'))}
    prefixes={m.number:sum((p.duration for p in score.measures if p.number<m.number),Fraction(0)) for m in score.measures}
    for identity,group in groups.items():
        for number in dict.fromkeys(events[i].measure_index for i in group.event_ids):
            carrier=f'{identity}__bar_{number:03d}';node=by_id.get(carrier)
            members=[i for i in group.event_ids if events[i].measure_index==number]
            on_page=[i for i in members if i in by_id]
            if not on_page:
                if node is not None:raise ValueError('GLOBAL_TUPLET_ORPHAN_NATIVE_FRAGMENT')
                continue
            if node is None or group.kind not in node.get('class','').split() or on_page!=members:
                raise ValueError('GLOBAL_TUPLET_REQUIRED_NATIVE_FRAGMENT')
            descendants=[n.get('data-id',n.get('id')) for n in node.iter() if n.get('data-id',n.get('id')) in events]
            if descendants!=members or group.kind=='tuplet' and (node.get('data-num'),node.get('data-numbase'))!=tuple(map(str,group.ratio)):
                raise ValueError('GLOBAL_TUPLET_NATIVE_FRAGMENT_SOURCE_BINDING')
            if node.get('data-native-fragment-id') is not None:raise ValueError('GLOBAL_TUPLET_RAW_REQUIRED')
            start=prefixes[number]+events[members[0]].onset
            end=prefixes[number]+events[members[-1]].onset+events[members[-1]].duration
            node.set('data-native-fragment-id',carrier)
            node.set('data-id',identity)
            node.set('data-source-member-ids',' '.join(members))
            node.set('data-source-start',str(start));node.set('data-source-end',str(end))
    root.set('data-omr-global-tuplet-fragments','source-owned-native-fragments-v1')
