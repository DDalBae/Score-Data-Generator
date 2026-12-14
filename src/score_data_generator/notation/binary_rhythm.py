"""Pure wire durations shared by producers and isolated metadata readers."""
from fractions import Fraction


def split_binary(total, *, max_dots=2):
    if total <= 0:
        return ()
    options = sorted(((base, dots, Fraction(1,base) * sum(
        (Fraction(1,2**dot) for dot in range(dots+1)), Fraction(0)))
        for base in (1,2,4,8,16,32,64) for dots in range(max_dots + 1)), key=lambda d:(-d[2],d[1]))
    result=[]
    for base,dots,effective in options:
        while effective <= total:
            result.append((base,dots,None));total-=effective
    if total:
        raise ValueError('UNSUPPORTED_BINARY_RHYTHM_REMAINDER')
    return tuple(result)
