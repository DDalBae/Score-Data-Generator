"""Bounded synthetic tempo integrals, independent of engraving and audio.

Rational period curves stay Fraction-valued. A logarithmic BPM integral is
explicitly Decimal-valued; it is never disguised as an exact rational.
"""
from decimal import Decimal, localcontext
from fractions import Fraction

LAWS = frozenset({'linear_quarter_period', 'smoothstep_quarter_period', 'linear_quarter_bpm'})


def decimal(value):
    if type(value) is Decimal:
        return value
    if type(value) is not Fraction:
        raise ValueError('TEMPO_EXACT_NUMBER_REQUIRED')
    with localcontext() as ctx:
        ctx.prec = 50
        return Decimal(value.numerator) / Decimal(value.denominator)


def add(left, right):
    if type(left) is Fraction and type(right) is Fraction:
        return left + right
    with localcontext() as ctx:
        ctx.prec = 50
        return decimal(left) + decimal(right)


def integral(law, length, offset, rate0, rate1):
    if (law not in LAWS or any(type(v) is not Fraction for v in (length, offset, rate0, rate1))
            or length <= 0 or not 0 <= offset <= length or min(rate0, rate1) <= 0):
        raise ValueError('TEMPO_INTEGRAL_ARGUMENT')
    tau0, tau1 = 60 / rate0, 60 / rate1
    x = offset / length
    if law == 'linear_quarter_period':
        return length * (tau0 * x + (tau1 - tau0) * x * x / 2)
    if law == 'smoothstep_quarter_period':
        return length * (tau0 * x + (tau1 - tau0) * (x ** 3 - x ** 4 / 2))
    if rate0 == rate1:
        return tau0 * offset
    with localcontext() as ctx:
        ctx.prec = 50
        k = decimal((rate1 - rate0) / length)
        return Decimal(60) / k * (decimal(rate0 + (rate1 - rate0) * x) / decimal(rate0)).ln()


def wire(value):
    if type(value) is Fraction:
        return {'numerator': value.numerator, 'denominator': value.denominator}
    if type(value) is Decimal and value.is_finite():
        return {'decimal_seconds': str(value), 'precision': 50}
    raise ValueError('TEMPO_EXACT_NUMBER_REQUIRED')


def unwire(value):
    if set(value) == {'numerator', 'denominator'}:
        return Fraction(value['numerator'], value['denominator'])
    if set(value) == {'decimal_seconds', 'precision'} and value['precision'] == 50:
        result = Decimal(value['decimal_seconds'])
        if result.is_finite():
            return result
    raise ValueError('TEMPO_TIMING_NUMBER')
