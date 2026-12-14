"""Bounded explicit rational trees, selected before ordinary Cell allocation."""
from fractions import Fraction
import re

POLICY = 'bounded-rational-rhythm-v1'


def selected(value):
    if type(value) is dict:
        return value.get('policy_id') == POLICY or selected(value.get('metric_rhythm')) or selected(
            value.get('grammar', value.get('grammar_plan', {}).get('policy')))
    return getattr(value, 'policy_id', None) == POLICY or getattr(
        getattr(value, 'metric_rhythm', None), 'policy_id', None) == POLICY


def require(condition, code):
    if not condition:
        raise ValueError('RATIONAL_TUPLET_' + code)


def local_ratio(value):
    require(type(value) is list and len(value) == 2 and all(type(v) is int for v in value)
        and 2 <= value[0] <= 32 and 1 <= value[1] <= 32, 'LOCAL_RATIO')
    return tuple(value)


def tree(window):
    """Return leaf notation and ordered group slices, without musical pitches.

    Products intentionally retain local factors. Printed 6:4 is not rewritten
    as 3:2. Every effective leaf and prefix remains an exact bounded Fraction.
    """
    leaves, groups, active = [], [], set()
    def visit(ratio, children, key, parent, product, depth):
        require(depth <= 4, 'DEPTH')
        require(type(children) is list and 2 <= len(children) <= 256, 'CHILDREN')
        require(id(children) not in active, 'CYCLE')
        active.add(id(children))
        local = local_ratio(ratio)
        combined = product[0] * local[0], product[1] * local[1]
        lo = len(leaves)
        group = {'key': key, 'parent': parent, 'ratio': local, 'lo': lo, 'hi': None}
        groups.append(group)
        total = Fraction(0)
        for i, node in enumerate(children):
            require(type(node) is dict, 'NODE')
            if node.get('kind') == 'group':
                require(set(node) == {'kind', 'ratio', 'children'}, 'GROUP_FIELDS')
                total += visit(node['ratio'], node['children'], key + '_' + str(i), key, combined, depth + 1)
            else:
                require(set(node) == {'kind', 'base', 'dots', 'rest'} and node['kind'] == 'leaf'
                    and type(node['base']) is int and node['base'] in {1, 2, 4, 8, 16, 32, 64}
                    and type(node['dots']) is int and 0 <= node['dots'] <= 2
                    and type(node['rest']) is bool, 'LEAF')
                duration = Fraction(1, node['base']) * (2 - Fraction(1, 2 ** node['dots'])) * Fraction(combined[1], combined[0])
                require(duration.denominator <= 2**20, 'EFFECTIVE_DENOMINATOR')
                total += duration
                leaves.append((node['base'], node['dots'], combined, node['rest'], key))
                require(len(leaves) <= 256, 'LEAF_CAP')
            require(total.denominator <= 2**20, 'PREFIX_DENOMINATOR')
        group['hi'] = len(leaves)
        active.remove(id(children))
        return total
    actual = visit(window['ratio'], window['children'], '', None, (1, 1), 1)
    require(actual == Fraction(*window['span']), 'EXACT_CLOSURE')
    return tuple(leaves), tuple(groups)


