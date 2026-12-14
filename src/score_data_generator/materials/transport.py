"""Shared bounded downhill paper-UV paths using the actual world surface metric.

This is a gravity-consistent procedural path, not a mass-conserving fluid solver.
Source UV is never replaced by camera coordinates or an assumed screen-down axis.
"""
from math import cos, hypot, isfinite, sin, sqrt


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def gravity_uv_direction(surface, u, v, gravity):
    su, sv = surface.tangent_uv(u, v)
    aa, ab, bb = _dot(su, su), _dot(su, sv), _dot(sv, sv)
    determinant = aa * bb - ab * ab
    if not isfinite(determinant) or determinant <= 1e-15:
        raise ValueError("LIQUID_TRANSPORT_DEGENERATE_METRIC")
    ga, gb = _dot(gravity, su), _dot(gravity, sv)
    return ((bb * ga - ab * gb) / determinant, (aa * gb - ab * ga) / determinant)


def steered_uv_direction(direction, su, sv, theta):
    """Rotate a physical world tangent, then invert the actual surface metric."""
    aa, ab, bb = _dot(su, su), _dot(su, sv), _dot(sv, sv)
    determinant = aa*bb-ab*ab
    normal = _cross(su, sv)
    normal_size = sqrt(_dot(normal, normal))
    if not isfinite(determinant) or determinant <= 1e-15 or not isfinite(normal_size) or normal_size <= 1e-12:
        raise ValueError('LIQUID_TRANSPORT_DEGENERATE_METRIC')
    world = tuple(direction[0]*a+direction[1]*b for a,b in zip(su,sv))
    size = sqrt(_dot(world,world))
    if not isfinite(size):
        raise ValueError('LIQUID_TRANSPORT_DEGENERATE_METRIC')
    if size <= 1e-12:
        return (0.,0.)  # existing trace loop records a stationary termination
    downhill = tuple(v/size for v in world)
    n = tuple(v/normal_size for v in normal)
    q = _cross(n,downhill)
    cosine, sine = cos(theta), sin(theta)
    h = tuple(cosine*d+sine*side for d,side in zip(downhill,q))
    ha,hb = _dot(h,su),_dot(h,sv)
    return ((bb*ha-ab*hb)/determinant,(aa*hb-ab*ha)/determinant)


def trace_liquid_path(surface, center_uv, direction_uv, length_page_width, *, history, gravity_world,
        heading_plan=None):
    width, height = surface.width_mm, surface.height_mm
    if not all(isfinite(v) and v > 0 for v in (width, height)):
        raise ValueError("LIQUID_TRANSPORT_WORLD_DIMENSIONS")
    points = [tuple(center_uv)]
    curved = history == "spilled_on_curved_surface"
    position = surface.position_uv if curved else lambda u, v: (u * width, v * height, 0.)
    tangent = surface.tangent_uv if curved else lambda u, v: ((width, 0., 0.), (0., height, 0.))
    start_world = position(*points[0])
    potential = [-_dot(gravity_world, start_world)]
    requested = length_page_width * width
    remaining = requested
    edge_reached = False
    stationary_steps = 0
    steering = heading_plan is not None and heading_plan['max_turn_degrees'] > 0
    if steering:
        from .runoff import heading_at
    for _ in range(255 if steering else 256):
        if remaining <= 1e-9:
            break
        u, v = points[-1]
        direction = (gravity_uv_direction(surface, u, v, gravity_world)
            if curved else tuple(direction_uv))
        su, sv = tangent(u, v)
        if steering:
            direction = steered_uv_direction(direction,su,sv,
                heading_at(heading_plan,(requested-remaining)/requested))
        world_direction = tuple(direction[0] * a + direction[1] * b for a, b in zip(su, sv))
        norm = sqrt(_dot(world_direction, world_direction))
        if norm <= 1e-12:
            stationary_steps += 1
            break
        step_mm = min(width / 128, remaining)
        du, dv = (step_mm * d / norm for d in direction)
        boundary = min(1., *((1 - a) / d if d > 0 else -a / d for a, d in ((u, du), (v, dv)) if d))
        du, dv = du * boundary, dv * boundary
        # Piecewise surface tangents can change at triangle edges. Backtrack
        # only the deterministic integration step, never change gravity/seed.
        accepted = False
        for _ in range(16):
            candidate = (min(1., max(0., u + du)), min(1., max(0., v + dv)))
            p = -_dot(gravity_world, position(*candidate))
            if not curved or p <= potential[-1] + 1e-10:
                accepted = True
                break
            du, dv = du / 2, dv / 2
        if not accepted or hypot(du, dv) <= 1e-12:
            stationary_steps += 1
            break
        segment = sqrt(sum((a - b)**2 for a, b in zip(position(*candidate), position(u, v))))
        points.append(candidate)
        potential.append(p)
        remaining -= segment
        if candidate[0] in (0., 1.) or candidate[1] in (0., 1.):
            edge_reached = True
            break
    result = {"points_uv": [list(p) for p in points], "history": history,
        "gravity_world": list(gravity_world), "edge_reached": edge_reached,
        "requested_length_page_width": length_page_width,
        "traced_world_length_mm": requested - remaining,
        "world_potential_start_end": [potential[0], potential[-1]],
        "maximum_uphill_potential_step": max((b - a for a, b in zip(potential, potential[1:])), default=0.),
        "stationary_steps": stationary_steps,
        "method": ("actual_surface_metric_downhill_bounded_polyline_no_fluid_mass_conservation" if curved
            else "flat_paper_metric_directed_path_before_deformation_no_fluid_mass_conservation")}
    if steering:
        result['termination_reason'] = ('length_complete' if remaining <= 1e-9 else
            'boundary' if edge_reached else 'stationary' if stationary_steps else 'point_limit')
        result['requested_length_mm'] = requested
    return result
