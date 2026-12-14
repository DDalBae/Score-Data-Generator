"""Finite ellipse emitters blurred by a normalized disk in their tangent chart.

Circular emitters use exact disk intersection. Ellipse intersections use bounded
one-dimensional quadrature in both axes; this is not a delta point-light model.
"""
import math
from functools import lru_cache

from .light_pose import light_frame, rectangle_footprint
from .radiance import count

FOOTPRINT_MODELS = {
    "rectangle": "angular_rectangle_normalized_compact_cubic_axis_convolution",
    "ellipse": "tangent_plane_ellipse_normalized_uniform_disk_convolution_32_node_symmetric_quadrature",
}


@lru_cache(maxsize=1)
def _nodes():
    import numpy as np
    nodes, weights = np.polynomial.legendre.leggauss(32)
    nodes.flags.writeable = weights.flags.writeable = False
    return nodes, weights


def _circle_overlap(distance, radius, blur):
    import numpy as np
    result = np.zeros_like(distance)
    inside = distance <= abs(radius-blur)
    result[inside] = (min(radius, blur)/blur)**2
    crossing = (~inside) & (distance < radius+blur)
    d = distance[crossing]
    first = np.clip((d*d+radius*radius-blur*blur)/(2*d*radius), -1, 1)
    second = np.clip((d*d+blur*blur-radius*radius)/(2*d*blur), -1, 1)
    product = (-d+radius+blur)*(d+radius-blur)*(d-radius+blur)*(d+radius+blur)
    area = radius*radius*np.arccos(first)+blur*blur*np.arccos(second)-.5*np.sqrt(np.maximum(product, 0))
    result[crossing] = np.clip(area/(math.pi*blur*blur), 0, 1)
    return result


def _ellipse_disk_area(x, y, a, b, blur):
    import numpy as np
    low, high = np.maximum(-a, x-blur), np.minimum(a, x+blur)
    midpoint, half = (low+high)*.5, np.maximum(high-low, 0)*.5
    area = np.zeros_like(x)
    nodes, weights = _nodes()
    for node, weight in zip(nodes, weights, strict=True):
        position = midpoint+half*node
        ellipse_y = b*np.sqrt(np.maximum(1-(position/a)**2, 0))
        disk_y = np.sqrt(np.maximum(blur*blur-(position-x)**2, 0))
        height = np.maximum(0, np.minimum(ellipse_y, y+disk_y)-np.maximum(-ellipse_y, y-disk_y))
        area += weight*height
    return half*area


def ellipse_footprint(reflected, light, roughness, *, frame=None, counters=None):
    import numpy as np
    frame = light_frame(light) if frame is None else frame
    ray = np.asarray(reflected)
    forward = ray @ np.asarray(frame["direction_world"])
    denominator = np.where(forward > 0, forward, 1)
    x = (ray @ np.asarray(frame["first_world"]))/denominator
    y = (ray @ np.asarray(frame["second_world"]))/denominator
    a, b = (math.tan(math.radians(value)/2) for value in light["angular_size_degrees"])
    blur = math.tan(roughness)
    result = np.zeros_like(forward)
    candidate = (forward > 0) & (np.abs(x) < a+blur) & (np.abs(y) < b+blur)
    qx, qy = x[candidate], y[candidate]
    if a == b:
        result[candidate] = _circle_overlap(np.hypot(qx, qy), a, blur)
        count(counters, "sleeve_circle_intersections", qx.size)
        return result
    values = np.zeros_like(qx)
    contained = np.hypot(qx/a, qy/b)+blur/min(a, b) <= 1
    values[contained] = 1
    emitter_inside = np.hypot(qx, qy)+max(a, b) <= blur
    values[emitter_inside] = a*b/(blur*blur)
    boundary = ~(contained | emitter_inside)
    bx, by = qx[boundary], qy[boundary]
    # Symmetrization preserves the ellipse's exact 90-degree axis-exchange
    # convention despite the bounded numerical integration in each direction.
    area = (_ellipse_disk_area(bx, by, a, b, blur)+_ellipse_disk_area(by, bx, b, a, blur))*.5
    values[boundary] = np.clip(area/(math.pi*blur*blur), 0, 1)
    result[candidate] = values
    count(counters, "sleeve_ellipse_boundary_points", bx.size)
    count(counters, "sleeve_ellipse_quadrature_points", 64*bx.size)
    return result


def finite_light_footprint(reflected, light, roughness, *, frame=None, counters=None):
    if light["shape"] == "rectangle":
        return rectangle_footprint(reflected, light, roughness, frame=frame)
    return ellipse_footprint(reflected, light, roughness, frame=frame, counters=counters)
