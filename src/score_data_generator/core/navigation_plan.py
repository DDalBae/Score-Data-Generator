"""Explicit finite nested repeat and jump plans over the common navigation model."""
from collections import Counter
from fractions import Fraction
import re

from .navigation import RepeatNavigation, RepeatRegion, EndingSpan, NavigationMark, navigation_ids, _require

POLICY = 'bounded-score-navigation-v3'
JUMPS = {'dc_al_fine', 'dc_al_coda', 'ds_al_fine', 'ds_al_coda'}


def selected(value):
    return (value.get('policy_id') if type(value) is dict else getattr(value, 'policy_id', None)) == POLICY


def from_request(value, score_id, count):
    fields = {'policy_id','repeats','endings','marks','after_jump_repeats','max_steps','max_visits_per_measure'}
    _require(type(value) is dict and set(value) == fields and selected(value), 'PLAN_FIELDS')
    for key, cap in (('repeats',16),('endings',32),('marks',5)):
        _require(type(value[key]) is list and len(value[key]) <= cap, 'PLAN_LIST_CAP')
    identities = [r.get('id') for k in ('repeats','endings','marks') for r in value[k] if type(r) is dict]
    _require(all(type(v) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}',v) for v in identities)
        and len(identities) == sum(len(value[k]) for k in ('repeats','endings','marks'))
        and len(set(identities)) == len(identities), 'PLAN_IDENTITIES')
    ids = {v:'nav_' + score_id + '_' + v for v in identities}
    def fields_of(row, expected):
        _require(set(row) == expected, 'PLAN_ROW_FIELDS')
    repeats, endings, marks = [], [], []
    for row in value['repeats']:
        fields_of(row, {'id','start_measure','end_measure','times'})
        repeats.append(RepeatRegion(ids[row['id']],row['start_measure'],row['end_measure'],row['times']))
    for row in value['endings']:
        fields_of(row, {'id','repeat_id','start_measure','end_measure','passes','closed'})
        _require(type(row['repeat_id']) is str and row['repeat_id'] in ids
            and type(row['passes']) is list and all(type(p) is int for p in row['passes']), 'PLAN_ENDING_REFERENCE')
        endings.append(EndingSpan(ids[row['id']],ids[row['repeat_id']],row['start_measure'],
            row['end_measure'],tuple(row['passes']),row['closed']))
    for row in value['marks']:
        fields_of(row, {'id','kind','measure_index','target_id'})
        _require(row['target_id'] is None or type(row['target_id']) is str and row['target_id'] in ids,
            'PLAN_MARK_REFERENCE')
        _require(type(row['kind']) is str, 'PLAN_MARK_KIND')
        marks.append(NavigationMark(ids[row['id']],row['kind'],row['measure_index'],ids.get(row['target_id'])))
    nav = RepeatNavigation(tuple(repeats),tuple(endings),tuple(marks),value['after_jump_repeats'],
        value['max_steps'],value['max_visits_per_measure'],POLICY)
    validate(nav,tuple(range(1,count+1)))
    return nav


def footprint(nav, repeat):
    return repeat.start_measure, max([repeat.end_measure] + [e.end_measure for e in nav.endings if e.repeat_id == repeat.repeat_id])


def repeat_boundaries(nav, repeat):
    endings = [e for e in nav.endings if e.repeat_id == repeat.repeat_id]
    ends = [e.end_measure for e in endings if any(p < repeat.times for p in e.passes)] if endings else [repeat.end_measure]
    return [(repeat.start_measure,'left')] + [(n,'right') for n in ends]


