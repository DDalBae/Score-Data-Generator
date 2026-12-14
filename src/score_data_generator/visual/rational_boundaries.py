"""Actual native-fragment ownership and exact source interval evidence."""
from fractions import Fraction
from .semantic_join import source_id


def fragment_evidence(index,node,relation,graph):
    events={e['event_id']:e for e in graph['events']}
    actual=[source_id(n) for n in node.iter() if source_id(n) in events]
    if not actual or len({events[i]['measure_index'] for i in actual})!=1:
        raise ValueError('GLOBAL_TUPLET_NATIVE_BAR_MEMBERS')
    number=events[actual[0]]['measure_index']
    expected=[i for i in relation['event_ids'] if events[i]['measure_index']==number]
    carrier=f"{relation['relation_id']}__bar_{number:03d}"
    prefix=sum((Fraction(**m['duration']) for m in graph['measures'] if m['number']<number),Fraction(0))
    start=prefix+Fraction(**events[actual[0]]['onset'])
    end=prefix+Fraction(**events[actual[-1]]['onset'])+Fraction(**events[actual[-1]]['duration'])
    if (actual!=expected or node.get('data-native-fragment-id')!=carrier
            or node.get('data-source-member-ids')!=' '.join(expected)
            or node.get('data-source-start')!=str(start) or node.get('data-source-end')!=str(end)):
        raise ValueError('GLOBAL_TUPLET_NATIVE_FRAGMENT_BINDING')
    return {'native_fragment_id':carrier,'source_event_ids':expected,'source_measure_index':number,
        'absolute_start':{'numerator':start.numerator,'denominator':start.denominator},
        'absolute_end':{'numerator':end.numerator,'denominator':end.denominator},
        'basis':f"actual_native_{relation['kind']}_fragment_of_one_global_source_group"}
