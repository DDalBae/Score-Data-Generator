"""Pure world-sheet pigment fields shared by producers and independent readers."""
import math

def _flow_distance(u, v, points, aspect, *, return_progress=False):
    import numpy as np
    best = np.full(np.broadcast_shapes(u.shape, v.shape), 10.)
    progress = np.zeros_like(best) if return_progress else None
    lengths = [math.hypot(b[0]-a[0], (b[1]-a[1])*aspect) for a,b in zip(points,points[1:])] if return_progress else ()
    total, elapsed = sum(lengths), 0.
    if len(points) == 1:
        distance = np.hypot(u - points[0][0], (v - points[0][1]) * aspect)
        return (distance, progress) if return_progress else distance
    for index, (a, b) in enumerate(zip(points, points[1:])):
        dx, dy = b[0] - a[0], (b[1] - a[1]) * aspect
        square = dx * dx + dy * dy
        if square <= 1e-24:
            continue
        x, y = u - a[0], (v - a[1]) * aspect
        t = np.clip((x * dx + y * dy) / square, 0, 1)
        distance = np.hypot(x - t * dx, y - t * dy)
        if return_progress:
            progress = np.where(distance < best, (elapsed+t*lengths[index])/max(total,1e-24), progress)
            elapsed += lengths[index]
        best = np.minimum(best, distance)
    return (best, progress) if return_progress else best


def liquid_fields(u, v, plan):
    """Continuous boundaries are evaluated at output source resolution, not upscaled masks."""
    import numpy as np
    from .texture import correlated_field
    radius, aspect = plan["radius_page_width"], plan["page_aspect"]
    x, y = (u - plan["center_uv"][0]) / radius, (v - plan["center_uv"][1]) * aspect / radius
    broad = correlated_field(x, y, plan["seed"], 1.6)
    fine = correlated_field(x, y, plan["seed"] + 81, 8.)
    effect = plan["effect"]
    if effect == "coffee_ring":
        radial = np.hypot(x, y / plan["ring_aspect"])
        shore = radial - (1 + .045 * (broad - .5))
        angle = np.arctan2(y, x) - plan["ring_angle"]
        gap = np.clip((np.abs(np.arctan2(np.sin(angle), np.cos(angle))) - plan["ring_gap"]) * 8, 0, 1)
        width = .012 + .016 * fine
        contact = np.exp(-.5 * (shore / width)**2) * gap
        shifted = .24 * np.exp(-.5 * ((shore + .06) / (width * .65))**2) * gap
        support = np.clip(contact + shifted, 0, 1)
        return support, support * (.4 + .6 * fine), support * plan["drying_fraction"]
    signed = np.full(np.broadcast_shapes(u.shape, v.shape), -20.)
    if effect not in {"poured_trail", "edge_spill"}:
        for cx, cy, r, stretch, angle in plan["blobs"]:
            a = (x - cx) * math.cos(angle) + (y - cy) * math.sin(angle)
            b = (-(x - cx) * math.sin(angle) + (y - cy) * math.cos(angle)) / stretch
            d = (r - np.hypot(a, b)) * radius
            k = radius * .07
            blend = np.clip(.5 + .5 * (d - signed) / k, 0, 1)
            signed = signed * (1 - blend) + d * blend + k * blend * (1 - blend)
    if plan["flow"]:
        points = plan["flow"]["points_uv"]
        width = radius * (.11 + .035 * broad)
        signed = np.maximum(signed, width - _flow_distance(u, v, points, aspect))
        # The terminal pooled lobe is contiguous with the connected trail.
        end = points[-1]
        pool = radius * .43 - np.hypot(u - end[0], (v - end[1]) * aspect)
        signed = np.maximum(signed, pool)
    signed += radius * (.037 * (broad - .5) + .012 * (fine - .5))
    edge = plan["rim_width_page_width"]
    support = np.clip(.5 + signed / (edge * 1.3), 0, 1)
    shore = np.exp(-.5 * ((signed - edge) / (edge * (.6 + fine)))**2)
    retreat = np.exp(-.5 * ((signed - radius * (.08 + .1 * broad)) / (edge * 1.5))**2)
    deposited = np.maximum(shore, retreat * .48) * plan["drying_fraction"]
    support = np.maximum(support, deposited)
    interior = .07 if effect == "water_tide" else .56
    pigment = np.minimum(support, np.clip(support * (interior * (.55 + .4 * broad + .2 * fine)) + deposited * .48, 0, 1))
    return support, pigment, deposited


