"""Exact piecewise cubic displacement of a native filled slur ribbon.

Both opposite edges receive the same parametric translation. Local bumps
preserve endpoints and derivatives. A TAB tip can instead attach outside
its own beam at the same x. All variants preserve the paired-edge vector.
The operation is bounded engraving, never a change to a source relation.
"""
from math import hypot, isfinite, sqrt

from .readability_paths import path_segments


def cubic(points, t):
    u = 1 - t
    return tuple(u ** 3 * points[0][k] + 3 * u * u * t * points[1][k]
        + 3 * u * t * t * points[2][k] + t ** 3 * points[3][k] for k in (0, 1))


def derivative(points, t):
    u = 1 - t
    return tuple(3 * u * u * (points[1][k] - points[0][k])
        + 6 * u * t * (points[2][k] - points[1][k])
        + 3 * t * t * (points[3][k] - points[2][k]) for k in (0, 1))


def cubic_bounds(curve):
    """Coordinate extrema of the actual cubic, not its control hull."""
    extrema=[]
    for k in (0, 1):
        p0,p1,p2,p3=(p[k] for p in curve)
        a=-p0+3*p1-3*p2+p3
        b=2*(p0-2*p1+p2)
        c=p1-p0
        roots=[]
        if abs(a)<1e-14:
            if abs(b)>1e-14:roots=[-c/b]
        else:
            discriminant=b*b-4*a*c
            if discriminant>=0:
                root=sqrt(discriminant)
                roots=[(-b-root)/(2*a),(-b+root)/(2*a)]
        values=[p0,p3]+[cubic(curve,t)[k] for t in roots if 0<t<1]
        extrema.append((min(values),max(values)))
    return extrema[0][0],extrema[1][0],extrema[0][1],extrema[1][1]


def native_ribbon(data, matrix):
    contours = path_segments(data)
    if len(contours) != 1 or len(contours[0]) != 2 or any(len(c) != 4 for c in contours[0]):
        raise ValueError("UNSUPPORTED_FINAL_SLUR_NATIVE_RIBBON")
    front, back = contours[0]
    if front[0] != back[-1] or front[-1] != back[0]:
        raise ValueError("FINAL_SLUR_RIBBON_ENDPOINT_MISMATCH")
    curves = tuple(tuple(matrix.apply(*p) for p in curve) for curve in (front, tuple(reversed(back))))
    if any(not all(a[0] < b[0] for a, b in zip(curve, curve[1:])) for curve in curves):
        raise ValueError("UNSUPPORTED_FINAL_SLUR_NONMONOTONE_RIBBON")
    return curves


def parameter_at_x(curve, x):
    low, high = 0., 1.
    for _ in range(48):
        middle = (low + high) / 2
        if cubic(curve, middle)[0] < x:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def displacement(bumps, t):
    value = slope = 0.
    for a, b, c, d, height in bumps:
        if a < t < b:
            u = (t - a) / (b - a)
            value += height * u * u * (3 - 2 * u)
            slope += height * 6 * u * (1 - u) / (b - a)
        elif b <= t <= c:
            value += height
        elif c < t < d:
            u = (d - t) / (d - c)
            value += height * u * u * (3 - 2 * u)
            slope -= height * 6 * u * (1 - u) / (d - c)
    return value, slope


def displaced_segments(curve, bumps):
    """Cubic Hermite conversion is exact on every declared bump interval."""
    knots = sorted({0., 1., *(t for row in bumps for t in row[:4])})
    result = []
    for a, b in zip(knots, knots[1:]):
        pa, pb = cubic(curve, a), cubic(curve, b)
        da, db = derivative(curve, a), derivative(curve, b)
        ya, va = displacement(bumps, a)
        yb, vb = displacement(bumps, b)
        pa, pb = (pa[0], pa[1] + ya), (pb[0], pb[1] + yb)
        da, db = (da[0], da[1] + va), (db[0], db[1] + vb)
        result.append((pa, tuple(pa[k] + (b - a) * da[k] / 3 for k in (0, 1)),
            tuple(pb[k] - (b - a) * db[k] / 3 for k in (0, 1)), pb))
    return tuple(result)


