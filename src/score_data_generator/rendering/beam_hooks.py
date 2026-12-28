"""Align existing native secondary hooks with their source duration stems."""
from math import hypot
from xml.etree import ElementTree as ET

from score_data_generator.geometry.beam_sections import beam_levels_at
from .svg_index import SvgIndex, local_name


POLICY = 'source-owned-singleton-secondary-hook-v1'


def _stem(index, event):
    groups = [g for g in event if 'stem' in g.get('class', '').split() and not index.hidden[g]]
    if len(groups) != 1:
        return None
    shapes = [index.shape_by_element[e] for e in groups[0] if e in index.shape_by_element
              and index.shape_by_element[e].visible]
    if len(shapes) != 1:
        return None
    shape, = shapes
    points = tuple(dict.fromkeys(shape.points))
    if len(points) != 2 or points[0][0] != points[1][0] or points[0][1] == points[1][1]:
        return None
    matrix = index.matrices[shape.element]
    half = float(shape.element.get('stroke-width', '1')) * hypot(matrix.a, matrix.c) / 2
    x = points[0][0]
    return x, half, min(p[1] for p in points), max(p[1] for p in points), points[-1][1]


def _section(points, x):
    ys = []
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        if x1 != x2 and min(x1, x2) <= x <= max(x1, x2):
            ys.append(y1 + (y2 - y1) * (x - x1) / (x2 - x1))
    return (min(ys), max(ys)) if ys else None


def _at_tip(points, stem):
    section = _section(points, stem[0])
    return section is not None and section[0] <= stem[-1] <= section[1]


def _clip(index, element, owner, neighbor, owner_id, neighbor_id, *, split=False):
    # A straight-sided, non-primary polygon starts within the painted owner stem
    # and reaches the adjacent stem. Keep its anchor and both original slopes.
    points = index.shape_by_element[element].points
    bounds = sorted(set(p[0] for p in points))
    if len(points) != 4 or len(bounds) != 2 or any(sum(p[0] == x for p in points) != 2 for x in bounds):
        return
    ox, ow, oy0, oy1, _ = owner
    nx, nw, ny0, ny1, _ = neighbor
    left, right = bounds
    if not left <= ox <= right:
        return
    overlap_left, overlap_right = max(left, nx - nw), min(right, nx + nw)
    if overlap_left >= overlap_right:
        return
    section = _section(points, (overlap_left + overlap_right) / 2)
    if section is None or max(ny0, section[0]) >= min(ny1, section[1]):
        return
    anchor, tip = (left, right) if ox < nx else (right, left)
    if abs(anchor - ox) > ow + 1e-7:
        return
    at_anchor = [p for p in points if p[0] == anchor]
    if not all(oy0 <= y <= oy1 for _, y in at_anchor):
        return
    # A declared subdivision is independently measured at the midpoint.
    # Keep the entire painted end on the owner's side of that section.
    midpoint = ox + (nx - ox) * (0.4 if split else 0.5)
    matrix = index.matrices[element]
    outline = float(element.get('stroke-width', '1')) * hypot(matrix.a, matrix.c) / 2
    if (abs(nx - midpoint) <= nw + outline or abs(ox - midpoint) <= ow
            or (split and abs(nx - ox) * 0.1 <= outline)):
        return
    moved = []
    inverse = matrix.inverse()
    for i, (x, y) in enumerate(points):
        if x == tip:
            opposite = [points[j] for j in ((i - 1) % 4, (i + 1) % 4) if points[j][0] == anchor]
            if len(opposite) != 1:
                return
            ay = opposite[0][1]
            x, y = midpoint, ay + (y - ay) * (midpoint - anchor) / (tip - anchor)
        moved.append(inverse.apply(x, y))
    element.set('points', ' '.join(f'{x:.17g},{y:.17g}' for x, y in moved))
    element.set('data-omr-beam-hook-policy', POLICY)
    element.set('data-omr-beam-hook-owner', owner_id)
    element.set('data-omr-beam-hook-neighbor', neighbor_id)
    return True


