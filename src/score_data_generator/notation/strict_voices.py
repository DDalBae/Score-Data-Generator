"""Bounded four logical lanes in a piano reduction, not a singing/physical model.

S is the principal note, T/A are two independently named chord leaves, and B
is the structural bass. Hard voice rules are selected only by the new strict
algorithm. The old global optimizer's parallel-motion preference is unchanged.
"""
from .tonal_grammar import tone_map, resolution_valid


def named(values):
    result={}
    for identity,p in values.items():
        lane=identity.rsplit(':',1)[-1]
        name='B' if lane=='bass' else lane
        if name not in ('B','T','A','S') or name in result:return None
        result[name]=p
    return result if len(result)==4 else None


def valid(previous, current, harmony, *, before=None, soprano_goal=None):
    now=named(current)
    if now is None:return False
    order=('B','T','A','S'); pitches=[now[k][0] for k in order]
    ranges={'B':(43,55),'T':(48,67),'A':(55,76),'S':(60,84)}
    if any(not ranges[k][0]<=now[k][0]<=ranges[k][1] for k in order):return False
    if not all(a<b for a,b in zip(pitches,pitches[1:])):return False
    if pitches[1]-pitches[0]>19 or any(b-a>12 for a,b in zip(pitches[1:],pitches[2:])):return False
    tones=tone_map(harmony)
    degrees=[tones.get((now[k][1]%7,now[k][2])) for k in order]
    required=set(tones.values())
    if None in degrees or set(degrees)!=required:return False
    if any(degrees.count(d)>1 and d not in (1,5) for d in degrees):return False
    if soprano_goal is not None and degrees[-1] not in soprano_goal:return False
    old=named(previous)
    if old is None:return not previous
    motion={k:now[k][0]-old[k][0] for k in order}
    for lower,upper in zip(order,order[1:]):
        if now[lower][0]>old[upper][0] or now[upper][0]<old[lower][0]:return False
    for i,a in enumerate(order):
        if before is not None and not resolution_valid(old[a],now[a],before,harmony):return False
        for b in order[i+1:]:
            old_interval=(old[b][0]-old[a][0])%12
            interval=(now[b][0]-now[a][0])%12
            if motion[a]*motion[b]>0 and old_interval==interval and interval in (0,7):return False
    if motion['B']*motion['S']>0 and (now['S'][0]-now['B'][0])%12 in (0,7) and abs(now['S'][1]-old['S'][1])>1:return False
    return True


def goal(theory, harmony_ref):
    goals=[c['kind'] for c in theory['cadences'] if c['to_harmony']==harmony_ref]
    if not goals:return None
    return (3,5) if goals[-1]=='IAC' else (3,) if goals[-1]=='deceptive' else (1,)