def ribbon_path(curves, bumps, inverse, *, max_shift_px):
    for a, b, c, d, height in bumps:
        if (not all(isfinite(v) for v in (a, b, c, d, height)) or not 0 < a < b <= c < d < 1):
            raise ValueError("FINAL_SLUR_INVALID_DISPLACEMENT_SUPPORT")
    knots = sorted({0., 1., *(t for row in bumps for t in row[:4])})
    for a, b in zip(knots, knots[1:]):
        ya, va = displacement(bumps, a)
        yb, vb = displacement(bumps, b)
        # Exact cubic convex-hull bound permits separate local bumps without
        # incorrectly adding their maxima across disjoint horizontal spans.
        controls = ya, ya + (b - a) * va / 3, yb - (b - a) * vb / 3, yb
        if max(map(abs, controls)) > max_shift_px:
            raise ValueError("FINAL_SLUR_DISPLACEMENT_BUDGET")
    front, back = (displaced_segments(curve, bumps) for curve in curves)
    segments = (*front, *(tuple(reversed(s)) for s in reversed(back)))
    def point(p):
        return ",".join(format(v, ".12g") for v in inverse.apply(*p))
    return "M" + point(segments[0][0]) + " " + " ".join(
        "C" + " ".join(point(p) for p in segment[1:]) for segment in segments)


def tie_crest(curves, bumps):
    """Count changes of travel normal to the endpoint chord of a TAB tie.

    Each displaced edge is exactly piecewise cubic. The normal velocity of
    its midline is quadratic per piece. Its signs in time order are fixed
    by the two endpoints and any interior vertex, even for a sloping tie.
    Initial and final stationary points do not introduce extra turns.
    """
    front, back = [displaced_segments(curve, bumps) for curve in curves]
    start, end = front[0][0], front[-1][-1]
    dx, dy = end[0]-start[0], end[1]-start[1]
    epsilon = max(1., dx*dx + dy*dy)*1e-10
    signs = []
    for outer, inner in zip(front, back, strict=True):
        points = [((p[0]+q[0])*.5, (p[1]+q[1])*.5) for p, q in zip(outer, inner, strict=True)]
        a, b, c = (dx*(q[1]-p[1])-dy*(q[0]-p[0]) for p, q in zip(points, points[1:]))
        values = [a]
        quadratic = a - 2*b + c
        if quadratic:
            t = (a-b)/quadratic
            if 0 < t < 1:
                values.append((1-t)**2*a + 2*t*(1-t)*b + t*t*c)
        values.append(c)
        for v in values:
            if abs(v) > epsilon and (not signs or signs[-1] != (v > 0)):
                signs.append(v > 0)
    if len(signs) != 2:
        raise ValueError('TAB_TIE_SINGLE_CREST_REQUIRED')
    return dict(chord_normal_turns=1, paired_segments=len(front),
                model='piecewise_cubic_midline')


def ribbon_shape_checks(curves, bumps, *, modified_curves=None):
    """Bounded interior samples supplement exact paired-vector preservation."""
    ratios = []
    for n in range(1, 256):
        t = n / 256
        a, b = (cubic(c, t) for c in curves)
        width = b[0] - a[0], b[1] - a[1]
        da, db = (derivative(c, t) for c in curves)
        tangent = tuple((da[k] + db[k]) / 2 for k in (0, 1))
        slope = displacement(bumps, t)[1]
        modified = (tuple(sum(derivative(c, t)[k] for c in modified_curves)/2 for k in (0, 1))
            if modified_curves is not None else (tangent[0], tangent[1] + slope))
        cross = lambda v: v[0] * width[1] - v[1] * width[0]
        original = cross(tangent) / hypot(*tangent)
        changed = cross(modified) / hypot(*modified)
        if abs(original) < 1e-10 or original * changed <= 0:
            raise ValueError("FINAL_SLUR_RIBBON_THICKNESS_ORIENTATION")
        ratios.append(changed / original)
    if min(ratios) < .65 or max(ratios) > 1.5:
        raise ValueError("FINAL_SLUR_RIBBON_NORMAL_THICKNESS")
    return {"interior_samples": len(ratios), "min_normal_thickness_ratio": min(ratios),
        "max_normal_thickness_ratio": max(ratios), "paired_vector_preservation": "EXACT",
        "endpoint_position_and_tangent_preservation": "EXACT" if modified_curves is None else
            "EXACT_POSITIONS_BOUNDED_TANGENT_ADJUSTMENT"}


def smooth_ribbon(curves, height, *, max_shift_px):
    """Translate both interior controls together, never make a local notch.

    The actual displacement is 3*h*t*(1-t), bounded exactly by 3*abs(h)/4.
    Endpoints, horizontal coordinates and the paired width vector stay exact.
    Endpoint tangents may change: keeping them fixed caused the local notch.
    """
    if not isfinite(height) or .75 * abs(height) > max_shift_px:
        raise ValueError('FINAL_SLUR_DISPLACEMENT_BUDGET')
    return tuple(tuple((x, y + (height if i in (1, 2) else 0.))
        for i, (x, y) in enumerate(curve)) for curve in curves)