def _restore_tab_endpoint(index, relation, carriers, stems, shapes):
    """Follow a displaced duration stem only when two native levels still
    terminate at its original fret column. Never move a fret or stem.
    """

    polygons = [shape.points for shape in shapes]
    if len(stems) < 3 or any(len(p) != 4 or len(set(p)) != 4 or
            len({x for x,_ in p}) != 2 or len({y for _,y in p}) != 2 for p in polygons):
        return False
    observed = [beam_levels_at(polygons, s[0]) for s in stems]
    missing = [i for i,n in enumerate(relation.beam_levels) if n != observed[i]]
    if len(missing) != 1 or missing[0] not in (0, len(stems)-1):
        return False
    j, = missing
    if observed[j] != 0 or relation.beam_levels[j] != 2:
        return False
    side = 1 if j else -1
    x, half, low, high, _ = stems[j]
    edges = {side * max(side*u for u,_ in p) for p in polygons}
    if len(edges) != 1 or half <= 0:
        return False
    edge, = edges
    gap = side*(x-edge)
    if gap <= 0 or gap+half >= abs(x-stems[j-side][0])/2:
        return False
    # Verify the common signed stem inset from independent, visible digit
    # baselines. This excludes multi-fret chords and ambiguous columns.
    centers = []
    for carrier in carriers:
        outlines = [g for g in carrier.iter() if g.get('class') == 'omr-text-outline'
                    and not index.hidden[g]]
        if len(outlines) != 1 or not outlines[0].get('data-text','').isdigit():
            return False
        g, = outlines
        xy = tuple(map(float, g.get('data-baseline','').split()))
        if len(xy) != 4 or xy[0] >= xy[2]:
            return False
        centers.append(index.matrices[g].apply((xy[0]+xy[2])/2, (xy[1]+xy[3])/2)[0])
    offset = stems[1][0] - centers[1]
    if (any(a >= b for a,b in zip(centers, centers[1:]))
            or not 0.9*half <= abs(offset) <= half+1e-7
            or any(abs(s[1]-half) > 1e-7 or (i != j and abs(s[0]-centers[i]-offset) > 1e-7)
                   for i,s in enumerate(stems))
            or abs(side*(edge-centers[j]-offset)-abs(offset)) > 1e-7):
        return False
    target = x + side*half
    proposed = [tuple((target if u == edge else u,v) for u,v in p) for p in polygons]
    primary = [p for p in proposed if all(_at_tip(p, s) for s in stems)]
    if len(primary) != 1 or [beam_levels_at(proposed,s[0]) for s in stems] != list(relation.beam_levels):
        return False
    secondary = next(p for p in proposed if p is not primary[0])
    if not all(low <= v <= high for _,v in secondary):
        return False
    left, right = sorted((edge,target))
    for shape in index.shapes:
        if not shape.visible or not shape.bbox or shape in shapes:
            continue
        a,b,c,d = shape.bbox
        if (a < right and left < c and any(b < max(v for _,v in p) and min(v for _,v in p) < d
                                          for p in polygons)):
            if (index.ancestor(shape.element,'tabGrp') is not carriers[j]
                    or index.ancestor(shape.element,'stem') is None):
                return False
    for shape,points in zip(shapes,proposed,strict=True):
        element = shape.element
        inv = index.matrices[element].inverse()
        element.set('points', ' '.join(f'{u:.17g},{v:.17g}' for u,v in (inv.apply(*p) for p in points)))
        element.set('data-omr-tab-displaced-stem', relation.event_ids[j])
    return True


def _tab_carriers(index, group, relation):
    carriers = [node for node in group if node.get('class') == 'tabGrp' and not index.hidden[node]]
    if len(carriers) != len(relation.event_ids):
        return (), ()
    stems = []
    for node, identity, level in zip(carriers, relation.event_ids, relation.beam_levels, strict=True):
        duration = [child for child in node if child.get('class') == 'tabDurSym' and not index.hidden[child]]
        if (node.get('data-id') != identity+'_tab_group' or node.get('data-corresp') != '#'+identity
                or node.get('data-dur') != str(4 << level) or len(duration) != 1
                or duration[0].get('data-id') != identity+'_tab_duration'):
            return (), ()
        stem = _stem(index, duration[0])
        if stem is None or stems and stems[-1][0] >= stem[0]:
            return (), ()
        stems.append(stem)
    return carriers, stems