def normalize(value, *, metrics=None):
    from .metric_rhythm import rational
    require(type(value) is dict and set(value) - {'slurs'} == {'policy_id', 'variation_seed', 'windows'}
        and value['policy_id'] == POLICY and type(value['variation_seed']) is int
        and 0 <= value['variation_seed'] <= 15 and type(value['windows']) is list
        and 1 <= len(value['windows']) <= 256, 'POLICY')
    result, ends = [], {}
    for window in value['windows']:
        require(type(window) is dict and set(window) - {'boundary','beam'} == {'voice_id', 'measure_index', 'onset', 'kind',
            'ratio', 'span', 'pattern', 'children'} and window['kind'] == 'tree' and window['pattern'] == 'explicit', 'WINDOW')
        require('boundary' not in window or window['boundary'] == 'across_measures', 'BOUNDARY_POLICY')
        if 'beam' in window:
            require(window['beam']=='continuous' and window.get('boundary')=='across_measures', 'BEAM_SELECTION')
            leaves,groups=tree(window)
            require(len(groups)==1 and all(base>=8 and not rest for base,_,_,rest,_ in leaves), 'BEAM_MEMBERS')
        require(type(window['voice_id']) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', window['voice_id'])
            and type(window['measure_index']) is int and 1 <= window['measure_index'] <= 128, 'OWNER')
        start, span = rational(window['onset']), rational(window['span'], positive=True)
        key = window['voice_id'], window['measure_index']
        require(start >= ends.get(key, Fraction(0)), 'OVERLAPPING_WINDOWS')
        ends[key] = start + span
        if metrics is not None:
            require(window['measure_index'] <= len(metrics), 'WINDOW_CONTAINER')
            number=window['measure_index']; origin=metrics[number-1].absolute_start
            require(start < metrics[number-1].duration and start+span <=
                (metrics[-1].absolute_start+metrics[-1].duration-origin if 'boundary' in window
                    else metrics[number-1].duration), 'WINDOW_CONTAINER')
            absolute=origin+start
            require(absolute >= ends.get(('absolute',window['voice_id']),Fraction(0)), 'OVERLAPPING_WINDOWS')
            ends['absolute',window['voice_id']]=absolute+span
            if 'boundary' in window:
                require(start+span>metrics[number-1].duration, 'BOUNDARY_CROSSING_REQUIRED')
                fragments(window,metrics)
        tree(window)
        result.append({**window, 'onset': [start.numerator, start.denominator], 'span': [span.numerator, span.denominator]})
    normalized = {'policy_id': POLICY, 'variation_seed': value['variation_seed'], 'windows': result}
    if 'slurs' in value:
        slurs = value['slurs']
        require(type(slurs) is list and 1 <= len(slurs) <= 16 and all(type(s) is dict
            and set(s) == {'voice_id', 'measure_index'} and type(s['voice_id']) is str
            and type(s['measure_index']) is int and 1 <= s['measure_index'] <= (len(metrics) if metrics else 128)
            for s in slurs) and len({(s['voice_id'], s['measure_index']) for s in slurs}) == len(slurs), 'SLURS')
        normalized['slurs'] = [dict(s) for s in slurs]
    return normalized


def leaf_ratios(policy):
    from score_data_generator.core.wire import json_value
    return {leaf[2] for window in policy.windows for leaf in tree(json_value(window))[0]}


def crosses(value):
    if not selected(value):return False
    row=value
    if type(value) is not dict:
        from score_data_generator.core.wire import json_value
        row=json_value(getattr(value,'metric_rhythm',value))
    if 'metric_rhythm' in row:row=row['metric_rhythm']
    return any(w.get('boundary')=='across_measures' for w in row.get('windows',()))


def fragments(window,metrics):
    """Pre-event written fragments. The logical leaf retains one attack.

    Cuts must have ordinary binary notation under the unchanged ratio. A
    bounded rational tree is not permission to approximate a boundary time.
    """
    leaves,groups=tree(window)
    cursor=metrics[window['measure_index']-1].absolute_start+Fraction(*window['onset'])
    rows=[]
    for leaf_index,(base,dots,ratio,rest,owner) in enumerate(leaves):
        duration=Fraction(1,base)*(2-Fraction(1,2**dots))*Fraction(ratio[1],ratio[0])
        end=cursor+duration;pieces=[]
        for metric in metrics:
            a=max(cursor,metric.absolute_start);b=min(end,metric.absolute_start+metric.duration)
            if a>=b:continue
            written=(b-a)*Fraction(ratio[0],ratio[1]);local=a-metric.absolute_start
            while written:
                candidates=[(Fraction(1,d)*(2-Fraction(1,2**k)),d,k)
                    for d in (1,2,4,8,16,32,64) for k in range(3)
                    if Fraction(1,d)*(2-Fraction(1,2**k))<=written]
                require(bool(candidates),'BOUNDARY_NOTATED_FRACTION')
                amount,d,k=max(candidates)
                effective=amount*Fraction(ratio[1],ratio[0])
                pieces.append({'leaf_index':leaf_index,'measure_index':metric.measure_index,
                    'onset':local,'base':d,'dots':k,'ratio':ratio,'rest':rest,'owner':owner,
                    'duration':effective,'logical_duration':duration})
                local+=effective;written-=amount
                require(len(pieces)<=256,'BOUNDARY_FRAGMENT_CAP')
        require(sum((p['duration'] for p in pieces),Fraction(0))==duration,'BOUNDARY_SOURCE_LIMIT')
        for i,piece in enumerate(pieces):
            rows.append({**piece,'fragment_index':i,'fragment_count':len(pieces)})
        cursor=end
    require(len(rows)<=1024,'BOUNDARY_FRAGMENT_TOTAL_CAP')
    if window.get('beam')=='continuous':
        for number in {r['measure_index'] for r in rows}:
            local=[r for r in rows if r['measure_index']==number]
            require(len(local)>=2 and all(r['base']>=8 and not r['rest'] for r in local),'BEAM_FRAGMENT_MEMBERS')
    return tuple(rows),groups
