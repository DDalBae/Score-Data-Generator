"""Explicit weak radial camera intent; historical omitted geometry is unchanged."""
import math

RADIAL_POLICY = "radial-camera-v1"


def normalize_radial(value):
    if value is None:
        return None
    if type(value) is not dict or set(value) - {"policy_id", "k1", "k2", "principal_point_uv"}:
        raise ValueError("RADIAL_POLICY_FIELDS")
    if value.get("policy_id") != RADIAL_POLICY:
        raise ValueError("RADIAL_POLICY_ID")
    k1, k2 = value.get("k1", 0.), value.get("k2", 0.)
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (k1, k2)) or abs(k1) > .12 or abs(k2) > .04:
        raise ValueError("RADIAL_COEFFICIENT_DOMAIN")
    point = value.get("principal_point_uv", [.5, .5])
    if type(point) not in (list, tuple) or len(point) != 2 or any(
        type(v) not in (int, float) or not math.isfinite(v) or not .25 <= v <= .75 for v in point):
        raise ValueError("RADIAL_PRINCIPAL_POINT_DOMAIN")
    return {"policy_id": RADIAL_POLICY, "k1": float(k1), "k2": float(k2),
            "principal_point_uv": [float(v) for v in point]}


def quadratic_range(a, b, c, upper):
    """Extrema over the complete squared-radius interval, not a sampled grid."""
    points = [0., upper]
    if c and 0 < -b / (2 * c) < upper:
        points.append(-b / (2 * c))
    values = [a + b * t + c * t * t for t in points]
    return min(values), max(values)
