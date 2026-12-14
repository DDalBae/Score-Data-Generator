"""Portable policy vocabulary for explicit previous-bar print abbreviation."""

POLICY = "previous-measure-repeat-v1"
ALGORITHM = "source-complete-native-measure-repeat-v1"
PRINT = "native_single_measure_repeat"
V2_POLICY = "previous-measure-repeat-v2"
V2_ALGORITHM = "source-complete-native-measure-repeat-v2"
V3_POLICY = "previous-measure-repeat-v3"
V3_ALGORITHM = "source-complete-part-measure-repeat-v3"
PRINT_TWO = "native_two_measure_repeat"


def represented_event_ids(source, engraving=None):
    """Explicit print suppression only; callers separately validate its source and ink."""
    if engraving is not None:
        from .repeat_display import print_expanded
        if print_expanded(engraving):
            return frozenset()
    return frozenset(i for row in source.get("measure_repeats", {}).get("repeats", [])
        for i in row["target_event_ids"])


def individually_printed_note_ids(source, event_ids=None, engraving=None):
    represented = represented_event_ids(source, engraving)
    result = [n["note_id"] for e in source["events"] if e["event_id"] not in represented
        and (event_ids is None or e["event_id"] in event_ids) for n in e["notes"]]
    result.extend(n["note_id"] for g in source.get("grace_groups", [])
        if event_ids is None or g["anchor_event_id"] in event_ids for n in g["notes"])
    return result


def normalize_policy(value, measure_count=None):
    if selected_blocks(value):
        return _normalize_blocks(value, measure_count)
    if type(value) is not dict or set(value) != {"policy_id", "measures"} or value["policy_id"] != POLICY:
        raise ValueError("MEASURE_REPEAT_POLICY")
    targets = value["measures"]
    if (type(targets) is not list or not 1 <= len(targets) <= 4
            or any(type(n) is not int or n < 2 for n in targets)
            or targets != sorted(set(targets))
            or any(b == a + 1 for a, b in zip(targets, targets[1:]))
            or measure_count is not None and any(n >= measure_count for n in targets)):
        raise ValueError("MEASURE_REPEAT_TARGETS")
    return {"policy_id": POLICY, "measures": list(targets)}


def selected_v2(value):
    return (value.get('policy_id') if type(value) is dict else getattr(value,'policy_id',None)) == V2_POLICY


def selected_v3(value):
    return (value.get('policy_id') if type(value) is dict else getattr(value,'policy_id',None)) == V3_POLICY


def selected_blocks(value):
    return selected_v2(value) or selected_v3(value)


def _normalize_blocks(value, measure_count):
    import re
    part_scope = selected_v3(value)
    if (type(value) is not dict or set(value)!={'policy_id','blocks'}
            or type(value['blocks']) is not list or not 1<=len(value['blocks'])<=(1 if part_scope else 2)
            or measure_count is not None and (type(measure_count) is not int or measure_count!=8)):
        raise ValueError('MEASURE_REPEAT_V2_POLICY')
    blocks=[];occupied=set();identities=set();owners=set()
    fields={'id','part_id','scope' if part_scope else 'voice_id','source_start_measure','unit_measures','repeat_count'}
    for row in value['blocks']:
        if (type(row) is not dict or set(row)!=fields
                or any(type(row[k]) is not str or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,95}',row[k])
                    for k in (('id','part_id') if part_scope else ('id','part_id','voice_id')))
                or part_scope and (row.get('scope')!='part' or row.get('part_id')!='part_1')
                or any(type(row[k]) is not int for k in ('source_start_measure','unit_measures','repeat_count'))
                or row['unit_measures'] not in (1,2) or not 1<=row['repeat_count']<=4
                or row['source_start_measure']<1
                or row['source_start_measure']+row['unit_measures']*(row['repeat_count']+1)-1>8):
            raise ValueError('MEASURE_REPEAT_V2_BLOCK')
        domain=set(range(row['source_start_measure'],
            row['source_start_measure']+row['unit_measures']*(row['repeat_count']+1)))
        if row['id'] in identities or domain & occupied:
            raise ValueError('MEASURE_REPEAT_V2_OVERLAP_OR_CYCLE')
        identities.add(row['id']);occupied.update(domain);owners.add((row['part_id'],row.get('voice_id')))
        blocks.append(dict(row))
    if len(owners)!=1 or blocks!=sorted(blocks,key=lambda row:row['source_start_measure']):
        raise ValueError('MEASURE_REPEAT_V2_SINGLE_OWNER_OR_ORDER')
    return {'policy_id':V3_POLICY if part_scope else V2_POLICY,'blocks':blocks}


