"""Shared selection of earlier material in an ordered, acyclic score plan."""
from functools import lru_cache
from .selection_law import draw


@lru_cache(maxsize=1024)
def suffix_count(bars, minima):
    """Number of complete ordered suffixes with at most 32 bars per section.

    This counts every continuation of a shared prefix. The number is
    independent of the roster, choice stream and layout. It is also valid
    for the one-bar close in a functional piano phrase.
    """
    if not minima:
        return int(bars == 0)
    if bars < sum(minima) or bars > 32 * len(minima):
        return 0
    low = max(minima[0], bars - 32 * (len(minima)-1))
    high = min(32, bars - sum(minima[1:]))
    return sum(suffix_count(bars-n, minima[1:]) for n in range(low, high+1))


def earlier_source(law, address, lengths, parents, *, can_start, home=0, prefer_return=False):
    """Return an earlier section index or start a fresh idea.

    One conditional free vote per available origin, irrespective of its
    number of ancestors. A weighted continuation can develop the previous
    answer or reach past it to a distant theme. Favour a longer link on
    return, and charge repeated reuse of just one parent.
    """
    i = len(parents)
    if (i >= len(lengths) or not 0 <= home <= i or
            any(p is not None and (type(p) is not int or not 0 <= p < j)
                for j, p in enumerate(parents))):
        raise ValueError('DEVELOPMENT_EARLIER_SOURCE')
    options = (None, *range(i)) if can_start else tuple(range(i))
    if not options:
        raise ValueError('DEVELOPMENT_FIRST_MATERIAL_REQUIRED')
    depths = []
    for p in parents:
        depths.append(0 if p is None else 1 + depths[p])
    last = parents[-1] if parents else None

    def cost(j):
        if j is None:
            return 6*int(prefer_return) + 3*int(i > 1 and last is None)
        mismatch = min(4, abs(lengths[j]-lengths[i]))
        repeated = 3*parents.count(j) + 4*int(j == last)
        development = 4*int(depths[j] == 0) + 2*max(0, depths[j]-2)
        if prefer_return:
            return mismatch + 7*int(j != home) + 4*int(i-j == 1)
        return mismatch + repeated + development

    return draw(law, address, options, costs=[cost(j) for j in options])


