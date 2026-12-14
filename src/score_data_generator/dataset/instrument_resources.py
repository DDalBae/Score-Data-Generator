"""Independent actual-time resource checks, using only package source facts."""
from fractions import Fraction
from score_data_generator.notation.instrument_resources import selected, plan_resources
from score_data_generator.contracts.composition_strategy import plan_mapping


def validate_resources(source, selection, voices, parts):
    actual = source['composition_strategy'].get('instrument_resources')
    if not selected(selection):
        if actual is not None: raise ValueError('UNSELECTED_INSTRUMENT_RESOURCES')
        return
    expected = plan_resources(voices, parts, source.get('ensemble_context',{}).get('selection'))
    if actual != plan_mapping(expected): raise ValueError('INSTRUMENT_RESOURCE_PROFILE_REPLAY')
    prefix = [Fraction(0)]
    for measure in source['measures']: prefix.append(prefix[-1]+Fraction(**measure['duration']))
    resources = {r.part_id:r for r in expected}
    part_ids = {p['part_id'] for p in source['parts']}
    byvoice = {}
    for voice in source['voices']:
        vid, pid = voice.get('voice_id'), voice.get('part_id')
        if (type(vid) is not str or vid in byvoice or type(pid) is not str
                or pid not in part_ids or pid not in resources
                or vid not in resources[pid].voice_ids):
            raise ValueError('INSTRUMENT_RESOURCE_VOICE_PART_OWNER')
        byvoice[vid] = pid
    changes = {}
    for event in source['events']:
        vid = event.get('voice_id')
        if type(vid) is not str or vid not in byvoice:
            raise ValueError('INSTRUMENT_RESOURCE_EVENT_VOICE_OWNER')
        r = resources[byvoice[vid]]
        begin = prefix[event['measure_index']-1]+Fraction(**event['onset'])
        end = begin+Fraction(**event['duration'])
        leaves = event['notes']
        for n in leaves:
            if r.sounding_range is not None:
                pitch=n['sounding_midi']
                if not r.sounding_range[0]<=pitch<=r.sounding_range[1]: raise ValueError('INSTRUMENT_RESOURCE_ACTUAL_RANGE')
            elif n.get('sound_kind') != 'unpitched': raise ValueError('INSTRUMENT_RESOURCE_TYPED_HIT')
        if leaves:
            changes.setdefault(r.part_id, []).extend(((begin,1,len(leaves)),(end,0,-len(leaves))))
    for part, rows in changes.items():
        active=0
        for _,_,delta in sorted(rows):
            active+=delta
            if not 0<=active<=resources[part].max_simultaneous_leaves:
                raise ValueError('INSTRUMENT_RESOURCE_ACTUAL_CONCURRENCY')
        if active: raise ValueError('INSTRUMENT_RESOURCE_UNRELEASED')