def repeat_occurrences(policy):
    policy=normalize_policy(policy,8)
    if not selected_blocks(policy):raise ValueError('MEASURE_REPEAT_BLOCKS_REQUIRED')
    result=[]
    for block in policy['blocks']:
        start,unit=block['source_start_measure'],block['unit_measures']
        for iteration in range(1,block['repeat_count']+1):
            result.append({'block_id':block['id'],'part_id':block['part_id'],
                **({'scope':'part'} if selected_v3(policy) else {'voice_id':block['voice_id']}),
                'source_measures':tuple(range(start,start+unit)),
                'target_measures':tuple(range(start+unit*iteration,start+unit*(iteration+1))),
                'unit_measures':unit})
    return tuple(result)


def repeat_map(policy):
    return {target:source for row in repeat_occurrences(policy)
        for source,target in zip(row['source_measures'],row['target_measures'],strict=True)}


def selected_owner(policy):
    block=normalize_policy(policy,8)['blocks'][0]
    return block['part_id'],block['voice_id']


def check_context(family, intent):
    """Only the declared new single-voice source route gains repeat blocks."""
    policy = normalize_policy(intent['measure_repeats'], intent['measure_count'])
    if not selected_v2(policy):
        raise ValueError('MEASURE_REPEAT_V2_REQUIRED')
    if family not in {'lead_sheet', 'ensemble_score_bounded'} or (intent['meter_count'], intent['meter_unit']) not in {(4, 4), (6, 8)} or intent['measure_count'] != 8 or (intent['register_profile'] != 'normal') or (intent['navigation'] != 'none') or (intent['rest_plan'] != 'none') or any((k in intent for k in ('tablature', 'polyphony', 'piano_layout', 'beat_repeats', 'repedal', 'ensemble_interaction', 'harmony_response', 'harmony_bass', 'voicing', *([] if 'phrase_distribution' in intent else ['pitch_motion'])))):
        raise ValueError('MEASURE_REPEAT_V2_CONTEXT')
    grammar = intent.get('grammar') or {}
    if any((k in grammar for k in ('continuity', 'meter_timeline', 'nested_tuplet', 'mixed_tuplet', *([] if 'phrase_distribution' in intent else ['phrase_variation'])))):
        raise ValueError('MEASURE_REPEAT_V2_GRAMMAR_CONTEXT')
    if grammar.get('pickup_duration') is not None or grammar.get('midbar_clef'):
        raise ValueError('MEASURE_REPEAT_V2_COMPLETE_BAR_CONTEXT')
    targets = set(repeat_map(policy))
    sources = {n for row in repeat_occurrences(policy) for n in row['source_measures']}
    for change in grammar.get('key_changes', []):
        if change['measure_index'] in targets or (change['measure_index'] in sources and change['measure_index'] not in {block['source_start_measure'] for block in policy['blocks']}):
            raise ValueError('MEASURE_REPEAT_V2_STATE_BARRIER')
    for control in intent.get('time_controls', []):
        if control['measure_index'] in targets | sources and (not (control['measure_index'] == 1 and control['onset'] == [0, 1] and (control['kind'] == 'tempo'))):
            raise ValueError('MEASURE_REPEAT_V2_TIME_BARRIER')
    if family == 'lead_sheet':
        if intent['part_count'] != 1 or 'instrumentation' in intent or (not grammar) or ('part_rhythm_plan' in grammar) or ('rhythm_section' in intent) or (selected_owner(policy) != ('part_1', 'voice_1_1')):
            raise ValueError('MEASURE_REPEAT_V2_LEAD_CONTEXT')
    elif 'part_rhythm_plan' not in grammar and 'rhythm_section' not in intent:
        raise ValueError('MEASURE_REPEAT_V2_INSTRUMENTAL_CONTEXT')
    return policy
