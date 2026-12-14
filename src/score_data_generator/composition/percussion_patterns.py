"""Exact-time simple/compound-meter rhythm cells, without serializing kit voices."""
from fractions import Fraction


def metered_bases(rng, count, unit, density, *, kick):
    if unit == 8:
        choices = {"sparse": ((4, 8),), "medium": ((8, 8, 8), (8, 16, 16, 8)),
                   "dense": ((16, 16, 16, 16, 16, 16), (8, 16, 16, 8))}
        cells = [rng.choice(choices["sparse" if kick else density]) for _ in range(count // 3)]
    else:
        choices = {"sparse": ((4,),), "medium": ((8, 8), (4,)),
                   "dense": ((16, 16, 16, 16), (8, 16, 16), (16, 16, 8))}
        cells = [rng.choice(choices["sparse" if kick else density]) for _ in range(count)]
        if not kick:
            cells[0] = (8, 8) if density == "sparse" else cells[0]
    # The last beat is an unbeamed duration for a measured single-note roll.
    # In compound meter its quarter+eighth preserves all three eighth units.
    if not kick:
        cells[-1] = (4, 8) if unit == 8 else (4,)
    bases = [base for cell in cells for base in cell]
    if sum((Fraction(1, base) for base in bases), Fraction()) != Fraction(count, unit):
        raise ValueError("PERCUSSION_RHYTHM_CELL_TIME")
    return bases


def metered_instrument(measure, ordinal, *, toms):
    instruments = ("cymbal", "open_hi_hat", "closed_hi_hat", "snare", "tom") if toms else (
        "cymbal", "open_hi_hat", "closed_hi_hat", "snare")
    return instruments[((measure - 1) * 3 + ordinal) % len(instruments)]