def smooth_path(curves, inverse):
    def point(p):
        return ','.join(format(v, '.12g') for v in inverse.apply(*p))
    front, back = curves
    return 'M' + point(front[0]) + ' C' + ' '.join(point(p) for p in front[1:]) + ' C' + ' '.join(
        point(p) for p in reversed(back[:-1]))


def beam_crossings(data, matrix, strips):
    """Resolved fill intersections only, with flattening error discounted."""
    from .readability_paths import penetration_witness, transformed_contours
    ribbon = transformed_contours(data, matrix)
    if not ribbon:
        raise ValueError('FINAL_SLUR_UNRESOLVED_FILL')
    return {key for key, polygons in strips.items() for poly in polygons
            if (penetration_witness(ribbon, (poly,), .1)
                or penetration_witness((poly,), ribbon, .1))}


def outside_beam_tips(data, matrix, strips, ends, side, clearance, limit):
    """Lift only tips on an intersected anchor beam, in clean pixels.

    Match the orientation of the native arch. Its two interior controls
    and all x coordinates stay fixed. A failed bound is not a valid repair.
    """
    crossed = beam_crossings(data, matrix, strips)
    if not crossed:
        return None
    curves = native_ribbon(data, matrix)
    if side not in (-1, 1) or not 0 < clearance < limit:
        raise ValueError('TAB_SLUR_INVALID_BEAM_SIDE')
    shifts = [0., 0.]
    for i, key in enumerate(ends):
        if key in crossed:
            _, start_y = curves[0][i*3]
            edge = max(side*y for poly in strips[key] for _, y in poly)
            shifts[i] = side * max(0., edge + clearance - side*start_y)
    if max(map(abs, shifts)) > limit:
        raise ValueError('FINAL_SLUR_DISPLACEMENT_BUDGET')
    adjusted = tuple(tuple((x, y + dy) for (x, y), dy in
        zip(c, (shifts[0], 0., 0., shifts[1]), strict=True)) for c in curves)
    new = smooth_path(adjusted, matrix.inverse())
    arc_shape_checks(new, matrix)
    if beam_crossings(new, matrix, strips):
        raise ValueError('TAB_SLUR_BEAM_NOT_CLEARED')
    checks = ribbon_shape_checks(curves, (), modified_curves=adjusted)
    checks['endpoint_position_and_tangent_preservation'] = 'SAME_X_BOUNDED_BEAM_SIDE_ATTACHMENT'
    return new, shifts, crossed, checks


def correct_tip_overhang(data, matrix, staff_space):
    """Move paired control points together for a slight outward endpoint tangent.

    No change to endpoint positions or the paired width vector. Only an
    endpoint control just beyond its anchor is eligible. Reversed interiors,
    large hooks and discontinuous ribbons are left for ordinary rejection.
    """
    contours = path_segments(data)
    if len(contours) != 1 or len(contours[0]) != 2 or any(len(c) != 4 for c in contours[0]):
        return None
    front, back = contours[0]
    if front[0] != back[-1] or front[-1] != back[0]:
        return None
    curves = tuple(tuple(matrix.apply(*p) for p in c) for c in (front, reversed(back)))
    left, right = curves[0][0][0], curves[0][-1][0]
    if left >= right or any(c[1][0] >= c[2][0] for c in curves):
        return None
    start = left - min(c[1][0] for c in curves)
    end = right - max(c[2][0] for c in curves)
    if start < 0 and end > 0:
        return None
    inset = (right - left) / 512
    dx = (0., start + inset if start >= 0 else 0., end - inset if end <= 0 else 0., 0.)
    if max(map(abs, dx)) > min(staff_space / 5, (right - left) / 10):
        return None
    adjusted = tuple(tuple((x + dx[i], y) for i, (x, y) in enumerate(c)) for c in curves)
    new_path = smooth_path(adjusted, matrix.inverse())
    checks = ribbon_shape_checks(curves, (), modified_curves=adjusted)
    checks['arc'] = arc_shape_checks(new_path, matrix)
    return new_path, dx[1:3], checks