def validate(nav, numbers):
    _require(selected(nav), 'PLAN_POLICY')
    _require(bool(numbers) and numbers == tuple(range(1,len(numbers)+1)), 'PRINTED_ORDER')
    _require(nav.after_jump_repeats in {'skip','perform'}, 'UNSUPPORTED_AFTER_JUMP_REPEAT_POLICY')
    _require(type(nav.max_steps) is int and 1 <= nav.max_steps <= 256, 'STEP_BUDGET')
    _require(type(nav.max_visits_per_measure) is int and 1 <= nav.max_visits_per_measure <= 16, 'VISIT_BUDGET')
    ids = navigation_ids(nav)
    _require(all(type(i) is str and i for i in ids) and len(set(ids)) == len(ids), 'DUPLICATE_OR_EMPTY_ID')
    _require(len(nav.repeats)<=16 and len(nav.endings)<=32 and len(nav.marks)<=5, 'PLAN_LIST_CAP')
    repeats = {r.repeat_id:r for r in nav.repeats}
    for e in nav.endings:
        _require(type(e.repeat_id) is str and e.repeat_id in repeats
            and type(e.start_measure) is int and type(e.end_measure) is int
            and 1 <= e.start_measure <= e.end_measure <= len(numbers), 'ENDING_TARGET_OR_ORDER')
        _require(type(e.closed) is bool and type(e.passes) is tuple and bool(e.passes)
            and all(type(p) is int for p in e.passes) and tuple(sorted(set(e.passes))) == e.passes, 'ENDING_TYPE')
    for r in nav.repeats:
        _require(type(r.start_measure) is int and type(r.end_measure) is int
            and 1 <= r.start_measure < r.end_measure <= len(numbers), 'REPEAT_ORDER')
        _require(type(r.times) is int and 2 <= r.times <= 8, 'REPEAT_TIMES')
        endings = sorted((e for e in nav.endings if e.repeat_id == r.repeat_id),key=lambda e:e.start_measure)
        if endings:
            _require(2 <= len(endings) <= r.times and endings[0].end_measure == r.end_measure
                and r.start_measure < endings[0].start_measure
                and all(a.end_measure+1 == b.start_measure for a,b in zip(endings,endings[1:])), 'ENDING_BOUNDARIES')
            passes = [p for e in endings for p in e.passes]
            _require(len(passes) == r.times and set(passes) == set(range(1,r.times+1)), 'ENDING_PASS_PARTITION')
    for e in nav.endings:
        _require(e.repeat_id in repeats and type(e.start_measure) is int and type(e.end_measure) is int
            and 1 <= e.start_measure <= e.end_measure <= len(numbers), 'ENDING_TARGET_OR_ORDER')
        _require(type(e.closed) is bool and type(e.passes) is tuple and bool(e.passes)
            and all(type(p) is int for p in e.passes) and tuple(sorted(set(e.passes))) == e.passes, 'ENDING_TYPE')
    spans = [(r,footprint(nav,r)) for r in nav.repeats]
    for r,(a,b) in spans:
        ancestors = []
        for other,(c,d) in spans:
            if r is other or b < c or d < a:
                continue
            _require(a<c and d<b or c<a and b<d, 'CROSSING_OR_SHARED_REPEAT_BOUNDARY')
            if c<a and b<d:
                ancestors.append(other)
        _require(len(ancestors)<3, 'REPEAT_DEPTH')
    ordered = sorted(nav.endings,key=lambda e:e.start_measure)
    _require(all(a.end_measure < b.start_measure for a,b in zip(ordered,ordered[1:])), 'OVERLAPPING_ENDINGS')
    marks = {m.mark_id:m for m in nav.marks}
    kinds = {m.kind:m for m in nav.marks}
    _require(len(kinds) == len(marks), 'AMBIGUOUS_MARK')
    for m in nav.marks:
        _require(m.kind in JUMPS | {'segno','coda','fine','to_coda'} and type(m.measure_index) is int
            and m.measure_index in numbers, 'MARK_MEASURE_OR_KIND')
        if m.kind.startswith('ds_') or m.kind == 'to_coda':
            _require(m.target_id in marks and marks[m.target_id].kind == ('coda' if m.kind=='to_coda' else 'segno'), 'JUMP_TARGET_KIND')
        else:
            _require(m.target_id is None, 'UNEXPECTED_MARK_TARGET')
    jumps = [m for m in nav.marks if m.kind in JUMPS]
    _require(len(jumps)<=1, 'MULTIPLE_JUMPS')
    if not jumps:
        _require(not marks, 'UNREACHABLE_MARK')
        return
    jump = jumps[0]
    start = marks[jump.target_id].measure_index if jump.kind.startswith('ds_') else 1
    _require(start < jump.measure_index, 'BACKWARD_JUMP_ORDER')
    if jump.kind.endswith('fine'):
        _require('fine' in kinds and start <= kinds['fine'].measure_index < jump.measure_index
            and not ({'to_coda','coda'} & set(kinds)), 'FINE_TARGET_OR_ORDER')
    else:
        _require({'to_coda','coda'} <= set(kinds) and start <= kinds['to_coda'].measure_index
            < jump.measure_index < kinds['coda'].measure_index, 'CODA_TARGET_OR_ORDER')
        _require('fine' not in kinds or kinds['fine'].measure_index >= kinds['coda'].measure_index, 'CODA_FINE_ORDER')
    _require(jump.kind.startswith('ds_') or 'segno' not in kinds, 'UNUSED_SEGNO')


