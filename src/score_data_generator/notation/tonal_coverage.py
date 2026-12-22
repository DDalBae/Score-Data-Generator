"""Finite defining-tone obligations over real attacks, before event creation.

The graph remembers sounded spelled tones until each harmonic interval's last
decision. A tone in a frozen melody is credited only at its actual attack.
No degree, octave, rhythm, or search bound is changed by this constraint.
"""
from functools import lru_cache


def bind_attack_coverage(cover, voices_at, *, enabled):
    """Reuse the mask transition, never an entire voice-leading decision.

    A layer fixes the spelling and harmony of every candidate. Prior pitches,
    release times, voice ordering and repetition memories remain with the
    caller. Each reconstruction binds its own domains and deadline function.
    """
    def transition(layer, selection, coverage):
        return cover(coverage, voices_at(layer, selection), layer)
    return lru_cache(maxsize=1024)(transition) if enabled else transition


def required(context):
    from .advanced_tonality import upper_degrees
    from .tonal_grammar import tone_map
    if context.get('advanced'):
        degrees=set(upper_degrees(context,context['recipe']))
        tones=tone_map(context)
        bass=(context.get('bass_step') or context['root_step'],
            context.get('bass_alter',0) if context.get('bass_step') else context['root_alter'])
        degrees.add(tones.get(('cdefgab'.index(bass[0]),bass[1]),1))
        if context['advanced']['kind']=='augmented_dominant7':degrees.add(7)
    elif context.get('tendency_arrival') or context.get('coverage_scope')=='harmonic_interval':
        tones=tone_map(context);degrees={1,3,7 if 7 in tones.values() else 5}
    else:return ()
    return tuple(sorted(t for t,d in tones.items() if d in degrees))


def impossible_interval(contexts, frozen, options):
    """Check exact one-choice-per-attack masks before building history states.

    Ignoring cross-attack restrictions gives a superset. Exhausting it proves
    impossibility. Passing it never certifies voicing or replaces the graph.
    """
    missing = {}
    for key, context in contexts.items():
        sounded = {(p[1] % 7, p[2]) for p in frozen.get(key, ())}
        tones = tuple(t for t in required(context) if t not in sounded)
        if tones:
            missing[key] = (tones, {0})
    for key, candidates in options:
        if key not in missing:
            continue
        tones, prior = missing[key]
        masks=set()
        for pitches in candidates:
            played = {(p[1] % 7, p[2]) for p in pitches}
            masks.add(sum(1<<i for i,t in enumerate(tones) if t in played))
        reachable = {a | b for a in prior for b in masks}
        if (1<<len(tones))-1 in reachable:
            del missing[key]
        else:
            missing[key] = (tones, reachable)
    return next(iter(missing), None)


def prepare(contexts, frozen, groups):
    """Inputs are harmony IDs and sounding (MIDI, diatonic, alter) tuples."""
    duties={key:tones for key,value in contexts.items() if (tones:=required(value))}
    keys=tuple(duties);initial=[];deadlines=[]
    def mask(key,pitches):
        actual={(p[1]%7,p[2]) for p in pitches}
        return sum(1<<i for i,tone in enumerate(duties[key]) if tone in actual)
    for key in keys:
        heard=mask(key,frozen.get(key,()))
        layers=[i for i,g in enumerate(groups) if key in g]
        if not layers and heard!=(1<<len(duties[key]))-1:
            raise ValueError('FUNCTIONAL_DEFINING_TONE_NO_ATTACK_DOMAIN')
        initial.append(heard);deadlines.append(max(layers,default=-1))
    full=tuple((1<<len(duties[k]))-1 for k in keys)
    def advance(state,attacks,layer):
        result=list(state)
        for i,key in enumerate(keys):
            if layer>deadlines[i]:continue
            # Absent attacks add a zero mask. Only the deadline can then
            # change legality; preserve that check and the complete state.
            if key not in attacks and layer!=deadlines[i]:continue
            result[i]|=mask(key,attacks.get(key,()))
            if layer==deadlines[i]:
                if result[i]!=full[i]:return None
                result[i]=full[i]
        return tuple(result)
    return tuple(initial),advance