def reserve_links(law, address, lengths, intent):
    """One vote per pair of sections, before choosing the intervening music.

    An introduction or a later contrast can carry the subject. A relay
    develops it in one intervening section, then brings it back intact.
    The ordinary earlier-source draw still owns all unreserved sections.
    """
    if intent is None:
        return {}
    if intent not in ('recall','develop','relay'):
        raise ValueError('DEVELOPMENT_LINK_INTENT')
    spans = [(i,j) for i in range(len(lengths)) for j in range(i+2,len(lengths))
             if sum(lengths[i:j]) >= 4]
    if not spans:
        raise ValueError('DEVELOPMENT_LINK_DISTANCE')
    i,j = draw(law,[*address,'span'],spans,
               costs=[len(lengths)-(b-a)-1 + abs(lengths[b]-lengths[a])//2 for a,b in spans])
    result = {i:(None,'identity'), j:(i,'inversion' if intent=='develop' else 'identity')}
    if intent=='relay':
        intermediate = tuple(range(i+1,j))
        k = draw(law,[*address,'relay'],intermediate,
                 costs=[abs(2*v-i-j) for v in intermediate])
        result[k] = i,'inversion'
    return result


def first_distant_calls(sections):
    """Keep an independently chosen reference audible on its first long use.

    Free unfolding need not use an earlier theme. When the section graph
    itself asks for a return from a fresh source, reserve one whole call
    before any atoms are sampled. Later fragments and splices stay available.
    """
    by_source = {}
    for j, target in enumerate(sections):
        i = target.reference
        if (i is None or j <= i + 1 or sections[i].reference is not None
                or target.start_measure - sections[i].start_measure < 4
                or target.transformation not in ('identity', 'inversion', 'retrograde')):
            continue
        by_source.setdefault(i, j)
    return by_source


def opening(law, address, *, has_following, statement='statement'):
    """Start from a full idea, an upbeat, moving fragments or a lead-in.

    A first development presents new fragments. It cannot cite a later
    statement. A transition and introduction require somewhere to go.
    """
    functions = ((statement, 'development', 'introduction', 'transition')
                 if has_following else (statement, 'development'))
    return draw(law, address, functions, costs=(0, 2, 2, 4)[:len(functions)])


def pacing(law, address, purpose, domain, previous=None):
    """Each distinct activity gets a vote. Weighting can shape a phrase."""
    options = tuple(dict.fromkeys(domain))
    preference = {'introduction': 'spare', 'transition': 'flow',
                  'development': 'flow', 'coda': 'spare',
                  'statement': 'punctuated'}.get(purpose)
    return draw(law, address, options, weights=[domain.count(x) for x in options],
                costs=[7*int(preference is not None and x != preference)
                       + 5*int(x == previous and purpose != 'return') for x in options])


def moving_players(law, address, leader, players, *, activity, previous=()):
    """Choose the size of the moving layer, then its actual participants.

    A free draw treats a thin opening and a full texture equally even for a
    large ensemble. A response or another compulsory placement can still
    activate a sustained part. No held note or sounding event is removed.
    """
    others = [p for p in players if p != leader]
    n = len(others)
    aim = {'spare': n//4, 'punctuated': (n+1)//2, 'flow': (3*n+3)//4}[activity]
    count = draw(law, [*address, 'width'], tuple(range(n+1)),
                 costs=[7*abs(j-aim) for j in range(n+1)])
    result = [leader]
    for j in range(count):
        owner = draw(law, [*address, 'owner', j], others,
                     costs=[5*int(p in previous) for p in others])
        result.append(owner)
        others.remove(owner)
    return tuple(result)


def short_phrases(selection, count):
    """Acyclic form for pulse-driven scores, including one-bar evocations.

    There is no obligate two-bar harmonic cadence on these routes. A
    reference addresses a real earlier phrase, not always the first bar.
    """
    from .rule_sampling import address, choose
    from .selection_law import episode
    if not 4 <= count <= 32:
        raise ValueError('PULSE_PHRASE_SCOPE')
    law = episode(selection, 'structure', 'pulse_phrases')
    key = address(selection, 'structure', 'pulse_phrases')
    sizes = tuple(range(2, min(count-1, 3+int(selection['difficulty'][1]))+1))
    size = draw(law, [*key, 'count'], sizes, costs=[2*abs(count-2*n) for n in sizes])
    lengths = []
    left = count
    for j in range(size-1):
        n = size-1-j
        domain = tuple(range(1, left-n+1))
        length = choose([*key, 'length', j], domain,
                        weights=[suffix_count(left-k, (1,)*n) for k in domain],
                        costs=None if law == 'free' else [abs(2*k-4) for k in domain])
        lengths.append(length)
        left -= length
    lengths.append(left)
    result, parents = [], []
    start = 1
    for j, length in enumerate(lengths):
        origin = earlier_source(law, [*key, 'origin', j], lengths, parents,
                                can_start=True, prefer_return=j == size-1)
        if not j:
            function = opening(law, [*key, 'start'], has_following=True)
        elif origin is not None:
            function = draw(law, [*key, 'exchange', j], ('return', 'development', 'response'),
                costs=(5*int(j-origin < 2), 3*int(j == size-1), 0))
        else:
            options = ['contrast', 'coda' if j == size-1 else 'transition']
            if not any(s['function']=='statement' for s in result):
                options.append('statement')
            function = draw(law, [*key, 'new', j], options)
        result.append(dict(section_id='s'+str(j+1), start_measure=start,
                           measure_count=length, function=function,
                           **({'origin_index':origin} if origin is not None else {})))
        start += length
        parents.append(origin)
    return result


def pulse_activity(selection, voice, role, section, local, root, previous):
    """Independent rates around a cue. One free vote per legal activity.

    Returning material reuses the addressed contour. A response exchanges
    the foreground and an accompaniment even when the meter is unchanged.
    """
    from .rule_sampling import address
    from .selection_law import episode
    purpose = section['function']
    domain = ('sparse', 'dense', 'response', 'release')
    supporting = role in ('bass', 'broken_chord', 'kick_rhythm', 'inner')
    focus = ('dense' if (purpose in ('response','transition')) == supporting
             else 'response')
    if purpose in ('introduction', 'coda'):
        focus = 'sparse' if not local else 'release'
    level = int(selection['difficulty'][1])
    return draw(episode(selection, 'activity', root),
                address(selection, 'activity', voice, root, local), domain,
                weights=(6-level, level, 4, 2),
                costs=[6*int(x != focus) + 2*int(previous == x) for x in domain])