def traversal(score):
    nav = score.navigation
    measures = {m.number:m for m in score.measures}
    validate(nav,tuple(measures))
    repeats = {r.repeat_id:r for r in nav.repeats}
    spans = {r.repeat_id:footprint(nav,r) for r in nav.repeats}
    starts = {e.start_measure:e for e in nav.endings}
    ends = {n:r for r in nav.repeats for n,side in repeat_boundaries(nav,r) if side=='right'}
    mark_ids = {m.mark_id:m for m in nav.marks}
    marks = {(m.measure_index,m.kind):m for m in nav.marks}
    passes = {r.repeat_id:1 for r in nav.repeats}
    counts, visits = Counter(), []
    index, steps, jumped, coda_taken, offset = 1,0,False,False,Fraction(0)
    while index <= len(measures):
        steps += 1
        _require(steps<=nav.max_steps, 'STEP_LIMIT_EXCEEDED')
        ending = starts.get(index)
        if ending is not None and passes[ending.repeat_id] not in ending.passes:
            index = ending.end_measure+1
            continue
        counts[index] += 1
        _require(counts[index]<=nav.max_visits_per_measure, 'VISIT_LIMIT_EXCEEDED')
        stack = sorted((r for r in nav.repeats if spans[r.repeat_id][0] <= index <= spans[r.repeat_id][1]),
            key=lambda r:r.start_measure)
        owner = stack[-1].repeat_id if stack else None
        measure = measures[index]
        visits.append({'visit_id':f'visit_{len(visits)+1:04d}_m{index:03d}','measure_id':measure.measure_id,
            'measure_index':index,'offset':{'numerator':offset.numerator,'denominator':offset.denominator},
            'duration':{'numerator':measure.duration.numerator,'denominator':measure.duration.denominator},
            'repeat_id':owner,'repeat_pass':passes[owner] if owner else None,'after_jump':jumped,
            'repeat_stack':[{'repeat_id':r.repeat_id,'pass':passes[r.repeat_id]} for r in stack]})
        offset += measure.duration
        if jumped and (index,'fine') in marks:
            break
        to_coda = marks.get((index,'to_coda'))
        if jumped and not coda_taken and to_coda:
            index=mark_ids[to_coda.target_id].measure_index; coda_taken=True
            continue
        jump = next((marks[(index,k)] for k in sorted(JUMPS) if (index,k) in marks),None)
        if jump is not None and not jumped:
            jumped=True
            passes={r.repeat_id:r.times if nav.after_jump_repeats=='skip' else 1 for r in nav.repeats}
            index=mark_ids[jump.target_id].measure_index if jump.kind.startswith('ds_') else 1
            continue
        repeat = ends.get(index)
        if repeat is not None and (not jumped or nav.after_jump_repeats=='perform') and passes[repeat.repeat_id]<repeat.times:
            passes[repeat.repeat_id] += 1
            a,b=spans[repeat.repeat_id]
            for identity,(c,d) in spans.items():
                if a<c and d<b: passes[identity]=1
            index=repeat.start_measure
            continue
        index += 1
    _require(all(any(v['measure_index']==m.measure_index for v in visits) for m in nav.marks),'UNREACHABLE_MARK')
    _validate_visit_ties(score,visits)
    return {'schema_version':'omr_playback_traversal_core_v3','policy':POLICY,
        'printed_order':[m.measure_id for m in score.measures],'visits':visits,
        'printed_measure_count':len(measures),'playback_visit_count':len(visits),
        'jump_taken':jumped,'coda_taken':coda_taken,'steps':steps,
        'performance_realization':'METRICAL_ORDER_ONLY_NOT_HUMAN_ORNAMENT_REALIZATION'}


def _validate_visit_ties(score, visits):
    events = {e.event_id:e for e in score.events}
    order = [v['measure_index'] for v in visits]
    for relation in score.relations:
        if relation.kind!='tie': continue
        left,right=(events[i].measure_index for i in relation.event_ids)
        if left==right: continue
        _require(all(i+1<len(order) and order[i+1]==right for i,n in enumerate(order) if n==left)
            and all(i>0 and order[i-1]==left for i,n in enumerate(order) if n==right), 'VISIT_TIE_DISCONTINUITY')
