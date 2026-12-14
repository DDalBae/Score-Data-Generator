"""Finite placement of a fixed diamond using actual final-frame envelopes.

Envelope separation is conservative layout evidence, never exact-ink coverage.
The ordinary final ink/readability gate remains independently mandatory.
"""
from math import isfinite

CLEARANCE_SPACES = .22


def choose_placement(base, diamond, obstacles, space, page):
    boxes = [base, diamond, page, *obstacles]
    if (not isfinite(space) or space <= 0 or any(len(b) != 4
            or not all(isfinite(x) for x in b) or b[0] >= b[2] or b[1] >= b[3] for b in boxes)):
        raise ValueError('TAB_HARMONIC_PLACEMENT_ACTUAL_GEOMETRY')
    bx, by = (base[0]+base[2])/2, (base[1]+base[3])/2
    hx, hy = (diamond[0]+diamond[2])/2, (diamond[1]+diamond[3])/2
    # Original location wins if already legal. Otherwise choose the smallest
    # actual translation among 66 fixed nearby centers; never resize a glyph.
    candidates = {(0., 0.), *((bx+x*space/4-hx, by+y*space/4-hy)
        for x in range(2, 8) for y in range(-5, 6))}
    clearance = CLEARANCE_SPACES*space
    for dx, dy in sorted(candidates, key=lambda p: (p[0]*p[0]+p[1]*p[1], abs(p[1]), p[0], p[1])):
        box = (diamond[0]+dx, diamond[1]+dy, diamond[2]+dx, diamond[3]+dy)
        if (abs(dx) > 2*space or abs(dy) > 2*space
                or not .25 < (hx+dx-bx)/space < 2 or abs(hy+dy-by)/space >= 1.5
                or box[0] < page[0] or box[1] < page[1] or box[2] > page[2] or box[3] > page[3]):
            continue
        if all(box[2]+clearance <= other[0] or other[2]+clearance <= box[0]
                or box[3]+clearance <= other[1] or other[3]+clearance <= box[1]
                for other in (base, *obstacles)):
            return dx, dy
    raise ValueError('TAB_HARMONIC_PLACEMENT_EXHAUSTED')
