"""Contain a native terminal ledger tip while preserving full head support.

Only a small overhang on a straight final staff segment is eligible. An
unowned, displaced or unsupported ledger must still fail normal alignment.
"""
from xml.etree import ElementTree as ET

from .svg_index import SvgIndex, local_name


def _segment(index, node):
    shape = index.shape_by_element.get(node)
    if shape is None or not shape.visible or local_name(node) != 'path':
        return None
    points = tuple(dict.fromkeys(shape.points))
    if len(points) != 2:
        return None
    (left, y), (right, end) = points
    if y == end and left < right:
        return left, right, y


def _fit(index, staff, nodes):
    lines = [_segment(index, node) for node in staff if local_name(node) == 'path']
    if len(lines) != 5 or not all(lines):
        return False
    left, limit, top = lines[0]
    space = (lines[-1][2] - top) / 4
    if space <= 0 or any(a != left or b != limit or abs(y-top-j*space) > space*1e-5
                         for j, (a, b, y) in enumerate(lines)):
        return False
    changed = False
    heads = None
    for node in nodes:
        segment = _segment(index, node)
        if not segment:
            continue
        x, end, y = segment
        if not 0 < end - limit <= space / 8 or x < left:
            continue
        matrix = index.matrices[node]
        if matrix.b or matrix.c or matrix.a <= 0 or matrix.d <= 0:
            continue
        width = float(node.get('stroke-width', 0)) * matrix.a
        if not 0 < width <= space / 4:
            continue
        if heads is None:
            heads = [(s.bbox, index.parents[g].get('data-id'))
                     for g in staff.iter() if g.get('class') == 'notehead'
                     for item in g if (s := index.shape_by_element.get(item)) and s.visible]
        # A shared or unidentified support is left to the normal reject path.
        owners = [(a, b, (c+d)/2, key) for (a, c, b, d), key in heads
                  if x <= (a+b)/2 <= end]
        if len(owners) != 1:
            continue
        a, b, center, key = owners[0]
        if not key or index.parents[node].get('data-related', '').split() != ['#' + key]:
            continue
        if not (center <= y + space/10 and y <= top - space*.9 or
                center >= y - space/10 and y >= top + space*4.9):
            continue
        # Leave half a stroke inside the staff and at least an eighth of a
        # space beyond both sides of the actual transformed notehead.
        stop = limit - width/2
        if min(a - x, stop - b) < space/8:
            continue
        inv = matrix.inverse()
        start, level = inv.apply(x, y)
        tip, _ = inv.apply(stop, y)
        node.set('d', f'M{start:.14g} {level:.14g} L{tip:.14g} {level:.14g}')
        node.set('data-omr-ledger-end', 'terminal-head-support')
        changed = True
    return changed


def fit_terminal_ledgers(payload, score, raster_size):
    if getattr(score, 'family', None) != 'ensemble_score_bounded' or b'ledgerLines' not in payload:
        return payload
    index = SvgIndex(payload, raster_size)
    changed = False
    for system in index.elements:
        if system.get('class') != 'system' or index.hidden[system]:
            continue
        last = next((e for e in reversed(system)
                     if e.get('class') == 'measure' and not index.hidden[e]), None)
        if last is None:
            continue
        for staff in last:
            if staff.get('class') != 'staff' or index.hidden[staff]:
                continue
            nodes = [p for g in staff if g.get('class') in ('ledgerLines above', 'ledgerLines below')
                     for dash in g if dash.get('class') == 'lineDash'
                     for p in dash if local_name(p) == 'path']
            if nodes:
                changed = _fit(index, staff, nodes) or changed
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True) if changed else payload
