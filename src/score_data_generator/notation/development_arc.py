"""Shared selection of earlier material in an ordered, acyclic score plan."""
from .selection_law import draw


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