def _split_tab_bridges(index, group, relation):
    """Partition an observed full TAB bridge only at the requested pulse.

    A provider can expose a continuous secondary tier as one rectangle per
    adjacent pair. Keep the primary and unbroken tiers intact. Trim only the
    extra bridges; if either end would lose a level, retain a short flag at
    that end, using its original thickness and stem. Never add a missing tier.
    """
    _, stems = _tab_carriers(index, group, relation)
    if not stems or len(relation.breaks) != 1:
        return False
    split, = relation.breaks
    j = relation.event_ids.index(split.after_event_id)
    if not 0 < j < len(stems) - 2 or split.remaining_levels != 1:
        return False
    left, right = (stems[n][0] for n in (j, j + 1))
    mid = (left + right) / 2
    shapes = [index.shape_by_element[e] for e in group if local_name(e) == 'polygon'
              and index.shape_by_element[e].visible]
    primary = [s for s in shapes if all(_at_tip(s.points, t) for t in stems)]
    if len(primary) != 1:
        return False
    cuts = [s for s in shapes if s is not primary[0] and _section(s.points, mid)]
    if not cuts:
        return False
    observed = [s.points for s in shapes]
    levels = list(relation.beam_levels)
    if [beam_levels_at(observed, s[0]) for s in stems] != levels:
        return False
    fixed = [s.points for s in shapes if s not in cuts]
    proposed = list(fixed)
    edits = []
    for shape in cuts:
        points = shape.points
        # The normal SVG finalizer resolves the provider stylesheet first.
        if (set(shape.element.attrib) - {'points', 'stroke'}
                or shape.element.get('stroke', 'currentColor') != 'currentColor'
                or len(points) != 4
                or sorted(x for x,y in points) != [left, left, right, right]
                or len({y for _, y in points}) != 2):
            return False
        low, high = _section(points, mid)
        pieces = []
        for k, sign in ((j, -1), (j + 1, 1)):
            x, half, top, bottom, _ = stems[k]
            if not top <= low < high <= bottom:
                return False
            # A still-connected neighbor already supports this tier.
            if any(section and section[0] <= low and section[1] >= high
                   for section in (_section(q, x) for q in fixed)):
                continue
            # Keep a singleton hook on its own side of the secondary gap.
            # Avoid entering another stem or another native flag on this tier.
            distance = abs(stems[k+sign][0] - x)
            length = min(1.8 * (high-low), 0.35 * distance)
            if length <= half + (high-low) / 2:
                return False
            lo, hi = sorted((x - sign*half, x + sign*length))
            if any(max(u for u,v in q) > lo + half and min(u for u,v in q) < hi - half
                   and max(v for u,v in q) > low and min(v for u,v in q) < high for q in fixed):
                return False
            hook = [(lo if u == left else hi, v) for u,v in points]
            pieces.append(hook)
            proposed.append(hook)
        edits.append((shape.element, pieces))
    if ([beam_levels_at(proposed, s[0]) for s in stems] != levels
            or beam_levels_at(proposed, mid) != split.remaining_levels):
        return False
    for element, pieces in edits:
        pos = list(group).index(element)
        inverse = index.matrices[element].inverse()
        group.remove(element)
        for offset, piece in enumerate(pieces):
            node = ET.Element(element.tag, {**element.attrib,
                'points': ' '.join(f'{u:.17g},{v:.17g}' for u,v in (inverse.apply(*p) for p in piece)),
                'data-omr-tab-split': split.after_event_id})
            group.insert(pos + offset, node)
    return True


def _join_tab_secondary(index, group, relation):
    """Close a short under-run of an existing hook or a two-sixteenth beam."""

    doubled = [i for i, level in enumerate(relation.beam_levels) if level == 2]
    singleton = len(doubled) == 1 and doubled[0] in (0, len(relation.event_ids)-1)
    if not singleton and (len(doubled) != 2 or doubled[1] != doubled[0] + 1):
        return False
    carriers, stems = _tab_carriers(index, group, relation)
    if not stems:
        return False
    shapes = [index.shape_by_element[e] for e in group if local_name(e) == 'polygon'
              and index.shape_by_element[e].visible]
    if len(shapes) != 2:
        return False
    primary = [s for s in shapes if all(_at_tip(s.points, stem) for stem in stems)]
    if len(primary) != 1:
        return _restore_tab_endpoint(index, relation, carriers, stems, shapes)
    secondary = next(s for s in shapes if s is not primary[0])
    polygons = [s.points for s in shapes]
    observed = [beam_levels_at(polygons, stem[0]) for stem in stems]
    wrong = [i for i, level in enumerate(relation.beam_levels) if observed[i] != level]
    if len(wrong) != 1 or wrong[0] not in doubled or observed[wrong[0]] != 1:
        return False
    missing = wrong[0]
    xs = sorted({x for x,y in secondary.points})
    if len(secondary.points) != 4 or len(xs) != 2 or any(sum(x == t for x,y in secondary.points) != 2 for t in xs):
        return False
    x, half_stem, bottom, top, _ = stems[missing]
    if singleton:
        # A duration stem can be inset from the rendered end of the primary.
        # Only the inboard end of a short, flush outer hook may grow. Its
        # opposite edge, slope and thickness must stay native.
        direction = 1 if missing == 0 else -1
        outside = min if missing == 0 else max
        outer_x = outside(px for px, _ in primary[0].points)
        if abs(outside(xs) - outer_x) > 1e-7:
            return False
        if not 0 < (x - outside(xs)) * direction <= 1.5 * (xs[1] - xs[0]):
            return False
    else:
        direction = -1 if missing == doubled[0] else 1
    edge, fixed = xs if direction == -1 else reversed(xs)
    gap = (x-edge) * direction
    neighbor_distance = min(abs(x-stem[0]) for i,stem in enumerate(stems) if i != missing)
    # Only repair a short native under-run within the endpoint's nearest
    # quarter of the adjacent-stem interval. Never invent or bridge a level.
    if not 0 < gap <= neighbor_distance / 4 or gap + half_stem >= neighbor_distance / 2:
        return False
    target = x + direction * half_stem
    points = list(secondary.points)
    for i,(px,py) in enumerate(secondary.points):
        if px != edge:
            continue
        opposite = [p for p in (secondary.points[i-1], secondary.points[(i+1)%4]) if p[0] == fixed]
        if len(opposite) != 1:
            return False
        ay = opposite[0][1]
        points[i] = (target, ay + (py-ay) * (target-fixed)/(edge-fixed))
    reach = _section(points, x)
    if reach is None or reach[0] < bottom or reach[1] > top:
        return False
    if [beam_levels_at([primary[0].points,points], stem[0]) for stem in stems] != list(relation.beam_levels):
        return False
    element = secondary.element
    inverse = index.matrices[element].inverse()
    element.set('points',' '.join(f'{u:.17g},{v:.17g}' for u,v in (inverse.apply(*p) for p in points)))
    element.set('data-omr-tab-secondary-stem', relation.event_ids[missing])
    return True