def _curvature_range(curve):
    # cross(B', B'') is quadratic (its cubic coefficients cancel). Its
    # extrema, not a screen-y sample grid, determine the curvature signs.
    def value(t):
        first = derivative(curve, t)
        second = tuple(6 * ((1-t) * (curve[2][k]-2*curve[1][k]+curve[0][k])
            + t * (curve[3][k]-2*curve[2][k]+curve[1][k])) for k in (0, 1))
        return first[0]*second[1]-first[1]*second[0]
    a, mid, end = value(0.), value(.5), value(1.)
    quadratic = 2*(end+a-2*mid)
    linear = end-a-quadratic
    values = [a, end]
    if quadratic:
        vertex = -linear/(2*quadratic)
        if 0 < vertex < 1:
            values.append(value(vertex))
    return min(values), max(values)


def arc_shape_checks(data, matrix, *, ordinary=True):
    """Inspect actual final filled path, independently of any repair receipt.

    Ordinary same-staff fragments must be x-monotone, continuous ribbons with
    one signed curvature orientation and one side of their endpoint chord.
    Sloped endpoints are allowed; absolute screen-y extrema are irrelevant.
    Cross-staff fragments retain ribbon/continuity checks but have no imposed
    single-arc contract. This is geometry, not universal exact-ink clearance.
    """
    contours = path_segments(data)
    if (len(contours) != 1 or not contours[0] or len(contours[0]) % 2
            or any(len(c) != 4 for c in contours[0])):
        raise ValueError('FINAL_SLUR_SHAPE_RIBBON')
    n = len(contours[0])//2
    front = tuple(tuple(matrix.apply(*p) for p in c) for c in contours[0][:n])
    back = tuple(tuple(matrix.apply(*p) for p in reversed(c)) for c in reversed(contours[0][n:]))
    scale = max(1., hypot(front[-1][-1][0]-front[0][0][0], front[-1][-1][1]-front[0][0][1]))
    epsilon = scale*1e-8
    close = lambda a, b: hypot(a[0]-b[0], a[1]-b[1]) <= epsilon
    if not close(front[0][0], back[0][0]) or not close(front[-1][-1], back[-1][-1]):
        raise ValueError('FINAL_SLUR_SHAPE_ENDPOINTS')
    for edge in (front, back):
        if any(not all(a[0] < b[0] for a, b in zip(c, c[1:])) for c in edge):
            raise ValueError('FINAL_SLUR_SHAPE_LOOP')
        for left, right in zip(edge, edge[1:]):
            a, b = derivative(left, 1.), derivative(right, 0.)
            if (not close(left[-1], right[0])
                    or abs(a[0]*b[1]-a[1]*b[0]) > 1e-7*hypot(*a)*hypot(*b)):
                raise ValueError('FINAL_SLUR_SHAPE_CREASE')
    center = tuple(tuple(((a[0]+b[0])/2, (a[1]+b[1])/2) for a, b in zip(f, r))
        for f, r in zip(front, back))
    thickness=[]
    for f, r, middle in zip(front, back, center):
        for i in range(1, 32):
            t=i/32
            a,b=cubic(f,t),cubic(r,t)
            tangent=derivative(middle,t)
            thickness.append((tangent[0]*(b[1]-a[1])-tangent[1]*(b[0]-a[0]))/hypot(*tangent))
    if any(abs(v) <= epsilon*1e-3 for v in thickness) or min(thickness)*max(thickness) <= 0:
        raise ValueError('FINAL_SLUR_SHAPE_EDGE_CROSSING')
    start, end = center[0][0], center[-1][-1]
    chord = end[0]-start[0], end[1]-start[1]
    offsets = [(chord[0]*(p[1]-start[1])-chord[1]*(p[0]-start[0]))/hypot(*chord)
        for curve in center for p in curve]
    low, high = zip(*(_curvature_range(curve) for curve in center))
    curvature_epsilon = scale**2*1e-7
    if ordinary and (min(low) < -curvature_epsilon and max(high) > curvature_epsilon):
        raise ValueError('FINAL_SLUR_SHAPE_CURVATURE_REVERSAL')
    if ordinary and min(offsets) < -epsilon and max(offsets) > epsilon:
        raise ValueError('FINAL_SLUR_SHAPE_CHORD_CROSSING')
    return {'scope': 'ordinary_same_staff_arc' if ordinary else 'cross_staff_ribbon',
        'paired_segments': n, 'endpoint_chord_length_px': hypot(*chord),
        'signed_normal_control_hull_px': [min(offsets), max(offsets)],
        'curvature_numerator_range': [min(low), max(high)],
        'actual_path_checked': True, 'exact_ink_clearance': 'NOT_COMPUTED'}