def _hook_owners(index, polygons, stems, relation):
    """Identify *isolated* painted bands, from the actual primary to the head.

    A sixteenth and a thirty-second can share two bands. The third may
    overshoot its owner even when the second is a legitimate connection.
    Measure at the owner stem, not at a common y across a sloping beam.
    """
    levels = relation.beam_levels
    limits = {relation.event_ids.index(b.after_event_id): b.remaining_levels
              for b in relation.breaks}
    shapes = [index.shape_by_element[p].points for p in polygons]
    for i, stem in enumerate(stems):
        x, half, _, _, tip = stem
        connected = max((min(levels[j], limits.get(min(i, j), levels[j]))
                         for j in (i - 1, i + 1) if 0 <= j < len(stems)), default=0)
        if levels[i] <= max(1, connected) or beam_levels_at(shapes, x) != levels[i]:
            continue
        for delta in (-1, 1):
            j = i + delta
            if not 0 <= j < len(stems) or levels[i] <= levels[j]:
                continue
            for element, points in zip(polygons, shapes):
                edge = (min if delta > 0 else max)(p[0] for p in points)
                if abs(edge - x) > half + 1e-7:
                    continue
                cut = _section(points, x)
                if not cut or cut[0] <= tip <= cut[1]:
                    continue
                nearer = [other for other in shapes if (band := _section(other, x))
                          and (band[1] < cut[0] if tip < cut[0] else band[0] > cut[1])]
                depth = 1 + beam_levels_at(nearer, x)
                if max(connected, levels[j]) < depth <= levels[i]:
                    yield element, i, j, min(i, j) in limits


def finalize_beam_hooks(payload, score, raster_size):
    tab = getattr(getattr(score, 'musical', None), 'tablature', None)
    tablature = tab is not None and tab.view_kind == 'tablature'
    mixed = [r for r in score.relations if r.kind == 'beam' and not getattr(r, 'fragment_policy', None)
              and (set(r.beam_levels) == {1, 2} and not r.breaks if tablature
                   else len(set(r.beam_levels)) > 1)]
    breaks = [r for r in score.relations if r.kind == 'beam' and r.breaks
              and not getattr(r, 'fragment_policy', None)] if tablature else []
    if not mixed and not breaks:
        return payload
    # Extract the same visible primitive frame as the beam-level reader.
    index = SvgIndex(payload, raster_size)
    changed = False
    for rel in breaks:
        groups = index.source_instances(rel.relation_id)
        if len(groups) == 1:
            changed = _split_tab_bridges(index, groups[0], rel) or changed
    for rel in mixed:
        groups = index.source_instances(rel.relation_id)
        if len(groups) != 1:
            continue
        group, = groups
        if tablature:
            changed = _join_tab_secondary(index, group, rel) or changed
        events = [child for child in group if {'note', 'chord'}.intersection(child.get('class', '').split())
                  and not index.hidden[child]]
        if [e.get('data-id') for e in events] != list(rel.event_ids):
            continue
        stems = [_stem(index, e) for e in events]
        if any(s is None for s in stems) or any(a[0] >= b[0] for a, b in zip(stems, stems[1:])):
            continue
        polygons = [e for e in group if local_name(e) == 'polygon' and index.shape_by_element[e].visible]
        primary = [e for e in polygons if all(_at_tip(index.shape_by_element[e].points, s) for s in stems)]
        if len(primary) != 1:
            continue
        for element, i, j, split in _hook_owners(index, polygons, stems, rel):
            changed = _clip(index, element, stems[i], stems[j], rel.event_ids[i],
                            rel.event_ids[j], split=split) or changed
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True) if changed else payload

